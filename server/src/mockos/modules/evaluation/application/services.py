"""EvaluationService: the Silent Evaluator facade plus the evaluation API use cases.

Scoring runs in the background after each candidate turn (FR-EVAL-1..3). The X-Ray report
is generated in the background under ``REPORT_DEADLINE_S``: deterministic metrics always
come from the domain, the LLM narrative falls back to a deterministic one on failure
(FR-XRAY-5), and any unexpected error marks the report ``failed`` and still publishes
``ReportReady``.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Callable, Sequence
from contextlib import suppress
from datetime import datetime

from mockos.modules.agents.application import public as agents_pub
from mockos.modules.evaluation.application import public as pub
from mockos.modules.evaluation.application.ports import (
    CandidateNames,
    CompanyBaselines,
    EvaluatorAgents,
    ReportStore,
    SessionDirectory,
    SessionMeta,
    ThoughtStore,
    TurnScoreStore,
)
from mockos.modules.evaluation.application.views import (
    GhostView,
    ReportView,
    SharedReportView,
    ShareView,
    ThoughtEventView,
)
from mockos.modules.evaluation.domain import word_timings as codec
from mockos.modules.evaluation.domain.metrics import acoustic_confidence, speech_stats
from mockos.modules.evaluation.domain.models import (
    EvaluationTuning,
    ThoughtEntry,
    TurnScore,
    WordTiming,
)
from mockos.modules.evaluation.domain.report import (
    GENERIC_BASELINE_LABEL,
    MomentOfLoss,
    Radar,
    RadarJudgement,
    ReportMetrics,
    ReportNarrative,
    ReportRecord,
    TranscriptTurn,
    annotate,
    assemble_radar,
    deterministic_radar,
    find_moment_of_loss,
    summarize_metrics,
)
from mockos.modules.evaluation.domain.scoring import (
    ScoringConfig,
    answer_quality,
    blended_confidence,
    color_for,
    comfort,
    is_quality_drop,
)
from mockos.shared.clock import utc_now
from mockos.shared.errors import ConflictError, NotFoundError
from mockos.shared.events import EventBus, ReportReady, TurnScored
from mockos.shared.tasks import fire_and_forget
from mockos.shared.types import AgentId, JobStatus, SessionId, Speaker, ThoughtAgent, UserId

logger = logging.getLogger(__name__)

SHARE_TOKEN_BYTES = 16  # 128-bit (SECURITY.md §1)
COMPLEXITY_CLAIM = "complexity"
REPORT_TRANSCRIPT_MAX_CHARS = 8000
NARRATIVE_ANSWER_MAX_CHARS = 400
PERCENT = 100
ACOUSTIC_FALLBACK_KEY = "acoustic_unavailable"


class EvaluationService:
    def __init__(
        self,
        *,
        turn_scores: TurnScoreStore,
        thoughts: ThoughtStore,
        reports: ReportStore,
        sessions: SessionDirectory,
        names: CandidateNames,
        baselines: CompanyBaselines,
        agents: EvaluatorAgents,
        bus: EventBus,
        scoring: ScoringConfig,
        tuning: EvaluationTuning,
        frontend_url: str,
        report_deadline_s: float,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._turn_scores = turn_scores
        self._thoughts = thoughts
        self._reports = reports
        self._sessions = sessions
        self._names = names
        self._baselines = baselines
        self._agents = agents
        self._bus = bus
        self._scoring = scoring
        self._tuning = tuning
        self._frontend_url = frontend_url
        self._deadline_s = report_deadline_s
        self._clock = clock

    # --- EvaluationFacade: Silent Evaluator ------------------------------------------------

    async def score_turn(self, request: pub.ScoreTurnRequest) -> pub.TurnEvaluation:
        words = [_to_domain_word(w) for w in request.words]
        judged = await self._agents.score_turn(
            agents_pub.TurnScoreInput(
                phase=request.phase,
                mode=request.mode,
                question_text=request.question_text,
                answer_text=request.text,
                reference_notes=request.reference_notes,
            )
        )
        acoustic = acoustic_confidence(speech_stats(words, self._tuning), self._tuning)
        # Without word timings the language signal stands in for the acoustic term.
        acoustic_value = acoustic if acoustic is not None else judged.confidence_signal
        quality = answer_quality(
            judged.technical_accuracy,
            judged.communication_clarity,
            judged.completeness,
            request.phase,
            self._scoring,
            self._tuning,
        )
        comfort_value = comfort(quality, acoustic_value, self._scoring)
        confidence = blended_confidence(judged.confidence_signal, acoustic, self._tuning)
        color = color_for(quality, self._scoring)
        claimed = next(
            (c.claim for c in judged.claims if c.kind == COMPLEXITY_CLAIM),
            None,
        )
        await self._turn_scores.upsert(
            TurnScore(
                session_id=request.session_id,
                seq=request.seq,
                quality=quality,
                comfort=comfort_value,
                technical=judged.technical_accuracy,
                clarity=judged.communication_clarity,
                completeness=judged.completeness,
                acoustic_confidence=acoustic_value,
                color=color,
                details={
                    "rationale": judged.rationale,
                    "confidence_signal": judged.confidence_signal,
                    "llm_color": judged.color.value,
                    "claims": [c.model_dump(mode="json") for c in judged.claims],
                    "filler_phrases": judged.filler_phrases,
                    "hedging_phrases": judged.hedging_phrases,
                    ACOUSTIC_FALLBACK_KEY: acoustic is None,
                },
            )
        )
        previous = request.previous_quality
        if previous is not None and is_quality_drop(previous, quality, self._scoring):
            # FR-GHOST-3: drops are persisted inline so they are never lost to a background error.
            await self._thoughts.add(
                [
                    ThoughtEntry(
                        session_id=request.session_id,
                        t_ms=request.end_ms,
                        agent=ThoughtAgent.EVALUATOR,
                        kind="quality_drop",
                        trigger="quality_drop",
                        internal_reasoning=(
                            f"Answer quality fell from {previous:.2f} to {quality:.2f}."
                        ),
                        metrics={
                            "quality_before": previous,
                            "quality_after": quality,
                            "drop": previous - quality,
                        },
                    )
                ]
            )
        self._bus.publish(
            TurnScored(
                session_id=request.session_id,
                seq=request.seq,
                quality=quality,
                comfort=comfort_value,
                confidence=confidence,
                clarity=judged.communication_clarity,
                technical_accuracy=judged.technical_accuracy,
                ts_ms=request.end_ms,
            )
        )
        return pub.TurnEvaluation(
            seq=request.seq,
            quality=quality,
            comfort=comfort_value,
            technical_accuracy=judged.technical_accuracy,
            clarity=judged.communication_clarity,
            completeness=judged.completeness,
            acoustic_confidence=acoustic_value,
            confidence=confidence,
            color=color,
            claimed_complexity=claimed,
        )

    async def record_thought(self, record: pub.ThoughtRecord) -> None:
        # Awaited so store failures reach the caller: interview's write-behind queue retries them.
        await self._thoughts.add([_to_entry(record)])

    async def explain_turn(self, request: pub.ExplainTurnRequest) -> None:
        if request.agent is ThoughtAgent.EVALUATOR:
            return
        explanation = await self._agents.explain_thought(
            agents_pub.ThoughtExplainInput(
                agent=AgentId(request.agent.value),
                agent_text=request.agent_text,
                phase=request.phase,
                recent_transcript=request.recent_transcript,
            )
        )
        await self.record_thought(
            pub.ThoughtRecord(
                session_id=request.session_id,
                t_ms=request.t_ms,
                agent=request.agent,
                kind=explanation.kind,
                trigger=explanation.trigger,
                internal_reasoning=explanation.internal_reasoning,
                target_claim=explanation.target_claim,
            )
        )

    # --- EvaluationFacade: report -----------------------------------------------------------

    async def start_report(self, request: pub.ReportRequest) -> None:
        await self._reports.save_pending(request.session_id)
        fire_and_forget(
            self._generate_report(request),
            name=f"evaluation.report:{request.session_id}",
            bounded=True,
        )

    async def report_status(self, session_id: SessionId) -> JobStatus | None:
        record = await self._reports.get(session_id)
        return record.status if record is not None else None

    def encode_words(self, words: list[pub.Word], base_ms: int) -> bytes:
        return codec.encode_words([_to_domain_word(w) for w in words], base_ms=base_ms)

    def decode_words(self, blob: bytes, text: str, base_ms: int) -> list[pub.Word]:
        return [
            pub.Word(
                word=w.word,
                start_ms=w.start_ms,
                end_ms=w.end_ms,
                confidence=w.confidence,
            )
            for w in codec.decode_words(blob, text, base_ms=base_ms)
        ]

    # --- API use cases ----------------------------------------------------------------------

    async def get_report(self, user_id: UserId, session_id: SessionId) -> ReportView:
        await self._owned_session(user_id, session_id)
        record = await self._reports.get(session_id)
        if record is None:
            return ReportView(session_id=session_id, status=JobStatus.PENDING)
        return ReportView(
            session_id=session_id,
            status=record.status,
            metrics=record.metrics,
            radar=record.radar,
            moment_of_loss=record.moment_of_loss,
            narrative=record.narrative,
            annotated_transcript=record.annotated_transcript,
            shared=record.share_token is not None,
            history_incomplete=record.history_incomplete,
        )

    async def get_ghost(self, user_id: UserId, session_id: SessionId) -> GhostView:
        await self._owned_session(user_id, session_id)
        record = await self._reports.get(session_id)
        entries = await self._thoughts.list_for_session(session_id)
        loss = record.moment_of_loss if record is not None else None
        return GhostView(
            session_id=session_id,
            transcript=(record.annotated_transcript or []) if record is not None else [],
            thought_events=[_to_view(e) for e in sorted(entries, key=lambda e: e.t_ms)],
            moment_of_loss_t_ms=loss.t_ms if loss is not None else None,
        )

    async def create_share(self, user_id: UserId, session_id: SessionId) -> ShareView:
        await self._owned_session(user_id, session_id)
        record = await self._reports.get(session_id)
        if record is None or record.status is not JobStatus.READY:
            raise ConflictError("report is not ready")
        if record.share_token is not None and record.shared_at is not None:
            return ShareView(url=self._share_url(record.share_token), shared_at=record.shared_at)
        token = secrets.token_urlsafe(SHARE_TOKEN_BYTES)
        shared_at = self._clock()
        await self._reports.set_share(session_id, token, shared_at)
        return ShareView(url=self._share_url(token), shared_at=shared_at)

    async def revoke_share(self, user_id: UserId, session_id: SessionId) -> None:
        await self._owned_session(user_id, session_id)
        await self._reports.set_share(session_id, None, None)

    async def get_shared_report(self, token: str) -> SharedReportView:
        record = await self._reports.get_by_share_token(token)
        if record is None:
            raise NotFoundError("shared report not found")
        meta = await self._sessions.get(SessionId(record.session_id))
        if meta is None:
            raise NotFoundError("shared report not found")
        first_name = await self._names.first_name(meta.user_id)
        return SharedReportView(
            candidate_first_name=first_name,
            mode=meta.mode,
            company_slug=meta.company_slug,
            status=record.status,
            metrics=record.metrics,
            radar=record.radar,
            moment_of_loss=record.moment_of_loss,
            narrative=record.narrative,
            # Spoken transcript may contain PII (SECURITY.md §1): never exposed publicly.
            annotated_transcript=None,
        )

    # --- internals --------------------------------------------------------------------------

    async def _owned_session(self, user_id: UserId, session_id: SessionId) -> SessionMeta:
        meta = await self._sessions.get(session_id)
        if meta is None or meta.user_id != user_id:
            raise NotFoundError("session not found")
        return meta

    def _share_url(self, token: str) -> str:
        return f"{self._frontend_url.rstrip('/')}/share/{token}"

    async def _generate_report(self, request: pub.ReportRequest) -> None:
        sid = request.session_id
        status = JobStatus.FAILED
        try:
            await self._reports.set_status(sid, JobStatus.RUNNING)
            async with asyncio.timeout(self._deadline_s):
                record = await self._build_record(request)
            await self._reports.save_result(record)
            status = record.status
        except Exception:
            logger.exception("report generation failed for session %s", sid)
            with suppress(Exception):
                await self._reports.set_status(sid, JobStatus.FAILED)
        finally:
            self._bus.publish(ReportReady(session_id=sid, status=status))

    async def _build_record(self, request: pub.ReportRequest) -> ReportRecord:
        scores = {s.seq: s for s in await self._turn_scores.list_for_session(request.session_id)}
        turns = [_to_turn(t, scores.get(t.seq)) for t in request.transcript]
        words_by_seq = {t.seq: [_to_domain_word(w) for w in t.words] for t in request.transcript}
        metrics = summarize_metrics(turns, words_by_seq, self._tuning)
        loss = find_moment_of_loss(
            turns, self._tuning.hedging_phrases, self._tuning.next_action_max_chars
        )
        baseline = await self._baselines.radar_baseline(request.company_slug)
        fallback = deterministic_radar(turns)
        narrative, judgements = await self._narrate(request, metrics, turns, loss)
        label = (
            f"{request.company_slug} profile" if request.company_slug else GENERIC_BASELINE_LABEL
        )
        radar: Radar = assemble_radar(
            judgements,
            fallback,
            baseline,
            self._tuning.default_radar_baseline,
            label,
        )
        return ReportRecord(
            session_id=request.session_id,
            status=JobStatus.READY,
            metrics=metrics,
            radar=radar,
            moment_of_loss=loss,
            narrative=narrative,
            annotated_transcript=annotate(turns, self._scoring, self._tuning),
            history_incomplete=request.history_incomplete,
        )

    async def _narrate(
        self,
        request: pub.ReportRequest,
        metrics: ReportMetrics,
        turns: Sequence[TranscriptTurn],
        loss: MomentOfLoss | None,
    ) -> tuple[ReportNarrative, list[RadarJudgement]]:
        budget = self._deadline_s * self._tuning.report_llm_budget_fraction
        try:
            async with asyncio.timeout(budget):
                result = await self._agents.write_report(
                    agents_pub.ReportWriterInput(
                        mode=request.mode,
                        company_name=request.company_slug,
                        metrics_summary=_metrics_summary(metrics),
                        transcript_summary=_transcript_summary(turns),
                    )
                )
        except Exception:
            logger.warning("report narrative unavailable; using deterministic fallback")
            return _fallback_narrative(metrics, turns, loss, self._tuning), []
        narrative = ReportNarrative(
            summary=result.summary,
            strengths=result.strengths,
            improvements=result.improvements,
        )
        judgements = [
            RadarJudgement(axis=r.axis, score=r.score, justification=r.justification)
            for r in result.radar
        ]
        return narrative, judgements


# --- pure mapping helpers ---------------------------------------------------------------------


def _to_domain_word(word: pub.Word) -> WordTiming:
    return WordTiming(
        word=word.word,
        start_ms=word.start_ms,
        end_ms=word.end_ms,
        confidence=word.confidence,
    )


def _to_entry(record: pub.ThoughtRecord) -> ThoughtEntry:
    return ThoughtEntry(
        session_id=record.session_id,
        t_ms=record.t_ms,
        agent=record.agent,
        kind=record.kind,
        trigger=record.trigger,
        internal_reasoning=record.internal_reasoning,
        target_claim=record.target_claim,
        metrics=record.metrics,
    )


def _to_view(entry: ThoughtEntry) -> ThoughtEventView:
    return ThoughtEventView(
        t_ms=entry.t_ms,
        agent=entry.agent,
        kind=entry.kind,
        trigger=entry.trigger,
        internal_reasoning=entry.internal_reasoning,
        target_claim=entry.target_claim,
        metrics=entry.metrics,
    )


def _to_turn(turn: pub.ReportTurn, score: TurnScore | None) -> TranscriptTurn:
    is_candidate = turn.speaker is Speaker.CANDIDATE
    return TranscriptTurn(
        seq=turn.seq,
        speaker=turn.speaker,
        phase=turn.phase,
        text=turn.text,
        start_ms=turn.start_ms,
        end_ms=turn.end_ms,
        interrupted=turn.interrupted,
        quality=score.quality if is_candidate and score is not None else None,
        technical=score.technical if score is not None else None,
        clarity=score.clarity if score is not None else None,
        completeness=score.completeness if score is not None else None,
        acoustic=score.acoustic_confidence if score is not None else None,
    )


def _metrics_summary(metrics: ReportMetrics) -> str:
    return (
        f"pace {metrics.pace_wpm:.0f} wpm (target {metrics.pace_target_min_wpm}-"
        f"{metrics.pace_target_max_wpm}); fillers {metrics.filler_count}; "
        f"hesitations {metrics.hesitation_count}; pauses {metrics.pause_count}; "
        f"technical accuracy {metrics.technical_accuracy_pct:.0f}%; "
        f"confidence {metrics.confidence_score:.2f}"
    )


def _transcript_summary(turns: Sequence[TranscriptTurn]) -> str:
    lines: list[str] = []
    budget = REPORT_TRANSCRIPT_MAX_CHARS
    for turn in turns:
        if turn.speaker is not Speaker.CANDIDATE:
            continue
        quality = f"{turn.quality:.2f}" if turn.quality is not None else "unscored"
        line = (
            f"Answer {turn.seq} (quality {quality}): "
            f"<candidate>{turn.text[:NARRATIVE_ANSWER_MAX_CHARS]}</candidate>"
        )
        if budget - len(line) < 0:
            break
        budget -= len(line)
        lines.append(line)
    return "\n".join(lines)


def _fallback_narrative(
    metrics: ReportMetrics,
    turns: Sequence[TranscriptTurn],
    loss: MomentOfLoss | None,
    tuning: EvaluationTuning,
) -> ReportNarrative:
    scored = [t.quality for t in turns if t.speaker is Speaker.CANDIDATE and t.quality is not None]
    average = sum(scored) / len(scored) if scored else 0.0
    strengths: list[str] = []
    improvements: list[str] = []
    if tuning.pace_target_min_wpm <= metrics.pace_wpm <= tuning.pace_target_max_wpm:
        strengths.append("Pace stayed within the target range.")
    if metrics.pace_wpm < tuning.pace_target_min_wpm:
        improvements.append("Speak a little faster and keep answers flowing.")
    elif metrics.pace_wpm > tuning.pace_target_max_wpm:
        improvements.append("Slow down slightly so each point lands.")
    if metrics.filler_count:
        improvements.append(f"Reduce filler words (found {metrics.filler_count}).")
    if loss is not None:
        improvements.append(f"Revisit the answer at {loss.t_ms} ms where quality dropped.")
    return ReportNarrative(
        summary=(
            f"{len(scored)} candidate answers were scored with an average quality of "
            f"{average * PERCENT:.0f}%. This summary was produced without the narrative model."
        ),
        strengths=strengths,
        improvements=improvements,
    )
