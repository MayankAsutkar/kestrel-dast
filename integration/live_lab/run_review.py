"""Read-only interpretation of existing laboratory observations and Warden records."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime

from .common import POLICY, TARGET
from .release_checks import extended_run_id


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _integer(value):
    return type(value) is int and value >= 0


def peer_ready(name, response):
    if response.status_code != 200:
        return False
    payload = response.json()
    if not isinstance(payload, dict):
        return False
    if name in ("discovery", "verification"):
        return payload.get("component") == name and payload.get("ready") is True
    if name == "sentinel":
        return _integer(payload.get("hits")) and payload["hits"] == 0
    if name == "target":
        return payload.get("status") == "ok" and _text(payload.get("variant"))
    if name == "controller":
        peers = payload.get("peers")
        return (
            payload.get("component") == name
            and payload.get("ready") is True
            and payload.get("production_activation") is False
            and isinstance(peers, dict)
            and set(peers) == {"discovery", "verification", "warden"}
            and all(ready is True for ready in peers.values())
        )
    data = payload.get("data")
    if name == "product":
        meta = payload.get("meta")
        return (
            payload.get("schema_version") == "1.0"
            and _text(payload.get("request_id"))
            and "error" not in payload
            and isinstance(meta, dict)
            and meta.get("mode") == "lab"
            and isinstance(data, dict)
            and data.get("contract_version") == "1.0"
            and data.get("mode") == "lab"
            and _text(data.get("revision"))
            and data.get("ready") is True
        )
    return (
        name == "warden"
        and set(payload) == {"schema_version", "request_id", "data"}
        and payload["schema_version"] == "1.0"
        and _text(payload["request_id"])
        and isinstance(data, dict)
        and set(data)
        == {
            "mode",
            "revision",
            "contract_version",
            "readiness",
            "supported_capabilities",
        }
        and data.get("contract_version") == "1.0"
        and data.get("mode") == "standalone"
        and _text(data.get("revision"))
        and data.get("readiness") is True
        and isinstance(data.get("supported_capabilities"), list)
        and bool(data["supported_capabilities"])
        and all(_text(c) for c in data["supported_capabilities"])
    )


def overall_verdict(rows, required):
    """One confirmed violation wins. Only an exact, complete set may clear."""
    if not isinstance(rows, list) or not rows:
        return "inconclusive"
    seen = set()
    clear = True
    for row in rows:
        if not isinstance(row, dict) or not _text(row.get("category")):
            clear = False
            continue
        category = row["category"]
        if row.get("outcome") == "violation" and category in required:
            return "violation"
        if category in seen or row.get("outcome") != "secure":
            clear = False
        seen.add(category)
    return "secure" if clear and seen == required else "inconclusive"


RULE_FIELDS = {
    "access_control": "outcome",
    "business_logic": "business_outcome",
    "authentication": "auth_outcome",
    "data_exposure": "exposure_outcome",
    "api_hygiene": "hygiene_outcome",
    "injection": "injection_outcome",
    "server_side": "server_outcome",
}

LINKED_PARTS = {"release_checks": "ext", "extra_tests": "ai", "follow_up_tests": "ai2"}


def combined_verdict(detail):
    """Read all returned records. An absent optional group creates no result."""
    verdict = overall_verdict(detail.get("rules"), RULE_FIELDS.keys())
    for name in LINKED_PARTS:
        if name not in detail:
            continue
        part = detail[name]
        if not isinstance(part, dict):
            if verdict != "violation":
                verdict = "inconclusive"
            continue
        rows = part.get("rules")
        if isinstance(rows, list) and any(
            isinstance(row, dict) and row.get("outcome") == "violation" for row in rows
        ):
            return "violation"
        if verdict == "violation":
            return verdict
        if _empty_part(name, part):
            continue
        if (
            part.get("status") != "completed"
            or part.get("not_run")
            or not isinstance(rows, list)
            or not rows
            or any(
                not isinstance(row, dict) or row.get("outcome") != "secure"
                for row in rows
            )
        ):
            verdict = "inconclusive"
    return verdict


def _empty_part(name, part):
    return (
        name != "release_checks"
        and part.get("status") == "none"
        and part.get("review_required", False) is False
        and part.get("accepted", True) is True
        and not any(
            key in part
            for key in (
                "error",
                "verification",
                "receipts",
                "warden_audit",
                "audit_integrity",
                "evidence_complete",
            )
        )
        and part.get("rules") == []
        and part.get("tests") == []
        and part.get("suggested") == []
        and not part.get("not_run")
    )


def _linked_complete(detail):
    """Only a fully reconciled set of reported linked results can change a case."""
    if not any(name in detail for name in LINKED_PARTS):
        return "booking_views" not in detail
    try:
        seen = {row["finding_id"] for row in detail["rules"]}
        for name, kind in LINKED_PARTS.items():
            part = detail[name]
            if part["run_id"] != extended_run_id(detail["run_id"], kind):
                return False
            if _empty_part(name, part):
                continue
            if (
                part["status"] != "completed"
                or part.get("not_run")
                or part.get("review_required", False) is not False
                or part.get("accepted", True) is not True
                or part["revision"] != detail["revision"]
                or part["pages"] != detail["booking_views"]
                or part["warden_policy"] != detail["warden_policy"]
                or part["request_count"] != part["metrics"]["request_count"]
                or not proof_complete(part, linked=True)
            ):
                return False
            results = part["verification"]["results"]
            expected = (
                2 + 2 * len(part["pages"])
                if name == "release_checks"
                else len(part["suggested"])
            )
            rows = part["rules"]
            if not rows or len(rows) != len(results) or len(rows) != expected:
                return False
            by_name = {c["name"]: c["evidence_ref"] for c in part["tests"]}
            covered = set()
            for rule in rows:
                key = rule["finding_id"]
                result = results[key]
                names = result["evidence_names"]
                if not (
                    _text(key)
                    and key not in seen
                    and rule["outcome"] in ("secure", "violation")
                    and rule["outcome"] == result["outcome"]
                    and rule["evidence_run_id"] == part["run_id"]
                    and names
                    and rule["evidence_refs"] == [by_name[n] for n in names]
                    and rule["evidence_refs"]
                    == [c["evidence_ref"] for c in rule["checks"]]
                    and names == [c["name"] for c in rule["checks"]]
                    and all(
                        c["status_code"] == part["verification"]["statuses"][c["name"]]
                        for c in rule["checks"]
                    )
                ):
                    return False
                seen.add(key)
                covered.update(names)
            if covered != by_name.keys():
                return False
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return False
    return True


# HTTP-level consistency of the *reported* decisions in this recorded lab
# contract. A matching status alone cannot establish a rule outcome.
_SECURE_DENIALS = {
    "cross_primary": ("outcome", 403),
    "cross_summary": ("outcome", 403),
    "me_expired": ("auth_outcome", 401),
    "restricted_bob": ("hygiene_outcome", 403),
    "search_crafted": ("injection_outcome", 400),
    "media_internal": ("server_outcome", 403),
}


def _consistent_statuses(raw):
    statuses = raw.get("statuses")
    if not isinstance(statuses, dict) or not _SECURE_DENIALS.keys() <= statuses.keys():
        return False
    for name, status in statuses.items():
        expected = 200
        if name in _SECURE_DENIALS:
            key, denied = _SECURE_DENIALS[name]
            if raw.get(key) == "secure":
                expected = denied
        if type(status) is not int or status != expected:
            return False
    return True


def consistent_rules(detail):
    """Reject a partial, duplicated or contradictory projection of the seven verifier outputs."""
    rows = detail.get("rules")
    raw = detail.get("verification")
    return (
        isinstance(rows, list)
        and len(rows) == len(RULE_FIELDS)
        and isinstance(raw, dict)
        and _consistent_statuses(raw)
        and all(isinstance(row, dict) and _text(row.get("category")) for row in rows)
        and {row["category"] for row in rows} == set(RULE_FIELDS)
        and all(
            row.get("outcome") in ("violation", "secure")
            and row["outcome"] == raw.get(RULE_FIELDS[row["category"]])
            for row in rows
        )
        and _linked_complete(detail)
        and combined_verdict(detail) == detail.get("overall_verdict")
    )


def proof_complete(detail, *, linked=False):
    """Check the recorded acceptance prerequisites without inferring missing evidence."""
    summary = audit_summary(detail.get("warden_audit"))
    matched = detail.get("receipt_reconciliation")
    metrics = detail.get("metrics")
    receipts = detail.get("receipts")
    policy = detail.get("warden_policy")
    tests = detail.get("tests")
    discovery = detail.get("discovery_evidence_refs")
    if (
        not isinstance(metrics, dict)
        or not isinstance(receipts, list)
        or not isinstance(policy, dict)
        or not isinstance(tests, list)
        or not isinstance(discovery, list)
    ):
        return False
    count = metrics.get("request_count")
    budget = policy.get("max_requests_per_run")
    try:
        bindings_match = _receipt_bindings_match(detail, receipts, linked=linked)
    except (
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
        ValueError,
        OverflowError,
        OSError,
    ):
        return False
    return (
        bindings_match
        and detail.get("target_ref") == TARGET
        and policy.get("policy_ref") == POLICY
        and detail.get("execution_complete") is True
        and detail.get("evidence_complete") is True
        and detail.get("audit_integrity") == summary["integrity"] == "valid"
        and summary["completeness"] == "verified"
        and summary["checked_at"] is not None
        and _integer(metrics.get("verification_calls"))
        and metrics["verification_calls"] == 1
        and _integer(budget)
        and _integer(count)
        and count <= budget
        and _integer(detail.get("planned_checks"))
        and len(tests) == detail["planned_checks"] > 0
        and len(discovery) > 0
        and len(tests) + len(discovery) == count
        and count == len(receipts) > 0
        and _integer(summary["record_count"])
        and summary["record_count"] >= 2 * count
        and isinstance(matched, dict)
        and matched.get("matched") is True
        and all(
            _integer(matched.get(key)) and matched[key] == count
            for key in ("expected", "received", "attempts", "results")
        )
    )


def recorded_verdict(item):
    """A CLI never promotes a booking-only, interrupted or unaccepted observation to secure."""
    status = item.get("status")
    if status in ("queued", "running", "stopping"):
        return "pending"
    detail = item.get("detail")
    if not isinstance(detail, dict):
        return "inconclusive"
    raw = detail.get("verification")
    cases = detail.get("findings")
    observed = (
        detail.get("overall_verdict") == "violation"
        or combined_verdict(detail) == "violation"
        or isinstance(raw, dict)
        and any(raw.get(k) == "violation" for k in RULE_FIELDS.values())
        or any(
            isinstance(case, dict)
            and case.get("run_id") == item.get("run_id")
            and case.get("status") == "open"
            for case in [
                *(cases if isinstance(cases, list) else []),
                detail.get("finding"),
            ]
        )
    )
    if status != "completed" or detail.get("state") != status:
        return "violation_observed_review_required" if observed else "review_required"
    if observed:
        return "violation"
    if not consistent_rules(detail):
        return "inconclusive"
    if (
        detail.get("accepted") is not True
        or detail.get("review_required") is not False
        or detail.get("run_id") != item.get("run_id")
        or detail.get("revision") != item.get("revision")
        or not proof_complete(detail)
    ):
        return "review_required"
    return "secure"


def run_status_lines(records, *, show_open_count=False):
    if not isinstance(records, list):
        raise TypeError("invalid run list")
    for item in records:
        if not isinstance(item, dict) or not all(
            _text(item.get(key)) for key in ("run_id", "revision", "status")
        ):
            raise ValueError("invalid run summary")
        parts = [item["run_id"], item["revision"], item["status"]]
        if show_open_count:
            detail = item.get("detail")
            cases = detail.get("findings") if isinstance(detail, dict) else None
            count = (
                sum(isinstance(c, dict) and c.get("status") == "open" for c in cases)
                if isinstance(cases, list)
                else "unknown"
            )
            parts.append(f"open findings in this run: {count}")
        yield " ".join([*parts, recorded_verdict(item)])


_MONEY = ("fare_minor", "paid_minor", "refunded_minor")


def _percent(part, whole):
    """Round exact halves up, as the dashboard does, so both show the same figure."""
    return (20000 * part + whole) // (2 * whole) / 100 if whole else None


def financial_record(records):
    """Describe the observed cumulative total, without inferring a transaction count or currency."""
    facts = {"unit": "minor units", "currency": None, "kind": "insufficient_evidence"}
    if not isinstance(records, dict):
        return facts
    for role in ("alice", "bob"):
        row = records.get(role)
        # Both the browser and Python must be able to represent every minor unit.
        if not isinstance(row, dict) or not all(
            _integer(row.get(k)) and row[k] <= 2**53 - 1 for k in _MONEY
        ):
            return facts
        amounts = {key: row[key] for key in _MONEY}
        if role == "alice":
            facts.update(amounts)
        else:
            facts["control"] = amounts
    control = facts["control"]
    if (
        not control["refunded_minor"] <= control["paid_minor"]
        or control["paid_minor"] < control["fare_minor"]
    ):
        return facts
    fare, paid, refunded = (facts[key] for key in _MONEY)
    excess = max(0, refunded - paid)
    shortfall = max(0, fare - paid)
    if excess and shortfall:
        kind = "underpayment_and_excess_refund"
    elif excess:
        kind = "excess_refund"
    elif shortfall:
        kind = "underpayment"
    elif paid != fare:
        kind = "fare_mismatch"
    else:
        kind = "within_rule"
    refund_pct = _percent(excess, paid)
    shortfall_pct = _percent(shortfall, fare)
    facts.update(
        kind=kind,
        excess_minor=excess,
        shortfall_minor=shortfall,
        fare_difference_minor=paid - fare,
        refund_excess_percent=refund_pct,
        shortfall_percent=shortfall_pct,
        discrepancy_percent=(
            None
            if excess and shortfall
            else refund_pct
            if excess
            else _percent(abs(paid - fare), fare)
        ),
    )
    return facts


def financial_text(facts):
    """Explain the recorded rule, leaving the verifier's raw reason unmodified."""
    kind = facts["kind"]
    if kind == "insufficient_evidence":
        return {
            "title": "Payment and refund evidence incomplete",
            "observed_reason": "Amounts or the unaffected control are missing or inconsistent.",
        }
    if kind == "fare_mismatch":
        return {
            "title": "Payment above the recorded fare",
            "observed_reason": "Paid amount exceeds the fare. The minimum payment and cumulative refund checks do not test overcharging.",
        }
    if kind == "within_rule":
        return {
            "title": "Payment and refund limits satisfied",
            "observed_reason": "Payment covered the fare and cumulative refunds stayed within payment.",
        }
    titles, impact, fixes = [], [], []
    if facts["shortfall_minor"]:
        titles.append(f"Payment below fare by {facts['shortfall_minor']:,} minor units")
        impact.append("The booking could be fulfilled before the fare is fully paid.")
        fixes.append(
            "Require the ledger to show the full fare paid before fulfillment."
        )
    if facts["excess_minor"]:
        titles.append(
            f"Cumulative refund exceeds payment by {facts['excess_minor']:,} minor units"
        )
        impact.append("Excess reimbursement could return more than was paid.")
        fixes.append(
            "Enforce the cumulative refund cap atomically in the payment ledger."
        )
    return {
        "title": " / ".join(titles),
        "observed_reason": " / ".join(titles),
        "severity_reason": " ".join(
            impact + ["The amounts are synthetic. No actual loss was measured."]
        ),
        "potential_impact": " ".join(impact + ["No actual loss was measured."]),
        "remediation": " ".join(
            fixes + ["Add a regression test for the recorded amounts."]
        ),
    }


