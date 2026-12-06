"""Produce a report export by driving the real product backend against the
in-process fixture controller. The output is labelled STANDALONE FIXTURE and
is a pipeline test input only; it is never live evidence.
"""

from __future__ import annotations

import secrets

import httpx
from fastapi.testclient import TestClient

from fixtures.controller.fixture_controller import create_fixture_app
from server.app import create_app
from server.config import load_settings

TARGET = {
    "target_ref": "lab-1",
    "policy_ref": "fixture-policy",
    "revision": "r1",
    "identity_refs": ["fixture-identity"],
    "expires_at": "2099-01-01T00:00:00Z",
    "environment": "synthetic_lab",
    "authorized": True,
}


def export_fixture_report() -> dict:
    token = secrets.token_urlsafe(24)  # ephemeral, in-memory only
    fixture = create_fixture_app(
        "valid",
        {token: {"identity_ref": "fx-bench-operator", "roles": ["operator", "viewer", "reviewer"]}},
        step_seconds=0.0,
        delay=0.0,
    )
    app = create_app(
        load_settings({"KESTREL_MODE": "standalone"}), transport=httpx.ASGITransport(app=fixture)
    )
    with TestClient(app) as client:
        csrf = client.post("/api/session", json={"token": token}).json()["data"]["csrf"]
        n = 0

        def post(path, data):
            nonlocal n
            n += 1
            res = client.post(
                path,
                json={"data": data},
                headers={"X-Kestrel-CSRF": csrf, "Idempotency-Key": f"bundle-{n:08d}"},
            )
            res.raise_for_status()
            return res.json()["data"]

        post("/api/v1/targets", TARGET)
        run = post(
            "/api/v1/runs",
            {"target_ref": "lab-1", "revision": "r1", "limits_ref": "fixture-model-limits"},
        )["run_id"]
        approval = client.get(f"/api/v1/runs/{run}/approvals").json()["data"]["items"][0]
        post(
            f"/api/v1/approvals/{approval['approval_id']}/decision",
            {"decision": "approve", "plan_digest": approval["plan_digest"], "reason_code": "benchmark"},
        )
        res = client.get(f"/api/v1/runs/{run}/report.json")
        res.raise_for_status()
        return res.json()
