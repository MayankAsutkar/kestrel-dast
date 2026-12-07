"""Synthetic-only compatibility checks for Mayank's offline inventory output."""

import json

import pytest
from controller.compatibility import wire_payload
from controller.orchestration import GraphSnapshot as ControllerGraphSnapshot
from discovery.api import create_app
from discovery.catalog import build_snapshot, compare
from discovery.contracts import FixtureRow, InventoryContext
from fastapi.testclient import TestClient
from fixture_requests import envelope, payload
from pydantic import ValidationError
from server.schemas import GraphSnapshot
from verification.contracts import PlanInput


def context(status):
    return InventoryContext.model_validate(
        {
            "window": {
                "starts_at": "2026-09-01T00:00:00Z",
                "ends_at": "2026-12-01T00:00:00Z",
                "complete": True,
                "evidence_ref": "window1",
            },
            "reviews": [
                {
                    "method": "GET",
                    "route_template": "/items",
                    "registry_status": status,
                    "registry_evidence_ref": "registry1",
                }
            ],
        }
    )


def test_offline_inventory_is_product_compatible_and_impact_stays_conservative():
    row = FixtureRow.model_validate(
        {
            "source": "traffic",
            "evidence_ref": "ev1",
            "identity_ref": "id1",
            "role": "reader",
            "method": "GET",
            "route_template": "/items",
            "field_names": [],
            "observed_at": "2026-11-01T00:00:00Z",
        }
    )
    shadow = build_snapshot("target1", "rev1", "run1", [row], context("unlisted"))
    active = build_snapshot("target1", "rev1", "run1", [row], context("listed"))
    assert (
        GraphSnapshot.model_validate(shadow["snapshot"]).endpoints[0].classification
        == "shadow"
    )
    assert (
        GraphSnapshot.model_validate(active["snapshot"]).endpoints[0].classification
        == "active"
    )
    impact = compare(shadow, active)
    assert impact["completeness"] == "partial" and impact["affected_refs"]
    assert compare(shadow, None)["completeness"] == "unknown"
    assert shadow["snapshot"]["capability_refs"] == []


def test_registry_classification_requires_evidence():
    with pytest.raises(ValidationError):
        InventoryContext.model_validate(
            {
                "window": {
                    "starts_at": "2026-09-01T00:00:00Z",
                    "ends_at": "2026-12-01T00:00:00Z",
                    "complete": True,
                    "evidence_ref": "window1",
                },
                "reviews": [
                    {
                        "method": "GET",
                        "route_template": "/items",
                        "registry_status": "unlisted",
                    }
                ],
            }
        )


def test_actual_discovery_adapter_scopes_fixture_review_and_immutable_snapshot(
    tmp_path,
):
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    rows = [
        {
            "source": "traffic",
            "evidence_ref": ref,
            "identity_ref": "i-reader",
            "role": "reader",
            "method": "GET",
            "route_template": "/items",
            "field_names": [],
            "observed_at": "2026-11-01T00:00:00Z",
        }
        for ref in ("a1", "a2")
    ]
    (fixtures / "corpus.json").write_text(
        json.dumps(
            {
                "target_ref": "catalog",
                "revision": "rev-a",
                "observations": rows,
                "inventory_context": context("unlisted").model_dump(),
            }
        )
    )
    with TestClient(
        create_app(
            state_dir=tmp_path / "state", mode="standalone", fixture_dir=fixtures
        )
    ) as client:
        original = payload(refs=["a1", "a2"])
        adapted = wire_payload(
            "discovery",
            "/v1/discover",
            {
                "run_id": original["run_id"],
                "target_profile": original["TargetProfile"],
                "limits": original["Limits"],
                "approved_observation_refs": original["approved_observation_refs"],
            },
        )
        response = client.post(
            "/v1/discover", json=envelope(adapted), headers={"Idempotency-Key": "full"}
        )
        assert response.status_code == 200, response.text
        graph = ControllerGraphSnapshot.model_validate(response.json()["data"])
        assert graph.target_ref == "catalog" and graph.revision == "rev-a"
        verifier_input = PlanInput.model_validate(
            {
                "run_id": original["run_id"],
                "target_profile": original["TargetProfile"],
                "limits": original["Limits"],
                "graph_snapshot": response.json()["data"],
            }
        )
        assert verifier_input.graph_snapshot.capability_refs == []
        assert graph.endpoints[0].classification == "shadow"
        assert {"a1", "a2", "window1", "registry1"} <= set(
            graph.endpoints[0].evidence_refs
        )
        stored = client.get(f"/v1/snapshots/{graph.snapshot_ref}").json()["data"]
        assert stored == response.json()["data"]
        subset = payload(refs=["a1"])
        partial = client.post(
            "/v1/discover", json=envelope(subset), headers={"Idempotency-Key": "subset"}
        )
        assert partial.status_code == 200
        assert partial.json()["data"]["endpoints"][0]["classification"] == "unknown"
        assert partial.json()["data"]["snapshot_ref"] != graph.snapshot_ref
        wrong_revision = payload(revision="rev-other", refs=["a1"])
        rejected = client.post(
            "/v1/discover",
            json=envelope(wrong_revision),
            headers={"Idempotency-Key": "wrong-revision"},
        )
        assert (
            rejected.status_code == 422
            and rejected.json()["error"]["code"] == "insufficient_evidence"
        )


def test_integrated_discovery_never_loads_fixture_corpus(tmp_path, monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("integrated Discovery attempted fixture fallback")

    monkeypatch.setattr("discovery.api.load_fixtures", forbidden)
    app = create_app(state_dir=tmp_path, mode="integrated")
    with TestClient(app) as client:
        for path, method in (
            ("/v1/health", "get"),
            ("/v1/discover", "post"),
            ("/v1/impact", "post"),
            ("/v1/snapshots/snap-1", "get"),
        ):
            response = getattr(client, method)(path)
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "dependency_unavailable"


@pytest.mark.parametrize(
    "body",
    [
        b'{"schema_version":"1.0","schema_version":"1.0","request_id":"r1","data":{}}',
        b'{"schema_version":"1.0","request_id":"r1","data":{"run_id":"a","run_id":"b"}}',
        b'{"schema_version":"1.0","request_id":"r1","data":{"run_id":NaN}}',
        b'{"schema_version":"1.0","request_id":"r1","data":{',
    ],
)
def test_discovery_rejects_ambiguous_and_malformed_json(tmp_path, body):
    with TestClient(create_app(state_dir=tmp_path, mode="standalone")) as client:
        response = client.post(
            "/v1/discover",
            content=body,
            headers={"Idempotency-Key": "malformed"},
        )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_schema"
