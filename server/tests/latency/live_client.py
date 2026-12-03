"""Synthetic candidate client for the live latency run (TESTING.md §3).

Pure helpers (silence detection, resampling, 20 ms framing, onset detection, latency arithmetic,
report rendering) have no network or keys and are unit-tested offline in test_live_client_units.py.
The aiortc peer code (sender track, bot listener, signaling and RTVI messages) runs real WebRTC
over UDP on localhost when used by the live test and the offline loopback test.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

import av
import httpx
import numpy as np
from aiortc import MediaStreamTrack, RTCConfiguration, RTCPeerConnection, RTCSessionDescription
from aiortc.mediastreams import MediaStreamError

SEND_RATE = 48_000  # WebRTC audio clock (Opus); PCM is resampled to this before sending
FRAME_MS = 20
SAMPLES_PER_FRAME = SEND_RATE * FRAME_MS // 1000
SILENCE_RMS = 0.01  # normalised RMS below which a frame counts as silence
RTVI_LABEL = "rtvi-ai"
RTVI_PROTOCOL_VERSION = "2.3.0"


# --- pure helpers ----------------------------------------------------------------------


def rms(samples: np.ndarray) -> float:
    """Root-mean-square of int16 (or float in [-1, 1]) samples, normalised to [0, 1]."""
    if samples.size == 0:
        return 0.0
    data = samples.astype(np.float64)
    if np.issubdtype(samples.dtype, np.integer):
        data = data / 32768.0
    return float(np.sqrt(np.mean(np.square(data))))


def is_silent(samples: np.ndarray, threshold: float = SILENCE_RMS) -> bool:
    return rms(samples) < threshold


def resample(pcm: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Linear-interpolation resampling of int16 mono PCM."""
    if src_rate == dst_rate or pcm.size == 0:
        return pcm.astype(np.int16)
    n_out = round(pcm.size * dst_rate / src_rate)
    positions = np.linspace(0, pcm.size - 1, num=n_out)
    out = np.interp(positions, np.arange(pcm.size), pcm.astype(np.float64))
    return np.clip(out, -32768, 32767).astype(np.int16)


def chunk_frames(pcm: np.ndarray, frame_len: int = SAMPLES_PER_FRAME) -> list[np.ndarray]:
    """Split PCM into fixed frames; the last frame is zero-padded to ``frame_len``."""
    frames: list[np.ndarray] = []
    for start in range(0, pcm.size, frame_len):
        chunk = pcm[start : start + frame_len]
        if chunk.size < frame_len:
            chunk = np.concatenate([chunk, np.zeros(frame_len - chunk.size, dtype=np.int16)])
        frames.append(chunk.astype(np.int16))
    return frames


def with_pause(speech: np.ndarray, rate: int, pause_at_s: float, pause_s: float) -> np.ndarray:
    """Insert ``pause_s`` of silence after ``pause_at_s`` of speech (mid-utterance pause)."""
    cut = min(speech.size, round(pause_at_s * rate))
    gap = np.zeros(round(pause_s * rate), dtype=np.int16)
    return np.concatenate([speech[:cut], gap, speech[cut:]]).astype(np.int16)


def elapsed_ms(start_s: float, end_s: float) -> float:
    return (end_s - start_s) * 1000.0


class OnsetDetector:
    """Reports the first non-silent frame received after an armed time (the bot starts talking)."""

    def __init__(self, threshold: float = SILENCE_RMS) -> None:
        self._threshold = threshold
        self._armed_at: float | None = None

    def arm(self, at_s: float) -> None:
        self._armed_at = at_s

    def feed(self, at_s: float, samples: np.ndarray) -> float | None:
        if self._armed_at is None or at_s < self._armed_at:
            return None
        if is_silent(samples, self._threshold):
            return None
        self._armed_at = None
        return at_s


