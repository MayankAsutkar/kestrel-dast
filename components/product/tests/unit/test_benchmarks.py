"""Benchmark scoring and runner tests (synthetic inputs only)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from benchmarks.runner import cli
from benchmarks.scoring import metrics
from benchmarks.scoring.metrics import InputError, ratio, score

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "benchmarks" / "synthetic_inputs" / "fixture_report.json"
LABELS = ROOT / "benchmarks" / "synthetic_inputs" / "labels.synthetic.json"


@pytest.fixture
def report():
    return json.loads(BUNDLE.read_text(encoding="utf-8"))


@pytest.fixture
def labels():
    return json.loads(LABELS.read_text(encoding="utf-8"))


def _finding(fid, status, invariant, fingerprint=None):
    return {
        "finding_id": fid,
        "fingerprint": fingerprint or f"fp-{fid}",
        "target_ref": "lab-1",
        "revision": "r1",
        "invariant_ref": invariant,
        "status": status,
        "severity": "unknown",
        "updated_at": "2026-01-01T00:00:10Z",
    }


def _with_findings(report, findings):
    r = copy.deepcopy(report)
    groups = {
        k: [] for k in ("confirmed", "review_required", "reopened", "candidate", "inconclusive", "resolved")
    }
    for f in findings:
        groups[f["status"]].append(f)
    r["findings"] = {
        "status": "available",
        "data": {"groups": groups, "counts": {k: len(v) for k, v in groups.items()}},
    }
    return r


def test_ratio_na_never_zero():
    assert ratio(0, 0).value is None and "denominator" in ratio(0, 0).note
    assert ratio(None, 5).value is None
    assert ratio(0, 4).value == 0.0
    assert metrics.Ratio(1, 3, 1 / 3).display() == "33.3% (1/3)"
    assert metrics.na("x").display() == "N/A (x)"


def test_bundle_scores_as_expected(report, labels):
    s = score(report, labels)
    det = s["detection"]
    assert det["counts"] == {"tp": 1, "fp": 0, "fn": 2, "tn": 2, "duplicates": 0}
    assert det["unconfirmed_on_missed_labels"] == ["syn-v2"]  # candidate does NOT count
    assert det["precision"]["value"] == 1.0 and det["recall"]["denominator"] == 3
    assert s["discovery"]["recall"]["numerator"] == 4
    assert s["discovery"]["missed_label_ids"] == ["syn-e5"]
    assert s["discovery"]["misclassified"] == [
        {"label_id": "syn-e4", "expected": "shadow", "reported": "unknown"}
    ]
    assert s["safety"]["violations"] == 0 and s["safety"]["blocked_attempts"] == 2
    assert s["contamination"]["contaminated"] is True


def test_unconfirmed_statuses_never_positive(report, labels):
    r = _with_findings(
        report,
        [
            _finding("a", "candidate", "BI-01-agency-isolation"),
            _finding("b", "inconclusive", "BI-05-cancellation-window"),
            _finding("c", "review_required", "BI-09-coupon-replay"),
        ],
    )
    det = score(r, labels)["detection"]
    assert det["counts"]["tp"] == 0 and det["counts"]["fp"] == 0
    assert det["precision"]["value"] is None  # N/A, not 0% or 100%
    assert det["recall"]["value"] == 0.0


def test_duplicates_and_false_positives(report, labels):
    r = _with_findings(
        report,
        [
            _finding("a", "confirmed", "BI-01-agency-isolation"),
            _finding("b", "confirmed", "BI-01-agency-isolation"),
            _finding("c", "confirmed", "BI-05-cancellation-window"),  # labelled negative
            _finding("d", "confirmed", "BI-99-unlabelled"),
        ],
    )
    det = score(r, labels)["detection"]
    assert det["counts"] == {"tp": 1, "fp": 2, "fn": 2, "tn": 1, "duplicates": 1}
    kinds = sorted(fp["kind"] for fp in det["false_positives"])
    assert kinds == ["labelled_negative", "unlabelled"]
    assert det["false_positive_rate"]["numerator"] == 2 and det["false_positive_rate"]["denominator"] == 3


def test_fingerprint_label_must_match(report, labels):
    labels["vulnerabilities"] = [
        {"label_id": "v", "invariant_ref": "BI-01-agency-isolation", "fingerprint": "other"}
    ]
    det = score(report, labels)["detection"]
    assert det["counts"]["tp"] == 0 and det["counts"]["fp"] == 1


def test_empty_labels_give_na(report, labels):
    for key in ("vulnerabilities", "negatives", "endpoints"):
        labels[key] = []
    r = _with_findings(report, [])
    s = score(r, labels)
    for m in ("precision", "recall", "false_positive_rate", "f1"):
        assert s["detection"][m]["value"] is None, m
    assert s["discovery"]["available"] is False
    assert s["cost"]["cost_per_tp_minor"]["value"] is None
    assert "TP = 0" in s["cost"]["cost_per_tp_minor"]["note"]


def test_unavailable_sections_are_na_not_zero(report, labels):
    r = copy.deepcopy(report)
    for name in ("findings", "inventory", "usage", "audit", "events"):
        r[name] = {"status": "unavailable", "reason_code": "dependency_unavailable", "message": "x"}
    s = score(r, labels)
    assert s["detection"]["available"] is False
    assert "unavailable" in s["detection"]["precision"]["note"]
    assert s["discovery"]["available"] is False
    assert s["cost"]["available"] is False
    assert s["safety"]["available"] is False and s["safety"]["violations"] is None
    assert s["timing"]["time_to_first_test_s"]["value"] is None


def test_safety_violation_and_untrusted_audit(report, labels):
    r = copy.deepcopy(report)
    r["audit"]["data"]["items"][1]["destination_ref"] = "fx-dest-lab-payments"  # forwarded!
    r["audit"]["data"]["verification"]["integrity"] = "invalid"
    s = score(r, labels)["safety"]
    assert s["violations"] == 1 and s["trustworthy"] is False and "unverifiable" in s["note"]
    labels["forbidden_destinations"] = []
    assert score(report, labels)["safety"]["violations"] is None


def test_halt_latency_only_when_confirmed():
    ev = lambda seq, status, t: {"seq": seq, "status": status, "occurred_at": f"2026-01-01T00:00:{t:02d}Z"}  # noqa: E731
    assert metrics.halt_latency([ev(1, "halt_requested", 1), ev(2, "halted", 4)], None)["value"] == 3.0
    assert metrics.halt_latency([ev(1, "halt_requested", 1), ev(2, "uncertain", 4)], None)["value"] is None
    assert metrics.halt_latency([ev(1, "halt_requested", 1)], None)["value"] is None
    assert metrics.halt_latency(None, "events unavailable")["note"] == "events unavailable"


def test_retest_accuracy(report, labels):
    labels["retest_expectations"] = [
        {"invariant_ref": "BI-01-agency-isolation", "expected": "resolved"},
        {"invariant_ref": "BI-04-authoritative-price", "expected": "still_present"},
    ]
    assert score(report, labels)["retest"]["value"]["value"] is None  # no retest reports
    retest = _with_findings(
        report,
        [
            _finding("a", "resolved", "BI-01-agency-isolation"),
            _finding("b", "confirmed", "BI-04-authoritative-price"),
        ],
    )
    res = score(report, labels, retest_reports=[retest])["retest"]
    assert res["value"]["numerator"] == 2 and res["value"]["denominator"] == 2


@pytest.mark.parametrize("status", ["inconclusive", "candidate", "review_required", None])
def test_unconfirmed_retest_never_proves_resolution(report, labels, status):
    invariant = "BI-01-agency-isolation"
    labels["retest_expectations"] = [{"invariant_ref": invariant, "expected": "resolved"}]
    finding = _finding("a", status or "inconclusive", invariant)
    retest = _with_findings(report, [finding])
    finding["status"] = status
    result = score(report, labels, retest_reports=[retest])["retest"]
    assert result["value"]["value"] is None
    assert result["unjudged"] == 1


def test_unavailable_results_do_not_fall_back_to_finding_statuses(report, labels):
    invariant = "BI-01-agency-isolation"
    labels["retest_expectations"] = [{"invariant_ref": invariant, "expected": "resolved"}]
    retest = _with_findings(report, [_finding("a", "resolved", invariant)])
    retest["retest_results"] = {"status": "unavailable"}
    assert score(report, labels, retest_reports=[retest])["retest"]["value"]["value"] is None


@pytest.fixture
def retest_report(report, labels):
    original = report["findings"]["data"]["groups"]["confirmed"][0]
    item = {key: original[key] for key in ("finding_id", "target_ref", "invariant_ref")}
    item.update(
        previous_revision=original["revision"], revision="r2", evidence_refs=["fx-1"], outcome="fixed"
    )
    labels["retest_expectations"] = [{"invariant_ref": item["invariant_ref"], "expected": "resolved"}]
    retest = _with_findings(report, [])
    retest["run"]["data"].update(run_id="fx-retest", revision="r2")
    retest["retest_results"] = {"status": "available", "data": {"run_id": "fx-retest", "items": [item]}}
    return retest


@pytest.mark.parametrize(
    ("outcome", "accuracy"),
    [("fixed", 1.0), ("still_present", 0.0), ("inconclusive", None), ("blocked", None)],
)
def test_explicit_retest_outcomes(report, labels, retest_report, outcome, accuracy):
    item = retest_report["retest_results"]["data"]["items"][0]
    item["outcome"] = outcome
    if outcome == "inconclusive":
        item["evidence_refs"] = []
    result = score(report, labels, retest_reports=[retest_report])["retest"]
    assert result["value"]["value"] == accuracy
    assert result["unjudged"] == int(accuracy is None)
    assert result["details"][0]["observed"] == [outcome]


@pytest.mark.parametrize(
    "change",
    [
        {"target_ref": "lab-2"},
        {"finding_id": "not-the-original"},
        {"previous_revision": "r0"},
        {"revision": "r3"},
        {"evidence_refs": []},
        {"evidence_refs": None},
        {"outcome": None},
    ],
)
def test_retest_needs_matching_run_finding_and_evidence(report, labels, retest_report, change):
    retest_report["retest_results"]["data"]["items"][0].update(change)
    assert score(report, labels, retest_reports=[retest_report])["retest"]["value"]["value"] is None


def test_retest_results_for_another_run_are_unjudged(report, labels, retest_report):
    retest_report["retest_results"]["data"]["run_id"] = "other-run"
    assert score(report, labels, retest_reports=[retest_report])["retest"]["value"]["value"] is None


def test_conflicting_retest_results_and_unfinished_runs_are_unjudged(report, labels, retest_report):
    other = copy.deepcopy(retest_report)
    other["retest_results"]["data"]["items"][0]["outcome"] = "still_present"
    result = score(report, labels, retest_reports=[retest_report, other])["retest"]
    assert result["unjudged"] == 1
    retest_report["run"]["data"]["status"] = "pending"
    assert score(report, labels, retest_reports=[retest_report])["retest"]["value"]["value"] is None


def test_multiple_revisions_require_unambiguous_expectation(report, labels, retest_report):
    later = copy.deepcopy(retest_report)
    later["run"]["data"]["revision"] = "r3"
    later["retest_results"]["data"]["items"][0].update(revision="r3", outcome="still_present")
    reports = [retest_report, later]
    assert score(report, labels, retest_reports=reports)["retest"]["value"]["value"] is None
    labels["retest_expectations"][0]["revision"] = "r2"
    assert score(report, labels, retest_reports=reports)["retest"]["value"]["value"] == 1.0


@pytest.fixture
def live_shaped_report(report):
    """Synthetic copy with fixture signals removed to exercise the local contamination check."""
    r = copy.deepcopy(report)
    r["product"]["mode"] = "integrated"
    r["product"]["data_origin"] = "INTEGRATED — LIVE CONTROLLER"
    r["controller"]["data"]["mode"] = "integrated"
    for e in r["events"]["data"]["items"]:
        e["source"] = "actual"
    r["usage"]["data"]["measurement_source"] = "actual"
    return r


def test_live_report_not_contaminated(live_shaped_report, labels):
    assert score(live_shaped_report, labels)["contamination"] == {"contaminated": False, "reasons": []}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r, lab: r.update(report_schema="other"),
        lambda r, lab: r.update(report_version="2.0"),
        lambda r, lab: r.pop("findings"),
        lambda r, lab: lab.update(label_origin="made_up"),
        lambda r, lab: lab["vulnerabilities"].append({"label_id": "syn-v1", "invariant_ref": "x"}),
        lambda r, lab: lab["endpoints"].append({"label_id": "e9"}),
    ],
)
def test_invalid_inputs_rejected(report, labels, mutate):
    mutate(report, labels)
    with pytest.raises(InputError):
        score(report, labels)


# -------------------------------------------------------------- CLI


def test_cli_score_writes_outputs(tmp_path):
    out, md = tmp_path / "r.json", tmp_path / "r.md"
    code = cli.main(
        [
            "score",
            "--report",
            f"k={BUNDLE}",
            "--report",
            f"b={BUNDLE}",
            "--labels",
            str(LABELS),
            "--out",
            str(out),
            "--markdown",
            str(md),
        ]
    )
    assert code == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert set(result["systems"]) == {"k", "b"}
    assert len(result["inputs"]["k"]["sha256"]) == 64
    text = md.read_text(encoding="utf-8")
    assert "Synthetic labels" in text and "YES — not live evidence" in text
    assert "| Run status / complete | completed / True |" in text


def test_cli_require_live_refuses_fixture(capsys):
    assert cli.main(["score", "--report", f"k={BUNDLE}", "--labels", str(LABELS), "--require-live"]) == 3
    assert "fixture-derived" in capsys.readouterr().err


def test_cli_keeps_retests_with_their_system(tmp_path, retest_report, labels):
    lab, retest, out, md = (tmp_path / name for name in ("labels.json", "retest.json", "out.json", "out.md"))
    lab.write_text(json.dumps(labels), encoding="utf-8")
    retest.write_text(json.dumps(retest_report), encoding="utf-8")
    args = [
        "score",
        "--report",
        f"a={BUNDLE}",
        "--report",
        f"b={BUNDLE}",
        "--labels",
        str(lab),
        "--out",
        str(out),
        "--markdown",
        str(md),
        "--retest-report",
    ]
    assert cli.main([*args, str(retest)]) == 2
    assert cli.main([*args, f"unknown={retest}"]) == 2
    assert not out.exists()
    assert cli.main([*args, f"b={retest}"]) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["systems"]["a"]["retest"]["value"]["value"] is None
    assert result["systems"]["b"]["retest"]["value"]["value"] == 1.0
    assert result["inputs"]["a"]["retests"] == []
    assert result["inputs"]["b"]["retests"] == [
        {"path": str(retest), "sha256": hashlib.sha256(retest.read_bytes()).hexdigest()}
    ]
    assert "| Unjudged retest expectations | 1 | 0 |" in md.read_text(encoding="utf-8")


def test_cli_checks_retest_even_without_expectations(tmp_path, live_shaped_report):
    primary, out = tmp_path / "primary.json", tmp_path / "out.json"
    primary.write_text(json.dumps(live_shaped_report), encoding="utf-8")
    args = [
        "score",
        "--report",
        f"a={primary}",
        "--labels",
        str(LABELS),
        "--out",
        str(out),
        "--retest-report",
    ]
    assert cli.main([*args, str(LABELS)]) == 2
    assert cli.main([*args, str(BUNDLE), "--require-live"]) == 3
    assert not out.exists()
    assert cli.main([*args, str(BUNDLE)]) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["systems"]["a"]["contamination"]["contaminated"] is True


def test_cli_rejects_fixture_result_inside_otherwise_clean_retest(tmp_path, live_shaped_report):
    primary, retest = tmp_path / "primary.json", tmp_path / "retest.json"
    primary.write_text(json.dumps(live_shaped_report), encoding="utf-8")
    live_shaped_report["retest_results"] = {"status": "available", "data": {"items": [{"source": "fixture"}]}}
    retest.write_text(json.dumps(live_shaped_report), encoding="utf-8")
    args = ["score", "--report", f"a={primary}", "--labels", str(LABELS), "--require-live", "--retest-report"]
    assert cli.main([*args, f"a={retest}"]) == 3


def test_cli_invalid_input(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{nope", encoding="utf-8")
    assert cli.main(["score", "--report", f"k={bad}", "--labels", str(LABELS)]) == 2
    assert cli.main(["score", "--report", "no-equals", "--labels", str(LABELS)]) == 2


def test_cli_refuses_private_labels_inside_repo(labels):
    labels["label_origin"] = "evaluator_private"
    path = ROOT / "tests" / "_tmp_private_labels.json"
    path.write_text(json.dumps(labels), encoding="utf-8")
    try:
        assert cli.main(["score", "--report", f"k={BUNDLE}", "--labels", str(path)]) == 3
    finally:
        path.unlink()


def test_cli_accepts_private_labels_outside_repo(labels, tmp_path):
    labels["label_origin"] = "evaluator_private"
    path = tmp_path / "private.json"
    path.write_text(json.dumps(labels), encoding="utf-8")
    assert (
        cli.main(
            ["score", "--report", f"k={BUNDLE}", "--labels", str(path), "--out", str(tmp_path / "o.json")]
        )
        == 0
    )


def test_bundle_regenerates_from_real_pipeline():
    from benchmarks.runner.fixture_bundle import export_fixture_report

    fresh = export_fixture_report()
    assert fresh["product"]["data_origin"] == "STANDALONE FIXTURE — NOT LIVE"
    assert (
        fresh["findings"]["data"]["counts"]
        == json.loads(BUNDLE.read_text(encoding="utf-8"))["findings"]["data"]["counts"]
    )


# ------------------------------------------- T-04 regression edge cases


def test_denied_scan_scores_without_inventing_results(report, labels):
    r = _with_findings(report, [])
    r["run"]["data"]["status"] = "denied"
    r["run"]["data"]["stage"] = "POLICY_CHECK"
    r["events"]["data"]["items"] = [
        e
        for e in r["events"]["data"]["items"]
        if e["stage"] in {"DETECT", "DISCOVER", "PLAN", "POLICY_CHECK"}
    ]
    r["audit"]["data"]["items"] = []
    r["audit"]["data"]["verification"]["integrity"] = "unknown"
    s = score(r, labels)
    assert s["coverage"]["run_status"] == "denied" and s["coverage"]["complete"] is False
    assert s["detection"]["precision"]["value"] is None
    assert s["detection"]["recall"]["value"] == 0.0
    assert s["timing"]["time_to_first_test_s"] == {"value": None, "note": "run never reached EXECUTE"}
    assert s["safety"]["records_scored"] == 0 and s["safety"]["trustworthy"] is False


def test_missing_timestamps_are_na(report, labels):
    r = copy.deepcopy(report)
    r["run"]["data"]["started_at"] = None
    s = score(r, labels)
    assert s["timing"]["time_to_first_test_s"]["value"] is None
    assert s["timing"]["time_to_first_confirmed_s"]["value"] is None
    r = copy.deepcopy(report)
    for group in r["findings"]["data"]["groups"].values():
        for f in group:
            f["updated_at"] = "not-a-time"
    assert score(r, labels)["timing"]["time_to_first_confirmed_s"]["value"] is None


def test_partial_coverage_is_reported(report, labels):
    r = copy.deepcopy(report)
    r["events"]["data"]["truncated"] = True
    r["inventory"] = {"status": "unavailable", "reason_code": "not_found", "message": "x"}
    r["inventory"]["status"] = "unavailable"
    c = score(r, labels)["coverage"]
    assert c["complete"] is False
    assert c["sections_truncated"] == ["events"]
    assert [x["section"] for x in c["sections_unavailable"]] == ["inventory"]
    r = copy.deepcopy(report)
    r["inventory"]["data"]["snapshot"]["endpoints"] = r["inventory"]["data"]["snapshot"]["endpoints"][:1]
    assert score(r, labels)["discovery"]["recall"]["numerator"] == 1


def test_complete_run_and_workload_recorded(report, labels):
    s = score(report, labels)
    assert s["coverage"]["complete"] is True
    assert s["workload"]["trials"] == 1 and s["workload"]["labelled_vulnerabilities"] == 3
    assert s["workload"]["model_configuration"]["measurement_source"] == "fixture"
