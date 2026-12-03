"""Frame-level tests: SpokenGuardrail (markdown/handoff stripping, word cap), SilenceTimer
(FR-VOICE-6), TurnLatencyObserver (NFR-LAT-1/NFR-LAT-4 instrumentation), TranscriptObserver
(FR-VOICE-7 captions and transcript persistence)."""

from __future__ import annotations

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    EagerTranscriptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSTextFrame,
)
from pipecat.tests.utils import SleepFrame, run_test

from mockos.modules.voice.providers.pipecat.frames import SilenceElapsedFrame
from mockos.modules.voice.providers.pipecat.processors.observers import (
    TranscriptObserver,
    TurnLatencyObserver,
)
from mockos.modules.voice.providers.pipecat.processors.silence_timer import SilenceTimer
from mockos.modules.voice.providers.pipecat.processors.spoken_guardrail import SpokenGuardrail
from mockos.modules.voice.providers.pipecat.route_state import TurnLatencyRecorder, TurnRouteState
from mockos.shared.types import AgentId, Speaker

from .processor_fakes import SPEECH, FakeClock, Passthrough, RecordingTurns, ids


class _Allow:
    regenerate_instruction = "stricter"

    def is_blocked(self, agent: AgentId, text: str) -> bool:
        return False


ALLOW = _Allow()


async def _no_regen(instruction: str) -> None:
    return None


def _spoken(texts: list[str]) -> str:
    return " ".join("".join(texts).split())


async def test_guardrail_strips_markdown_and_handoff_tags_across_chunks() -> None:
    """VOICE_PIPELINE/AI_AGENTS §8: no markdown or handoff markup reaches TTS."""
    down, _ = await run_test(
        SpokenGuardrail(
            speech=SPEECH, route_state=TurnRouteState(), policy=ALLOW, regenerate=_no_regen
        ),
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame("Hello **wor"),
            LLMTextFrame('ld** <handoff to="hr"'),
            LLMTextFrame("></handoff> `ok`"),
            LLMFullResponseEndFrame(),
        ],
    )
    texts = [f.text for f in down if isinstance(f, LLMTextFrame)]
    assert _spoken(texts) == "Hello world ok"


async def test_guardrail_caps_spoken_words_per_response() -> None:
    """SPOKEN_MAX_WORDS caps the spoken text; the count resets for each response."""
    speech = SPEECH.model_copy(update={"spoken_max_words": 5})
    frames = [
        LLMFullResponseStartFrame(),
        LLMTextFrame("one two three four five six seven"),
        LLMFullResponseEndFrame(),
        LLMFullResponseStartFrame(),
        LLMTextFrame("again a b"),
        LLMFullResponseEndFrame(),
    ]
    down, _ = await run_test(
        SpokenGuardrail(
            speech=speech, route_state=TurnRouteState(), policy=ALLOW, regenerate=_no_regen
        ),
        frames_to_send=frames,
    )
    texts = [f.text for f in down if isinstance(f, LLMTextFrame)]
    assert _spoken(texts) == "one two three four five again a b"


async def test_silence_timer_pushes_nudge_then_skip_and_cancels_on_candidate_speech() -> None:
    """FR-VOICE-6: nudge then skip after agent speech ends; candidate speech cancels the timer."""
    speech = SPEECH.model_copy(update={"silence_nudge_ms": 20, "silence_skip_ms": 60})
    timer = SilenceTimer(speech=speech, clock=FakeClock(), nudge_after_ms=20, skip_after_ms=60)
    down, _ = await run_test(
        timer,
        frames_to_send=[BotStoppedSpeakingFrame(), SleepFrame(sleep=0.2)],
    )
    stages = [f.stage for f in down if isinstance(f, SilenceElapsedFrame)]
    assert stages == ["nudge", "skip"]

    cancelled = SilenceTimer(speech=speech, clock=FakeClock(), nudge_after_ms=20, skip_after_ms=60)
    down, _ = await run_test(
        cancelled,
        frames_to_send=[
            BotStoppedSpeakingFrame(),
            ProposedUserStartedSpeakingFrame(),
            SleepFrame(sleep=0.2),
        ],
    )
    assert not [f for f in down if isinstance(f, SilenceElapsedFrame)]


async def test_turn_latency_observer_records_eot_to_first_audio_and_commits_speculation() -> None:
    """NFR-LAT-1/NFR-LAT-4: per-turn timestamps; a confirmed speculation counts as committed."""
    _session, _owner, _ = ids()
    clock = FakeClock()
    rec = TurnLatencyRecorder()
    rec.speculation_pending = True  # set by SpeculativeTurnProcessor at EndOfTurn
    observer = TurnLatencyObserver(clock=clock, recorder=rec, route_state=TurnRouteState())
    clock.t = 100
    frames = [
        EagerTranscriptionFrame("hi", "u", "t", result={"end_of_turn_confidence": 0.9}),
        ProposedUserStoppedSpeakingFrame(),
        LLMTextFrame("hello"),
        TTSTextFrame("hello", text_type="word"),
        TTSAudioRawFrame(audio=b"\x00\x00", sample_rate=16000, num_channels=1),
    ]
    clock.t = 0
    await run_test(Passthrough(), frames_to_send=frames, observers=[observer])
    assert len(rec.turns) == 1
    turn = rec.turns[0]
    assert turn.eager_eot_ms == 0
    assert turn.eot_ms == 0
    assert turn.audio_out_ms == 0
    assert turn.speculation_hit is True
    assert rec.speculation_committed == 1
    assert rec.speculation_pending is False


async def test_transcript_observer_appends_candidate_words_and_agent_text() -> None:
    """FR-VOICE-7, NFR-A11Y-1: captions source. Final candidate text (with word times when
    present) and agent text are appended through the turns facade; missing word times fall
    back to the turn bounds."""
    session, owner, _ = ids()
    turns = RecordingTurns(owner, session)
    state = TurnRouteState(loaded_agent=AgentId.TECHNICAL, barge_in=True)
    observer = TranscriptObserver(
        turns=turns, session_id=session, clock=FakeClock(), route_state=state
    )
    result = {
        "words": [
            {"word": "hi", "confidence": 0.9, "start": 0.1, "end": 0.3},
            {"word": "there", "confidence": 0.8},
            {"confidence": 0.5},
        ]
    }
    frames = [
        BotStartedSpeakingFrame(),
        TTSTextFrame("Hello", text_type="word"),
        TTSTextFrame("there", text_type="word"),
        BotStoppedSpeakingFrame(),
        TranscriptionFrame("hi there", "u", "t", None, result=result, finalized=True),
    ]
    await run_test(Passthrough(), frames_to_send=frames, observers=[observer])
    speakers = [t.speaker for t in turns.transcripts]
    assert speakers == [Speaker.TECHNICAL, Speaker.CANDIDATE]
    agent_seg, candidate_seg = turns.transcripts
    assert agent_seg.text == "Hello there"
    assert agent_seg.interrupted is True
    assert candidate_seg.text == "hi there"
    assert [(w.word, w.start_ms, w.end_ms) for w in candidate_seg.words] == [
        ("hi", 100, 300),
        ("there", 0, 0),
    ]
