"""Offline synthetic records validate local ticket lifecycle and authorization."""

import importlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

OPERATOR = {"Authorization": "Bearer local-operator"}
VIEWER = {"Authorization": "Bearer local-reader"}
FINDING = "finding-refund-exceeds-payment"
ROUTE = f"/tickets/{FINDING}"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("LAB_OPERATOR_TOKEN", "local-operator")
    monkeypatch.setenv("LAB_VIEWER_TOKEN", "local-reader")
    from integration.live_lab import controller

    return importlib.reload(controller)


def record(lab, run_id, *, severity="critical", accepted=True):
    revision = "lab-rev-2" if run_id == "run-two" else "lab-rev-1"
    evidence = {name: f"ev-{run_id}-{name}" for name, *_ in lab.TESTS}
    tests = [
        {"name": k, "plan_id": f"{run_id}-{k}", "evidence_ref": v}
        for k, v in evidence.items()
    ]
    discovered = [f"ev-{run_id}-inventory-{i}" for i in range(8)]
    plans = [f"obs-{run_id}-cap.observe_dynamic"] * len(discovered) + [
        check["plan_id"] for check in tests
    ]
    receipts = [
        {
            "receipt_id": f"rcp-{i}",
            "run_id": run_id,
            "plan_id": plan,
            "target_ref": lab.TARGET,
            "state": "completed",
            "outcome": "completed",
            "replay_blocked": False,
            "started_ms": 1767225600000,
            "ended_ms": 1767225600100,
        }
        for i, plan in enumerate(plans)
    ]
    rule = next(r for r in lab.RULES if r["finding_id"] == FINDING)
    verified = {
        **{r["verdict"]: "secure" for r in lab.RULES},
        "business_outcome": "violation",
        "financial_records": {
            "alice": {
                "fare_minor": 12000,
                "paid_minor": 12000,
                "refunded_minor": 15000,
            },
            "bob": {"fare_minor": 9000, "paid_minor": 9000, "refunded_minor": 0},
        },
        "evidence_refs": list(evidence.values()),
        "receipt_ids": {
            name: f"rcp-{i}" for i, name in enumerate(evidence, start=len(discovered))
        },
    }
    finding = {
        "finding_id": FINDING,
        "run_id": run_id,
        "revision": revision,
        "status": "open",
        "severity": severity,
        "evidence_refs": [evidence[n] for n in rule["evidence"]],
        "secret": "SENSITIVE",
    }
    detail = {
        "run_id": run_id,
        "target_ref": lab.TARGET,
        "revision": revision,
        "state": "completed",
        "overall_verdict": "violation",
        "timestamps": {
            "T0": "2026-01-01T00:00:00Z",
            "completed_at": "2026-01-01T00:00:02Z",
        },
        "accepted": accepted,
        "execution_complete": True,
        "review_required": False,
        "audit_integrity": "valid",
        "evidence_complete": True,
        "warden_policy": {"max_requests_per_run": 30},
        "warden_audit": {
            "completeness": "verified",
            "integrity": "valid",
            "record_count": 2 * len(receipts),
            "checked_at": "2026-01-01T00:00:01Z",
        },
        "metrics": {"request_count": len(receipts)},
        "receipt_reconciliation": {
            "matched": True,
            **dict.fromkeys(
                ("expected", "received", "attempts", "results"), len(receipts)
            ),
        },
        "receipts": receipts,
        "discovery_evidence_refs": discovered,
        "planned_checks": len(tests),
        "tests": tests,
        "verification": verified,
        "findings": [finding],
        "rules": lab.rule_verdicts(verified, evidence),
    }
    with closing(sqlite3.connect(lab.database)) as db, db:
        db.execute(
            "INSERT INTO runs VALUES (?,?,?,?)",
            (run_id, revision, "completed", json.dumps(detail)),
        )
        db.execute(
            "INSERT OR REPLACE INTO findings VALUES (?,?,?,?,?,?)",
            (
                FINDING,
                "business_logic",
                "open",
                "lab-rev-1",
                revision,
                json.dumps(finding),
            ),
        )
    return finding


def command(client, action="draft", run_id="run-one", headers=OPERATOR):
    return client.post(
        ROUTE, json={"action": action, "run_id": run_id}, headers=headers
    )


def test_permissions_and_redaction(lab):
    with TestClient(lab.app) as client:
        assert client.get(ROUTE).status_code == 401
        assert client.get(ROUTE, headers=VIEWER).status_code == 404
        record(lab, "run-one")
        assert client.get(ROUTE, headers=VIEWER).json()["can_review"] is False
        assert command(client, headers=VIEWER).status_code == 401
        assert command(client, "approve").status_code == 409
        draft = command(client)
        assert draft.status_code == 200
        assert draft.json()["status"] == "awaiting_review"
        assert "SENSITIVE" not in draft.text
        assert command(client, "reject", headers=VIEWER).status_code == 401
        assert command(client, "invalid").status_code == 422
        assert command(client, "approve", "run-stale").status_code == 409


