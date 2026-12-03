"""Usage and latency are persisted through the TurnRouter port (NFR-COST-1, NFR-LAT-1/4): Pipecat
usage metrics -> add_usage; EndOfTurn -> first audio -> record_turn_latency (numbers only)."""

from __future__ import annotations

from pipecat.frames.frames import (
    MetricsFrame,
    ProposedUserStoppedSpeakingFrame,
    TTSAudioRawFrame,
)
from pipecat.metrics.metrics import LLMTokenUsage, LLMUsageMetricsData, TTSUsageMetricsData
from pipecat.tests.utils import run_test

from mockos.modules.voice.providers.pipecat.processors.observers import (
    TurnLatencyObserver,
    UsageObserver,
)
from mockos.modules.voice.providers.pipecat.route_state import TurnLatencyRecorder, TurnRouteState

from .processor_fakes import FakeClock, Passthrough, RecordingTurns, ids


async def test_usage_metrics_are_added_to_the_session_budget() -> None:
    """NFR-COST-1: LLM total tokens and TTS characters go to interview.add_usage."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    metrics = MetricsFrame(
        data=[
            LLMUsageMetricsData(
                processor="llm",
                value=LLMTokenUsage(prompt_tokens=120, completion_tokens=30, total_tokens=150),
            ),
            TTSUsageMetricsData(processor="tts", value=42),
        ]
    )
    await run_test(
        Passthrough(),
        observers=[UsageObserver(turns=turns, session_id=session)],
        frames_to_send=[metrics],
    )
    assert turns.usage == [(150, 42)]


async def test_turn_latency_is_persisted_once_per_turn() -> None:
    """NFR-LAT-1/4: a finished turn is recorded with EndOfTurn time and first-audio time (ms)."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    clock = FakeClock()
    clock.t = 1000
    observer = TurnLatencyObserver(
        clock=clock,
        recorder=TurnLatencyRecorder(),
        route_state=TurnRouteState(),
        turns=turns,
        session_id=session,
    )
    await run_test(
        Passthrough(),
        observers=[observer],
        frames_to_send=[
            ProposedUserStoppedSpeakingFrame(),
            TTSAudioRawFrame(audio=b"\x00\x00", sample_rate=16000, num_channels=1),
        ],
    )
    assert len(turns.latency) == 1
    record = turns.latency[0]
    assert record.eot_ms == 1000
    assert record.first_audio_ms == 1000
    assert record.speculation_hit is False


async def test_turn_latency_without_turns_port_still_runs() -> None:
    """Persistence is optional: the observer keeps the in-memory recorder working alone."""
    recorder = TurnLatencyRecorder()
    observer = TurnLatencyObserver(
        clock=FakeClock(), recorder=recorder, route_state=TurnRouteState()
    )
    await run_test(
        Passthrough(),
        observers=[observer],
        frames_to_send=[
            ProposedUserStoppedSpeakingFrame(),
            TTSAudioRawFrame(audio=b"\x00\x00", sample_rate=16000, num_channels=1),
        ],
    )
    assert len(recorder.turns) == 1
