"""Keeps the scan below Warden's shared rate and slows it further when the target struggles."""

from __future__ import annotations

import asyncio
import time

BASE_INTERVAL = 0.1  # ten requests per second, below the reviewed limit of twelve
MAX_INTERVAL = 1.6
STRAINED_SECONDS = 1.5


class Pacer:
    def __init__(self, clock=time.monotonic, sleep=asyncio.sleep):
        self.interval = BASE_INTERVAL
        self.slowdowns: list[dict] = []
        self._clock, self._sleep = clock, sleep
        self._last: float | None = None

    async def wait(self) -> None:
        if self._last is not None:
            remaining = self._last + self.interval - self._clock()
            if remaining > 0:
                await self._sleep(remaining)
        self._last = self._clock()

    def slow_down(self, reason: str) -> None:
        self.interval = min(self.interval * 2, MAX_INTERVAL)
        self.slowdowns.append(
            {"reason": reason, "seconds_between_requests": self.interval}
        )

    def observe(self, elapsed: float) -> None:
        """Slow answers halve the pace; healthy ones gradually restore it."""
        if elapsed >= STRAINED_SECONDS:
            self.slow_down("slow_response")
        elif self.interval > BASE_INTERVAL:
            self.interval = max(BASE_INTERVAL, self.interval * 0.8)

    def summary(self) -> dict:
        return {
            "normal_seconds_between_requests": BASE_INTERVAL,
            "slowdowns": self.slowdowns,
        }
