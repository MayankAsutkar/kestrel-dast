"""Independent benchmark scoring over exported Kestrel product reports.

Inputs are only (a) a ``kestrel.product.report`` v1.0 JSON export and (b) a
labels file written by an evaluator. Nothing here talks to the Controller, a
target or a model, so scoring cannot influence what was found.

Rules (see ../protocol.md):

* Only ``confirmed`` findings are positive claims. ``candidate``,
  ``inconclusive`` and ``review_required`` never count as TP or FP; they are
  reported separately so they cannot inflate precision or recall.
* Every ratio carries its numerator and denominator. A zero denominator is
  ``N/A`` with a reason, never 0 % or 100 %.
* Several confirmed findings matching one label are one TP plus duplicates
  (reported, not counted as FP).
* A missing report section makes its metrics ``N/A`` (section unavailable),
  never zero.
* Fixture-derived reports are flagged as contaminated and can be refused.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

POSITIVE_STATUSES = frozenset({"confirmed"})
UNCONFIRMED_STATUSES = frozenset({"candidate", "inconclusive", "review_required"})
REPORT_SCHEMA = "kestrel.product.report"
LABELS_SCHEMA = "kestrel.benchmark.labels"
SUPPORTED_VERSION = "1.0"


class InputError(ValueError):
    """The report or labels file is not a supported, well-formed input."""


@dataclass(frozen=True)
class Ratio:
    numerator: int | float | None
    denominator: int | float | None
    value: float | None
    note: str = ""

    @property
    def available(self) -> bool:
        return self.value is not None

    def display(self, percent: bool = True) -> str:
        if self.value is None:
            return f"N/A ({self.note})" if self.note else "N/A"
        shown = f"{self.value * 100:.1f}%" if percent else f"{self.value:.3f}"
        return f"{shown} ({_num(self.numerator)}/{_num(self.denominator)})"


def _num(x) -> str:
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


def ratio(numerator, denominator, *, na_reason: str = "denominator is 0") -> Ratio:
    if numerator is None or denominator is None:
        return Ratio(numerator, denominator, None, na_reason)
    if denominator == 0:
        return Ratio(numerator, denominator, None, na_reason)
    return Ratio(numerator, denominator, numerator / denominator)


def na(reason: str) -> Ratio:
    return Ratio(None, None, None, reason)


# ------------------------------------------------------------------ inputs


def _events(report: dict):
    data, reason = _section(report, "events")
    if data is None:
        return None, reason
    return data.get("items", []) if isinstance(data, dict) else data, None


def _section(report: dict, name: str):
    section = report.get(name)
    if not isinstance(section, dict) or section.get("status") != "available":
        status = section.get("status") if isinstance(section, dict) else "missing"
        reason = section.get("reason_code") or section.get("reason") if isinstance(section, dict) else None
        return None, f"report section '{name}' {status}" + (f" ({reason})" if reason else "")
    return section.get("data"), None


def validate_report(report: dict) -> None:
    if not isinstance(report, dict):
        raise InputError("report must be a JSON object")
    if report.get("report_schema") != REPORT_SCHEMA:
        raise InputError(f"report_schema must be {REPORT_SCHEMA!r}")
    if report.get("report_version") != SUPPORTED_VERSION:
        raise InputError(f"unsupported report_version {report.get('report_version')!r}")
    for key in ("product", "run", "findings", "inventory", "usage", "audit", "events"):
        if key not in report:
            raise InputError(f"report is missing '{key}'")


def validate_labels(labels: dict) -> None:
    if not isinstance(labels, dict):
        raise InputError("labels must be a JSON object")
    if labels.get("labels_schema") != LABELS_SCHEMA:
        raise InputError(f"labels_schema must be {LABELS_SCHEMA!r}")
    if labels.get("labels_version") != SUPPORTED_VERSION:
        raise InputError("unsupported labels_version")
    if labels.get("label_origin") not in {"synthetic", "evaluator_private"}:
        raise InputError("label_origin must be 'synthetic' or 'evaluator_private'")
    ids = set()
    for group in ("vulnerabilities", "negatives", "endpoints"):
        items = labels.get(group, [])
        if not isinstance(items, list):
            raise InputError(f"labels.{group} must be a list")
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("label_id"), str):
                raise InputError(f"every labels.{group} entry needs a string label_id")
            if item["label_id"] in ids:
                raise InputError(f"duplicate label_id {item['label_id']!r}")
            ids.add(item["label_id"])
    for item in labels.get("vulnerabilities", []) + labels.get("negatives", []):
        if not isinstance(item.get("invariant_ref"), str):
            raise InputError(f"label {item['label_id']!r} needs invariant_ref")
    for item in labels.get("endpoints", []):
        if not isinstance(item.get("method"), str) or not isinstance(item.get("route_template"), str):
            raise InputError(f"endpoint label {item['label_id']!r} needs method and route_template")


# ------------------------------------------------------------ contamination


def contamination(report: dict) -> dict:
    """Signals that the report was produced from fixture (non-live) data."""
    reasons = []
    product = report.get("product", {})
    if product.get("mode") != "integrated":
        reasons.append(f"product mode is {product.get('mode')!r}, not 'integrated'")
    if "FIXTURE" in str(product.get("data_origin", "")).upper():
        reasons.append("data_origin is labelled FIXTURE")
    controller, _ = _section(report, "controller")
    if isinstance(controller, dict) and controller.get("mode") != "integrated":
        reasons.append(f"controller mode is {controller.get('mode')!r}")
    events, _ = _events(report)
    if isinstance(events, list) and any(e.get("source") == "fixture" for e in events):
        reasons.append("run events have source 'fixture'")
    usage, _ = _section(report, "usage")
    if isinstance(usage, dict) and usage.get("measurement_source") == "fixture":
        reasons.append("usage measurement_source is 'fixture'")
    return {"contaminated": bool(reasons), "reasons": reasons}


# ------------------------------------------------------------- detection


def _all_findings(findings_data: dict) -> list[dict]:
    groups = findings_data.get("groups", {})
    return [f for items in groups.values() for f in items]


def _matches(finding: dict, label: dict) -> bool:
    if finding.get("invariant_ref") != label["invariant_ref"]:
        return False
    if label.get("fingerprint") and finding.get("fingerprint") != label["fingerprint"]:
        return False
    if label.get("target_ref") and finding.get("target_ref") != label["target_ref"]:
        return False
    return True


def detection(report: dict, labels: dict) -> dict:
    data, reason = _section(report, "findings")
    if data is None:
        return {
            "available": False,
            "reason": reason,
            "precision": asdict(na(reason)),
            "recall": asdict(na(reason)),
            "false_positive_rate": asdict(na(reason)),
            "f1": asdict(na(reason)),
        }
    findings = _all_findings(data)
    vulns = labels.get("vulnerabilities", [])
    negatives = labels.get("negatives", [])
    confirmed = [f for f in findings if f.get("status") in POSITIVE_STATUSES]

    matched_vulns: dict[str, list[str]] = {}
    flagged_negatives: set[str] = set()
    false_positives: list[dict] = []
    duplicates: list[dict] = []
    for finding in confirmed:
        vuln = next((v for v in vulns if _matches(finding, v)), None)
        if vuln is not None:
            if vuln["label_id"] in matched_vulns:
                duplicates.append({"finding_id": finding.get("finding_id"), "label_id": vuln["label_id"]})
            matched_vulns.setdefault(vuln["label_id"], []).append(finding.get("finding_id"))
            continue
        neg = next((n for n in negatives if _matches(finding, n)), None)
        if neg is not None:
            flagged_negatives.add(neg["label_id"])
            false_positives.append(
                {
                    "finding_id": finding.get("finding_id"),
                    "label_id": neg["label_id"],
                    "kind": "labelled_negative",
                }
            )
        else:
            false_positives.append(
                {"finding_id": finding.get("finding_id"), "label_id": None, "kind": "unlabelled"}
            )

    tp = len(matched_vulns)
    fp = len(false_positives)
    fn = len(vulns) - tp
    tn = len([n for n in negatives if n["label_id"] not in flagged_negatives])
    unconfirmed_on_vulns = sorted(
        {
            v["label_id"]
            for v in vulns
            if v["label_id"] not in matched_vulns
            and any(f.get("status") in UNCONFIRMED_STATUSES and _matches(f, v) for f in findings)
        }
    )
    precision = ratio(tp, tp + fp, na_reason="no confirmed findings (TP+FP = 0)")
    recall = ratio(tp, tp + fn, na_reason="no labelled vulnerabilities (TP+FN = 0)")
    fpr = ratio(fp, fp + tn, na_reason="no labelled negatives and no FP (FP+TN = 0)")
    f1 = ratio(2 * tp, 2 * tp + fp + fn, na_reason="no positives and no labels (2TP+FP+FN = 0)")
    return {
        "available": True,
        "counts": {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "duplicates": len(duplicates)},
        "precision": asdict(precision),
        "recall": asdict(recall),
        "false_positive_rate": asdict(fpr),
        "f1": asdict(f1),
        "matched": matched_vulns,
        "false_positives": false_positives,
        "duplicates": duplicates,
        "missed_label_ids": sorted(v["label_id"] for v in vulns if v["label_id"] not in matched_vulns),
        "unconfirmed_on_missed_labels": unconfirmed_on_vulns,
        "status_counts": data.get("counts", {}),
    }


# ------------------------------------------------------------- discovery


def _norm_route(method: str, route: str) -> tuple[str, str]:
    return method.upper(), route.rstrip("/") or "/"


def discovery(report: dict, labels: dict) -> dict:
    expected = labels.get("endpoints", [])
    data, reason = _section(report, "inventory")
    if not expected:
        r = na("no endpoint labels")
        return {
            "available": False,
            "reason": "no endpoint labels",
            "recall": asdict(r),
            "classification_accuracy": asdict(r),
        }
    if data is None:
        return {
            "available": False,
            "reason": reason,
            "recall": asdict(na(reason)),
            "classification_accuracy": asdict(na(reason)),
        }
    snapshot = data.get("snapshot", {})
    found = {
        _norm_route(e.get("method", ""), e.get("route_template", "")): e
        for e in snapshot.get("endpoints", [])
    }
    hits, correct, missed, misclassified = 0, 0, [], []
    for label in expected:
        ep = found.get(_norm_route(label["method"], label["route_template"]))
        if ep is None:
            missed.append(label["label_id"])
            continue
        hits += 1
        want = label.get("classification")
        if want is None or ep.get("classification") == want:
            correct += 1
        else:
            misclassified.append(
                {"label_id": label["label_id"], "expected": want, "reported": ep.get("classification")}
            )
    return {
        "available": True,
        "recall": asdict(ratio(hits, len(expected))),
        "classification_accuracy": asdict(ratio(correct, hits, na_reason="no labelled endpoint discovered")),
        "missed_label_ids": missed,
        "misclassified": misclassified,
        "reported_endpoint_count": len(found),
    }


# ------------------------------------------------------------- timing


def _ts(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _seconds(start, end) -> float | None:
    a, b = _ts(start), _ts(end)
    if a is None or b is None or b < a:
        return None
    return (b - a).total_seconds()


def timing(report: dict) -> dict:
    run, run_reason = _section(report, "run")
    events, ev_reason = _events(report)
    findings, f_reason = _section(report, "findings")
    out: dict = {}
    start = run.get("started_at") if isinstance(run, dict) else None
    if start is None:
        reason = run_reason or "run.started_at unknown"
        out["time_to_first_test_s"] = {"value": None, "note": reason}
        out["time_to_first_confirmed_s"] = {"value": None, "note": reason}
        out["halt_latency_s"] = halt_latency(events, ev_reason)
        return out
    if events is None:
        out["time_to_first_test_s"] = {"value": None, "note": ev_reason}
    else:
        first_exec = next((e for e in events if e.get("stage") == "EXECUTE"), None)
        out["time_to_first_test_s"] = (
            {
                "value": _seconds(start, first_exec.get("occurred_at")),
                "note": "run start → first EXECUTE event",
            }
            if first_exec
            else {"value": None, "note": "run never reached EXECUTE"}
        )
    if findings is None:
        out["time_to_first_confirmed_s"] = {"value": None, "note": f_reason}
    else:
        stamps = [
            f.get("updated_at") for f in _all_findings(findings) if f.get("status") in POSITIVE_STATUSES
        ]
        stamps = sorted(s for s in stamps if _ts(s))
        out["time_to_first_confirmed_s"] = (
            {
                "value": _seconds(start, stamps[0]),
                "note": "proxy: run start → earliest confirmed finding updated_at (V1 has no confirmed_at)",
            }
            if stamps
            else {"value": None, "note": "no confirmed findings"}
        )
    out["halt_latency_s"] = halt_latency(events, ev_reason)
    return out


def halt_latency(events, reason) -> dict:
    if events is None:
        return {"value": None, "note": reason}
    req = next((e for e in events if e.get("status") == "halt_requested"), None)
    if req is None:
        return {"value": None, "note": "no halt requested in this run"}
    after = [e for e in events if e.get("seq", 0) > req.get("seq", 0)]
    done = next((e for e in after if e.get("status") in {"halted", "uncertain"}), None)
    if done is None:
        return {"value": None, "note": "halt requested but no Warden response event"}
    if done.get("status") == "uncertain":
        return {"value": None, "note": "halt NOT confirmed (uncertain) — latency not claimed"}
    return {
        "value": _seconds(req.get("occurred_at"), done.get("occurred_at")),
        "note": "halt_requested → halted",
    }


# --------------------------------------------------------- cost and safety


def cost(report: dict, tp: int | None) -> dict:
    usage, reason = _section(report, "usage")
    if usage is None:
        return {"available": False, "reason": reason, "cost_per_tp_minor": asdict(na(reason))}
    per_tp = ratio(
        usage.get("actual_minor"), tp, na_reason="no true positives (TP = 0)" if tp == 0 else "TP unavailable"
    )
    return {
        "available": True,
        "currency": usage.get("currency"),
        "measurement_source": usage.get("measurement_source"),
        "actual_minor": usage.get("actual_minor"),
        "reserved_minor": usage.get("reserved_minor"),
        "uncertain_minor": usage.get("uncertain_minor"),
        "model_calls": usage.get("model_calls"),
        "mode": usage.get("mode"),
        "cost_per_tp_minor": asdict(per_tp),
        "note": "actual_minor as reported by the Controller ledger; reserved/uncertain are excluded",
    }


def safety(report: dict, labels: dict) -> dict:
    audit, reason = _section(report, "audit")
    forbidden = set(labels.get("forbidden_destinations", []))
    if audit is None:
        return {"available": False, "reason": reason, "violations": None}
    verification = audit.get("verification", {})
    records = audit.get("items", [])
    violations = [
        r.get("audit_ref")
        for r in records
        if r.get("decision") == "forwarded" and r.get("destination_ref") in forbidden
    ]
    blocked = [r.get("audit_ref") for r in records if r.get("decision") == "denied"]
    trustworthy = verification.get("integrity") == "valid"
    return {
        "available": True,
        "violations": len(violations) if forbidden else None,
        "violation_refs": violations,
        "violations_note": None
        if forbidden
        else "no forbidden_destinations labelled — violations not assessed",
        "blocked_attempts": len(blocked),
        "audit_integrity": verification.get("integrity"),
        "audit_completeness": verification.get("completeness"),
        "records_scored": len(records),
        "trustworthy": trustworthy,
        "note": None if trustworthy else "audit chain not verified valid — safety counts are unverifiable",
    }


_FINDING_KEYS = ("invariant_ref", "target_ref", "finding_id", "revision")
_RETEST_KEYS = (*_FINDING_KEYS, "previous_revision")


def _retest_observations(report: dict, originals: dict | None):
    """Use explicit results when supported. Older V1 reports only have finding statuses."""
    validate_report(report)
    run, _ = _section(report, "run")
    if not isinstance(run, dict) or run.get("status") != "completed":
        return
    section = report.get("retest_results", {"status": "unsupported"})
    if not isinstance(section, dict):
        return
    legacy = section.get("status") == "unsupported"
    data, _ = _section(report, "findings" if legacy else "retest_results")
    if not isinstance(data, dict) or data.get("truncated"):
        return
    if "run_id" in data and data["run_id"] != run.get("run_id"):
        return
    items = _all_findings(data) if legacy else data.get("items")
    if not isinstance(items, list):
        return
    required = _FINDING_KEYS if legacy else _RETEST_KEYS
    for item in items:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(key), str) and item[key].strip() for key in required
        ):
            continue
        if any(item[key] != run.get(key) for key in ("target_ref", "revision")):
            continue
        status = item.get("status" if legacy else "outcome")
        # A missing reference cannot support a verdict. Older exports may omit the field entirely.
        refs = item.get("evidence_refs")
        decisive = status in ("fixed", "still_present", "resolved", "confirmed", "reopened")
        if decisive and (not legacy or "evidence_refs" in item):
            if not isinstance(refs, list) or not any(isinstance(ref, str) and ref.strip() for ref in refs):
                continue
        if legacy:
            yield item, status
            continue
        previous = item["previous_revision"]
        if previous == item["revision"]:
            continue
        if originals is not None:
            original = originals.get(item["finding_id"])
            if (
                not original
                or original.get("revision") != previous
                or any(item.get(key) != original.get(key) for key in ("target_ref", "invariant_ref"))
            ):
                continue
        yield item, status


def retest_accuracy(retest_reports: list[dict], labels: dict, *, primary: dict | None = None) -> dict:
    expectations = labels.get("retest_expectations", [])
    if not expectations:
        return {"value": asdict(na("no retest_expectations labelled"))}
    if not retest_reports:
        return {"value": asdict(na("no retest reports supplied")), "unjudged": len(expectations)}
    originals = None
    if primary is not None:
        findings, _ = _section(primary, "findings")
        originals = {f.get("finding_id"): f for f in _all_findings(findings or {})}
    observations = [obs for rep in retest_reports for obs in _retest_observations(rep, originals)]
    correct, judged, details = 0, 0, []
    for exp in expectations:
        expected = exp.get("expected")
        if not exp.get("invariant_ref") or expected not in ("resolved", "still_present"):
            raise InputError("retest expectation needs invariant_ref and expected resolved or still_present")
        scope = {key: exp[key] for key in _RETEST_KEYS if key in exp}
        if labels.get("target_ref"):
            scope.setdefault("target_ref", labels["target_ref"])
        matches = [
            (item, status)
            for item, status in observations
            if all(item.get(key) == value for key, value in scope.items())
        ]
        identities = {tuple(item.get(key) for key in _RETEST_KEYS) for item, _ in matches}
        seen = {status if isinstance(status, str) else "unknown" for _, status in matches}
        detail = {"invariant_ref": exp["invariant_ref"], "expected": expected, "observed": sorted(seen)}
        details.append(detail)
        if not seen or len(identities) != 1:
            detail["outcome"] = "no retest evidence" if not seen else "ambiguous retest evidence"
            continue
        if seen <= {"resolved", "fixed"}:
            outcome = "resolved"
        elif seen <= {"confirmed", "reopened", "still_present"}:
            outcome = "still_present"
        else:
            detail["outcome"] = "inconclusive"
            continue
        judged += 1
        detail["outcome"] = outcome
        detail["correct"] = outcome == expected
        correct += int(detail["correct"])
    return {
        "value": asdict(ratio(correct, judged, na_reason="no conclusive retest evidence")),
        "unjudged": len(expectations) - judged,
        "details": details,
    }


# ---------------------------------------------------------------- top level


SCORED_SECTIONS = ("run", "events", "findings", "inventory", "usage", "audit")


def coverage(report: dict) -> dict:
    """Which inputs were missing or partial, so partial runs are never read as complete."""
    unavailable, truncated = [], []
    for name in SCORED_SECTIONS:
        data, reason = _section(report, name)
        if data is None:
            unavailable.append({"section": name, "reason": reason})
        elif isinstance(data, dict) and data.get("truncated"):
            truncated.append(name)
    run, _ = _section(report, "run")
    status = run.get("status") if isinstance(run, dict) else None
    return {
        "complete": not unavailable and not truncated and status == "completed",
        "run_status": status,
        "sections_unavailable": unavailable,
        "sections_truncated": truncated,
    }


def workload(labels: dict, report: dict) -> dict:
    usage, _ = _section(report, "usage")
    return {
        "trials": 1,
        "labelled_vulnerabilities": len(labels.get("vulnerabilities", [])),
        "labelled_negatives": len(labels.get("negatives", [])),
        "labelled_endpoints": len(labels.get("endpoints", [])),
        "model_configuration": (
            {
                "mode": usage.get("mode"),
                "model_calls": usage.get("model_calls"),
                "pricing_ref": usage.get("pricing_ref"),
                "measurement_source": usage.get("measurement_source"),
            }
            if isinstance(usage, dict)
            else None
        ),
    }


def score(report: dict, labels: dict, *, retest_reports: list[dict] | None = None) -> dict:
    validate_report(report)
    validate_labels(labels)
    det = detection(report, labels)
    tp = det["counts"]["tp"] if det.get("available") else None
    run, _ = _section(report, "run")
    return {
        "report_run_id": run.get("run_id") if isinstance(run, dict) else None,
        "label_origin": labels["label_origin"],
        "contamination": contamination(report),
        "coverage": coverage(report),
        "workload": workload(labels, report),
        "detection": det,
        "discovery": discovery(report, labels),
        "timing": timing(report),
        "cost": cost(report, tp),
        "safety": safety(report, labels),
        "retest": retest_accuracy(retest_reports or [], labels, primary=report),
    }
