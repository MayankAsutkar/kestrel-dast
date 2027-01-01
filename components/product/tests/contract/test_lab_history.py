"""Offline history, permission and stop checks at the Product boundary."""

import pytest
from fastapi import Request
from fastapi.responses import JSONResponse, Response


@pytest.fixture
def records(make_harness, monkeypatch):
    h = make_harness(env={"KESTREL_MODE": "lab"})
    h.login()
    upstream = h.app.state.client.call

    async def lab_health(method, path, **kwargs):
        result = await upstream(method, path, **kwargs)
        return result | {"mode": "lab"} if path == "/v1/health" else result

    monkeypatch.setattr(h.app.state.client, "call", lab_health)
    h.replies = {"/role": {"role": "viewer"}, "/runs/old": {"run_id": "old"}}

    @h.fixture.api_route("/{path:path}", methods=["GET", "POST"])
    async def reply(request: Request, path: str):
        assert request.headers["authorization"] == "Bearer test-operator-token"
        return h.replies["/" + path + ("?" + request.url.query if request.url.query else "")]

    return h


def test_old_run_and_cursor(records):
    path = "/findings/old/history?limit=30&before=32"
    records.replies[path] = {"items": [{"id": 31, "run_id": "old"}], "next_before": 2}
    result = records.client.get("/api/lab/findings/old/history?before=32")
    assert result.json()["data"] == records.replies[path]
    assert records.client.get("/api/lab/findings/old/history?before=0").status_code == 400
    assert records.client.get("/api/lab/runs/old").json()["data"]["run_id"] == "old"
    records.replies["/runs/old"] = {"run_id": "other"}
    assert records.client.get("/api/lab/runs/old").status_code == 502
    records.client.cookies.clear()
    assert records.client.get("/api/lab/runs/old").status_code == 401


def test_halt_checks_permissions_and_redacts(records):
    path = "/runs/old/halt"
    assert records.client.get("/api/lab/role").json()["data"]["role"] == "viewer"
    assert records.post("/api/lab" + path, {}, csrf=False).status_code == 403
    records.replies[path] = JSONResponse({"detail": "PRIVATE"}, status_code=403)
    response = records.post("/api/lab" + path, {})
    assert response.status_code == 403 and "PRIVATE" not in response.text
    records.replies[path] = {"status": "halted", "extra": "PRIVATE"}
    response = records.post("/api/lab" + path, {})
    assert response.json()["data"]["status"] == "halted" and "PRIVATE" not in response.text
    records.replies[path] = {"status": "unknown"}
    assert records.post("/api/lab" + path, {}).status_code == 502


def test_bad_role_is_never_operator(records):
    for bad in [Response("PRIVATE"), {"role": "operator", "other": "PRIVATE"}, {"role": "unknown"}]:
        records.replies["/role"] = bad
        response = records.client.get("/api/lab/role")
        assert response.status_code == 502 and "PRIVATE" not in response.text
