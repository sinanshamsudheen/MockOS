"""EvaluationService with in-memory fakes for every port and a fake agents facade."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

import pytest

from mockos.modules.agents.application import public as agents_pub
from mockos.modules.evaluation.application import public as pub
from mockos.modules.evaluation.application.ports import SessionMeta
from mockos.modules.evaluation.application.services import EvaluationService
from mockos.modules.evaluation.application.views import ReportView
from mockos.modules.evaluation.domain.models import (
    EvaluationTuning,
    ThoughtEntry,
    TurnScore,
)
from mockos.modules.evaluation.domain.report import (
    RADAR_AXES,
    ReportRecord,
)
from mockos.modules.evaluation.domain.scoring import ScoringConfig
from mockos.shared.errors import ConflictError, NotFoundError
from mockos.shared.events import EventBus, ReportReady, TurnScored
from mockos.shared.tasks import supervisor
from mockos.shared.types import (
    AgentId,
    AnswerColor,
    Branch,
    InterviewMode,
    JobStatus,
    Phase,
    SessionId,
    SessionStatus,
    Speaker,
    ThoughtAgent,
    UserId,
    new_id,
)

FRONTEND = "https://app.example.test/"


class FakeAgents:
    def __init__(self) -> None:
        self.score = agents_pub.TurnScoreResult(
            technical_accuracy=0.8,
            communication_clarity=0.7,
            completeness=0.6,
            confidence_signal=0.9,
            color=AnswerColor.GREEN,
            claims=[agents_pub.TechnicalClaim(kind="complexity", claim="O(n log n)")],
            rationale="solid",
        )
        self.explanation = agents_pub.ThoughtExplanation(
            kind="probe", trigger="gap", internal_reasoning="asked about complexity"
        )
        self.narrative_error: Exception | None = None
        self.narrative_delay_s = 0.0
        self.explain_inputs: list[agents_pub.ThoughtExplainInput] = []

    async def score_turn(self, data: agents_pub.TurnScoreInput) -> agents_pub.TurnScoreResult:
        return self.score

    async def explain_thought(
        self, data: agents_pub.ThoughtExplainInput
    ) -> agents_pub.ThoughtExplanation:
        self.explain_inputs.append(data)
        return self.explanation

    async def write_report(
        self, data: agents_pub.ReportWriterInput
    ) -> agents_pub.ReportNarrativeResult:
        if self.narrative_delay_s:
            await asyncio.sleep(self.narrative_delay_s)
        if self.narrative_error is not None:
            raise self.narrative_error
        radar = [
            agents_pub.RadarScore(axis=axis, score=0.9, justification="llm says so")
            for axis in RADAR_AXES
        ]
        return agents_pub.ReportNarrativeResult(
            summary="LLM summary",
            strengths=["clear structure"],
            improvements=["fewer fillers"],
            radar=radar,
        )


class FakeTurnScores:
    def __init__(self) -> None:
        self.rows: dict[tuple[UUID, int], TurnScore] = {}

    async def upsert(self, score: TurnScore) -> None:
        self.rows[(score.session_id, score.seq)] = score

    async def list_for_session(self, session_id: SessionId) -> list[TurnScore]:
        return [r for (sid, _), r in self.rows.items() if sid == session_id]


class FakeThoughts:
    def __init__(self) -> None:
        self.entries: list[ThoughtEntry] = []

    async def add(self, entries: Sequence[ThoughtEntry]) -> None:
        self.entries.extend(entries)

    async def list_for_session(self, session_id: SessionId) -> list[ThoughtEntry]:
        return [e for e in self.entries if e.session_id == session_id]


class FakeReports:
    def __init__(self) -> None:
        self.rows: dict[UUID, ReportRecord] = {}

    async def save_pending(self, session_id: SessionId) -> None:
        existing = self.rows.get(session_id)
        share = (existing.share_token, existing.shared_at) if existing else (None, None)
        self.rows[session_id] = ReportRecord(
            session_id=session_id,
            status=JobStatus.PENDING,
            share_token=share[0],
            shared_at=share[1],
        )

    async def set_status(self, session_id: SessionId, status: JobStatus) -> None:
        self.rows[session_id] = self.rows[session_id].model_copy(update={"status": status})

    async def save_result(self, record: ReportRecord) -> None:
        existing = self.rows.get(record.session_id)
        share_token = existing.share_token if existing else None
        shared_at = existing.shared_at if existing else None
        self.rows[record.session_id] = record.model_copy(
            update={"share_token": share_token, "shared_at": shared_at}
        )

    async def get(self, session_id: SessionId) -> ReportRecord | None:
        return self.rows.get(session_id)

    async def get_by_share_token(self, token: str) -> ReportRecord | None:
        return next((r for r in self.rows.values() if r.share_token == token), None)

    async def set_share(
        self, session_id: SessionId, token: str | None, shared_at: datetime | None
    ) -> None:
        if session_id in self.rows:
            self.rows[session_id] = self.rows[session_id].model_copy(
                update={"share_token": token, "shared_at": shared_at}
            )


class FakeSessions:
    def __init__(self) -> None:
        self.metas: dict[UUID, SessionMeta] = {}

    async def get(self, session_id: SessionId) -> SessionMeta | None:
        return self.metas.get(session_id)


class FakeNames:
    async def first_name(self, user_id: UserId) -> str | None:
        return "Asha"


class FakeBaselines:
    def __init__(self) -> None:
        self.error: Exception | None = None

    async def radar_baseline(self, company_slug: str | None) -> dict[str, float]:
        if self.error is not None:
            raise self.error
        return {"technical_depth": 0.7}


class Harness:
    def __init__(self, *, deadline_s: float = 5.0) -> None:
        self.agents = FakeAgents()
        self.turn_scores = FakeTurnScores()
        self.thoughts = FakeThoughts()
        self.reports = FakeReports()
        self.sessions = FakeSessions()
        self.baselines = FakeBaselines()
        self.bus = EventBus()
        self.ready_events: list[ReportReady] = []
        self.scored_events: list[TurnScored] = []
        self.user_id = UserId(new_id())
        self.session_id = SessionId(new_id())
        self.sessions.metas[self.session_id] = SessionMeta(
            session_id=self.session_id,
            user_id=self.user_id,
            mode=InterviewMode.FULL_PANEL,
            company_slug="amazon",
            branch=Branch.CS,
            status=SessionStatus.ENDED,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )

        async def on_ready(event: ReportReady) -> None:
            self.ready_events.append(event)

        async def on_scored(event: TurnScored) -> None:
            self.scored_events.append(event)

        self.bus.subscribe(ReportReady, on_ready)
        self.bus.subscribe(TurnScored, on_scored)
        self.service = EvaluationService(
            turn_scores=self.turn_scores,
            thoughts=self.thoughts,
            reports=self.reports,
            sessions=self.sessions,
            names=FakeNames(),
            baselines=self.baselines,
            agents=self.agents,
            bus=self.bus,
            scoring=ScoringConfig(),
            tuning=EvaluationTuning(),
            frontend_url=FRONTEND,
            report_deadline_s=deadline_s,
        )


def _score_request(h: Harness, **overrides: object) -> pub.ScoreTurnRequest:
    data: dict[str, object] = {
        "session_id": h.session_id,
        "seq": 3,
        "mode": InterviewMode.FULL_PANEL,
        "phase": Phase.DSA,
        "text": "I would use a heap",
        "question_text": "How would you find the top k?",
        "start_ms": 1000,
        "end_ms": 9000,
        "words": [],
        "reference_notes": [],
        "previous_quality": None,
    }
    data.update(overrides)
    return pub.ScoreTurnRequest.model_validate(data)


def _report_request(h: Harness, *, history_incomplete: bool = False) -> pub.ReportRequest:
    transcript = [
        pub.ReportTurn(
            seq=1,
            speaker=Speaker.TECHNICAL,
            text="Explain your approach.",
            start_ms=0,
            end_ms=2000,
            phase=Phase.DSA,
            interrupted=False,
        ),
        pub.ReportTurn(
            seq=2,
            speaker=Speaker.CANDIDATE,
            text="Um, I think a heap works. Basically it is fine.",
            start_ms=2000,
            end_ms=9000,
            phase=Phase.DSA,
            interrupted=False,
            words=[
                pub.Word(word=w, start_ms=2000 + i * 500, end_ms=2400 + i * 500, confidence=0.9)
                for i, w in enumerate(
                    ["Um,", "I", "think", "a", "heap", "works.", "Basically", "it", "is", "fine."]
                )
            ],
        ),
    ]
    return pub.ReportRequest(
        session_id=h.session_id,
        user_id=h.user_id,
        mode=InterviewMode.FULL_PANEL,
        company_slug="amazon",
        branch=Branch.CS,
        transcript=transcript,
        history_incomplete=history_incomplete,
    )


async def _settle() -> None:
    await supervisor().drain()


# --- Silent Evaluator --------------------------------------------------------------------


async def test_score_turn_persists_scores_and_returns_evaluation() -> None:
    """FR-EVAL-1: quality, comfort and colour computed from the agents' sub-scores."""
    h = Harness()
    result = await h.service.score_turn(_score_request(h))
    expected_quality = 0.45 * 0.8 + 0.30 * 0.7 + 0.25 * 0.6
    assert result.quality == pytest.approx(expected_quality)
    assert result.color is AnswerColor.GREEN
    assert result.claimed_complexity == "O(n log n)"
    row = h.turn_scores.rows[(h.session_id, 3)]
    assert row.quality == pytest.approx(expected_quality)
    assert row.comfort == pytest.approx(result.comfort)


