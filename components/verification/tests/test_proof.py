"""The v2 fixture schema carries observations. Expectations come from the review."""

from datetime import timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st
from policy_support import review_for
from pydantic import ValidationError
from test_verification import fixture, input_for, inputs, measurement, plan

from verification.contracts import PlanInput, parse_utc
from verification.core import OwnershipMeasurement, ownership_oracle, verify
from verification.planning import plan as make_plan


@pytest.mark.parametrize("identity", ["synthetic-shared", "synthetic-delegated"])
def test_legitimate_exception_comes_from_review(identity):
    raw = input_for().model_dump()
    raw["target_profile"]["identity_refs"] = [identity]
    request = PlanInput.model_validate(raw)
    review = review_for(request, identity_ref=identity)
    binding = make_plan(request, review)[1][0]
    item = fixture(binding, measurement(binding))
    result = verify(inputs(binding, item), binding, [item])
    assert (result.outcome, result.grade) == ("secure", "corroborated")
    denied = fixture(binding, measurement(binding, observed_access=False))
    assert verify(inputs(binding, denied), binding, [denied]).outcome == "inconclusive"


@pytest.mark.parametrize(
    "values",
    [
        {"expected_access": True},
        {"legitimate_exception": True},
        {"independently_corroborated": True},
        {"schema_ref": "fixture-ownership-schema-v1"},
        {"positive_control_passed": "true"},
        {"plan_digest": "truncated"},
    ],
)
def test_unreviewed_measurements_do_not_parse(values):
    binding = plan(input_for())[1][0]
    with pytest.raises(ValidationError):
        OwnershipMeasurement.model_validate(
            {**measurement(binding).model_dump(), **values}
        )


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"identity_ref": "different-actor"}, "provenance_mismatch"),
        ({"snapshot_ref": "different-snapshot"}, "provenance_mismatch"),
        ({"resource_ref": "different-resource"}, "provenance_mismatch"),
        ({"plan_digest": "0" * 64}, "provenance_mismatch"),
        ({"primary_observed_at": "2000-01-01T00:00:00Z"}, "stale_or_future_evidence"),
        ({"readback_observed_at": "2100-01-01T00:00:00Z"}, "stale_or_future_evidence"),
        ({"readback_source_ref": "fixture-primary"}, "missing_corroboration"),
        ({"readback_access": False}, "conflicting_observations"),
    ],
)
def test_measurement_is_bound_and_corroborated(fields, reason):
    binding = plan(input_for())[1][0]
    item = fixture(binding, measurement(binding, **fields))
    verdict = verify(inputs(binding, item), binding, [item])
    assert (verdict.outcome, verdict.reason) == ("inconclusive", reason)


@pytest.mark.parametrize(
    "refs", [[], ["fixture-primary"], ["fixture-primary", "fixture-primary"]]
)
def test_record_must_account_for_both_measurement_sources(refs):
    binding = plan(input_for())[1][0]
    item = fixture(binding, measurement(binding), provenance_refs=refs)
    assert (
        verify(inputs(binding, item), binding, [item]).reason
        == "invalid_fixture_provenance"
    )


def test_duplicate_missing_conflicting_or_unrequested_record_cannot_strengthen_proof():
    binding = plan(input_for())[1][0]
    item = fixture(binding, measurement(binding))
    request = inputs(binding, item)
    negative = fixture(
        binding, measurement(binding, observed_access=False), evidence_ref="other"
    )
    assert verify(request, binding, [item, item]).reason == "duplicate_evidence"
    assert (
        verify(request, binding, [item, negative]).reason
        == "evidence_reference_mismatch"
    )
    assert verify(request, binding, []).reason == "insufficient_evidence"
    both = request.model_copy(
        update={"evidence_refs": [item.record.evidence_ref, "other"]}
    )
    assert verify(both, binding, [item, negative]).reason == "conflicting_evidence"
    assert verify(both, binding, [negative, item]) == verify(
        both, binding, [item, negative]
    )
    duplicated = request.model_copy(update={"evidence_refs": request.evidence_refs * 2})
    assert verify(duplicated, binding, [item]).reason == "duplicate_evidence"


def test_window_requires_both_observations_before_the_evidence_record():
    binding = plan(input_for())[1][0]
    issued = parse_utc(binding.created_at)
    later = issued + timedelta(seconds=2)
    m = measurement(binding, readback_observed_at=later.isoformat())
    item = fixture(binding, m, observed_at=issued.isoformat())
    result = verify(inputs(binding, item), binding, [item], now=later)
    assert result.reason == "stale_or_future_evidence"


@given(
    primary=st.one_of(st.none(), st.booleans()),
    readback=st.one_of(st.none(), st.booleans()),
    positive=st.booleans(),
    negative=st.booleans(),
    auth=st.booleans(),
    complete=st.booleans(),
)
def test_conclusive_private_verdict_requires_matching_observations_and_valid_controls(
    primary,
    readback,
    positive,
    negative,
    auth,
    complete,
):
    binding = plan(input_for())[1][0]
    m = measurement(
        binding,
        observed_access=primary,
        readback_access=readback,
        positive_control_passed=positive,
        negative_control_passed=negative,
        authentication_valid=auth,
        observation_complete=complete,
    )
    verdict = ownership_oracle(m, binding.resource)
    if (
        positive
        and negative
        and auth
        and complete
        and primary is not None
        and primary == readback
    ):
        assert verdict.outcome == ("violation" if primary else "secure")
        assert verdict.grade == "corroborated"
    else:
        assert verdict.outcome == "inconclusive"
