"""Saved record scoring only. No service, operator credentials or target."""

import copy
import json
from itertools import chain

import pytest

from benchmarks import evaluation_v5 as scoring

IMPLEMENTATION = {
    "implementation_sha": "a" * 40,
    "implementation_dirty": False,
    "image_digest": "sha256:" + "1" * 64,
}
START = "2027-01-01T11:00:00Z"
END = "2027-01-01T11:00:40Z"


def sample(number=1, requests=29):
    bindings, labels, records = [], [], []
    for i, n in enumerate((0, 2, 4, 7)):
        run_id = f"run-{number}-{i}"
        revision = f"lab-bench-{i + 1}"
        binding = {"revision": revision, "run_id": run_id}
        bindings.append(binding)
        verification, rules = {}, []
        for j, (category, field) in enumerate(scoring.CATEGORIES.items()):
            outcome = "violation" if j < n else "secure"
            labels.append(
                {"revision": revision, "category": category, "expected": outcome}
            )
            verification[field] = outcome
            rules.append({"category": category, "outcome": outcome})
        timestamps = {
            "T0": START,
            "verification_completed": "2027-01-01T11:00:01Z",
            "completed_at": "2027-01-01T11:00:03Z",
        }
        if n:
            timestamps["T5"] = f"2027-01-01T11:00:02.{number:03}Z"
        detail = {
            **binding,
            "state": "completed",
            "target_ref": "tgt-synthetic-lab",
            "accepted": True,
            "review_required": False,
            "execution_complete": True,
            "evidence_complete": True,
            "audit_integrity": "valid",
            "warden_policy": {"max_requests_per_run": 30},
            "warden_audit": {
                "integrity": "valid",
                "completeness": "verified",
                "record_count": requests * 2,
                "checked_at": "2027-01-01T11:00:01Z",
            },
            "receipt_reconciliation": {
                "matched": True,
                "expected": requests,
                "received": requests,
                "attempts": requests,
                "results": requests,
            },
            "verification": verification,
            "rules": rules,
            "timestamps": timestamps,
            "metrics": {
                "request_count": requests,
                "verification_calls": 1,
                "total_run_ms": 3000,
                "change_to_finding_ms": 2000 + number if n else None,
                "llm_calls": 0,
                "external_model_cost_minor": 0,
            },
            "receipts": [
                {
                    "receipt_id": f"id-{run_id}-{j}",
                    "target_ref": "tgt-synthetic-lab",
                    "run_id": run_id,
                    "outcome": "completed",
                    "state": "completed",
                    "replay_blocked": False,
                }
                for j in range(requests)
            ],
        }
        records.append({**binding, "status": "completed", "detail": detail})
    return {
        "labels": labels,
        "records": records,
        "bindings": bindings,
        "metadata": {
            "evaluation_id": f"{number:032x}",
            "session": "session-A",
            "implementation_sha": IMPLEMENTATION["implementation_sha"],
            "image_digest": IMPLEMENTATION["image_digest"],
            "started_at": START,
            "finished_at": END,
            "duration_ms": 40000,
            "interrupted": False,
        },
    }


def test_disjoint_same_session_evaluations_and_old_run_window():
    a, b = sample(1), sample(2)
    b["records"][0]["detail"]["metrics"]["external_model_cost_minor"] = 42
    old = (
        {"run_id": f"run-irrelevant-{i}", "revision": "lab-bench-7"}
        for i in range(100000)
    )
    history = a["records"] + b["records"]
    a["records"] = chain(old, history)
    b["records"] = reversed(history)
    second = scoring.evaluate(**b)["summary"]
    first = scoring.evaluate(**a)["summary"]
    assert first["evaluation_id"] != second["evaluation_id"]
    assert set(first["run_ids"]).isdisjoint(second["run_ids"])
    assert first["request_count"] == second["request_count"] == 116
    assert first["external_model_cost_minor"] == 0
    assert second["external_model_cost_minor"] == 42
    for result, finding_ms in ((first, 2001), (second, 2002)):
        assert result["status"] == "complete" and len(set(result["run_ids"])) == 4
        assert result["counts"]["tp"] == 13 and result["counts"]["tn"] == 15
        assert result["coverage_pct"] == result["completion_pct"] == 100
        assert result["finding_latency_ms"] == {
            "n": 3,
            "median": finding_ms,
            "p95_nearest_rank": None,
        }
        assert result["verification_latency_ms"]["median"] == 1000
        assert result["presentation_latency_ms"]["n"] == 0
        assert len(result["measurements"]) == 4


def test_records_are_projected_and_exact_runs_can_contribute_presentation():
    trial = sample()
    detail = trial["records"][-1]["detail"]
    detail["timestamps"]["T6"] = "2027-01-01T11:00:05.123Z"
    detail["raw_request"] = "do not retain"
    result = scoring.evaluate(**trial)
    assert result["summary"]["presentation_latency_ms"]["median"] == 5123
    assert "do not retain" not in json.dumps(result)


