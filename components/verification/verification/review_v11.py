"""Unratified, offline-only DTOs and deterministic candidate verification evaluators.

Decoding or evaluating synthetic/candidate values proves only structured control and
policy alignment within an offline or reviewed candidate scope. It does not grant
live dispatch authority or promote synthetic captures into verified live findings.
"""

import hashlib
import hmac
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator

from .contracts import EvidenceRecord, Ref, Strict, UTCStamp, VerifyInput
from .planning import Digest
from .triage import CLASSIFICATION, redact_bounded, synthetic_kbis

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SECRET_RE = re.compile(
    r"(?i)(?:\bBearer\s+[A-Za-z0-9._~+/=-]{4,}|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b|\b(?:api[_-]?key|token|secret|password|authorization)\s*[:=]\s*['\"]?[^\s'\",;]+)"
)


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _sha256_hex(value: object) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _parse_utc(value: str, label: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"invalid {label} timestamp")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid {label} timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(f"{label} must be UTC")
    return parsed.astimezone(UTC)


def _require_clean_text(value: str, label: str) -> None:
    if not isinstance(value, str) or _CONTROL_RE.search(value):
        raise ValueError(f"control characters not allowed in {label}")
    if _SECRET_RE.search(value):
        raise ValueError(f"unredacted secret in {label}")


class ReviewVerifyInput(VerifyInput):
    """Option B shape only; V1 remains strict and does not accept this field."""

    authorization_digest: Digest | None = None

    @field_validator("authorization_digest", mode="before")
    @classmethod
    def reject_explicit_null(cls, value):
        if value is None:
            raise ValueError("authorization_digest must be omitted or a digest")
        return value


class ReviewOwnershipMeasurement(Strict):
    """Proposed reviewed capability output, not a proof or a verdict."""

    schema_ref: Literal["ownership-corroborated.v1"]
    resource_ref: Ref
    identity_ref: Ref
    snapshot_ref: Ref
    authorization_digest: Digest
    positive_control_passed: bool
    negative_control_passed: bool
    authentication_valid: bool
    observation_complete: bool
    primary_source_ref: Ref
    primary_observed_at: UTCStamp
    observed_access: bool | None
    readback_source_ref: Ref
    readback_observed_at: UTCStamp
    readback_access: bool | None


class ReviewEvidenceRecord(EvidenceRecord):
    """The proposed integrated shape excludes fixture-labelled records.

    The source field remains an assertion requiring authenticated provenance;
    parsing this type does not establish a trusted source.
    """

    source: Literal["actual_lab", "approved_staging"]


class ReviewEvidence(Strict):
    record: ReviewEvidenceRecord
    measurement: ReviewOwnershipMeasurement


class SyntheticReviewEvidenceRecord(ReviewEvidenceRecord):
    source: Literal["test_fixture"]


class SyntheticReviewEvidence(Strict):
    record: SyntheticReviewEvidenceRecord
    measurement: ReviewOwnershipMeasurement


class ReviewResourcePolicy(Strict):
    """Independently reviewed authorization expectation for a candidate resource."""

    resource_ref: Ref
    fixture_ref: Ref
    scope_ref: Ref
    root_cause_ref: Ref
    relationship: Literal["private", "shared", "delegated"]
    impact: Literal["ordinary", "sensitive", "unknown"]
    owner_ref: Ref | None = None
    policy_ref: Ref | None = None
    policy_revision: Ref | Annotated[int, Field(ge=1)] | None = None
    invariant_ref: Ref = "ownership-v1"

    @property
    def expected_access(self) -> bool:
        return self.relationship in ("shared", "delegated")


