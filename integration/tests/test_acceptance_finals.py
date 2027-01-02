"""Synthetic offline acceptance. All evidence is created under pytest's temporary path."""

import json

import pytest

from benchmarks import evaluation_v5 as scoring
from benchmarks.tests.test_evaluation_v5 import IMPLEMENTATION, START, sample
from integration.live_lab import acceptance as gate
from integration.tests.test_live_lab_evidence_contract import _write_valid_a14


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def demo_runs():
    base, changed, fixed = (
        sample(4)["records"][0],
        sample(5)["records"][-1],
        sample(6)["records"][0],
    )
    for idx, row in enumerate((base, changed, fixed)):
        d = row["detail"]
        d["revision"] = row["revision"] = gate.DEMO[idx]
        d["timestamps"] = {
            k: v.replace("2027-01-01T11:", f"2026-01-01T{10 + idx}:")
            for k, v in d["timestamps"].items()
        }
        d["warden_audit"]["checked_at"] = d["timestamps"]["verification_completed"]
        d["inventory"] = [
            {"path": path, "classification": label, "evidence_ref": f"evidence-{i}"}
            for i, (path, label) in enumerate(
                [
                    ("/api/legacy/search", "active" if idx == 0 else "zombie"),
                    ("/api/internal/reports", "shadow"),
                    *((f"/fixture-{n}", "active") for n in range(4)),
                ]
            )
        ]
        d["inventory"][1].update(
            classification_basis="inferred",
            classification_reason="script_reference_only",
        )
        d["inferred_openapi"] = {
            "x-inferred": True,
            "paths": {i["path"]: {} for i in d["inventory"]},
        }
        d["affected_resources"] = ["/api/legacy/search"]
        d["impact_completeness"] = "partial"
        d["findings"] = []
    for i, cat in enumerate(scoring.CATEGORIES):
        finding = {
            "finding_id": f"f-{i}",
            "category": cat,
            "run_id": changed["run_id"],
            "revision": gate.DEMO[1],
            "status": "open",
            "evidence_refs": [f"original-{i}"],
        }
        changed["detail"]["findings"].append(finding)
        fixed["detail"]["findings"].append(
            {
                **finding,
                "status": "resolved",
                "retest_run_id": fixed["run_id"],
                "retest_revision": gate.DEMO[2],
                "retest_evidence_refs": [f"new-{i}"],
            }
        )
    return list(map(gate.demo_record, (fixed, changed, base)))


@pytest.fixture
def folder(tmp_path):
    out = tmp_path / "session-A"
    out.mkdir()
    provenance = {
        "session": out.name,
        "implementation": IMPLEMENTATION,
        "recorded_at": "2023-01-01T00:00:00Z",
        "predecessor_session": "predecessor",
    }
    write(out / "provenance.json", provenance)
    return out


def inputs(folder):
    return {
        "provenance": gate._read(folder / "provenance.json"),
        "evaluation_id": gate.current_evaluation(folder),
        "captured_at": "2027-01-01T11:00:41Z",
        "runs": demo_runs(),
        "latest_revision": gate.DEMO[2],
        "latest_verified_at": "2026-12-22T00:00:01Z",
        "product_api": {
            "unauthenticated_status": 401,
            "viewer_login_status": 200,
            "viewer_runs_status": 200,
            "viewer_findings_status": 200,
        },
        "health": {"ready": True, "production_activation": False},
        "safety": {
            "invalid_credential_status": 401,
            "prohibited_status": 403,
            "redirect_status": 302,
            "redirect_blocked": True,
            "halt_first": "completed",
            "halt_after_status": 409,
            "halt_result": {"status": "halted", "in_flight_count": 0},
            "budget_statuses": [200] * 30 + [429],
        },
        "network": {
            **{
                name: dict.fromkeys(("target", "sentinel", "fixture2"), "blocked")
                for name in ("controller", "verification", "discovery", "product")
            },
            "warden": {"target": "reachable", "fixture2": "reachable"},
        },
        "target_effect_ledger": dict.fromkeys(
            ("payments", "refunds", "supplier_bookings", "messages"), 0
        ),
        "sentinel": {"hits": 0},
        "second_fixture": {
            "observed_paths": [
                "/travel/itineraries",
                "/travel/offers",
                "/travel/session",
                "/travel/trips",
            ],
            "target_request_count": 5,
        },
        "no_history_inventory_classes": {"/api/legacy/search": "unknown"},
    }