@dataclass(frozen=True)
class TurnTiming:
    """One scripted candidate turn: when the candidate stopped and when the bot first spoke."""

    label: str
    utterance_end_s: float
    onset_s: float | None

    @property
    def latency_ms(self) -> float | None:
        if self.onset_s is None:
            return None
        return elapsed_ms(self.utterance_end_s, self.onset_s)


def latencies_ms(turns: Sequence[TurnTiming]) -> list[float]:
    return [t.latency_ms for t in turns if t.latency_ms is not None]


def render_live_report(title: str, sections: dict[str, str], rows: Sequence[str]) -> str:
    """Markdown report: a headline section per key, then a table of rows."""
    lines = [f"# {title}", ""]
    lines += [f"- **{k}**: {v}" for k, v in sections.items()]
    lines += ["", "| stage | value |", "|---|---|", *rows, ""]
    return "\n".join(lines)


async def wait_until(condition: Callable[[], bool], timeout_s: float, poll_s: float = 0.01) -> None:
    """Polls ``condition`` until true; raises ``TimeoutError`` after ``timeout_s``."""
    for _ in range(max(1, round(timeout_s / poll_s))):
        if condition():
            return
        await asyncio.sleep(poll_s)
    raise TimeoutError("condition not met in time")


def rtvi_envelope(kind: str, data: dict[str, Any]) -> str:
    """RTVI transport envelope (API.md §4.1): ``client-ready`` or ``client-message``."""
    return json.dumps({"label": RTVI_LABEL, "type": kind, "id": uuid.uuid4().hex, "data": data})


def client_message(t: str, d: dict[str, Any] | None = None) -> str:
    return rtvi_envelope("client-message", {"t": t, "d": d or {}})


def client_ready() -> str:
    return rtvi_envelope(
        "client-ready",
        {"version": RTVI_PROTOCOL_VERSION, "about": {"library": "mockos-live-client"}},
    )


# --- aiortc peer code ------------------------------------------------------------------


def new_peer() -> RTCPeerConnection:
    """No external STUN: host candidates on localhost are enough and nothing leaves the machine."""
    return RTCPeerConnection(RTCConfiguration(iceServers=[]))


@dataclass
class Utterance:
    label: str
    pcm16k: np.ndarray  # int16 mono at 16 kHz


class CandidateSender(MediaStreamTrack):
    """Plays queued utterances in real time (20 ms frames), then silence. Records when each
    utterance's last frame was sent: the moment the candidate stopped speaking."""

    kind = "audio"

    def __init__(self) -> None:
        super().__init__()
        self._queue: deque[tuple[np.ndarray, str | None, str | None]] = deque()
        self._timestamp = 0
        self._start: float | None = None
        self.started_at: dict[str, float] = {}
        self.ended_at: dict[str, float] = {}

    def queue(self, utterance: Utterance) -> None:
        pcm48 = resample(utterance.pcm16k, 16_000, SEND_RATE)
        frames = chunk_frames(pcm48)
        last = len(frames) - 1
        for i, frame in enumerate(frames):
            start = utterance.label if i == 0 else None
            end = utterance.label if i == last else None
            self._queue.append((frame, start, end))

    async def recv(self) -> av.AudioFrame:
        if self.readyState != "live":
            raise MediaStreamError
        if self._start is None:
            self._start = time.monotonic()
        self._timestamp += SAMPLES_PER_FRAME
        wait = self._start + self._timestamp / SEND_RATE - time.monotonic()
        await asyncio.sleep(max(0.0, wait))
        if self._queue:
            samples, start_label, end_label = self._queue.popleft()
        else:
            samples, start_label, end_label = np.zeros(SAMPLES_PER_FRAME, np.int16), None, None
        now = time.monotonic()
        if start_label is not None:
            self.started_at[start_label] = now
        if end_label is not None:
            self.ended_at[end_label] = now
        frame = av.AudioFrame(format="s16", layout="mono", samples=SAMPLES_PER_FRAME)
        frame.planes[0].update(samples.tobytes())
        frame.sample_rate = SEND_RATE
        frame.pts = self._timestamp
        frame.time_base = Fraction(1, SEND_RATE)
        return frame


