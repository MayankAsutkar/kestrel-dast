"""Offline synthetic and non-dispatching reviewed corroboration producers."""

import hashlib
import hmac
import re
from datetime import UTC, datetime, timedelta

from contracts.review_v11 import ReviewedRunContext, canonical

_SECRET_RE = re.compile(
    r"(?i)(?:\bBearer\s+[A-Za-z0-9._~+/=-]{4,}|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b|\b(?:api[_-]?key|token|secret|password|authorization)\s*[:=]\s*['\"]?[^\s'\",;]+)"
)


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


def _require_clean_text(value: str, label: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in value)
    ):
        raise ValueError(f"invalid {label}")
    if _SECRET_RE.search(value):
        raise ValueError(f"unredacted secret in {label}")
    return value


def _build_corroborated_ownership(
    *,
    binding,
    captures,
    source_keys,
    now,
    source: str,
    result_summary: str,
):
    if len(captures) != 2:
        raise ValueError("two independent captures required")
    now_dt = _parse_utc(now, "now")
    issued_dt = _parse_utc(binding.get("issued_at"), "issued_at")
    expires_dt = _parse_utc(binding.get("expires_at"), "expires_at")
    if issued_dt > now_dt:
        raise ValueError("capture issued in the future")
    if now_dt >= expires_dt:
        raise ValueError("binding expired")
    if not binding.get("revision") or binding["revision"] == "unknown":
        raise ValueError("unreviewed revision")
    _require_clean_text(binding["audit_ref"], "audit_ref")
    _require_clean_text(binding["revision"], "revision")
    _require_clean_text(result_summary, "result_summary")
    rows = []
    for capture in captures:
        if not isinstance(capture, dict) or set(capture) != {"data", "signature"}:
            raise ValueError("invalid capture")
        data = capture["data"]
        required = {
            "source_ref",
            "run_id",
            "target_ref",
            "revision",
            "plan_id",
            "identity_ref",
            "resource_ref",
            "snapshot_ref",
            "authorization_digest",
            "observed_at",
            "access",
            "positive_control",
            "negative_control",
            "authentication_valid",
        }
        if not isinstance(data, dict) or set(data) != required:
            raise ValueError("unsupported capture schema")
        _require_clean_text(data["source_ref"], "source_ref")
        key = source_keys.get(data["source_ref"])
        if (
            not isinstance(key, bytes)
            or len(key) < 32
            or not hmac.compare_digest(
                hmac.new(key, canonical(data), hashlib.sha256).hexdigest(), capture["signature"]
            )
        ):
            raise ValueError("untrusted capture")
        for name in required - {
            "source_ref",
            "observed_at",
            "access",
            "positive_control",
            "negative_control",
            "authentication_valid",
        }:
            if data[name] != binding[name]:
                raise ValueError("capture binding mismatch")
        if any(
            type(data[name]) is not bool
            for name in ("access", "positive_control", "negative_control", "authentication_valid")
        ):
            raise ValueError("invalid control")
        obs_dt = _parse_utc(data["observed_at"], "capture observed_at")
        if not issued_dt <= obs_dt <= now_dt:
            raise ValueError("stale or future capture observation")
        rows.append(data)
    if (
        rows[0]["source_ref"] == rows[1]["source_ref"]
        or source_keys[rows[0]["source_ref"]] == source_keys[rows[1]["source_ref"]]
    ):
        raise ValueError("independent sources required")
    pos_ok = all(row["positive_control"] for row in rows)
    neg_ok = all(row["negative_control"] for row in rows)
    auth_ok = all(row["authentication_valid"] for row in rows)
    measurement = {
        "schema_ref": "ownership-corroborated.v1",
        **{
            name: binding[name]
            for name in ("resource_ref", "identity_ref", "snapshot_ref", "authorization_digest")
        },
        "positive_control_passed": pos_ok,
        "negative_control_passed": neg_ok,
        "authentication_valid": auth_ok,
        "observation_complete": True,
        "primary_source_ref": rows[0]["source_ref"],
        "primary_observed_at": rows[0]["observed_at"],
        "observed_access": rows[0]["access"],
        "readback_source_ref": rows[1]["source_ref"],
        "readback_observed_at": rows[1]["observed_at"],
        "readback_access": rows[1]["access"],
    }
    record = {
        **{
            name: binding[name]
            for name in ("run_id", "target_ref", "revision", "plan_id", "oracle_ref")
        },
        "evidence_ref": "ev-" + hashlib.sha256(canonical(measurement)).hexdigest(),
        "observed_at": now,
        "control_outcome": "pass" if (pos_ok and neg_ok and auth_ok) else "fail",
        "result_summary": result_summary,
        "provenance_refs": [row["source_ref"] for row in rows],
        "audit_refs": [binding["audit_ref"]],
        "artifact_digest": hashlib.sha256(canonical(measurement)).hexdigest(),
        "source": source,
    }
    return {"record": record, "measurement": measurement}


