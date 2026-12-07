"""Inactive reviewed-observation producer for offline D02/D05 compatibility.

The production V1 observe/evidence endpoints do not call this adapter. A
reviewed run context must be provisioned through a future trusted channel;
the target's x-app-revision header is deliberately ignored.
"""

from __future__ import annotations

from datetime import UTC, datetime

from contracts.review_v11 import ReviewedObservation, ReviewedRunContext

from .contracts import canonical_json, sha256_hex
from .policy import Policy


def produce_reviewed_observation(
    policy: Policy,
    context: ReviewedRunContext,
    item: dict,
    evidence: dict,
) -> ReviewedObservation:
    """Bind an actual Warden observation to independently supplied run context.

    This produces inventory metadata only, never ownership proof or authority.
    The caller remains responsible for authenticating the context's source.
    """
    if datetime.fromisoformat(context.expires_at) <= datetime.now(UTC):
        raise ValueError("reviewed context expired")
    if (
        policy.bundle.policy_ref != context.policy_ref
        or policy.bundle.revision != context.policy_revision
        or policy.digest != context.policy_digest
        or policy.bundle.target_ref != context.target_ref
    ):
        raise ValueError("policy binding mismatch")
    limits = policy.limits.get(context.limits_ref)
    capability = policy.capabilities.get(context.observation_capability_ref)
    if (
        limits is None
        or limits.revision != context.limits_revision
        or policy.limits_digest(context.limits_ref) != context.limits_digest
        or capability is None
        or policy.capability_digest(context.observation_capability_ref) != context.capability_digest
        or capability.kind != "observe"
        or capability.effect_class != "read_only"
    ):
        raise ValueError("limits or capability binding mismatch")
    expected_item = {
        "observation_id",
        "target_ref",
        "run_id",
        "identity_ref",
        "endpoint_ref",
        "method",
        "route_template",
        "field_names",
        "source",
        "observed_at",
        "evidence_ref",
        "confidence",
    }
    if not isinstance(item, dict) or set(item) != expected_item:
        raise ValueError("invalid Warden observation")
    if item["source"] != "traffic" or item["confidence"] is not None:
        raise ValueError("unreviewed observation assertion")
    if (
        item["target_ref"] != context.target_ref
        or item["run_id"] != context.run_id
        or item["identity_ref"] != context.identity_ref
        or item["method"] != capability.method
        or not any(
            route.endpoint_ref == item["endpoint_ref"]
            and route.route_template == item["route_template"]
            for route in capability.observation_routes
        )
    ):
        raise ValueError("observation scope mismatch")
    if not isinstance(evidence, dict) or set(evidence) != {"record", "measurement"}:
        raise ValueError("invalid evidence envelope")
    record, measurement = evidence["record"], evidence["measurement"]
    if not isinstance(record, dict) or not isinstance(measurement, dict):
        raise ValueError("invalid evidence body")
    if (
        record.get("evidence_ref") != item["evidence_ref"]
        or record.get("run_id") != context.run_id
        or record.get("target_ref") != context.target_ref
        or record.get("observed_at") != item["observed_at"]
        or record.get("source") not in {"actual_lab", "approved_staging", "test_fixture"}
        or measurement.get("schema_ref") != "http-observation.v1"
        or measurement.get("allowlisted_fields_present") != item["field_names"]
        or record.get("artifact_digest") != sha256_hex(canonical_json(measurement))
        or not isinstance(record.get("audit_refs"), list)
        or not record["audit_refs"]
    ):
        raise ValueError("evidence provenance mismatch")
    if len(set(record["audit_refs"])) != len(record["audit_refs"]):
        raise ValueError("duplicate audit reference")
    observed = datetime.fromisoformat(record["observed_at"])
    if (
        observed.tzinfo is None
        or observed > datetime.now(UTC)
        or observed >= datetime.fromisoformat(context.expires_at)
    ):
        raise ValueError("invalid observation time")
    # record.revision is intentionally not compared or copied: it is a target
    # response header, not the reviewed run revision.
    return ReviewedObservation(
        schema_ref="reviewed-observation.v1",
        observation_id=item["observation_id"],
        run_id=context.run_id,
        target_ref=context.target_ref,
        revision=context.revision,
        context_digest=context.binding_digest,
        identity_ref=context.identity_ref,
        policy_ref=context.policy_ref,
        policy_revision=context.policy_revision,
        limits_ref=context.limits_ref,
        observation_capability_ref=context.observation_capability_ref,
        endpoint_ref=item["endpoint_ref"],
        method=item["method"],
        route_template=item["route_template"],
        field_names=item["field_names"],
        observed_at=item["observed_at"],
        evidence_ref=item["evidence_ref"],
        audit_refs=record["audit_refs"],
        source=(
            "synthetic_fixture" if record["source"] == "test_fixture" else "warden_http_observation"
        ),
    )
