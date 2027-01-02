"""Offline, run-bound scoring and validation of frozen developer lab evaluations.

The four configurations are the sampling units. The 28 decisions are correlated
within them. Only the runs returned for this evaluation can contribute evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

CATEGORIES = {
    "access_control": "outcome",
    "business_logic": "business_outcome",
    "authentication": "auth_outcome",
    "data_exposure": "exposure_outcome",
    "api_hygiene": "hygiene_outcome",
    "injection": "injection_outcome",
    "server_side": "server_outcome",
}
DESIGN = [0, 2, 4, 7]
EXPECTED = len(DESIGN) * len(CATEGORIES)
# V5 has eight discovery observations and 21 reviewed checks per configuration.
V5_REQUESTS = 29
BINARY = ("secure", "violation")
TOTALS = (
    "request_count",
    "verification_calls",
    "llm_calls",
    "external_model_cost_minor",
)
BOUNDARIES = ("T0", "verification_completed", "T5", "T6", "completed_at")
FILENAME = "heldout.summary.json"


def rates(counts: dict, *, complete: bool) -> dict:
    """A zero denominator is undefined. Partial submissions earn no rates."""
    tp, fp, fn = (counts[key] for key in ("tp", "fp", "fn"))

    def ratio(numerator, denominator):
        return numerator / denominator if complete and denominator else None

    return {
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
    }


def latency(samples) -> dict:
    observed = sorted(item for item in samples if item is not None)
    return {
        "n": len(observed),
        "median": statistics.median(observed) if observed else None,
        "p95_nearest_rank": observed[math.ceil(len(observed) * 0.95) - 1]
        if len(observed) >= 20
        else None,
    }


def nonnegative(value) -> bool:
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def _instant(value):
    if not isinstance(value, str):
        raise TypeError("missing timestamp")
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("timestamp has no offset")
    return stamp


def timing(detail: dict) -> dict:
    """Optional presentation evidence belongs to this exact run, never another trial."""
    stamps, metrics = detail["timestamps"], detail["metrics"]
    start = _instant(stamps["T0"])
    ended = _instant(stamps["completed_at"])
    verified = _instant(stamps["verification_completed"])
    found = _instant(stamps["T5"]) if stamps.get("T5") is not None else None
    visible = _instant(stamps["T6"]) if stamps.get("T6") is not None else None
    if not start <= verified <= (found or ended) <= ended:
        raise ValueError("invalid verification timeline")
    if visible and (not found or visible < found):
        raise ValueError("invalid presentation timeline")

    def elapsed(end):
        return round((end - start).total_seconds() * 1000, 3) if end else None

    for name, end in (
        ("change_to_finding_ms", found),
        ("total_run_ms", ended),
        ("change_to_verification_ms", verified),
    ):
        if name == "change_to_verification_ms" and name not in metrics:
            continue
        if end is None and metrics.get(name) is None:
            continue
        if (
            not end
            or not nonnegative(metrics.get(name))
            or metrics[name] != elapsed(end)
        ):
            raise ValueError("measurement does not match timestamps")
    if (found is not None) != any(
        detail["verification"].get(field) == "violation"
        for field in CATEGORIES.values()
    ):
        raise ValueError("finding timestamp does not match observations")
    return {
        "event_received_at": stamps["T0"],
        "verification_completed_at": stamps["verification_completed"],
        "first_confirmed_finding_at": stamps.get("T5"),
        "dashboard_presented_at": stamps.get("T6"),
        "run_completed_at": stamps["completed_at"],
        "event_to_verification_ms": elapsed(verified),
        "event_to_finding_ms": elapsed(found),
        "event_to_presentation_ms": elapsed(visible),
        "total_run_ms": elapsed(ended),
    }


def fixed_profile(detail: dict) -> bool:
    """The frozen labels and 29-request receipt budget cover only the fixed suite."""
    if (
        "booking_views" in detail
        or detail.get("additional_records_present", False) is not False
    ):
        return False
    metrics = detail.get("metrics", {})
    if not isinstance(metrics, dict) or any(
        type(metrics.get(k, 0)) is not int or metrics.get(k, 0) != 0
        for k in ("release_request_count", "extra_request_count")
    ):
        return False
    for name in ("release_checks", "extra_tests", "follow_up_tests"):
        if name not in detail:
            continue
        part = detail[name]
        # Only the two optional rounds have an explicit unused form.
        if (
            name == "release_checks"
            or not isinstance(part, dict)
            or part.get("status") != "none"
            or part.get("rules") != []
            or part.get("review_required", False) is not False
            or part.get("accepted", True) is not True
            or any(part.get(key, []) != [] for key in ("tests", "suggested", "not_run"))
            or any(
                key in part
                for key in (
                    "error",
                    "verification",
                    "request_count",
                    "receipts",
                    "warden_audit",
                    "audit_integrity",
                    "evidence_complete",
                    "execution_complete",
                    "receipt_reconciliation",
                    "metrics",
                )
            )
        ):
            return False
    return True


def accepted(row: dict) -> bool:
    """Check finalized controller state and independently reconcile execution receipts."""
    d = row["detail"]
    receipts = d.get("receipts")
    audit = d.get("warden_audit", {})
    metrics = d.get("metrics", {})
    n = metrics.get("request_count")
    stamps = d.get("timestamps", {})
    cap = d.get("warden_policy", {}).get("max_requests_per_run")
    match = d.get("receipt_reconciliation", {})
    return (
        fixed_profile(d)
        and row.get("status") == d.get("state") == "completed"
        and d.get("run_id") == row["run_id"]
        and d.get("revision") == row["revision"]
        and d.get("target_ref") == "tgt-synthetic-lab"
        and d.get("accepted") is True
        and d.get("review_required") is False
        and d.get("execution_complete") is True
        and d.get("evidence_complete") is True
        and d.get("audit_integrity") == audit.get("integrity") == "valid"
        and audit.get("completeness") == "verified"
        and type(n) is int
        and type(cap) is int
        and n == V5_REQUESTS
        and cap == 30
        and type(metrics.get("verification_calls")) is int
        and metrics["verification_calls"] == 1
        and type(audit.get("record_count")) is int
        and audit["record_count"] >= n * 2
        and _instant(stamps.get("T0"))
        <= _instant(stamps.get("verification_completed"))
        <= _instant(audit.get("checked_at"))
        <= _instant(stamps.get("T5") or stamps.get("completed_at"))
        <= _instant(stamps.get("completed_at"))
        and match.get("matched") is True
        and all(
            type(match.get(key)) is int and match[key] == n
            for key in ("expected", "received", "attempts", "results")
        )
        and isinstance(receipts, list)
        and n == len(receipts)
        and all(
            isinstance(r, dict)
            and isinstance(r.get("receipt_id"), str)
            and r["receipt_id"]
            and r.get("run_id") == row["run_id"]
            and r.get("target_ref") == d["target_ref"]
            and r.get("state") == r.get("outcome") == "completed"
            and r.get("replay_blocked") is False
            for r in receipts
        )
        and len({r["receipt_id"] for r in receipts}) == n
    )


def _narrow(record, keys):
    return {key: record[key] for key in keys if key in record}


def projection(row: dict) -> dict:
    """Keep only the fields needed for host-side replay of the scoring calculation."""
    result = _narrow(
        row,
        (
            "run_id",
            "revision",
            "status",
            "session",
            "implementation_sha",
            "image_digest",
            "evaluation_id",
        ),
    )
    detail = row.get("detail") or {}
    data = result["detail"] = _narrow(
        detail,
        (
            "run_id",
            "revision",
            "state",
            "target_ref",
            "accepted",
            "review_required",
            "execution_complete",
            "overall_verdict",
            "evidence_complete",
            "audit_integrity",
            "session",
            "implementation_sha",
            "image_digest",
            "evaluation_id",
        ),
    )
    # Redact linked content but keep the scope mismatch through every replay.
    if not fixed_profile(detail):
        data["additional_records_present"] = True
    for name, keys in (
        ("warden_policy", ("max_requests_per_run",)),
        ("warden_audit", ("integrity", "completeness", "record_count", "checked_at")),
        (
            "receipt_reconciliation",
            ("matched", "expected", "received", "attempts", "results"),
        ),
        ("verification", CATEGORIES.values()),
        ("timestamps", BOUNDARIES),
        (
            "metrics",
            (
                *TOTALS,
                "total_run_ms",
                "change_to_finding_ms",
                "change_to_verification_ms",
            ),
        ),
    ):
        data[name] = _narrow(detail.get(name) or {}, keys)
    for name, keys in (
        (
            "receipts",
            (
                "receipt_id",
                "run_id",
                "target_ref",
                "outcome",
                "state",
                "replay_blocked",
            ),
        ),
        ("rules", ("category", "outcome")),
    ):
        data[name] = [_narrow(item, keys) for item in detail.get(name) or []]
    return result


def _outcomes(detail: dict) -> tuple[dict, int, int]:
    """Cross-check the catalogue and verifier. Never select the last duplicate."""
    grouped = {category: [] for category in CATEGORIES}
    invalid = 0
    for rule in detail["rules"]:
        if rule.get("category") not in grouped:
            invalid += 1
        else:
            grouped[rule["category"]].append(rule.get("outcome"))
    outcomes = {}
    for category, field in CATEGORIES.items():
        value = detail["verification"].get(field)
        if len(grouped[category]) != 1 or value is None:
            continue
        if grouped[category] != [value] or value not in (
            *BINARY,
            "inconclusive",
            "unsupported",
            "unavailable",
        ):
            invalid += 1
            continue
        outcomes[category] = value
    if len(outcomes) == len(CATEGORIES) and all(
        value in BINARY for value in outcomes.values()
    ):
        aggregate = "violation" if "violation" in outcomes.values() else "secure"
        if detail.get("overall_verdict", aggregate) != aggregate:
            invalid += 1
    return outcomes, sum(max(len(items) - 1, 0) for items in grouped.values()), invalid


def verified_decisions(detail: dict) -> bool:
    """Require one binary catalogue verdict per verifier field, with no extras."""
    outcomes, duplicates, invalid = _outcomes(detail)
    return (
        not duplicates
        and not invalid
        and set(outcomes) == set(CATEGORIES)
        and all(value in BINARY for value in outcomes.values())
    )


def _expected(labels: list, revisions: set[str]) -> dict:
    expected = {}
    for case in labels:
        key = (case["revision"], case["category"])
        if (
            key in expected
            or key[0] not in revisions
            or key[1] not in CATEGORIES
            or case["expected"] not in BINARY
        ):
            raise ValueError("invalid or repeated evaluation label")
        expected[key] = case["expected"]
    if len(expected) != len(revisions) * len(CATEGORIES):
        raise ValueError("missing evaluation labels")
    return expected


def evaluate(*, metadata: dict, bindings: list, labels: list, records) -> dict:
    """Ignore unrelated history in one pass, retaining only the exact requested IDs."""
    revisions = {b["revision"] for b in bindings}
    ids = [b["run_id"] for b in bindings]
    selected = set(ids)
    if (
        len(selected) != len(ids)
        or len(revisions) != len(ids)
        or len(ids) > len(DESIGN)
        or any(not re.fullmatch(r"run-[A-Za-z0-9._-]{1,124}", i) for i in ids)
        or any(not re.fullmatch(r"lab-bench-[0-9]+", rev) for rev in revisions)
    ):
        raise ValueError("invalid or duplicate evaluation bindings")
    expected = _expected(labels, revisions)
    mix = sorted(
        sum(expected[rev, cat] == "violation" for cat in CATEGORIES)
        for rev in revisions
    )
    if len(ids) == len(DESIGN) and mix != DESIGN:
        raise ValueError("unexpected evaluation design")
    by_id, seen = {}, Counter()
    for row in records:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("run_id"), str)
            or row["run_id"] not in selected
        ):
            continue
        run_id = row["run_id"]
        seen[run_id] += 1
        if seen[run_id] == 1:
            try:
                by_id[run_id] = projection(row)
            except (KeyError, TypeError, AttributeError):
                by_id[run_id] = {"run_id": run_id, "status": "malformed", "detail": {}}
    observations, measurements, failed, snapshot = [], [], [], []
    counts = dict.fromkeys(("tp", "fp", "tn", "fn", "inconclusive", "unsupported"), 0)
    duplicate_decisions = invalid = 0
    for binding in bindings:
        run_id, revision = binding["run_id"], binding["revision"]
        row = by_id.get(run_id)
        if seen[run_id] != 1:
            failed.append(
                {"run_id": run_id, "reason": "duplicate" if row else "missing"}
            )
            continue
        snapshot.append(row)
        try:
            d = row["detail"]
            if row.get("revision") != revision or any(
                record.get(key, metadata[key]) != metadata[key]
                for record in (row, d)
                for key in (
                    "session",
                    "implementation_sha",
                    "image_digest",
                    "evaluation_id",
                )
            ):
                raise ValueError("binding mismatch")
            if not accepted(row):
                raise ValueError("run unaccepted")
            outcomes, duplicates, invalid_rows = _outcomes(d)
            duplicate_decisions += duplicates
            invalid += invalid_rows
            totals = {key: d["metrics"][key] for key in TOTALS}
            if any(type(value) is not int or value < 0 for value in totals.values()):
                raise ValueError("invalid measurements")
            measured = timing(d)
            if not (
                _instant(metadata["started_at"])
                <= _instant(measured["event_received_at"])
                and _instant(measured["run_completed_at"])
                <= _instant(metadata["finished_at"])
                and (
                    not measured["dashboard_presented_at"]
                    or _instant(measured["dashboard_presented_at"])
                    <= _instant(metadata["finished_at"])
                )
            ):
                raise ValueError("run outside evaluation window")
            measurements.append({**binding, **totals, **measured})
        except (KeyError, ValueError, TypeError, OverflowError, AttributeError):
            failed.append({"run_id": run_id, "reason": "invalid_or_unaccepted"})
            continue
        for category, outcome in outcomes.items():
            observations.append({**binding, "category": category, "observed": outcome})
            truth = expected[revision, category]
            if outcome == "violation":
                counts["tp" if truth == "violation" else "fp"] += 1
            elif outcome == "secure":
                counts["fn" if truth == "violation" else "tn"] += 1
            else:
                counts[
                    "unsupported" if outcome == "unsupported" else "inconclusive"
                ] += 1
    binary = sum(counts[key] for key in ("tp", "tn", "fp", "fn"))
    counts["missing"] = EXPECTED - len(observations)
    complete = binary == EXPECTED and not invalid and not metadata.get("interrupted")
    duplicate_runs = sum(n - 1 for n in seen.values())
    report = {
        **metadata,
        "kind": "developer_performed_heldout",
        "dataset": "synthetic_lab",
        "independently_reviewed": False,
        "status": "complete" if complete else "withheld",
        "configurations": len(DESIGN),
        "positive_case_mix": mix,
        "bindings": bindings,
        "run_ids": ids,
        "measurements": measurements,
        "failed_runs": len(failed),
        "failures": failed,
        "unbound_runs": len(DESIGN) - len(bindings),
        "duplicate_runs": duplicate_runs,
        "duplicate_decisions": duplicate_decisions,
        "invalid_decisions": invalid,
        "cases": EXPECTED,
        "submitted_cases": len(observations),
        "coverage_pct": 100 * binary / EXPECTED,
        "completion_pct": 100 * len(observations) / EXPECTED,
        "run_completion_pct": 100 * len(measurements) / len(DESIGN),
        "counts": counts,
        **rates(counts, complete=complete),
        **{
            key: sum(row[key] for row in measurements)
            if len(measurements) == len(DESIGN)
            else None
            for key in TOTALS
        },
        **{
            name: latency(m[key] for m in measurements)
            for name, key in (
                ("finding_latency_ms", "event_to_finding_ms"),
                ("verification_latency_ms", "event_to_verification_ms"),
                ("presentation_latency_ms", "event_to_presentation_ms"),
            )
        },
        "labels_path": "heldout.labels.json",
        "observations_path": "heldout.observations.json",
        "limitations": [
            "Developer-owned labels on one synthetic application. No independent review.",
            "Four configurations share a fixed seven-rule catalogue.",
            "T0 begins at event receipt. Presentation requires a measured T6 from the same run.",
        ],
    }
    data = {"labels": labels, "observations": observations, "runs": snapshot}
    report["artifacts"] = {key: _digest(value) for key, value in data.items()}
    return {**data, "summary": report}


def _digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def _write_json(path: Path, value) -> None:
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")
    temp.replace(path)


@contextmanager
def _publishing(folder):
    # Never replace a newer pending pointer while writing the compatibility files.
    marker = folder / ".heldout-publishing"
    with marker.open("x", encoding="utf-8"):
        pass
    try:
        yield
    finally:
        marker.unlink()


def start(folder: Path, session: str, implementation: dict, started_at: str) -> dict:
    metadata = {
        "evaluation_id": uuid.uuid4().hex,
        "session": session,
        "implementation_sha": implementation["implementation_sha"],
        "image_digest": implementation["image_digest"],
        "started_at": started_at,
    }
    # Invalidate any previous current pointer even if the process exits mid-trial.
    with _publishing(folder):
        _write_json(folder / FILENAME, {**metadata, "status": "pending"})
    return metadata


def save(folder: Path, trial: dict) -> None:
    identifier = trial["summary"]["evaluation_id"]
    if not re.fullmatch(r"[a-f0-9]{32}", identifier):
        raise ValueError("invalid evaluation identifier")
    archive = folder / "evaluations" / identifier
    archive.mkdir(parents=True, exist_ok=False)
    for name in ("labels", "observations", "runs", "summary"):
        _write_json(archive / f"heldout.{name}.json", trial[name])
    with _publishing(folder):
        current = json.loads((folder / FILENAME).read_text(encoding="utf-8"))
        if (
            current.get("evaluation_id") != identifier
            or current.get("status") != "pending"
        ):
            raise ValueError("a different evaluation started before publication")
        for name in ("labels", "observations", "runs", "summary"):
            _write_json(folder / f"heldout.{name}.json", trial[name])


def validate(folder: Path, session: str, implementation: dict) -> dict:
    """A20 replays the exact archived observations. A summary alone cannot pass."""
    summary = json.loads((folder / FILENAME).read_text(encoding="utf-8"))
    if (
        summary.get("status") != "complete"
        or summary.get("session") != session
        or implementation.get("implementation_dirty") is not False
        or summary.get("implementation_sha") != implementation["implementation_sha"]
        or summary.get("image_digest") != implementation["image_digest"]
        or not re.fullmatch(r"[a-f0-9]{32}", summary["evaluation_id"])
        or not re.fullmatch(r"[a-f0-9]{40}", summary["implementation_sha"])
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", summary["image_digest"])
        or any(summary.get(field) is None for field in ("precision", "recall", "f1"))
        or not nonnegative(summary["duration_ms"])
        or _instant(summary["finished_at"]) < _instant(summary["started_at"])
    ):
        raise ValueError("incomplete evaluation or mismatched build provenance")
    archive = folder / "evaluations" / summary["evaluation_id"]
    bundle = {}
    for name in ("runs", "observations", "labels", "summary"):
        filename = f"heldout.{name}.json"
        raw = (folder / filename).read_bytes()
        if raw != (archive / filename).read_bytes():
            raise ValueError("current evaluation differs from frozen evidence")
        bundle[name] = json.loads(raw)
    metadata = _narrow(
        summary,
        (
            "evaluation_id",
            "session",
            "implementation_sha",
            "image_digest",
            "started_at",
            "finished_at",
            "duration_ms",
            "interrupted",
        ),
    )
    replay = evaluate(
        metadata=metadata,
        bindings=summary["bindings"],
        labels=bundle["labels"],
        records=bundle["runs"],
    )
    if _digest(summary) != _digest(bundle["summary"]) or _digest(bundle) != _digest(
        replay
    ):
        raise ValueError("saved decisions, totals or provenance do not reconcile")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    args = parser.parse_args()
    try:
        provenance = json.loads(
            (args.session / "provenance.json").read_text(encoding="utf-8")
        )
        summary = validate(
            args.session, args.session.name, provenance["implementation"]
        )
        if provenance["session"] != args.session.name:
            raise ValueError("session mismatch")
    except (OSError, KeyError, TypeError, ValueError, AttributeError, OverflowError):
        print("Evaluation unavailable or inconsistent. A20 cannot pass.")
        return 1
    print(
        json.dumps(
            {
                key: summary[key]
                for key in (
                    "evaluation_id",
                    "status",
                    "run_ids",
                    "counts",
                    "coverage_pct",
                    "completion_pct",
                )
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
