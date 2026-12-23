"""Hosted demo security and lifecycle, using only isolated synthetic records."""

import asyncio
import secrets

import httpx
import pytest
from fastapi.testclient import TestClient

import demo_runtime as demo
from server.app import create_app
from server.config import ConfigError
from tests.conftest import TARGET

HOST = "operator.example.test"
ORIGIN = f"https://{HOST}"
TOKEN = secrets.token_urlsafe(32)
ENV = {"RENDER_EXTERNAL_HOSTNAME": HOST, "PORT": "10437", "KESTREL_DEMO_TOKEN": TOKEN}


@pytest.mark.parametrize(
    "bad",
    [
        {"PORT": "8195"},
        {"PORT": "0"},
        {"KESTREL_MODE": "integrated"},
        {"KESTREL_CONTROLLER_URL": "https://elsewhere.invalid"},
        {"KESTREL_DEMO_TOKEN": "short"},
        {"GOOGLE_OAUTH_ENABLED": "true"},
        {"WEB_CONCURRENCY": "2"},
        {"RENDER_EXTERNAL_HOSTNAME": "user@host.test"},
        {"RENDER_EXTERNAL_HOSTNAME": "*.test"},
        {"RENDER_EXTERNAL_HOSTNAME": ""},
    ],
)
def test_cloud_rejects_ambiguous_config(bad):
    with pytest.raises(ConfigError):
        demo.configuration(ENV | bad)


@pytest.fixture
def hosted():
    settings = demo.configuration(ENV)
    assert settings.port == 10437 and settings.bind_host == "0.0.0.0"
    assert settings.controller_url == "http://127.0.0.1:8195"
    assert settings.max_sessions == 1 and settings.cookie_secure and not settings.google_oauth_enabled
    fixture = demo.fixture_app(TOKEN)
    fixture.state.fixture.step_seconds = 0
    app = create_app(settings, transport=httpx.ASGITransport(app=fixture))
    with TestClient(app, base_url=ORIGIN) as client:
        yield client, fixture.state.fixture


def test_cloud_readiness_and_isolation(hosted):
    client, state = hosted
    assert client.get("/readyz").json() == {"ready": True}
    assert client.get("/api/demo/workspace").status_code == 401
    assert client.get("/api/v1/runs/fx-run-0001").status_code == 401
    assert client.get("/api/meta").json()["data"]["synthetic_demo"] is True
    for path in ("/fixture/state", "/v1/auth/session", "/server/app.py", "/.env"):
        assert client.get(path).status_code == 404
    for scenario in ("not_ready", "unavailable", "stale_version"):
        state.scenario = scenario
        assert client.get("/readyz").status_code == 503
    state.scenario = "unavailable"
    assert client.post("/api/session", headers={"Origin": ORIGIN}, json={"token": TOKEN}).status_code == 503
    assert "kestrel_session" not in client.cookies


def test_cloud_proxy_and_session(hosted):
    client, _ = hosted
    path = "/api/session"
    for origin in (None, "null", "https://other.test", "http://" + HOST):
        headers = {"X-Forwarded-Proto": "https", "X-Forwarded-Host": HOST}
        if origin:
            headers["Origin"] = origin
        assert client.post(path, headers=headers, json={"token": TOKEN}).status_code == 403
    client.headers.update({"Origin": ORIGIN, "X-Forwarded-Proto": "http"})
    assert client.get(path, headers={"Host": "other.test"}).status_code == 400
    assert client.post(path, json={"token": "wrong"}).status_code == 401
    assert "kestrel_session" not in client.cookies
    first = client.post(path, json={"token": TOKEN})
    assert first.status_code == 200 and TOKEN not in first.text
    for flag in ("Secure", "HttpOnly", "SameSite=strict"):
        assert flag in first.headers["set-cookie"]
    old = client.cookies["kestrel_session"]
    second = client.post(path, json={"token": TOKEN})
    assert second.status_code == 200 and old != client.cookies["kestrel_session"]
    current = client.cookies["kestrel_session"]
    client.cookies.clear()
    assert client.post(path, json={"token": TOKEN}).status_code == 503
    client.cookies.set("kestrel_session", current)
    assert client.delete(path).status_code == 403
    assert client.delete(path, headers={"X-Kestrel-CSRF": first.json()["data"]["csrf"]}).status_code == 403
    assert client.delete(path, headers={"X-Kestrel-CSRF": second.json()["data"]["csrf"]}).status_code == 200
    assert client.get(path).json()["data"]["authenticated"] is False


