"""Composition root: builds providers, repositories and services and wires them together.

Only this file (and ``main.py`` / ``adapters.py`` / ``cli.py``) may import concrete
``persistence``/``providers`` classes. Cross-module ports are satisfied by the adapters in
``mockos.adapters``; push flows are wired with ``bus.subscribe`` (REPO_STRUCTURE §3.1.1).

Missing third-party configuration degrades instead of failing startup (NFR-REL-1): the
affected provider is replaced by an ``Unavailable*`` adapter that raises 503.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncEngine

from mockos.adapters import (
    CandidateNamesFromIdentity,
    CompanyBaselinesFromCorpus,
    GiftCodesFromIdentity,
    IceServersFromVoice,
    LateInterview,
    LateVoice,
    ResumeParserFromAgents,
    SessionDirectoryFromInterview,
    SessionGateFromInterview,
    UnavailableAuthAdmin,
    UnavailableEmbedder,
    UnavailableResumeStorage,
    UnavailableStructuredLlm,
)
from mockos.modules.agents.application.public import AgentsFacade
from mockos.modules.agents.application.services import AgentsService
from mockos.modules.agents.providers.pydantic_ai_agents import (
    build_agents_service,
    voice_ids_from_settings,
)
from mockos.modules.code_exec.application.public import CodeExecFacade
from mockos.modules.code_exec.application.seed_loader import load_problems
from mockos.modules.code_exec.application.services import CodeExecService, ExecutionPolicy
from mockos.modules.code_exec.persistence.repositories import (
    SqlProblemRepository,
    SqlSubmissionRepository,
)
from mockos.modules.code_exec.providers.piston import PistonClient
from mockos.modules.corpus.application.public import CorpusFacade
from mockos.modules.corpus.application.services import CorpusService
from mockos.modules.corpus.domain.gate import GateThresholds
from mockos.modules.corpus.domain.policy import CorpusPolicy
from mockos.modules.corpus.persistence.companies import SqlCompanyRepository
from mockos.modules.corpus.persistence.contributions import (
    SqlContributionRepository,
    SqlSessionDerivedRepository,
)
from mockos.modules.corpus.persistence.questions import SqlQuestionRepository
from mockos.modules.corpus.providers.openai_embeddings import OpenAIEmbedder
from mockos.modules.evaluation.application.public import EvaluationFacade
from mockos.modules.evaluation.application.services import EvaluationService
from mockos.modules.evaluation.domain.models import EvaluationTuning
from mockos.modules.evaluation.domain.scoring import ScoringConfig
from mockos.modules.evaluation.persistence.repositories import (
    SqlReportStore,
    SqlThoughtStore,
    SqlTurnScoreStore,
)
from mockos.modules.identity.application.ports import AuthAdmin, ResumeStorage
from mockos.modules.identity.application.public import IdentityFacade
from mockos.modules.identity.application.services import IdentityService
from mockos.modules.identity.persistence.repositories import SqlAlchemyIdentityUnitOfWork
from mockos.modules.identity.providers.pymupdf_text import PyMuPdfTextExtractor
from mockos.modules.identity.providers.supabase_auth_admin import SupabaseAuthAdmin
from mockos.modules.identity.providers.supabase_storage import SupabaseResumeStorage
from mockos.modules.interview.application.config import InterviewConfig
from mockos.modules.interview.application.public import InterviewFacade
from mockos.modules.interview.application.services import InterviewService
from mockos.modules.interview.persistence.repositories import (
    SqlCheckpointRepository,
    SqlSessionRepository,
    SqlTranscriptRepository,
)
from mockos.modules.voice.application.pipeline_factory import PipelineFactory
from mockos.modules.voice.application.ports import SpeechConfig
from mockos.modules.voice.application.public import VoiceFacade
from mockos.modules.voice.application.services import VoiceService
from mockos.modules.voice.application.spoken_policy import AgentsSpokenPolicy
from mockos.modules.voice.application.turn import TurnConfig
from mockos.modules.voice.application.turn_router import InterviewTurnRouter
from mockos.modules.voice.providers.pipecat.builder import PipecatRuntimeFactory, ProviderKeys
from mockos.modules.voice.providers.pipecat.signaling import SmallWebRtcSignaling
from mockos.shared import tasks
from mockos.shared.auth import AdminChecker, JwtVerifier, TokenVerifier
from mockos.shared.config import Settings
from mockos.shared.db import SessionFactory, create_engine, create_session_factory
from mockos.shared.di import ServiceRegistry
from mockos.shared.events import (
    AccountDeleted,
    CodeEvaluated,
    CodeProblemOpened,
    EventBus,
    NoticeRaised,
    PhaseChanged,
    ReportReady,
    SessionEnded,
    SessionEnding,
    SessionInterrupted,
    TurnScored,
)

logger = logging.getLogger(__name__)

SEEDS_ROOT = Path(__file__).resolve().parents[2] / "seeds"

Hook = Callable[[], Awaitable[None]]


@dataclass
class Container:
    settings: Settings
    registry: ServiceRegistry
    bus: EventBus
    engine: AsyncEngine | None = None
    session_factory: SessionFactory | None = None
    startup_hooks: list[Hook] = field(default_factory=list)
    shutdown_hooks: list[Hook] = field(default_factory=list)
    periodic_jobs: list[tuple[str, Hook]] = field(default_factory=list)
    readiness_checks: list[Callable[[], Awaitable[bool]]] = field(default_factory=list)

    async def startup(self) -> None:
        """Startup recovery hooks, then periodic maintenance jobs (retention sweeps)."""
        for hook in self.startup_hooks:
            try:
                await hook()
            except Exception:
                logger.exception("startup hook failed")
        for name, job in self.periodic_jobs:
            tasks.fire_and_forget(self._every(job), name=f"periodic:{name}")

    async def _every(self, job: Hook) -> None:
        while True:
            await asyncio.sleep(self.settings.MAINTENANCE_JOB_INTERVAL_S)
            try:
                await job()
            except Exception:
                logger.exception("periodic job failed")

    async def readiness_probe(self) -> bool:
        """Extra readiness checks (Piston reachability) registered by modules."""
        for check in self.readiness_checks:
            try:
                if not await check():
                    return False
            except Exception:
                return False
        return True

    async def aclose(self) -> None:
        for hook in reversed(self.shutdown_hooks):
            try:
                await hook()
            except Exception:
                logger.exception("shutdown hook failed")
        await tasks.supervisor().shutdown()
        if self.engine is not None:
            await self.engine.dispose()


def _secret(value: object) -> str | None:
    getter = getattr(value, "get_secret_value", None)
    return getter() if callable(getter) else None


# --- per-module wiring -------------------------------------------------------------------


def _build_agents(settings: Settings) -> AgentsService:
    key = _secret(settings.OPENAI_API_KEY)
    if key:
        return build_agents_service(settings, api_key=key)
    logger.warning("OPENAI_API_KEY not set: structured LLM tasks are unavailable")
    return AgentsService(
        llm=UnavailableStructuredLlm("OpenAI"),
        voice_ids=voice_ids_from_settings(settings),
        spoken_max_words=settings.SPOKEN_MAX_WORDS,
    )


async def _supabase_providers(settings: Settings) -> tuple[ResumeStorage, AuthAdmin]:
    key = _secret(settings.SUPABASE_SERVICE_ROLE_KEY)
    if not (settings.SUPABASE_URL and key):
        logger.warning("Supabase service credentials not set: resume storage unavailable")
        return UnavailableResumeStorage("Supabase Storage"), UnavailableAuthAdmin("Supabase")
    from supabase import create_async_client

    client = await create_async_client(settings.SUPABASE_URL, key)
    return SupabaseResumeStorage(client, settings.RESUME_BUCKET), SupabaseAuthAdmin(client)


def _build_identity(
    c: Container,
    sf: SessionFactory,
    agents: AgentsFacade,
    storage: ResumeStorage,
    auth_admin: AuthAdmin,
) -> IdentityService:
    s = c.settings
    identity = IdentityService(
        uow_factory=lambda: SqlAlchemyIdentityUnitOfWork(sf),
        storage=storage,
        auth_admin=auth_admin,
        parser=ResumeParserFromAgents(agents),
        extractor=PyMuPdfTextExtractor(),
        bus=c.bus,
        resume_max_bytes=s.RESUME_MAX_BYTES,
        gift_days=s.GIFT_CODE_DAYS,
        gift_valid_days=s.GIFT_CODE_VALID_DAYS,
        resume_retention_days=s.RESUME_RETENTION_DAYS,
    )
    c.registry.register(IdentityService, identity)
    c.registry.register(IdentityFacade, identity)  # type: ignore[type-abstract]
    c.registry.register(AdminChecker, identity)  # type: ignore[type-abstract]

    async def purge() -> None:
        await identity.purge_stale_resumes()

    c.periodic_jobs.append(("identity.purge_stale_resumes", purge))
    return identity


def _build_corpus(
    c: Container, sf: SessionFactory, agents: AgentsFacade, identity: IdentityFacade
) -> CorpusService:
    s = c.settings
    key = _secret(s.OPENAI_API_KEY)
    embedder = (
        OpenAIEmbedder(
            AsyncOpenAI(api_key=key, max_retries=0),
            model=s.EMBEDDING_MODEL,
            dimensions=s.EMBEDDING_DIMENSIONS,
        )
        if key
        else UnavailableEmbedder("OpenAI embeddings")
    )
    corpus = CorpusService(
        companies=SqlCompanyRepository(sf),
        questions=SqlQuestionRepository(sf),
        contributions=SqlContributionRepository(sf),
        session_derived=SqlSessionDerivedRepository(sf),
        embedder=embedder,
        agents=agents,
        gifts=GiftCodesFromIdentity(identity),
        policy=CorpusPolicy(
            rag_min_company_questions=s.RAG_MIN_COMPANY_QUESTIONS,
            rag_dedupe_similarity=s.RAG_DEDUPE_SIMILARITY,
            rag_exclude_asked_days=s.RAG_EXCLUDE_ASKED_DAYS,
            embedding_batch_size=s.EMBEDDING_BATCH_SIZE,
            hint_cache_size=s.RAG_HINT_CACHE_SIZE,
            contribution_gate=GateThresholds(
                accept_min=s.CONTRIBUTION_ACCEPT_MIN, reject_below=s.CONTRIBUTION_REJECT_BELOW
            ),
        ),
    )
    c.registry.register(CorpusService, corpus)
    c.registry.register(CorpusFacade, corpus)  # type: ignore[type-abstract]
    return corpus


def _build_evaluation(
    c: Container,
    sf: SessionFactory,
    agents: AgentsFacade,
    identity: IdentityFacade,
    corpus: CorpusFacade,
    interview: LateInterview,
) -> EvaluationService:
    s = c.settings
    evaluation = EvaluationService(
        turn_scores=SqlTurnScoreStore(sf),
        thoughts=SqlThoughtStore(sf),
        reports=SqlReportStore(sf),
        sessions=SessionDirectoryFromInterview(interview),
        names=CandidateNamesFromIdentity(identity),
        baselines=CompanyBaselinesFromCorpus(corpus),
        agents=agents,
        bus=c.bus,
        scoring=ScoringConfig(
            technical=s.WEIGHT_TECHNICAL,
            clarity=s.WEIGHT_CLARITY,
            completeness=s.WEIGHT_COMPLETENESS,
            comfort_quality=s.WEIGHT_COMFORT_QUALITY,
            comfort_acoustic=s.WEIGHT_COMFORT_ACOUSTIC,
            color_green_min=s.COLOR_GREEN_MIN,
            color_yellow_min=s.COLOR_YELLOW_MIN,
            quality_drop_threshold=s.QUALITY_DROP_THRESHOLD,
        ),
        tuning=EvaluationTuning(
            filler_phrases=tuple(s.FILLER_WORDS),
            hedging_phrases=tuple(s.HEDGING_PHRASES),
            pace_target_min_wpm=s.PACE_TARGET_MIN_WPM,
            pace_target_max_wpm=s.PACE_TARGET_MAX_WPM,
            pause_min_ms=s.PAUSE_MIN_MS,
        ),
        frontend_url=s.FRONTEND_URL,
        report_deadline_s=float(s.REPORT_DEADLINE_S),
    )
    c.registry.register(EvaluationService, evaluation)
    c.registry.register(EvaluationFacade, evaluation)  # type: ignore[type-abstract]
    return evaluation


def _build_code_exec(c: Container, sf: SessionFactory, interview: LateInterview) -> CodeExecService:
    s = c.settings
    piston = PistonClient(
        s.PISTON_URL,
        timeout_s=s.PISTON_TIMEOUT_S,
        run_timeout_ms=s.PISTON_RUN_TIMEOUT_MS,
        compile_timeout_ms=s.PISTON_COMPILE_TIMEOUT_MS,
        memory_limit_bytes=s.PISTON_MEMORY_LIMIT_BYTES,
    )
    problems = SqlProblemRepository(sf)
    code_exec = CodeExecService(
        gate=SessionGateFromInterview(interview),
        problems=problems,
        submissions=SqlSubmissionRepository(sf),
        runner=piston,
        bus=c.bus,
        policy=ExecutionPolicy(
            max_source_bytes=s.CODE_MAX_SOURCE_BYTES,
            output_truncate_bytes=s.CODE_OUTPUT_TRUNCATE_BYTES,
            min_interval_ms=int(s.CODE_MIN_INTERVAL_S * 1000),
            sync_wait_s=s.CODE_SYNC_WAIT_S,
            concurrency=s.CODE_CONCURRENCY,
            scale_repeats=s.CODE_SCALE_REPEATS,
            run_timeout_ms=s.PISTON_RUN_TIMEOUT_MS,
            linear_max_slope=s.CODE_SCALING_LINEAR_MAX,
            nlogn_max_slope=s.CODE_SCALING_NLOGN_MAX,
        ),
    )
    c.registry.register(CodeExecService, code_exec)
    c.registry.register(CodeExecFacade, code_exec)  # type: ignore[type-abstract]

    async def seed_problems() -> None:
        problems_dir = SEEDS_ROOT / "problems"
        if problems_dir.is_dir():
            await load_problems(problems_dir, problems)

    c.startup_hooks.append(seed_problems)
    c.shutdown_hooks.append(piston.aclose)

    async def piston_ready() -> bool:
        return bool(await piston.language_versions())

    c.readiness_checks.append(piston_ready)
    return code_exec


def _build_interview(
    c: Container,
    sf: SessionFactory,
    *,
    agents: AgentsFacade,
    code_exec: CodeExecFacade,
    corpus: CorpusFacade,
    evaluation: EvaluationFacade,
    identity: IdentityFacade,
    voice: LateVoice,
) -> InterviewService:
    interview = InterviewService(
        config=InterviewConfig.from_settings(c.settings),
        sessions=SqlSessionRepository(sf),
        checkpoints=SqlCheckpointRepository(sf),
        transcripts=SqlTranscriptRepository(sf),
        agents=agents,
        code_exec=code_exec,
        corpus=corpus,
        evaluation=evaluation,
        identity=identity,
        ice=IceServersFromVoice(voice),
        bus=c.bus,
    )
    c.registry.register(InterviewService, interview)
    c.registry.register(InterviewFacade, interview)  # type: ignore[type-abstract]
    c.bus.subscribe(CodeEvaluated, interview.handle_code_evaluated)
    c.bus.subscribe(TurnScored, interview.handle_turn_scored)
    c.bus.subscribe(ReportReady, interview.handle_report_ready)
    c.bus.subscribe(AccountDeleted, interview.handle_account_deleted)

    async def start() -> None:
        interview.start()
        await interview.startup_recovery()

    async def stop() -> None:
        interview.stop()

    c.startup_hooks.append(start)
    c.shutdown_hooks.append(stop)

    async def sweep() -> None:
        await interview.sweep_retention()

    c.periodic_jobs.append(("interview.sweep_retention", sweep))
    return interview


def _wire_voice(c: Container, interview: InterviewFacade, agents: AgentsFacade) -> VoiceService:
    s = c.settings
    keys = {
        "deepgram": _secret(s.DEEPGRAM_API_KEY),
        "cartesia": _secret(s.CARTESIA_API_KEY),
        "openai": _secret(s.OPENAI_API_KEY),
    }
    missing = [name for name, value in keys.items() if not value]
    if missing:
        # Pipelines still start; the affected service fails and degrades via notices.
        logger.warning("voice provider keys missing: %s", ", ".join(missing))
    voice = VoiceService(
        interview=interview,
        signaling=SmallWebRtcSignaling(),
        pipeline_factory=PipelineFactory(
            PipecatRuntimeFactory(
                keys=ProviderKeys(
                    deepgram_api_key=keys["deepgram"] or "",
                    cartesia_api_key=keys["cartesia"] or "",
                    openai_api_key=keys["openai"] or "",
                    initial_voice_id=s.VOICE_ID_HR,
                ),
                turns=InterviewTurnRouter(interview),
                policy=AgentsSpokenPolicy(agents),
            )
        ),
        speech=SpeechConfig(
            flux_model=s.DEEPGRAM_FLUX_MODEL,
            eager_eot_threshold=s.FLUX_EAGER_EOT_THRESHOLD,
            eot_threshold=s.FLUX_EOT_THRESHOLD,
            eot_timeout_ms=s.FLUX_EOT_TIMEOUT_MS,
            keyterms=tuple(s.FLUX_KEYTERMS),
            speculation_min_confidence=s.SPECULATION_MIN_CONFIDENCE,
            speculation_max_filler_append=s.SPECULATION_MAX_FILLER_APPEND,
            fillers=tuple(s.FILLER_WORDS),
            audio_in_sample_rate=s.AUDIO_IN_SAMPLE_RATE,
            tts_first_byte_timeout_s=s.TTS_FIRST_BYTE_TIMEOUT_S,
            silence_nudge_ms=s.SILENCE_NUDGE_MS,
            silence_skip_ms=s.SILENCE_SKIP_MS,
            spoken_max_words=s.SPOKEN_MAX_WORDS,
            llm_model=s.LLM_MODEL_SPOKEN,
            tts_model=s.CARTESIA_MODEL,
            llm_retry_backoff_s=tuple(s.LLM_RETRY_BACKOFF_S),
            llm_retry_after_cap_s=s.LLM_RETRY_AFTER_CAP_S,
        ),
        turn=TurnConfig(
            host=s.TURN_HOST,
            turn_port=s.TURN_PORT,
            turns_port=s.TURNS_PORT,
            ttl_s=s.TURN_TTL_S,
            secret=_secret(s.TURN_SHARED_SECRET),
        ),
    )
    c.registry.register(VoiceService, voice)
    c.registry.register(VoiceFacade, voice)  # type: ignore[type-abstract]
    c.bus.subscribe(PhaseChanged, voice.on_phase_changed)
    c.bus.subscribe(TurnScored, voice.on_turn_scored)
    c.bus.subscribe(CodeProblemOpened, voice.on_code_problem_opened)
    c.bus.subscribe(CodeEvaluated, voice.on_code_evaluated)
    c.bus.subscribe(NoticeRaised, voice.on_notice_raised)
    c.bus.subscribe(SessionEnding, voice.on_session_ending)
    c.bus.subscribe(SessionEnded, voice.on_session_ended)
    c.bus.subscribe(SessionInterrupted, voice.on_session_interrupted)
    c.shutdown_hooks.append(voice.close)
    return voice


# --- entry point -------------------------------------------------------------------------


async def build_container(settings: Settings) -> Container:
    tasks.configure(settings.BACKGROUND_TASK_CONCURRENCY)
    container = Container(settings=settings, registry=ServiceRegistry(), bus=EventBus())

    jwks_url = settings.jwks_url
    issuer = settings.jwt_issuer
    if jwks_url and issuer is None:
        # Fail closed: without an issuer the iss claim would go unchecked, so auth stays off (503).
        logger.warning("JWT issuer not configured: bearer authentication is disabled")
    elif jwks_url and issuer is not None:
        container.registry.register(
            TokenVerifier,  # type: ignore[type-abstract]
            JwtVerifier(
                jwks_url,
                audience=settings.JWT_AUDIENCE,
                issuer=issuer,
                algorithms=settings.JWT_ALGORITHMS,
                cache_ttl_s=settings.JWKS_CACHE_TTL_S,
            ),
        )

    db_url = _secret(settings.DATABASE_URL)
    if not db_url:
        logger.warning("DATABASE_URL not set: only ops routes are available")
        return container
    container.engine = create_engine(
        db_url,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        statement_cache_size=settings.DB_STATEMENT_CACHE_SIZE,
    )
    sf = create_session_factory(container.engine)
    container.session_factory = sf

    agents = _build_agents(settings)
    container.registry.register(AgentsService, agents)
    container.registry.register(AgentsFacade, agents)  # type: ignore[type-abstract]

    storage, auth_admin = await _supabase_providers(settings)
    identity = _build_identity(container, sf, agents, storage, auth_admin)
    corpus = _build_corpus(container, sf, agents, identity)

    late_interview = LateInterview()
    late_voice = LateVoice()
    evaluation = _build_evaluation(container, sf, agents, identity, corpus, late_interview)
    code_exec = _build_code_exec(container, sf, late_interview)
    interview = _build_interview(
        container,
        sf,
        agents=agents,
        code_exec=code_exec,
        corpus=corpus,
        evaluation=evaluation,
        identity=identity,
        voice=late_voice,
    )
    late_interview.target = interview
    late_voice.target = _wire_voice(container, interview, agents)
    return container