_REQUIRED_ACQ_META_KEYS = frozenset(
    {
        "producer",
        "schema_version",
        "source",
        "context_digest",
        "operation_id",
        "authorization_digest",
        "policy_digest",
        "limits_digest",
    }
)
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def _verify_acquisition_envelope(
    raw_value: dict,
    record: ReviewEvidenceRecord | SyntheticReviewEvidenceRecord,
    measurement: ReviewOwnershipMeasurement,
    *,
    expected: dict,
    acquisition_meta: dict | None,
    acquisition_signature: str | None,
    acquisition_key: bytes | None,
) -> None:
    if (
        not isinstance(acquisition_key, bytes)
        or len(acquisition_key) < 32
        or not isinstance(acquisition_meta, dict)
        or not isinstance(acquisition_signature, str)
    ):
        raise ValueError("untrusted acquisition signature")
    if set(acquisition_meta) != _REQUIRED_ACQ_META_KEYS:
        raise ValueError("unsupported acquisition metadata")
    if (
        acquisition_meta.get("producer") != "warden"
        or acquisition_meta.get("schema_version") != "1.1"
        or acquisition_meta.get("source") != record.source
    ):
        raise ValueError("acquisition provenance mismatch")
    _require_clean_text(acquisition_meta.get("operation_id"), "operation_id")
    for digest_key in (
        "context_digest",
        "authorization_digest",
        "policy_digest",
        "limits_digest",
    ):
        val = acquisition_meta.get(digest_key)
        if not isinstance(val, str) or not _HEX64_RE.fullmatch(val):
            raise ValueError("invalid acquisition metadata digest")
    required_expected = (
        "context_digest",
        "operation_id",
        "authorization_digest",
        "policy_digest",
        "limits_digest",
    )
    if any(not expected.get(key) for key in required_expected):
        raise ValueError("missing expected acquisition context")
    if (
        acquisition_meta["authorization_digest"] != measurement.authorization_digest
        or any(acquisition_meta[key] != expected[key] for key in required_expected)
        or (
            "schema_version" in expected
            and expected["schema_version"] is not None
            and expected["schema_version"] != acquisition_meta["schema_version"]
        )
    ):
        raise ValueError("acquisition provenance mismatch")
    envelope_body = {
        "record": raw_value["record"],
        "measurement": raw_value["measurement"],
        "acquisition_meta": acquisition_meta,
    }
    expected_sig = hmac.new(
        acquisition_key, _canonical_bytes(envelope_body), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected_sig, acquisition_signature):
        raise ValueError("untrusted acquisition signature")


def validate_candidate_evidence(
    value,
    *,
    expected,
    now,
    synthetic_only=False,
    acquisition_meta=None,
    acquisition_signature=None,
    acquisition_key=None,
    require_acquisition_signature=False,
):
    """Offline binding validator. Expected values must come from reviewed state.

    This returns evidence eligibility, never a vulnerability verdict. It is not
    connected to an API or integrated readiness.
    """
    evidence_input = value
    if (
        isinstance(value, dict)
        and "record" in value
        and "measurement" in value
        and ("acquisition_meta" in value or "signature" in value)
    ):
        if acquisition_meta is None:
            acquisition_meta = value.get("acquisition_meta")
        if acquisition_signature is None:
            acquisition_signature = value.get("signature")
        evidence_input = {
            "record": value["record"],
            "measurement": value["measurement"],
        }

    evidence = (
        SyntheticReviewEvidence if synthetic_only else ReviewEvidence
    ).model_validate(evidence_input)
    record, measurement = evidence.record, evidence.measurement
    if (
        not expected.get("revision")
        or expected["revision"] == "unknown"
        or record.revision == "unknown"
    ):
        raise ValueError("unreviewed revision")
    for name in ("run_id", "target_ref", "revision", "plan_id", "oracle_ref"):
        if getattr(record, name) != expected[name]:
            raise ValueError("record binding mismatch")
    for name in (
        "resource_ref",
        "identity_ref",
        "snapshot_ref",
        "authorization_digest",
    ):
        if getattr(measurement, name) != expected[name]:
            raise ValueError("measurement binding mismatch")
    _require_clean_text(record.result_summary, "result_summary")
    _require_clean_text(record.evidence_ref, "evidence_ref")
    for ref in record.provenance_refs:
        _require_clean_text(ref, "provenance_ref")
    for ref in record.audit_refs:
        _require_clean_text(ref, "audit_ref")
    if _sha256_hex(measurement.model_dump()) != record.artifact_digest:
        raise ValueError("artifact digest mismatch")
    if (
        not synthetic_only
        and (
            require_acquisition_signature
            or acquisition_key is not None
            or acquisition_signature is not None
            or acquisition_meta is not None
        )
    ) or (
        synthetic_only
        and (acquisition_signature is not None or acquisition_meta is not None)
    ):
        _verify_acquisition_envelope(
            evidence_input,
            record,
            measurement,
            expected=expected,
            acquisition_meta=acquisition_meta,
            acquisition_signature=acquisition_signature,
            acquisition_key=acquisition_key,
        )
    sources = {measurement.primary_source_ref, measurement.readback_source_ref}
    if len(sources) != 2 or not sources <= set(record.provenance_refs):
        raise ValueError("independent provenance missing")
    if not record.audit_refs or len(set(record.audit_refs)) != len(record.audit_refs):
        raise ValueError("audit provenance missing")
    now_dt = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    times = [
        _parse_utc(measurement.primary_observed_at, "primary_observed_at"),
        _parse_utc(measurement.readback_observed_at, "readback_observed_at"),
    ]
    issued = _parse_utc(expected["issued_at"], "issued_at")
    observed = _parse_utc(record.observed_at, "observed_at")
    expires = _parse_utc(expected["expires_at"], "expires_at")
    if not all(issued <= stamp <= observed <= now_dt for stamp in times):
        raise ValueError("stale evidence")
    if now_dt >= expires:
        raise ValueError("review expired")
    if record.control_outcome == "fail":
        return "inconclusive"
    if not synthetic_only and record.control_outcome != "pass":
        return "inconclusive"
    complete = (
        measurement.positive_control_passed
        and measurement.negative_control_passed
        and measurement.authentication_valid
        and measurement.observation_complete
    )
    return (
        "eligible_for_review"
        if complete
        and measurement.observed_access is not None
        and measurement.observed_access == measurement.readback_access
        else "inconclusive"
    )


