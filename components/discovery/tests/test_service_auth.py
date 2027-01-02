import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from discovery.api import create_app  # noqa: E402
from fixture_requests import envelope, payload  # noqa: E402


def test_configured_service_token_protects_discovery_and_snapshot_routes(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("KESTREL_SERVICE_TOKEN", "discovery-test-secret")
    client = TestClient(create_app(tmp_path))
    assert client.get("/v1/health").status_code == 200
    body = envelope(payload())
    assert client.post("/v1/discover", json=body).status_code == 401
    assert (
        client.post(
            "/v1/discover",
            json=body,
            headers={"Authorization": "Bearer wrong", "Idempotency-Key": "first"},
        ).status_code
        == 401
    )
    authorized = client.post(
        "/v1/discover",
        json=body,
        headers={
            "Authorization": "Bearer discovery-test-secret",
            "Idempotency-Key": "first",
        },
    )
    assert authorized.status_code == 200
    snapshot_ref = authorized.json()["data"]["snapshot_ref"]
    assert client.get(f"/v1/snapshots/{snapshot_ref}").status_code == 401
    assert (
        client.get(
            f"/v1/snapshots/{snapshot_ref}",
            headers={"Authorization": "Bearer discovery-test-secret"},
        ).status_code
        == 200
    )


def test_integrated_discovery_fails_closed_without_service_credential(
    monkeypatch, tmp_path
):
    monkeypatch.delenv("KESTREL_SERVICE_TOKEN", raising=False)
    client = TestClient(create_app(tmp_path, mode="integrated"))
    response = client.post("/v1/discover", json=envelope(payload()))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"


def test_deeply_nested_body_is_refused_as_an_invalid_request(monkeypatch, tmp_path):
    monkeypatch.delenv("KESTREL_SERVICE_TOKEN", raising=False)
    client = TestClient(create_app(tmp_path), raise_server_exceptions=False)
    response = client.post(
        "/v1/discover", content=b"[" * 60_000, headers={"Idempotency-Key": "nested"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_schema"
