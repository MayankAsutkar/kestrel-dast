"""Live-lab Controller rule catalogue: verdict records, evidence sets and configured budget."""

from __future__ import annotations

import importlib

import pytest

VERDICT_KEYS = (
    "outcome",
    "business_outcome",
    "auth_outcome",
    "exposure_outcome",
    "hygiene_outcome",
    "injection_outcome",
    "server_outcome",
)
# The evidence each finding has always cited; the catalogue must not change these sets.
ORIGINAL_EVIDENCE = {
    "access_control": ("cross_primary", "cross_summary"),
    "business_logic": (
        "fare_alice",
        "payment_alice",
        "refund_alice",
        "fare_bob",
        "payment_bob",
        "refund_bob",
    ),
    "authentication": ("me_bob", "me_expired"),
    "data_exposure": ("profile_alice", "profile_bob"),
    "api_hygiene": ("restricted_alice", "restricted_bob"),
    "injection": ("search_clean", "search_crafted"),
    "server_side": ("media_public", "media_internal"),
}


@pytest.fixture()
def controller(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("LAB_RUN_REQUEST_BUDGET", "30")
    import integration.live_lab.controller as module

    return importlib.reload(module)


def test_every_rule_has_reviewed_text_and_known_checks(controller):
    names = {test[0] for test in controller.TESTS}
    assert {rule["category"] for rule in controller.RULES} == set(ORIGINAL_EVIDENCE)
    for rule in controller.RULES:
        assert rule["verdict"] in VERDICT_KEYS
        for key in (
            "business_rule",
            "expected",
            "potential_impact",
            "severity_reason",
            "owner_team",
            "remediation",
            "title",
        ):
            assert rule[key].strip()
        assert rule["severity"] in {"critical", "high", "medium", "low"}
        assert set(rule["checks"]) | set(rule["controls"]) <= names
        assert rule["evidence"] == ORIGINAL_EVIDENCE[rule["category"]]
    by_category = {rule["category"]: rule for rule in controller.RULES}
    assert by_category["business_logic"]["severity"] == "critical"
    assert by_category["injection"]["severity"] == "medium"


def test_rule_verdicts_record_secure_and_violation_outcomes_with_evidence(controller):
    evidence = {name: f"ev-{name}" for name, *_ in controller.TESTS}
    verified = {key: "secure" for key in VERDICT_KEYS} | {
        "business_outcome": "violation",
        "business_reason": "refund_or_payment_invariant_broken",
        "statuses": {name: 200 for name in evidence},
    }
    verdicts = {v["category"]: v for v in controller.rule_verdicts(verified, evidence)}
    assert len(verdicts) == 7
    assert verdicts["business_logic"]["outcome"] == "violation"
    assert verdicts["business_logic"]["reason"] == "refund_or_payment_invariant_broken"
    assert verdicts["access_control"]["outcome"] == "secure"
    refund_checks = {c["name"]: c for c in verdicts["business_logic"]["checks"]}
    assert refund_checks["refund_alice"] == {
        "name": "refund_alice",
        "role": "check",
        "status_code": 200,
        "evidence_ref": "ev-refund_alice",
    }
    assert refund_checks["refund_bob"]["role"] == "control"


def test_missing_verdict_is_inconclusive_not_secure(controller):
    verdicts = controller.rule_verdicts({}, {})
    assert {v["outcome"] for v in verdicts} == {"inconclusive"}


def test_request_budget_comes_from_configuration(controller, monkeypatch):
    assert controller.request_budget() == 30
    monkeypatch.setenv("LAB_RUN_REQUEST_BUDGET", "")
    assert controller.request_budget() is None
