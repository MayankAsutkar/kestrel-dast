"""Inactive offline Controller consumer. No execute method or runtime import."""

import json
import re
import sqlite3
from contextlib import closing

from contracts.review_v11 import canonical

from .orchestration import GraphSnapshot, ImpactSet

_VERIFICATION_STATUSES = frozenset(
    {
        "eligible_for_review",
        "candidate",
        "review_required",
        "not_observed",
        "inconclusive",
        "unsupported",
        "blocked",
        "resolved",
        "reopened",
    }
)
_VERIFICATION_SOURCES = frozenset(
    {"test_fixture", "actual_lab", "approved_staging", "unknown"}
)
_SECRET_RE = re.compile(
    r"(?i)(?:\bBearer\s+[A-Za-z0-9._~+/=-]{4,}|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b|\b(?:api[_-]?key|token|secret|password|authorization)(\s*[:=]\s*)(?:['\"]?[^\s'\",;]+))"
)


def _sanitize_candidate_value(value):
    if isinstance(value, str):
        cleaned = " ".join(value.replace("\r", " ").replace("\n", " ").split())
        cleaned = _SECRET_RE.sub(
            lambda m: f"{m.group(1)}[REDACTED]" if m.lastindex else "[REDACTED]",
            cleaned,
        )
        return cleaned[:2048]
    if isinstance(value, dict):
        return {str(k): _sanitize_candidate_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_candidate_value(item) for item in value]
    return value


def _validate_candidate_verification(value: object) -> dict:
    if not isinstance(value, dict):
        raise TypeError("invalid candidate verification payload")
    status = value.get("status")
    source = value.get("source")
    if status not in _VERIFICATION_STATUSES or source not in _VERIFICATION_SOURCES:
        raise ValueError("invalid candidate verification status or source")
    if value.get("verified_live_finding", False) is not False:
        raise ValueError("candidate verification cannot assert verified_live_finding")
    finding = value.get("finding")
    if (
        isinstance(finding, dict)
        and finding.get("verified_live_finding", False) is not False
    ):
        raise ValueError("candidate finding cannot assert verified_live_finding")
    sanitized = _sanitize_candidate_value(value)
    sanitized["verified_live_finding"] = False
    return sanitized


class CandidateController:
    def __init__(
        self, path, discovery, bearer, verification=None, verification_bearer=""
    ):
        self.path = str(path)
        self.discovery = discovery
        self.bearer = bearer
        self.verification = verification
        self.verification_bearer = verification_bearer
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS candidate_inventory (run_id TEXT PRIMARY KEY, target_ref TEXT NOT NULL, body TEXT NOT NULL, impact TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS candidate_authorizations (operation_id TEXT PRIMARY KEY, context TEXT NOT NULL, attestation TEXT NOT NULL, receipt TEXT)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS candidate_verification (run_id TEXT NOT NULL, target_ref TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY (run_id, target_ref))"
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

    def persist_verification(self, *, run_id, target_ref, verification):
        validated = _validate_candidate_verification(verification)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO candidate_verification VALUES (?,?,?)",
                (run_id, target_ref, canonical(validated).decode()),
            )
        return validated

    def refresh_verification(self, *, run_id, target_ref):
        if self.verification is None:
            raise ValueError("verification dependency unavailable")
        result = self.verification.refresh(
            self.verification_bearer, run_id=run_id, target_ref=target_ref
        )
        return self.persist_verification(
            run_id=run_id, target_ref=target_ref, verification=result
        )

    async def refresh_verification_via_transport(self, client, *, run_id, target_ref):
        result = await client.call(
            "refresh", {"run_id": run_id, "target_ref": target_ref}
        )
        return self.persist_verification(
            run_id=run_id, target_ref=target_ref, verification=result
        )

    def inventory(self, *, run_id, target_ref):
        with closing(sqlite3.connect(self.path)) as db:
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
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT operation_id,receipt FROM candidate_authorizations WHERE json_extract(context,'$.run_id')=? AND json_extract(context,'$.target_ref')=? AND operation_id>? ORDER BY operation_id LIMIT ?",
                (run_id, target_ref, after, limit + 1),
            ).fetchall()
            verif_row = db.execute(
                "SELECT body FROM candidate_verification WHERE run_id=? AND target_ref=?",
                (run_id, target_ref),
            ).fetchone()
        if verif_row is None:
            evidence = {"status": "unavailable"}
        else:
            verif_data = _validate_candidate_verification(json.loads(verif_row[0]))
            if verif_data["status"] == "unsupported":
                evidence = {
                    "status": "unsupported",
                    "reason_code": verif_data.get("reason_code", "unsupported_schema"),
                    "data": verif_data,
                }
            else:
                evidence = {"status": "available", "data": verif_data}
        return {
            "source": "synthetic_candidate",
            "verified_live_finding": False,
            "inventory": inventory,
            "evidence": evidence,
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
