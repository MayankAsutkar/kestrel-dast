"""Inactive offline Controller consumer. No execute method or runtime import."""

import json
import sqlite3

from contracts.review_v11 import canonical

from .orchestration import GraphSnapshot, ImpactSet


class CandidateController:
    def __init__(self, path, discovery, bearer):
        self.path, self.discovery, self.bearer = str(path), discovery, bearer
        with sqlite3.connect(self.path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS candidate_inventory (run_id TEXT PRIMARY KEY, target_ref TEXT NOT NULL, body TEXT NOT NULL, impact TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS candidate_authorizations (operation_id TEXT PRIMARY KEY, context TEXT NOT NULL, attestation TEXT NOT NULL, receipt TEXT)"
            )

    def persist_attestation(self, value, *, context, operation_id, key, now):
        from contracts.authorization_attestation import verify

        decision = verify(
            value, key=key, context=context, operation_id=operation_id, now=now
        )
        encoded = canonical(value).decode()
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT attestation FROM candidate_authorizations WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
            if prior and prior[0] != encoded:
                raise ValueError("conflicting operation attestation")
            db.execute(
                "INSERT OR IGNORE INTO candidate_authorizations VALUES (?,?,?,NULL)",
                (operation_id, canonical(context.model_dump()).decode(), encoded),
            )
        return decision

    def persist_receipt(
        self, operation_id, bound_receipt, *, context, key, now, identities, bearer
    ):
        from contracts.authorization_attestation import verify
        from contracts.review_v11 import CandidateReceipt

        identities.require(
            bearer, role="warden", run_id=context.run_id, target_ref=context.target_ref
        )
        if (
            not isinstance(bound_receipt, dict)
            or set(bound_receipt)
            != {"operation_id", "binding", "receipt", "automatic_replay"}
            or bound_receipt["operation_id"] != operation_id
            or bound_receipt["automatic_replay"] is not False
        ):
            raise ValueError("missing authoritative receipt binding")
        receipt = CandidateReceipt.model_validate(bound_receipt["receipt"])
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT context,attestation,receipt FROM candidate_authorizations WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
            if prior is None or prior[0] != canonical(context.model_dump()).decode():
                raise ValueError("missing operation attestation")
            decision = verify(
                json.loads(prior[1]),
                key=key,
                context=context,
                operation_id=operation_id,
                now=now,
            )
            binding = bound_receipt["binding"]
            if (
                binding.get("context") != context.model_dump()
                or binding.get("authorization_digest") != decision.get("plan_digest")
                or binding.get("plan_id") != decision.get("plan_id")
            ):
                raise ValueError("attestation receipt binding mismatch")
            if not decision["allowed"] or (
                receipt.run_id,
                receipt.target_ref,
                receipt.plan_id,
            ) != (context.run_id, context.target_ref, decision["plan_id"]):
                raise ValueError("receipt authorization mismatch")
            encoded = canonical(receipt.model_dump()).decode()
            if prior[2] and prior[2] != encoded:
                before = CandidateReceipt.model_validate(json.loads(prior[2]))
                if (
                    before.receipt_id != receipt.receipt_id
                    or before.started_ms != receipt.started_ms
                    or before.outcome != "uncertain"
                    or not receipt.outcome.startswith("reconciled_")
                    or not receipt.reconciled_by
                ):
                    raise ValueError("receipt transition rejected")
            db.execute(
                "UPDATE candidate_authorizations SET receipt=? WHERE operation_id=?",
                (encoded, operation_id),
            )
        return {
            "source": "synthetic_candidate",
            "outcome": receipt.outcome,
            "automatic_replay": False,
        }

    def refresh(self, *, run_id, target_ref):
        graph = GraphSnapshot.model_validate(
            self.discovery.refresh(self.bearer, run_id=run_id, target_ref=target_ref)
        )
        if graph.target_ref != target_ref:
            raise ValueError("cross-target snapshot")
        impact = ImpactSet.model_validate(
            self.discovery.impact(
                self.bearer,
                run_id=run_id,
                target_ref=target_ref,
                snapshot_ref=graph.snapshot_ref,
                previous_snapshot_ref=None,
            )
        )
        with sqlite3.connect(self.path) as db:
            db.execute(
                "INSERT OR REPLACE INTO candidate_inventory VALUES (?,?,?,?)",
                (
                    run_id,
                    target_ref,
                    canonical(graph.model_dump()).decode(),
                    canonical(impact.model_dump()).decode(),
                ),
            )
        return graph

    def inventory(self, *, run_id, target_ref):
        with sqlite3.connect(self.path) as db:
            row = db.execute(
                "SELECT body FROM candidate_inventory WHERE run_id=? AND target_ref=?",
                (run_id, target_ref),
            ).fetchone()
        if row is None:
            raise ValueError("inventory unavailable")
        return GraphSnapshot.model_validate(json.loads(row[0])).model_dump()

    def project(self, *, run_id, target_ref, after="", limit=20):
        if (
            type(limit) is not int
            or not 1 <= limit <= 100
            or not isinstance(after, str)
            or len(after) > 128
        ):
            raise ValueError("invalid candidate pagination")
        try:
            inventory = {
                "status": "available",
                "data": self.inventory(run_id=run_id, target_ref=target_ref),
            }
        except ValueError:
            inventory = {"status": "unavailable"}
        with sqlite3.connect(self.path) as db:
            rows = db.execute(
                "SELECT operation_id,receipt FROM candidate_authorizations WHERE json_extract(context,'$.run_id')=? AND json_extract(context,'$.target_ref')=? AND operation_id>? ORDER BY operation_id LIMIT ?",
                (run_id, target_ref, after, limit + 1),
            ).fetchall()
        return {
            "source": "synthetic_candidate",
            "verified_live_finding": False,
            "inventory": inventory,
            "evidence": {"status": "unavailable"},
            "receipts": {
                "items": [
                    {
                        "operation_id": row[0],
                        "receipt": json.loads(row[1]) if row[1] else None,
                    }
                    for row in rows[:limit]
                ],
                "next_cursor": rows[limit - 1][0] if len(rows) > limit else None,
            },
        }

    async def refresh_via_transport(self, client, *, run_id, target_ref):
        graph = GraphSnapshot.model_validate(
            await client.call("refresh", {"run_id": run_id, "target_ref": target_ref})
        )
        if graph.target_ref != target_ref:
            raise ValueError("cross-target snapshot")
        impact = ImpactSet.model_validate(
            await client.call(
                "impact",
                {
                    "run_id": run_id,
                    "target_ref": target_ref,
                    "snapshot_ref": graph.snapshot_ref,
                    "previous_snapshot_ref": None,
                },
            )
        )
        if impact.snapshot_ref != graph.snapshot_ref or impact.target_ref != target_ref:
            raise ValueError("impact binding mismatch")
        with sqlite3.connect(self.path) as db:
            db.execute(
                "INSERT OR REPLACE INTO candidate_inventory VALUES (?,?,?,?)",
                (
                    run_id,
                    target_ref,
                    canonical(graph.model_dump()).decode(),
                    canonical(impact.model_dump()).decode(),
                ),
            )
        return graph
