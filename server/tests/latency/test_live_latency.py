"""Live end-to-end latency run (TESTING.md §3, NFR-LAT-1/2/4). Skips unless every provider key and
voice ID is set; never runs in the default suite.

What it does, in order:
1. Synthesises five candidate answers with OpenAI TTS (``LIVE_TTS_MODEL``, ``LIVE_TTS_VOICE``;
   cached under the system temp dir). Turn 2 has a mid-utterance pause, which triggers an
   EagerEndOfTurn and then TurnResumed.
2. Builds the real container (real Postgres via testcontainers, real providers) and serves the
   app with uvicorn on 127.0.0.1 in this process, so aiortc runs real UDP on localhost.
3. Onboards a user over HTTP, creates a full-panel session, and connects a synthetic candidate
   (aiortc) through the real ``POST /sessions/{id}/webrtc/offer`` route.
4. Plays the five turns. Client-side latency is candidate-stops-speaking -> first bot audio.
   Server-side latency is the TurnLatencyObserver's EndOfTurn -> first TTS audio, captured by
   wrapping ``InterviewFacade.record_turn_latency``.
5. Asserts server P50 < 800 ms and P95 < 1500 ms, then writes ``live_latency_report.md``.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import socket
import tempfile
import wave
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import numpy as np
import pytest
import uvicorn
from pydantic import SecretStr
from tests.latency.live_client import (
    TurnTiming,
    Utterance,
    client_message,
    connect_candidate,
    latencies_ms,
    render_live_report,
    resample,
    wait_until,
    with_pause,
)

from mockos.bootstrap import build_container
from mockos.main import create_app
from mockos.modules.interview.application.public import InterviewFacade, TurnLatency
from mockos.modules.voice.domain.latency import percentile
from mockos.shared.auth import AuthenticatedUser, TokenVerifier
from mockos.shared.config import Settings
from mockos.shared.types import SessionId, UserId

pytestmark = [pytest.mark.latency, pytest.mark.needs_keys]

REQUIRED_ENV = (
    "DEEPGRAM_API_KEY",
    "CARTESIA_API_KEY",
    "OPENAI_API_KEY",
    "VOICE_ID_TECH",
    "VOICE_ID_HR",
    "VOICE_ID_STRESS",
)
MISSING_ENV = [name for name in REQUIRED_ENV if not os.environ.get(name)]
REPORT_PATH = Path(__file__).with_name("live_latency_report.md")
FIXTURE_DIR = Path(__file__).with_name("fixtures")
TTS_RATE = 24_000  # OpenAI TTS "pcm" is 24 kHz mono 16-bit
PAUSE_TURN = 1  # the second answer pauses mid-sentence: EagerEndOfTurn, then TurnResumed

ANSWERS: tuple[str, ...] = (
    "I would use a hash map from each value to its index, so lookups take constant time.",
    "The brute force checks every pair, which is quadratic. I can sort first and use two pointers.",
    "For the trie, each node holds its children and a flag that marks the end of a word.",
    "Memoization caches the result of each subproblem, so the recursion never repeats work.",
    "I would add a timeout and a retry around the database call before I answer the caller.",
)


class LiveTokenVerifier:
    """Accepts ``test:<uuid>`` bearer tokens (same scheme as the composition test)."""

    async def verify(self, token: str) -> AuthenticatedUser:
        return AuthenticatedUser(user_id=UserId(UUID(token.removeprefix("test:"))))


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _openai_pcm(text: str, model: str, voice: str, api_key: str) -> bytes:
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=api_key)
    response = await client.audio.speech.create(
        model=model, voice=voice, input=text, response_format="pcm"
    )
    return bytes(response.content)


def _wav_fixtures() -> list[Utterance]:
    files = sorted(FIXTURE_DIR.glob("*.wav"))[: len(ANSWERS)]
    utterances: list[Utterance] = []
    for path in files:
        with wave.open(str(path), "rb") as wav:
            pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
            rate = wav.getframerate()
        utterances.append(Utterance(path.stem, resample(pcm, rate, 16_000)))
    return utterances


def _cached_or_fetch_pcm_paths(cache_dir: Path, model: str, voice: str) -> list[Path]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for text in ANSWERS:
        key = hashlib.sha256(f"{model}|{voice}|{text}".encode()).hexdigest()[:16]
        paths.append(cache_dir / f"{key}.pcm")
    return paths


async def load_utterances(cache_dir: Path) -> list[Utterance]:
    """WAV fixtures if present (tests/latency/fixtures/*.wav), else OpenAI TTS, cached on disk."""
    if len(list(FIXTURE_DIR.glob("*.wav"))) >= len(ANSWERS):
        return await asyncio.to_thread(_wav_fixtures)
    model = os.environ.get("LIVE_TTS_MODEL", "gpt-4o-mini-tts")
    voice = os.environ.get("LIVE_TTS_VOICE", "alloy")
    api_key = os.environ["OPENAI_API_KEY"]
    paths = await asyncio.to_thread(_cached_or_fetch_pcm_paths, cache_dir, model, voice)
    for text, path in zip(ANSWERS, paths, strict=True):
        if not await asyncio.to_thread(path.exists):
            audio = await _openai_pcm(text, model, voice, api_key)
            await asyncio.to_thread(path.write_bytes, audio)
    utterances: list[Utterance] = []
    for index, path in enumerate(paths):
        pcm = np.frombuffer(await asyncio.to_thread(path.read_bytes), dtype="<i2")
        pcm16 = resample(pcm, TTS_RATE, 16_000)
        if index == PAUSE_TURN:
            pcm16 = with_pause(pcm16, 16_000, pause_at_s=1.2, pause_s=0.6)
        utterances.append(Utterance(f"turn{index + 1}", pcm16))
    return utterances


async def run_conversation(candidate: Any, utterances: list[Utterance]) -> list[TurnTiming]:
    """Waits for the bot's intro to finish, then plays each turn when the bot is quiet."""
    listener = candidate.listener
    await listener.next_onset(timeout_s=120)  # the intro after client.ready
    await listener.wait_idle(quiet_s=1.5, timeout_s=120)
    timings: list[TurnTiming] = []
    for utterance in utterances:
        candidate.sender.queue(utterance)
        await wait_until(lambda label=utterance.label: label in candidate.sender.ended_at, 120)
        ended = candidate.sender.ended_at[utterance.label]
        listener.arm(ended)
        onset = await listener.next_onset(timeout_s=60)
        timings.append(TurnTiming(utterance.label, ended, onset))
        await listener.wait_idle(quiet_s=1.5, timeout_s=120)
    return timings


def _server_stage_ms(record: TurnLatency) -> float | None:
    if record.first_audio_ms is None:
        return None
    return float(record.first_audio_ms - record.eot_ms)


@pytest.mark.skipif(bool(MISSING_ENV), reason=f"live run needs {', '.join(MISSING_ENV)}")
async def test_live_five_turn_latency_run(
    pg_url: str,
    clean_db: object,
    make_user: Callable[[], Awaitable[UserId]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    cache_dir = Path(tempfile.gettempdir()) / "mockos-live-utterances"
    utterances = await load_utterances(cache_dir)
    assert len(utterances) == len(ANSWERS)

    user = await make_user()
    settings = Settings(  # type: ignore[call-arg]
        APP_ENV="test",
        DATABASE_URL=SecretStr(pg_url),
        DEEPGRAM_API_KEY=SecretStr(os.environ["DEEPGRAM_API_KEY"]),
        CARTESIA_API_KEY=SecretStr(os.environ["CARTESIA_API_KEY"]),
        OPENAI_API_KEY=SecretStr(os.environ["OPENAI_API_KEY"]),
        VOICE_ID_TECH=os.environ["VOICE_ID_TECH"],
        VOICE_ID_HR=os.environ["VOICE_ID_HR"],
        VOICE_ID_STRESS=os.environ["VOICE_ID_STRESS"],
        TURN_HOST="127.0.0.1",
        PISTON_URL="http://127.0.0.1:9",
        _env_file=None,
    )
    container = await build_container(settings)
    container.registry.register(TokenVerifier, LiveTokenVerifier())  # type: ignore[type-abstract]

    interview = container.registry.get(InterviewFacade)  # type: ignore[type-abstract]
    records: list[TurnLatency] = []
    recorded = interview.record_turn_latency

    def spy(session_id: SessionId, record: TurnLatency) -> None:
        records.append(record)
        recorded(session_id, record)

    monkeypatch.setattr(interview, "record_turn_latency", spy)

    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(settings, container=container),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
    )
    serving = asyncio.create_task(server.serve())
    await wait_until(lambda: server.started or serving.done(), timeout_s=60)
    assert server.started, "uvicorn did not start"

    headers = {"Authorization": f"Bearer test:{user}"}
    timings: list[TurnTiming] = []
    try:
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}/api/v1", headers=headers, timeout=30
        ) as http:
            profile = await http.put(
                "/me/profile",
                json={"full_name": "Live Candidate", "branch": "cs", "confirm_adult": True},
            )
            assert profile.status_code == 200, profile.text
            created = await http.post("/sessions", json={"mode": "full_panel", "branch": "cs"})
            assert created.status_code == 201, created.text
            session_id = created.json()["session_id"]
            candidate = await connect_candidate(http, session_id)
            try:
                timings = await run_conversation(candidate, utterances)
                candidate.channel.send(client_message("candidate.end_session"))
                await asyncio.sleep(2)  # let the last turn's record reach the interview
            finally:
                await candidate.close()
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, timeout=30)

    server_ms = [s for r in records if (s := _server_stage_ms(r)) is not None]
    client_ms = latencies_ms(timings)
    assert len(server_ms) >= len(utterances), f"server records: {len(server_ms)}"
    assert len(timings) == len(utterances)
    server_p50 = percentile(server_ms, 50)
    server_p95 = percentile(server_ms, 95)
    assert server_p50 is not None
    assert server_p50 < 800, server_p50
    assert server_p95 is not None
    assert server_p95 < 1500, server_p95

    judged = [r.speculation_hit for r in records]
    hit_rate = sum(judged) / len(judged) if judged else 0.0
    rows = [
        f"| {t.label} | server {server_ms[i]:.0f} ms | client {(t.latency_ms or 0):.0f} ms |"
        for i, t in enumerate(timings)
        if i < len(server_ms)
    ]
    client_p50 = percentile(client_ms, 50) or 0.0
    client_p95 = percentile(client_ms, 95) or 0.0
    REPORT_PATH.write_text(
        render_live_report(
            "Live latency run",
            {
                "server EndOfTurn -> first TTS audio P50": f"{server_p50:.0f} ms (gate < 800)",
                "server EndOfTurn -> first TTS audio P95": f"{server_p95:.0f} ms (gate < 1500)",
                "client candidate-stops -> bot audio P50": f"{client_p50:.0f} ms",
                "client candidate-stops -> bot audio P95": f"{client_p95:.0f} ms",
                "speculation hit rate": f"{hit_rate:.2f} ({sum(judged)}/{len(judged)})",
                "turns": str(len(timings)),
            },
            rows,
        )
    )
