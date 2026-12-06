"""A read-only, in-process peer double. Its measurement wrapper is fixture-local."""

import json
from types import MappingProxyType

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from policy_support import review_for
from test_verification import fixture, input_for, inputs, measurement

from verification.api import create_app
from verification.contracts import Envelope
from verification.core import FixtureEvidence
from verification.policy import SCHEMA
from verification.repository import Repository, UnknownEvidenceSchema


def warden_double(item, fault=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    principal_scope = {
        "Bearer fixture-reader": (item.record.run_id, item.record.target_ref),
        "Bearer another-run": ("outside-run", item.record.target_ref),
        "Bearer another-target": (item.record.run_id, "outside-target"),
    }
    # An independently serialized fixture cannot change when a returned DTO is edited.
    artifacts = MappingProxyType({item.record.evidence_ref: item.model_dump_json()})

    def error(code, status):
        return JSONResponse(
            status_code=status,
            content={
                "schema_version": "1.0",
                "request_id": "fixture-get",
                "error": {
                    "code": code,
                    "message": "Fixture evidence unavailable.",
                    "retryable": False,
                },
            },
        )

    @app.get("/v1/evidence/{ref}")
    def get_evidence(ref: str, request: Request):
        scope = principal_scope.get(request.headers.get("Authorization"))
        if scope is None:
            return error("unauthenticated", 401)
        if ref not in artifacts:
            return error("not_found", 404)
        data = json.loads(artifacts[ref])
        if scope != (data["record"]["run_id"], data["record"]["target_ref"]):
            return error("denied", 403)
        if fault == "timeout":
            # Transport failure injection without waiting for a real peer.
            raise TimeoutError("fixture timeout marker")
        if fault == "unavailable":
            return error("dependency_unavailable", 503)
        if fault == "malformed":
            del data["measurement"]["negative_control_passed"]
        elif fault == "unknown-measurement":
            data["measurement"]["schema_ref"] = "unknown-fixture-schema"
        return {
            "schema_version": "2.0" if fault == "wrong-version" else "1.0",
            "request_id": "fixture-get",
            "data": data,
        }

    return TestClient(app)


def read_from_double(peer, bearer="Bearer fixture-reader"):
    """Local test adapter. An unsupported service version makes the peer unavailable."""

    def read(_db, refs):
        records = []
        for ref in refs:
            reply = peer.get("/v1/evidence/" + ref, headers={"Authorization": bearer})
            if reply.status_code == 404:
                continue
            if reply.status_code != 200:
                raise ConnectionError("fixture dependency could not provide evidence")
            raw = reply.json()
            if raw.get("schema_version") != "1.0":
                raise ConnectionError("incompatible fixture peer")
            envelope = Envelope.model_validate(raw)
            if envelope.data["measurement"]["schema_ref"] != SCHEMA:
                raise UnknownEvidenceSchema()
            records.append(FixtureEvidence.model_validate(envelope.data))
        return records

    return read


@pytest.fixture
def service(tmp_path):
    repo = Repository(tmp_path / "standalone.db")
    request = input_for()
    repo.install_review(review_for(request))
    client = TestClient(create_app(repo, mode="standalone", token="fixture-controller"))
    headers = {"Authorization": "Bearer fixture-controller", "Idempotency-Key": "plan"}
    response = client.post(
        "/v1/plan",
        headers=headers,
        json={
            "schema_version": "1.0",
            "request_id": "plan-request",
            "data": request.model_dump(),
        },
    )
    assert response.status_code == 200
    with repo.connect() as db:
        binding = repo.binding(db, response.json()["data"]["plans"][0]["plan_id"])
    item = fixture(binding, measurement(binding))
    # Exercise failure even when a usable record exists in the local DB.
    repo.add_fixture(item)
    return repo, client, binding, item


def test_warden_fixture_read_scope_and_immutability(service):
    _, _, _, item = service
    peer = warden_double(item)
    path = "/v1/evidence/" + item.record.evidence_ref
    assert peer.get(path).status_code == 401
    for token in ("another-run", "another-target"):
        response = peer.get(path, headers={"Authorization": "Bearer " + token})
        assert response.status_code == 403
        assert "data" not in response.json()
    headers = {"Authorization": "Bearer fixture-reader"}
    assert peer.get("/v1/evidence/absent", headers=headers).status_code == 404
    original = peer.get(path, headers=headers).json()
    assert (
        FixtureEvidence.model_validate(Envelope.model_validate(original).data) == item
    )
    original["data"]["record"]["audit_refs"].clear()
    again = peer.get(path, headers=headers)
    assert again.json()["data"]["record"]["audit_refs"] == item.record.audit_refs
    assert peer.post(path, headers=headers, json={}).status_code == 405


@pytest.mark.parametrize(
    ("fault", "bearer", "expected_http", "expected_status", "reason"),
    [
        (None, "fixture-reader", 200, "candidate", "fixture_ownership_violation"),
        ("timeout", "fixture-reader", 503, None, "dependency_unavailable"),
        ("unavailable", "fixture-reader", 503, None, "dependency_unavailable"),
        (None, "another-run", 503, None, "dependency_unavailable"),
        ("wrong-version", "fixture-reader", 503, None, "dependency_unavailable"),
        (
            "unknown-measurement",
            "fixture-reader",
            200,
            "unsupported",
            "unsupported_evidence_schema",
        ),
        ("malformed", "fixture-reader", 200, "inconclusive", "invalid_evidence"),
    ],
)
def test_verify_with_read_only_peer(
    service, monkeypatch, fault, bearer, expected_http, expected_status, reason
):
    repo, client, binding, item = service
    peer = warden_double(item, fault)
    monkeypatch.setattr(repo, "evidence", read_from_double(peer, "Bearer " + bearer))
    response = client.post(
        "/v1/verify",
        headers={
            "Authorization": "Bearer fixture-controller",
            "Idempotency-Key": "proof",
        },
        json={
            "schema_version": "1.0",
            "request_id": "verify-request",
            "data": inputs(binding, item).model_dump(),
        },
    )
    assert response.status_code == expected_http, response.text
    body = response.json()
    assert body["schema_version"] == "1.0"
    if expected_http == 200:
        assert (body["data"]["status"], body["data"]["reason_code"]) == (
            expected_status,
            reason,
        )
        assert (body["data"]["finding"] is not None) == (expected_status == "candidate")
    else:
        assert body["error"]["code"] == reason and "data" not in body
        assert "fixture timeout marker" not in response.text
    with repo.connect() as db:
        assert db.execute("SELECT count(*) FROM finding_versions").fetchone()[0] == int(
            expected_status == "candidate"
        )
        if expected_http == 503:
            assert (
                db.execute(
                    "SELECT count(*) FROM requests WHERE key='proof'"
                ).fetchone()[0]
                == 0
            )


def test_integrated_readiness_precedes_any_peer_lookup(service, monkeypatch):
    repo, _, binding, item = service

    def unexpected(*args):
        pytest.fail("integrated fixture lookup reached")

    monkeypatch.setattr(repo, "evidence", unexpected)
    client = TestClient(create_app(repo, mode="integrated", token="fixture-controller"))
    response = client.post(
        "/v1/verify",
        headers={
            "Authorization": "Bearer fixture-controller",
            "Idempotency-Key": "blocked",
        },
        json={
            "schema_version": "1.0",
            "request_id": "disabled",
            "data": inputs(binding, item).model_dump(),
        },
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"
