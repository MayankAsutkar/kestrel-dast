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


def _ctx_field(ctx, name: str):
    if isinstance(ctx, dict):
        return ctx.get(name)
    return getattr(ctx, name, None)


def _validate_candidate_verification(
    value: object,
    *,
    expected_run_id: str | None = None,
    expected_target_ref: str | None = None,
    expected_revision: str | None = None,
    expected_context=None,
) -> dict:
    if not isinstance(value, dict):
        raise TypeError("invalid candidate verification payload")
    status = value.get("status")
    source = value.get("source")
    if status not in _VERIFICATION_STATUSES or source not in _VERIFICATION_SOURCES:
        raise ValueError("invalid candidate verification status or source")
    if value.get("verified_live_finding", False) is not False:
        raise ValueError("candidate verification cannot assert verified_live_finding")

    provenance = value.get("provenance")
    if (
        expected_run_id is not None
        or expected_target_ref is not None
        or expected_revision is not None
        or expected_context is not None
    ) and not isinstance(provenance, dict):
        raise ValueError("candidate verification missing provenance")

    rev = None
    if isinstance(provenance, dict):
        if expected_run_id is not None and provenance.get("run_id") != expected_run_id:
            raise ValueError("candidate verification run_id scope mismatch")
        if (
            expected_target_ref is not None
            and provenance.get("target_ref") != expected_target_ref
        ):
            raise ValueError("candidate verification target_ref scope mismatch")
        rev = provenance.get("revision")
        if not isinstance(rev, str) or not rev or rev == "unknown":
            raise ValueError("candidate verification unreviewed revision")
        if expected_revision is not None and rev != expected_revision:
            raise ValueError("candidate verification revision mismatch")
        if expected_context is not None:
            ctx_run = _ctx_field(expected_context, "run_id")
            ctx_target = _ctx_field(expected_context, "target_ref")
            ctx_rev = _ctx_field(expected_context, "revision")
            ctx_pol_ref = _ctx_field(expected_context, "policy_ref")
            ctx_pol_rev = _ctx_field(expected_context, "policy_revision")
            ctx_digest = _ctx_field(expected_context, "binding_digest") or _ctx_field(
                expected_context, "context_digest"
            )
            ctx_pol_dig = _ctx_field(expected_context, "policy_digest")
            ctx_lim_dig = _ctx_field(expected_context, "limits_digest")
            if (
                provenance.get("run_id") != ctx_run
                or provenance.get("target_ref") != ctx_target
                or not isinstance(ctx_rev, str)
                or ctx_rev == "unknown"
                or rev != ctx_rev
            ):
                raise ValueError("candidate verification context scope mismatch")
            if ctx_pol_ref is not None and provenance.get("policy_ref") != ctx_pol_ref:
                raise ValueError("candidate verification policy_ref mismatch")
            if ctx_pol_rev is not None and str(
                provenance.get("policy_revision")
            ) != str(ctx_pol_rev):
                raise ValueError("candidate verification policy_revision mismatch")
            for p_key, c_val in (
                ("context_digest", ctx_digest),
                ("policy_digest", ctx_pol_dig),
                ("limits_digest", ctx_lim_dig),
            ):
                if c_val is not None:
                    if (
                        source in {"actual_lab", "approved_staging"}
                        and status != "unsupported"
                        and p_key not in provenance
                    ):
                        raise ValueError(
                            "acquired verification missing context digest provenance"
                        )
                    if p_key in provenance and provenance.get(p_key) != c_val:
                        raise ValueError(
                            "candidate verification context digest mismatch"
                        )

    finding = value.get("finding")
    if finding is not None:
        if not isinstance(finding, dict):
            raise TypeError("invalid candidate finding payload")
        if finding.get("verified_live_finding", False) is not False:
            raise ValueError("candidate finding cannot assert verified_live_finding")
        target_expect = expected_target_ref or (
            provenance.get("target_ref") if isinstance(provenance, dict) else None
        )
        if target_expect is not None and finding.get("target_ref") != target_expect:
            raise ValueError("candidate finding target_ref scope mismatch")
        rev_expect = expected_revision or rev
        if rev_expect is not None and finding.get("revision") != rev_expect:
            raise ValueError("candidate finding revision scope mismatch")

    retest = value.get("retest")
    if retest is not None:
        if not isinstance(retest, dict):
            raise TypeError("invalid candidate retest payload")
        rev_expect = expected_revision or rev
        if (
            rev_expect is not None
            and retest.get("revision") is not None
            and retest.get("revision") != rev_expect
        ):
            raise ValueError("candidate retest revision scope mismatch")

    sanitized = _sanitize_candidate_value(value)
    sanitized["verified_live_finding"] = False
    return sanitized


