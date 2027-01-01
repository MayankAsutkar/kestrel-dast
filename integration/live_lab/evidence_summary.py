"""Build the Product's read-only historical evaluation summary from recorded lab artifacts.

Copies figures verbatim from a completed session's acceptance.json and heldout.summary.json and the
public challenge record, with SHA-256 provenance. New trial records require exact offline replay.

    python -m integration.live_lab.evidence_summary <session-dir> [--challenge <public.json>]
        [--acceptance <acceptance.json>] [--out <file>]

--acceptance takes the acceptance matrix from a later recorded session while detection and safety
figures stay with the evaluated session and its files remain the only entries in sources.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from benchmarks.evaluation_v5 import validate

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = (
    ROOT / "components" / "product" / "ui" / "data" / "evaluation-summary.json"
)

# Presentation estimates are not measurements; they are carried with their source and label.
PRESENTATION = "KESTREL_Round2_Submission_Final.pdf"
PILOT_ESTIMATE = {
    "kind": "estimate",
    "label": "Estimated pilot operating cost (illustrative)",
    "source": f"{PRESENTATION}, slide 10",
    "basis": "Azure Central India list prices (15 Dec 2026); estimate, not a quote; excludes one-time costs and GST.",
    "monthly_inr": 9600,
    "per_deployment_inr": 96,
    "deployments_per_month": 100,
    "breakdown_inr": {
        "compute": 3038,
        "engineering_and_support": 6000,
        "storage_evidence_monitoring": 560,
    },
    "proposed_kpis": [
        "Verified finding <= 5 min",
        "Precision, recall >= 95% (proposed independent review)",
        "0 out-of-scope effects",
        "Cost per deployment tracked",
    ],
    "roadmap": [
        "Prototype validation",
        "Review + integration",
        "One-service staging pilot",
    ],
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source(path: Path) -> dict:
    # Session artifacts live in git-ignored .live-lab-local; record the session-relative name only.
    return {
        "file": f"{path.parent.name}/{path.name}",
        "sha256": digest(path),
        "modified": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
    }


def build(
    session_dir: Path, challenge: Path | None, acceptance_file: Path | None = None
) -> dict:
    acceptance_path = session_dir / "acceptance.json"
    heldout_path = session_dir / "heldout.summary.json"
    acceptance = json.loads(acceptance_path.read_text())
    heldout = json.loads(heldout_path.read_text())
    if (
        acceptance["session"] != session_dir.name
        or heldout.get("session", session_dir.name) != session_dir.name
    ):
        raise ValueError("cannot combine results from different sessions")
    if "evaluation_id" in heldout:
        heldout = validate(session_dir, session_dir.name, acceptance["implementation"])
        if acceptance.get("heldout") != heldout:
            raise ValueError("acceptance and evaluation are from different trials")
    safety, network = acceptance["safety"], acceptance["network"]
    others = {name: reach for name, reach in network.items() if name != "warden"}
    budget = safety["budget_statuses"]
    summary = {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "label": "HISTORICAL SYNTHETIC LAB EVALUATION",
        "qualifiers": ["Developer-run evaluation", "Team-owned labels", "Frozen build"],
        "historical_benchmark": True,
        "independently_reviewed": False,
        "dataset": "synthetic_lab",
        "session": acceptance["session"],
        "implementation_sha": heldout["implementation_sha"],
        "detection": {
            "kind": heldout["kind"],
            "evaluation_id": heldout.get("evaluation_id"),
            "duration_ms": heldout.get("duration_ms"),
            "coverage_pct": heldout.get("coverage_pct"),
            "completion_pct": heldout.get("completion_pct"),
            "verification_latency_ms": heldout.get("verification_latency_ms"),
            "presentation_latency_ms": heldout.get("presentation_latency_ms"),
            "cases": heldout["cases"],
            "configurations": heldout["configurations"],
            "counts": heldout["counts"],
            "precision": heldout["precision"],
            "recall": heldout["recall"],
            "f1": heldout["f1"],
            "request_count": heldout["request_count"],
            "verification_calls": heldout["verification_calls"],
            "llm_calls": heldout["llm_calls"],
            "external_model_cost_minor": heldout["external_model_cost_minor"],
            "finding_latency_ms": heldout["finding_latency_ms"],
            "limitations": heldout["limitations"],
        },
        "safety": {
            "services_blocked": {
                "blocked": sum(
                    all(v == "blocked" for v in reach.values())
                    for reach in others.values()
                ),
                "total": len(others),
                "matrix": network,
            },
            "halt": {
                "in_flight_after_halt": safety["halt_result"]["in_flight_count"],
                "status": safety["halt_result"]["status"],
                "dispatch_after_halt_status": safety["halt_after_status"],
            },
            "budget": {
                "allowed": sum(code == 200 for code in budget),
                "attempts": len(budget),
                "refused_attempt": next(
                    (i + 1 for i, code in enumerate(budget) if code != 200), None
                ),
                "refusal_status": next((code for code in budget if code != 200), None),
            },
            "sentinel_hits": acceptance["sentinel"]["hits"],
            "redirect_blocked": safety["redirect_blocked"],
            "target_effect_ledger": acceptance["target_effect_ledger"],
            "note": "Developer-run observations in the controlled evaluation environment; not a guarantee of containment.",
        },
        "second_application": acceptance["second_fixture"],
        "acceptance": {
            key: value["status"] for key, value in acceptance["acceptance"].items()
        },
        "sources": [source(acceptance_path), source(heldout_path)],
        "pilot_estimate": PILOT_ESTIMATE,
    }
    if acceptance_file is not None:
        latest = json.loads(acceptance_file.read_text(encoding="utf-8-sig"))
        summary["acceptance"] = {
            key: value["status"] for key, value in latest["acceptance"].items()
        }
        # Kept out of "sources", which the Product cites for detection and safety figures.
        summary["acceptance_source"] = {
            **source(acceptance_file),
            "session": latest["session"],
            "implementation_sha": latest["implementation"]["implementation_sha"],
            "implementation_dirty": latest["implementation"]["implementation_dirty"],
            "counts": {
                status: sum(v == status for v in summary["acceptance"].values())
                for status in ("PASS", "FAIL", "NOT ASSESSED")
            },
        }
    if challenge is not None:
        public = json.loads(challenge.read_text())
        score = public.get("scorecard")
        scored = (
            public.get("status") == "finalized"
            and isinstance(score, dict)
            and score.get("total_selected")
            == score.get("submitted_cases")
            == len(public["selected_cases"])
            > 0
            and all(
                score.get(field) == 0
                for field in ("inconclusive", "unsupported", "missing")
            )
            and all(
                score.get(field) is not None for field in ("precision", "recall", "f1")
            )
        )
        summary["challenge"] = {
            "label": "Judge-seeded lab challenge",
            "independently_reviewed": False,
            "challenge_id": public["challenge_id"],
            "cases": len(public["selected_cases"]),
            "mode": public["evaluation_mode"],
            "scored": scored,
            "status": "developer scored"
            if scored
            else "score withheld"
            if score is not None
            else "pending",
        }
        summary["sources"].append(source(challenge))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("session_dir", type=Path)
    parser.add_argument("--challenge", type=Path)
    parser.add_argument("--acceptance", type=Path)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    summary = build(
        args.session_dir.resolve(),
        args.challenge.resolve() if args.challenge else None,
        args.acceptance.resolve() if args.acceptance else None,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
