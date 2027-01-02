"""Product approval and export compatibility with both lab contracts. All traffic is intercepted."""

from pathlib import Path
from runpy import run_module
from types import SimpleNamespace

import httpx
import pytest

from tests.contract.test_lab_admission import OPERATOR, VIEWER, lab_controller, product
from tests.contract.test_lab_approval import CONFIRM, URL, finding, sign_in
from tests.contract.test_lab_tickets import DRAFT

TICKET = "/api/lab/findings/finding-a/ticket.md"
STATE = "/api/lab/tickets/finding-a"
DECIDED = {**CONFIRM, "at": "2027-01-01T01:00:00Z", "note": "Checked the evidence"}
APPROVAL = {"status": "confirmed", "history": [DECIDED]}
APPROVED = finding(review=APPROVAL, ticket_id=DRAFT["ticket_id"], accepted=True, reviewable=True)


@pytest.fixture
def peer():
    upstream = lab_controller()
    replies = {"/findings": [APPROVED]}

    def respond(request: httpx.Request):
        path = request.url.path
        if path not in replies:
            return upstream.handler(request)
        if request.method == "POST" and request.headers["authorization"] != f"Bearer {OPERATOR}":
            return httpx.Response(403, json={"detail": "private diagnostic"})
        payload = replies[path]
        return payload if isinstance(payload, httpx.Response) else httpx.Response(200, json=payload)

    with product("lab", httpx.MockTransport(respond)) as client:
        yield client, replies


@pytest.mark.parametrize("token", [OPERATOR, VIEWER])
@pytest.mark.parametrize("severity", ["high", "critical"])
def test_ticket_requires_current_open_confirmation_for_both_roles(peer, token, severity):
    client, replies = peer
    sign_in(client, token)
    record = APPROVED | {"severity": severity}
    for invalid in [
        {"review": None},
        {"review": {"status": "not_required"}},
        {"review": {"status": "waiting"}},
        {"review": {"status": "dismissed", "history": [DECIDED]}},
        {"review": {"status": "confirmed", "history": []}},
        {"reviewable": False},
        {"ticket_id": None},
        {"ticket_id": "unknown"},
        {"accepted": False},
        {"audit_integrity": "invalid"},
        {"evidence_complete": False},
        {"evidence_refs": []},
        {"review_required": True},
        {"latest_run_id": "run-changed"},
        {"status": "resolved"},
        {"severity": "unknown"},
    ]:
        replies["/findings"] = [record | invalid]
        denied = client.get(TICKET)
        assert denied.status_code == 409 and "content-disposition" not in denied.headers
    for history in [
        [DECIDED | {"run_id": "run-3"}],
        [DECIDED | {"decision": "dismiss"}],
        [DECIDED | {"at": "2027-01-32T01:00:00Z"}],
        [DECIDED | {"decision": "dismiss"}, DECIDED],
        ["invalid"],
    ]:
        replies["/findings"] = [record | {"review": APPROVAL | {"history": history}}]
        assert client.get(TICKET).status_code == 409
    replies["/findings"] = [record, record]
    assert client.get(TICKET).status_code == 502
    replies["/findings"] = [record]
    assert client.get(TICKET + "?run_id=run-old").status_code == 409
    assert client.get(TICKET + "?run_id=run-4").status_code == 200
    assert client.get(TICKET.replace("/lab/", "/v1/")).status_code == 404


def test_legacy_read_and_optional_records_keep_their_shapes(peer):
    client, replies = peer
    sign_in(client, VIEWER)
    old = finding(severity="medium")
    del old["review"]
    replies["/findings"] = [old]
    assert client.get("/api/lab/findings").json()["data"] == [old]
    assert client.get(TICKET).status_code == 200
    old["severity"] = "high"
    assert client.get(TICKET).status_code == 409
    detail = {
        "run_id": "run-4",
        "inventory": [{"classification": "unknown", "traffic": {"source": "sample", "window_days": 90}}],
        "release_checks": {"rules": [{"outcome": "inconclusive"}]},
        "extra_tests": {"rules": []},
    }
    replies["/runs/run-4"] = detail
    assert client.get("/api/lab/runs/run-4").json()["data"] == detail


def test_server_ticket_preserves_history_without_raw_records(peer):
    client, replies = peer
    sign_in(client)
    old = DECIDED | {"run_id": "run-3", "decision": "dismiss", "note": "PRIVATE"}
    new = DECIDED | {
        "note": 'Checked. lab@example.test session_id="example PRIVATE" https://invalid.test/PRIVATE'
    }
    replies["/findings"] = [
        APPROVED
        | {
            "review": {"status": "confirmed", "history": [old, new]},
            "first_run_id": "run-3",
            "original_evidence_refs": ["ev-opening"],
            "occurrences": [
                {"run_id": "run-4", "lifecycle": "reopened", "outcome": "violation", "raw": "PRIVATE"}
            ],
            "financial": {"fare_minor": 12000, "paid_minor": 11000, "refunded_minor": 15000},
            "request": "PRIVATE",
            "owner_team": {"raw": "PRIVATE"},
            "evidence_run_id": "run-related",
            "affected_page": "https://invalid.test/PRIVATE",
        }
    ]
    response = client.get(TICKET)
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    for value in (
        DRAFT["ticket_id"],
        "ev-opening",
        "run-related",
        "reopened",
        "dismiss",
        "confirm",
        "Approved by a person",
        "expected 12000, paid 11000, refunded 15000",
    ):
        assert value in response.text
    for value in ("PRIVATE", "@example", "abcdef123456", "<script>", "invalid.test"):
        assert value not in response.text


