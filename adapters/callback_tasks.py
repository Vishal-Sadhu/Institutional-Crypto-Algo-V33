"""Tracked asyncio callback scheduling — no fire-and-forget tasks."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Optional, Set

logger = logging.getLogger(__name__)

_EXC_LOG_INTERVAL_S = 5.0


class CallbackTaskTracker:
    def __init__(self, label: str) -> None:
        self.label = label
        self._tasks: Set[asyncio.Task] = set()
        self._last_exc_log = 0.0

    def schedule(self, cb: Callable[..., Any], *args: Any) -> None:
        try:
            result = cb(*args)
        except Exception as exc:
            self._log_exc("sync", exc)
            return
        if not asyncio.iscoroutine(result):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            result.close()
            logger.warning("%s callback coroutine dropped: no running loop", self.label)
            return
        task = loop.create_task(result, name=f"{self.label}:cb")
        self._tasks.add(task)
        task.add_done_callback(self._on_done)

    def _on_done(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            self._log_exc("task", exc)

    def _log_exc(self, kind: str, exc: BaseException) -> None:
        now = time.monotonic()
        if now - self._last_exc_log < _EXC_LOG_INTERVAL_S:
            logger.debug("%s %s callback error: %s", self.label, kind, exc)
            return
        self._last_exc_log = now
        logger.warning("%s %s callback error: %s", self.label, kind, exc)

    async def shutdown(self) -> None:
        pending = list(self._tasks)
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._tasks.clear()

    @property
    def pending_count(self) -> int:
        return len(self._tasks)