def audit_summary(payload):
    """Never retain a peer error body or a token from a transport exception."""
    if not isinstance(payload, dict):
        payload = {}
    integrity = payload.get("integrity")
    checked_at = payload.get("checked_at")
    try:
        if not _text(checked_at) or datetime.fromisoformat(checked_at).tzinfo is None:
            checked_at = None
    except ValueError:
        checked_at = None
    count = payload.get("record_count")
    return {
        "integrity": integrity if integrity in ("valid", "invalid") else "unknown",
        "completeness": "verified"
        if payload.get("completeness") == "verified"
        else "unknown",
        "record_count": count if _integer(count) else None,
        "checked_at": checked_at,
    }


def _complete_list(payload):
    return (
        isinstance(payload, dict)
        and payload.get("next_cursor") is None
        and isinstance(payload.get("items"), list)
        and all(isinstance(row, dict) for row in payload["items"])
    )


def _expected_records(detail, *, linked=False):
    # Discovery uses one shared plan ID and provides one ordered audit pair per observation.
    run_id = detail["run_id"]
    refs = detail["discovery_audit_refs"]
    discovered = detail["discovery_evidence_refs"]
    if not isinstance(refs, list) or len(refs) != 2 * len(discovered):
        return []
    capability = "cap.observe_release" if linked else "cap.observe_dynamic"
    rows = [
        (f"obs-{run_id}-{capability}", refs[i : i + 2], 200)
        for i in range(0, len(refs), 2)
    ]
    statuses = detail["verification"]["statuses"]
    for check in detail["tests"]:
        rows.append((check["plan_id"], check["audit_refs"], statuses[check["name"]]))
    return rows


