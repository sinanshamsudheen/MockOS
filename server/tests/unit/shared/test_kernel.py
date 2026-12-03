"""Shared kernel: event bus, task supervisor, errors, ids, settings."""

from __future__ import annotations

import asyncio

import pytest

from mockos.shared.clock import SessionClock
from mockos.shared.config import Settings
from mockos.shared.errors import ConflictError, ServiceUnavailableError
from mockos.shared.events import EventBus, SessionInterrupted
from mockos.shared.tasks import TaskSupervisor, fire_and_forget, supervisor
from mockos.shared.types import SessionId, new_id


async def test_event_bus_dispatches_to_subscribers_without_blocking() -> None:
    bus = EventBus()
    seen: list[SessionId] = []

    async def handler(event: SessionInterrupted) -> None:
        seen.append(event.session_id)

    bus.subscribe(SessionInterrupted, handler)
    sid = SessionId(new_id())
    bus.publish(SessionInterrupted(session_id=sid))
    await supervisor().drain()
    assert seen == [sid]


async def test_publish_and_wait_isolates_handler_failures() -> None:
    bus = EventBus()
    calls: list[str] = []

    async def bad(_: SessionInterrupted) -> None:
        raise RuntimeError("boom")

    async def good(_: SessionInterrupted) -> None:
        calls.append("good")

    bus.subscribe(SessionInterrupted, bad)
    bus.subscribe(SessionInterrupted, good)
    await bus.publish_and_wait(SessionInterrupted(session_id=SessionId(new_id())))
    assert calls == ["good"]


async def test_task_supervisor_logs_and_swallows_exceptions() -> None:
    sup = TaskSupervisor(concurrency=1)

    async def boom() -> int:
        raise ValueError("x")

    task = sup.spawn(boom(), name="boom")
    assert await task is None


async def test_bounded_tasks_respect_concurrency() -> None:
    sup = TaskSupervisor(concurrency=1)
    running = 0
    peak = 0

    async def work() -> None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1

    for _ in range(3):
        sup.spawn(work(), name="w", bounded=True)
    await sup.drain()
    assert peak == 1


async def test_shutdown_cancels_running_tasks() -> None:
    sup = TaskSupervisor()
    task = sup.spawn(asyncio.sleep(10), name="sleep")
    await sup.shutdown(grace_s=1)
    assert task.cancelled()


def test_fire_and_forget_requires_running_loop() -> None:
    async def noop() -> None:
        return None

    coro = noop()
    with pytest.raises(RuntimeError):
        fire_and_forget(coro)
    coro.close()


def test_problem_details_carry_stable_code_and_retry_after() -> None:
    problem = ServiceUnavailableError("busy", retry_after_s=60).to_problem()
    assert problem.code == "service_unavailable"
    assert problem.status == 503
    assert problem.retry_after_s == 60
    assert problem.type.endswith("/service_unavailable")
    assert ConflictError().to_problem().status == 409


def test_new_id_is_time_ordered_uuid7() -> None:
    a, b = new_id(), new_id()
    assert a.version == 7
    assert a < b


def test_session_clock_supports_resume_offset() -> None:
    assert SessionClock(offset_ms=5000).now_ms() >= 5000


def test_settings_load_with_zero_env() -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.MAX_CONCURRENT_SESSIONS == 2
    assert s.DATABASE_URL is None
    assert s.jwks_url is None


def test_settings_derive_supabase_urls() -> None:
    s = Settings(SUPABASE_URL="https://abc.supabase.co/", _env_file=None)  # type: ignore[call-arg]
    assert s.jwt_issuer == "https://abc.supabase.co/auth/v1"
    assert s.jwks_url == "https://abc.supabase.co/auth/v1/.well-known/jwks.json"