class CandidateController:
    def __init__(
        self,
        path,
        discovery,
        bearer,
        verification=None,
        verification_bearer="",
        contexts=None,
    ):
        self.path = str(path)
        self.discovery = discovery
        self.bearer = bearer
        self.verification = verification
        self.verification_bearer = verification_bearer
        self._contexts = {c.run_id: c for c in contexts} if contexts else {}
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

    def persist_verification(
        self,
        *,
        run_id,
        target_ref,
        verification,
        expected_revision=None,
        expected_context=None,
    ):
        ctx = (
            expected_context
            if expected_context is not None
            else self._contexts.get(run_id)
        )
        validated = _validate_candidate_verification(
            verification,
            expected_run_id=run_id,
            expected_target_ref=target_ref,
            expected_revision=expected_revision,
            expected_context=ctx,
        )

        def stable_view(doc: dict) -> dict:
            out = {k: v for k, v in doc.items() if k != "evaluated_at"}
            if isinstance(out.get("finding"), dict):
                out["finding"] = {
                    k: v for k, v in out["finding"].items() if k != "updated_at"
                }
            if isinstance(out.get("retest"), dict):
                out["retest"] = {
                    k: v for k, v in out["retest"].items() if k != "evaluated_at"
                }
            return out

        encoded = canonical(validated).decode()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            inv_row = db.execute(
                "SELECT body FROM candidate_inventory WHERE run_id=? AND target_ref=?",
                (run_id, target_ref),
            ).fetchone()
            if inv_row is not None:
                inv_doc = json.loads(inv_row[0])
                if inv_doc.get("revision") != validated["provenance"]["revision"]:
                    raise ValueError(
                        "candidate verification disagrees with inventory revision"
                    )
            prior = db.execute(
                "SELECT body FROM candidate_verification WHERE run_id=? AND target_ref=?",
                (run_id, target_ref),
            ).fetchone()
            if prior is not None:
                prior_doc = json.loads(prior[0])
                if stable_view(prior_doc) != stable_view(validated):
                    raise ValueError("conflicting candidate verification mutation")
                return prior_doc
            db.execute(
                "INSERT INTO candidate_verification VALUES (?,?,?)",
                (run_id, target_ref, encoded),
            )
        return validated

    def refresh_verification(
        self, *, run_id, target_ref, expected_revision=None, expected_context=None
    ):
        if self.verification is None:
            raise ValueError("verification dependency unavailable")
        result = self.verification.refresh(
            self.verification_bearer, run_id=run_id, target_ref=target_ref
        )
        return self.persist_verification(
            run_id=run_id,
            target_ref=target_ref,
            verification=result,
            expected_revision=expected_revision,
            expected_context=expected_context,
        )

    async def refresh_verification_via_transport(
        self,
        client,
        *,
        run_id,
        target_ref,
        expected_revision=None,
        expected_context=None,
    ):
        result = await client.call(
            "refresh", {"run_id": run_id, "target_ref": target_ref}
        )
        return self.persist_verification(
            run_id=run_id,
            target_ref=target_ref,
            verification=result,
            expected_revision=expected_revision,
            expected_context=expected_context,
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

    def project(self, *, run_id, target_ref, after="", limit=20, expected_context=None):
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
            ctx = (
                expected_context
                if expected_context is not None
                else self._contexts.get(run_id)
            )
            verif_data = _validate_candidate_verification(
                json.loads(verif_row[0]),
                expected_run_id=run_id,
                expected_target_ref=target_ref,
                expected_context=ctx,
            )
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