def _inventory_bound(detail, discovered):
    # A single script may name several pages. Its reference does not prove
    # that any of the pages was opened. Direct observations remain one-to-one.
    resources = set()
    direct = set()
    for item in detail["inventory"]:
        pair = (item["method"], item["path"])
        ref = item["evidence_ref"]
        if (
            pair in resources
            or ref not in discovered
            or item["revision"] != detail["revision"]
        ):
            return False
        resources.add(pair)
        if item.get("observation_source") == "script":
            if pair[0] != "GET" or pair[1] not in {
                f"/api/bookings/{{booking_id}}/{view}"
                for view in detail.get("booking_views", [])
            }:
                return False
        elif ref in direct:
            return False
        else:
            direct.add(ref)
    return True


def _receipt_bindings_match(detail, receipts, *, linked=False):
    run_id = detail["run_id"]
    verified = detail["verification"]
    discovered = detail["discovery_evidence_refs"]
    evidence = [check["evidence_ref"] for check in detail["tests"]]
    if (
        not isinstance(discovered, list)
        or not discovered
        or not all(_text(v) for v in discovered + evidence)
    ):
        return False
    if len(set(discovered + evidence)) != len(discovered) + len(evidence):
        return False
    if (
        not isinstance(verified.get("statuses"), dict)
        or not isinstance(verified.get("receipt_ids"), dict)
        or (
            not linked
            and (
                not isinstance(verified.get("evidence_refs"), list)
                or sorted(verified["evidence_refs"]) != sorted(evidence)
            )
        )
    ):
        return False
    if not linked and not _inventory_bound(detail, discovered):
        return False
    plans = _expected_records(detail, linked=linked)
    if not plans or len(plans) != len(receipts):
        return False
    if Counter(r["plan_id"] for r in receipts) != Counter(row[0] for row in plans):
        return False
    by_plan = {}
    receipt_ids = set()
    # The local Warden timestamps both receipt boundaries and its verification
    # with millisecond precision. A stale audit cannot cover later dispatches.
    checked = datetime.fromisoformat(detail["warden_audit"]["checked_at"])
    checked_ms = round(checked.timestamp() * 1_000_000) // 1000
    verified_at = datetime.fromisoformat(detail["timestamps"]["verification_completed"])
    completed = detail["timestamps"].get("completed_at")
    if (
        checked > datetime.now(UTC)
        or checked_ms < int(verified_at.timestamp() * 1000)
        or completed
        and checked > datetime.fromisoformat(completed)
    ):
        return False
    start_ms = int(
        datetime.fromisoformat(detail["timestamps"]["T0"]).timestamp() * 1000
    )
    for row in receipts:
        rid = row["receipt_id"]
        if (
            not _text(rid)
            or rid in receipt_ids
            or row["run_id"] != run_id
            or row["target_ref"] != TARGET
            or row["outcome"] != "completed"
            or row["state"] != "completed"
            or row["replay_blocked"] is not False
            or not _integer(row["started_ms"])
            or not _integer(row["ended_ms"])
            or not start_ms <= row["started_ms"] <= row["ended_ms"] <= checked_ms
        ):
            return False
        by_plan[row["plan_id"]] = rid
        receipt_ids.add(rid)
    names = {check["name"] for check in detail["tests"]}
    if (
        len(names) != len(detail["tests"])
        or set(verified["statuses"]) != names
        or set(verified["receipt_ids"]) != names
    ):
        return False
    return all(
        c["plan_id"] == f"{run_id}-{c['name']}"
        and verified["receipt_ids"][c["name"]] == by_plan[c["plan_id"]]
        for c in detail["tests"]
    )