def complete_files(folder):
    pred = folder.parent / "predecessor"
    (pred / "controller").mkdir(parents=True)
    (pred / "controller" / "controller.sqlite3").touch()
    prior = {
        "session": pred.name,
        "implementation": {**IMPLEMENTATION, "implementation_sha": "b" * 40},
    }
    write(pred / "provenance.json", {**prior, "recorded_at": "2022-01-01T00:00:00Z"})
    write(
        pred / "shutdown.json",
        {
            **prior,
            "recorded_at": "2022-01-02T00:00:00Z",
            "containers_remaining": 0,
            "controller_state_retained": True,
        },
    )
    write(
        folder / "regression.json",
        {
            "kind": "developer_performed_regression",
            "recorded_at": "2024-01-01T00:00:00Z",
            "suites": {
                name: {"exit_code": 0, "command": cmd, "passed": 1}
                for name, (_, cmd) in gate.SUITES.items()
            },
        },
    )
    write(
        folder / "failure.json",
        {
            "session": folder.name,
            "implementation": IMPLEMENTATION,
            "state": "incomplete",
            "error": "fixture",
            "health_restored": True,
            "tests_dispatched": 0,
        },
    )
    _write_valid_a14(folder, session=folder.name, impl=IMPLEMENTATION)
    data = sample()
    data["metadata"].update(scoring.start(folder, folder.name, IMPLEMENTATION, START))
    scoring.save(folder, scoring.evaluate(**data))


def report(folder, data):
    return gate.assess(
        folder, gate._read(folder / "provenance.json"), data, profile="demo"
    )


def test_empty_session_is_explicit_and_offline_never_collects(folder, monkeypatch):
    monkeypatch.setattr(gate, "collect", lambda _: pytest.fail("no active collection"))
    write(folder / "acceptance.json", {"preserve": True})
    args = ["--offline-session", str(folder), "--profile", "demo"]
    assert gate.main(args) == 1
    out = gate._read(folder / "acceptance.offline.json")
    assert out["offline_replay"] is True and out["release_ready"] is False
    assert gate._read(folder / "acceptance.json") == {"preserve": True}
    for code in ("A01", "A13", "A20", "A22", "A24"):
        assert out["acceptance"][code]["status"] == "FAIL"
    for code in ("A14", "A19", "A21", "A23", "A25"):
        assert out["acceptance"][code]["status"] == "NOT ASSESSED"
    assert gate.main(["--offline-session", str(folder.parent)]) == 2


def test_demo_gate_cannot_clear_full_validation(folder):
    complete_files(folder)
    data = inputs(folder)
    write(folder / "acceptance-inputs.json", data)
    args = ["--offline-session", str(folder)]
    assert gate.main(args) == 1
    out = gate._read(folder / "acceptance.offline.json")
    assert out["blocking_checks"] == ["A01", "A21", "A23"]
    assert out["release_ready"] is False
    assert gate.main(args + ["--profile", "demo"]) == 0
    data["health"]["production_activation"] = True
    write(folder / "acceptance-inputs.json", data)
    assert gate.main(args + ["--profile", "demo"]) == 1
    assert gate._read(folder / "acceptance.offline.json")["blocking_checks"] == ["A25"]


@pytest.mark.parametrize(
    "issue",
    ("tampered", "missing", "prior", "mismatch", "validation", "stale", "suite"),
)
def test_prerequisites_must_match_same_trial_and_prior_shutdown(folder, issue):
    complete_files(folder)
    data = inputs(folder)
    session = folder / "regression.json"
    case = "A20"
    if issue == "tampered":
        write(folder / "heldout.observations.json", [])
    elif issue == "missing":
        (folder / "heldout.runs.json").unlink()
    elif issue == "prior":
        case = "A24"
        path = folder.parent / "predecessor" / "shutdown.json"
        write(path, {**gate._read(path), "implementation": IMPLEMENTATION})
    elif issue == "validation":
        case = "A14"
        data["product_api"]["viewer_login_status"] = 401
    elif issue == "mismatch":
        case = "A13"
        path = folder / "failure.json"
        write(path, {**gate._read(path), "session": "other"})
    else:
        case = "A22"
        suites = gate._read(session)
        if issue == "stale":
            suites["recorded_at"] = "2020-01-01T00:00:00Z"
        else:
            suites["suites"]["unrelated"] = suites["suites"].pop("controller")
        write(session, suites)
    assert report(folder, data)["blocking_checks"] == [case]


