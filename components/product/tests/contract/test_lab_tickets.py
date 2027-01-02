"""Ticket proxies use only the admitted local lab client. Never contact the network."""

import pytest
from fastapi import Request
from fastapi.responses import JSONResponse

PATH = "/api/lab/tickets/finding-case"
PAYLOAD = {"run_id": "run-one", "action": "draft"}
DRAFT = {
    "finding_id": "finding-case",
    "ticket_id": "KT-" + "e" * 32,
    "run_id": "run-one",
    "created_at": "2026-12-18T14:05:22Z",
    "status": "draft",
    "decisions": [],
    "can_review": True,
    "reviewable": False,
}


@pytest.fixture
def lab(make_harness, monkeypatch):
    h = make_harness(env={"KESTREL_MODE": "lab"})
    h.login()
    call = h.app.state.client.call

    async def lab_health(method, path, **kwargs):
        result = await call(method, path, **kwargs)
        # The Product fixture always advertises standalone health. Model the lab peer explicitly.
        return result | {"mode": "lab"} if path == "/v1/health" else result

    monkeypatch.setattr(h.app.state.client, "call", lab_health)

    @h.fixture.api_route("/tickets/finding-case", methods=["GET", "POST"])
    async def tickets(request: Request):
        assert request.headers["authorization"] == "Bearer test-operator-token"
        if request.method == "POST":
            assert await request.json() == PAYLOAD
        return h.reply

    h.reply = DRAFT
    return h


def test_no_standalone_fallback(harness):
    harness.login()
    assert harness.client.get(PATH).status_code == 404
    assert harness.post(PATH, PAYLOAD).status_code == 404


def test_incompatible_controller_refused(make_harness):
    h = make_harness(env={"KESTREL_MODE": "lab"})
    h.login()
    assert h.client.get(PATH).status_code == 503
    assert h.post(PATH, PAYLOAD).status_code == 503


def test_ticket_guards(lab):
    assert lab.post(PATH, PAYLOAD, csrf=False).status_code == 403
    assert lab.post(PATH, PAYLOAD, headers={"Origin": "https://invalid.test"}).status_code == 403
    assert lab.post(PATH, PAYLOAD | {"comment": "free text"}).status_code == 400
    assert lab.post(PATH, PAYLOAD | {"action": "delete"}).status_code == 400
    assert lab.client.get(PATH.replace("finding-case", "bad.ref")).status_code == 400
    lab.client.cookies.clear()
    assert lab.client.get(PATH).status_code == 401


def test_ticket_proxy_and_redaction(lab):
    assert lab.client.get(PATH).json()["data"] == DRAFT
    assert lab.post(PATH, PAYLOAD).json()["data"] == DRAFT
    for upstream, expected in [(401, 403), (404, 404), (409, 409), (500, 503)]:
        lab.reply = JSONResponse({"detail": "SENSITIVE"}, status_code=upstream)
        response = lab.post(PATH, PAYLOAD)
        assert response.status_code == expected
        assert "SENSITIVE" not in response.text
    lab.reply = DRAFT | {"token": "SENSITIVE"}
    malformed = lab.client.get(PATH)
    assert malformed.status_code == 502
    assert "SENSITIVE" not in malformed.text
    lab.reply = DRAFT | {"run_id": "run-different"}
    assert lab.post(PATH, PAYLOAD).status_code == 502
