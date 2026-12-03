"""Offline loopback (no keys): two aiortc peers in one process over localhost UDP. The "bot" echoes
the candidate's audio after an injected delay; the client's measurement path must recover that delay
within +-30 ms (calibrated against a zero-delay run, so fixed WebRTC/jitter-buffer cost cancels)."""

from __future__ import annotations

import asyncio
import socket
import time
from collections import deque

import av
import numpy as np
import pytest
from aiortc import MediaStreamTrack, RTCSessionDescription
from aiortc.mediastreams import MediaStreamError
from tests.latency.live_client import (
    SAMPLES_PER_FRAME,
    SEND_RATE,
    BotListener,
    CandidateSender,
    Utterance,
    elapsed_ms,
    is_silent,
    new_peer,
    wait_until,
)

pytestmark = pytest.mark.integration


def _udp_available() -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("127.0.0.1", 0))
    except OSError:
        return False
    return True


class DelayedEcho(MediaStreamTrack):
    """Plays back what it receives, each frame ``delay_s`` after it arrived."""

    kind = "audio"

    def __init__(self, delay_s: float) -> None:
        super().__init__()
        self._delay = delay_s
        self._buffer: deque[tuple[float, np.ndarray]] = deque()
        self._timestamp = 0
        self._start: float | None = None
        self._feeder: asyncio.Task[None] | None = None

    def attach(self, source: MediaStreamTrack) -> None:
        self._feeder = asyncio.create_task(self._feed(source))

    async def _feed(self, source: MediaStreamTrack) -> None:
        while True:
            try:
                frame = await source.recv()
            except MediaStreamError:
                return
            if isinstance(frame, av.AudioFrame):
                samples = np.asarray(frame.to_ndarray()).reshape(-1).astype(np.int16)
                self._buffer.append((time.monotonic() + self._delay, samples))

    async def recv(self) -> av.AudioFrame:
        if self.readyState != "live":
            raise MediaStreamError
        if self._start is None:
            self._start = time.monotonic()
        self._timestamp += SAMPLES_PER_FRAME
        await asyncio.sleep(max(0.0, self._start + self._timestamp / SEND_RATE - time.monotonic()))
        samples = np.zeros(SAMPLES_PER_FRAME, dtype=np.int16)
        if self._buffer and self._buffer[0][0] <= time.monotonic():
            _, samples = self._buffer.popleft()
            samples = np.resize(samples, SAMPLES_PER_FRAME)
        frame = av.AudioFrame(format="s16", layout="mono", samples=SAMPLES_PER_FRAME)
        frame.planes[0].update(samples.tobytes())
        frame.sample_rate = SEND_RATE
        frame.pts = self._timestamp
        frame.time_base = __import__("fractions").Fraction(1, SEND_RATE)
        return frame

    def stop(self) -> None:
        if self._feeder is not None:
            self._feeder.cancel()
        super().stop()


def _tone(seconds: float) -> Utterance:
    t = np.arange(int(16_000 * seconds)) / 16_000
    return Utterance("tone", (np.sin(2 * np.pi * 440 * t) * 8000).astype(np.int16))


async def _measure_echo_ms(delay_s: float) -> float:
    client = new_peer()
    bot = new_peer()
    sender = CandidateSender()
    client.addTrack(sender)
    echo = DelayedEcho(delay_s)
    bot.addTrack(echo)
    listener_box: dict[str, BotListener] = {}
    ready = asyncio.Event()

    @bot.on("track")
    def on_bot_track(track: MediaStreamTrack) -> None:
        if track.kind == "audio":
            echo.attach(track)

    @client.on("track")
    def on_client_track(track: MediaStreamTrack) -> None:
        if track.kind == "audio":
            listener_box["l"] = BotListener(track)
            ready.set()

    await client.setLocalDescription(await client.createOffer())
    await bot.setRemoteDescription(client.localDescription)
    await bot.setLocalDescription(await bot.createAnswer())
    await client.setRemoteDescription(RTCSessionDescription(bot.localDescription.sdp, "answer"))
    await asyncio.wait_for(ready.wait(), timeout=20)
    listener = listener_box["l"]
    try:
        await asyncio.sleep(0.5)  # warm-up: silence on both sides
        sender.queue(_tone(1.0))
        await wait_until(lambda: "tone" in sender.started_at, timeout_s=10)
        # The echo of a 1 s tone starts sounding half a second into the tone, so the
        # delay is measured from the tone's start. (Live turns measure from the end instead.)
        started = sender.started_at["tone"]
        listener.arm(started)
        onset = await listener.next_onset(timeout_s=10)
        return elapsed_ms(started, onset)
    finally:
        await listener.close()
        echo.stop()
        await client.close()
        await bot.close()


async def test_loopback_measurement_recovers_the_injected_delay() -> None:
    """The client's measurement path recovers a 500 ms bot delay within +-30 ms."""
    if not _udp_available():
        pytest.skip("cannot bind UDP on localhost")
    baseline = await _measure_echo_ms(0.0)
    delayed = await _measure_echo_ms(0.5)
    recovered = delayed - baseline
    assert abs(recovered - 500.0) <= 30.0, (baseline, delayed, recovered)


def test_silence_helper_agrees_with_the_loopback_frames() -> None:
    """Sanity: the tone the loopback plays is not silent, so onset detection can see it."""
    assert not is_silent(_tone(0.1).pcm16k)
