"""Judge challenge selection and scoring checks."""

from __future__ import annotations

import json
from copy import deepcopy
from types import SimpleNamespace

import httpx
import pytest

from benchmarks import judge_challenge as judge
from benchmarks.judge_challenge import challenge_bank, score, select_faults
from benchmarks.live_v5_eval import CATEGORIES


def test_challenge_bank_has_every_three_to_seven_fault_combination() -> None:
    bank = challenge_bank()
    assert len(bank) == 99
    assert len(set(bank)) == 99
    assert {len(faults) for faults in bank} == {3, 4, 5, 6, 7}
    assert select_faults("judge-choice-42", "private-nonce") == select_faults(
        "judge-choice-42", "private-nonce"
    )
    assert select_faults("judge-choice-42", "private-nonce") in bank


def test_score_counts_false_positives_misses_and_missing_evidence() -> None:
    categories = list(CATEGORIES)
    planted = tuple(categories[:3])
    verification = {
        CATEGORIES[categories[0]]: "violation",
        CATEGORIES[categories[1]]: "secure",
        CATEGORIES[categories[2]]: "unavailable",
        CATEGORIES[categories[3]]: "violation",
        CATEGORIES[categories[4]]: "secure",
        CATEGORIES[categories[5]]: "secure",
        CATEGORIES[categories[6]]: "secure",
    }
    result = score(verification, planted)
    assert result["counts"] == {"tp": 1, "fp": 1, "tn": 3, "fn": 1, "inconclusive": 1}
    assert result["precision"] is None
    assert result["recall"] is None
    assert result["f1"] is None


def test_complete_missed_detection_has_zero_f1() -> None:
    verification = dict.fromkeys(CATEGORIES.values(), "secure")
    result = score(verification, tuple(CATEGORIES))
    assert result["counts"]["fn"] == 7
    assert result["recall"] == 0
    assert result["precision"] is None
    assert result["f1"] == 0


def completed_record() -> dict:
    return {
        "run_id": "run-new",
        "revision": "lab-bench-9",
        "status": "completed",
        "detail": {
            "run_id": "run-new",
            "revision": "lab-bench-9",
            "state": "completed",
            "target_ref": "tgt-synthetic-lab",
            "receipts": [{"receipt_id": "receipt-1"}],
            "verification": dict.fromkeys(CATEGORIES.values(), "secure"),
        },
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("run_id", "run-old"),
        ("revision", "lab-bench-8"),
        ("state", "running"),
        ("target_ref", "other-target"),
        ("receipts", []),
        ("verification", None),
    ],
)
def test_completed_run_rejects_wrong_binding_or_missing_evidence(field, value) -> None:
    record = completed_record()
    record["detail"][field] = value
    with pytest.raises(RuntimeError):
        judge.validate_run(record, "run-new", "lab-bench-9")


def test_http_completed_run_requires_the_requested_revision() -> None:
    record = completed_record()
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=[record]))
    with httpx.Client(transport=transport) as client:
        assert (
            judge.completed_run(client, "test-token", "run-new", "lab-bench-9")
            == record
        )
        with pytest.raises(RuntimeError, match="does not match"):
            judge.completed_run(client, "test-token", "run-new", "lab-bench-10")


def test_predictions_cannot_be_silently_overwritten(tmp_path) -> None:
    path = tmp_path / "prediction.json"
    judge.write_json(path, {"outcome": "inconclusive"})
    with pytest.raises(FileExistsError):
        judge.write_json(path, {"outcome": "secure"})
    assert json.loads(path.read_text())["outcome"] == "inconclusive"


def test_session_lock_blocks_concurrent_runner_and_releases_after_error(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(judge, "SESSION_ROOT", tmp_path)
    (tmp_path / "session").mkdir()
    with pytest.raises(ValueError), judge.session_lock("session"):
        with (
            pytest.raises(RuntimeError, match="another challenge"),
            judge.session_lock("session"),
        ):
            pytest.fail("concurrent challenge entered")
        raise ValueError("interrupted")
    assert not (tmp_path / "session" / "judge-challenge.lock").exists()


def test_judge_preflight_rejects_dirty_source_and_mismatched_image(
    tmp_path, monkeypatch
) -> None:
    recorded = {
        "implementation_sha": "a" * 40,
        "implementation_dirty": False,
        "image_digest": "sha256:" + "b" * 64,
        "diff_sha256": None,
    }
    host = deepcopy(recorded)
    monkeypatch.setattr(judge, "SESSION_ROOT", tmp_path)
    monkeypatch.setattr(
        judge,
        "load_session_provenance",
        lambda *args, **kwargs: {"implementation": recorded},
    )
    monkeypatch.setattr(
        judge, "capture_implementation_provenance", lambda *args: deepcopy(host)
    )
    inspection = SimpleNamespace(
        stdout="\n".join([recorded["image_digest"] + " true"] * 8)
    )
    monkeypatch.setattr(judge.subprocess, "run", lambda *args, **kwargs: inspection)
    assert judge.preflight("session", rehearsal=False)["frozen"] is True
    host["implementation_dirty"] = True
    with pytest.raises(RuntimeError, match="committed code"):
        judge.preflight("session", rehearsal=False)
    assert judge.preflight("session", rehearsal=True)["frozen"] is False
    host.update(recorded)
    host["implementation_sha"] = "c" * 40
    with pytest.raises(RuntimeError, match="committed code"):
        judge.preflight("session", rehearsal=False)
    inspection.stdout = "sha256:wrong true\n" * 8
    with pytest.raises(RuntimeError, match="recorded session image"):
        judge.preflight("session", rehearsal=True)


def test_reset_does_not_claim_secure_when_verification_is_missing(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(judge, "SESSION_ROOT", tmp_path)
    (tmp_path / "session").mkdir()
    (tmp_path / "session" / "operator.json").write_text('{"operator":"test-token"}')
    monkeypatch.setattr(judge, "wait_for_scan", lambda session: None)
    monkeypatch.setattr(judge, "apply_faults", lambda faults: "lab-bench-9")
    monkeypatch.setattr(judge, "event", lambda *args: {"run_id": "run-new"})
    record = completed_record()
    record["detail"]["verification"].pop("outcome")
    monkeypatch.setattr(judge, "completed_run", lambda *args: record)
    with pytest.raises(RuntimeError, match="did not verify"):
        judge.reset_lab("session")
