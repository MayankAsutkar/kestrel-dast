"""Lab approval and ticket routes: operator-only, CSRF-protected, and no ticket before approval."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from server import app as product_app
from server.config import load_settings
from tests.contract.test_lab_admission import OPERATOR, VIEWER, lab_controller


def finding(**changes):
    return {
        "finding_id": "finding-a",
        "title": "Page <script>alert(1)</script> leaks",
        "severity": "critical",
        "severity_reason": "Anyone can read it.",
        "owner_team": "Bookings API team",
        "status": "open",
        "revision": "lab-rev-4",
        "run_id": "run-4",
        "confirmed_at": "2027-01-01T00:00:00Z",
        "business_rule": "Sign-in is required.",
        "expected": "Denied.",
        "observed_reason": "It opened with Bearer abcdef123456.",
        "potential_impact": "Data leak.",
        "remediation": "Check the session.",
        "evidence_refs": ["ev-1"],
        "review": {"status": "waiting", "history": []},
        **changes,
    }


@pytest.fixture()
def lab(monkeypatch):
    base, records, posts = lab_controller(), [finding()], []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/findings":
            return httpx.Response(200, json=records)
        if request.url.path.endswith("/decision"):
            posts.append(json.loads(request.content))
            if request.headers["authorization"] != f"Bearer {OPERATOR}":
                return httpx.Response(401, json={"detail": "operator authentication required"})
            if posts[-1]["run_id"] != "run-4":
                return httpx.Response(409, json={"detail": "newer evidence exists; review it first"})
            return httpx.Response(200, json=finding(review={"status": "confirmed", "history": []}))
        return base.handler(request)

    transport, real = httpx.MockTransport(handler), httpx.AsyncClient
    monkeypatch.setattr(product_app.httpx, "AsyncClient", lambda **kw: real(**{**kw, "transport": transport}))
    settings = load_settings({"KESTREL_MODE": "lab"})
    with TestClient(product_app.create_app(settings, transport=transport)) as client:
        yield client, records, posts


def sign_in(client, token=OPERATOR):
    csrf = client.post("/api/session", json={"token": token}).json()["data"]["csrf"]
    return {"X-Kestrel-CSRF": csrf, "Idempotency-Key": "decision-0001"}


URL = "/api/lab/findings/finding-a/decision"
CONFIRM = {"decision": "confirm", "run_id": "run-4"}


def test_decision_needs_session_csrf_and_valid_body(lab):
    client, _, posts = lab
    assert client.post(URL, json=CONFIRM).status_code == 401
    headers = sign_in(client)
    assert client.post(URL, json=CONFIRM).status_code == 403
    for bad in ({"decision": "approve", "run_id": "run-4"}, {**CONFIRM, "severity": "low"}, {}):
        assert client.post(URL, json=bad, headers=headers).status_code == 400
    assert posts == []
    done = client.post(URL, json=CONFIRM, headers=headers)
    assert done.json()["data"]["review"]["status"] == "confirmed"
    stale = client.post(URL, json={**CONFIRM, "run_id": "run-3"}, headers=headers)
    assert stale.status_code == 409 and "newer evidence" in stale.json()["error"]["message"]


def test_viewer_cannot_decide_and_stays_signed_in(lab):
    client, *_ = lab
    headers = sign_in(client, VIEWER)
    assert client.post(URL, json=CONFIRM, headers=headers).status_code == 403
    assert client.get("/api/session").json()["data"]["authenticated"] is True


def test_ticket_only_after_approval(lab):
    client, records, _ = lab
    url = "/api/lab/findings/finding-a/ticket.md"
    assert client.get(url).status_code == 401
    sign_in(client)
    assert client.get(url).status_code == 409
    records[0] = finding(review={"status": "dismissed", "history": []})
    assert client.get(url).status_code == 409
    decided = {"decision": "confirm", "note": "Checked", "at": "2027-01-01T01:00:00Z", "run_id": "run-4"}
    records[0] = finding(review={"status": "confirmed", "history": [decided]})
    ticket = client.get(url)
    assert ticket.status_code == 200 and "attachment" in ticket.headers["content-disposition"]
    for part in ("Bookings API team", "Check the session", "ev", "Checked", "CRITICAL"):
        assert part in ticket.text
    assert "<script>" not in ticket.text and "abcdef123456" not in ticket.text
    assert client.get("/api/lab/findings/finding-b/ticket.md").status_code == 404