def test_one_draft_per_finding_immutable_review_and_restart(lab):
    first = record(lab, "run-one")
    with TestClient(lab.app) as client, ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(lambda _: command(client).json()["ticket_id"], range(8)))
        assert len(set(ids)) == 1
        approved = command(client, "approve").json()
        assert approved["status"] == "approved"
        assert approved == command(client, "approve").json()
        assert command(client, "reject").status_code == 409
        assert (
            client.get("/findings", headers=OPERATOR).json()[0].items() >= first.items()
        )
    with TestClient(importlib.reload(lab).app) as client:
        assert client.get(ROUTE, headers=OPERATOR).json() == approved
        record(lab, "run-two")
        repeated = command(client, "draft", "run-two").json()
        assert repeated["ticket_id"] == ids[0]
        assert repeated["status"] == "awaiting_review"
        rejected = command(client, "reject", "run-two").json()
        assert rejected["status"] == "rejected"
        assert [(d["run_id"], d["decision"]) for d in rejected["decisions"]] == [
            ("run-two", "rejected"),
            ("run-one", "approved"),
        ]


@pytest.mark.parametrize("severity,accepted", [("high", True), ("critical", False)])
def test_legacy_or_noncritical_drafts_cannot_be_signed_off(lab, severity, accepted):
    record(lab, "run-one", severity=severity, accepted=accepted)
    with TestClient(lab.app) as client:
        assert command(client).json()["reviewable"] is False
        assert command(client, "approve").status_code == 409


@pytest.mark.parametrize(
    "change",
    [
        {"warden_audit": {"integrity": "invalid", "completeness": "verified"}},
        {"warden_audit": None},
        {"receipt_reconciliation": {"matched": False}},
        {"evidence_complete": False},
        {"review_required": True},
        {"findings": []},
        {"rules": [{"finding_id": FINDING, "outcome": "inconclusive"}]},
        {"rules": [{"finding_id": FINDING, "outcome": "violation"}] * 2},
    ],
)
def test_inconsistent_accepted_snapshot_cannot_be_reviewed(lab, change):
    record(lab, "run-one")
    with lab.connection() as db:
        row = db.execute("SELECT detail FROM runs WHERE run_id='run-one'").fetchone()
        db.execute(
            "UPDATE runs SET detail=? WHERE run_id='run-one'",
            (json.dumps(json.loads(row[0]) | change),),
        )
    with TestClient(lab.app) as client:
        assert command(client).json()["reviewable"] is False
        assert command(client, "reject").status_code == 409


@pytest.mark.parametrize(
    "damage",
    [
        lambda d: d.pop("receipts"),
        lambda d: d["receipts"].pop(),
        lambda d: d["receipts"][0].update(receipt_id=d["receipts"][1]["receipt_id"]),
        lambda d: d["receipts"][0].update(run_id="run-other"),
        lambda d: d["receipts"][-1].update(plan_id="wrong-plan"),
        lambda d: d["receipts"][-1].update(replay_blocked=True),
        lambda d: d["metrics"].pop("request_count"),
        lambda d: d["metrics"].update(request_count=1),
        lambda d: d["receipt_reconciliation"].pop("received"),
        lambda d: d["receipt_reconciliation"].update(expected=0),
        lambda d: d["receipt_reconciliation"].update(attempts=1),
        lambda d: d["receipt_reconciliation"].update(results=0),
        lambda d: d["warden_audit"].pop("checked_at"),
        lambda d: d["warden_audit"].update(checked_at="2025-01-01T00:00:01Z"),
        lambda d: d["warden_audit"].update(record_count=1),
        lambda d: d["verification"]["evidence_refs"].pop(),
        lambda d: d.update(revision="lab-rev-8"),
        lambda d: d["findings"][0].update(revision="lab-rev-8"),
    ],
)
def test_review_rechecks_bound_receipts_after_draft_creation(lab, damage):
    record(lab, "run-one")
    with TestClient(lab.app) as client:
        assert command(client).json()["reviewable"] is True
        with lab.connection() as db:
            row = db.execute(
                "SELECT detail FROM runs WHERE run_id='run-one'"
            ).fetchone()
            detail = json.loads(row[0])
            damage(detail)
            db.execute(
                "UPDATE runs SET detail=? WHERE run_id='run-one'", (json.dumps(detail),)
            )
        assert command(client, "approve").status_code == 409
        assert command(client, "reject").status_code == 409
        snapshot = client.get(ROUTE, headers=VIEWER).json()
        assert snapshot["reviewable"] is False
        assert snapshot["decisions"] == []