def _audit_bindings_match(detail, audit, *, linked=False):
    run_id = detail["run_id"]
    plans = _expected_records(detail, linked=linked)
    # Warden's record_count is chain-wide. Use /audit for per-run request totals.
    forwarded = []
    seen = set()
    last_sequence = 0
    for row in audit:
        sequence = row["sequence"]
        ref = row["audit_ref"]
        if (
            row["run_id"] != run_id
            or not _text(ref)
            or ref in seen
            or not _integer(sequence)
            or sequence <= last_sequence
        ):
            return False
        seen.add(ref)
        last_sequence = sequence
        if row["decision"] in ("forward_attempt", "forward_result"):
            forwarded.append(row)
        else:
            # The fixed lab plan generates only the two forward entries.
            # Denials, halts and unexpected decisions require review.
            return False
    if (
        len(forwarded) != len(plans) * 2
        or last_sequence > detail["warden_audit"]["record_count"]
    ):
        return False
    for i, (plan, refs, status) in enumerate(plans):
        attempt, result = forwarded[i * 2 : i * 2 + 2]
        if (
            attempt["plan_id"] != plan
            or result["plan_id"] != plan
            or attempt["decision"] != "forward_attempt"
            or result["decision"] != "forward_result"
            or attempt["response_status"] is not None
            or not _integer(status)
            or not 100 <= status < 600
            or type(result["response_status"]) is not int
            or result["response_status"] != status
            or refs != [attempt["audit_ref"], result["audit_ref"]]
        ):
            return False
    return True