@pytest.mark.parametrize(
    "failure",
    [
        "duplicate",
        "unaccepted",
        "foreign_session",
        "foreign_build",
        "foreign_evaluation",
        "timing",
        "missing",
        "interrupted",
        "receipt",
        "failed",
        "audit",
        "invalid_count",
        "replay",
        "presentation_late",
        "other_image",
    ],
)
def test_incomplete_or_untrusted_runs_are_unscored(failure):
    trial = sample()
    run = trial["records"][0]
    detail = run["detail"]
    if failure == "duplicate":
        trial["records"].append(copy.deepcopy(run))
    elif failure == "missing":
        trial["records"].pop(0)
    elif failure == "foreign_session":
        run["session"] = "session-B"
    elif failure == "foreign_build":
        detail["implementation_sha"] = "b" * 40
    elif failure == "foreign_evaluation":
        detail["evaluation_id"] = "b" * 32
    elif failure == "timing":
        detail["metrics"]["total_run_ms"] = -1
    elif failure == "interrupted":
        trial["metadata"]["interrupted"] = True
    elif failure == "unaccepted":
        detail["accepted"] = False
    elif failure == "failed":
        run["status"] = "failed"
    elif failure == "audit":
        detail["warden_audit"]["integrity"] = "unknown"
    elif failure == "replay":
        detail["receipts"][0]["replay_blocked"] = True
    elif failure == "other_image":
        run["image_digest"] = "sha256:" + "2" * 64
    elif failure == "presentation_late":
        trial["records"][1]["detail"]["timestamps"]["T6"] = "2027-01-01T11:02:00Z"
    elif failure == "invalid_count":
        detail["metrics"]["verification_calls"] = True
    else:
        detail["receipts"][0] = detail["receipts"][1]
    result = scoring.evaluate(**trial)["summary"]
    assert result["precision"] is result["recall"] is result["f1"] is None
    assert result["status"] == "withheld"
    if failure != "interrupted":
        assert result["failed_runs"] == 1 and result["counts"]["missing"] == 7
        assert result["request_count"] is None and result["run_completion_pct"] == 75
    if failure == "duplicate":
        assert result["duplicate_runs"] == 1


@pytest.mark.parametrize(
    "outcome",
    ["inconclusive", "unsupported", "unavailable", "invalid", "duplicate", "omitted"],
)
def test_missing_or_nonbinary_decisions_cannot_improve_score(outcome):
    trial = sample()
    detail = trial["records"][0]["detail"]
    if outcome == "duplicate":
        detail["rules"].append(detail["rules"][0])
    elif outcome == "omitted":
        del detail["verification"]["outcome"]
    else:
        detail["rules"][0]["outcome"] = detail["verification"]["outcome"] = outcome
    result = scoring.evaluate(**trial)["summary"]
    assert result["coverage_pct"] == pytest.approx(2700 / 28)
    assert result["status"] == "withheld" and result["precision"] is None
    assert result["counts"]["inconclusive"] == int(
        outcome in ("inconclusive", "unavailable")
    )
    assert result["duplicate_decisions"] == int(outcome == "duplicate")
    assert sum(result["counts"].values()) == 28


def test_confusion_matrix_zero_denominators_and_partial_scores():
    trial = sample()
    for index, value in ((0, "violation"), (1, "secure")):
        detail = trial["records"][index]["detail"]
        detail["verification"]["outcome"] = detail["rules"][0]["outcome"] = value
    d = trial["records"][0]["detail"]
    d["timestamps"]["T5"] = "2027-01-01T11:00:02Z"
    d["metrics"]["change_to_finding_ms"] = 2000
    summary = scoring.evaluate(**trial)["summary"]
    assert [summary["counts"][k] for k in ("tp", "fp", "tn", "fn")] == [12, 1, 14, 1]
    assert summary["f1"] == summary["precision"] == summary["recall"] == 12 / 13
    assert scoring.rates({"tp": 0, "fp": 0, "fn": 2}, complete=True) == {
        "precision": None,
        "recall": 0,
        "f1": 0,
    }
    assert scoring.rates({"tp": 0, "fp": 0, "fn": 0}, complete=True)["f1"] is None


def test_empty_or_duplicate_input_cannot_score():
    data = sample()
    with pytest.raises(ValueError, match="duplicate"):
        scoring.evaluate(**{**data, "bindings": data["bindings"] * 2})
    with pytest.raises(ValueError, match="label"):
        scoring.evaluate(**{**data, "labels": data["labels"] * 2})
    result = scoring.evaluate(
        metadata=data["metadata"], labels=[], bindings=[], records=[]
    )["summary"]
    assert result["counts"]["missing"] == 28 and result["coverage_pct"] == 0
    assert result["precision"] is None and result["unbound_runs"] == 4


