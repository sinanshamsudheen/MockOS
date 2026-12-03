"""Tracked fire-and-forget tasks.

Every background coroutine goes through ``fire_and_forget`` so exceptions are logged and
tasks are cancelled on shutdown. ``bounded=True`` applies the background-work semaphore
(evaluator scoring, report generation, parsing, ingestion); audio-path write-behinds use
the unbounded default so they never queue behind slow work.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

logger = logging.getLogger(__name__)


class TaskSupervisor:
    def __init__(self, concurrency: int = 8) -> None:
        self._tasks: set[asyncio.Task[Any]] = set()
        self._semaphore = asyncio.Semaphore(concurrency)

    @property
    def active(self) -> int:
        return len(self._tasks)

    def spawn[T](
        self, coro: Coroutine[Any, Any, T], *, name: str, bounded: bool = False
    ) -> asyncio.Task[T | None]:
        task = asyncio.create_task(self._run(coro, name=name, bounded=bounded), name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _run[T](self, coro: Coroutine[Any, Any, T], *, name: str, bounded: bool) -> T | None:
        try:
            if bounded:
                async with self._semaphore:
                    return await coro
            return await coro
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("background task %s failed", name)
            return None

    async def drain(self, grace_s: float = 5.0) -> None:
        """Wait for running tasks (tests and graceful shutdown)."""
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=grace_s)

    async def shutdown(self, grace_s: float = 5.0) -> None:
        tasks = set(self._tasks)
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=grace_s)


_supervisor = TaskSupervisor()


def configure(concurrency: int) -> TaskSupervisor:
    global _supervisor
    _supervisor = TaskSupervisor(concurrency)
    return _supervisor


def supervisor() -> TaskSupervisor:
    return _supervisor


def fire_and_forget[T](
    coro: Coroutine[Any, Any, T], *, name: str = "task", bounded: bool = False
) -> asyncio.Task[T | None]:
    return _supervisor.spawn(coro, name=name, bounded=bounded)
