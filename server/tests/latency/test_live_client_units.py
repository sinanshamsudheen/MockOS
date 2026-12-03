"""Offline helpers for the live latency client (no keys, no network). Default suite."""

from __future__ import annotations

import json

import numpy as np
import pytest
from tests.latency.live_client import (
    SAMPLES_PER_FRAME,
    SEND_RATE,
    OnsetDetector,
    TurnTiming,
    chunk_frames,
    client_message,
    client_ready,
    elapsed_ms,
    is_silent,
    latencies_ms,
    render_live_report,
    resample,
    rms,
    with_pause,
)

pytestmark = pytest.mark.unit


def test_rms_of_silence_is_zero_and_of_full_scale_is_one() -> None:
    assert rms(np.zeros(160, dtype=np.int16)) == 0.0
    assert rms(np.full(160, 32767, dtype=np.int16)) == pytest.approx(1.0, abs=1e-3)
    assert rms(np.array([], dtype=np.int16)) == 0.0


def test_rms_accepts_float_samples_in_unit_range() -> None:
    assert rms(np.full(100, 0.5, dtype=np.float32)) == pytest.approx(0.5)


def test_silence_threshold_separates_quiet_frames_from_speech() -> None:
    """Live-run onset detection: background noise is silence, speech is not."""
    quiet = np.full(960, 20, dtype=np.int16)  # ~0.0006 RMS
    speech = (np.sin(np.linspace(0, 200, 960)) * 8000).astype(np.int16)
    assert is_silent(quiet)
    assert not is_silent(speech)


def test_resample_changes_length_by_the_rate_ratio() -> None:
    pcm = np.arange(1600, dtype=np.int16)
    assert resample(pcm, 16_000, 48_000).size == 4800
    assert resample(pcm, 16_000, 8_000).size == 800
    assert np.array_equal(resample(pcm, 16_000, 16_000), pcm)


def test_resample_keeps_a_sine_roughly_intact() -> None:
    t = np.arange(1600) / 16_000
    tone = (np.sin(2 * np.pi * 440 * t) * 10_000).astype(np.int16)
    up = resample(tone, 16_000, 48_000)
    back = resample(up, 48_000, 16_000)
    assert np.max(np.abs(back.astype(np.int32) - tone.astype(np.int32))) < 600


def test_chunk_frames_are_fixed_size_and_zero_padded() -> None:
    pcm = np.ones(SAMPLES_PER_FRAME * 2 + 10, dtype=np.int16)
    frames = chunk_frames(pcm)
    assert len(frames) == 3
    assert all(f.size == SAMPLES_PER_FRAME for f in frames)
    assert frames[-1][10:].sum() == 0


def test_frame_size_is_20_ms_at_the_webrtc_clock() -> None:
    assert SAMPLES_PER_FRAME == SEND_RATE * 20 // 1000 == 960


def test_mid_utterance_pause_inserts_exact_silence() -> None:
    """The pause variant must trigger EagerEndOfTurn then TurnResumed: 600 ms of silence."""
    speech = np.ones(16_000 * 3, dtype=np.int16)
    out = with_pause(speech, 16_000, pause_at_s=1.2, pause_s=0.6)
    assert out.size == speech.size + round(0.6 * 16_000)
    gap = out[round(1.2 * 16_000) : round(1.8 * 16_000)]
    assert gap.size
    assert not gap.any()


def test_onset_detector_reports_first_voice_after_the_armed_time() -> None:
    det = OnsetDetector()
    speech = np.full(960, 8000, dtype=np.int16)
    quiet = np.zeros(960, dtype=np.int16)
    det.arm(1.0)
    assert det.feed(0.5, speech) is None  # before the candidate stopped: ignored
    assert det.feed(1.1, quiet) is None  # silence is not an onset
    assert det.feed(1.2, speech) == 1.2
    assert det.feed(1.3, speech) is None  # disarmed after the first onset


def test_onset_detector_needs_arming() -> None:
    assert OnsetDetector().feed(1.0, np.full(960, 8000, dtype=np.int16)) is None


def test_latency_is_computed_from_the_timestamp_pair() -> None:
    assert elapsed_ms(10.0, 10.65) == pytest.approx(650.0)
    turns = [
        TurnTiming("a", 1.0, 1.4),
        TurnTiming("b", 2.0, None),
        TurnTiming("c", 3.0, 3.9),
    ]
    assert turns[0].latency_ms == pytest.approx(400.0)
    assert turns[1].latency_ms is None
    assert latencies_ms(turns) == pytest.approx([400.0, 900.0])


def test_rtvi_envelopes_match_the_wire_format() -> None:
    """API.md §4.1: client-ready is an RTVI handshake; client messages carry t/d."""
    ready = json.loads(client_ready())
    assert ready["label"] == "rtvi-ai"
    assert ready["type"] == "client-ready"
    assert ready["data"]["version"]
    assert ready["id"]
    msg = json.loads(client_message("client.ready"))
    assert msg["type"] == "client-message"
    assert msg["data"] == {"t": "client.ready", "d": {}}
    focus = json.loads(client_message("editor.focus", {"focused": True}))
    assert focus["data"] == {"t": "editor.focus", "d": {"focused": True}}


def test_report_renders_headline_and_rows() -> None:
    text = render_live_report("Live run", {"P50": "400 ms", "P95": "900 ms"}, ["| server | 400 |"])
    assert text.startswith("# Live run")
    assert "- **P50**: 400 ms" in text
    assert "| server | 400 |" in text
