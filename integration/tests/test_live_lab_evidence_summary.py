"""Regression tests for the Product evaluation summary builder."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from integration.live_lab.evidence_summary import build

HELDOUT = {
    "kind": "developer_performed_heldout",
    "implementation_sha": "a" * 40,
    "cases": 28,
    "configurations": 4,
    "counts": {"tp": 13, "fp": 0, "tn": 15, "fn": 0, "inconclusive": 0},
    "precision": 1.0,
    "recall": 1.0,
    "f1": 1.0,
    "request_count": 116,
    "verification_calls": 4,
    "llm_calls": 0,
    "external_model_cost_minor": 0,
    "finding_latency_ms": {"n": 3, "median": 6538.357, "p95_nearest_rank": 6677.861},
    "limitations": ["Developer-owned labels; no independent evaluator"],
}


def acceptance(session: str, sha: str, matrix: dict[str, str]) -> dict:
    return {
        "session": session,
        "implementation": {"implementation_sha": sha, "implementation_dirty": False},
        "safety": {
            "budget_statuses": [200] * 30 + [429],
            "halt_result": {"in_flight_count": 0, "status": "halted"},
            "halt_after_status": 409,
            "redirect_blocked": True,
        },
        "network": {
            "controller": {"target": "blocked"},
            "warden": {"target": "reachable"},
        },
        "sentinel": {"hits": 0},
        "target_effect_ledger": {"payments": 0},
        "second_fixture": {"coverage": 1.0},
        "acceptance": {key: {"status": value} for key, value in matrix.items()},
    }


def write_session(root: Path, name: str, document: dict) -> Path:
    folder = root / name
    folder.mkdir()
    (folder / "acceptance.json").write_text(json.dumps(document), encoding="utf-8")
    (folder / "heldout.summary.json").write_text(json.dumps(HELDOUT), encoding="utf-8")
    return folder


def test_default_build_copies_the_evaluated_session_matrix(tmp_path: Path) -> None:
    folder = write_session(
        tmp_path, "old", acceptance("old", "b" * 40, {"A01": "FAIL", "A23": "PASS"})
    )
    summary = build(folder, None)
    assert summary["acceptance"] == {"A01": "FAIL", "A23": "PASS"}
    assert "acceptance_source" not in summary
    assert [s["file"] for s in summary["sources"]] == [
        "old/acceptance.json",
        "old/heldout.summary.json",
    ]


def test_acceptance_override_takes_matrix_only_and_records_provenance(
    tmp_path: Path,
) -> None:
    folder = write_session(
        tmp_path, "old", acceptance("old", "b" * 40, {"A01": "FAIL", "A23": "PASS"})
    )
    latest_dir = tmp_path / "new"
    latest_dir.mkdir()
    latest_file = latest_dir / "acceptance.json"
    latest_file.write_text(
        "﻿"
        + json.dumps(
            acceptance(
                "new",
                "c" * 40,
                {
                    "A01": "FAIL",
                    "A21": "NOT ASSESSED",
                    "A22": "PASS",
                    "A23": "NOT ASSESSED",
                },
            )
        ),
        encoding="utf-8",
    )
    summary = build(folder, None, latest_file)
    assert summary["acceptance"] == {
        "A01": "FAIL",
        "A21": "NOT ASSESSED",
        "A22": "PASS",
        "A23": "NOT ASSESSED",
    }
    latest_source = summary["acceptance_source"]
    assert latest_source == {
        "file": "new/acceptance.json",
        "sha256": hashlib.sha256(latest_file.read_bytes()).hexdigest(),
        "modified": latest_source["modified"],
        "session": "new",
        "implementation_sha": "c" * 40,
        "implementation_dirty": False,
        "counts": {"PASS": 1, "FAIL": 1, "NOT ASSESSED": 2},
    }
    # Detection and safety stay with the evaluated session and its cited sources.
    assert summary["session"] == "old"
    assert summary["implementation_sha"] == "a" * 40
    assert summary["detection"]["finding_latency_ms"]["median"] == 6538.357
    assert [s["file"] for s in summary["sources"]] == [
        "old/acceptance.json",
        "old/heldout.summary.json",
    ]


def test_unknown_or_incomplete_challenge_is_never_an_independent_result(tmp_path):
    folder = write_session(
        tmp_path, "recorded", acceptance("recorded", "a" * 40, {"A01": "FAIL"})
    )
    challenge = tmp_path / "public.json"
    for card, status in (
        (None, "pending"),
        ({"total_selected": 14, "submitted_cases": 10}, "score withheld"),
    ):
        challenge.write_text(
            json.dumps(
                {
                    "challenge_id": "a" * 16,
                    "status": "finalized" if card else "selected",
                    "evaluation_mode": "randomized_developer_run_lab",
                    "scorecard": card,
                    "selected_cases": [{}] * 14,
                }
            )
        )
        summary = build(folder, challenge)
        assert summary["challenge"]["scored"] is False
        assert summary["challenge"]["status"] == status
        assert summary["challenge"]["label"] == "Judge-seeded lab challenge"
        assert summary["independently_reviewed"] is False
        assert summary["historical_benchmark"] is True
        assert summary["detection"]["presentation_latency_ms"] is None


def test_rejects_mixed_session_summary(tmp_path):
    import pytest

    folder = write_session(
        tmp_path, "recorded", acceptance("recorded", "a" * 40, {"A01": "FAIL"})
    )
    (folder / "heldout.summary.json").write_text(
        json.dumps({**HELDOUT, "session": "other"})
    )
    with pytest.raises(ValueError, match="different sessions"):
        build(folder, None)