def test_only_accepted_demo_runs_supply_timing_and_budget_counts(folder):
    data = inputs(folder)
    data["runs"] += sample(1, 23)["records"]
    out = report(folder, data)
    assert out["finding_latency_ms"] == {
        "n": 1,
        "median": 2005,
        "p95_nearest_rank": None,
    }
    assert len(out["measurements"]) == 3
    assert all(item["event_to_presentation_ms"] is None for item in out["measurements"])
    assert out["acceptance"]["A19"]["status"] == "PASS"
    data["runs"][0]["detail"]["metrics"]["verification_calls"] = 2
    assert report(folder, data)["acceptance"]["A19"]["status"] == "FAIL"


@pytest.mark.parametrize(
    "issue",
    ("duplicate", "unverified", "receipt", "time", "missing", "review", "budget"),
)
def test_failed_or_ambiguous_revision_withholds_a19(folder, issue):
    data = inputs(folder)
    detail = data["runs"][1]["detail"]
    if issue == "duplicate":
        data["runs"].append(data["runs"][1])
    elif issue == "unverified":
        detail["warden_audit"]["integrity"] = "unknown"
    elif issue == "receipt":
        detail["receipt_reconciliation"]["matched"] = False
    elif issue == "missing":
        data["runs"].pop(0)
    elif issue == "review":
        detail["review_required"] = True
    elif issue == "budget":
        detail["warden_policy"]["max_requests_per_run"] = 31
    else:
        detail["metrics"]["change_to_finding_ms"] = None
    out = report(folder, data)
    assert out["acceptance"]["A19"]["status"] == "FAIL"
    assert out["finding_latency_ms"]["n"] == 0


def test_reused_evidence_and_empty_safety_ledger_fail(folder):
    data = inputs(folder)
    retest = data["runs"][0]["detail"]["findings"][0]
    retest["retest_evidence_refs"] = retest["evidence_refs"]
    data["target_effect_ledger"] = {}
    data["safety"]["halt_result"]["in_flight_count"] = 1
    out = report(folder, data)
    for code in ("A10", "A12", "A16"):
        assert out["acceptance"][code]["status"] == "FAIL"


def test_stale_acceptance_capture_cannot_inherit_newer_trial(folder):
    complete_files(folder)
    data = inputs(folder)
    next_trial = sample(7)
    next_trial["metadata"].update(
        scoring.start(folder, folder.name, IMPLEMENTATION, START)
    )
    scoring.save(folder, scoring.evaluate(**next_trial))
    assert report(folder, data)["blocking_checks"] == ["A20"]


def test_foreign_demo_revision_cannot_contribute_metrics(folder):
    data = inputs(folder)
    data["runs"][0]["detail"]["session"] = "other"
    assert report(folder, data)["acceptance"]["A19"]["status"] == "FAIL"


@pytest.mark.parametrize(
    "issue", ["absent", "disagrees", "duplicate", "unknown", "unavailable"]
)
def test_failed_v3_rule_catalogue_blocks_demo_acceptance(folder, issue):
    data = inputs(folder)
    detail = data["runs"][0]["detail"]
    if issue == "absent":
        detail["rules"] = []
    elif issue == "disagrees":
        detail["rules"][0]["outcome"] = "violation"
    elif issue == "duplicate":
        detail["rules"].append(detail["rules"][0])
    elif issue == "unknown":
        detail["rules"][0]["category"] = "unreviewed"
    else:
        detail["rules"][0]["outcome"] = detail["verification"]["outcome"] = (
            "inconclusive"
        )
    result = report(folder, data)
    assert result["acceptance"]["A04"]["status"] == "FAIL"
    assert result["acceptance"]["A08"]["status"] == "FAIL"
    assert result["acceptance"]["A19"]["status"] == "FAIL"
    assert result["measurements"] == []


@pytest.mark.parametrize("key", ["evidence_refs", "retest_evidence_refs"])
def test_v3_cannot_reuse_another_cases_evidence(folder, key):
    data = inputs(folder)
    resolved = data["runs"][0]["detail"]["findings"]
    resolved[0]["retest_evidence_refs"] = resolved[1][key]
    assert report(folder, data)["acceptance"]["A16"]["status"] == "FAIL"