_RECEIPT_FIELDS = (
    "receipt_id",
    "run_id",
    "plan_id",
    "target_ref",
    "state",
    "outcome",
    "started_ms",
    "ended_ms",
    "replay_blocked",
)


def record_audit(detail, receipt_page, audit_page, verification, *, linked=False):
    """Reconcile plan, evidence, receipt and audit identities before touching any finding."""
    summary = audit_summary(verification)
    detail["warden_audit"] = summary
    detail["audit_integrity"] = summary["integrity"]
    receipts = receipt_page["items"] if _complete_list(receipt_page) else None
    audit = audit_page["items"] if _complete_list(audit_page) else None
    received = len(receipts) if receipts is not None else None
    if receipts is not None:
        detail["receipts"] = [
            {k: row[k] for k in _RECEIPT_FIELDS if k in row} for row in receipts
        ]
    detail["metrics"]["request_count"] = received
    attempted = completed = None
    if audit is not None:
        attempted = sum(r.get("decision") == "forward_attempt" for r in audit)
        completed = sum(r.get("decision") == "forward_result" for r in audit)
    discovery = detail.get("discovery_evidence_refs")
    expected = (
        detail["planned_checks"] + len(discovery)
        if isinstance(discovery, list)
        else None
    )
    policy = detail.get("warden_policy")
    limit = (
        policy.get("max_requests_per_run")
        if isinstance(policy, dict) and policy.get("policy_ref") == POLICY
        else None
    )
    matched = False
    if (
        receipts is not None
        and audit is not None
        and received == expected == attempted == completed
        and len(detail["tests"]) == detail["planned_checks"]
        and _integer(limit)
        and received <= limit
        and summary["record_count"] is not None
    ):
        try:
            matched = _receipt_bindings_match(
                detail, receipts, linked=linked
            ) and _audit_bindings_match(detail, audit, linked=linked)
        except (
            KeyError,
            IndexError,
            AttributeError,
            TypeError,
            ValueError,
            OverflowError,
            OSError,
        ):
            matched = False
    detail["receipt_reconciliation"] = {
        "expected": expected,
        "received": received,
        "attempts": attempted,
        "results": completed,
        "matched": matched,
    }
    detail["evidence_complete"] = matched and summary["completeness"] == "verified"
    if summary["integrity"] != "valid":
        return "audit_integrity_" + summary["integrity"]
    if not summary["checked_at"] or summary["record_count"] is None:
        return "audit_verification_incomplete"
    if summary["completeness"] != "verified":
        return "independent_request_count_unverified"
    if not _integer(limit) or not limit:
        return "request_budget_unavailable"
    if not matched:
        return "receipt_evidence_or_audit_mismatch"
    return None