async def test_score_turn_publishes_turn_scored() -> None:
    """FR-EVAL-1 / FR-UI-6: TurnScored feeds the live metrics sidebar (metrics.update)."""
    h = Harness()
    await h.service.score_turn(_score_request(h))
    await _settle()
    assert len(h.scored_events) == 1
    event = h.scored_events[0]
    assert event.seq == 3
    assert event.ts_ms == 9000


async def test_score_turn_without_word_timings_uses_language_confidence() -> None:
    h = Harness()
    result = await h.service.score_turn(_score_request(h, words=[]))
    assert result.acoustic_confidence == pytest.approx(0.9)
    assert result.confidence == pytest.approx(0.9)


async def test_score_turn_with_word_timings_blends_acoustic() -> None:
    h = Harness()
    words = [
        pub.Word(word=f"w{i}", start_ms=i * 500, end_ms=i * 500 + 400, confidence=0.9)
        for i in range(10)
    ]
    result = await h.service.score_turn(_score_request(h, words=words))
    assert result.acoustic_confidence == pytest.approx(1.0)
    assert result.confidence == pytest.approx(0.5 * 0.9 + 0.5 * 1.0)


async def test_quality_drop_always_emits_thought_event() -> None:
    """FR-GHOST-3: a drop beyond the threshold always yields a quality_drop event."""
    h = Harness()
    h.agents.score = agents_pub.TurnScoreResult(
        technical_accuracy=0.1,
        communication_clarity=0.1,
        completeness=0.1,
        confidence_signal=0.5,
        color=AnswerColor.RED,
        rationale="weak",
    )
    await h.service.score_turn(_score_request(h, previous_quality=0.9, end_ms=12_345))
    drops = [e for e in h.thoughts.entries if e.kind == "quality_drop"]
    assert len(drops) == 1
    assert drops[0].agent is ThoughtAgent.EVALUATOR
    assert drops[0].t_ms == 12_345
    assert drops[0].metrics["drop"] == pytest.approx(0.9 - 0.1)