def test_decision_response_matches_request_and_never_echoes_diagnostic(peer):
    client, replies = peer
    headers = sign_in(client)
    path = "/findings/finding-a/decision"
    for bad in [{"run_id": "run-3"}, {"finding_id": "finding-b"}, {"review": {"status": "dismissed"}}]:
        replies[path] = APPROVED | bad
        assert client.post(URL, json=CONFIRM, headers=headers).status_code == 502
    for status in [404, 409, 422]:
        replies[path] = httpx.Response(status, json={"detail": "PRIVATE"})
        result = client.post(URL, json=CONFIRM, headers=headers)
        assert result.status_code == status and "PRIVATE" not in result.text
    replies[path] = APPROVED
    assert client.post(URL, json=CONFIRM, headers=headers).json()["data"] == APPROVED


def test_legacy_review_and_ticket_commands_require_authorization(peer):
    client, replies = peer
    headers = sign_in(client, VIEWER)
    replies["/findings/finding-a/decision"] = APPROVED
    replies["/tickets/finding-a"] = DRAFT
    assert client.post(URL, json=CONFIRM, headers=headers).status_code == 403
    for action in ("draft", "approve", "reject"):
        result = client.post(STATE, json={"action": action, "run_id": "run-4"}, headers=headers)
        assert result.status_code == 403 and "private diagnostic" not in result.text


def test_ticket_state_cannot_claim_an_absent_or_conflicting_decision(peer):
    client, replies = peer
    headers = sign_in(client)
    decision = {
        "run_id": "run-4",
        "reviewed_at": DECIDED["at"],
        "reviewer_role": "lab operator",
        "decision": "approved",
    }
    record = DRAFT | {
        "finding_id": "finding-a",
        "run_id": "run-4",
        "status": "approved",
        "decisions": [decision],
    }
    path = "/tickets/finding-a"
    for bad in [
        {"ticket_id": None},
        {"decisions": []},
        {"decisions": [decision, decision]},
        {"status": "rejected"},
        {"decisions": [decision | {"run_id": "other"}]},
    ]:
        replies[path] = record | bad
        assert client.get(STATE).status_code == 502
    replies[path] = record
    assert client.get(STATE).json()["data"] == record
    result = client.post(STATE, json={"run_id": "run-4", "action": "reject"}, headers=headers)
    assert result.status_code == 502
    replies[path] = httpx.Response(422, json={"detail": "PRIVATE"})
    result = client.post(STATE, json={"run_id": "run-4", "action": "reject"}, headers=headers)
    assert result.status_code == 422 and "PRIVATE" not in result.text


def test_product_and_controller_share_one_review_ledger(tmp_path, monkeypatch):
    """Join the two real in-process apps, using only a synthetic record and an isolated database."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[4]))
    monkeypatch.setenv("LAB_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("LAB_OPERATOR_TOKEN", OPERATOR)
    monkeypatch.setenv("LAB_VIEWER_TOKEN", VIEWER)
    from integration.tests.test_lab_tickets import FINDING, record

    # Controller initializes storage on import. Never share its module state with another test.
    lab = SimpleNamespace(
        **run_module(
            "integration.live_lab.controller", run_name="integration.live_lab._review_test", alter_sys=True
        )
    )
    assert lab.database.parent == tmp_path
    record(lab, "run-one")

    class LocalReview(httpx.ASGITransport):
        async def handle_async_request(self, request):
            if request.url.path == "/v1/health":
                # No contact with the Controller's dependencies.
                return lab_controller().handler(request)
            return await super().handle_async_request(request)

    path = "/api/lab/findings/" + FINDING
    ticket, state = path + "/ticket.md", "/api/lab/tickets/" + FINDING
    confirm = {"decision": "confirm", "run_id": "run-one", "note": "Reviewed."}
    with product("lab", LocalReview(app=lab.app)) as client:
        viewer = sign_in(client, VIEWER)
        assert client.post(path + "/decision", headers=viewer, json=confirm).status_code == 403
        assert client.get(ticket).status_code == 409
        operator = sign_in(client)
        draft = client.post(state, headers=operator, json={"action": "draft", "run_id": "run-one"}).json()[
            "data"
        ]
        assert draft["status"] == "awaiting_review"
        assert client.get(ticket).status_code == 409
        assert client.post(path + "/decision", headers=operator, json=confirm).status_code == 200
        assert client.post(path + "/decision", headers=operator, json=confirm).status_code == 409
        approved = client.get(state).json()["data"]
        assert approved["status"] == "approved" and approved["ticket_id"] == draft["ticket_id"]
        for role in (OPERATOR, VIEWER):
            sign_in(client, role)
            response = client.get(ticket + "?run_id=run-one")
            assert response.status_code == 200
            assert draft["ticket_id"] in response.text and "SENSITIVE" not in response.text
        record(lab, "run-two")
        assert client.get(ticket + "?run_id=run-one").status_code == 409
        assert client.get(ticket).status_code == 409
        operator = sign_in(client)
        dismissal = {"decision": "dismiss", "run_id": "run-two", "note": "Needs new evidence."}
        assert client.post(path + "/decision", headers=operator, json=dismissal).status_code == 200
        assert client.get(ticket).status_code == 409
        history = client.get(state).json()["data"]
        assert history["ticket_id"] == draft["ticket_id"]
        assert [item["decision"] for item in history["decisions"]] == ["rejected", "approved"]
