"""Voice latency harness (TESTING.md §3, VOICE_PIPELINE.md §7 and §11).

The REAL processor chain used by ``providers/pipecat/builder.py`` runs in a Pipecat
``PipelineWorker``: InterruptArbiter -> SpeculativeTurnProcessor -> AgentSwitcher -> (LLM) ->
SpokenGuardrail -> (TTS), with TurnLatencyObserver and UsageObserver attached. Only the network
services are replaced by fake FrameProcessors with seeded delays:

* ``FakeFlux`` emits the Flux-shaped frame sequence (ProposedUserStarted, EagerTranscriptionFrame,
  UserTurnResponseCancelFrame for TurnResumed or a text mismatch, TranscriptionFrame,
  ProposedUserStoppedSpeaking) and captures the RTVI ``agent.state`` messages the switcher sends
  upstream. The mismatch-cancel mirrors Pipecat's EagerUserTurnStopStrategy, which is not in the
  chain; it uses the real ``SpeculationMatchPolicy``.
* ``FakeLLM`` streams a reply after a TTFT delay. A speculative reply started on the eager frame is
  held until EndOfTurn and released only if not cancelled (the SpeculationGate behaviour).
* ``FakeTTS`` emits its first audio frame a TTFB delay after the first text arrives.

The session is warm (its agent is already loaded), otherwise the first turn can never speculate.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from pipecat.frames.frames import (
    EagerTranscriptionFrame,
    Frame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    MetricsFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    StartFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    UserTurnResponseCancelFrame,
)
from pipecat.metrics.metrics import LLMTokenUsage, LLMUsageMetricsData
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame
from pipecat.workers.runner import WorkerRunner

from mockos.modules.voice.application.ports import (
    RouteDecision,
    SpeechConfig,
    TranscriptSegment,
    TurnPlan,
    TurnRecord,
)
from mockos.modules.voice.domain.latency import TurnLatency, summarize
from mockos.modules.voice.providers.pipecat.processors import (
    AgentSwitcher,
    InterruptArbiter,
    SpeculationMatchPolicy,
    SpeculativeTurnProcessor,
    SpokenGuardrail,
    TurnLatencyObserver,
)
from mockos.modules.voice.providers.pipecat.processors.observers import UsageObserver
from mockos.modules.voice.providers.pipecat.route_state import TurnLatencyRecorder, TurnRouteState
from mockos.shared.clock import SessionClock
from mockos.shared.config import Settings
from mockos.shared.types import AgentId, Phase, Pose, SessionId, new_id

Kind = Literal["committed", "miss", "resume", "no_eager"]
REPLY_CHUNKS: tuple[str, ...] = ("Walk me ", "through ", "the complexity.")

# Provider delays (VOICE_PIPELINE §7): LLM TTFT 250-600 ms, TTS TTFB 40-150 ms.
TTFT_MS = (250, 600)
TTFB_MS = (40, 150)
# Candidate pause between EagerEndOfTurn and EndOfTurn (not a provider delay).
GAP_MS = (300, 600)


@dataclass(frozen=True)
class TurnScript:
    kind: Kind
    eager_text: str | None
    final_text: str
    gap_ms: int
    ttft_ms: int
    ttfb_ms: int

    @property
    def speculates(self) -> bool:
        return self.kind in ("committed", "miss", "resume")

    @property
    def injected_after_eot_ms(self) -> int:
        """Provider delay on the critical path after EndOfTurn (the rest is pipeline overhead)."""
        if self.kind == "committed":
            return max(0, self.ttft_ms - self.gap_ms) + self.ttfb_ms
        return self.ttft_ms + self.ttfb_ms


class _AllowPolicy:
    """Stands in for AgentsSpokenPolicy: never blocks (the deny-list is tested elsewhere)."""

    regenerate_instruction = "stricter"

    def is_blocked(self, agent: AgentId, text: str) -> bool:
        return False


class FakeTurns:
    """In-memory ``TurnRouter``: always routes to the Technical Lead."""

    def __init__(self) -> None:
        self.latency: list[TurnRecord] = []
        self.usage: list[tuple[int, int]] = []

    def decide_route(
        self, session_id: SessionId, *, now_ms: int, eager: bool, silence_ms: int
    ) -> RouteDecision:
        return RouteDecision(
            agent=AgentId.TECHNICAL, reason="phase_owner", pose=Pose.IDLE, phase=Phase.DSA
        )

    def commit_route(self, session_id: SessionId, decision: RouteDecision, now_ms: int) -> TurnPlan:
        return TurnPlan(
            agent=decision.agent,
            system_prompt="harness",
            voice_id="harness-voice",
            pose=Pose.ENGAGED,
        )

    def can_stress_interrupt(
        self, session_id: SessionId, candidate_speaking_ms: int, now_ms: int
    ) -> bool:
        return False

    def stress_still_warranted(self, session_id: SessionId) -> bool:
        return False

    def record_barge_in(self, session_id: SessionId, now_ms: int) -> None:
        return None

    def record_stress_deferred(self, session_id: SessionId, now_ms: int) -> None:
        return None

    def append_transcript(self, session_id: SessionId, segment: TranscriptSegment) -> int:
        return 0

    def last_agent_utterance(self, session_id: SessionId) -> tuple[AgentId, str] | None:
        return None

    def record_turn_latency(self, session_id: SessionId, record: TurnRecord) -> None:
        self.latency.append(record)

    def add_usage(self, session_id: SessionId, llm_tokens: int, tts_chars: int) -> None:
        self.usage.append((llm_tokens, tts_chars))


class FakeFlux(FrameProcessor):
    """Flux-shaped STT: scripted turn, real speculation match policy, captured agent.state."""

    def __init__(
        self, script: TurnScript, policy: SpeculationMatchPolicy, clock: SessionClock
    ) -> None:
        super().__init__()
        self._script = script
        self._policy = policy
        self._clock = clock
        self.messages: list[dict[str, object]] = []
        self._task: asyncio.Task[None] | None = None

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, RTVIServerMessageFrame) and direction == FrameDirection.UPSTREAM:
            self.messages.append({"ts_ms": self._clock.now_ms(), **dict(frame.data)})
            return  # the RTVI processor would send this to the client; the harness records it
        await self.push_frame(frame, direction)
        if isinstance(frame, StartFrame):
            self._task = asyncio.create_task(self._run_turn())

    async def _run_turn(self) -> None:
        s = self._script
        await asyncio.sleep(0.02)
        await self.push_frame(ProposedUserStartedSpeakingFrame())
        if s.kind == "no_eager":
            await asyncio.sleep(s.gap_ms / 1000)
        else:
            assert s.eager_text is not None
            await self.push_frame(_eager(s.eager_text))
            if s.kind == "resume":
                await asyncio.sleep(s.gap_ms / 2000)
                await self.push_frame(UserTurnResponseCancelFrame())
                await asyncio.sleep(s.gap_ms / 2000)
            else:
                await asyncio.sleep(s.gap_ms / 1000)
                if not self._policy.matches(s.eager_text, s.final_text):
                    await self.push_frame(UserTurnResponseCancelFrame())
        await self.push_frame(_final(s.final_text))
        await self.push_frame(ProposedUserStoppedSpeakingFrame())


def _eager(text: str) -> EagerTranscriptionFrame:
    return EagerTranscriptionFrame(
        text, "harness", "0", result={"end_of_turn_confidence": 0.9, "words": []}
    )


def _final(text: str) -> TranscriptionFrame:
    return TranscriptionFrame(
        text, "harness", "0", result={"end_of_turn_confidence": 0.95, "words": []}, finalized=True
    )


@dataclass
class _Gen:
    speculative: bool
    released: bool = False
    done: bool = False
    held: list[Frame] = field(default_factory=list)
    task: asyncio.Task[None] | None = None


class FakeLLM(FrameProcessor):
    """Streaming LLM with a TTFT delay and a SpeculationGate-style hold for eager replies."""

    def __init__(self, script: TurnScript) -> None:
        super().__init__()
        self._script = script
        self._gen: _Gen | None = None

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, EagerTranscriptionFrame):
            if self._gen is None:  # eager frames are consumed here, as the aggregator would
                self._start(speculative=True)
            return
        if isinstance(frame, UserTurnResponseCancelFrame):
            self._cancel()
            return
        if isinstance(frame, ProposedUserStoppedSpeakingFrame):
            if self._gen is not None and self._gen.speculative:
                await self._release()
            else:
                self._cancel()
                self._start(speculative=False)
        await self.push_frame(frame, direction)

    def _start(self, *, speculative: bool) -> None:
        gen = _Gen(speculative=speculative)
        gen.task = asyncio.create_task(self._generate(gen))
        self._gen = gen

    def _cancel(self) -> None:
        if self._gen is not None and self._gen.task is not None:
            self._gen.task.cancel()
        self._gen = None

    async def _release(self) -> None:
        gen = self._gen
        assert gen is not None
        gen.released = True
        for held in gen.held:
            await self.push_frame(held, FrameDirection.DOWNSTREAM)
        gen.held.clear()
        if gen.done:  # the stream finished while held: nothing left to wait for
            self._gen = None

    async def _emit(self, gen: _Gen, frame: Frame) -> None:
        if gen.speculative and not gen.released:
            gen.held.append(frame)
        else:
            await self.push_frame(frame, FrameDirection.DOWNSTREAM)

    async def _generate(self, gen: _Gen) -> None:
        await self._emit(gen, LLMFullResponseStartFrame())
        await asyncio.sleep(self._script.ttft_ms / 1000)
        for chunk in REPLY_CHUNKS:
            await self._emit(gen, LLMTextFrame(text=chunk))
            await asyncio.sleep(0.01)
        await self._emit(gen, LLMFullResponseEndFrame())
        usage = LLMTokenUsage(prompt_tokens=120, completion_tokens=8, total_tokens=128)
        await self._emit(
            gen, MetricsFrame(data=[LLMUsageMetricsData(processor="llm", value=usage)])
        )
        gen.done = True
        if gen.released and gen is self._gen:
            self._gen = None


class FakeTTS(FrameProcessor):
    """Streaming TTS: first audio frame one TTFB after the first text of a reply."""

    def __init__(self, script: TurnScript) -> None:
        super().__init__()
        self._script = script
        self._started = False
        self._tasks: list[asyncio.Task[None]] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMFullResponseStartFrame):
            self._started = False
        if isinstance(frame, LLMTextFrame) and not self._started:
            self._started = True
            self._tasks.append(asyncio.create_task(self._first_audio()))
        await self.push_frame(frame, direction)

    async def _first_audio(self) -> None:
        await asyncio.sleep(self._script.ttfb_ms / 1000)
        await self.push_frame(
            TTSAudioRawFrame(audio=b"\x00\x00" * 160, sample_rate=16000, num_channels=1),
            FrameDirection.DOWNSTREAM,
        )


@dataclass(frozen=True)
class TurnResult:
    script: TurnScript
    latency: TurnLatency
    agent_state_ts_ms: tuple[int, ...]


#: (eager, final) pairs. ``final`` equals ``eager`` up to case and punctuation for committed turns.
COMMITTED_PAIRS: tuple[tuple[str, str], ...] = (
    ("use a hashmap for lookups", "Use a hashmap for lookups."),
    ("a sliding window works here", "A sliding window works here."),
    ("a trie keeps the prefixes", "A trie keeps the prefixes."),
    ("sort by end time first", "Sort by end time first."),
)
#: The candidate changes a content word after the eager prediction, so the match policy rejects it.
MISS_PAIRS: tuple[tuple[str, str], ...] = (
    ("use a hashmap for lookups", "Use a treemap for lookups."),
    ("a sliding window works here", "A two pointer window works here."),
    ("a trie keeps the prefixes", "A heap keeps the prefixes."),
)


def build_scenarios(seed: int = 7) -> list[TurnScript]:
    """30 seeded turns: 12 committed speculations, 6 misses, 4 TurnResumed, 8 without eager."""
    rng = random.Random(seed)
    kinds: list[Kind] = ["committed"] * 12 + ["miss"] * 6 + ["resume"] * 4 + ["no_eager"] * 8
    rng.shuffle(kinds)
    scripts: list[TurnScript] = []
    for kind in kinds:
        gap = rng.randint(*GAP_MS)
        ttft = rng.randint(*TTFT_MS)
        ttfb = rng.randint(*TTFB_MS)
        if kind == "committed":
            eager, final = COMMITTED_PAIRS[rng.randrange(len(COMMITTED_PAIRS))]
            scripts.append(TurnScript(kind, eager, final, gap, ttft, ttfb))
        elif kind == "miss":
            eager, final = MISS_PAIRS[rng.randrange(len(MISS_PAIRS))]
            scripts.append(TurnScript(kind, eager, final, gap, ttft, ttfb))
        elif kind == "resume":
            eager, final = COMMITTED_PAIRS[rng.randrange(len(COMMITTED_PAIRS))]
            scripts.append(TurnScript(kind, eager, final + " Then sorting.", gap, ttft, ttfb))
        else:
            _, final = COMMITTED_PAIRS[rng.randrange(len(COMMITTED_PAIRS))]
            scripts.append(TurnScript(kind, None, final, gap, ttft, ttfb))
    return scripts


def speech_config() -> SpeechConfig:
    """Settings defaults, the same mapping bootstrap uses (no literals here)."""
    s = Settings(APP_ENV="test", _env_file=None)  # type: ignore[call-arg]
    return SpeechConfig(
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
    )


async def run_turn(script: TurnScript, speech: SpeechConfig) -> TurnResult:
    clock = SessionClock()
    session = SessionId(new_id())
    turns = FakeTurns()
    route_state = TurnRouteState(loaded_agent=AgentId.TECHNICAL)  # warm session
    recorder = TurnLatencyRecorder()
    policy = SpeculationMatchPolicy(
        fillers=speech.fillers, max_filler_append=speech.speculation_max_filler_append
    )
    flux = FakeFlux(script, policy, clock)
    chain: Sequence[FrameProcessor] = [
        flux,
        InterruptArbiter(turns=turns, session_id=session, clock=clock, route_state=route_state),
        SpeculativeTurnProcessor(
            turns=turns,
            session_id=session,
            clock=clock,
            speech=speech,
            route_state=route_state,
            recorder=recorder,
        ),
        AgentSwitcher(
            turns=turns,
            session_id=session,
            clock=clock,
            speech=speech,
            route_state=route_state,
            recorder=recorder,
        ),
        FakeLLM(script),
        SpokenGuardrail(
            speech=speech, route_state=route_state, policy=_AllowPolicy(), regenerate=_no_regen
        ),
        FakeTTS(script),
    ]
    worker = PipelineWorker(
        Pipeline(list(chain)),
        params=PipelineParams(
            audio_in_sample_rate=speech.audio_in_sample_rate,
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
        observers=[
            TurnLatencyObserver(
                clock=clock,
                recorder=recorder,
                route_state=route_state,
                turns=turns,
                session_id=session,
            ),
            UsageObserver(turns=turns, session_id=session),
        ],
        enable_rtvi=False,
    )
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    run = asyncio.create_task(runner.run(auto_end=False))
    for _ in range(2000):  # wait for the turn's first audio (10 s cap)
        if recorder.turns:
            break
        await asyncio.sleep(0.005)
    await worker.end(reason="latency harness turn done")
    await asyncio.wait_for(run, timeout=10)
    if not recorder.turns:
        raise RuntimeError(f"no audio for turn {script.kind}")
    agent_ts = tuple(
        ts
        for m in flux.messages
        if m.get("type") == "agent.state" and isinstance((ts := m.get("ts_ms")), int)
    )
    return TurnResult(script=script, latency=recorder.turns[0], agent_state_ts_ms=agent_ts)


async def _no_regen(instruction: str) -> None:
    return None


async def run_scenarios(seed: int = 7) -> list[TurnResult]:
    speech = speech_config()
    return list(await asyncio.gather(*(run_turn(s, speech) for s in build_scenarios(seed))))


@dataclass(frozen=True)
class Report:
    turns: int
    p50_ms: float | None
    p95_ms: float | None
    committed_p50_ms: float | None
    overhead_p50_ms: float | None
    hit_rate: float | None
    committed_hits: int
    speculated_turns: int
    mix: dict[str, int]


def analyse(results: Sequence[TurnResult]) -> Report:
    from mockos.modules.voice.domain.latency import percentile

    stats = summarize([r.latency for r in results])
    committed = [r.latency.eot_to_audio_ms for r in results if r.script.kind == "committed"]
    overhead = [
        r.latency.eot_to_audio_ms - r.script.injected_after_eot_ms
        for r in results
        if r.latency.eot_to_audio_ms is not None
    ]
    judged = [r.latency.speculation_hit for r in results if r.latency.speculation_hit is not None]
    mix: dict[str, int] = {}
    for r in results:
        mix[r.script.kind] = mix.get(r.script.kind, 0) + 1
    return Report(
        turns=len(results),
        p50_ms=stats.p50_ms,
        p95_ms=stats.p95_ms,
        committed_p50_ms=percentile([float(c) for c in committed if c is not None], 50),
        overhead_p50_ms=percentile([float(o) for o in overhead], 50),
        hit_rate=stats.speculation_hit_rate,
        committed_hits=sum(1 for j in judged if j),
        speculated_turns=len(judged),
        mix=mix,
    )


def render_markdown(report: Report, results: Sequence[TurnResult]) -> str:
    def f(v: float | None) -> str:
        return "n/a" if v is None else f"{v:.0f} ms"

    rows = [
        "| kind | turns | P50 EOT→audio | max |",
        "|---|---|---|---|",
    ]
    for kind in ("committed", "miss", "resume", "no_eager"):
        vals = [r.latency.eot_to_audio_ms for r in results if r.script.kind == kind]
        vals_ok = [v for v in vals if v is not None]
        from mockos.modules.voice.domain.latency import percentile

        p50 = percentile([float(v) for v in vals_ok], 50)
        rows.append(
            f"| {kind} | {len(vals)} | {f(p50)} | {f(float(max(vals_ok)) if vals_ok else None)} |"
        )
    hit = "n/a" if report.hit_rate is None else f"{report.hit_rate:.2f}"
    return "\n".join(
        [
            "# Voice latency harness report",
            "",
            "Simulated provider latencies (VOICE_PIPELINE §7): LLM TTFT 250-600 ms, "
            "TTS TTFB 40-150 ms.",
            "Measured server-side as EndOfTurn -> first TTS audio frame (NFR-LAT-1/2).",
            "",
            f"- Turns: {report.turns} (mix: {report.mix})",
            f"- **P50: {f(report.p50_ms)}** (gate < 800 ms, NFR-LAT-1)",
            f"- **P95: {f(report.p95_ms)}** (gate < 1500 ms, NFR-LAT-2)",
            f"- Committed-speculation P50: {f(report.committed_p50_ms)} (gate < 400 ms)",
            "- Pipeline overhead P50 (measured minus injected provider delay): "
            f"{f(report.overhead_p50_ms)} (gate < 50 ms)",
            "- Speculation hit rate: "
            f"{hit} ({report.committed_hits}/{report.speculated_turns} speculated turns)",
            "",
            *rows,
            "",
        ]
    )