async def test_no_quality_drop_event_without_previous_score() -> None:
    h = Harness()
    await h.service.score_turn(_score_request(h, previous_quality=None))
    assert [e for e in h.thoughts.entries if e.kind == "quality_drop"] == []


async def test_small_fluctuation_is_not_a_drop() -> None:
    h = Harness()
    await h.service.score_turn(_score_request(h, previous_quality=0.7))
    assert [e for e in h.thoughts.entries if e.kind == "quality_drop"] == []


async def test_record_thought_never_blocks_the_caller() -> None:
    """FR-EVAL-3: recording a thought returns even while the store is still writing."""
    h = Harness()
    gate = asyncio.Event()

    class _SlowThoughts(FakeThoughts):
        async def add(self, entries: Sequence[ThoughtEntry]) -> None:
            await gate.wait()
            await super().add(entries)

    slow = _SlowThoughts()
    h.service._thoughts = slow  # the store is injected at construction; swap for this test
    await asyncio.wait_for(
        h.service.record_thought(
            pub.ThoughtRecord(
                session_id=h.session_id,
                t_ms=1,
                agent=ThoughtAgent.HR,
                kind="observation",
                trigger="t",
                internal_reasoning="r",
            )
        ),
        timeout=0.5,
    )
    assert slow.entries == []  # still pending: the caller was not held up
    gate.set()
    await _settle()
    assert len(slow.entries) == 1


async def test_record_thought_persists_in_background() -> None:
    """FR-EVAL-2: thought events for agent decisions are stored with session timestamps."""
    h = Harness()
    await h.service.record_thought(
        pub.ThoughtRecord(
            session_id=h.session_id,
            t_ms=500,
            agent=ThoughtAgent.STRESS,
            kind="interrupt",
            trigger="comfort_level_threshold",
            internal_reasoning="comfort above 0.85 for two turns",
            metrics={"comfort_at_trigger": 0.88},
        )
    )
    await _settle()
    stored = await h.thoughts.list_for_session(h.session_id)
    assert [(e.kind, e.agent) for e in stored] == [("interrupt", ThoughtAgent.STRESS)]


