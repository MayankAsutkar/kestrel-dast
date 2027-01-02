"""Host-only randomized challenge selection and scoring invariants."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks.challenge_v5 import (
    CATEGORIES,
    bind,
    finalize,
    main,
    prepare,
    record,
    select,
)
from components.product.server.challenge_public import read_public_challenge


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _source(tmp_path: Path) -> tuple[Path, Path]:
    source, base = tmp_path / "historical", tmp_path / "challenges"
    names = sorted(CATEGORIES)
    labels, observations = [], []
    for index, count in enumerate((0, 2, 4, 7), 1):
        revision = f"lab-bench-{index}"
        for category in names:
            truth = "violation" if category in names[:count] else "secure"
            labels.append(
                {"revision": revision, "category": category, "expected": truth}
            )
            observations.append(
                {
                    "revision": revision,
                    "run_id": f"run-source-{index}",
                    "category": category,
                    "observed": truth,
                }
            )
    _write(source / "heldout.labels.json", labels)
    _write(source / "heldout.observations.json", observations)
    _write(
        source / "heldout.summary.json",
        {
            "kind": "developer_performed_heldout",
            "cases": 28,
            "configurations": 4,
            "implementation_sha": "a" * 40,
            "counts": {"tp": 13, "fp": 0, "tn": 15, "fn": 0, "inconclusive": 0},
        },
    )
    return source, base


def _run(
    run_id: str, revision: str, faults: list[str], *, request_count: int = 29
) -> dict:
    verification = {
        field: "violation" if category in faults else "secure"
        for category, field in CATEGORIES.items()
    }
    return {
        "run_id": run_id,
        "revision": revision,
        "status": "completed",
        "detail": {
            "run_id": run_id,
            "revision": revision,
            "target_ref": "tgt-synthetic-lab",
            "state": "completed",
            "receipts": [{"receipt_id": "r1"}],
            "verification": verification,
            "metrics": {
                "request_count": request_count,
                "external_model_cost_minor": 0,
                "total_run_ms": 5000.25,
                "change_to_finding_ms": 3210.5 if faults else None,
            },
        },
    }


def test_seeded_selection_is_reproducible_opaque_and_private(tmp_path: Path) -> None:
    source, base = _source(tmp_path)
    prepare(source, base=base)
    first = select("judge-seed-123", 2, base=base)
    again = select("judge-seed-123", 2, base=base)
    assert first == again
    assert first["status"] == "selected"
    assert len(first["selected_cases"]) == 14
    assert all(set(row) == {"case_id", "ordinal"} for row in first["selected_cases"])
    assert first["actual_results"] == [] and first["run_measurements"] == []
    assert first["scorecard"] is None
    public = (base / "public" / "public.json").read_text()
    assert all(
        word not in public
        for word in ("faults", "category", "lab-bench", "historical_revision")
    )
    assert '"expected"' not in public
    assert (base / "private" / first["challenge_id"] / "answers.private.json").exists()
    assert not any(
        path.name.endswith("private.json") for path in (base / "public").rglob("*")
    )
    answers = json.loads(
        (base / "private" / first["challenge_id"] / "answers.private.json").read_text()
    )["labels"]
    assert set(answers.values()) == {"secure", "violation"}
    different = select("other-seed", 2, base=base)
    assert different["challenge_id"] != first["challenge_id"]


def test_actual_completed_run_import_then_score(tmp_path: Path) -> None:
    source, base = _source(tmp_path)
    prepare(source, base=base)
    public = select("judge-42", 2, base=base)
    challenge_id = public["challenge_id"]
    assert (
        read_public_challenge(base / "public" / "public.json")["status"] == "selected"
    )
    with pytest.raises(FileNotFoundError):
        finalize(challenge_id, base=base)
    selection = json.loads(
        (base / "private" / challenge_id / "selection.private.json").read_text()
    )
    runs = []
    for config in selection["configurations"]:
        ordinal = config["ordinal"]
        run_id = f"run-new-{ordinal}"
        bind(challenge_id, ordinal, run_id, base=base)
        runs.append(_run(run_id, f"lab-bench-{ordinal + 10}", config["faults"]))
    path = tmp_path / "controller-runs.json"
    _write(path, runs)
    recorded = record(challenge_id, path, base=base)
    assert recorded["status"] == "predictions_recorded"
    assert recorded["scorecard"] is None
    assert len(recorded["actual_results"]) == 14
    assert len(recorded["run_measurements"]) == 2
    assert all(row["total_run_ms"] == 5000.25 for row in recorded["run_measurements"])
    assert recorded["predictions_recorded_at"]
    assert (
        read_public_challenge(base / "public" / "public.json")["status"]
        == "predictions_recorded"
    )
    with pytest.raises(ValueError, match="already recorded"):
        record(challenge_id, path, base=base)
    final = finalize(challenge_id, base=base)
    score = final["scorecard"]
    assert final["status"] == "finalized"
    assert (
        read_public_challenge(base / "public" / "public.json")["status"] == "finalized"
    )
    assert score["tp"] + score["tn"] == 14
    assert score["fp"] == score["fn"] == score["missing"] == 0
    assert score["precision"] == score["recall"] == score["f1"] == 1.0
    assert score["request_count"] == 58
    assert score["external_model_cost_minor"] == 0
    assert score["latency_ms"]["n"] == 2
    assert score["latency_ms"]["median"] == 5000.25
    assert score["finding_latency_ms"]["n"] >= 1
    assert score["finding_latency_ms"]["median"] == 3210.5
    assert final == finalize(challenge_id, base=base)


def test_missing_and_inconclusive_are_not_scored_as_secure(tmp_path: Path) -> None:
    source, base = _source(tmp_path)
    prepare(source, base=base)
    public = select("partial", 2, base=base)
    challenge_id = public["challenge_id"]
    config = json.loads(
        (base / "private" / challenge_id / "selection.private.json").read_text()
    )["configurations"][0]
    bind(challenge_id, config["ordinal"], "run-partial", base=base)
    run = _run("run-partial", "lab-bench-99", config["faults"])
    run["detail"]["verification"]["outcome"] = "inconclusive"
    run["detail"]["metrics"].pop("external_model_cost_minor")
    path = tmp_path / "runs.json"
    _write(path, [run])
    record(challenge_id, path, base=base)
    score = finalize(challenge_id, base=base)["scorecard"]
    assert score["missing"] == 7
    assert score["inconclusive"] == 1
    assert score["submitted_cases"] == 7
    assert score["request_count"] is None
    assert score["external_model_cost_minor"] is None
    assert score["latency_ms"]["n"] == 1
    assert score["latency_ms"]["median"] == 5000.25
    assert (
        score["precision"] is None and score["recall"] is None and score["f1"] is None
    )
    assert (
        sum(
            score[key]
            for key in (
                "tp",
                "fp",
                "tn",
                "fn",
                "inconclusive",
                "unsupported",
                "missing",
            )
        )
        == 14
    )


def test_rejects_unapproved_source_and_unverified_import(tmp_path: Path) -> None:
    source, base = _source(tmp_path)
    labels_path = source / "heldout.labels.json"
    labels = json.loads(labels_path.read_text())
    labels[0]["expected"] = "unsupported"
    _write(labels_path, labels)
    with pytest.raises(ValueError, match="unapproved"):
        prepare(source, base=base)
    source, base = _source(tmp_path)
    prepare(source, base=base)
    public = select("safe", 1, base=base)
    challenge_id = public["challenge_id"]
    bind(challenge_id, 1, "run-bad", base=base)
    path = tmp_path / "runs.json"
    bad = _run("run-bad", "lab-bench-77", [])
    bad["detail"]["receipts"] = []
    _write(path, [bad])
    with pytest.raises(ValueError, match="no Warden execution receipts"):
        record(challenge_id, path, base=base)
    assert not (base / "private" / challenge_id / "predictions.private.json").exists()
    with pytest.raises(ValueError, match="seed"):
        select("seed with spaces", base=base)
    with pytest.raises(ValueError, match="challenge ID"):
        bind("../outside", 1, "run-bad", base=base)


def test_historical_run_cannot_be_reused_for_new_challenge(tmp_path: Path) -> None:
    source, base = _source(tmp_path)
    prepare(source, base=base)
    public = select("fresh-evaluation", 1, base=base)
    with pytest.raises(ValueError, match="historical source run"):
        bind(public["challenge_id"], 1, "run-source-1", base=base)
    bind(public["challenge_id"], 1, "run-new-1", base=base)
    _write(
        base / "private" / public["challenge_id"] / "bindings.private.json",
        {"1": "run-source-1"},
    )
    path = tmp_path / "runs.json"
    _write(path, [_run("run-source-1", "lab-bench-1", [])])
    with pytest.raises(ValueError, match="historical source trial"):
        record(public["challenge_id"], path, base=base)


def test_fresh_run_may_reuse_session_local_revision_number(tmp_path: Path) -> None:
    source, base = _source(tmp_path)
    prepare(source, base=base)
    public = select("fresh-session", 1, base=base)
    challenge_id = public["challenge_id"]
    config = json.loads(
        (base / "private" / challenge_id / "selection.private.json").read_text()
    )["configurations"][0]
    bind(challenge_id, 1, "run-fresh-session", base=base)
    path = tmp_path / "runs.json"
    _write(path, [_run("run-fresh-session", "lab-bench-2", config["faults"])])
    assert record(challenge_id, path, base=base)["status"] == "predictions_recorded"


def test_unsupported_and_unavailable_remain_visible_and_unscored(
    tmp_path: Path,
) -> None:
    source, base = _source(tmp_path)
    prepare(source, base=base)
    public = select("uncertain", 1, base=base)
    challenge_id = public["challenge_id"]
    config = json.loads(
        (base / "private" / challenge_id / "selection.private.json").read_text()
    )["configurations"][0]
    bind(challenge_id, 1, "run-uncertain", base=base)
    run = _run("run-uncertain", "lab-bench-90", config["faults"])
    run["detail"]["verification"]["outcome"] = "unsupported"
    del run["detail"]["verification"]["auth_outcome"]
    path = tmp_path / "runs.json"
    _write(path, [run])
    recorded = record(challenge_id, path, base=base)
    assert {item["observed_result"] for item in recorded["actual_results"]} >= {
        "unsupported",
        "unavailable",
    }
    score = finalize(challenge_id, base=base)["scorecard"]
    assert score["unsupported"] == 1
    assert score["inconclusive"] == 1
    assert score["precision"] is score["recall"] is score["f1"] is None


def test_cli_auto_seed_and_bad_measured_latency(tmp_path: Path, capsys) -> None:
    source, base = _source(tmp_path)
    assert main(["--base", str(base), "prepare", "--source-session", str(source)]) == 0
    capsys.readouterr()
    assert (
        main(["--base", str(base), "select", "--auto-seed", "--configurations", "1"])
        == 0
    )
    public = json.loads(capsys.readouterr().out)
    assert len(public["seed"]) == 16 and len(public["selected_cases"]) == 7
    challenge_id = public["challenge_id"]
    bind(challenge_id, 1, "run-latency", base=base)
    path = tmp_path / "runs.json"
    run = _run("run-latency", "lab-bench-91", [])
    run["detail"]["metrics"]["total_run_ms"] = -1.0
    _write(path, [run])
    with pytest.raises(ValueError, match="total_run_ms"):
        record(challenge_id, path, base=base)
    assert not (base / "private" / challenge_id / "predictions.private.json").exists()


@pytest.mark.parametrize(
    "problem",
    (
        "foreign_session",
        "linked",
        "different_build",
        "duplicate",
        "review",
        "same_revision",
        "session",
        "implementation_sha",
        "image_digest",
    ),
)
def test_malformed_selected_records_do_not_enter_scores(tmp_path, problem):
    source, base = _source(tmp_path)
    prepare(source, base=base)
    challenge = select("review", 2, base=base)["challenge_id"]
    records = []
    for i in (1, 2):
        ident = f"run-fresh-{i}"
        bind(challenge, i, ident, base=base)
        row = _run(ident, f"lab-bench-{10 + i}", [])
        row.update(
            session="current",
            implementation_sha="a" * 40,
            image_digest="sha256:" + "1" * 64,
        )
        records.append(row)
    if problem == "foreign_session":
        records[0]["session"] = "other"
    elif problem == "linked":
        records[0]["detail"]["extra_tests"] = {"status": "incomplete", "rules": []}
    elif problem == "different_build":
        records[0]["implementation_sha"] = "b" * 40
    elif problem == "same_revision":
        records[0]["revision"] = records[0]["detail"]["revision"] = records[1][
            "revision"
        ]
    elif problem == "review":
        records[0]["detail"]["review_required"] = True
    elif problem in ("session", "implementation_sha", "image_digest"):
        records[0]["detail"][problem] = "contradiction"
    else:
        records.append(records[1])
    path = tmp_path / "records.json"
    _write(path, records)
    with pytest.raises(ValueError):
        record(challenge, path, base=base)
    assert not (base / "private" / challenge / "predictions.private.json").exists()


def test_modified_predictions_block_score_release(tmp_path):
    source, base = _source(tmp_path)
    prepare(source, base=base)
    challenge = select("trial", 1, base=base)["challenge_id"]
    bind(challenge, 1, "run-first", base=base)
    records = tmp_path / "records.json"
    _write(records, [_run("run-first", "lab-bench-15", [])])
    record(challenge, records, base=base)
    path = base / "private" / challenge / "predictions.private.json"
    data = json.loads(path.read_text())
    data["actual_results"][0]["run_id"] = "run-elsewhere"
    _write(path, data)
    with pytest.raises(ValueError, match="bindings"):
        finalize(challenge, base=base)
    assert (
        json.loads((base / "public" / "public.json").read_text())["scorecard"] is None
    )
