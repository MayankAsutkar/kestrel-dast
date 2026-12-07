"""A malformed successful health response must not become a safe-looking result."""

import io
import json
import os
import runpy
import sys
from pathlib import Path
from urllib import request

import httpx
import pytest
from controller.api import create_app as controller_app
from discovery.api import create_app as discovery_app
from fastapi.testclient import TestClient
from server.app import create_app as product_app
from server.config import load_settings
from verification.api import create_app as verification_app
from warden.api import create_app as warden_app
from warden.service import Settings

from integration.smoke import require_unready


def run_probe(
    monkeypatch, payload, *, service="controller", status=200, raw=None, token=""
):
    class Response(io.BytesIO):
        pass

    Response.status = status

    monkeypatch.setattr(
        Path,
        "read_text",
        lambda *_args, **_kwargs: json.dumps({"KESTREL_SERVICE_TOKEN": token}),
    )
    monkeypatch.setattr(sys, "argv", ["probe.py", service])
    monkeypatch.setattr(os, "getuid", lambda: 1000, raising=False)

    def fake_urlopen(req, **_kwargs):
        if token:
            assert req.get_header("Authorization") == f"Bearer {token}"
        return Response(raw if raw is not None else json.dumps(payload).encode())

    monkeypatch.setattr(request, "urlopen", fake_urlopen)
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "probe.py"))


@pytest.mark.parametrize(
    "data", [{}, {"ready": "false"}, {"ready": False, "readiness": 0}]
)
def test_malformed_readiness_is_rejected(monkeypatch, data):
    with pytest.raises(ValueError):
        run_probe(
            monkeypatch, {"schema_version": "1.0", "request_id": "r-1", "data": data}
        )


def test_false_readiness_is_preserved(monkeypatch, capsys):
    run_probe(
        monkeypatch,
        {"schema_version": "1.0", "request_id": "r-1", "data": {"ready": False}},
    )
    assert json.loads(capsys.readouterr().out)["ready"] is False


def test_actual_unready_warden_health_response(tmp_path, monkeypatch, capsys):
    settings = Settings(
        mode="integrated",
        port=0,
        state_dir=str(tmp_path / "state"),
        anchor_dir=None,
        anchor_key=None,
        policy_file=str(tmp_path / "missing"),
        principals_file=None,
        observer_url=None,
        observer_token=None,
        revision="test",
    )
    app = warden_app(settings)
    try:
        with TestClient(app) as client:
            response = client.get("/v1/health")
            assert response.status_code == 503
            run_probe(monkeypatch, response.json(), service="warden", status=503)
            result = json.loads(capsys.readouterr().out)
            assert result["ready"] is False and result["mode"] == "integrated"
    finally:
        app.state.svc.close()


def test_actual_unready_discovery_health_response(tmp_path, monkeypatch, capsys):
    with TestClient(discovery_app(state_dir=tmp_path, mode="integrated")) as client:
        response = client.get("/v1/health")
        assert response.status_code == 503
        run_probe(monkeypatch, response.json(), service="discovery", status=503)
        result = json.loads(capsys.readouterr().out)
        assert (
            result["ready"] is False
            and result["error_code"] == "dependency_unavailable"
        )


def test_actual_unready_controller_health_response(tmp_path, monkeypatch, capsys):
    app = controller_app(
        {
            "mode": "integrated",
            "state_dir": str(tmp_path),
            "identities": {},
            "limits": {},
        }
    )
    with TestClient(app) as client:
        response = client.get("/v1/health")
        assert response.status_code == 200 and response.json()["data"]["ready"] is False
        run_probe(monkeypatch, response.json(), service="controller")
        assert json.loads(capsys.readouterr().out)["ready"] is False


