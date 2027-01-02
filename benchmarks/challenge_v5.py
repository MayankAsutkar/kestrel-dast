"""Host-only randomized selection and scoring for approved V5 laboratory cases.

This module never deploys a revision or calls a Kestrel service. An operator
imports a saved Controller /runs response after using the existing lab workflow.
Private fault configurations and labels stay outside the public Product mount.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from benchmarks.evaluation_v5 import (
    CATEGORIES,
    accepted,
    fixed_profile,
    rates,
    timing,
    validate,
)
from benchmarks.evaluation_v5 import latency as _latency
from integration.live_lab.cli import ROOT

BASE = ROOT / ".live-lab-local" / "challenges"
SEED_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}\Z")
RUN_PATTERN = re.compile(r"run-[A-Za-z0-9._-]{1,124}\Z")
REVISION_PATTERN = re.compile(r"lab-bench-[0-9]+\Z")
CHALLENGE_PATTERN = re.compile(r"[0-9a-f]{16}\Z")
OUTCOMES = {"violation", "secure", "inconclusive", "unsupported", "unavailable"}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _private(challenge_id: str, base: Path) -> Path:
    if not CHALLENGE_PATTERN.fullmatch(challenge_id):
        raise ValueError("challenge ID must be 16 lowercase hexadecimal characters")
    return base / "private" / challenge_id


def prepare(source_session: Path, *, base: Path = BASE) -> dict:
    """Validate one existing 28-case trial and freeze its approved configurations."""
    labels_path = source_session / "heldout.labels.json"
    observations_path = source_session / "heldout.observations.json"
    summary_path = source_session / "heldout.summary.json"
    labels, observations, summary = map(
        _read, (labels_path, observations_path, summary_path)
    )
    if (
        not isinstance(labels, list)
        or len(labels) != 28
        or not isinstance(observations, list)
        or len(observations) != 28
    ):
        raise ValueError("source must be a completed 28-case V5 laboratory trial")
    if (
        summary.get("kind") != "developer_performed_heldout"
        or summary.get("cases") != 28
        or summary.get("configurations") != 4
    ):
        raise ValueError("source summary is not the approved V5 held-out trial")
    grouped: dict[str, dict[str, str]] = {}
    for item in labels:
        if not isinstance(item, dict) or set(item) != {
            "revision",
            "category",
            "expected",
        }:
            raise ValueError("invalid historical label row")
        revision, category, expected = (
            item[key] for key in ("revision", "category", "expected")
        )
        if (
            not isinstance(revision, str)
            or not REVISION_PATTERN.fullmatch(revision)
            or category not in CATEGORIES
            or expected not in {"secure", "violation"}
        ):
            raise ValueError("historical labels contain an unapproved case")
        cases = grouped.setdefault(revision, {})
        if category in cases:
            raise ValueError("duplicate historical case")
        cases[category] = expected
    if len(grouped) != 4 or any(
        set(cases) != set(CATEGORIES) for cases in grouped.values()
    ):
        raise ValueError("source must contain four seven-category configurations")
    if sorted(
        sum(label == "violation" for label in cases.values())
        for cases in grouped.values()
    ) != [0, 2, 4, 7]:
        raise ValueError(
            "source configurations differ from the approved 0/2/4/7 fault design"
        )
    observed: set[tuple[str, str]] = set()
    source_runs: dict[str, str] = {}
    historical_counts = {name: 0 for name in ("tp", "fp", "tn", "fn", "inconclusive")}
    for item in observations:
        if not isinstance(item, dict) or set(item) != {
            "revision",
            "run_id",
            "category",
            "observed",
        }:
            raise ValueError("invalid historical observation row")
        key = (item["revision"], item["category"])
        if key in observed or key[0] not in grouped or key[1] not in CATEGORIES:
            raise ValueError("historical observations do not match approved cases")
        if (
            not isinstance(item["run_id"], str)
            or not RUN_PATTERN.fullmatch(item["run_id"])
            or item["observed"] not in OUTCOMES
        ):
            raise ValueError("historical observation has invalid provenance or outcome")
        if key[0] in source_runs and source_runs[key[0]] != item["run_id"]:
            raise ValueError("historical configuration spans multiple runs")
        source_runs[key[0]] = item["run_id"]
        observed.add(key)
        truth, result = grouped[key[0]][key[1]], item["observed"]
        if result not in {"secure", "violation"}:
            historical_counts["inconclusive"] += 1
        elif result == "violation":
            historical_counts["tp" if truth == "violation" else "fp"] += 1
        else:
            historical_counts["fn" if truth == "violation" else "tn"] += 1
    if observed != {
        (revision, category) for revision in grouped for category in CATEGORIES
    }:
        raise ValueError("historical observations are incomplete")
    if (
        len(set(source_runs.values())) != len(grouped)
        or historical_counts["inconclusive"]
    ):
        raise ValueError(
            "source must have four distinct runs and complete binary decisions"
        )
    if "evaluation_id" in summary:
        provenance = _read(source_session / "provenance.json")
        if provenance.get("session") != source_session.name:
            raise ValueError("source session provenance mismatch")
        validate(source_session, source_session.name, provenance["implementation"])
        historical_counts.update(unsupported=0, missing=0)
    if summary.get("counts") != historical_counts:
        raise ValueError(
            "historical summary counts do not match its observations and labels"
        )
    source_hash = _digest(
        {"labels": labels, "observations": observations, "summary": summary}
    )
    catalog = {
        "schema_version": 1,
        "evaluation_mode": "randomized_developer_run_lab",
        "source_sha256": source_hash,
        "source_implementation_sha": summary.get("implementation_sha"),
        "historical_run_ids": sorted(set(source_runs.values())),
        "historical_revisions": sorted(grouped),
        "configurations": [
            {
                "configuration_id": _digest(
                    {"source": source_hash, "revision": revision}
                )[:16],
                "historical_revision": revision,
                "faults": sorted(
                    category
                    for category, label in cases.items()
                    if label == "violation"
                ),
                "cases": {category: cases[category] for category in sorted(CATEGORIES)},
            }
            for revision, cases in sorted(grouped.items())
        ],
    }
    _write(base / "private" / "catalog.private.json", catalog)
    return {
        "source_sha256": source_hash,
        "configurations": 4,
        "cases": 28,
        "private_catalog": str(base / "private" / "catalog.private.json"),
    }


def select(seed: str, configuration_count: int = 2, *, base: Path = BASE) -> dict:
    if not SEED_PATTERN.fullmatch(seed):
        raise ValueError(
            "seed must contain 1-128 letters, digits, dots, underscores, or hyphens"
        )
    catalog = _read(base / "private" / "catalog.private.json")
    configs = catalog["configurations"]
    if type(configuration_count) is not int or not 1 <= configuration_count <= len(
        configs
    ):
        raise ValueError(f"configuration count must be 1-{len(configs)}")
    rng = random.Random(
        int(_digest({"source": catalog["source_sha256"], "seed": seed}), 16)
    )
    # Choose among complete approved configurations. Prefer a sample with both
    # outcomes; the deterministic shuffle makes a repeated seed reproducible.
    import itertools

    combinations = [
        list(items) for items in itertools.combinations(configs, configuration_count)
    ]
    mixed = [
        items
        for items in combinations
        if {answer for config in items for answer in config["cases"].values()}
        == {"secure", "violation"}
    ]
    selected = rng.choice(mixed or combinations)
    rng.shuffle(selected)
    challenge_id = _digest(
        {
            "source": catalog["source_sha256"],
            "seed": seed,
            "configuration_count": configuration_count,
        }
    )[:16]
    folder = _private(challenge_id, base)
    selection_path = folder / "selection.private.json"
    public_path = base / "public" / "public.json"
    if selection_path.exists():
        previous = _read(selection_path)
        if (
            previous["seed"] != seed
            or previous["source_sha256"] != catalog["source_sha256"]
        ):
            raise ValueError("challenge ID collision")
        # Never downgrade finalized or recorded predictions on a repeat select.
        existing_public = base / "public" / f"{challenge_id}.json"
        if existing_public.exists():
            _write(public_path, _read(existing_public))
            return _read(existing_public)
        raise ValueError("existing challenge is missing its public record")
    private_configs = []
    answers = {}
    public_cases = []
    for ordinal, config in enumerate(selected, 1):
        cases = []
        for category in sorted(CATEGORIES):
            case_id = _digest(
                {
                    "challenge": challenge_id,
                    "configuration": config["configuration_id"],
                    "category": category,
                }
            )[:16]
            cases.append({"case_id": case_id, "category": category})
            answers[case_id] = config["cases"][category]
            public_cases.append({"case_id": case_id, "ordinal": len(public_cases) + 1})
        private_configs.append(
            {
                "ordinal": ordinal,
                "configuration_id": config["configuration_id"],
                "faults": config["faults"],
                "cases": cases,
            }
        )
    selection = {
        "schema_version": 1,
        "challenge_id": challenge_id,
        "seed": seed,
        "source_sha256": catalog["source_sha256"],
        "configurations": private_configs,
        "historical_run_ids": catalog.get("historical_run_ids", []),
        "historical_revisions": catalog.get(
            "historical_revisions", [item["historical_revision"] for item in configs]
        ),
    }
    _write(selection_path, selection)
    _write(
        folder / "answers.private.json",
        {
            "challenge_id": challenge_id,
            "label_origin": "developer_owned_historical_lab",
            "labels": answers,
        },
    )
    public = {
        "schema_version": 1,
        "challenge_id": challenge_id,
        "seed": seed,
        "evaluation_mode": "randomized_developer_run_lab",
        "status": "selected",
        "selected_cases": public_cases,
        "run_ids": [],
        "actual_results": [],
        "run_measurements": [],
        "predictions_recorded_at": None,
        "scorecard": None,
        "expected_outcomes_hidden": True,
        "historical_benchmark": False,
    }
    _write(base / "public" / f"{challenge_id}.json", public)
    _write(public_path, public)
    return public


def bind(challenge_id: str, ordinal: int, run_id: str, *, base: Path = BASE) -> dict:
    """Record the operator's run identifier; this never contacts a service."""
    folder = _private(challenge_id, base)
    selection = _read(folder / "selection.private.json")
    if type(ordinal) is not int or ordinal not in {
        c["ordinal"] for c in selection["configurations"]
    }:
        raise ValueError("unknown selected configuration ordinal")
    if not RUN_PATTERN.fullmatch(run_id):
        raise ValueError("invalid laboratory run ID")
    if run_id in selection["historical_run_ids"]:
        raise ValueError("historical source run cannot be bound to a new challenge")
    if (folder / "predictions.private.json").exists():
        raise ValueError("predictions are frozen; bindings cannot change")
    path = folder / "bindings.private.json"
    bindings = _read(path) if path.exists() else {}
    key = str(ordinal)
    if key in bindings and bindings[key] != run_id:
        raise ValueError("configuration already bound to a different run")
    if run_id in bindings.values() and bindings.get(key) != run_id:
        raise ValueError("run ID already bound to another configuration")
    bindings[key] = run_id
    _write(path, bindings)
    return {
        "challenge_id": challenge_id,
        "bound_configurations": len(bindings),
        "run_id": run_id,
    }


