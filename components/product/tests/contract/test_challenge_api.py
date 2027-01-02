"""Read-only Product projection of evaluator-controlled public challenge data."""

from __future__ import annotations

import json
import os
import re

import pytest

from server.challenge_public import MAX_PUBLIC_BYTES
from server.config import ConfigError, load_settings
from tests.conftest import VIEWER


def _selected():
    return {
        "schema_version": 1,
        "challenge_id": "a1b2c3d4e5f60708",
        "seed": "judge-42",
        "evaluation_mode": "randomized_developer_run_lab",
        "status": "selected",
        "selected_cases": [
            {"case_id": "0011223344556677", "ordinal": 1},
            {"case_id": "8899aabbccddeeff", "ordinal": 2},
        ],
        "run_ids": [],
        "actual_results": [],
        "run_measurements": [],
        "predictions_recorded_at": None,
        "scorecard": None,
        "expected_outcomes_hidden": True,
        "historical_benchmark": False,
    }


def _finalized():
    value = _selected()
    value.update(
        status="finalized",
        run_ids=["run-a", "run-b"],
        actual_results=[
            {"case_id": "0011223344556677", "run_id": "run-a", "observed_result": "violation"},
            {"case_id": "8899aabbccddeeff", "run_id": "run-b", "observed_result": "secure"},
        ],
        run_measurements=[
            {"run_id": "run-a", "total_run_ms": 100, "change_to_finding_ms": 80},
            {"run_id": "run-b", "total_run_ms": 200, "change_to_finding_ms": 100},
        ],
        predictions_recorded_at="2026-12-15T10:00:00Z",
        scorecard={
            "total_selected": 2,
            "submitted_cases": 2,
            "tp": 1,
            "fp": 0,
            "tn": 1,
            "fn": 0,
            "inconclusive": 0,
            "unsupported": 0,
            "missing": 0,
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0,
            "latency_ms": {"n": 2, "median": 150.0, "p95_nearest_rank": 200.0},
            "finding_latency_ms": {"n": 2, "median": 90.0, "p95_nearest_rank": 100.0},
            "request_count": 12,
            "external_model_cost_minor": 0,
        },
    )
    return value


def _lab_harness(make_harness, path):
    return make_harness(
        env={
            "KESTREL_MODE": "lab",
            "KESTREL_CHALLENGE_PUBLIC_PATH": str(path),
        }
    )


def test_challenge_requires_lab_and_authenticated_session(harness, make_harness, tmp_path):
    assert harness.client.get("/api/challenge").status_code == 404
    lab = _lab_harness(make_harness, tmp_path / "public.json")
    assert lab.client.get("/api/challenge").status_code == 401
    lab.login(VIEWER)
    response = lab.client.get("/api/challenge")
    assert response.status_code == 200
    assert response.json()["data"] == {"status": "unavailable"}
    assert response.headers["cache-control"] == "no-store"
    assert lab.client.delete("/api/session", headers={"X-Kestrel-CSRF": lab.csrf}).status_code == 200
    assert lab.client.get("/api/challenge").status_code == 401


def test_challenge_unconfigured_is_explicitly_unavailable(make_harness):
    lab = make_harness(env={"KESTREL_MODE": "lab"})
    lab.login(VIEWER)
    response = lab.client.get("/api/challenge")
    assert response.status_code == 200
    assert response.json()["data"] == {"status": "unavailable"}


def test_challenge_projects_only_public_selected_and_finalized_data(make_harness, tmp_path):
    path = tmp_path / "public.json"
    path.write_text(json.dumps(_selected()), encoding="utf-8")
    lab = _lab_harness(make_harness, path)
    lab.login(VIEWER)
    selected = lab.client.get("/api/challenge")
    assert selected.status_code == 200
    assert selected.json()["data"]["selected_cases"] == _selected()["selected_cases"]
    assert selected.json()["data"]["scorecard"] is None
    assert "expected_result" not in selected.text

    recorded_data = _finalized()
    recorded_data["status"] = "predictions_recorded"
    recorded_data["scorecard"] = None
    replacement = tmp_path / "recorded.json"
    replacement.write_text(json.dumps(recorded_data), encoding="utf-8")
    os.replace(replacement, path)
    recorded = lab.client.get("/api/challenge")
    assert recorded.status_code == 200
    assert recorded.json()["data"]["scorecard"] is None
    assert recorded.json()["data"]["actual_results"][0]["observed_result"] == "violation"

    replacement = tmp_path / "replacement.json"
    replacement.write_text(json.dumps(_finalized()), encoding="utf-8")
    os.replace(replacement, path)
    finalized = lab.client.get("/api/challenge")
    assert finalized.status_code == 200
    assert finalized.json()["data"]["scorecard"]["tp"] == 1
    assert finalized.json()["data"]["scorecard"]["finding_latency_ms"]["median"] == 90.0
    assert finalized.json()["data"]["run_measurements"][0]["total_run_ms"] == 100
    assert finalized.json()["data"]["actual_results"][0]["observed_result"] == "violation"
    assert "expected_result" not in finalized.text


