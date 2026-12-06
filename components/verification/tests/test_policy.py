import json
from pathlib import Path

import pytest
from policy_support import review_for
from pydantic import ValidationError
from test_verification import input_for, plan

from verification.contracts import TestPlan
from verification.policy import FixtureReview


def test_catalogue_coverage():
    cat = json.loads(
        (Path(__file__).parents[1] / "policies/catalogue.json").read_text()
    )
    assert len({c["id"] for c in cat["properties"]}) == 16
    assert len({c["family"] for c in cat["properties"]}) == 6
    assert [
        c["id"] for c in cat["properties"] if c["status"] == "fixture_supported"
    ] == ["BI-01"]


def test_review_rejects_ambiguous_or_unreviewed_shape():
    inp = input_for()
    review = review_for(inp)
    for invalid in (
        {"resources": review.resources * 2},
        {"role": "unknown"},
        {"reviewer_ref": review.identity_ref},
        {"expires_at": review.reviewed_at},
    ):
        with pytest.raises(ValidationError):
            review_for(inp, **invalid)


@pytest.mark.parametrize(
    ("identity", "relationship", "expected"),
    [
        ("synthetic-identity", "private", False),
        ("synthetic-shared", "shared", True),
        ("synthetic-delegated", "delegated", True),
    ],
)
def test_fixture_access_policy_depends_on_the_reviewed_actor(
    identity, relationship, expected
):
    review = review_for(input_for(), identity_ref=identity)
    resource = review.resources[0]
    assert resource.relationship == relationship
    assert resource.expected_access is expected
    assert review.source == "test_fixture"
    assert FixtureReview.model_validate_json(review.model_dump_json()) == review


def test_fixture_review_blocks_live_source_paid_processing_and_ambiguous_identity():
    inp = input_for()
    review = review_for(inp)
    for changes in (
        {"source": "actual_lab"},
        {"policy_ref": "unknown-policy"},
        {"decision": "pending"},
        {"snapshot_digest": "x"},
        {"revision_index": 0},
        {"reviewer_ref": review.identity_ref},
        {"limits": {**inp.limits.model_dump(), "max_cost_minor": 1}},
        {"limits": {**inp.limits.model_dump(), "max_model_calls": 1}},
    ):
        with pytest.raises(ValidationError):
            review_for(inp, **changes)


def test_named_root_cause_and_retest_authorization_are_local_review_data():
    inp = input_for()
    original = review_for(inp)
    alternate = review_for(inp, identity_ref="synthetic-secondary-identity")
    retest = review_for(
        inp,
        revision="renamed-revision",
        revision_index=2,
        retest_finding_id="fixture-finding",
    )
    assert original.resources[0].scope_ref == alternate.resources[0].scope_ref
    assert original.resources[0].root_cause_ref != alternate.resources[0].root_cause_ref
    assert original.retest_finding_id is None
    assert retest.retest_finding_id == "fixture-finding"
    assert original.revision_index < retest.revision_index
    with pytest.raises(ValidationError):
        original.resources[0].scope_ref = "tampered"
    with pytest.raises(TypeError):
        original.resources[0] = alternate.resources[0]


def test_plan_wire_is_strict():
    inp = input_for()
    p = plan(inp)[0]["plans"][0]
    for changes in (
        {"plan_id": "https://untrusted.invalid"},
        {"schema_version": None},
        {"expires_at": "2030-01-01"},
        {"unknown": "field"},
    ):
        with pytest.raises(ValidationError):
            TestPlan.model_validate({**p, **changes})
    with pytest.raises(ValidationError):
        TestPlan.model_validate({k: v for k, v in p.items() if k != "schema_version"})