def test_replay_requires_frozen_evidence_and_new_trial_invalidates_old_pointer(
    tmp_path,
):
    data = sample()
    metadata = scoring.start(tmp_path, "session-A", IMPLEMENTATION, START)
    data["metadata"].update(metadata)
    result = scoring.evaluate(**data)
    scoring.save(tmp_path, result)
    assert scoring.validate(tmp_path, "session-A", IMPLEMENTATION) == result["summary"]
    with pytest.raises(ValueError, match="build"):
        scoring.validate(tmp_path, "session-B", IMPLEMENTATION)
    labels = tmp_path / "heldout.labels.json"
    labels.write_text("[]")
    with pytest.raises(ValueError, match="frozen"):
        scoring.validate(tmp_path, "session-A", IMPLEMENTATION)
    second = scoring.start(tmp_path, "session-A", IMPLEMENTATION, START)
    assert metadata["evaluation_id"] != second["evaluation_id"]
    with pytest.raises(ValueError, match="incomplete"):
        scoring.validate(tmp_path, "session-A", IMPLEMENTATION)
    assert (
        tmp_path / "evaluations" / metadata["evaluation_id"] / "heldout.labels.json"
    ).is_file()


def test_prior_trial_cannot_be_replayed_in_a_later_window():
    trial = sample()
    trial["metadata"].update(
        started_at="2027-01-01T12:00:00Z", finished_at="2027-01-01T12:00:40Z"
    )
    out = scoring.evaluate(**trial)["summary"]
    assert out["failed_runs"] == 4
    assert out["counts"]["missing"] == 28
    assert out["finding_latency_ms"]["n"] == 0


def test_overlapping_publishers_cannot_replace_current_pointer(tmp_path):
    data = sample()
    first = scoring.start(tmp_path, "session-A", IMPLEMENTATION, START)
    data["metadata"].update(first)
    trial = scoring.evaluate(**data)
    second = scoring.start(tmp_path, "session-A", IMPLEMENTATION, START)
    with pytest.raises(ValueError, match="different evaluation"):
        scoring.save(tmp_path, trial)
    expected = {**second, "status": "pending"}
    assert json.loads((tmp_path / scoring.FILENAME).read_text()) == expected
    with scoring._publishing(tmp_path), pytest.raises(FileExistsError):
        scoring.start(tmp_path, "session-A", IMPLEMENTATION, START)
    assert json.loads((tmp_path / scoring.FILENAME).read_text()) == expected


@pytest.mark.parametrize(
    "issue",
    [
        "one_receipt",
        "zero_verifications",
        "stale_audit",
        "late_audit",
        "missing_audit_time",
        "bad_overall",
    ],
)
def test_completed_flag_cannot_replace_full_v5_audit_and_verification(issue):
    trial = sample(requests=1 if issue == "one_receipt" else 29)
    detail = trial["records"][0]["detail"]
    if issue == "zero_verifications":
        detail["metrics"]["verification_calls"] = 0
    elif issue == "stale_audit":
        detail["warden_audit"]["checked_at"] = "2000-01-01T00:00:00Z"
    elif issue == "late_audit":
        detail["warden_audit"]["checked_at"] = "2027-01-01T11:00:05Z"
    elif issue == "missing_audit_time":
        del detail["warden_audit"]["checked_at"]
    elif issue == "bad_overall":
        detail["overall_verdict"] = "violation"
    summary = scoring.evaluate(**trial)["summary"]
    assert summary["status"] == "withheld"
    assert summary["precision"] is summary["recall"] is summary["f1"] is None
    if issue == "bad_overall":
        assert summary["invalid_decisions"] == 1
    else:
        assert summary["failed_runs"] == (4 if issue == "one_receipt" else 1)
        assert summary["request_count"] is None


@pytest.mark.parametrize("group", ["release_checks", "extra_tests", "follow_up_tests"])
@pytest.mark.parametrize("outcome", ["violation", "inconclusive", "secure"])
def test_fixed_evaluation_never_silently_drops_linked_scope(group, outcome):
    trial = sample()
    row = trial["records"][0]
    row["detail"][group] = {
        "status": "completed",
        "rules": [{"outcome": outcome, "note": "private extra data"}],
    }
    projected = scoring.projection(row)
    assert "private extra data" not in json.dumps(projected)
    assert not scoring.accepted(row) and not scoring.accepted(projected)
    assert scoring.projection(projected) == projected
    assert scoring.evaluate(**trial)["summary"]["status"] != "complete"


def test_optional_unused_round_is_distinct_from_unaccounted_requests():
    trial = sample()
    row = trial["records"][0]
    row["detail"]["follow_up_tests"] = {"status": "none", "rules": [], "tests": []}
    assert scoring.accepted(row)
    row["detail"]["metrics"]["extra_request_count"] = 1
    assert not scoring.accepted(scoring.projection(row))


@pytest.mark.parametrize(
    "detail",
    [
        {"booking_views": []},
        {"extra_tests": {"status": "none", "rules": [], "audit_integrity": "invalid"}},
        {"extra_tests": {"status": "none", "rules": [], "evidence_complete": False}},
        {"follow_up_tests": {"status": "none", "rules": [], "receipts": []}},
        {"extra_tests": {"status": "none", "rules": [], "verification": {}}},
    ],
)
def test_mixed_or_failed_records_cannot_masquerade_as_unused_rounds(detail):
    row = sample()["records"][0]
    row["detail"].update(detail)
    assert not scoring.accepted(row)
    assert not scoring.accepted(scoring.projection(row))
