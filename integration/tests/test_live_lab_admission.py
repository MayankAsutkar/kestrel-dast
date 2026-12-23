"""Live-lab Controller session admission: the contract Product uses before creating a session."""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

OPERATOR = "lab-operator-token"
VIEWER = "lab-viewer-token"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("LAB_OPERATOR_TOKEN", OPERATOR)
    monkeypatch.setenv("LAB_VIEWER_TOKEN", VIEWER)
    import integration.live_lab.controller as module

    with TestClient(importlib.reload(module).app) as test_client:
        yield test_client


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("token", [VIEWER, OPERATOR])
def test_reader_tokens_are_admitted_with_exact_lab_contract(client, token):
    response = client.get("/v1/auth/session", headers=bearer(token))
    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == "1.0"
    assert body["data"] == {"authenticated": True, "mode": "lab"}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        bearer("invalid-synthetic-token"),
        bearer(""),
        {"Authorization": VIEWER},
        {"Authorization": f"Basic {VIEWER}"},
        bearer(VIEWER + "x"),
        bearer(VIEWER[:-1]),
        {"Authorization": "Bearer café".encode("latin-1")},
    ],
)
def test_invalid_or_missing_credentials_are_rejected(client, headers):
    response = client.get("/v1/auth/session", headers=headers)
    assert response.status_code == 401
    body = response.json()
    assert set(body) == {"schema_version", "request_id", "error"}
    assert body["schema_version"] == "1.0"
    assert body["error"] == {
        "code": "unauthenticated",
        "message": "Authentication required",
        "retryable": False,
    }


def test_viewer_admission_grants_no_operator_actions(client):
    assert client.get("/v1/auth/session", headers=bearer(VIEWER)).status_code == 200
    deploy = client.post(
        "/deploy",
        json={
            "event_id": "deploy-0123456789",
            "target_ref": "tgt-synthetic-lab",
            "revision": "lab-rev-1",
        },
        headers=bearer(VIEWER),
    )
    assert deploy.status_code == 401
    assert (
        client.post("/runs/run-unknown/halt", headers=bearer(VIEWER)).status_code == 401
    )
    assert client.get("/runs", headers=bearer(VIEWER)).status_code == 200


MALFORMED_OPERATOR_CREDENTIALS = [
    {},
    bearer(""),
    {"Authorization": "Bearer"},
    {"Authorization": OPERATOR},
    {"Authorization": f"Basic {OPERATOR}"},
    bearer(VIEWER),
    bearer(OPERATOR + "x"),
    bearer(OPERATOR[:-1]),
    {"Authorization": "Bearer café".encode("latin-1")},
    {"Authorization": f"Bearer {OPERATOR}é".encode("latin-1")},
    bearer("a" * 10_000),
]
DEPLOY_EVENT = {
    "event_id": "deploy-0123456789",
    "target_ref": "tgt-synthetic-lab",
    "revision": "lab-rev-1",
}


@pytest.mark.parametrize("headers", MALFORMED_OPERATOR_CREDENTIALS)
def test_operator_routes_reject_malformed_credentials_without_server_errors(
    client, headers
):
    # TestClient re-raises server exceptions, so a TypeError would fail this test.
    assert client.post("/deploy", json=DEPLOY_EVENT, headers=headers).status_code == 401
    assert client.post("/runs/run-unknown/halt", headers=headers).status_code == 401


def test_valid_operator_token_still_passes_authentication(client):
    # Authentication succeeds; the routes then apply their own validation.
    bad_revision = {**DEPLOY_EVENT, "revision": "not-a-lab-revision"}
    assert (
        client.post("/deploy", json=bad_revision, headers=bearer(OPERATOR)).status_code
        == 422
    )
    halt = client.post("/runs/run-unknown/halt", headers=bearer(OPERATOR))
    assert halt.status_code == 404


@pytest.mark.parametrize(
    "supplied", ["Bearer café", "Bearer \ud800", "", "Bearer", "x" * 10_000]
)
def test_bearer_matching_is_total_for_malformed_input(supplied):
    import integration.live_lab.controller as module

    assert module.bearer_matches(supplied, OPERATOR) is False
    assert module.bearer_matches(f"Bearer {OPERATOR}", OPERATOR) is True


def test_existing_session_route_is_unchanged(client):
    response = client.get("/v1/session", headers=bearer(VIEWER))
    assert response.status_code == 200
    assert response.json()["data"] == {"authenticated": True}
    assert client.get("/v1/session").status_code == 401
