"""Offline candidate shapes only; never used as a production proof validator."""

import hashlib
import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError
from verification.contracts import VerifyInput
from warden.capabilities import Capability
from warden.evidence import measure
from warden.gateway import GatewayResult

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2]
        / "contracts/v1_1_option_b.candidate.schema.json"
    ).read_text()
)


def validator(fragment):
    schema = {
        "$schema": SCHEMA["$schema"],
        "$defs": SCHEMA["$defs"],
        "$ref": f"#/$defs/{fragment}",
    }
    return jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    )


def test_optional_authorization_digest_shape_and_strictness():
    v = validator("verify_extension")
    assert v.is_valid({})
    assert v.is_valid({"authorization_digest": "a" * 64})
    assert not v.is_valid({"authorization_digest": "bad"})
    assert not v.is_valid({"authorization_digest": "a" * 64, "approved": True})


def test_observation_cannot_be_decoded_as_ownership_measurement():
    v = validator("ownership_measurement")
    cap = Capability(
        capability_ref="cap.read",
        kind="probe",
        origin_ref="origin-1",
        method="GET",
        route_template="/items",
        effect_class="read_only",
        risk="low",
        requires_approval=False,
        evidence_schema_id="http-observation.v1",
        evidence_fields=["id"],
    )
    observation = measure(
        cap, GatewayResult(200, "application/json", b'{"id":"x"}', False, False, None)
    )
    assert observation["schema_ref"] == "http-observation.v1"
    assert not v.is_valid(observation)
    item = {
        "schema_ref": "ownership-corroborated.v1",
        "resource_ref": "resource-1",
        "identity_ref": "identity-1",
        "snapshot_ref": "snapshot-1",
        "authorization_digest": "b" * 64,
        "positive_control_passed": True,
        "negative_control_passed": True,
        "authentication_valid": True,
        "observation_complete": True,
        "primary_source_ref": "source-1",
        "primary_observed_at": "2026-01-01T00:00:00Z",
        "observed_access": False,
        "readback_source_ref": "source-2",
        "readback_observed_at": "2026-01-01T00:00:01Z",
        "readback_access": False,
    }
    assert v.is_valid(item)
    del item["negative_control_passed"]
    assert not v.is_valid(item)


def test_candidate_schema_is_valid():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_candidate_manifest_tracks_schema_and_does_not_claim_ratification():
    manifest = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "contracts/v1_1_option_b.manifest.json"
        ).read_text()
    )
    content = json.dumps(
        SCHEMA, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()
    assert manifest["schema_sha256"] == hashlib.sha256(content).hexdigest()
    assert manifest["status"] == "REVIEW_CANDIDATE"
    assert manifest["ratified"] is False and manifest["active"] is False


def test_v1_consumer_requires_negotiation_for_option_b():
    plan = {
        "schema_version": "1.0",
        "plan_id": "plan-1",
        "target_ref": "target-1",
        "snapshot_ref": "snap-1",
        "policy_ref": "policy-1",
        "invariant_ref": "inv-1",
        "capability_ref": "cap-1",
        "fixture_ref": "fixture-1",
        "oracle_ref": "oracle-1",
        "limits_ref": "limits-1",
        "expires_at": "2099-01-01T00:00:00Z",
        "evidence_requirements_ref": "fixture-ownership-schema-v2",
    }
    payload = {
        "run_id": "run-1",
        "test_plan": plan,
        "revision": "rev-1",
        "evidence_refs": [],
    }
    assert VerifyInput.model_validate(payload).test_plan.plan_id == "plan-1"
    v11 = validator("verify_input_v11")
    assert v11.is_valid(payload)
    assert v11.is_valid({**payload, "authorization_digest": "a" * 64})
    assert not v11.is_valid({**payload, "authorization_digest": "invalid"})
    assert not v11.is_valid({**payload, "test_plan": {**plan, "plan_id": "@invalid"}})
    assert not v11.is_valid({**payload, "test_plan": {**plan, "unreviewed": True}})
    with pytest.raises(ValidationError):
        VerifyInput.model_validate({**payload, "authorization_digest": "a" * 64})
