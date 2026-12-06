import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from test_verification import input_for, plan

from verification.contracts import PlanInput, TestPlan


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": "2.0"},
        {"expires_at": "2025-01-01"},
        {"target_ref": "https://fixture.invalid"},
        {"limits_ref": "a b"},
        {"fixture_ref": ""},
        {"operation": "extra"},
    ],
)
def test_plan_rejects_invalid_wire_data(change):
    body = plan(input_for())[0]["plans"][0]
    with pytest.raises(ValidationError):
        TestPlan.model_validate({**body, **change})


def test_plan_requires_explicit_version():
    body = plan(input_for())[0]["plans"][0]
    del body["schema_version"]
    with pytest.raises(ValidationError):
        TestPlan.model_validate(body)


@given(st.sampled_from(["1", True, 1.5, -1]))
def test_limits_require_nonnegative_integers(value):
    body = input_for().model_dump()
    body["limits"]["max_requests"] = value
    with pytest.raises(ValidationError):
        PlanInput.model_validate(body)
