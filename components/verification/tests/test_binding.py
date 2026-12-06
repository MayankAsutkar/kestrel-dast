from datetime import timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st
from policy_support import review_for
from pydantic import ValidationError
from test_verification import input_for

from verification.contracts import PlanInput, parse_utc
from verification.planning import Binding, digest, plan
from verification.policy import CAPABILITY


def with_graph(inp, **changes):
    data = inp.model_dump()
    data["graph_snapshot"].update(changes)
    return PlanInput.model_validate(data)


def single(inp, review):
    response, bindings = plan(inp, review)
    assert len(bindings) == 1, response
    assert response["plans"] == [bindings[0].plan.model_dump()]
    return bindings[0]


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=32))
def test_renamed_resource_requires_review_and_grounding(name):
    inp = input_for("ref-" + name, target="renamed-synthetic")
    assert plan(inp)[0]["reason_codes"] == ["unreviewed_policy"]
    assert single(inp, review_for(inp)).resource_ref == "ref-" + name


def test_mutable_references_and_unapproved_budgets_are_rejected():
    inp = input_for()
    review = review_for(inp)
    assert plan(inp, review_for(inp, decision="denied"))[1] == []
    altered = with_graph(inp, observation_refs=["obs-a", "obs-policy", "extra"])
    assert plan(altered, review)[0]["reason_codes"] == ["snapshot_digest_mismatch"]
    for name, value in (("identity_refs", ["a", "b"]), ("identity_refs", ["b"])):
        body = inp.model_dump()
        body["target_profile"][name] = value
        assert plan(PlanInput.model_validate(body), review)[0]["reason_codes"] == [
            "review_scope_mismatch"
        ]
    lowered = inp.model_copy(
        update={"limits": inp.limits.model_copy(update={"max_steps": 0})}
    )
    assert plan(lowered, review)[1] == []
    assert plan(lowered, review_for(lowered))[0]["reason_codes"] == ["budget_exhausted"]


@pytest.mark.parametrize(
    "change,reason",
    [
        ("missing-capability", "unsupported_capability"),
        ("unobserved-policy", "insufficient_evidence"),
        ("unobserved-edge", "insufficient_evidence"),
        ("ambiguous-edge", "ambiguous_binding"),
        ("ambiguous-node", "ambiguous_binding"),
    ],
)
def test_malformed_approved_graphs_abstain(change, reason):
    inp = input_for()
    graph = inp.graph_snapshot.model_dump()
    if change == "missing-capability":
        graph["capability_refs"] = ["unknown"]
    elif change == "unobserved-policy":
        graph["observation_refs"].remove("obs-policy")
    elif change == "unobserved-edge":
        graph["edges"][0]["evidence_refs"] = ["unrelated"]
    elif change == "ambiguous-edge":
        graph["edges"].append({**graph["edges"][0], "target_ref": "other-policy"})
    else:
        graph["nodes"].append(graph["nodes"][1])
    changed = with_graph(inp, **graph)
    assert plan(changed, review_for(changed))[0]["reason_codes"] == [reason]


@pytest.mark.parametrize(
    "part",
    [
        "policy_revision",
        "limits_revision",
        "run_id",
        "actor",
        "resource",
        "max_requests",
        "target_expiry",
        "snapshot",
    ],
)
def test_binding_and_plan_identity_cover_each_resolved_input(part):
    inp = input_for()
    old_review = review_for(inp)
    old = single(inp, old_review)
    body = inp.model_dump()
    review_fields = {}
    if part in ("policy_revision", "limits_revision"):
        review_fields[part] = "different"
    elif part == "run_id":
        body["run_id"] = "run-b"
    elif part == "actor":
        body["target_profile"]["identity_refs"] = ["actor-b"]
        review_fields["identity_ref"] = "actor-b"
    elif part == "resource":
        review_fields["resources"] = [
            old.resource.model_copy(update={"relationship": "shared"})
        ]
    elif part == "max_requests":
        body["limits"]["max_requests"] += 1
    elif part == "target_expiry":
        # Equivalent UTC instant, distinct wire spelling retained in the hash.
        body["target_profile"]["expires_at"] = body["target_profile"][
            "expires_at"
        ].replace("+00:00", "Z")
        review_fields["expires_at"] = old_review.expires_at
    else:
        body["graph_snapshot"]["capability_refs"] = [CAPABILITY, "other"]
    new_input = PlanInput.model_validate(body)
    new = single(new_input, review_for(new_input, **review_fields))
    assert old.plan.plan_id != new.plan.plan_id
    assert old.plan_digest != new.plan_digest


def test_binding_currentness_roundtrip_and_immutable_replay():
    inp = input_for()
    review = review_for(inp)
    issued = parse_utc(inp.graph_snapshot.created_at)
    b = plan(inp, review, issued)[1][0]
    again = plan(inp, review, issued + timedelta(seconds=1))[1][0]
    assert Binding.model_validate_json(b.model_dump_json()) == b
    assert b.plan_digest == digest(b.canonical()) == again.plan_digest
    assert b.plan == again.plan and b.stored_digest != again.stored_digest
    assert b.current(review, issued)
    assert not b.current(None, issued)
    assert not b.current(review_for(inp, limits_revision="different"), issued)
    assert not b.current(review, issued - timedelta(microseconds=1))
    assert not b.current(review, parse_utc(b.plan.expires_at))
    for changes in [
        {"created_at": review.reviewed_at},
        {"snapshot_at": review.reviewed_at},
        {"resource": {**b.resource.model_dump(), "root_cause_ref": "changed"}},
        {"plan": {**b.plan.model_dump(), "plan_id": "other"}},
    ]:
        with pytest.raises(ValidationError):
            Binding.model_validate({**b.model_dump(), **changes})


def test_priority_and_retest_scope_respect_candidate_limits():
    inp = input_for()
    g = inp.graph_snapshot.model_dump()
    g["nodes"].append({**g["nodes"][0], "id": "priority"})
    g["edges"].append({**g["edges"][0], "source_ref": "priority"})
    inp = with_graph(inp, **g)
    review = review_for(inp)
    resources = [
        r.model_copy(update={"impact": "sensitive"})
        if r.resource_ref == "priority"
        else r
        for r in review.resources
    ]
    review = review_for(inp, resources=resources)
    result, bindings = plan(inp, review)
    assert [b.resource_ref for b in bindings] == ["priority"]
    assert "budget_exhausted" in result["reason_codes"]
    assert plan(inp, review, eligible={"resource-a"})[1][0].resource_ref == "resource-a"
    assert not plan(inp, review, eligible={"unreviewed"})[1]