class BotListener:
    """Consumes the remote (bot) audio track, timestamps every frame and reports onsets."""

    def __init__(self, track: MediaStreamTrack) -> None:
        self._track = track
        self.detector = OnsetDetector()
        self.onsets: asyncio.Queue[float] = asyncio.Queue()
        self.last_voice_s: float | None = None
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            try:
                frame = await self._track.recv()
            except MediaStreamError:
                return
            now = time.monotonic()
            if not isinstance(frame, av.AudioFrame):
                continue
            samples = np.asarray(frame.to_ndarray()).reshape(-1)
            if np.issubdtype(samples.dtype, np.floating):
                samples = (samples * 32768.0).astype(np.int16)
            if not is_silent(samples):
                self.last_voice_s = now
            onset = self.detector.feed(now, samples)
            if onset is not None:
                await self.onsets.put(onset)

    def arm(self, at_s: float) -> None:
        self.detector.arm(at_s)

    async def next_onset(self, timeout_s: float) -> float:
        return await asyncio.wait_for(self.onsets.get(), timeout=timeout_s)

    async def wait_idle(self, quiet_s: float, timeout_s: float) -> None:
        """Returns once the bot has been silent for ``quiet_s`` (it finished speaking)."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            last = self.last_voice_s or 0.0
            if time.monotonic() - last >= quiet_s:
                return
            await asyncio.sleep(0.05)
        raise TimeoutError("bot did not finish speaking")

    async def close(self) -> None:
        self._task.cancel()


@dataclass
class LiveCandidate:
    """A candidate peer: sends utterances, hears the bot, and exchanges RTVI messages."""

    pc: RTCPeerConnection
    sender: CandidateSender
    channel: Any
    listener: BotListener
    server_messages: list[dict[str, Any]] = field(default_factory=list)

    async def close(self) -> None:
        await self.listener.close()
        await self.pc.close()


async def connect_candidate(
    http: httpx.AsyncClient, session_id: str, *, rtvi_ready: bool = True
) -> LiveCandidate:
    """Offer over the real signaling route. aiortc gathers ICE inside setLocalDescription, so the
    SDP carries the candidates and no trickle is needed."""
    pc = new_peer()
    sender = CandidateSender()
    pc.addTrack(sender)
    channel = pc.createDataChannel("rtvi")
    listener_box: dict[str, BotListener] = {}
    listener_ready = asyncio.Event()
    messages: list[dict[str, Any]] = []
    opened = asyncio.Event()

    @pc.on("track")
    def on_track(track: MediaStreamTrack) -> None:
        if track.kind == "audio":
            listener_box["listener"] = BotListener(track)
            listener_ready.set()

    @channel.on("open")
    def on_open() -> None:
        opened.set()

    @channel.on("message")
    def on_message(message: str) -> None:
        try:
            parsed = json.loads(message)
        except json.JSONDecodeError:
            return
        if isinstance(parsed, dict):
            messages.append(parsed)

    await pc.setLocalDescription(await pc.createOffer())
    local = pc.localDescription
    response = await http.post(
        f"/sessions/{session_id}/webrtc/offer", json={"sdp": local.sdp, "type": "offer"}
    )
    response.raise_for_status()
    answer = response.json()
    await pc.setRemoteDescription(RTCSessionDescription(sdp=answer["sdp"], type="answer"))
    await asyncio.wait_for(opened.wait(), timeout=20)
    await asyncio.wait_for(listener_ready.wait(), timeout=20)
    candidate = LiveCandidate(pc, sender, channel, listener_box["listener"], messages)
    if rtvi_ready:
        channel.send(client_ready())
        channel.send(client_message("client.ready"))
    return candidate