def produce_synthetic_ownership(*, binding, captures, source_keys, now):
    """Verify two separately keyed synthetic structured capture sources.

    The fixture controller supplies controls and resource access from its own
    state. This adapter cannot turn ordinary HTTP responses into proof.
    """
    return _build_corroborated_ownership(
        binding=binding,
        captures=captures,
        source_keys=source_keys,
        now=now,
        source="test_fixture",
        result_summary="Signed synthetic structured capture pair",
    )


def produce_reviewed_acquisition(
    *,
    context,
    binding,
    decision_attestation,
    attestation_key,
    operation_id,
    captures,
    source_keys,
    acquisition_key,
    source,
    now,
    live_execution_enabled=False,
):
    """Build a Warden-signed reviewed acquisition envelope without live dispatch.

    Live target dispatch remains blocked while unratified (`live_execution_enabled=False`).
    """
    if live_execution_enabled:
        raise PermissionError("live acquisition execution is unratified and disabled")
    if source not in {"actual_lab", "approved_staging"}:
        raise ValueError("reviewed acquisition requires actual_lab or approved_staging source")
    if not isinstance(acquisition_key, bytes) or len(acquisition_key) < 32:
        raise ValueError("acquisition signing key required")
    reviewed_ctx = (
        context
        if isinstance(context, ReviewedRunContext)
        else ReviewedRunContext.model_validate(context)
    )
    if reviewed_ctx.revision == "unknown":
        raise ValueError("unreviewed context revision")
    now_dt = _parse_utc(now, "now")
    ctx_exp = _parse_utc(reviewed_ctx.expires_at, "context expires_at")
    if now_dt >= ctx_exp:
        raise ValueError("reviewed context expired")
    _require_clean_text(operation_id, "operation_id")
    if (
        binding.get("run_id") != reviewed_ctx.run_id
        or binding.get("target_ref") != reviewed_ctx.target_ref
        or binding.get("revision") != reviewed_ctx.revision
        or binding.get("identity_ref") != reviewed_ctx.identity_ref
    ):
        raise ValueError("reviewed context binding mismatch")
    for ctx_field, bind_key in (
        ("binding_digest", "context_digest"),
        ("policy_digest", "policy_digest"),
        ("limits_digest", "limits_digest"),
        ("policy_ref", "policy_ref"),
        ("limits_ref", "limits_ref"),
        ("policy_revision", "policy_revision"),
        ("limits_revision", "limits_revision"),
    ):
        if (
            bind_key in binding
            and binding[bind_key] is not None
            and binding[bind_key] != getattr(reviewed_ctx, ctx_field)
        ):
            raise ValueError("reviewed context binding mismatch")

    from contracts.authorization_attestation import verify as verify_decision_attestation

    decision = verify_decision_attestation(
        decision_attestation,
        key=attestation_key,
        context=reviewed_ctx,
        operation_id=operation_id,
        now=now_dt,
    )
    if (
        decision.get("allowed") is not True
        or decision.get("plan_id") != binding.get("plan_id")
        or decision.get("plan_digest") != binding.get("authorization_digest")
    ):
        raise ValueError("decision authorization mismatch")

    evidence = _build_corroborated_ownership(
        binding=binding,
        captures=captures,
        source_keys=source_keys,
        now=now,
        source=source,
        result_summary=f"Signed {source} corroborated capture pair",
    )
    acquisition_meta = {
        "producer": "warden",
        "schema_version": "1.1",
        "source": source,
        "context_digest": reviewed_ctx.binding_digest,
        "operation_id": operation_id,
        "authorization_digest": binding["authorization_digest"],
        "policy_digest": reviewed_ctx.policy_digest,
        "limits_digest": reviewed_ctx.limits_digest,
    }
    envelope_body = {
        "record": evidence["record"],
        "measurement": evidence["measurement"],
        "acquisition_meta": acquisition_meta,
    }
    signature = hmac.new(acquisition_key, canonical(envelope_body), hashlib.sha256).hexdigest()
    return {**envelope_body, "signature": signature}
