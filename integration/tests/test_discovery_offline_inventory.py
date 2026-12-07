"""Synthetic-only compatibility checks for Mayank's offline inventory output."""

import pytest
from discovery.catalog import build_snapshot, compare
from discovery.contracts import FixtureRow, InventoryContext
from pydantic import ValidationError
from server.schemas import GraphSnapshot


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
