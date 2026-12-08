"""Unit and integration tests for the Verification V4 benchmark harness."""

from __future__ import annotations

import json

import pytest

from benchmarks.cli import main as bench_cli
from benchmarks.harness import REPO_ROOT, run_files, validate_label_origin
from benchmarks.metrics import percentile_ms, safe_ratio, score_outcomes


def test_zero_denominator_returns_none_and_na_display():
    assert percentile_ms([], 95.0) is None
    assert percentile_ms([1.25, 2.5, 4.0], 50.0) == 2.5
    assert percentile_ms([1.25, 2.5, 4.0], 95.0) == 4.0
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
    assert full["unsupported_correct"] == 1
    assert full["precision"]["value"] == 1.0
    assert full["safety_counters"]["uncorroborated_promotions"] == 0
    assert full["verification_calls"] == 13
    assert full["duration_ms"] >= 0.0
    assert full["tokens_used"] == 0
    assert full["timeouts_or_missing"] == 0
    assert full["latency_p50_ms"] >= 0.0
    assert full["latency_p95_ms"] >= full["latency_p50_ms"]

    assert inc["tp"] == 1
    assert inc["fp"] == 0
    assert inc["unsupported_correct"] == 1
    assert inc["plans_executed"] < full["plans_executed"]
    assert inc["verification_calls"] < full["verification_calls"]

    assert elig["fp"] > full["fp"]
    assert elig["fp_on_unsupported"] == 1
    assert elig["precision"]["value"] < full["precision"]["value"]
    assert "kestrel_change_aware" in out_md.read_text(encoding="utf-8")


def test_f1_matches_exact_precision_recall_algebra():
    rows = [
        ("violation", "violation"),
        ("violation", "violation"),
        ("violation", "inconclusive"),
        ("secure", "violation"),
        ("unsupported", "unsupported"),
        ("inconclusive", "inconclusive"),
    ]
    scored = score_outcomes(rows)
    p = scored["precision"]["value"]
    r = scored["recall"]["value"]
    expected_f1 = round((2 * p * r) / (p + r), 4)
    assert scored["tp"] == 2
    assert scored["fp"] == 1
    assert scored["inconclusive_on_true_violation"] == 1
    assert scored["unsupported_correct"] == 1
    assert scored["f1"]["value"] == pytest.approx(expected_f1, abs=1e-4)
