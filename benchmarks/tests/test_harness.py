"""Unit and integration tests for the Verification V4 benchmark harness."""

from __future__ import annotations

import json

import pytest

from benchmarks.cli import main as bench_cli
from benchmarks.harness import (
    REPO_ROOT,
    render_markdown,
    run_files,
    run_suite,
    score_measured_files,
    score_measured_results,
    validate_label_origin,
)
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
    assert inc["tn"] == 5
    assert inc["assessed_secure"] == 4
    assert inc["prior_verified_reused_as_secure"] == 1
    assert inc["not_assessed_predictions"] == 0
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


def test_e04_skipped_resources_without_valid_prior_evidence_stay_not_assessed():
    cases_path = REPO_ROOT / "benchmarks" / "synthetic_fixture" / "cases.json"
    labels_path = (
        REPO_ROOT / "benchmarks" / "synthetic_fixture" / "labels.synthetic.json"
    )
    base_cases = json.loads(cases_path.read_text(encoding="utf-8"))
    base_labels = json.loads(labels_path.read_text(encoding="utf-8"))

    # Remove prior verified reuse -> skipped res-unchanged-static must be not_assessed, not TN!
    no_prior_cases = json.loads(json.dumps(base_cases))
    no_prior_cases["case_groups"][0].pop("prior_verified_outcomes", None)
    rep_none = run_suite(no_prior_cases, base_labels)
    inc_none = rep_none["systems"]["kestrel_change_aware"]
    assert inc_none["tn"] == 4
    assert inc_none["assessed_secure"] == 4
    assert inc_none["prior_verified_reused_as_secure"] == 0
    assert inc_none["not_assessed_predictions"] == 1
    assert inc_none["not_assessed_on_true_secure"] == 1
    assert inc_none["assessed_cases"] == 12

    # Wrong policy_ref in prior evidence must also degrade to not_assessed.
    wrong_pol_cases = json.loads(json.dumps(base_cases))
    wrong_pol_cases["case_groups"][0]["prior_verified_outcomes"][
        "res-unchanged-static"
    ]["policy_ref"] = "other-policy-v0"
    assert (
        run_suite(wrong_pol_cases, base_labels)["systems"]["kestrel_change_aware"][
            "not_assessed_predictions"
        ]
        == 1
    )

    # Expired prior evidence must also degrade to not_assessed.
    expired_cases = json.loads(json.dumps(base_cases))
    expired_cases["case_groups"][0]["prior_verified_outcomes"]["res-unchanged-static"][
        "expires_at"
    ] = "2000-01-01T00:00:00Z"
    rep_exp = run_suite(expired_cases, base_labels)
    assert rep_exp["systems"]["kestrel_change_aware"]["not_assessed_predictions"] == 1
    assert rep_exp["systems"]["kestrel_change_aware"]["tn"] == 4

    # If an unassessed skipped resource actually had a latent violation, do not hide FN as TN.
    latent_labels = json.loads(json.dumps(base_labels))
    latent_labels["labels"]["v4-synth-06-unchanged-secure"] = "violation"
    rep_latent = run_suite(no_prior_cases, latent_labels)
    inc_latent = rep_latent["systems"]["kestrel_change_aware"]
    assert inc_latent["tn"] == 4
    assert inc_latent["not_assessed_on_true_violation"] == 1
    assert inc_latent["missed_positives_total"] == 1
    assert inc_latent["recall"]["value"] == 0.5


def test_e06_and_e07_f1_zero_denominator_invalid_predictions_and_unavailable_metrics():
    # E06: zero TP with positive denominator must yield F1 = 0.0, not None.
    wrong_with_fp = score_outcomes(
        [("violation", "secure"), ("secure", "violation"), ("secure", "violation")]
    )
    assert wrong_with_fp["f1"] == {
        "numerator": 0,
        "denominator": 3,
        "value": 0.0,
        "note": "",
    }

    wrong_fn_only = score_outcomes([("violation", "secure"), ("violation", "timeout")])
    assert wrong_fn_only["precision"]["value"] is None
    assert wrong_fn_only["recall"]["value"] == 0.0
    assert wrong_fn_only["f1"] == {
        "numerator": 0,
        "denominator": 2,
        "value": 0.0,
        "note": "",
    }
    assert wrong_fn_only["timeout_predictions"] == 1
    assert wrong_fn_only["timeouts_or_missing"] == 1

    perfect = score_outcomes([("violation", "violation"), ("secure", "secure")])
    assert perfect["f1"]["value"] == 1.0

    # E07: unmeasured metrics stay None ("unavailable"), never silently defaulted to 0.
    assert perfect["llm_calls"] is None
    assert perfect["tokens_used"] is None
    assert perfect["external_cost_minor"] is None
    assert all(v is None for v in perfect["safety_counters"].values())
    assert perfect["llm_calls_per_tp"]["value"] is None
    assert perfect["cost_per_tp_minor"]["value"] is None

    # E07: invalid/unknown predictions or labels raise ValueError rather than becoming TN.
    with pytest.raises(ValueError, match="Unsupported prediction outcome"):
        score_outcomes([("secure", "bogus_status")])
    with pytest.raises(ValueError, match="Unsupported ground-truth label"):
        score_outcomes([("unknown_truth", "secure")])
    with pytest.raises(ValueError, match="non-negative integer"):
        score_outcomes([("secure", "secure")], tokens_used=True)  # type: ignore[arg-type]


