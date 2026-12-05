"""Only signed fixture receipts may settle an uncertain synthetic operation."""

import hashlib
import hmac
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from controller.orchestration import Orchestrator
from controller.reconciliation import (
    FixtureReconciler,
    canonical,
    initialize_operations,
    record_dispatch,
)


@pytest.mark.parametrize("operation_status", ["dispatching", "responded"])
def test_fixture_receipt_is_bound_idempotent_and_never_queues(
    tmp_path, operation_status
):
    path = tmp_path / "runs.sqlite3"
    scheduler = Orchestrator(path, object())
    expiry = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    target = {
        "target_ref": "lab",
        "policy_ref": "policy",
        "revision": "r1",
        "identity_refs": ["actor"],
        "authorized": True,
        "expires_at": expiry,
        "environment": "synthetic_lab",
    }
    limits = {
        "limits_ref": "limit",
        "deadline_at": expiry,
        "max_steps": 8,
        "max_requests": 8,
        "max_retries": 0,
        "max_model_calls": 0,
        "max_cost_minor": 0,
        "currency": "USD",
    }
    run_id = scheduler.create_run(target, limits, "key", "caller")["run_id"]
    plan = {
        "plan_id": "plan",
        "target_ref": "lab",
        "policy_ref": "policy",
        "limits_ref": "limit",
    }
    with closing(sqlite3.connect(path)) as db, db:
        initialize_operations(db)
        record_dispatch(db, run_id, plan, "actor", "r1", "run:execute:0")
        if operation_status == "responded":
            db.execute(
                "UPDATE controller_operations SET status='responded' WHERE run_id=?",
                (run_id,),
            )
        db.execute(
            "UPDATE controller_runs SET status='uncertain',inflight=? WHERE run_id=?",
            (1 if operation_status == "dispatching" else 0, run_id),
        )
        db.execute(
            "UPDATE controller_jobs SET state='stopped' WHERE run_id=?", (run_id,)
        )
        op_id = db.execute(
            "SELECT operation_id FROM controller_operations WHERE run_id=?", (run_id,)
        ).fetchone()[0]
    receipt = {
        "operation_id": op_id,
        "run_id": run_id,
        "outcome": "completed",
        "source": "test_fixture",
    }
    key = b"fixture-only-authority-key-32bytes!!"
    signature = hmac.new(key, canonical(receipt).encode(), hashlib.sha256).hexdigest()
    reconciler = FixtureReconciler(path, key)
    with pytest.raises(ValueError, match="untrusted"):
        reconciler.reconcile(receipt, "0" * 64)
    with pytest.raises(ValueError, match="untrusted"):
        reconciler.reconcile({**receipt, "outcome": "not_executed"}, signature)
    assert reconciler.reconcile(receipt, signature) == "partial"
    assert FixtureReconciler(path, key).reconcile(receipt, signature) == "partial"
    assert scheduler.queued_run_ids() == []
    assert scheduler.get_run(run_id)["status"] == "partial"
    changed = {**receipt, "outcome": "not_executed"}
    changed_signature = hmac.new(
        key, canonical(changed).encode(), hashlib.sha256
    ).hexdigest()
    with pytest.raises(ValueError, match="conflicting"):
        reconciler.reconcile(changed, changed_signature)
