"""Read-only inventory projections with synthetic traffic and metadata."""

import json
from pathlib import Path
from types import SimpleNamespace

from discovery.catalog import build_snapshot
from discovery.contracts import FixtureRow, InventoryContext
from discovery.inventory import reviewed_inventory

from integration.live_lab.discovery import review_details


def test_as_of_window_latest_traffic_excludes_future_and_metadata():
    window = SimpleNamespace(
        starts_at="2026-06-01T00:00:00Z",
        ends_at="2026-09-01T00:00:00Z",
        complete=True,
        evidence_ref="window",
    )

    def row(date, source="traffic"):
        return SimpleNamespace(
            source=source, observed_at=date + "T00:00:00Z", evidence_ref=date
        )

    future, inside, past = row("2026-12-01"), row("2026-08-01"), row("2026-03-01")
    meta = row("2026-08-31", "approved_metadata")
    review = SimpleNamespace(
        registry_status="listed",
        registry_evidence_ref="registry",
        detail_evidence_ref="review",
        reachable=True,
        auth_exposure="unknown",
        owner_ref=None,
        version_risk="unknown",
        data_categories=[],
    )
    current = reviewed_inventory([future, inside, past, meta], window, review)
    assert (
        current["classification"] == "active"
        and current["last_seen"] == inside.observed_at
    )
    retired = reviewed_inventory([past, meta, future], window, review)
    assert (
        retired["classification"] == "zombie"
        and retired["last_seen"] == past.observed_at
    )
    unknown = reviewed_inventory([future, meta], window, review)
    assert unknown["classification"] == "unknown" and unknown["last_seen"] is None
    window.complete = False
    assert reviewed_inventory([past], window, review)["classification"] == "unknown"


def test_script_references_are_not_usage_or_owner_evidence():
    facts = review_details("shadow", ["booking_id"])
    assert facts["classification_reason"] == "script_reference_only"
    assert (
        facts["last_legitimate_at"] is facts["last_seen"] is facts["owner_ref"] is None
    )
    assert facts["auth_exposure"] == "unknown" and facts["data_categories"] == []


def recorded_comparison():
    """Use the same controlled traffic and review alternatives as test_discovery_offline_inventory."""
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
    window = {
        "starts_at": "2026-09-01T00:00:00Z",
        "ends_at": "2026-12-01T00:00:00Z",
        "complete": True,
        "evidence_ref": "window1",
    }
    samples = []
    for status in ("listed", "unlisted"):
        context = InventoryContext.model_validate(
            {
                "window": window,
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
        record = build_snapshot("target1", "rev1", "run1", [row], context)
        samples.append(
            {"registry": status, "endpoint": record["snapshot"]["endpoints"][0]}
        )
    return {"window": window, "samples": samples}


def test_recorded_inventory_review_replays_from_discovery():
    saved = (
        Path(__file__).resolve().parents[2]
        / "components/product/ui/data/inventory-review.json"
    )
    assert json.loads(saved.read_text(encoding="utf-8")) == recorded_comparison()
