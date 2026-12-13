"""Exercise the complete offline lifecycle against durable, independently installed fixture reviews."""

import pytest
from policy_support import review_for
from test_verification import fixture, input_for, inputs, measurement

from verification import retest, triage
from verification.contracts import PlanInput, RetestPlanInput, RetestResultInput
from verification.planning import plan
from verification.repository import Repository


@pytest.fixture
def lifecycle(tmp_path):
    repo = Repository(tmp_path / "proof.db")
    inp = input_for()
    review = review_for(inp)
    repo.install_review(review)
    data, (binding,) = plan(inp, review)
    first = fixture(binding, measurement(binding), evidence_ref="first")
    repo.add_fixture(first)
    with repo.connect() as db:
        repo.store_plans(db, data, [binding], inp.limits)
        verdict = repo.assess(db, inputs(binding, first), binding)
        original = triage.record_verification(db, binding, ["first"], verdict)
    return repo, original, binding


def new_request(
    repo,
    finding,
    rev="r2",
    *,
    resource="resource-a",
    provisions=True,
    extra_review=None,
    relationship=None,
    run=None,
):
    raw = input_for(resource).model_dump()
    raw["run_id"] = run or "retest-" + rev
    raw["graph_snapshot"].update(revision=rev, snapshot_ref="snapshot-" + rev)
    raw["target_profile"]["revision"] = rev
    inp = PlanInput.model_validate(raw)
    review = review_for(
        inp,
        reviewed_at=inp.graph_snapshot.created_at,
        retest_finding_id=finding.finding_id,
        **(extra_review or {}),
    )
    if relationship:
        review = review.model_copy(
            update={
                "resources": (
                    review.resources[0].model_copy(
                        update={"relationship": relationship}
                    ),
                )
            }
        )
    if provisions:
        repo.install_review(review)
    return RetestPlanInput(
        finding=finding,
        graph_snapshot=inp.graph_snapshot,
        target_profile=inp.target_profile,
        limits=inp.limits,
    ), review


def issue(repo, request):
    with repo.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        planned = retest.plan_retest(repo, db, request)
        assert len(planned["plans"]) == 1, planned
        return repo.binding(db, planned["plans"][0]["plan_id"])


def finish(repo, finding, binding, refs):
    payload = RetestResultInput(
        finding=finding,
        test_plan=binding.plan,
        evidence_refs=refs,
        revision=binding.revision,
    )
    with repo.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        return retest.finish_retest(repo, db, payload)


@pytest.mark.parametrize(
    ("fields", "outcome", "next_status"),
    [
        ({"observed_access": False}, "fixed", "resolved"),
        ({"observed_access": True}, "still_present", "candidate"),
        ({"authentication_valid": False}, "inconclusive", "candidate"),
        ({"negative_control_passed": False}, "inconclusive", "candidate"),
        ({"readback_access": None}, "inconclusive", "candidate"),
    ],
)
def test_durable_retest_projects_only_proven_transitions(
    lifecycle, fields, outcome, next_status
):
    repo, finding, _ = lifecycle
    request, _ = new_request(repo, finding)
    current = issue(repo, request)
    assert issue(repo, request) == current
    second = fixture(current, measurement(current, **fields), evidence_ref="second")
    repo.add_fixture(second)
    result = finish(repo, finding, current, ["second"])
    assert result["outcome"] == outcome
    assert result["evidence_refs"] == ["second"]
    reopened_repo = Repository(repo.path)
    assert finish(reopened_repo, finding, current, ["second"]) == result
    with reopened_repo.connect() as db:
        head = triage.current_head(db, finding.finding_id)
        assert head.finding.status == next_status
        if outcome == "inconclusive":
            assert head.finding == finding
        else:
            assert head.finding.revision == "r2"
        assert db.execute("SELECT COUNT(*) FROM retest_results").fetchone()[0] == 1
        assert (
            finding.model_validate_json(
                db.execute("SELECT original_finding FROM retest_plans").fetchone()[0]
            )
            == finding
        )
    with pytest.raises(retest.RetestConflict):
        finish(reopened_repo, finding, current, ["other-evidence"])


