"""Durable execute markers and fixture-only authoritative receipt reconciliation.

This module exposes no network interface. Real Warden reconciliation is disabled
until an authenticated, authoritative Contract V1-compatible agreement exists.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def initialize_operations(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS controller_operations (
        operation_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, plan_json TEXT NOT NULL,
        identity_ref TEXT NOT NULL, revision TEXT NOT NULL, idempotency_key TEXT NOT NULL,
        status TEXT NOT NULL, receipt_json TEXT,
        UNIQUE(run_id, idempotency_key))""")
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS one_inflight_operation ON controller_operations(run_id) WHERE status='dispatching'"
    )


def record_dispatch(
    db: sqlite3.Connection,
    run_id: str,
    plan: dict,
    identity_ref: str,
    revision: str,
    idempotency_key: str,
) -> None:
    """Record the exact operation inside the transaction that sets inflight."""
    binding = {
        "run_id": run_id,
        "plan": plan,
        "identity_ref": identity_ref,
        "revision": revision,
        "idempotency_key": idempotency_key,
    }
    operation_id = hashlib.sha256(canonical(binding).encode()).hexdigest()
    db.execute(
        "INSERT INTO controller_operations VALUES (?,?,?,?,?,?,'dispatching',NULL)",
        (
            operation_id,
            run_id,
            canonical(plan),
            identity_ref,
            revision,
            idempotency_key,
        ),
    )


def record_response(db: sqlite3.Connection, run_id: str) -> None:
    """Record received execution response with the inflight-clear transaction."""
    changed = db.execute(
        "UPDATE controller_operations SET status='responded' WHERE run_id=? AND status='dispatching'",
        (run_id,),
    ).rowcount
    if changed != 1:
        raise ValueError("missing or ambiguous execution marker")


class FixtureReconciler:
    """Accept signed receipts from a locally configured fixture authority only.

    A receipt may close an uncertain run but never queues or repeats execution.
    This helper is intentionally unavailable from product-facing HTTP routes.
    """

    def __init__(self, path: str | Path, verification_key: bytes):
        if not isinstance(verification_key, bytes) or len(verification_key) < 32:
            raise ValueError("fixture verification key must be at least 32 bytes")
        self.path, self._key = str(path), verification_key

    def reconcile(self, receipt: dict, signature: str) -> str:
        if (
            not isinstance(receipt, dict)
            or set(receipt) != {"operation_id", "run_id", "outcome", "source"}
            or receipt.get("source") != "test_fixture"
            or receipt.get("outcome") not in {"completed", "not_executed"}
            or not all(
                isinstance(receipt.get(k), str) and receipt[k]
                for k in ("operation_id", "run_id")
            )
            or not isinstance(signature, str)
        ):
            raise ValueError("invalid fixture receipt")
        encoded = canonical(receipt)
        expected = hmac.new(self._key, encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ValueError("untrusted fixture receipt")
        with closing(
            sqlite3.connect(self.path, timeout=10, isolation_level=None)
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            op = db.execute(
                "SELECT * FROM controller_operations WHERE operation_id=? AND run_id=?",
                (receipt["operation_id"], receipt["run_id"]),
            ).fetchone()
            run = db.execute(
                "SELECT * FROM controller_runs WHERE run_id=?", (receipt["run_id"],)
            ).fetchone()
            if not op or not run:
                raise ValueError("unknown operation")
            if op["status"] == "reconciled":
                if op["receipt_json"] != encoded:
                    raise ValueError("conflicting receipt")
                return run["status"]
            if (
                op["status"] not in {"dispatching", "responded"}
                or run["status"] != "uncertain"
                or (op["status"] == "dispatching" and not run["inflight"])
            ):
                raise ValueError("operation is not uncertain")
            status = "partial" if receipt["outcome"] == "completed" else "halted"
            db.execute(
                "UPDATE controller_operations SET status='reconciled',receipt_json=? WHERE operation_id=?",
                (encoded, receipt["operation_id"]),
            )
            db.execute(
                "UPDATE controller_runs SET status=?,inflight=0,ended_at=? WHERE run_id=?",
                (status, datetime.now(UTC).isoformat(), receipt["run_id"]),
            )
            db.execute(
                "UPDATE controller_jobs SET state='stopped' WHERE run_id=?",
                (receipt["run_id"],),
            )
            seq = db.execute(
                "SELECT COALESCE(MAX(seq),0)+1 FROM controller_events WHERE run_id=?",
                (receipt["run_id"],),
            ).fetchone()[0]
            event = {
                "event_id": str(uuid.uuid4()),
                "run_id": receipt["run_id"],
                "seq": seq,
                "occurred_at": datetime.now(UTC).isoformat(),
                "stage": run["stage"],
                "status": status,
                "reason_code": "fixture_reconciled",
                "evidence_refs": [],
                "source": "fixture",
                "summary": "Fixture authority reconciled execution; no automatic dispatch",
            }
            db.execute(
                "INSERT INTO controller_events VALUES (?,?,?)",
                (receipt["run_id"], seq, canonical(event)),
            )
            db.commit()
            return status
