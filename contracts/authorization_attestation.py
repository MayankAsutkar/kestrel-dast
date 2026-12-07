"""Read-only verification of pinned Warden decision provenance."""

import hashlib
import hmac
from datetime import datetime

from .review_v11 import canonical


def verify(value, *, key, context, operation_id, now):
    if (
        not isinstance(value, dict)
        or set(value) != {"payload", "signature"}
        or not isinstance(value["signature"], str)
        or not isinstance(key, bytes)
        or len(key) < 32
    ):
        raise ValueError("missing or invalid attestation")
    payload = value["payload"]
    if not isinstance(payload, dict) or set(payload) != {
        "schema_version",
        "operation_id",
        "context_digest",
        "run_id",
        "target_ref",
        "revision",
        "identity_ref",
        "policy_digest",
        "limits_digest",
        "decision",
        "issued_at",
        "expires_at",
    }:
        raise ValueError("invalid attestation payload")
    if not hmac.compare_digest(
        hmac.new(key, canonical(payload), hashlib.sha256).hexdigest(),
        value["signature"],
    ):
        raise ValueError("untrusted attestation")
    expected = {
        "schema_version": "1.1",
        "operation_id": operation_id,
        "context_digest": context.binding_digest,
        "run_id": context.run_id,
        "target_ref": context.target_ref,
        "revision": context.revision,
        "identity_ref": context.identity_ref,
        "policy_digest": context.policy_digest,
        "limits_digest": context.limits_digest,
    }
    if any(
        payload[name] != expected_value for name, expected_value in expected.items()
    ):
        raise ValueError("attestation context mismatch")
    issued, expires = (
        datetime.fromisoformat(payload["issued_at"]),
        datetime.fromisoformat(payload["expires_at"]),
    )
    if (
        issued.tzinfo is None
        or expires.tzinfo is None
        or not issued <= now < expires <= datetime.fromisoformat(context.expires_at)
    ):
        raise ValueError("stale attestation")
    decision = payload["decision"]
    if (
        not isinstance(decision, dict)
        or type(decision.get("allowed")) is not bool
        or decision.get("status")
        not in {"allowed", "denied", "awaiting_approval", "halted", "expired"}
        or decision["allowed"] != (decision["status"] == "allowed")
    ):
        raise ValueError("invalid decision")
    return decision