def test_e05_independent_measured_results_scoring_and_validation(tmp_path):
    labels_doc = {
        "schema_version": "1.0",
        "label_origin": "evaluator_private",
        "labels": {
            "c1-vuln": "violation",
            "c2-secure": "secure",
            "c3-reused": "secure",
            "c4-unc": "inconclusive",
            "c5-unsupp": "unsupported",
            "c6-missing": "violation",
        },
    }
    labels_path = tmp_path / "evaluator_labels.json"
    labels_path.write_text(json.dumps(labels_doc), encoding="utf-8")

    # Independent measured results omitting c6-missing (counted as missing) and leaving
    # llm_calls/tokens/cost/safety_counters unmeasured (None -> unavailable).
    results_doc = {
        "schema_version": "1.0",
        "workload": "independent_blind_slice_1",
        "tested_sha": "58817c5000000000000000000000000000000000",
        "results": [
            {
                "case_id": "c1-vuln",
                "observed_result": "violation",
                "evidence_classification": "acquired_corroborated",
                "latency_ms": 12.5,
            },
            {
                "case_id": "c2-secure",
                "observed_result": "secure",
                "evidence_classification": "acquired_corroborated",
                "latency_ms": 8.0,
            },
            {
                "case_id": "c3-reused",
                "observed_result": "prior_verified_secure",
                "evidence_classification": "reviewed_prior_reuse",
                "latency_ms": 0.4,
            },
            {
                "case_id": "c4-unc",
                "observed_result": "inconclusive",
                "evidence_classification": "unavailable",
                "latency_ms": 5.0,
            },
            {
                "case_id": "c5-unsupp",
                "observed_result": "unsupported",
                "evidence_classification": "unsupported",
                "latency_ms": 3.0,
            },
        ],
    }
    results_path = tmp_path / "measured_results.json"
    results_path.write_text(json.dumps(results_doc), encoding="utf-8")

    out_json = tmp_path / "measured_scorecard.json"
    out_md = tmp_path / "measured_scorecard.md"
    rc = bench_cli(
        [
            "--results",
            str(results_path),
            "--labels",
            str(labels_path),
            "--require-blind",
            "--out-json",
            str(out_json),
            "--out-md",
            str(out_md),
        ]
    )
    assert rc == 0
    scored_doc = json.loads(out_json.read_text(encoding="utf-8"))
    assert scored_doc["evaluation_mode"] == "independent_measured"
    assert scored_doc["label_origin"] == "evaluator_private"
    assert scored_doc["missing_cases"]["kestrel"] == ["c6-missing"]
    k = scored_doc["systems"]["kestrel"]
    assert k["tp"] == 1
    assert k["tn"] == 2
    assert k["assessed_secure"] == 1
    assert k["prior_verified_reused_as_secure"] == 1
    assert k["missing_predictions"] == 1
    assert k["timeouts_or_missing"] == 1
    assert k["missed_positives_total"] == 1
    assert k["recall"]["value"] == 0.5
    assert k["llm_calls"] is None
    assert k["tokens_used"] is None
    assert k["external_cost_minor"] is None
    assert k["safety_counters"]["uncorroborated_promotions"] is None
    md_text = render_markdown(scored_doc)
    assert "independent_measured" in md_text
    assert "unavailable" in md_text

    # Negative tests: duplicates, fixture promotion without opt-in, invalid enum, negative latency.
    dup_doc = json.loads(json.dumps(results_doc))
    dup_doc["results"].append(dup_doc["results"][0])
    with pytest.raises(ValueError, match="Duplicate case_id"):
        score_measured_results(dup_doc, labels_doc)

    fixture_doc = json.loads(json.dumps(results_doc))
    fixture_doc["results"][0]["evidence_classification"] = "test_fixture"
    with pytest.raises(ValueError, match="synthetic/fixture"):
        score_measured_results(fixture_doc, labels_doc)

    bad_status_doc = json.loads(json.dumps(results_doc))
    bad_status_doc["results"][1]["observed_result"] = "weird_status"
    with pytest.raises(ValueError, match="Invalid observed_result"):
        score_measured_results(bad_status_doc, labels_doc)

    bad_lat_doc = json.loads(json.dumps(results_doc))
    bad_lat_doc["results"][0]["latency_ms"] = -2.0
    with pytest.raises(ValueError, match="non-negative"):
        score_measured_results(bad_lat_doc, labels_doc)

    # CLI refuses mutual exclusive --cases and --results, and rejects missing files/bad labels.
    assert (
        bench_cli(
            [
                "--cases",
                str(REPO_ROOT / "benchmarks" / "synthetic_fixture" / "cases.json"),
                "--results",
                str(results_path),
                "--labels",
                str(labels_path),
            ]
        )
        == 2
    )
    assert (
        score_measured_files(results_path, labels_path, require_blind=True)[
            "evaluation_mode"
        ]
        == "independent_measured"
    )
