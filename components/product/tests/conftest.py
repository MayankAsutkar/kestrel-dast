"""Shared test wiring: product app <-> in-process fixture controller.

These are CONTRACT tests against a labelled local double (fixture), plus real
tests of the product's own logic. Nothing here talks to a network or target.
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fixtures.controller.fixture_controller import create_fixture_app  # noqa: E402
from server.app import create_app  # noqa: E402
from server.config import load_settings  # noqa: E402

OPERATOR = "test-operator-token"
VIEWER = "test-viewer-token"
DEPLOYER = "test-deployer-token"
TOKENS = {
    OPERATOR: {"identity_ref": "fx-operator-1", "roles": ["operator", "viewer", "reviewer"]},
    VIEWER: {"identity_ref": "fx-viewer-1", "roles": ["viewer"]},
    DEPLOYER: {"identity_ref": "fx-ci-1", "roles": ["deployer"]},
}

TARGET = {
    "target_ref": "lab-1",
    "policy_ref": "fixture-policy",
    "revision": "r1",
    "identity_refs": ["fixture-identity"],
    "expires_at": "2099-01-01T00:00:00Z",
    "environment": "synthetic_lab",
    "authorized": True,
}


class Harness:
    def __init__(self, scenario="valid", step_seconds=0.0, delay=0.0, env=None, retest_outcome="fixed"):
        settings = load_settings({"KESTREL_MODE": "standalone", **(env or {})})
        # A lab-mode Product admits only the live-lab "lab" admission mode.
        admission = "lab" if settings.mode == "lab" else "standalone_fixture"
        self.fixture = create_fixture_app(
            scenario, TOKENS, step_seconds, delay, retest_outcome, admission_mode=admission
        )
        self.app = create_app(settings, transport=httpx.ASGITransport(app=self.fixture))
        self.client = TestClient(self.app)
        self.csrf = None
        self._n = 0

    @property
    def state(self):
        return self.fixture.state.fixture

    def login(self, token=OPERATOR):
        res = self.client.post("/api/session", json={"token": token})
        assert res.status_code == 200, res.text
        self.csrf = res.json()["data"]["csrf"]
        return res

    def key(self) -> str:
        self._n += 1
        return f"test-key-{self._n:08d}"

    def post(self, path, data, *, key=None, csrf=True, headers=None):
        hdrs = {"Idempotency-Key": key or self.key()}
        if csrf and self.csrf:
            hdrs["X-Kestrel-CSRF"] = self.csrf
        hdrs.update(headers or {})
        return self.client.post(path, json={"data": data}, headers=hdrs)

    def start_run(self):
        assert self.post("/api/v1/targets", TARGET).status_code == 200
        res = self.post("/api/v1/runs", {"target_ref": "lab-1", "revision": "r1", "limits_ref": "lab-limits"})
        assert res.status_code == 200, res.text
        return res.json()["data"]["run_id"]

    def approve(self, run_id, decision="approve"):
        page = self.client.get(f"/api/v1/runs/{run_id}/approvals").json()["data"]
        approval = page["items"][0]
        return self.post(
            f"/api/v1/approvals/{approval['approval_id']}/decision",
            {"decision": decision, "plan_digest": approval["plan_digest"], "reason_code": "reviewed"},
        )

    def close(self):
        self.client.close()


@pytest.fixture
def harness():
    h = Harness()
    with h.client:
        yield h


@pytest.fixture
def make_harness():
    made = []

    def factory(**kwargs):
        h = Harness(**kwargs)
        h.client.__enter__()
        made.append(h)
        return h

    yield factory
    for h in made:
        h.client.__exit__(None, None, None)