async def test_explain_turn_stores_agent_thought() -> None:
    h = Harness()
    await h.service.explain_turn(
        pub.ExplainTurnRequest(
            session_id=h.session_id,
            t_ms=700,
            agent=ThoughtAgent.TECHNICAL,
            agent_text="What is the complexity?",
            phase=Phase.DSA,
            recent_transcript="...",
        )
    )
    await _settle()
    assert h.agents.explain_inputs[0].agent is AgentId.TECHNICAL
    stored = await h.thoughts.list_for_session(h.session_id)
    assert [e.kind for e in stored] == ["probe"]


async def test_explain_turn_skips_evaluator() -> None:
    h = Harness()
    await h.service.explain_turn(
        pub.ExplainTurnRequest(
            session_id=h.session_id,
            t_ms=0,
            agent=ThoughtAgent.EVALUATOR,
            agent_text="x",
            phase=Phase.DSA,
            recent_transcript="",
        )
    )
    assert h.agents.explain_inputs == []


async def test_word_codec_roundtrip_via_facade() -> None:
    h = Harness()
    words = [
        pub.Word(word="hello", start_ms=100, end_ms=400, confidence=0.5),
        pub.Word(word="world", start_ms=500, end_ms=900, confidence=1.0),
    ]
    blob = h.service.encode_words(words, base_ms=100)
    back = h.service.decode_words(blob, "hello world", base_ms=100)
    assert [(w.word, w.start_ms, w.end_ms) for w in back] == [
        ("hello", 100, 400),
        ("world", 500, 900),
    ]


# --- X-Ray report -----------------------------------------------------------------------


async def test_report_pending_until_generation_starts() -> None:
    """The report row exists as pending as soon as start_report returns."""
    h = Harness()
    await h.service.start_report(_report_request(h))
    assert h.reports.rows[h.session_id].status is JobStatus.PENDING
    await _settle()
    assert h.reports.rows[h.session_id].status is JobStatus.READY


async def test_report_completes_ready_and_publishes_event() -> None:
    """FR-XRAY-1..3: deterministic metrics, six-axis radar, annotated transcript; ReportReady."""
    h = Harness()
    await h.service.score_turn(_score_request(h, seq=2, end_ms=9000))
    await h.service.start_report(_report_request(h))
    await _settle()
    record = h.reports.rows[h.session_id]
    assert record.status is JobStatus.READY
    assert record.metrics is not None
    assert record.metrics.filler_count == 2  # "Um" and "Basically"
    assert record.radar is not None
    assert [a.axis for a in record.radar.axes] == list(RADAR_AXES)
    assert record.radar.baseline_label == "amazon profile"
    assert record.radar.axes[0].baseline == pytest.approx(0.7)
    assert record.narrative is not None
    assert record.narrative.summary == "LLM summary"
    assert record.annotated_transcript is not None
    candidate = record.annotated_transcript[1]
    assert candidate.color is not None
    assert [e.status for e in h.ready_events] == [JobStatus.READY]


async def test_report_uses_fallback_narrative_when_llm_fails() -> None:
    """FR-XRAY-5: LLM failure still yields a ready report with a deterministic narrative."""
    h = Harness()
    h.agents.narrative_error = RuntimeError("provider down")
    await h.service.start_report(_report_request(h))
    await _settle()
    record = h.reports.rows[h.session_id]
    assert record.status is JobStatus.READY
    assert record.narrative is not None
    assert "without the narrative model" in record.narrative.summary
    assert record.radar is not None
    assert len(record.radar.axes) == 6
    assert [e.status for e in h.ready_events] == [JobStatus.READY]


async def test_report_completes_within_deadline_when_llm_hangs() -> None:
    """FR-XRAY-5: a hanging LLM is cut off by the deadline and the fallback is used."""
    h = Harness(deadline_s=0.3)
    h.agents.narrative_delay_s = 10.0
    started = time.monotonic()
    await h.service.start_report(_report_request(h))
    await _settle()
    elapsed = time.monotonic() - started
    assert elapsed < 3.0
    record = h.reports.rows[h.session_id]
    assert record.status is JobStatus.READY
    assert record.narrative is not None
    assert "without the narrative model" in record.narrative.summary


async def test_unexpected_failure_marks_report_failed_and_still_publishes() -> None:
    h = Harness()
    h.baselines.error = RuntimeError("corpus unavailable")
    await h.service.start_report(_report_request(h))
    await _settle()
    assert h.reports.rows[h.session_id].status is JobStatus.FAILED
    assert [e.status for e in h.ready_events] == [JobStatus.FAILED]


