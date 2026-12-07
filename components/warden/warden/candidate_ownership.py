"""Offline synthetic corroboration producer; no HTTP-status inference."""

import hashlib
import hmac

from contracts.review_v11 import canonical


def produce_synthetic_ownership(*, binding, captures, source_keys, now):
    """Verify two separately keyed synthetic structured capture sources.

    The fixture controller supplies controls and resource access from its own
    state. This adapter cannot turn ordinary HTTP responses into proof.
    """
    if len(captures) != 2:
        raise ValueError("two independent captures required")
    rows = []
    for capture in captures:
        if set(capture) != {"data", "signature"}:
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
        if set(data) != required:
            raise ValueError("unsupported capture schema")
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
        rows.append(data)
    if (
        rows[0]["source_ref"] == rows[1]["source_ref"]
        or source_keys[rows[0]["source_ref"]] == source_keys[rows[1]["source_ref"]]
    ):
        raise ValueError("independent sources required")
    measurement = {
        "schema_ref": "ownership-corroborated.v1",
        **{
            name: binding[name]
            for name in ("resource_ref", "identity_ref", "snapshot_ref", "authorization_digest")
        },
        "positive_control_passed": all(row["positive_control"] for row in rows),
        "negative_control_passed": all(row["negative_control"] for row in rows),
        "authentication_valid": all(row["authentication_valid"] for row in rows),
        "observation_complete": True,
        "primary_source_ref": rows[0]["source_ref"],
        "primary_observed_at": rows[0]["observed_at"],
        "observed_access": rows[0]["access"],
        "readback_source_ref": rows[1]["source_ref"],
        "readback_observed_at": rows[1]["observed_at"],
        "readback_access": rows[1]["access"],
    }
    return {
        "record": {
            **{
                name: binding[name]
                for name in ("run_id", "target_ref", "revision", "plan_id", "oracle_ref")
            },
            "evidence_ref": "ev-" + hashlib.sha256(canonical(measurement)).hexdigest(),
            "observed_at": now,
            "control_outcome": "unknown",
            "result_summary": "Signed synthetic structured capture pair",
            "provenance_refs": [row["source_ref"] for row in rows],
            "audit_refs": [binding["audit_ref"]],
            "artifact_digest": hashlib.sha256(canonical(measurement)).hexdigest(),
            "source": "test_fixture",
        },
        "measurement": measurement,
    }