class CandidateVerificationStore:
    """Durable SQLite persistence for candidate verification and retest state."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS candidate_assessments (
                    assessment_key TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    target_ref TEXT NOT NULL,
                    plan_id TEXT NOT NULL,
                    revision TEXT NOT NULL,
                    revision_index INTEGER NOT NULL,
                    evidence_ref TEXT NOT NULL,
                    finding_id TEXT,
                    record_digest TEXT NOT NULL,
                    body TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS candidate_evidence_refs (
                    evidence_ref TEXT PRIMARY KEY,
                    record_digest TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    target_ref TEXT NOT NULL,
                    revision TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS candidate_finding_heads (
                    finding_id TEXT PRIMARY KEY,
                    revision_index INTEGER NOT NULL,
                    revision TEXT NOT NULL,
                    target_ref TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    body TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS candidate_revision_order (
                    target_ref TEXT NOT NULL,
                    revision TEXT NOT NULL,
                    revision_index INTEGER NOT NULL,
                    PRIMARY KEY (target_ref, revision),
                    UNIQUE (target_ref, revision_index)
                );
                """
            )

    def get_finding_head(self, finding_id: str) -> dict | None:
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            row = db.execute(
                "SELECT revision_index, revision, target_ref, run_id, body FROM candidate_finding_heads WHERE finding_id=?",
                (finding_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "finding_id": finding_id,
            "revision_index": row[0],
            "revision": row[1],
            "target_ref": row[2],
            "run_id": row[3],
            "finding": json.loads(row[4]),
        }

    def list_assessments(
        self, *, run_id: str | None = None, target_ref: str | None = None
    ) -> list[dict]:
        clauses: list[str] = []
        params: list[str] = []
        if run_id is not None:
            clauses.append("run_id=?")
            params.append(run_id)
        if target_ref is not None:
            clauses.append("target_ref=?")
            params.append(target_ref)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            rows = db.execute(
                f"SELECT revision_index, revision, run_id, target_ref, body FROM candidate_assessments {where} ORDER BY revision_index ASC, rowid ASC",
                params,
            ).fetchall()
        return [
            {
                "revision_index": r[0],
                "revision": r[1],
                "run_id": r[2],
                "target_ref": r[3],
                "assessment": json.loads(r[4]),
            }
            for r in rows
        ]

    def record_assessment(
        self,
        *,
        assessment_key: str,
        run_id: str,
        target_ref: str,
        plan_id: str,
        revision: str,
        revision_index: int,
        evidence_ref: str,
        record_digest: str,
        outcome_body: dict,
        finding: dict | None,
    ) -> dict:
        if type(revision_index) is not int or revision_index < 1:
            raise ValueError("invalid revision_index ordering")
        if not isinstance(revision, str) or not revision or revision == "unknown":
            raise ValueError("unreviewed revision")
        encoded = _canonical_bytes(outcome_body).decode("utf-8")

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

        def stable_finding(doc: dict) -> dict:
            return {k: v for k, v in doc.items() if k != "updated_at"}

        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT run_id, target_ref, plan_id, revision, revision_index, evidence_ref, record_digest, body FROM candidate_assessments WHERE assessment_key=?",
                (assessment_key,),
            ).fetchone()
            if prior is not None:
                prior_doc = json.loads(prior[7])
                if prior[:7] != (
                    run_id,
                    target_ref,
                    plan_id,
                    revision,
                    revision_index,
                    evidence_ref,
                    record_digest,
                ) or stable_view(prior_doc) != stable_view(outcome_body):
                    raise ValueError("candidate verification is immutable")
                return prior_doc

            if evidence_ref:
                seen = db.execute(
                    "SELECT record_digest, run_id, target_ref, revision FROM candidate_evidence_refs WHERE evidence_ref=?",
                    (evidence_ref,),
                ).fetchone()
                if seen is not None and seen != (
                    record_digest,
                    run_id,
                    target_ref,
                    revision,
                ):
                    raise ValueError("conflicting candidate evidence replay")
                db.execute(
                    "INSERT OR IGNORE INTO candidate_evidence_refs VALUES (?,?,?,?,?)",
                    (evidence_ref, record_digest, run_id, target_ref, revision),
                )

            rev_matches = db.execute(
                "SELECT revision, revision_index FROM candidate_revision_order WHERE target_ref=? AND (revision=? OR revision_index=?)",
                (target_ref, revision, revision_index),
            ).fetchall()
            if rev_matches and rev_matches != [(revision, revision_index)]:
                raise ValueError("conflicting candidate revision ordering")
            if not rev_matches:
                db.execute(
                    "INSERT INTO candidate_revision_order VALUES (?,?,?)",
                    (target_ref, revision, revision_index),
                )

            finding_id = (
                finding.get("finding_id")
                if isinstance(finding, dict)
                else (
                    outcome_body["retest"].get("finding_id")
                    if isinstance(outcome_body.get("retest"), dict)
                    else None
                )
            )
            if isinstance(finding, dict) and finding_id:
                head_row = db.execute(
                    "SELECT revision_index, revision, target_ref, body FROM candidate_finding_heads WHERE finding_id=?",
                    (finding_id,),
                ).fetchone()
                if head_row is not None:
                    head_idx, head_rev, head_target, head_body = head_row
                    if head_target != target_ref:
                        raise ValueError("conflicting candidate finding target scope")
                    if revision_index == head_idx:
                        if revision != head_rev:
                            raise ValueError("conflicting candidate revision ordering")
                        if stable_finding(finding) != stable_finding(
                            json.loads(head_body)
                        ):
                            raise ValueError("conflicting candidate finding head")
                    elif revision_index > head_idx:
                        db.execute(
                            "UPDATE candidate_finding_heads SET revision_index=?, revision=?, run_id=?, body=? WHERE finding_id=?",
                            (
                                revision_index,
                                revision,
                                run_id,
                                _canonical_bytes(finding).decode("utf-8"),
                                finding_id,
                            ),
                        )
                    # Stale out-of-order revision_index < head_idx preserves historical assessment
                    # without replacing the newer candidate_finding_heads row.
                else:
                    db.execute(
                        "INSERT INTO candidate_finding_heads(finding_id, revision_index, revision, target_ref, run_id, body) VALUES (?,?,?,?,?,?)",
                        (
                            finding_id,
                            revision_index,
                            revision,
                            target_ref,
                            run_id,
                            _canonical_bytes(finding).decode("utf-8"),
                        ),
                    )
            db.execute(
                "INSERT INTO candidate_assessments VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    assessment_key,
                    run_id,
                    target_ref,
                    plan_id,
                    revision,
                    revision_index,
                    evidence_ref,
                    finding_id,
                    record_digest,
                    encoded,
                ),
            )
        return outcome_body

    def get_run_assessment(self, run_id: str, target_ref: str) -> dict | None:
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            row = db.execute(
                "SELECT body FROM candidate_assessments WHERE run_id=? AND target_ref=? ORDER BY revision_index DESC LIMIT 1",
                (run_id, target_ref),
            ).fetchone()
        return json.loads(row[0]) if row else None