@pytest.mark.parametrize(
    "mutation",
    [
        lambda data: data.update(expected_answers={"0011223344556677": "violation"}),
        lambda data: data["selected_cases"][0].update(configuration_id="vulnerable-id"),
        lambda data: data["selected_cases"][1].update(ordinal=1),
        lambda data: data.update(
            run_measurements=[{"run_id": "run-a", "total_run_ms": 100, "change_to_finding_ms": 80}]
        ),
        lambda data: data.update(scorecard=_finalized()["scorecard"]),
        lambda data: data.update(
            actual_results=[
                {"case_id": "0011223344556677", "run_id": "run-x", "observed_result": "violation"}
            ]
        ),
    ],
)
def test_challenge_rejects_answer_leakage_and_premature_results(make_harness, tmp_path, mutation):
    path = tmp_path / "public.json"
    data = _selected()
    mutation(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    lab = _lab_harness(make_harness, path)
    lab.login(VIEWER)
    response = lab.client.get("/api/challenge")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "challenge_unavailable"
    assert "vulnerable-id" not in response.text
    assert "expected_answers" not in response.text


def test_challenge_rejects_duplicate_json_keys(make_harness, tmp_path):
    path = tmp_path / "public.json"
    raw = json.dumps(_selected()).replace(
        '"status": "selected"', '"status": "selected", "status": "finalized"'
    )
    path.write_text(raw, encoding="utf-8")
    lab = _lab_harness(make_harness, path)
    lab.login(VIEWER)
    assert lab.client.get("/api/challenge").status_code == 503


@pytest.mark.parametrize(
    "mutation",
    [
        lambda data: data["scorecard"].update(submitted_cases=1),
        lambda data: data["scorecard"].update(precision=0.5),
        lambda data: data["scorecard"]["latency_ms"].update(median=180),
        lambda data: data["scorecard"]["finding_latency_ms"].update(n=1),
        lambda data: data["run_measurements"][0].update(change_to_finding_ms=-1),
        lambda data: data.update(predictions_recorded_at="not-a-timestamp"),
    ],
)
def test_challenge_rejects_unreconciled_public_results(make_harness, tmp_path, mutation):
    path = tmp_path / "public.json"
    data = _finalized()
    mutation(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    lab = _lab_harness(make_harness, path)
    lab.login(VIEWER)
    response = lab.client.get("/api/challenge")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "challenge_unavailable"


def test_challenge_rejects_oversized_public_file(make_harness, tmp_path):
    path = tmp_path / "public.json"
    path.write_bytes(b" " * (MAX_PUBLIC_BYTES + 1))
    lab = _lab_harness(make_harness, path)
    lab.login(VIEWER)
    assert lab.client.get("/api/challenge").status_code == 503


def test_challenge_preserves_finite_measured_fractional_latency(make_harness, tmp_path):
    path = tmp_path / "public.json"
    data = _finalized()
    data["run_measurements"][0]["total_run_ms"] = 100.25
    data["run_measurements"][0]["change_to_finding_ms"] = 80.5
    data["scorecard"]["latency_ms"]["median"] = 150.125
    data["scorecard"]["finding_latency_ms"]["median"] = 90.25
    path.write_text(json.dumps(data), encoding="utf-8")
    lab = _lab_harness(make_harness, path)
    lab.login(VIEWER)
    response = lab.client.get("/api/challenge")
    assert response.status_code == 200
    assert response.json()["data"]["run_measurements"][0]["total_run_ms"] == 100.25


def test_challenge_rejects_nonregular_public_path(make_harness, tmp_path):
    path = tmp_path / "public.json"
    path.mkdir()
    lab = _lab_harness(make_harness, path)
    lab.login(VIEWER)
    assert lab.client.get("/api/challenge").status_code == 503


def test_challenge_public_path_configuration_is_lab_only(tmp_path):
    path = tmp_path / "public.json"
    with pytest.raises(ConfigError):
        load_settings({"KESTREL_MODE": "standalone", "KESTREL_CHALLENGE_PUBLIC_PATH": str(path)})
    with pytest.raises(ConfigError):
        load_settings({"KESTREL_MODE": "lab", "KESTREL_CHALLENGE_PUBLIC_PATH": "public.json"})
    with pytest.raises(ConfigError):
        load_settings(
            {"KESTREL_MODE": "lab", "KESTREL_CHALLENGE_PUBLIC_PATH": str(tmp_path / "private.json")}
        )
    with pytest.raises(ConfigError):
        load_settings(
            {
                "KESTREL_MODE": "lab",
                "KESTREL_LAB_CONTAINER": "1",
                "KESTREL_CONTROLLER_URL": "http://controller:8111",
                "KESTREL_CHALLENGE_PUBLIC_PATH": str(path),
            }
        )


def test_static_shell_and_entry_scripts_are_not_cached(harness):
    for path in (
        "/",
        "/index.html",
        "/js/boot.js?v=live-challenge-v5",
        "/js/app.js",
        "/js/pages.js",
        "/js/lab_pages.js",
        "/js/challenge_page.js",
    ):
        assert harness.client.get(path).headers["cache-control"] == "no-store"


def test_everything_the_console_loads_is_served_without_caching(harness):
    """After an update, one cached module beside newer ones could break the console."""
    page = harness.client.get("/index.html").text
    found = set(re.findall(r'(?:src|href)="(/(?:js|css)/[\w.-]+)', page))
    found |= {"/data/evaluation-summary.json", "/data/inventory-review.json"}
    assert "/js/boot.js" in found and "/css/app.css" in found
    queue = sorted(found)
    while queue:
        path = queue.pop()
        response = harness.client.get(path)
        assert response.status_code == 200, path
        assert response.headers["cache-control"] == "no-store", path
        if path.endswith(".js"):
            modules = {f"/js/{name}" for name in re.findall(r"""['"]\./([\w-]+\.js)['"]""", response.text)}
            queue += sorted(modules - found)
            found |= modules
    assert {"/js/api.js", "/js/dom.js", "/js/lab_report.js"} <= found