def record(challenge_id: str, runs_path: Path, *, base: Path = BASE) -> dict:
    """Freeze predictions from an operator-exported Controller /runs response."""
    folder = _private(challenge_id, base)
    selection = _read(folder / "selection.private.json")
    predictions_path = folder / "predictions.private.json"
    if predictions_path.exists():
        raise ValueError(
            "predictions already recorded; create a new challenge to evaluate again"
        )
    bindings_path = folder / "bindings.private.json"
    bindings = _read(bindings_path) if bindings_path.exists() else {}
    if not bindings:
        raise ValueError("bind at least one completed run before recording predictions")
    raw = _read(runs_path)
    if not isinstance(raw, list):
        raise TypeError("results must be a saved Controller /runs JSON array")
    by_id = {}
    for row in raw:
        if not isinstance(row, dict) or not isinstance(row.get("run_id"), str):
            raise TypeError("malformed Controller run export")
        if row["run_id"] in by_id:
            raise ValueError("duplicate run ID in Controller export")
        by_id[row["run_id"]] = row
    selected = {str(c["ordinal"]): c for c in selection["configurations"]}
    if len(set(bindings.values())) != len(bindings):
        raise ValueError("duplicate run in challenge bindings")
    if set(bindings) - set(selected):
        raise ValueError("binding references an unselected configuration")
    observed = []
    identities = set()
    revisions = set()
    run_measurements = []
    run_metrics = []
    for ordinal, run_id in sorted(bindings.items(), key=lambda item: int(item[0])):
        run = by_id.get(run_id)
        if run is None:
            raise ValueError(f"bound run {run_id} absent from Controller export")
        detail = run.get("detail")
        if (
            run.get("status") != "completed"
            or not isinstance(detail, dict)
            or detail.get("state") != "completed"
            or not REVISION_PATTERN.fullmatch(str(run.get("revision", "")))
            or detail.get("revision") != run["revision"]
            or detail.get("run_id") != run_id
            or detail.get("target_ref") != "tgt-synthetic-lab"
        ):
            raise ValueError(
                f"bound run {run_id} is not a completed approved laboratory evaluation"
            )
        if not fixed_profile(detail):
            raise ValueError("challenge labels exclude linked records")
        if run_id in selection["historical_run_ids"]:
            raise ValueError(
                f"bound run {run_id} belongs to the historical source trial"
            )
        verification, metrics = detail.get("verification"), detail.get("metrics")
        if not isinstance(verification, dict) or not isinstance(metrics, dict):
            raise TypeError(f"bound run {run_id} has no verification or measurements")
        if not isinstance(detail.get("receipts"), list) or not detail["receipts"]:
            raise ValueError(f"bound run {run_id} has no Warden execution receipts")
        # Older imported fixtures lack acceptance fields. Never ignore an
        # explicit review state or a failed audit in a newer Controller export.
        if any(
            key in detail
            for key in (
                "accepted",
                "review_required",
                "audit_integrity",
                "warden_audit",
            )
        ) and not accepted(run):
            raise ValueError("challenge record requires evidence review")
        if run["revision"] in revisions:
            raise ValueError("duplicate run revision in challenge")
        revisions.add(run["revision"])
        identity_fields = ("session", "implementation_sha", "image_digest")
        if any(
            k in run and k in detail and run[k] != detail[k] for k in identity_fields
        ):
            raise ValueError("contradictory challenge source provenance")
        identities.add(tuple(run.get(k, detail.get(k)) for k in identity_fields))
        if len(identities) != 1:
            raise ValueError("challenge records span unrelated builds or sessions")
        if "accepted" in detail:
            timing(detail)
            if not all(next(iter(identities))) or "rules" not in detail:
                raise ValueError("missing challenge source identity or rule decisions")
        if "rules" in detail:
            rows = detail["rules"]
            if (
                not isinstance(rows, list)
                or len(rows) != len(CATEGORIES)
                or {item["category"] for item in rows} != set(CATEGORIES)
                or any(
                    item["outcome"] != verification.get(CATEGORIES[item["category"]])
                    for item in rows
                )
            ):
                raise ValueError("inconsistent or duplicate challenge rules")
        for case in selected[ordinal]["cases"]:
            outcome = verification.get(CATEGORIES[case["category"]], "unavailable")
            if outcome not in OUTCOMES:
                raise ValueError(
                    f"bound run {run_id} lacks a supported verification outcome"
                )
            observed.append(
                {
                    "case_id": case["case_id"],
                    "run_id": run_id,
                    "observed_result": outcome,
                }
            )
        total_run_ms = _nonnegative_ms(metrics.get("total_run_ms"), "total_run_ms")
        change_to_finding_ms = _nonnegative_ms(
            metrics.get("change_to_finding_ms"), "change_to_finding_ms"
        )
        run_measurements.append(
            {
                "run_id": run_id,
                "total_run_ms": total_run_ms,
                "change_to_finding_ms": change_to_finding_ms,
            }
        )
        run_metrics.append(
            {
                "run_id": run_id,
                "revision": run["revision"],
                "request_count": _nonnegative_int(
                    metrics.get("request_count"), "request_count"
                ),
                "external_model_cost_minor": _nonnegative_int(
                    metrics.get("external_model_cost_minor"),
                    "external_model_cost_minor",
                ),
                "total_run_ms": total_run_ms,
                "change_to_finding_ms": change_to_finding_ms,
            }
        )
    snapshot = {
        "challenge_id": challenge_id,
        "recorded_at": _now(),
        "source_identity": dict(
            zip(
                ("session", "implementation_sha", "image_digest"),
                next(iter(identities)),
            )
        ),
        "controller_export_sha256": hashlib.sha256(runs_path.read_bytes()).hexdigest(),
        "actual_results": observed,
        "run_metrics": run_metrics,
    }
    _write(predictions_path, snapshot)
    public = _read(base / "public" / f"{challenge_id}.json")
    public.update(
        status="predictions_recorded",
        actual_results=observed,
        run_ids=[item["run_id"] for item in run_metrics],
        run_measurements=run_measurements,
        predictions_recorded_at=snapshot["recorded_at"],
    )
    _write(base / "public" / f"{challenge_id}.json", public)
    _write(base / "public" / "public.json", public)
    return public