def test_cloud_approval_report_and_revision(hosted):
    client, state = hosted
    client.headers["Origin"] = ORIGIN
    csrf = client.post("/api/session", json={"token": TOKEN}).json()["data"]["csrf"]

    def post(path, data):
        return client.post(
            "/api/v1/" + path,
            json=data,
            headers={"X-Kestrel-CSRF": csrf, "Idempotency-Key": secrets.token_hex(12)},
        )

    for bad in ({"target_ref": "external.test"}, {"environment": "approved_staging"}, {"revision": "r2"}):
        assert post("targets", TARGET | bad).status_code == 403
    assert not state.targets
    assert post("targets", TARGET).status_code == 200
    run = post("runs", {"target_ref": "lab-1", "revision": "r1", "limits_ref": "lab-limits"}).json()["data"][
        "run_id"
    ]
    path = "/api/v1/runs/" + run
    approval = client.get(path + "/approvals").json()["data"]["items"][0]
    assert approval["status"] == "pending"
    assert (
        post(
            f"approvals/{approval['approval_id']}/decision",
            {"plan_digest": approval["plan_digest"], "decision": "approve", "reason_code": "reviewed"},
        ).status_code
        == 200
    )
    assert client.get(path).json()["data"]["status"] == "completed"
    assert state.targets["lab-1"]["revision"] == "r2"
    for suffix in ("inventory", "usage", "report.md", "report.json"):
        response = client.get(path + "/" + suffix)
        assert response.status_code == 200 and TOKEN not in response.text
        if suffix.startswith("report"):
            assert "STANDALONE FIXTURE" in response.text
    finding = client.get(path + "/findings").json()["data"]["items"][0]["finding_id"]
    retest = f"findings/{finding}/retest"
    for rev in ("r1", "r3"):
        assert post(retest, {"revision": rev, "limits_ref": "lab-limits"}).status_code == 409
    accepted = post(retest, {"revision": "r2", "limits_ref": "lab-limits"}).json()["data"]
    assert client.get("/api/v1/runs/" + accepted["run_id"]).json()["data"]["revision"] == "r2"
    workspace = client.get("/api/demo/workspace")
    assert workspace.headers["cache-control"] == "no-store"
    assert workspace.json()["data"] == {
        "run_ids": [accepted["run_id"], run],
        "revisions": {"lab-1": "r2"},
    }
    assert client.delete("/api/session", headers={"X-Kestrel-CSRF": csrf}).status_code == 200
    assert client.get("/api/demo/workspace").status_code == 401
    assert client.post("/api/session", json={"token": TOKEN}).status_code == 200
    assert client.get("/api/demo/workspace").json()["data"] == workspace.json()["data"]


def test_workspace_is_hosted_only(harness):
    harness.login()
    assert harness.client.get("/api/demo/workspace").status_code == 404


@pytest.mark.parametrize("failure", [False, True])
def test_supervisor(monkeypatch, failure):
    async def exercise():
        sequence = []
        stop = asyncio.Event()
        failed = asyncio.Event()

        class Fake:
            started = False
            should_exit = False

            def __init__(self, app, host, port):
                self.port = port
                assert (host, port) in {("127.0.0.1", 8195), ("0.0.0.0", 10437)}

            async def serve(self):
                sequence.append(self.port)
                self.started = True
                if self.port == 10437:
                    if failure:
                        failed.set()
                    else:
                        stop.set()
                while not self.should_exit:
                    if self.port == 8195 and failed.is_set():
                        return
                    await asyncio.sleep(0.001)
                sequence.append(-self.port)

        async def verify(settings):
            sequence.append("ready")

        monkeypatch.setattr(demo, "listener", Fake)
        monkeypatch.setattr(demo, "verify_fixture", verify)
        task = demo.supervise(demo.configuration(ENV), TOKEN, stop)
        if failure:
            with pytest.raises(RuntimeError, match="exited unexpectedly"):
                await task
        else:
            await task
        assert sequence == [8195, "ready", 10437, -10437] + ([] if failure else [-8195])

    asyncio.run(exercise())
