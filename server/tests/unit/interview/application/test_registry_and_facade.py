"""Registry admission rules and facade conformance; the NFR-LAT-3 facade benchmark."""

import statistics
import time
from uuid import uuid4

import pytest

from mockos.modules.interview.application.errors import (
    CapacityFullError,
    SessionAlreadyActiveError,
)
from mockos.modules.interview.application.public import (
    InterviewFacade,
    TranscriptAppend,
    TurnSignals,
)
from mockos.modules.interview.application.registry import SessionRegistry
from mockos.modules.interview.application.services import InterviewService
from mockos.shared.types import SessionId, Speaker, UserId

from .conftest import Harness


def _uid() -> UserId:
    return UserId(uuid4())


def _sid() -> SessionId:
    return SessionId(uuid4())


def test_registry_reservation_counts_toward_capacity() -> None:
    """NFR-CAP-1: a reservation holds a slot before the session is admitted."""
    registry = SessionRegistry(capacity=1, retry_after_s=60)
    first, second = _uid(), _uid()
    registry.reserve(_sid(), first)
    with pytest.raises(CapacityFullError):
        registry.check_admissible(second)


def test_registry_blocks_second_session_for_same_user() -> None:
    registry = SessionRegistry(capacity=5, retry_after_s=60)
    user = _uid()
    registry.reserve(_sid(), user)
    with pytest.raises(SessionAlreadyActiveError):
        registry.check_admissible(user)


def test_cancelled_reservation_frees_the_slot() -> None:
    registry = SessionRegistry(capacity=1, retry_after_s=60)
    sid = _sid()
    registry.reserve(sid, _uid())
    registry.cancel_reservation(sid)
    assert registry.active_count == 0


def test_service_satisfies_interview_facade(harness: Harness) -> None:
    """The concrete service is usable wherever voice expects ``InterviewFacade``."""
    facade: InterviewFacade = harness.service
    assert isinstance(facade, InterviewService)


async def test_decide_and_commit_latency_median_under_5ms(harness: Harness) -> None:
    """NFR-LAT-3: the facade decision (snapshot build included) stays under 5 ms with 60 turns."""
    owner, sid = await harness.new_candidate_session()
    await harness.service.attach_pipeline(sid, owner)
    for i in range(60):
        harness.evaluation.next_comfort = 0.3 + (i % 5) * 0.05
        harness.service.append_transcript(
            sid,
            TranscriptAppend(
                speaker=Speaker.CANDIDATE, text="x", start_ms=i * 1000, end_ms=i * 1000 + 900
            ),
        )
    await harness.settle(200)
    samples: list[int] = []
    for _ in range(1000):
        start = time.perf_counter_ns()
        harness.service.decide_next_speaker(sid, TurnSignals(now_ms=60_000, silence_ms=0))
        samples.append(time.perf_counter_ns() - start)
    assert statistics.median(samples) / 1_000_000 < 5.0
