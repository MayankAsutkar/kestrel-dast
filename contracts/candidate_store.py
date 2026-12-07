"""Persistent offline candidate limits and authoritative receipt inbox.

No execution or reconciliation authority is exposed by this module.
"""

import json
import sqlite3
from datetime import UTC, datetime

from .review_v11 import CandidateReceipt, canonical, digest


class ImmutableLimitsRegistry:
    def __init__(self, path):
        self.path = str(path)
        with sqlite3.connect(self.path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS candidate_limits (ref TEXT PRIMARY KEY, revision INTEGER NOT NULL, digest TEXT NOT NULL, body TEXT NOT NULL)"
            )

    def resolve(self, limits, *, expected_revision, expected_digest):
        body = limits.model_dump()
        if body["revision"] != expected_revision or digest(body) != expected_digest:
            raise ValueError("limits binding mismatch")
        if datetime.fromisoformat(body["deadline_at"]) <= datetime.now(UTC):
            raise ValueError("limits expired")
        encoded = canonical(body).decode()
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT body FROM candidate_limits WHERE ref=?", (body["limits_ref"],)
            ).fetchone()
            if row and row[0] != encoded:
                raise ValueError("immutable limits reference changed")
            db.execute(
                "INSERT OR IGNORE INTO candidate_limits VALUES (?,?,?,?)",
                (body["limits_ref"], expected_revision, expected_digest, encoded),
            )
        return body


class ReceiptInbox:
    """Consume authenticated Warden receipts without ever scheduling replay."""

    def __init__(self, path, identities):
        self.path, self.identities = str(path), identities
        with sqlite3.connect(self.path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS candidate_receipts (receipt_id TEXT PRIMARY KEY, body TEXT NOT NULL)"
            )

    def consume(self, bearer, value, *, run_id, target_ref, plan_id):
        self.identities.require(
            bearer, role="warden", target_ref=target_ref, run_id=run_id
        )
        receipt = CandidateReceipt.model_validate(value)
        if (receipt.run_id, receipt.target_ref, receipt.plan_id) != (
            run_id,
            target_ref,
            plan_id,
        ):
            raise ValueError("receipt scope mismatch")
        encoded = canonical(receipt.model_dump()).decode()
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT body FROM candidate_receipts WHERE receipt_id=?",
                (receipt.receipt_id,),
            ).fetchone()
            if row and row[0] != encoded:
                prior = CandidateReceipt.model_validate(json.loads(row[0]))
                if (
                    prior.outcome != "uncertain"
                    or not receipt.outcome.startswith("reconciled_")
                    or not receipt.reconciled_by
                ):
                    raise ValueError("conflicting authoritative receipt")
                if (
                    prior.run_id,
                    prior.target_ref,
                    prior.plan_id,
                    prior.started_ms,
                ) != (
                    receipt.run_id,
                    receipt.target_ref,
                    receipt.plan_id,
                    receipt.started_ms,
                ):
                    raise ValueError("receipt binding changed")
            db.execute(
                "INSERT OR REPLACE INTO candidate_receipts VALUES (?,?)",
                (receipt.receipt_id, encoded),
            )
        # Even confirmed no-effect does not enqueue a retry.
        return {"outcome": receipt.outcome, "automatic_replay": False}


class OperationReceiptRegistry:
    """Authoritative offline association; never authorizes or dispatches."""

    def __init__(self, path, identities):
        self.path, self.identities = str(path), identities
        with sqlite3.connect(self.path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS bound_operations (operation_id TEXT PRIMARY KEY, binding TEXT NOT NULL, receipt_id TEXT UNIQUE, receipt TEXT)"
            )

    def register(self, *, idempotency_key, context, plan_id, authorization_digest):
        from pydantic import TypeAdapter

        from .review_v11 import Digest, Ref

        TypeAdapter(Ref).validate_python(idempotency_key)
        TypeAdapter(Ref).validate_python(plan_id)
        TypeAdapter(Digest).validate_python(authorization_digest)
        operation_id = digest(
            {"run_id": context.run_id, "idempotency_key": idempotency_key}
        )
        binding = canonical(
            {
                "context": context.model_dump(),
                "plan_id": plan_id,
                "authorization_digest": authorization_digest,
                "idempotency_key": idempotency_key,
            }
        ).decode()
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT binding FROM bound_operations WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
            if prior and prior[0] != binding:
                raise ValueError("idempotency binding conflict")
            db.execute(
                "INSERT OR IGNORE INTO bound_operations VALUES (?,?,NULL,NULL)",
                (operation_id, binding),
            )
        return operation_id

    def attach(self, operation_id, receipt, *, bearer):
        receipt = CandidateReceipt.model_validate(receipt)
        self.identities.require(
            bearer, role="warden", target_ref=receipt.target_ref, run_id=receipt.run_id
        )
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT binding,receipt_id,receipt FROM bound_operations WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
            if row is None:
                raise ValueError("unknown operation")
            binding = json.loads(row[0])
            context = binding["context"]
            if (receipt.run_id, receipt.target_ref, receipt.plan_id) != (
                context["run_id"],
                context["target_ref"],
                binding["plan_id"],
            ):
                raise ValueError("operation receipt mismatch")
            if row[1] is not None and row[1] != receipt.receipt_id:
                raise ValueError("operation already associated")
            encoded = canonical(receipt.model_dump()).decode()
            if row[2] and row[2] != encoded:
                prior = CandidateReceipt.model_validate(json.loads(row[2]))
                if (
                    prior.outcome != "uncertain"
                    or not receipt.outcome.startswith("reconciled_")
                    or not receipt.reconciled_by
                    or receipt.started_ms != prior.started_ms
                ):
                    raise ValueError("receipt transition rejected")
            db.execute(
                "UPDATE bound_operations SET receipt_id=?,receipt=? WHERE operation_id=?",
                (receipt.receipt_id, encoded, operation_id),
            )
        return {
            "operation_id": operation_id,
            "binding": binding,
            "receipt": receipt.model_dump(),
            "automatic_replay": False,
        }