def test_actual_verification_requires_and_receives_scoped_credential(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("KESTREL_STATE_DIR", str(tmp_path))
    token = "synthetic-probe-token"
    app = verification_app(
        mode="integrated",
        tokens={token: {"targets": [], "runs": []}},
        integrated_policy_approved=False,
    )
    with TestClient(app) as client:
        unauthenticated = client.get("/v1/health")
        assert unauthenticated.status_code == 401
        response = client.get(
            "/v1/health", headers={"Authorization": f"Bearer {token}"}
        )
        assert (
            response.status_code == 200
            and response.json()["data"]["readiness"] is False
        )
        run_probe(monkeypatch, response.json(), service="verification", token=token)
        assert json.loads(capsys.readouterr().out)["ready"] is False
        with pytest.raises(ValueError):
            run_probe(
                monkeypatch,
                unauthenticated.json(),
                service="verification",
                status=401,
                token=token,
            )


def test_actual_product_health_metadata(tmp_path, monkeypatch, capsys):
    upstream = controller_app(
        {
            "mode": "integrated",
            "state_dir": str(tmp_path),
            "identities": {},
            "limits": {},
        }
    )
    settings = load_settings(
        {"KESTREL_MODE": "integrated", "KESTREL_CONTROLLER_URL": "http://controller"}
    )
    app = product_app(settings, transport=httpx.ASGITransport(app=upstream))
    with TestClient(app, base_url="https://localhost") as client:
        response = client.get("/v1/health")
        assert response.status_code == 200 and response.json()["data"]["ready"] is False
        run_probe(monkeypatch, response.json(), service="product")
        assert json.loads(capsys.readouterr().out)["ready"] is False


@pytest.mark.parametrize(
    "payload",
    [
        {"schema_version": "1.0", "request_id": "r-1", "data": {"readiness": False}},
        {
            "schema_version": "1.0",
            "request_id": "r-1",
            "data": {
                "mode": "integrated",
                "revision": "x",
                "contract_version": "1.0",
                "readiness": True,
                "supported_capabilities": [],
            },
        },
        {
            "schema_version": "1.0",
            "request_id": "r-1",
            "data": {
                "mode": "integrated",
                "revision": "x",
                "contract_version": "1.0",
                "readiness": False,
                "ready": True,
                "supported_capabilities": [],
            },
        },
        {
            "schema_version": "1.0",
            "request_id": "r-1",
            "data": {
                "mode": "integrated",
                "revision": "x",
                "contract_version": "1.0",
                "readiness": False,
                "supported_capabilities": ["unexpected"],
            },
        },
        {
            "schema_version": "1.0",
            "request_id": "r-1",
            "error": {"code": "unauthenticated", "message": "no", "retryable": False},
        },
        {
            "schema_version": "1.0",
            "request_id": "r-1",
            "data": {},
            "error": {"code": "dependency_unavailable"},
        },
    ],
)
def test_malformed_warden_503_is_rejected(monkeypatch, payload):
    with pytest.raises(ValueError):
        run_probe(monkeypatch, payload, service="warden", status=503)


@pytest.mark.parametrize(
    "service", ["controller", "discovery", "verification", "warden", "product"]
)
def test_unexpected_ready_service_fails_smoke(service):
    with pytest.raises(ValueError, match="unexpectedly ready"):
        require_unready(service, {"ready": True})
    require_unready(service, {"ready": False})


def test_duplicate_response_fields_are_rejected(monkeypatch):
    raw = b'{"schema_version":"1.0","request_id":"r-1","data":{"ready":false,"ready":true}}'
    with pytest.raises(ValueError, match="duplicate"):
        run_probe(monkeypatch, None, raw=raw)


@pytest.mark.parametrize(
    "meta",
    [
        None,
        {},
        {"mode": "standalone", "data_origin": "INTEGRATED — LIVE CONTROLLER"},
        {"mode": "integrated", "data_origin": "fake"},
        {
            "mode": "integrated",
            "data_origin": "INTEGRATED — LIVE CONTROLLER",
            "extra": True,
        },
    ],
)
def test_invalid_product_metadata_is_rejected(monkeypatch, meta):
    payload = {
        "schema_version": "1.0",
        "request_id": "r-1",
        "data": {
            "mode": "integrated",
            "revision": "r1",
            "contract_version": "1.0",
            "ready": False,
        },
        "meta": meta,
    }
    with pytest.raises(ValueError):
        run_probe(monkeypatch, payload, service="product")


def test_non_product_metadata_and_product_mode_conflict_are_rejected(monkeypatch):
    payload = {
        "schema_version": "1.0",
        "request_id": "r-1",
        "data": {
            "mode": "integrated",
            "revision": "r1",
            "contract_version": "1.0",
            "ready": False,
        },
        "meta": {"mode": "integrated", "data_origin": "INTEGRATED — LIVE CONTROLLER"},
    }
    with pytest.raises(ValueError):
        run_probe(monkeypatch, payload, service="controller")
    payload["data"]["mode"] = "standalone"
    with pytest.raises(ValueError):
        run_probe(monkeypatch, payload, service="product")
    payload["data"]["mode"] = "integrated"
    payload["data"]["unexpected"] = True
    with pytest.raises(ValueError):
        run_probe(monkeypatch, payload, service="product")
    del payload["meta"]
    with pytest.raises(ValueError):
        run_probe(monkeypatch, payload, service="product")


def test_duplicate_product_metadata_field_is_rejected(monkeypatch):
    raw = b'{"schema_version":"1.0","request_id":"r-1","data":{"mode":"integrated","ready":false},"meta":{"mode":"integrated","mode":"integrated","data_origin":"x"}}'
    with pytest.raises(ValueError, match="duplicate"):
        run_probe(monkeypatch, None, service="product", raw=raw)


@pytest.mark.parametrize(
    "status,error",
    [
        (
            401,
            {
                "code": "dependency_unavailable",
                "message": "unready",
                "retryable": False,
            },
        ),
        (
            503,
            {
                "code": "dependency_unavailable",
                "message": "unready",
                "retryable": "false",
            },
        ),
        (503, {"code": "denied", "message": "no", "retryable": False}),
    ],
)
def test_invalid_discovery_error_is_rejected(monkeypatch, status, error):
    with pytest.raises(ValueError):
        run_probe(
            monkeypatch,
            {"schema_version": "1.0", "request_id": "r-1", "error": error},
            service="discovery",
            status=status,
        )
