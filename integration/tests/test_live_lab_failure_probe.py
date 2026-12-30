"""The failure probe waits for real terminal and recovery evidence."""

from __future__ import annotations

import pytest

from integration.live_lab import failure_probe


class Response:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class Client:
    def __init__(self, states):
        self.states = iter(states)
        self.calls = 0

    def get(self, url, headers=None):
        self.calls += 1
        return Response(next(self.states))


def test_waits_for_delayed_terminal_failure(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(failure_probe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(
        failure_probe.time,
        "sleep",
        lambda delay: clock.__setitem__(0, clock[0] + delay),
    )
    client = Client(
        [{"state": "running"}] * 110
        + [{"state": "incomplete", "error": "discovery unavailable", "tests": []}]
    )
    detail = failure_probe.wait_for_terminal(client, "run-test", {})
    assert detail["state"] == "incomplete"
    assert client.calls == 111
    assert clock[0] >= 20


def test_terminal_timeout_is_bounded(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(failure_probe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(
        failure_probe.time,
        "sleep",
        lambda delay: clock.__setitem__(0, clock[0] + delay),
    )
    client = Client([{"state": "running"}] * 200)
    with pytest.raises(RuntimeError, match="did not reach a terminal state"):
        failure_probe.wait_for_terminal(client, "run-test", {})
    assert clock[0] == 30


def test_recovery_requires_ready_within_deadline(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(failure_probe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(
        failure_probe.time,
        "sleep",
        lambda delay: clock.__setitem__(0, clock[0] + delay),
    )
    assert failure_probe.wait_for_recovery(
        Client([{"ready": False}] * 4 + [{"ready": True}])
    )
    clock[0] = 0
    assert not failure_probe.wait_for_recovery(Client([{"ready": False}] * 100))


@pytest.mark.parametrize(
    ("detail", "health_restored", "expected"),
    [
        (
            {"state": "incomplete", "error": "discovery unavailable", "tests": []},
            True,
            True,
        ),
        (
            {"state": "running", "error": "discovery unavailable", "tests": []},
            True,
            False,
        ),
        ({"state": "incomplete", "error": "", "tests": []}, True, False),
        (
            {"state": "incomplete", "error": "discovery unavailable", "tests": [{}]},
            True,
            False,
        ),
        ({"state": "incomplete", "error": "discovery unavailable"}, True, False),
        (
            {"state": "incomplete", "error": "discovery unavailable", "tests": []},
            False,
            False,
        ),
    ],
)
def test_requires_qualifying_failure_and_recovery(detail, health_restored, expected):
    assert failure_probe.qualifies(detail, health_restored) is expected