def _nonnegative_int(value: Any, name: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"invalid {name} measurement")
    return value


def _nonnegative_ms(value: Any, name: str) -> int | float | None:
    if value is None:
        return None
    if type(value) not in {int, float} or not math.isfinite(value) or value < 0:
        raise ValueError(f"invalid {name} measurement")
    return value


def finalize(challenge_id: str, *, base: Path = BASE) -> dict:
    """Read labels only after immutable predictions exist; publish aggregate score."""
    folder = _private(challenge_id, base)
    selection = _read(folder / "selection.private.json")
    predictions = _read(folder / "predictions.private.json")
    if predictions.get("challenge_id") != challenge_id:
        raise ValueError("prediction challenge identity mismatch")
    public_path = base / "public" / f"{challenge_id}.json"
    public = _read(public_path)
    if public["status"] == "finalized":
        return public
    if public["status"] != "predictions_recorded":
        raise ValueError("predictions must be recorded before scoring")
    answers = _read(folder / "answers.private.json")
    if (
        answers["challenge_id"] != challenge_id
        or selection["challenge_id"] != challenge_id
        or public["challenge_id"] != challenge_id
    ):
        raise ValueError("challenge evidence identity mismatch")
    expected = answers["labels"]
    selected_case_ids = {
        case["case_id"]
        for config in selection["configurations"]
        for case in config["cases"]
    }
    if set(expected) != selected_case_ids or set(expected.values()) - {
        "secure",
        "violation",
    }:
        raise ValueError("private answer file does not match selected cases")
    actual = {
        item["case_id"]: item["observed_result"]
        for item in predictions["actual_results"]
    }
    if len(actual) != len(predictions["actual_results"]) or set(actual) - set(expected):
        raise ValueError("recorded predictions do not match selected cases")
    bindings = _read(folder / "bindings.private.json")
    bound = {
        case["case_id"]: bindings[str(config["ordinal"])]
        for config in selection["configurations"]
        if str(config["ordinal"]) in bindings
        for case in config["cases"]
    }
    ids = [item["run_id"] for item in predictions["run_metrics"]]
    if (
        any(
            item["observed_result"] not in OUTCOMES
            or item["run_id"] != bound.get(item["case_id"])
            for item in predictions["actual_results"]
        )
        or set(actual) != set(bound)
        or set(ids) != set(bindings.values())
        or len(ids) != len(set(ids))
        or predictions["actual_results"] != public["actual_results"]
        or ids != public["run_ids"]
    ):
        raise ValueError("recorded decisions differ from the frozen run bindings")
    counts = {
        name: 0
        for name in ("tp", "fp", "tn", "fn", "inconclusive", "unsupported", "missing")
    }
    for case_id, truth in expected.items():
        outcome = actual.get(case_id)
        if outcome is None:
            counts["missing"] += 1
        elif outcome in {"inconclusive", "unavailable"}:
            counts["inconclusive"] += 1
        elif outcome == "unsupported":
            counts["unsupported"] += 1
        elif outcome == "violation":
            counts["tp" if truth == "violation" else "fp"] += 1
        else:
            counts["fn" if truth == "violation" else "tn"] += 1
    binary = sum(counts[name] for name in ("tp", "tn", "fp", "fn"))
    metrics = predictions["run_metrics"]
    latency = _latency([item["total_run_ms"] for item in metrics])
    finding_latency = _latency([item["change_to_finding_ms"] for item in metrics])
    requests = [item["request_count"] for item in metrics]
    costs = [item["external_model_cost_minor"] for item in metrics]
    scorecard = {
        "total_selected": len(expected),
        "submitted_cases": len(actual),
        **counts,
        **rates(counts, complete=binary == len(expected)),
        "coverage_pct": 100 * binary / len(expected),
        "completion_pct": 100 * len(actual) / len(expected),
        "duplicates": len(predictions["actual_results"]) - len(actual),
        "failed_runs": None
        if counts["missing"]
        else len(selection["configurations"]) - len(metrics),
        "latency_ms": latency,
        "finding_latency_ms": finding_latency,
        "request_count": sum(requests)
        if all(item is not None for item in requests) and counts["missing"] == 0
        else None,
        "external_model_cost_minor": sum(costs)
        if all(item is not None for item in costs) and counts["missing"] == 0
        else None,
    }
    final_private = {
        "challenge_id": challenge_id,
        "finalized_at": _now(),
        "predictions_sha256": _digest(predictions),
        "scorecard": scorecard,
        "label_origin": "developer_owned_historical_lab",
    }
    _write(folder / "scorecard.private.json", final_private)
    public.update(status="finalized", scorecard=scorecard)
    _write(public_path, public)
    _write(base / "public" / "public.json", public)
    return public


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base",
        type=Path,
        default=BASE,
        help="host-only challenge state directory (default: ignored .live-lab-local/challenges)",
    )
    commands = parser.add_subparsers(dest="action", required=True)
    prepare_cmd = commands.add_parser(
        "prepare", help="freeze approved historical 28-case configurations"
    )
    prepare_cmd.add_argument("--source-session", type=Path, required=True)
    select_cmd = commands.add_parser(
        "select", help="select configurations using a reproducible evaluation seed"
    )
    seed_group = select_cmd.add_mutually_exclusive_group(required=True)
    seed_group.add_argument("--seed")
    seed_group.add_argument("--auto-seed", action="store_true")
    select_cmd.add_argument("--configurations", type=int, default=2)
    bind_cmd = commands.add_parser(
        "bind",
        help="associate an operator-run Controller ID with a selected configuration",
    )
    bind_cmd.add_argument("--challenge-id", required=True)
    bind_cmd.add_argument("--ordinal", type=int, required=True)
    bind_cmd.add_argument("--run-id", required=True)
    record_cmd = commands.add_parser(
        "record", help="freeze actual outcomes from saved Controller /runs JSON"
    )
    record_cmd.add_argument("--challenge-id", required=True)
    record_cmd.add_argument("--runs", type=Path, required=True)
    final_cmd = commands.add_parser(
        "finalize", help="compare frozen predictions with evaluator-private answers"
    )
    final_cmd.add_argument("--challenge-id", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "prepare":
            result = prepare(args.source_session, base=args.base)
        elif args.action == "select":
            result = select(
                args.seed if args.seed is not None else secrets.token_hex(8),
                args.configurations,
                base=args.base,
            )
        elif args.action == "bind":
            result = bind(args.challenge_id, args.ordinal, args.run_id, base=args.base)
        elif args.action == "record":
            result = record(args.challenge_id, args.runs, base=args.base)
        else:
            result = finalize(args.challenge_id, base=args.base)
    except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    # Do not print private configurations or labels to the console.
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
