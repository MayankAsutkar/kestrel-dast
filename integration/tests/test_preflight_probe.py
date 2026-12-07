"""A malformed successful health response must not become a safe-looking result."""

import io
import json
import os
import runpy
import sys
from pathlib import Path
from urllib import request

import pytest
from discovery.api import create_app as discovery_app
from fastapi.testclient import TestClient
from warden.api import create_app as warden_app
from warden.service import Settings

from integration.smoke import require_unready


def run_probe(monkeypatch, payload, *, service="product", status=200, raw=None):
    class Response(io.BytesIO):
        pass

    Response.status = status

    monkeypatch.setattr(Path, "read_text", lambda *_args, **_kwargs: "{}")
    monkeypatch.setattr(sys, "argv", ["probe.py", service])
    monkeypatch.setattr(os, "getuid", lambda: 1000, raising=False)
    monkeypatch.setattr(
        request,
        "urlopen",
        lambda *_args, **_kwargs: Response(
            raw if raw is not None else json.dumps(payload).encode()
        ),
    )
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


def test_unexpected_ready_service_fails_smoke():
    with pytest.raises(ValueError, match="unexpectedly ready"):
        require_unready("warden", {"ready": True})
    require_unready("warden", {"ready": False})


def test_duplicate_response_fields_are_rejected(monkeypatch):
    raw = b'{"schema_version":"1.0","request_id":"r-1","data":{"ready":false,"ready":true}}'
    with pytest.raises(ValueError, match="duplicate"):
        run_probe(monkeypatch, None, raw=raw)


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
