"""Candidate decision provenance. Signing never changes decision.allowed."""

import hashlib
import hmac
from datetime import datetime

from contracts.review_v11 import canonical

from .policy import plan_binding


def attest_decision(
    *, policy, context, plan, decision, operation_id, identity_ref, key, issued_at, expires_at
):
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("pinned Warden signing key required")
    if (
        context.identity_ref != identity_ref
        or context.target_ref != plan.target_ref
        or context.policy_ref != policy.bundle.policy_ref
        or context.policy_digest != policy.digest
        or context.limits_digest != policy.limits_digest(context.limits_ref)
    ):
        raise ValueError("reviewed context mismatch")
    # Warden recomputes its existing authorization digest, never a third domain.
    _, expected = plan_binding(policy, context.run_id, identity_ref, plan)
    if decision["plan_id"] != plan.plan_id or decision["plan_digest"] != expected:
        raise ValueError("decision binding mismatch")
    if datetime.fromisoformat(issued_at) >= datetime.fromisoformat(
        expires_at
    ) or datetime.fromisoformat(expires_at) > datetime.fromisoformat(context.expires_at):
        raise ValueError("invalid attestation expiry")
    payload = {
        "schema_version": "1.1",
        "operation_id": operation_id,
        "context_digest": context.binding_digest,
        "run_id": context.run_id,
        "target_ref": context.target_ref,
        "revision": context.revision,
        "identity_ref": identity_ref,
        "policy_digest": policy.digest,
        "limits_digest": context.limits_digest,
        "decision": decision,
        "issued_at": issued_at,
        "expires_at": expires_at,
    }
    return {
        "payload": payload,
        "signature": hmac.new(key, canonical(payload), hashlib.sha256).hexdigest(),
    }


def verify_attestation(value, *, key, expected_context, operation_id, now):
    if set(value) != {"payload", "signature"}:
        raise ValueError("missing attestation")
    payload = value["payload"]
    if not hmac.compare_digest(
        hmac.new(key, canonical(payload), hashlib.sha256).hexdigest(), value["signature"]
    ):
        raise ValueError("untrusted attestation")
    if (
        payload["operation_id"] != operation_id
        or payload["context_digest"] != expected_context.binding_digest
        or payload["run_id"] != expected_context.run_id
        or payload["revision"] != expected_context.revision
    ):
        raise ValueError("attestation binding mismatch")
    if (
        not datetime.fromisoformat(payload["issued_at"])
        <= now
        < datetime.fromisoformat(payload["expires_at"])
    ):
        raise ValueError("stale attestation")
    return payload["decision"]


def attest_service_decision(
    service, principal, request, *, context, operation_id, key, issued_at, expires_at
):
    """Obtain the decision from actual Warden policy evaluation, never a caller."""
    if request.run_id != context.run_id or request.identity_ref != context.identity_ref:
        raise ValueError("authorization request context mismatch")
    decision = service.authorize(principal, request)
    return attest_decision(
        policy=service._policy(),
        context=context,
        plan=request.test_plan,
        decision=decision,
        operation_id=operation_id,
        identity_ref=request.identity_ref,
        key=key,
        issued_at=issued_at,
        expires_at=expires_at,
    )