async def test_history_incomplete_flag_is_persisted() -> None:
    h = Harness()
    await h.service.start_report(_report_request(h, history_incomplete=True))
    await _settle()
    assert h.reports.rows[h.session_id].history_incomplete is True


async def test_report_status_reports_pending_then_ready() -> None:
    h = Harness()
    assert await h.service.report_status(h.session_id) is None
    await h.service.start_report(_report_request(h))
    await _settle()
    assert await h.service.report_status(h.session_id) is JobStatus.READY


# --- ownership and read use cases --------------------------------------------------------


async def test_owner_gets_pending_view_when_no_report_row() -> None:
    h = Harness()
    view = await h.service.get_report(h.user_id, h.session_id)
    assert isinstance(view, ReportView)
    assert view.status is JobStatus.PENDING
    assert view.metrics is None


async def test_other_user_gets_not_found_for_report() -> None:
    """Ownership: user B gets 404 for user A's report."""
    h = Harness()
    with pytest.raises(NotFoundError):
        await h.service.get_report(UserId(new_id()), h.session_id)


async def test_other_user_gets_not_found_for_ghost() -> None:
    h = Harness()
    with pytest.raises(NotFoundError):
        await h.service.get_ghost(UserId(new_id()), h.session_id)


async def test_unknown_session_is_not_found() -> None:
    h = Harness()
    with pytest.raises(NotFoundError):
        await h.service.get_report(h.user_id, SessionId(new_id()))


async def test_ghost_returns_thoughts_transcript_and_moment() -> None:
    """FR-GHOST-1 / FR-GHOST-2: transcript + thought events + moment_of_loss_t_ms for jumping."""
    h = Harness()
    # quality of this turn is 0.72, so a previous 0.99 is a 0.27 drop (> 0.25 threshold)
    await h.service.score_turn(_score_request(h, seq=2, previous_quality=0.99, end_ms=8000))
    await h.service.start_report(_report_request(h))
    await _settle()
    ghost = await h.service.get_ghost(h.user_id, h.session_id)
    assert [e.kind for e in ghost.thought_events] == ["quality_drop"]
    assert len(ghost.transcript) == 2
    # only one scored candidate turn, so there is no consecutive pair to compare
    assert ghost.moment_of_loss_t_ms is None


async def test_ghost_before_report_is_empty_but_available() -> None:
    h = Harness()
    ghost = await h.service.get_ghost(h.user_id, h.session_id)
    assert ghost.transcript == []
    assert ghost.thought_events == []
    assert ghost.moment_of_loss_t_ms is None


async def test_create_share_requires_ready_report() -> None:
    """Share before the report is ready is a conflict (409)."""
    h = Harness()
    with pytest.raises(ConflictError):
        await h.service.create_share(h.user_id, h.session_id)


async def test_create_share_is_idempotent_and_url_uses_frontend() -> None:
    """FR-XRAY-6 / SECURITY.md §1: 128-bit token, URL = FRONTEND_URL + /share/<token>."""
    h = Harness()
    await h.service.start_report(_report_request(h))
    await _settle()
    first = await h.service.create_share(h.user_id, h.session_id)
    second = await h.service.create_share(h.user_id, h.session_id)
    assert first.url == second.url
    token = first.url.rsplit("/share/", 1)[1]
    assert first.url == f"https://app.example.test/share/{token}"
    assert len(token) == 22  # token_urlsafe(16)
    assert first.shared_at == second.shared_at


async def test_revoke_share_makes_token_unresolvable() -> None:
    h = Harness()
    await h.service.start_report(_report_request(h))
    await _settle()
    share = await h.service.create_share(h.user_id, h.session_id)
    token = share.url.rsplit("/", 1)[1]
    await h.service.revoke_share(h.user_id, h.session_id)
    with pytest.raises(NotFoundError):
        await h.service.get_shared_report(token)


async def test_shared_report_exposes_first_name_only() -> None:
    """NFR-PRIV-1: the public view carries the first name, no user id or contact details."""
    h = Harness()
    await h.service.start_report(_report_request(h))
    await _settle()
    share = await h.service.create_share(h.user_id, h.session_id)
    token = share.url.rsplit("/", 1)[1]
    view = await h.service.get_shared_report(token)
    dumped = view.model_dump(mode="json")
    assert view.candidate_first_name == "Asha"
    assert str(h.user_id) not in str(dumped)
    assert "email" not in dumped
    assert "user_id" not in dumped


async def test_only_owner_can_revoke_share() -> None:
    h = Harness()
    with pytest.raises(NotFoundError):
        await h.service.revoke_share(UserId(new_id()), h.session_id)