def evaluate_candidate_verification(
    value,
    *,
    expected: dict,
    resource_policy: ReviewResourcePolicy | dict,
    now: datetime | None = None,
    synthetic_only: bool = True,
    acquisition_key: bytes | None = None,
    require_acquisition_signature: bool = False,
    retest: dict | None = None,
    store: CandidateVerificationStore | None = None,
) -> dict:
    """Evaluate corroborated candidate ownership evidence against reviewed policy.

    Never promotes synthetic fixtures or unratified acquisitions into verified
    live findings (`verified_live_finding` stays False).
    """
    now_dt = (now or datetime.now(UTC)).astimezone(UTC)
    now_iso = now_dt.isoformat().replace("+00:00", "Z")
    policy = (
        resource_policy
        if isinstance(resource_policy, ReviewResourcePolicy)
        else ReviewResourcePolicy.model_validate(resource_policy)
    )
    if policy.resource_ref != expected.get("resource_ref"):
        raise ValueError("resource policy mismatch")
    if (
        policy.policy_ref is not None
        and expected.get("policy_ref") is not None
        and policy.policy_ref != expected.get("policy_ref")
    ):
        raise ValueError("resource policy mismatch")
    if (
        policy.policy_revision is not None
        and expected.get("policy_revision") is not None
        and str(policy.policy_revision) != str(expected.get("policy_revision"))
    ):
        raise ValueError("resource policy mismatch")

    raw_revision_index = expected.get("revision_index", 1)
    if type(raw_revision_index) is not int or raw_revision_index < 1:
        raise ValueError("invalid revision_index ordering")
    revision_index = raw_revision_index

    def unsupported_response(reason_code: str, source_val: str = "unknown") -> dict:
        prov: dict[str, object] = {
            "run_id": expected.get("run_id"),
            "target_ref": expected.get("target_ref"),
            "revision": expected.get("revision"),
            "plan_id": expected.get("plan_id"),
            "policy_ref": policy.policy_ref,
            "policy_revision": policy.policy_revision,
        }
        for key_name in (
            "context_digest",
            "operation_id",
            "policy_digest",
            "limits_digest",
            "authorization_digest",
        ):
            if expected.get(key_name) is not None:
                prov[key_name] = expected.get(key_name)
        return {
            "status": "unsupported",
            "outcome": "unsupported",
            "reason_code": reason_code,
            "source": source_val,
            "verified_live_finding": False,
            "evidence_grade": None,
            "finding": None,
            "retest": (
                {"outcome": "unsupported", "reason_code": reason_code}
                if retest is not None
                else None
            ),
            "provenance": prov,
            "redacted": True,
            "evaluated_at": now_iso,
        }

    if (
        not isinstance(value, dict)
        or not isinstance(value.get("record"), dict)
        or not isinstance(value.get("measurement"), dict)
    ):
        return unsupported_response("unsupported_envelope")
    if value.get("schema_version") not in (None, "1.1"):
        return unsupported_response(
            "unsupported_schema_version", str(value["record"].get("source", "unknown"))
        )
    if value["measurement"].get("schema_ref") != "ownership-corroborated.v1":
        return unsupported_response(
            "unsupported_schema", str(value["record"].get("source", "unknown"))
        )

    if retest is not None:
        if not bool(retest.get("same_scope", True)):
            return unsupported_response(
                "retest_scope_mismatch", str(value["record"].get("source", "unknown"))
            )
        prev_rev = retest.get("previous_revision")
        prev_idx = retest.get("previous_revision_index")
        prev_run = retest.get("previous_run_id")
        prev_updated = retest.get("previous_updated_at")
        reviewed_at = retest.get("reviewed_at")
        stored_head = (
            store.get_finding_head(str(retest.get("finding_id")))
            if store is not None and retest.get("finding_id")
            else None
        )
        if stored_head is not None and stored_head["target_ref"] != expected.get(
            "target_ref"
        ):
            return unsupported_response(
                "retest_scope_mismatch", str(value["record"].get("source", "unknown"))
            )
        if (
            expected.get("revision") == prev_rev
            or (prev_run is not None and expected.get("run_id") == prev_run)
            or (isinstance(prev_idx, int) and revision_index <= prev_idx)
            or (
                stored_head is not None
                and (
                    revision_index <= stored_head["revision_index"]
                    or expected.get("revision") == stored_head["revision"]
                    or expected.get("run_id") == stored_head["run_id"]
                )
            )
            or (
                isinstance(prev_updated, str)
                and isinstance(reviewed_at, str)
                and _parse_utc(reviewed_at, "reviewed_at")
                < _parse_utc(prev_updated, "previous_updated_at")
            )
        ):
            return unsupported_response(
                "stale_retest_review", str(value["record"].get("source", "unknown"))
            )

    validate_candidate_evidence(
        value,
        expected=expected,
        now=now_dt,
        synthetic_only=synthetic_only,
        acquisition_key=acquisition_key,
        require_acquisition_signature=require_acquisition_signature,
    )
    record = value["record"]
    measurement = value["measurement"]
    source_val = record["source"]

    evidence_grade: str | None = None
    finding: dict | None = None
    retest_result: dict | None = None

    if not measurement["authentication_valid"]:
        outcome, status, reason_code = (
            "inconclusive",
            "inconclusive",
            "authentication_failed",
        )
    elif (
        not measurement["positive_control_passed"]
        or not measurement["negative_control_passed"]
        or record["control_outcome"] == "fail"
        or (not synthetic_only and record["control_outcome"] != "pass")
    ):
        outcome, status, reason_code = "inconclusive", "inconclusive", "failed_control"
    elif (
        not measurement["observation_complete"]
        or measurement["observed_access"] is None
    ):
        outcome, status, reason_code = (
            "inconclusive",
            "inconclusive",
            "insufficient_evidence",
        )
    elif (
        measurement["readback_source_ref"] == measurement["primary_source_ref"]
        or measurement["readback_access"] is None
    ):
        outcome, status, reason_code, evidence_grade = (
            "inconclusive",
            "inconclusive",
            "missing_corroboration",
            "observed",
        )
    elif measurement["readback_access"] != measurement["observed_access"]:
        outcome, status, reason_code, evidence_grade = (
            "inconclusive",
            "inconclusive",
            "conflicting_observations",
            "observed",
        )
    else:
        evidence_grade = "corroborated"
        fid = (
            retest.get("finding_id")
            if isinstance(retest, dict) and retest.get("finding_id")
            else _sha256_hex(
                [
                    expected["target_ref"],
                    policy.invariant_ref,
                    policy.scope_ref,
                    policy.root_cause_ref,
                ]
            )
        )
        severity, rationale = CLASSIFICATION[policy.impact]
        if measurement["observed_access"] == policy.expected_access:
            outcome = "secure"
            if retest is not None:
                status = "resolved"
                reason_code = "fixed_for_this_revision"
                retest_result = {
                    "finding_id": fid,
                    "revision": expected["revision"],
                    "outcome": "fixed",
                    "reason_code": reason_code,
                    "evaluated_at": now_iso,
                }
                finding = {
                    "finding_id": fid,
                    "fingerprint": fid,
                    "target_ref": expected["target_ref"],
                    "revision": expected["revision"],
                    "invariant_ref": policy.invariant_ref,
                    "title": "Candidate ownership isolation resolved for tested revision",
                    "status": "resolved",
                    "severity": severity,
                    "verified_live_finding": False,
                    "source": source_val,
                    "evidence_refs": [record["evidence_ref"]],
                    "owner_ref": policy.owner_ref,
                    "business_impact": redact_bounded(
                        f"{rationale} Resolved for tested revision {expected['revision']} only."
                    ),
                    "suggested_fix": "Verify fix remains covered by CI regression gates.",
                    "updated_at": now_iso,
                }
            else:
                status = "not_observed"
                reason_code = (
                    "expected_behavior_exception"
                    if policy.expected_access
                    else "expected_isolation"
                )
        elif measurement["observed_access"]:
            outcome = "violation"
            reason_code = (
                "candidate_ownership_violation"
                if synthetic_only
                else "acquired_ownership_violation_review_required"
            )
            status = (
                "reopened"
                if retest is not None
                else (
                    "review_required"
                    if (severity == "high" or not synthetic_only)
                    else "candidate"
                )
            )
            if retest is not None:
                retest_result = {
                    "finding_id": fid,
                    "revision": expected["revision"],
                    "outcome": "still_present",
                    "reason_code": reason_code,
                    "evaluated_at": now_iso,
                }
            finding = {
                "finding_id": fid,
                "fingerprint": fid,
                "target_ref": expected["target_ref"],
                "revision": expected["revision"],
                "invariant_ref": policy.invariant_ref,
                "title": (
                    "Synthetic candidate ownership policy violation"
                    if synthetic_only
                    else "Reviewed acquisition ownership violation (pending human ratification)"
                ),
                "status": status,
                "severity": severity,
                "verified_live_finding": False,
                "source": source_val,
                "evidence_refs": [record["evidence_ref"]],
                "owner_ref": policy.owner_ref,
                "business_impact": redact_bounded(rationale),
                "suggested_fix": "Review server-side ownership enforcement and permitted sharing policy.",
                "updated_at": now_iso,
            }
        else:
            outcome, status, reason_code = (
                "inconclusive",
                "inconclusive",
                "unexpected_denial",
            )

    if outcome == "inconclusive" and retest is not None:
        retest_result = {
            "finding_id": retest.get("finding_id", "unknown"),
            "revision": expected["revision"],
            "outcome": "inconclusive",
            "reason_code": reason_code,
            "evaluated_at": now_iso,
        }

    acq_meta = (
        value.get("acquisition_meta")
        if isinstance(value.get("acquisition_meta"), dict)
        else {}
    )
    provenance: dict[str, object] = {
        "evidence_ref": record["evidence_ref"],
        "run_id": record["run_id"],
        "target_ref": record["target_ref"],
        "revision": record["revision"],
        "plan_id": record["plan_id"],
        "oracle_ref": record["oracle_ref"],
        "authorization_digest": measurement["authorization_digest"],
        "provenance_refs": list(record["provenance_refs"]),
        "audit_refs": list(record["audit_refs"]),
        "policy_ref": policy.policy_ref,
        "policy_revision": policy.policy_revision,
    }
    for key_name in (
        "context_digest",
        "operation_id",
        "policy_digest",
        "limits_digest",
    ):
        val = acq_meta.get(key_name, expected.get(key_name))
        if val is not None:
            provenance[key_name] = val

    result = {
        "status": status,
        "outcome": outcome,
        "reason_code": reason_code,
        "source": source_val,
        "verified_live_finding": False,
        "evidence_grade": evidence_grade,
        "finding": finding,
        "retest": retest_result,
        "proof_explanation": {
            "summary": redact_bounded(record["result_summary"]),
            "controls_and_corroboration": {
                "positive_control_passed": measurement["positive_control_passed"],
                "negative_control_passed": measurement["negative_control_passed"],
                "authentication_valid": measurement["authentication_valid"],
                "observation_complete": measurement["observation_complete"],
                "primary_source_ref": measurement["primary_source_ref"],
                "readback_source_ref": measurement["readback_source_ref"],
            },
            "reviewed_relationship": policy.relationship,
            "supplemental_kbis": synthetic_kbis(policy.impact),
        },
        "provenance": provenance,
        "redacted": True,
        "evaluated_at": now_iso,
    }
    if store is not None:
        assess_key = f"{record['run_id']}:{record['target_ref']}:{record['plan_id']}"
        record_digest = _sha256_hex({"record": record, "measurement": measurement})
        return store.record_assessment(
            assessment_key=assess_key,
            run_id=record["run_id"],
            target_ref=record["target_ref"],
            plan_id=record["plan_id"],
            revision=record["revision"],
            revision_index=revision_index,
            evidence_ref=record["evidence_ref"],
            record_digest=record_digest,
            outcome_body=result,
            finding=result.get("finding"),
        )
    return result
