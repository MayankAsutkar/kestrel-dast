"""The scan paces itself, slows down under strain, and retries only refusals that sent nothing."""

from __future__ import annotations

import asyncio
import importlib

import pytest

from integration.live_lab.common import WardenRefusal
from integration.live_lab.pacing import BASE_INTERVAL, MAX_INTERVAL, Pacer


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


def pacer() -> tuple[Pacer, Clock]:
    clock = Clock()
    return Pacer(clock, clock.sleep), clock


def test_normal_pace_stays_below_the_reviewed_rate():
    item, clock = pacer()

    async def run():
        for _ in range(21):
            await item.wait()

    asyncio.run(run())
    assert clock.now == pytest.approx(20 * BASE_INTERVAL) and 1 / BASE_INTERVAL < 12


def test_strain_slows_the_scan_and_recovery_restores_it():
    item, _ = pacer()
    for _ in range(9):
        item.observe(2.0)
    assert item.interval == MAX_INTERVAL and len(item.slowdowns) == 9
    for _ in range(30):
        item.observe(0.05)
    assert item.interval == BASE_INTERVAL


@pytest.fixture()
def controller(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("LAB_CONTROLLER_TOKEN", "synthetic")
    import integration.live_lab.controller as module

    return importlib.reload(module)


def test_only_rate_refusals_are_tried_again(controller, monkeypatch):
    calls = []

    def answers(*items):
        queue = list(items)

        async def call(*_):
            calls.append(1)
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        monkeypatch.setattr(controller, "warden_call", call)

    limited = WardenRefusal("/v1/execute", 429, {"code": "rate_limited"})
    item, _ = pacer()
    answers(limited, {"status": "completed"})
    result = asyncio.run(controller.execute_check(item, "run-a", {}, "id-alice"))
    assert result["status"] == "completed" and len(calls) == 2
    assert item.slowdowns[0]["reason"] == "rate_limit"

    for refusal in (
        WardenRefusal("/v1/execute", 429, {"code": "max_requests_exceeded"}),
        WardenRefusal("/v1/execute", 403, {"code": "denied"}),
    ):
        calls.clear()
        answers(refusal)
        with pytest.raises(WardenRefusal):
            asyncio.run(controller.execute_check(item, "run-a", {}, "id-alice"))
        assert len(calls) == 1