def test_retest_needs_an_independent_single_fresh_review_and_same_property(lifecycle):
    repo, finding, _ = lifecycle
    request, review = new_request(repo, finding, provisions=False)
    with repo.connect() as db:
        assert retest.plan_retest(repo, db, request)["reason_codes"] == [
            "retest_review_required"
        ]
    repo.install_review(review)
    repo.install_review(review.model_copy(update={"run_id": "other-retest"}))
    with repo.connect() as db:
        assert retest.plan_retest(repo, db, request)["reason_codes"] == [
            "ambiguous_review"
        ]


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"relationship": "shared"}, "retest_scope_mismatch"),
        ({"resource": "moved-resource"}, "not_applicable"),
        ({"extra_review": {"revision_index": 1}}, "stale_retest_review"),
        ({"extra_review": {"policy_revision": "changed"}}, "retest_scope_mismatch"),
    ],
)
def test_changed_expectation_resource_or_revision_never_establishes_a_fix(
    lifecycle, kwargs, reason
):
    repo, finding, _ = lifecycle
    request, _ = new_request(repo, finding, **kwargs)
    with repo.connect() as db:
        result = retest.plan_retest(repo, db, request)
        assert not result["plans"] and result["reason_codes"] == [reason]
        assert triage.current_head(db, finding.finding_id).finding == finding


def test_revocation_explicitly_blocks_and_does_not_close(lifecycle):
    repo, finding, _ = lifecycle
    request, _ = new_request(repo, finding)
    current = issue(repo, request)
    repo.revoke(current.run_id)
    result = finish(repo, finding, current, [])
    assert result["outcome"] == "blocked"
    assert finish(repo, finding, current, []) == result
    with repo.connect() as db:
        assert triage.current_head(db, finding.finding_id).finding == finding


def test_forged_original_and_ordinary_plan_are_rejected(lifecycle):
    repo, finding, prior = lifecycle
    with pytest.raises(retest.RetestConflict):
        finish(repo, finding, prior, ["first"])
    request, _ = new_request(repo, finding)
    fake = finding.model_copy(update={"title": "forged-title"})
    with repo.connect() as db, pytest.raises(retest.RetestConflict):
        retest.plan_retest(repo, db, request.model_copy(update={"finding": fake}))
    current = issue(repo, request)
    with pytest.raises(retest.RetestConflict):
        finish(repo, fake, current, ["first"])
    result = finish(repo, finding, current, ["first"])
    assert result["outcome"] == "inconclusive"
    assert result["reason_code"] == "provenance_mismatch"


def test_newer_verified_regression_reopens_and_prevents_stale_fixed_replay(lifecycle):
    repo, finding, _ = lifecycle
    first_request, _ = new_request(repo, finding)
    fixed = issue(repo, first_request)
    repo.add_fixture(
        fixture(fixed, measurement(fixed, observed_access=False), evidence_ref="fixed")
    )
    assert finish(repo, finding, fixed, ["fixed"])["outcome"] == "fixed"
    with repo.connect() as db:
        resolved = triage.current_head(db, finding.finding_id).finding
    next_request, _ = new_request(repo, resolved, rev="r3")
    later = issue(repo, next_request)
    repo.add_fixture(fixture(later, measurement(later), evidence_ref="regression"))
    assert finish(repo, resolved, later, ["regression"])["outcome"] == "still_present"
    with repo.connect() as db:
        assert triage.current_head(db, finding.finding_id).finding.status == "reopened"
    with pytest.raises(retest.RetestConflict):
        finish(repo, finding, fixed, ["fixed"])


def test_retest_requires_both_persisted_run_scopes(lifecycle):
    from fastapi.testclient import TestClient

    from verification.api import create_app

    repo, finding, original = lifecycle
    request, review = new_request(repo, finding)
    scopes = {
        "first": [original.run_id],
        "second": [review.run_id],
        "both": [original.run_id, review.run_id],
    }
    principals = {
        key: {"targets": [finding.target_ref], "runs": runs}
        for key, runs in scopes.items()
    }
    with TestClient(create_app(repo, mode="standalone", tokens=principals)) as client:

        def post(endpoint, credential, payload):
            return client.post(
                "/v1/" + endpoint,
                headers={
                    "Authorization": "Bearer " + credential,
                    "Idempotency-Key": endpoint,
                },
                json={
                    "schema_version": "1.0",
                    "request_id": "r",
                    "data": payload.model_dump(),
                },
            )

        for key in ("first", "second"):
            assert post("retest-plan", key, request).status_code == 403
        approved = post("retest-plan", "both", request)
        assert approved.status_code == 200
        with repo.connect() as db:
            binding = repo.binding(db, approved.json()["data"]["plans"][0]["plan_id"])
        payload = RetestResultInput(
            finding=finding,
            test_plan=binding.plan,
            revision=binding.revision,
            evidence_refs=["second"],
        )
        for key in ("first", "second"):
            assert post("retest-result", key, payload).status_code == 403
        repo.add_fixture(fixture(binding, measurement(binding), evidence_ref="second"))
        assert post("retest-result", "both", payload).status_code == 200
        for key in ("first", "second"):
            assert post("retest-result", key, payload).status_code == 403
