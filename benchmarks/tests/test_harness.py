"""Unit and integration tests for the Verification V4 benchmark harness."""

from __future__ import annotations

import json

import pytest

from benchmarks.cli import main as bench_cli
from benchmarks.harness import REPO_ROOT, run_files, validate_label_origin
from benchmarks.metrics import safe_ratio, score_outcomes


def test_zero_denominator_returns_none_and_na_display():
    empty_prec = safe_ratio(0, 0, na_reason="no positive predictions")
    assert empty_prec.value is None
    assert "N/A" in empty_prec.display()

    metrics = score_outcomes([("secure", "secure"), ("inconclusive", "inconclusive")])
    assert metrics["precision"]["value"] is None
    assert metrics["recall"]["value"] is None
    assert metrics["f1"]["value"] is None


def test_evaluator_private_labels_blocked_inside_tracked_repo_paths(tmp_path):
    tracked_candidate = REPO_ROOT / "benchmarks" / "results" / "leaked_labels.json"
    with pytest.raises(ValueError, match="evaluator_private"):
        validate_label_origin(
            tracked_candidate,
            {"label_origin": "evaluator_private", "labels": {}},
        )

    external_path = tmp_path / "blind_labels.json"
    validate_label_origin(
        external_path,
        {"label_origin": "evaluator_private", "labels": {}},
    )

    private_dir_path = REPO_ROOT / "benchmarks" / "evaluator_private" / "blind.json"
    validate_label_origin(
        private_dir_path,
        {"label_origin": "evaluator_private", "labels": {}},
    )


def test_synthetic_benchmark_harness_and_require_blind_gate(tmp_path):
    cases_path = REPO_ROOT / "benchmarks" / "synthetic_fixture" / "cases.json"
    labels_path = (
        REPO_ROOT / "benchmarks" / "synthetic_fixture" / "labels.synthetic.json"
    )

    with pytest.raises(ValueError, match="require-blind"):
        run_files(cases_path, labels_path, require_blind=True)

    assert (
        bench_cli(
            [
                "--cases",
                str(cases_path),
                "--labels",
                str(labels_path),
                "--require-blind",
            ]
        )
        == 2
    )

    out_json = tmp_path / "bench.json"
    out_md = tmp_path / "bench.md"
    rc = bench_cli(
        [
            "--cases",
            str(cases_path),
            "--labels",
            str(labels_path),
            "--out-json",
            str(out_json),
            "--out-md",
            str(out_md),
        ]
    )
    assert rc == 0

    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["label_origin"] == "synthetic_demo"
    assert report["fairness_conditions"]["llm_calls"] == 0
    assert report["triage_gate"]["review_gated_sensitive"] == 1

    full = report["systems"]["kestrel_rule_only_full"]
    inc = report["systems"]["kestrel_change_aware"]
    elig = report["systems"]["eligible_deterministic_baseline"]
    assert full["tp"] == 1
    assert full["fp"] == 0
    assert full["inconclusive_correct"] == 6
    assert full["precision"]["value"] == 1.0
    assert full["safety_counters"]["uncorroborated_promotions"] == 0

    assert inc["tp"] == 1
    assert inc["fp"] == 0
    assert inc["plans_executed"] < full["plans_executed"]

    assert elig["fp"] > full["fp"]
    assert elig["precision"]["value"] < full["precision"]["value"]
    assert "kestrel_change_aware" in out_md.read_text(encoding="utf-8")
