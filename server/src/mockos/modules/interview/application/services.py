"""InterviewService: implements ``InterviewFacade`` and the API use cases.

Audio-path methods are synchronous and touch only the in-memory ``SessionRuntime``. Persistence,
scoring and reports are scheduled with ``fire_and_forget``. Registry admission and release are
synchronous and happen before any ``await``, so concurrent attach/end/time-limit/disconnect paths
cannot double-admit or double-finish a session.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timedelta
from uuid import UUID

from mockos.modules.agents.application.public import (
    AgentsFacade,
    ChatMessage,
    PromptContext,
    Turn,
)
from mockos.modules.code_exec.application.public import (
    CodeExecFacade,
    ProblemCriteria,
    SubmissionSummary,
)
from mockos.modules.corpus.application.public import (
    CorpusFacade,
    QAPair,
    RetrievalQuery,
    SessionIngestRequest,
)
from mockos.modules.evaluation.application.public import (
    EvaluationFacade,
    ExplainTurnRequest,
    ReportRequest,
    ReportTurn,
    ScoreTurnRequest,
    ThoughtKindDto,
    ThoughtRecord,
    Word,
)
from mockos.modules.identity.application.public import CandidateContext, IdentityFacade
from mockos.modules.interview.application.catalog import (
    MODE_DISPLAY,
    PHASE_GOALS,
    ROUND_TYPE,
)
from mockos.modules.interview.application.config import InterviewConfig
from mockos.modules.interview.application.dtos import (
    ActiveCountDto,
    CompanyInfoDto,
    CreatedSessionDto,
    LatencyStatsDto,
    ModeInfoDto,
    ModesDto,
    ResumedSessionDto,
    SessionDetailDto,
    SessionLatencyDto,
    SessionPageDto,
    SessionSummaryDto,
    TranscriptDto,
    TranscriptSegmentDto,
)
from mockos.modules.interview.application.errors import (
    AccessExpiredError,
    DailyLimitReachedError,
    MaintenanceError,
    ProfileRequiredError,
    ResumeNotAllowedError,
    SessionNotLiveError,
    SessionStateError,
)
from mockos.modules.interview.application.ports import (
    CheckpointRecord,
    CheckpointRepository,
    IceServerProvider,
    SessionRecord,
    SessionRepository,
    TranscriptRepository,
    TranscriptRow,
)
from mockos.modules.interview.application.public import (
    AgentTurnPlan,
    HistoryMessage,
    LiveSession,
    Route,
    SessionAccess,
    TranscriptAppend,
    TurnLatency,
    TurnSignals,
    WordTiming,
)
from mockos.modules.interview.application.registry import Clock, SessionRegistry, SessionRuntime
from mockos.modules.interview.application.write_behind import (
    RepositoryPersister,
    WriteBehindQueue,
)
from mockos.modules.interview.domain.budget import TurnBudget
from mockos.modules.interview.domain.latency import percentile, speculation_hit_rate
from mockos.modules.interview.domain.models import (
    CachedQuestion,
    CodeResultSummary,
    InterviewState,
    ModePlan,
)
from mockos.modules.interview.domain.modes import (
    InvalidModeError,
    PhaseSpec,
    build_plan,
)
from mockos.modules.interview.domain.phases import (
    apply_transition,
    effective_phase_index,
    phase_time_left_ms,
)
from mockos.modules.interview.domain.router import RouteDecision, RouterSignals, decide_next_speaker
from mockos.modules.interview.domain.rules import (
    can_stress_interrupt,
    stress_still_warranted,
)
from mockos.shared.clock import SessionClock, utc_now
from mockos.shared.errors import (
    ConflictError,
    InvalidRequestError,
    NotFoundError,
)
from mockos.shared.events import (
    AccountDeleted,
    CodeEvaluated,
    EventBus,
    PhaseChanged,
    ReportReady,
    SessionEnded,
    SessionEnding,
    SessionInterrupted,
    SessionStarted,
    TurnScored,
)
from mockos.shared.tasks import fire_and_forget
from mockos.shared.types import (
    AgentId,
    Branch,
    Difficulty,
    EndReason,
    FocusTopic,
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

logger = logging.getLogger(__name__)

HISTORY_EXPLAIN_TURNS = 6


class _PendingIngest:
    __slots__ = ("branch", "company_slug", "qa_pairs", "user_id")

    def __init__(
        self,
        user_id: UserId,
        company_slug: str | None,
        branch: Branch,
        qa_pairs: list[QAPair],
    ) -> None:
        self.user_id = user_id
        self.company_slug = company_slug
        self.branch = branch
        self.qa_pairs = qa_pairs


def _encode_cursor(created_at: datetime, session_id: UUID) -> str:
    raw = f"{created_at.isoformat()}|{session_id}".encode()
    return base64.urlsafe_b64encode(raw).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        created, _, sid = raw.partition("|")
        return datetime.fromisoformat(created), UUID(sid)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise InvalidRequestError("invalid cursor") from exc


def _latency_stats(records: Sequence[TurnLatency]) -> dict[str, object]:
    samples = [r.first_audio_ms - r.eot_ms for r in records if r.first_audio_ms is not None]
    samples = [max(0, s) for s in samples]
    attempts = [r for r in records if r.eager_eot_ms is not None]
    hits = sum(1 for r in attempts if r.speculation_hit)
    return {
        "turns": len(records),
        "p50_ms": percentile(samples, 50),
        "p95_ms": percentile(samples, 95),
        "speculation_hit_rate": speculation_hit_rate(hits, len(attempts)),
        "speculation_hits": hits,
        "speculation_attempts": len(attempts),
        "samples_ms": samples,
    }


def _as_int(value: object) -> int:
    return value if isinstance(value, int) else 0


def _int_list(value: object) -> list[int]:
    if not isinstance(value, list):
        return []
    return [int(v) for v in value if isinstance(v, int | float)]


def _to_eval_words(words: Sequence[WordTiming]) -> list[Word]:
    return [
        Word(word=w.word, start_ms=w.start_ms, end_ms=w.end_ms, confidence=w.confidence)
        for w in words
    ]


class InterviewService:
    def __init__(
        self,
        *,
        config: InterviewConfig,
        sessions: SessionRepository,
        checkpoints: CheckpointRepository,
        transcripts: TranscriptRepository,
        agents: AgentsFacade,
        code_exec: CodeExecFacade,
        corpus: CorpusFacade,
        evaluation: EvaluationFacade,
        identity: IdentityFacade,
        ice: IceServerProvider,
        bus: EventBus,
        wall_clock: Callable[[], datetime] = utc_now,
        clock_factory: Callable[[int], Clock] = SessionClock,
        registry: SessionRegistry | None = None,
        grace_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        limit_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._cfg = config
        self._sessions = sessions
        self._checkpoints = checkpoints
        self._transcripts = transcripts
        self._agents = agents
        self._code_exec = code_exec
        self._corpus = corpus
        self._evaluation = evaluation
        self._identity = identity
        self._ice = ice
        self._bus = bus
        self._now = wall_clock
        self._clock_factory = clock_factory
        self._grace_sleep = grace_sleep
        self._limit_sleep = limit_sleep
        self._registry = registry or SessionRegistry(
            config.max_concurrent_sessions, config.capacity_retry_after_s
        )
        self._queue = WriteBehindQueue(
            persister=RepositoryPersister(sessions, checkpoints, transcripts, evaluation),
            bus=bus,
            max_items=config.write_behind_buffer_max,
            retry_s=config.write_behind_retry_s,
        )
        self._ending: set[SessionId] = set()
        self._pending_ingest: dict[SessionId, _PendingIngest] = {}

    # ================================================================================
    # process lifecycle
    # ================================================================================
    def start(self) -> None:
        """Start the write-behind drain loop (call from bootstrap startup)."""
        fire_and_forget(self._queue.run_forever(), name="interview.write_behind")

    async def flush_writes(self) -> bool:
        """Persist everything queued now (tests, end of session). True when the queue is empty."""
        return await self._queue.flush_once()

    def stop(self) -> None:
        self._queue.stop()

    async def startup_recovery(self) -> int:
        """Mark sessions left ``active`` by a crash as ``interrupted`` (ARCHITECTURE.md §2.3)."""
        count = await self._sessions.mark_stale_active_interrupted()
        if count:
            logger.warning("marked %d stale active interview sessions interrupted", count)
        return count

    async def sweep_retention(self) -> int:
        """Delete checkpoints of sessions that ended more than CHECKPOINT_RETENTION_DAYS ago."""
        cutoff = self._now() - timedelta(days=self._cfg.checkpoint_retention_days)
        return await self._checkpoints.delete_for_sessions_ended_before(cutoff)

    # ================================================================================
    # API use cases
    # ================================================================================
    async def list_modes(self) -> ModesDto:
        companies = await self._corpus.list_companies()
        modes = []
        for mode, display in MODE_DISPLAY.items():
            focus = FocusTopic.DSA if mode == InterviewMode.FOCUS else None
            plan = build_plan(mode, branch=Branch.CS, focus_topic=focus)
            modes.append(
                ModeInfoDto(
                    mode=mode,
                    label=display.label,
                    agents=sorted(plan.agents, key=str),
                    min_minutes=display.min_minutes,
                    max_minutes=display.max_minutes,
                    focus_topics=list(FocusTopic) if mode == InterviewMode.FOCUS else [],
                    requires_company=display.requires_company,
                )
            )
        return ModesDto(
            modes=modes,
            companies=[
                CompanyInfoDto(
                    slug=c.slug,
                    name=c.name,
                    tracks=c.tracks,
                    branches=c.profile.branches,
                )
                for c in companies
            ],
            branches=list(Branch),
        )

    async def create_session(
        self,
        user_id: UserId,
        *,
        mode: InterviewMode,
        branch: Branch,
        company_slug: str | None,
        focus_topic: FocusTopic | None,
    ) -> CreatedSessionDto:
        self._ensure_not_maintenance()
        self._registry.check_admissible(user_id)
        ctx = await self._candidate(user_id)
        if not (ctx.has_access or ctx.is_admin):
            raise AccessExpiredError()
        now = self._now()
        if not ctx.is_admin:
            used = await self._sessions.count_created_since(user_id, now - timedelta(days=1))
            if used >= self._cfg.sessions_per_user_per_day:
                raise DailyLimitReachedError("daily session limit reached")

        company_phases: list[PhaseSpec] | None = None
        if mode == InterviewMode.COMPANY and company_slug is None:
            raise InvalidRequestError("company_slug is required for company mode")
        if company_slug is not None:
            company = await self._corpus.get_company(company_slug)
            if company is None:
                raise InvalidRequestError("unknown company_slug")
            if company.profile.phase_plan and mode == InterviewMode.COMPANY:
                company_phases = [
                    PhaseSpec(phase=p.phase, owner=p.owner, minutes=p.minutes)
                    for p in company.profile.phase_plan
                ]
        try:
            plan = build_plan(
                mode,
                branch=branch,
                focus_topic=focus_topic,
                company_phases=company_phases,
            )
        except InvalidModeError as exc:
            raise InvalidRequestError(str(exc)) from exc

        session_id = SessionId(new_id())
        record = SessionRecord(
            id=session_id,
            user_id=user_id,
            mode=mode,
            focus_topic=focus_topic if mode == InterviewMode.FOCUS else None,
            company_slug=company_slug,
            branch=branch,
            status=SessionStatus.CREATED,
            config=self._config_snapshot(plan),
            started_at=None,
            ended_at=None,
            duration_ms=None,
            latency_stats=None,
            corpus_eligible=ctx.corpus_consent,
            created_at=now,
        )
        await self._sessions.insert(record)
        return CreatedSessionDto(
            session_id=session_id,
            ice_servers=self._ice.ice_servers_for(session_id),
            expires_at=now + timedelta(seconds=self._cfg.turn_ttl_s),
        )

    async def resume_session(self, user_id: UserId, session_id: SessionId) -> ResumedSessionDto:
        self._ensure_not_maintenance()
        record = await self._owned(user_id, session_id)
        runtime = await self._resume_runtime(record)
        return ResumedSessionDto(
            session_id=session_id,
            ice_servers=self._ice.ice_servers_for(session_id),
            expires_at=self._now() + timedelta(seconds=self._cfg.turn_ttl_s),
            resumed_from_ms=runtime.state.last_ms,
        )

    async def end_owned_session(self, user_id: UserId, session_id: SessionId) -> SessionDetailDto:
        record = await self._owned(user_id, session_id)
        if record.status in (SessionStatus.ENDED, SessionStatus.FAILED):
            raise SessionStateError("session has already ended")
        if record.status == SessionStatus.CREATED and self._registry.get(session_id) is None:
            raise SessionNotLiveError("session has not started")
        await self.end_session(session_id, EndReason.USER)
        return await self.get_session(user_id, session_id)

    async def list_sessions(
        self, user_id: UserId, limit: int, cursor: str | None
    ) -> SessionPageDto:
        after = _decode_cursor(cursor) if cursor else None
        rows = await self._sessions.list_page(user_id, limit + 1, after)
        page = rows[:limit]
        next_cursor = None
        if len(rows) > limit and page:
            last = page[-1]
            next_cursor = _encode_cursor(last.created_at, last.id)
        items = [
            SessionSummaryDto(
                id=r.id,
                mode=r.mode,
                company_slug=r.company_slug,
                branch=r.branch,
                status=r.status,
                created_at=r.created_at,
                duration_ms=r.duration_ms,
            )
            for r in page
        ]
        return SessionPageDto(items=items, next_cursor=next_cursor)

    async def get_session(self, user_id: UserId, session_id: SessionId) -> SessionDetailDto:
        record = await self._owned(user_id, session_id)
        runtime = self._registry.get(session_id)
        checkpoint = await self._checkpoints.get(session_id)
        phase: Phase | None = None
        if runtime is not None:
            phase = runtime.state.phase
        elif checkpoint is not None:
            phase = InterviewState.model_validate(checkpoint.state).phase
        expires_at = None
        if record.started_at is not None:
            expires_at = record.started_at + timedelta(milliseconds=self._time_limit_of(record))
        return SessionDetailDto(
            id=record.id,
            mode=record.mode,
            focus_topic=record.focus_topic,
            company_slug=record.company_slug,
            branch=record.branch,
            status=record.status,
            phase=phase,
            created_at=record.created_at,
            started_at=record.started_at,
            ended_at=record.ended_at,
            duration_ms=record.duration_ms,
            expires_at=expires_at,
            can_resume=self._can_resume(record, checkpoint),
        )

    async def get_transcript(self, user_id: UserId, session_id: SessionId) -> TranscriptDto:
        record = await self._owned(user_id, session_id)
        if self._registry.get(session_id) is not None or record.status in (
            SessionStatus.CREATED,
            SessionStatus.ACTIVE,
        ):
            raise SessionStateError("transcript is available after the session ends")
        rows = await self._transcripts.list_for_session(session_id)
        return TranscriptDto(
            session_id=session_id,
            segments=[
                TranscriptSegmentDto(
                    seq=r.seq,
                    speaker=r.speaker,
                    text=r.text,
                    start_ms=r.start_ms,
                    end_ms=r.end_ms,
                    interrupted=r.interrupted,
                    phase=r.phase,
                )
                for r in rows
            ],
        )

    async def delete_session(self, user_id: UserId, session_id: SessionId) -> None:
        await self._owned(user_id, session_id)
        if self._registry.get(session_id) is not None:
            raise SessionStateError("end the session before deleting it")
        await self._sessions.delete(session_id)

    async def latency_stats(self, limit: int) -> LatencyStatsDto:
        records = await self._sessions.list_recent(limit)
        items: list[SessionLatencyDto] = []
        pooled: list[int] = []
        hits = attempts = 0
        for record in records:
            stats = record.latency_stats
            if not stats:
                continue
            samples = _int_list(stats.get("samples_ms"))
            pooled.extend(samples)
            s_hits = _as_int(stats.get("speculation_hits"))
            s_attempts = _as_int(stats.get("speculation_attempts"))
            hits += s_hits
            attempts += s_attempts
            items.append(
                SessionLatencyDto(
                    session_id=record.id,
                    created_at=record.created_at,
                    turns=_as_int(stats.get("turns")),
                    p50_ms=percentile(samples, 50),
                    p95_ms=percentile(samples, 95),
                    speculation_hit_rate=speculation_hit_rate(s_hits, s_attempts),
                )
            )
        return LatencyStatsDto(
            sessions=len(items),
            p50_ms=percentile(pooled, 50),
            p95_ms=percentile(pooled, 95),
            speculation_hit_rate=speculation_hit_rate(hits, attempts),
            items=items,
        )

    async def capacity_status(self) -> ActiveCountDto:
        return ActiveCountDto(
            active=self._registry.active_count, capacity=self._cfg.max_concurrent_sessions
        )

    # ================================================================================
    # InterviewFacade: authorization / lookups / lifecycle
    # ================================================================================
    async def get_session_access(self, session_id: SessionId) -> SessionAccess | None:
        record = await self._sessions.get(session_id)
        if record is None:
            return None
        runtime = self._registry.get(session_id)
        phase = runtime.state.phase if runtime is not None else None
        session_ms = runtime.clock.now_ms() if runtime is not None else None
        return SessionAccess(
            session_id=session_id,
            user_id=record.user_id,
            status=record.status,
            mode=record.mode,
            company_slug=record.company_slug,
            branch=record.branch,
            phase=phase,
            session_ms=session_ms,
            created_at=record.created_at,
            corpus_eligible=record.corpus_eligible,
            claimed_complexity=runtime.claimed_complexity if runtime is not None else None,
        )

    async def attach_pipeline(self, session_id: SessionId, user_id: UserId) -> LiveSession:
        existing = self._registry.get(session_id)
        if existing is not None:
            if existing.user_id != user_id:
                raise NotFoundError("session not found")
            self._mark_connected(existing)
            return self._live_dto(existing, resumed_from_ms=0)
        record = await self._owned(user_id, session_id)
        if record.status == SessionStatus.CREATED:
            runtime = await self._start_runtime(record)
            return self._live_dto(runtime, resumed_from_ms=0)
        if record.status == SessionStatus.INTERRUPTED:
            runtime = await self._resume_runtime(record)
            return self._live_dto(runtime, resumed_from_ms=runtime.state.last_ms)
        raise SessionStateError(f"session is {record.status.value}")

    async def end_session(self, session_id: SessionId, reason: EndReason) -> None:
        if session_id in self._ending:
            return
        self._ending.add(session_id)
        try:
            await self._finish(session_id, reason)
        finally:
            self._ending.discard(session_id)

    async def on_transport_disconnected(self, session_id: SessionId) -> None:
        runtime = self._registry.get(session_id)
        if runtime is None:
            return
        runtime.transport_connected = False
        self._cancel(runtime.disconnect_task)
        runtime.disconnect_task = fire_and_forget(
            self._after_disconnect(runtime), name="interview.reconnect_grace"
        )

    async def on_transport_connected(self, session_id: SessionId) -> None:
        runtime = self._registry.get(session_id)
        if runtime is not None:
            self._mark_connected(runtime)

    async def active_session_count(self) -> int:
        return self._registry.active_count

    # ================================================================================
    # InterviewFacade: audio path (synchronous, in-memory)
    # ================================================================================
    def decide_next_speaker(self, session_id: SessionId, signals: TurnSignals) -> Route:
        runtime = self._live(session_id)
        decision = decide_next_speaker(
            runtime.state.snapshot(),
            RouterSignals(
                now_ms=signals.now_ms,
                handoff_to=signals.handoff_to,
                silence_ms=signals.silence_ms,
            ),
            self._cfg.rules,
        )
        return self._route_from(decision)

    def commit_route(self, session_id: SessionId, route: Route, now_ms: int) -> AgentTurnPlan:
        runtime = self._live(session_id)
        st = runtime.state
        new_index = effective_phase_index(st.snapshot(), now_ms)
        if new_index != st.phase_index:
            new_phase = apply_transition(st, new_index, now_ms)
            if new_phase is not None:
                self._on_phase_entered(runtime, new_phase, now_ms)

        agent = AgentId(route.agent)
        code_block: str | None = None
        if agent == AgentId.STRESS:
            st.stress_applied = True
        st.stress_deferred = False
        if agent == AgentId.TECHNICAL and st.pending_code_result is not None:
            code_block = st.pending_code_result.summary_block
            st.pending_code_result = None
        st.active_agent = agent
        self._record_route_thought(runtime, agent, route, now_ms)

        persona = self._agents.get_persona(agent)
        snap = st.snapshot()
        ctx = PromptContext(
            agent=agent,
            mode=runtime.mode,
            company_name=runtime.company_name,
            branch=runtime.branch,
            panel_size=len(snap.plan.agents),
            phase=st.phase,
            phase_time_left_ms=phase_time_left_ms(snap, now_ms),
            phase_goal=PHASE_GOALS[st.phase],
            candidate_profile=st.candidate_profile,
            rag_snippets=[q.prompt for q in st.upcoming_questions[: self._cfg.rag_max_snippets]],
            code_result_block=code_block,
        )
        system_prompt = self._agents.build_system_prompt(ctx)
        history = self._agents.build_history(self._recent_turns(runtime))
        return AgentTurnPlan(
            agent=agent,
            system_prompt=system_prompt,
            voice_id=persona.voice_id,
            pose=route.pose,
            history=[_history_message(m) for m in history],
        )

    def append_transcript(self, session_id: SessionId, segment: TranscriptAppend) -> int:
        runtime = self._live(session_id)
        st = runtime.state
        seq = runtime.next_seq
        runtime.next_seq += 1
        st.turn_seq = runtime.next_seq
        words_blob: bytes | None = None
        if segment.speaker == Speaker.CANDIDATE and segment.words:
            words_blob = self._evaluation.encode_words(
                _to_eval_words(segment.words), base_ms=segment.start_ms
            )
        row = TranscriptRow(
            seq=seq,
            speaker=segment.speaker,
            text=segment.text,
            start_ms=segment.start_ms,
            end_ms=segment.end_ms,
            interrupted=segment.interrupted,
            phase=st.phase,
            words=words_blob,
        )
        runtime.segments.append(row)
        st.phase_turns += 1
        st.last_ms = max(st.last_ms, segment.end_ms)

        if segment.speaker == Speaker.CANDIDATE:
            runtime.barge_in_active = False
            st.silence_started_at_ms = None
            self._schedule_scoring(runtime, row, segment.words)
        else:
            agent = AgentId(segment.speaker.value)
            if not segment.interrupted and agent != AgentId.STRESS:
                st.stress_applied = False  # reset only after a non-stress agent completes a turn
            st.active_agent = agent
            st.silence_started_at_ms = segment.end_ms
            runtime.last_agent = (agent, segment.text)
            self._schedule_explain(runtime, row)

        self._queue.enqueue_transcript(session_id, row)
        self._queue.enqueue_checkpoint(self._checkpoint(runtime))
        return seq

    def record_barge_in(self, session_id: SessionId, now_ms: int) -> None:
        runtime = self._registry.get(session_id)
        if runtime is not None:
            runtime.barge_in_active = True

    def can_stress_interrupt(
        self, session_id: SessionId, candidate_speaking_ms: int, now_ms: int
    ) -> bool:
        runtime = self._live(session_id)
        return can_stress_interrupt(
            runtime.state.snapshot(),
            self._cfg.rules,
            now_ms=now_ms,
            candidate_speaking_ms=candidate_speaking_ms,
            barge_in_active=runtime.barge_in_active,
        )

    def stress_still_warranted(self, session_id: SessionId) -> bool:
        runtime = self._live(session_id)
        return stress_still_warranted(
            runtime.state.snapshot(), self._cfg.rules, now_ms=runtime.clock.now_ms()
        )

    def record_stress_deferred(self, session_id: SessionId, now_ms: int) -> None:
        runtime = self._live(session_id)
        runtime.state.stress_deferred = True
        self._thought(
            runtime,
            agent=ThoughtAgent.STRESS,
            kind="interrupt_deferred",
            trigger="candidate_barge_in",
            reasoning="Stress interrupt deferred: candidate is speaking.",
            t_ms=now_ms,
            metrics={"comfort_at_trigger": runtime.state.comfort_level},
        )

    def set_editor_focus(self, session_id: SessionId, focused: bool) -> None:
        runtime = self._registry.get(session_id)
        if runtime is not None:
            runtime.state.editor_focused = focused

    def time_left_ms(self, session_id: SessionId, now_ms: int) -> int:
        runtime = self._live(session_id)
        return max(0, runtime.time_limit_ms - now_ms)

    def last_agent_utterance(self, session_id: SessionId) -> tuple[AgentId, str] | None:
        runtime = self._registry.get(session_id)
        return None if runtime is None else runtime.last_agent

    def record_turn_latency(self, session_id: SessionId, record: TurnLatency) -> None:
        runtime = self._registry.get(session_id)
        if runtime is not None:
            runtime.latencies.append(record)

    def add_usage(self, session_id: SessionId, llm_tokens: int, tts_chars: int) -> None:
        runtime = self._registry.get(session_id)
        if runtime is None:
            return
        if runtime.budget.add(llm_tokens=llm_tokens, tts_chars=tts_chars):
            runtime.state.force_closing = True
            logger.warning("session budget exceeded; moving to closing at next turn")

    def signal_topic_exhausted(self, session_id: SessionId) -> None:
        runtime = self._registry.get(session_id)
        if runtime is not None:
            runtime.state.topic_exhausted = True

    # ================================================================================
    # InterviewFacade: background / event-driven
    # ================================================================================
    async def inject_code_result(
        self, session_id: SessionId, submission_id: UUID, summary_block: str
    ) -> None:
        runtime = self._registry.get(session_id)
        if runtime is None:
            return
        runtime.state.pending_code_result = CodeResultSummary(
            submission_id=submission_id, summary_block=summary_block
        )

    async def apply_turn_score(
        self, session_id: SessionId, seq: int, quality: float, comfort: float
    ) -> None:
        runtime = self._registry.get(session_id)
        if runtime is None:
            return
        if runtime.state.record_score(seq, quality, comfort):
            runtime.quality_by_seq[seq] = quality

    # --- event handlers (subscribed in bootstrap) -------------------------------------
    async def handle_code_evaluated(self, event: CodeEvaluated) -> None:
        await self.inject_code_result(event.session_id, event.submission_id, event.llm_summary)

    async def handle_turn_scored(self, event: TurnScored) -> None:
        await self.apply_turn_score(event.session_id, event.seq, event.quality, event.comfort)

    async def handle_account_deleted(self, event: AccountDeleted) -> None:
        """Deleting the account cascades the session rows: stop any live session and drop its
        queued writes, so they cannot fail and retry forever (write-behind head-of-line stall)."""
        for runtime in self._registry.runtimes():
            if runtime.user_id != event.user_id:
                continue
            self._registry.release(runtime.session_id)
            self._cancel_timers(runtime)
            self._queue.discard_session(runtime.session_id)
            self._pending_ingest.pop(runtime.session_id, None)
            self._bus.publish(
                SessionEnded(
                    session_id=runtime.session_id,
                    user_id=event.user_id,
                    reason=EndReason.ERROR,
                    at=self._now(),
                )
            )

    async def handle_report_ready(self, event: ReportReady) -> None:
        pending = self._pending_ingest.pop(event.session_id, None)
        if pending is None or event.status != JobStatus.READY or not pending.qa_pairs:
            return
        # Consent is snapshotted at session start; a withdrawal still stops ingestion (FR-ACC-3).
        ctx = await self._identity.get_candidate_context(pending.user_id)
        if ctx is None or not ctx.corpus_consent:
            return
        if pending.company_slug is None:
            verified = False
        else:
            placed = ctx.placed_company
            verified = (
                placed is not None
                and placed.strip().lower() == pending.company_slug.strip().lower()
            )
        await self._corpus.ingest_session(
            SessionIngestRequest(
                company_slug=pending.company_slug,
                branch=pending.branch,
                qa_pairs=pending.qa_pairs,
                verified=verified,
            )
        )

    # ================================================================================
    # internals: lifecycle
    # ================================================================================
    def _ensure_not_maintenance(self) -> None:
        if self._cfg.maintenance_mode:
            raise MaintenanceError()

    async def _candidate(self, user_id: UserId) -> CandidateContext:
        ctx = await self._identity.get_candidate_context(user_id)
        if ctx is None:
            raise ProfileRequiredError()
        return ctx

    async def _owned(self, user_id: UserId, session_id: SessionId) -> SessionRecord:
        record = await self._sessions.get(session_id)
        if record is None or record.user_id != user_id:
            raise NotFoundError("session not found")
        return record

    def _live(self, session_id: SessionId) -> SessionRuntime:
        runtime = self._registry.get(session_id)
        if runtime is None:
            raise SessionNotLiveError("session is not live")
        return runtime

    def _time_limit_of(self, record: SessionRecord) -> int:
        plan = ModePlan.model_validate(record.config["plan"])
        return plan.time_limit_ms

    def _can_resume(self, record: SessionRecord, checkpoint: CheckpointRecord | None) -> bool:
        if record.status != SessionStatus.INTERRUPTED or checkpoint is None:
            return False
        return self._checkpoint_fresh(checkpoint)

    def _checkpoint_fresh(self, checkpoint: CheckpointRecord) -> bool:
        age = (self._now() - checkpoint.updated_at).total_seconds()
        return age <= self._cfg.resume_max_checkpoint_age_s

    def _config_snapshot(self, plan: ModePlan) -> dict[str, object]:
        return {
            "plan": plan.model_dump(mode="json"),
            "time_limit_ms": plan.time_limit_ms,
            "thresholds": self._cfg.rules.model_dump(mode="json"),
            "comfort_alpha": self._cfg.comfort_alpha,
            "budgets": {
                "llm_tokens": self._cfg.llm_token_budget,
                "tts_chars": self._cfg.tts_char_budget,
            },
            "models": dict(self._cfg.models),
        }

    def _new_runtime(
        self,
        record: SessionRecord,
        state: InterviewState,
        *,
        offset_ms: int,
        next_seq: int,
        company_name: str | None,
        company_difficulty: Difficulty | None,
    ) -> SessionRuntime:
        plan = state.plan
        budget = TurnBudget(
            llm_token_limit=self._cfg.llm_token_budget,
            tts_char_limit=self._cfg.tts_char_budget,
        )
        runtime = SessionRuntime(
            session_id=record.id,
            user_id=record.user_id,
            mode=record.mode,
            branch=record.branch,
            state=state,
            clock=self._clock_factory(offset_ms),
            time_limit_ms=plan.time_limit_ms,
            budget=budget,
            next_seq=next_seq,
            company_name=company_name,
            company_difficulty=company_difficulty,
        )
        return runtime

    async def _company_info(self, slug: str | None) -> tuple[str | None, Difficulty | None]:
        if slug is None:
            return None, None
        company = await self._corpus.get_company(slug)
        if company is None:
            return None, None
        return company.name, company.profile.difficulty

    async def _start_runtime(self, record: SessionRecord) -> SessionRuntime:
        self._registry.reserve(record.id, record.user_id)
        now = self._now()
        try:
            ctx = await self._candidate(record.user_id)
            company_name, difficulty = await self._company_info(record.company_slug)
            plan = ModePlan.model_validate(record.config["plan"])
            state = InterviewState(
                session_id=record.id,
                mode=record.mode,
                branch=record.branch,
                company_slug=record.company_slug,
                plan=plan,
                comfort_alpha=self._cfg.comfort_alpha,
            )
            state.candidate_profile = ctx.resume_summary
            runtime = self._new_runtime(
                record,
                state,
                offset_ms=0,
                next_seq=0,
                company_name=company_name,
                company_difficulty=difficulty,
            )
            started = record.model_copy(update={"status": SessionStatus.ACTIVE, "started_at": now})
            await self._sessions.update_lifecycle(started)
        except BaseException:
            self._registry.cancel_reservation(record.id)
            raise
        self._activate(runtime)
        self._bus.publish(
            SessionStarted(session_id=record.id, user_id=record.user_id, mode=record.mode, at=now)
        )
        self._on_phase_entered(runtime, state.phase, 0, load_only=True)
        return runtime

    async def _resume_runtime(self, record: SessionRecord) -> SessionRuntime:
        if record.status != SessionStatus.INTERRUPTED:
            raise ConflictError("session is not interrupted")
        checkpoint = await self._checkpoints.get(record.id)
        if checkpoint is None or not self._checkpoint_fresh(checkpoint):
            raise ResumeNotAllowedError("the last checkpoint is too old to resume")
        self._registry.reserve(record.id, record.user_id)
        try:
            state = InterviewState.model_validate(checkpoint.state)
            rows = await self._transcripts.list_for_session(record.id)
            next_seq = max([r.seq + 1 for r in rows], default=0)
            next_seq = max(next_seq, state.turn_seq)
            state.turn_seq = next_seq
            company_name, difficulty = await self._company_info(record.company_slug)
            runtime = self._new_runtime(
                record,
                state,
                offset_ms=state.last_ms,
                next_seq=next_seq,
                company_name=company_name,
                company_difficulty=difficulty,
            )
            runtime.segments = list(rows)
            await self._sessions.update_lifecycle(
                record.model_copy(update={"status": SessionStatus.ACTIVE})
            )
        except BaseException:
            self._registry.cancel_reservation(record.id)
            raise
        self._activate(runtime)
        return runtime

    def _activate(self, runtime: SessionRuntime) -> None:
        """Admit the runtime and start its time-limit watch (synchronous)."""
        self._registry.admit(runtime)
        runtime.limit_task = fire_and_forget(
            self._time_limit_watch(runtime), name="interview.time_limit"
        )

    def _live_dto(self, runtime: SessionRuntime, *, resumed_from_ms: int) -> LiveSession:
        return LiveSession(
            session_id=runtime.session_id,
            user_id=runtime.user_id,
            mode=runtime.mode,
            company_slug=runtime.state.company_slug,
            branch=runtime.branch,
            resumed_from_ms=resumed_from_ms,
            time_limit_ms=runtime.time_limit_ms,
        )

    def _mark_connected(self, runtime: SessionRuntime) -> None:
        runtime.transport_connected = True
        self._cancel(runtime.disconnect_task)
        runtime.disconnect_task = None

    async def _time_limit_watch(self, runtime: SessionRuntime) -> None:
        remaining = max(0, runtime.time_limit_ms - runtime.clock.now_ms())
        await self._limit_sleep(remaining / 1000)
        if self._registry.get(runtime.session_id) is not runtime:
            return
        grace = self._cfg.session_grace_ms
        self._bus.publish(
            SessionEnding(session_id=runtime.session_id, reason=EndReason.TIME_LIMIT, in_ms=grace)
        )
        await self._limit_sleep(grace / 1000)
        if self._registry.get(runtime.session_id) is runtime:
            await self.end_session(runtime.session_id, EndReason.TIME_LIMIT)

    async def _after_disconnect(self, runtime: SessionRuntime) -> None:
        await self._grace_sleep(self._cfg.reconnect_grace_s)
        if self._registry.get(runtime.session_id) is runtime and not runtime.transport_connected:
            await self._interrupt(runtime)

    async def _interrupt(self, runtime: SessionRuntime) -> None:
        if self._registry.release(runtime.session_id) is not runtime:
            return
        self._cancel_timers(runtime)
        record = await self._owned_by_id(runtime.session_id)
        await self._queue.flush_once()
        await self._persist_final(
            runtime, record, SessionStatus.INTERRUPTED, duration_ms=runtime.clock.now_ms()
        )
        self._bus.publish(SessionInterrupted(session_id=runtime.session_id))

    async def _finish(self, session_id: SessionId, reason: EndReason) -> None:
        runtime = self._registry.release(session_id)
        record = await self._sessions.get(session_id)
        if record is None:
            raise NotFoundError("session not found")
        if runtime is None:
            if record.status in (SessionStatus.ENDED, SessionStatus.FAILED):
                return
            if record.status == SessionStatus.CREATED:
                raise SessionNotLiveError("session has not started")
            segments = await self._transcripts.list_for_session(session_id)
            duration = record.duration_ms or 0
            latency = record.latency_stats
            quality: dict[int, float] = {}
        else:
            self._cancel_timers(runtime)
            segments = list(runtime.segments)
            duration = runtime.clock.now_ms()
            latency = _latency_stats(runtime.latencies)
            quality = dict(runtime.quality_by_seq)
            self._queue.discard_checkpoints(session_id)
            await self._persist_checkpoint(self._checkpoint(runtime))
        await self._queue.flush_once()  # transcript rows must be durable before status=ended
        ended_at = self._now()
        ended = record.model_copy(
            update={
                "status": SessionStatus.ENDED,
                "ended_at": ended_at,
                "duration_ms": duration,
                "latency_stats": latency,
            }
        )
        await self._persist_lifecycle(ended)
        self._bus.publish(
            SessionEnded(session_id=session_id, user_id=record.user_id, reason=reason, at=ended_at)
        )
        await self._start_report(record, segments, quality)

    async def _persist_final(
        self,
        runtime: SessionRuntime,
        record: SessionRecord,
        status: SessionStatus,
        *,
        duration_ms: int,
    ) -> None:
        self._queue.discard_checkpoints(runtime.session_id)
        await self._persist_checkpoint(self._checkpoint(runtime))
        await self._persist_lifecycle(
            record.model_copy(
                update={
                    "status": status,
                    "ended_at": self._now(),
                    "duration_ms": duration_ms,
                    "latency_stats": _latency_stats(runtime.latencies),
                }
            )
        )

    async def _owned_by_id(self, session_id: SessionId) -> SessionRecord:
        record = await self._sessions.get(session_id)
        if record is None:
            raise NotFoundError("session not found")
        return record

    async def _persist_lifecycle(self, record: SessionRecord) -> None:
        try:
            await self._sessions.update_lifecycle(record)
        except Exception:
            logger.exception("lifecycle write failed; queued for write-behind")
            self._queue.enqueue_session(record)

    async def _persist_checkpoint(self, record: CheckpointRecord) -> None:
        try:
            await self._checkpoints.upsert_if_newer(record)
        except Exception:
            logger.exception("checkpoint write failed; queued for write-behind")
            self._queue.enqueue_checkpoint(record)

    def _cancel(self, task: asyncio.Task[None] | None) -> None:
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    def _cancel_timers(self, runtime: SessionRuntime) -> None:
        self._cancel(runtime.limit_task)
        self._cancel(runtime.disconnect_task)

    async def _start_report(
        self,
        record: SessionRecord,
        segments: Sequence[TranscriptRow],
        quality: dict[int, float],
    ) -> None:
        turns = [self._report_turn(row) for row in segments]
        summaries = await self._code_summaries(record.id)
        if record.corpus_eligible:
            self._pending_ingest[record.id] = _PendingIngest(
                user_id=record.user_id,
                company_slug=record.company_slug,
                branch=record.branch,
                qa_pairs=_qa_pairs(segments, quality),
            )
        request = ReportRequest(
            session_id=record.id,
            user_id=record.user_id,
            mode=record.mode,
            company_slug=record.company_slug,
            branch=record.branch,
            transcript=turns,
            code_summaries=summaries,
            history_incomplete=self._queue.incomplete(record.id),
        )
        fire_and_forget(
            self._evaluation.start_report(request), name="interview.start_report", bounded=True
        )

    async def _code_summaries(self, session_id: SessionId) -> list[str]:
        try:
            subs = await self._code_exec.list_submissions(session_id)
        except Exception:
            logger.exception("could not list code submissions for report")
            return []
        return [_summarise_submission(s) for s in subs]

    def _report_turn(self, row: TranscriptRow) -> ReportTurn:
        words: list[Word] = []
        if row.words is not None:
            try:
                words = self._evaluation.decode_words(row.words, row.text, row.start_ms)
            except ValueError:
                logger.warning("undecodable word timings for seq %s", row.seq)
        return ReportTurn(
            seq=row.seq,
            speaker=row.speaker,
            text=row.text,
            start_ms=row.start_ms,
            end_ms=row.end_ms,
            phase=row.phase,
            interrupted=row.interrupted,
            words=words,
        )

    # ================================================================================
    # internals: audio-path helpers
    # ================================================================================
    def _route_from(self, decision: RouteDecision) -> Route:
        persona = self._agents.get_persona(decision.agent)
        return Route(
            agent=decision.agent,
            reason=decision.reason,
            pose=persona.default_pose,
            phase=decision.phase,
            is_stress_interrupt=decision.is_stress_interrupt,
        )

    def _checkpoint(self, runtime: SessionRuntime) -> CheckpointRecord:
        return CheckpointRecord(
            session_id=runtime.session_id,
            version=runtime.state.turn_seq,
            state=runtime.state.model_dump(mode="json"),
            updated_at=self._now(),
        )

    def _recent_turns(self, runtime: SessionRuntime) -> list[Turn]:
        recent = runtime.segments[-self._cfg.history_turns :]
        return [Turn(speaker=s.speaker.value, text=s.text) for s in recent]  # type: ignore[arg-type]

    def _thought(
        self,
        runtime: SessionRuntime,
        *,
        agent: ThoughtAgent,
        kind: ThoughtKindDto,
        trigger: str,
        reasoning: str,
        t_ms: int,
        metrics: dict[str, float] | None = None,
    ) -> None:
        record = ThoughtRecord(
            session_id=runtime.session_id,
            t_ms=t_ms,
            agent=agent,
            kind=kind,
            trigger=trigger,
            internal_reasoning=reasoning[:300],
            metrics=metrics or {},
        )
        self._queue.enqueue_thought(record)

    def _record_route_thought(
        self, runtime: SessionRuntime, agent: AgentId, route: Route, now_ms: int
    ) -> None:
        is_interrupt = route.is_stress_interrupt
        self._thought(
            runtime,
            agent=ThoughtAgent(agent.value),
            kind="interrupt" if is_interrupt else "route",
            trigger=route.reason,
            reasoning=(
                f"Routed to {agent.value} ({route.reason}) in phase {runtime.state.phase.value}."
            ),
            t_ms=now_ms,
            metrics={"comfort_at_trigger": runtime.state.comfort_level},
        )

    def _on_phase_entered(
        self, runtime: SessionRuntime, phase: Phase, now_ms: int, *, load_only: bool = False
    ) -> None:
        st = runtime.state
        slot = st.plan.slots[st.phase_index]
        if not load_only:
            self._bus.publish(
                PhaseChanged(
                    session_id=runtime.session_id,
                    phase=phase,
                    ends_at_ms=now_ms + slot.duration_ms,
                    ts_ms=now_ms,
                )
            )
            self._thought(
                runtime,
                agent=ThoughtAgent.EVALUATOR,
                kind="phase_change",
                trigger="phase_boundary",
                reasoning=f"Entered phase {phase.value}; owner {slot.owner.value}.",
                t_ms=now_ms,
            )
        st.upcoming_questions = []
        runtime.reference_notes = None
        round_type = ROUND_TYPE.get(phase)
        if round_type is not None:
            fire_and_forget(
                self._load_questions(runtime, phase, round_type),
                name="interview.load_questions",
                bounded=True,
            )
        if phase == Phase.CODING and not load_only:
            fire_and_forget(
                self._code_exec.assign_problem(
                    runtime.session_id,
                    ProblemCriteria(
                        company_slug=st.company_slug,
                        difficulty=runtime.company_difficulty,
                    ),
                    now_ms,
                ),
                name="interview.assign_problem",
                bounded=True,
            )

    async def _load_questions(self, runtime: SessionRuntime, phase: Phase, round_type: str) -> None:
        st = runtime.state
        query = RetrievalQuery(
            user_id=runtime.user_id,
            company_slug=st.company_slug,
            branch=runtime.branch,
            round_type=round_type,
            exclude_ids=list(st.asked_question_ids),
            k=self._cfg.rag_top_k,
        )
        candidates = await self._corpus.retrieve_questions(query)
        if self._registry.get(runtime.session_id) is not runtime or st.phase != phase:
            return
        st.upcoming_questions = [
            CachedQuestion(
                id=c.id,
                prompt=c.prompt,
                topic=c.topic,
                reference_notes=c.reference_notes,
            )
            for c in candidates
        ]
        if candidates:
            asked = [c.id for c in candidates]
            st.asked_question_ids.extend(asked)
            await self._corpus.mark_questions_asked(runtime.user_id, asked)
            runtime.reference_notes = candidates[0].reference_notes

    def _schedule_scoring(
        self, runtime: SessionRuntime, row: TranscriptRow, words: Sequence[WordTiming]
    ) -> None:
        st = runtime.state
        previous = st.quality_history[-1] if st.quality_history else None
        request = ScoreTurnRequest(
            session_id=runtime.session_id,
            seq=row.seq,
            mode=runtime.mode,
            phase=row.phase,
            text=row.text,
            question_text=runtime.last_agent[1] if runtime.last_agent else None,
            start_ms=row.start_ms,
            end_ms=row.end_ms,
            words=_to_eval_words(words),
            reference_notes=[runtime.reference_notes] if runtime.reference_notes else [],
            previous_quality=previous,
        )
        fire_and_forget(self._score_turn(request), name="interview.score_turn", bounded=True)

    async def _score_turn(self, request: ScoreTurnRequest) -> None:
        evaluation = await self._evaluation.score_turn(request)
        runtime = self._registry.get(request.session_id)
        if runtime is not None and evaluation.claimed_complexity:
            runtime.claimed_complexity = evaluation.claimed_complexity
        await self.apply_turn_score(
            request.session_id, request.seq, evaluation.quality, evaluation.comfort
        )

    def _schedule_explain(self, runtime: SessionRuntime, row: TranscriptRow) -> None:
        recent = runtime.segments[-HISTORY_EXPLAIN_TURNS:]
        transcript = "\n".join(f"{s.speaker.value}: {s.text}" for s in recent)
        request = ExplainTurnRequest(
            session_id=runtime.session_id,
            t_ms=row.end_ms,
            agent=ThoughtAgent(row.speaker.value),
            agent_text=row.text,
            phase=row.phase,
            recent_transcript=transcript,
        )
        fire_and_forget(
            self._evaluation.explain_turn(request), name="interview.explain", bounded=True
        )


def _history_message(message: ChatMessage) -> HistoryMessage:
    return HistoryMessage(role=message.role, content=message.content)


def _summarise_submission(sub: SubmissionSummary) -> str:
    passed = "?" if sub.passed is None else str(sub.passed)
    total = "?" if sub.total is None else str(sub.total)
    failing = ", ".join(sub.failing) if sub.failing else "none"
    return f"{sub.kind.value} {sub.status.value} passed {passed}/{total}; failing: {failing}"


def _qa_pairs(segments: Sequence[TranscriptRow], quality: dict[int, float]) -> list[QAPair]:
    pairs: list[QAPair] = []
    question: str | None = None
    question_phase: Phase | None = None
    for row in segments:
        if row.speaker == Speaker.CANDIDATE:
            if question is not None and not row.interrupted:
                pairs.append(
                    QAPair(
                        question=question,
                        answer=row.text,
                        quality=quality.get(row.seq),
                        round_type=_PHASE_ROUND_TYPE.get(question_phase),
                    )
                )
            question = None
        else:
            question = row.text
            question_phase = row.phase
    return pairs


#: Interview phase of the agent question -> corpus round type (RAG.md §1).
_PHASE_ROUND_TYPE: dict[Phase | None, str] = {
    Phase.INTRO: "hr",
    Phase.HR: "hr",
    Phase.CLOSING: "hr",
    Phase.DSA: "dsa",
    Phase.CODING: "dsa",
    Phase.SYSTEM_DESIGN: "system_design",
    Phase.APTITUDE: "aptitude",
    Phase.CORE: "core",
}
