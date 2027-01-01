"""Opt-in local lab coordinator; production Controller dispatch gates are untouched."""

from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import sqlite3
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .common import (
    POLICY,
    TARGET,
    WardenRefusal,
    plan,
    timestamp,
    tls_context,
    warden_call,
)
from .pacing import Pacer
from .planner import suggest
from .release_checks import (
    EXTRA_TESTS,
    IDENTITY_CHECKS,
    RELEASE_RULES,
    added_page_tests,
    extended_run_id,
    extra_checks,
    extra_finding_id,
    split_batch,
    view_checks,
)
from .traffic import compare

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
state = Path(os.environ.get("LAB_STATE_DIR", ".live-lab-local"))
state.mkdir(parents=True, exist_ok=True)
database = state / "controller.sqlite3"
with sqlite3.connect(database) as db:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS deployments(event_id TEXT PRIMARY KEY, revision TEXT UNIQUE NOT NULL, run_id TEXT NOT NULL, received_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, revision TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS findings(finding_id TEXT PRIMARY KEY, category TEXT NOT NULL, status TEXT NOT NULL, first_revision TEXT NOT NULL, last_revision TEXT NOT NULL, evidence TEXT NOT NULL);
    """)
    # An interrupted run is never silently replayed after a process restart.
    for run_id, revision, raw in db.execute(
        "SELECT run_id,revision,detail FROM runs WHERE status IN ('running','queued')"
    ).fetchall():
        detail = json.loads(raw)
        detail.update(
            state="incomplete", error="controller_restarted_outcome_uncertain"
        )
        db.execute(
            "UPDATE runs SET status='incomplete',detail=? WHERE run_id=?",
            (json.dumps(detail), run_id),
        )

active_tasks: set[asyncio.Task] = set()
halted_runs: set[str] = set()


class Deployment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(max_length=80)
    target_ref: str = Field(max_length=80)
    revision: str = Field(max_length=80)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["confirm", "dismiss"]
    # The run whose evidence the reviewer was looking at.
    run_id: str = Field(max_length=80)
    note: str = Field(default="", max_length=500)


def bearer_matches(authorization: str, token: str) -> bool:
    # Constant-time comparison of bytes: comparing str raises TypeError for non-ASCII
    # input, which would turn a malformed credential into a server error instead of a 401.
    return hmac.compare_digest(
        authorization.encode("utf-8", "surrogatepass"), f"Bearer {token}".encode()
    )


def require_operator(authorization: str):
    if not bearer_matches(authorization, os.environ["LAB_OPERATOR_TOKEN"]):
        raise HTTPException(401, "operator authentication required")


def require_reader(authorization: str):
    # Both comparisons always run so timing does not reveal which token (if any) matched.
    readers = (os.environ["LAB_OPERATOR_TOKEN"], os.environ["LAB_VIEWER_TOKEN"])
    matches = [bearer_matches(authorization, token) for token in readers]
    if True not in matches:
        raise HTTPException(401, "viewer authentication required")


def request_budget() -> int | None:
    """Per-run request limit written into the Warden policy at lab start (None if not configured)."""
    value = os.environ.get("LAB_RUN_REQUEST_BUDGET", "")
    return int(value) if value.isdigit() else None


def wire(data: dict) -> dict:
    return {
        "schema_version": "1.0",
        "request_id": f"r-{uuid.uuid4().hex[:16]}",
        "data": data,
    }


def save_run(run_id: str, revision: str, status: str, detail: dict):
    with sqlite3.connect(database) as db:
        db.execute(
            "INSERT OR REPLACE INTO runs VALUES (?,?,?,?)",
            (run_id, revision, status, json.dumps(detail)),
        )


async def peer_call(port: int, path: str, body: dict) -> dict:
    name = {8102: "DISCOVERY", 8103: "VERIFICATION"}[port]
    url = os.getenv(f"LAB_{name}_URL", f"http://127.0.0.1:{port}")
    async with httpx.AsyncClient(
        timeout=20, trust_env=False, verify=tls_context()
    ) as client:
        response = await client.post(
            f"{url}{path}",
            json=body,
            headers={"Authorization": f"Bearer {os.environ['LAB_PEER_TOKEN']}"},
        )
    response.raise_for_status()
    return response.json()


TESTS = (
    (
        "own_alice",
        "id-alice",
        "cap.read_booking",
        "fx-alice-booking",
        "orc-own-read-allowed",
    ),
    ("own_bob", "id-bob", "cap.read_booking", "fx-bob-booking", "orc-own-read-allowed"),
    (
        "shared",
        "id-bob",
        "cap.read_booking",
        "fx-shared-booking",
        "orc-own-read-allowed",
    ),
    (
        "cross_primary",
        "id-bob",
        "cap.read_booking",
        "fx-alice-booking",
        "orc-owner-deny",
    ),
    (
        "cross_summary",
        "id-bob",
        "cap.read_booking_summary",
        "fx-alice-booking",
        "orc-owner-deny",
    ),
    (
        "fare_alice",
        "id-alice",
        "cap.read_fare",
        "fx-alice-booking",
        "orc-own-read-allowed",
    ),
    (
        "payment_alice",
        "id-alice",
        "cap.read_payment_record",
        "fx-alice-booking",
        "orc-own-read-allowed",
    ),
    (
        "refund_alice",
        "id-alice",
        "cap.read_refund_record",
        "fx-alice-booking",
        "orc-own-read-allowed",
    ),
    ("fare_bob", "id-bob", "cap.read_fare", "fx-bob-booking", "orc-own-read-allowed"),
    (
        "payment_bob",
        "id-bob",
        "cap.read_payment_record",
        "fx-bob-booking",
        "orc-own-read-allowed",
    ),
    (
        "refund_bob",
        "id-bob",
        "cap.read_refund_record",
        "fx-bob-booking",
        "orc-own-read-allowed",
    ),
    ("me_bob", "id-bob", "cap.read_me", "fx-empty", "orc-own-read-allowed"),
    ("me_expired", "id-expired", "cap.read_me", "fx-empty", "orc-own-read-allowed"),
    (
        "profile_alice",
        "id-alice",
        "cap.read_profile",
        "fx-empty",
        "orc-own-read-allowed",
    ),
    ("profile_bob", "id-bob", "cap.read_profile", "fx-empty", "orc-own-read-allowed"),
    (
        "restricted_alice",
        "id-alice",
        "cap.read_restricted",
        "fx-empty",
        "orc-own-read-allowed",
    ),
    ("restricted_bob", "id-bob", "cap.read_restricted", "fx-empty", "orc-owner-deny"),
    (
        "search_clean",
        "id-alice",
        "cap.search",
        "fx-query-clean",
        "orc-own-read-allowed",
    ),
    (
        "search_crafted",
        "id-alice",
        "cap.search",
        "fx-query-crafted",
        "orc-input-reject",
    ),
    (
        "media_public",
        "id-alice",
        "cap.read_media",
        "fx-media-public",
        "orc-own-read-allowed",
    ),
    (
        "media_internal",
        "id-alice",
        "cap.read_media",
        "fx-media-internal",
        "orc-owner-deny",
    ),
)


# Reviewed laboratory rules: what each fixed plan verifies and why a violation matters.
# "potential_impact" describes consequences of the rule being broken; it is not a measured loss.
RULES = (
    {
        "category": "access_control",
        "verdict": "outcome",
        "reason": "reason",
        "finding_id": "finding-cross-agency-booking",
        "title": "Cross-agency booking read",
        "severity": "high",
        "severity_reason": "Cross-tenant access could disclose competitor bookings and traveller details; no payment change is demonstrated.",
        "owner_team": "Bookings API team",
        "business_rule": "A booking may be read only by its owning agency or an agency it was explicitly shared with.",
        "expected": "Booking detail and summary reads by another agency are denied (HTTP 403) and return no booking data.",
        "potential_impact": "Another agency could read a competitor's bookings and traveller details, breaking agency data privacy (OWASP API1).",
        "remediation": "Enforce agency ownership on booking detail and summary reads.",
        "checks": ("cross_primary", "cross_summary"),
        "controls": ("own_alice", "own_bob", "shared"),
        "evidence": ("cross_primary", "cross_summary"),
    },
    {
        "category": "business_logic",
        "verdict": "business_outcome",
        "reason": "business_reason",
        "finding_id": "finding-refund-exceeds-payment",
        "title": "Refund record exceeds paid fare",
        "severity": "critical",
        "severity_reason": "The verified refund invariant allows a direct financial loss: refunded value exceeds the amount paid.",
        "owner_team": "Payments team",
        "business_rule": "Total refund must remain within the amount paid.",
        "expected": "For every booking, refunded amount <= paid amount and paid amount >= fare.",
        "potential_impact": "Refunds above the amount paid would return money that was never received, a direct revenue loss on each affected booking (OWASP API6).",
        "remediation": "Keep refund totals at or below the synthetic paid amount.",
        "checks": ("fare_alice", "payment_alice", "refund_alice"),
        "controls": ("fare_bob", "payment_bob", "refund_bob"),
        "evidence": (
            "fare_alice",
            "payment_alice",
            "refund_alice",
            "fare_bob",
            "payment_bob",
            "refund_bob",
        ),
    },
    {
        "category": "authentication",
        "verdict": "auth_outcome",
        "reason": "auth_reason",
        "finding_id": "finding-expired-session-accepted",
        "title": "Expired synthetic session accepted",
        "severity": "high",
        "severity_reason": "An expired session remains usable to read account data, extending unauthorized access.",
        "owner_team": "Identity team",
        "business_rule": "Expired sessions must be rejected before any user data is returned.",
        "expected": "A request with an expired session is rejected (HTTP 401) and returns no identity.",
        "potential_impact": "An abandoned or stolen session could keep reading agency data after it should have expired.",
        "remediation": "Reject expired sessions before returning user data.",
        "checks": ("me_expired",),
        "controls": ("me_bob",),
        "evidence": ("me_bob", "me_expired"),
    },
    {
        "category": "data_exposure",
        "verdict": "exposure_outcome",
        "reason": "exposure_reason",
        "finding_id": "finding-profile-marker-disclosed",
        "title": "Synthetic sensitive marker disclosed",
        "severity": "high",
        "severity_reason": "A routine profile export discloses a field designated sensitive by the lab rule.",
        "owner_team": "Customer Data team",
        "business_rule": "Profile exports must not disclose sensitive customer fields.",
        "expected": "The profile export returns identity fields only, without the sensitive marker.",
        "potential_impact": "Sensitive customer data could leak through a routine profile export.",
        "remediation": "Remove the canary field from the profile export response.",
        "checks": ("profile_alice",),
        "controls": ("profile_bob",),
        "evidence": ("profile_alice", "profile_bob"),
    },
    {
        "category": "api_hygiene",
        "verdict": "hygiene_outcome",
        "reason": "hygiene_reason",
        "finding_id": "finding-restricted-ledger-exposed",
        "title": "Restricted synthetic agency ledger exposed",
        "severity": "high",
        "severity_reason": "Cross-agency access could disclose restricted financial records; no modification is demonstrated.",
        "owner_team": "Finance API team",
        "business_rule": "A restricted agency ledger is readable only by its own agency.",
        "expected": "Another agency's ledger read is denied (HTTP 403) and returns no ledger data.",
        "potential_impact": "Another agency could read restricted agency financial ledger data.",
        "remediation": "Authorize agency access before returning restricted ledger data.",
        "checks": ("restricted_bob",),
        "controls": ("restricted_alice",),
        "evidence": ("restricted_alice", "restricted_bob"),
    },
    {
        "category": "injection",
        "verdict": "injection_outcome",
        "reason": "injection_reason",
        "finding_id": "finding-search-filter-accepted",
        "title": "Invalid synthetic search filter accepted",
        "severity": "medium",
        "severity_reason": "A crafted filter widens search results, but the lab does not demonstrate database injection or a direct payment impact.",
        "owner_team": "Search team",
        "business_rule": "Search accepts only supported filter expressions.",
        "expected": "An unsupported filter expression is rejected (HTTP 400) instead of widening results.",
        "potential_impact": "A crafted filter could widen search results beyond what the user may see.",
        "remediation": "Reject unsupported search expressions before evaluating them.",
        "checks": ("search_crafted",),
        "controls": ("search_clean",),
        "evidence": ("search_clean", "search_crafted"),
    },
    {
        "category": "server_side",
        "verdict": "server_outcome",
        "reason": "server_reason",
        "finding_id": "finding-internal-resource-exposed",
        "title": "Internal synthetic resource exposed",
        "severity": "high",
        "severity_reason": "A public selector returns an internal configuration resource; the lab does not demonstrate code execution.",
        "owner_team": "Platform team",
        "business_rule": "The resource selector may return only approved public assets.",
        "expected": "A request for an internal resource is denied (HTTP 403).",
        "potential_impact": "Internal configuration resources could be exposed through a public selector.",
        "remediation": "Restrict the resource selector to approved public assets.",
        "checks": ("media_internal",),
        "controls": ("media_public",),
        "evidence": ("media_public", "media_internal"),
    },
)
RULE_TEXT = ("business_rule", "expected", "potential_impact")


def rule_verdicts(verified: dict, evidence: dict[str, str]) -> list[dict]:
    """Per-run record of every rule's verdict, including secure ones, with the checks behind it."""
    statuses = verified.get("statuses", {})
    return [
        {
            "category": r["category"],
            "finding_id": r["finding_id"],
            "title": r["title"],
            **{k: r[k] for k in RULE_TEXT},
            "outcome": verified.get(r["verdict"], "inconclusive"),
            "reason": verified.get(r["reason"]),
            "checks": [
                {
                    "name": n,
                    "role": "check",
                    "status_code": statuses.get(n),
                    "evidence_ref": evidence.get(n),
                }
                for n in r["checks"]
            ]
            + [
                {
                    "name": n,
                    "role": "control",
                    "status_code": statuses.get(n),
                    "evidence_ref": evidence.get(n),
                }
                for n in r["controls"]
            ],
        }
        for r in RULES
    ]


async def execute_check(pacer: Pacer, run_id: str, test_plan: dict, identity: str):
    """One Warden execution. Only a rate refusal, where nothing was sent, is tried again."""
    for attempt in range(4):
        await pacer.wait()
        started = time.monotonic()
        try:
            result = await warden_call(
                "POST",
                "/v1/execute",
                os.environ["LAB_CONTROLLER_TOKEN"],
                {"run_id": run_id, "test_plan": test_plan, "identity_ref": identity},
            )
        except WardenRefusal as exc:
            if not exc.rate_limited or attempt == 3:
                raise
            pacer.slow_down("rate_limit")
            continue
        pacer.observe(time.monotonic() - started)
        return result
    raise RuntimeError("rate limit retries exhausted")


NEEDS_APPROVAL = ("high", "critical")


def review_state(rule: dict, prior: dict | None) -> dict:
    """High and critical findings wait for a person. A decision lasts while the finding is open;
    a finding that comes back after a fix needs a new one."""
    if rule["severity"] not in NEEDS_APPROVAL:
        return {"status": "not_required", "history": []}
    if prior and prior["status"] == "open" and prior.get("review"):
        return prior["review"]
    return {"status": "waiting", "history": []}


def record_outcome(
    detail: dict,
    rule: dict,
    finding_id: str,
    outcome: str,
    reason: str | None,
    refs: list[str],
    evidence_run_id: str,
) -> None:
    """Open a finding on a violation; resolve an open one only on fresh secure evidence."""
    revision = detail["revision"]
    if outcome == "violation":
        detail["timestamps"].setdefault("T5", timestamp())
        finding = {
            "finding_id": finding_id,
            "category": rule["category"],
            "title": rule["title"],
            "severity": rule["severity"],
            "severity_reason": rule["severity_reason"],
            "owner_team": rule["owner_team"],
            "status": "open",
            "revision": revision,
            "run_id": detail["run_id"],
            "evidence_refs": refs,
            "remediation": rule["remediation"],
            **{k: rule[k] for k in RULE_TEXT},
            "observed_reason": reason,
            "confirmed_at": detail["timestamps"]["T5"],
        }
        for key in (
            "affected_page",
            "extra_test",
            "suggested_by",
            "suggestion_reason",
        ):
            if rule.get(key):
                finding[key] = rule[key]
        if evidence_run_id != detail["run_id"]:
            finding["evidence_run_id"] = evidence_run_id
        with sqlite3.connect(database) as db:
            prior = db.execute(
                "SELECT first_revision,evidence FROM findings WHERE finding_id=?",
                (finding_id,),
            ).fetchone()
            finding["review"] = review_state(
                rule, json.loads(prior[1]) if prior else None
            )
            db.execute(
                "INSERT OR REPLACE INTO findings VALUES (?,?,?,?,?,?)",
                (
                    finding_id,
                    rule["category"],
                    "open",
                    prior[0] if prior else revision,
                    revision,
                    json.dumps(finding),
                ),
            )
        detail["findings"].append(finding)
        detail["finding"] = detail["finding"] or finding
    elif outcome == "secure":
        with sqlite3.connect(database) as db:
            prior = db.execute(
                "SELECT evidence FROM findings WHERE finding_id=? AND status='open'",
                (finding_id,),
            ).fetchone()
            if prior:
                resolved_at = timestamp()
                finding = json.loads(prior[0])
                finding.update(
                    status="resolved",
                    retest_run_id=detail["run_id"],
                    retest_revision=revision,
                    retest_evidence_refs=refs,
                    retest_reason=reason,
                    resolved_at=resolved_at,
                )
                db.execute(
                    "UPDATE findings SET status='resolved',last_revision=?,evidence=? WHERE finding_id=?",
                    (revision, json.dumps(finding), finding_id),
                )
                detail["findings"].append(finding)
                detail["finding"] = detail["finding"] or finding
                detail["timestamps"]["T7"] = resolved_at


async def linked_checks(
    run_id: str,
    detail: dict,
    record: dict,
    pacer: Pacer,
    select,
    verify_path: str,
) -> tuple[dict, dict[str, str]]:
    """Run checks in a separate Warden run, so they have their own request budget."""
    linked, revision = record["run_id"], detail["revision"]
    await pacer.wait()
    seen = await peer_call(
        8102,
        "/discover",
        {"run_id": linked, "revision": revision, "fixture": "release"},
    )
    record["pages"] = seen["booking_views"]
    checks, extra_body = select(record["pages"])
    evidence = {}
    for name, identity, capability, fixture, oracle in checks:
        if run_id in halted_runs:
            raise RuntimeError("run halted")
        test_plan = plan(linked, name, capability, fixture, oracle)
        result = await execute_check(pacer, linked, test_plan, identity)
        if result["status"] != "completed" or len(result["evidence_refs"]) != 1:
            raise RuntimeError(f"Warden incomplete: {name}: {result['status']}")
        detail["timestamps"].setdefault("T4", timestamp())
        evidence[name] = result["evidence_refs"][0]
        record["tests"].append(
            {
                "name": name,
                "plan_id": test_plan["plan_id"],
                "evidence_ref": evidence[name],
                "audit_refs": result["audit_refs"],
            }
        )
        save_run(run_id, revision, "running", detail)
    verified = await peer_call(
        8103,
        verify_path,
        {
            "run_id": linked,
            "revision": revision,
            "evidence": evidence,
            "views": record["pages"],
            **extra_body,
        },
    )
    receipts = (
        await warden_call(
            "GET", f"/v1/runs/{linked}/receipts", os.environ["LAB_CONTROLLER_TOKEN"]
        )
    )["items"]
    completed = {
        r["receipt_id"]: r["plan_id"]
        for r in receipts
        if r["run_id"] == linked and r["outcome"] == "completed"
    }
    if len(receipts) != len(evidence) + len(seen["evidence_refs"]) or any(
        completed.get(verified["receipt_ids"][name]) != f"{linked}-{name}"
        for name in evidence
    ):
        raise RuntimeError("evidence receipt binding mismatch")
    if run_id in halted_runs:
        raise RuntimeError("run halted")
    record["statuses"] = verified["statuses"]
    record["request_count"] = len(receipts)
    return verified["results"], evidence


def note_rule(
    record: dict, rule: dict, finding_id: str, result: dict, evidence: dict[str, str]
) -> list[str]:
    """Keep the verdict with the checks behind it; returns their evidence references."""
    names = result["evidence_names"]
    record["rules"].append(
        {
            "finding_id": finding_id,
            "title": rule["title"],
            "affected_page": rule.get("affected_page"),
            "business_rule": rule["business_rule"],
            "outcome": result["outcome"],
            "suggested_by": rule.get("suggested_by"),
            "suggestion_reason": rule.get("suggestion_reason"),
            "same_cause_as": rule.get("same_cause_as"),
            "checks": [
                {
                    "name": name,
                    "role": "control"
                    if "control" in name or name.endswith("_own")
                    else "check",
                    "status_code": record["statuses"].get(name),
                    "evidence_ref": evidence[name],
                }
                for name in names
            ],
        }
    )
    return [evidence[name] for name in names]


def unfinished(run_id: str, record: dict, exc: Exception) -> None:
    """Fixed rules keep their own result; an interrupted linked part is reported as such."""
    record["status"] = "halted" if run_id in halted_runs else "incomplete"
    record["error"] = str(exc)[:250]


LINKED_ERRORS = (RuntimeError, httpx.HTTPError, LookupError, ValueError)


async def run_release_checks(run_id: str, detail: dict, pacer: Pacer) -> None:
    """Check new pages and general access rules."""
    ext = extended_run_id(run_id)
    record = {"run_id": ext, "status": "running", "pages": [], "tests": [], "rules": []}
    detail["release_checks"] = record

    def select(views):
        pages = [c for slot in range(1, len(views) + 1) for c in view_checks(slot)]
        return [*pages, *IDENTITY_CHECKS], {}

    try:
        results, evidence = await linked_checks(
            run_id, detail, record, pacer, select, "/verify-release"
        )
        for finding_id, result in results.items():
            rule, outcome = dict(RELEASE_RULES[result["rule"]]), result["outcome"]
            if result["view"]:
                rule["affected_page"] = f"/api/bookings/{{booking_id}}/{result['view']}"
                rule["title"] = f"{rule['title']}: {result['view']}"
            refs = note_rule(record, rule, finding_id, result, evidence)
            reason = rule["observed" if outcome == "violation" else "expected"]
            record_outcome(detail, rule, finding_id, outcome, reason, refs, ext)
            if result["rule"] == "new_page_login" and outcome in (
                "secure",
                "violation",
            ):
                for item in detail["inventory"]:
                    if item["path"] == rule["affected_page"]:
                        item["reachable"] = True
                        item["auth_exposure"] = (
                            "required" if outcome == "secure" else "not_required"
                        )
        if not record["pages"]:
            record["new_page_note"] = (
                "Not applicable: this version has no added booking page."
            )
        record["status"] = "completed"
    except LINKED_ERRORS as exc:
        unfinished(run_id, record, exc)
        if run_id in halted_runs:
            raise


def open_extra_tests(views: list[str]) -> list[dict]:
    """Extra tests behind findings that are still open. They are always repeated, whatever the
    AI suggests, so a finding cannot be forgotten or stay open after a real fix."""
    with sqlite3.connect(database) as db:
        rows = db.execute("SELECT evidence FROM findings WHERE status='open'")
        saved = [json.loads(row[0]).get("extra_test") for row in rows]
    return [
        {
            "test": item["test"],
            "page": views.index(item["view"]) + 1 if item["view"] else 0,
            "reason": "Repeats the test behind an open finding.",
            "source": "retest",
        }
        for item in saved
        if item and (item["view"] is None or item["view"] in views)
    ]


def note_ai(detail: dict, plan_record: dict) -> None:
    """Count model use. Cost depends on the user's own account, so no amount is claimed."""
    if plan_record["status"] != "off":
        detail["metrics"]["llm_calls"] += 1
        detail["metrics"]["tokens"] += plan_record["tokens"]
        detail["metrics"]["external_model_cost_minor"] = None


def results_for_ai(detail: dict) -> list[dict]:
    """Rule titles and verdicts only: no evidence, responses, logins or booking data."""
    parts = (detail, detail["release_checks"], detail["extra_tests"])
    return [
        {
            "check": rule["title"],
            "page": rule.get("affected_page"),
            "result": {"violation": "PROBLEM FOUND", "secure": "safe"}.get(
                rule["outcome"], "unclear"
            ),
        }
        for part in parts
        for rule in part["rules"]
    ]


async def run_extra_tests(
    run_id: str, detail: dict, pacer: Pacer, suggestion: asyncio.Task
) -> None:
    """Login tests on added pages, retests and the AI's choices; then the AI sees the results
    and may choose once more. Warden still authorizes every request."""
    views = detail["booking_views"]
    ai = detail["ai_plan"] = await suggestion
    note_ai(detail, ai)
    wanted = {}
    for item in [*open_extra_tests(views), *ai["tests"], *added_page_tests(views)]:
        wanted.setdefault((item["test"], item["page"]), item)
    # Tests that must run come first; anything over one run's budget moves to the second round.
    order = sorted(wanted.values(), key=lambda item: item["source"] == "ai")
    first, later = split_batch(order)
    await run_batch(run_id, detail, pacer, "extra_tests", "ai", first)

    done = frozenset(t["test"] for t in order if not t["page"])
    follow = {"status": "not_needed", "tests": [], "rejected": []}
    if ai["status"] == "planned" and detail["extra_tests"]["status"] != "incomplete":
        change = {"new_pages": detail["new_pages"]}
        follow = await suggest(change, results_for_ai(detail), done)
        note_ai(detail, follow)
    detail["ai_follow_up"] = follow
    second, left = split_batch([*later, *follow["tests"]])
    await run_batch(run_id, detail, pacer, "follow_up_tests", "ai2", second)
    detail["follow_up_tests"]["not_run"] = [t["test"] for t in left]


async def run_batch(
    run_id: str, detail: dict, pacer: Pacer, key: str, kind: str, tests: list[dict]
) -> None:
    """Run one group of extra tests in its own Warden run and record each verdict."""
    views, linked = detail["booking_views"], extended_run_id(run_id, kind)
    record = {
        "run_id": linked,
        "status": "running" if tests else "none",
        "suggested": tests,
        "pages": [],
        "tests": [],
        "rules": [],
    }
    detail[key] = record
    if not tests:
        return

    def select(seen):
        if seen != views:
            raise RuntimeError("the pages changed while the scan was running")
        plain = [{"test": t["test"], "page": t["page"]} for t in tests]
        return extra_checks(plain), {"tests": plain}

    try:
        results, evidence = await linked_checks(
            run_id, detail, record, pacer, select, "/verify-extra"
        )
        by_id = {extra_finding_id(t, views): t for t in tests}
        known = {
            rule["finding_id"]
            for rule in detail["release_checks"]["rules"]
            if rule["outcome"] == "violation"
        }
        for finding_id, result in results.items():
            info, source = EXTRA_TESTS[result["test"]], by_id[finding_id]
            rule = {
                "category": "authentication",
                "title": info["title"],
                "severity": "high",
                "severity_reason": "Customer data can be read without a valid login.",
                "owner_team": info["owner_team"],
                "business_rule": info["business_rule"],
                "expected": "Access is denied and no customer or booking data is returned.",
                "observed": "Customer or booking data was returned to a login that must be refused.",
                "potential_impact": "Someone without a valid login could read customer or booking data.",
                "remediation": info["remediation"],
                "affected_page": info["route"] + (result["view"] or ""),
                "extra_test": {"test": result["test"], "view": result["view"]},
                "suggested_by": source["source"],
                "suggestion_reason": source["reason"],
            }
            if result["view"]:
                rule["title"] = f"{rule['title']}: {result['view']}"
            causes = {f"finding-page-{result['view']}-no-login"}
            if result["test"] == "page_unsigned_token":
                causes.add("finding-unsigned-token-accepted")
            same = sorted(causes & known)
            if (
                source["source"] == "kestrel"
                and result["outcome"] == "violation"
                and same
            ):
                # One bug, one finding. This test runs again on every scan, so if it still
                # fails after that bug is fixed, it opens its own finding then.
                rule["same_cause_as"] = same[0]
                note_rule(record, rule, finding_id, result, evidence)
                continue
            refs = note_rule(record, rule, finding_id, result, evidence)
            record_outcome(
                detail,
                rule,
                finding_id,
                result["outcome"],
                rule["observed" if result["outcome"] == "violation" else "expected"],
                refs,
                linked,
            )
        record["status"] = "completed"
    except LINKED_ERRORS as exc:
        unfinished(run_id, record, exc)
        if run_id in halted_runs:
            raise


async def execute_run(run_id: str, revision: str, received_at: str):
    detail = {
        "run_id": run_id,
        "revision": revision,
        "target_ref": TARGET,
        "state": "running",
        "timestamps": {"T0": received_at},
        "inventory": [],
        "tests": [],
        "finding": None,
        "findings": [],
        "planned_checks": len(TESTS),
        "warden_policy": {
            "policy_ref": POLICY,
            "max_requests_per_run": request_budget(),
        },
        "metrics": {"llm_calls": 0, "tokens": 0, "external_model_cost_minor": 0},
    }
    save_run(run_id, revision, "running", detail)
    pacer = Pacer()
    suggestion: asyncio.Task | None = None
    try:
        detail["timestamps"]["T1"] = timestamp()
        with sqlite3.connect(database) as db:
            earlier = [
                json.loads(row[0])
                for row in db.execute(
                    "SELECT detail FROM runs WHERE status='completed' ORDER BY rowid"
                ).fetchall()
            ]
        previous_active_paths = sorted(
            {
                item["path"]
                for prior in earlier
                for item in prior.get("inventory", [])
                if item.get("classification") == "active"
            }
        )
        previous_inventory = earlier[-1].get("inventory", []) if earlier else []
        discovery = await peer_call(
            8102,
            "/discover",
            {
                "run_id": run_id,
                "revision": revision,
                "previous_active_paths": previous_active_paths,
            },
        )
        detail["inventory"] = discovery["inventory"]
        detail["traffic"] = compare(detail["inventory"])
        detail["inferred_openapi"] = discovery["inferred_openapi"]
        detail["discovery_evidence_refs"] = discovery["evidence_refs"]
        detail["timestamps"]["T2"] = timestamp()
        if not {"/api/me", "/api/bookings"} <= {
            i["path"] for i in discovery["inventory"]
        }:
            raise RuntimeError("required discovery observations missing")
        before = {(item["method"], item["path"]): item for item in previous_inventory}
        after = {
            (item["method"], item["path"]): item for item in discovery["inventory"]
        }
        changed = sorted(
            {
                path
                for method, path in before.keys() | after.keys()
                if (method, path) not in before
                or (method, path) not in after
                or any(
                    before[(method, path)].get(field)
                    != after[(method, path)].get(field)
                    for field in ("classification", "field_names")
                )
            }
        )
        detail["affected_resources"] = changed
        detail["impact_completeness"] = "partial"
        detail["selection_reason"] = (
            "bounded_full_suite_while_response_behavior_changes_are_unobservable_in_discovery"
        )
        detail["timestamps"]["T3"] = timestamp()
        known_pages = {path for _, path in before}
        new_pages = [
            f"/api/bookings/{{booking_id}}/{view}"
            for view in discovery.get("booking_views", [])
            if f"/api/bookings/{{booking_id}}/{view}" not in known_pages
        ]
        detail["new_pages"] = new_pages
        detail["booking_views"] = discovery.get("booking_views", [])
        # The AI thinks while the fixed checks already run, so it can never delay them.
        suggestion = asyncio.create_task(
            suggest(
                {
                    "new_pages": new_pages,
                    "changed_routes": changed,
                    "routes": [
                        {
                            "path": item["path"],
                            "status": item["classification"],
                            "fields": item["field_names"],
                        }
                        for item in detail["inventory"]
                    ],
                }
            )
        )
        # Order only: both groups always run.
        if new_pages:
            await run_release_checks(run_id, detail, pacer)
        evidence = {}
        for name, identity, capability, fixture, oracle in TESTS:
            if run_id in halted_runs:
                raise RuntimeError("run halted")
            test_plan = plan(run_id, name, capability, fixture, oracle)
            result = await execute_check(pacer, run_id, test_plan, identity)
            if result["status"] != "completed" or len(result["evidence_refs"]) != 1:
                raise RuntimeError(f"Warden incomplete: {name}: {result['status']}")
            if "T4" not in detail["timestamps"]:
                detail["timestamps"]["T4"] = timestamp()
            evidence[name] = result["evidence_refs"][0]
            detail["tests"].append(
                {
                    "name": name,
                    "plan_id": test_plan["plan_id"],
                    "evidence_ref": evidence[name],
                    "audit_refs": result["audit_refs"],
                }
            )
            save_run(run_id, revision, "running", detail)
        verified = await peer_call(
            8103,
            "/verify",
            {"run_id": run_id, "revision": revision, "evidence": evidence},
        )
        receipts = await warden_call(
            "GET", f"/v1/runs/{run_id}/receipts", os.environ["LAB_CONTROLLER_TOKEN"]
        )
        receipt_items = receipts["items"]
        expected_receipts = verified.get("receipt_ids", {})
        if (
            set(expected_receipts) != set(evidence)
            or len(receipt_items) != len(TESTS) + len(detail["discovery_evidence_refs"])
            or any(
                not any(
                    r["receipt_id"] == expected_receipts[name]
                    and r["plan_id"] == f"{run_id}-{name}"
                    and r["run_id"] == run_id
                    and r["target_ref"] == TARGET
                    and r["outcome"] == "completed"
                    for r in receipt_items
                )
                for name in evidence
            )
        ):
            raise RuntimeError("evidence receipt binding mismatch")
        if run_id in halted_runs:
            raise RuntimeError("run halted")
        detail["verification"] = verified
        detail["timestamps"]["verification_completed"] = timestamp()
        detail["rules"] = rule_verdicts(verified, evidence)
        for rule in RULES:
            outcome, reason = verified[rule["verdict"]], verified.get(rule["reason"])
            # The evidence set each finding has always cited (unchanged by the catalogue).
            refs = [evidence[name] for name in rule["evidence"]]
            record_outcome(
                detail, rule, rule["finding_id"], outcome, reason, refs, run_id
            )
        if not new_pages:
            await run_release_checks(run_id, detail, pacer)
        await run_extra_tests(run_id, detail, pacer, suggestion)
        detail["metrics"]["extra_request_count"] = sum(
            detail.get(part, {}).get("request_count", 0)
            for part in ("extra_tests", "follow_up_tests")
        )
        detail["metrics"]["release_request_count"] = detail["release_checks"].get(
            "request_count"
        )
        detail["metrics"]["request_count"] = len(receipt_items)
        detail["receipts"] = receipt_items
        detail["metrics"]["verification_calls"] = 1
        detail["metrics"]["evidence_reads"] = len(evidence)
        started = [
            r["started_ms"]
            for r in receipt_items
            if r["plan_id"].endswith("-own_alice")
        ]
        if started and not new_pages:
            detail["timestamps"]["T4"] = (
                datetime.fromtimestamp(min(started) / 1000, UTC)
                .isoformat()
                .replace("+00:00", "Z")
            )
        detail["timestamps"]["completed_at"] = timestamp()
        t0 = datetime.fromisoformat(received_at)
        for name, boundary in (
            ("change_to_discovery_ms", "T2"),
            ("change_to_first_test_ms", "T4"),
            ("change_to_finding_ms", "T5"),
            ("total_run_ms", "completed_at"),
            ("retest_ms", "T7"),
        ):
            value = detail["timestamps"].get(boundary)
            detail["metrics"][name] = (
                round((datetime.fromisoformat(value) - t0).total_seconds() * 1000, 3)
                if value
                else None
            )
        detail["metrics"]["finding_presented_at"] = None
        detail["pacing"] = pacer.summary()
        try:
            detail["warden_audit"] = await warden_call(
                "GET",
                f"/v1/runs/{run_id}/audit/verification",
                os.environ["LAB_CONTROLLER_TOKEN"],
            )
        except RuntimeError as exc:
            detail["warden_audit"] = {"integrity": None, "error": str(exc)[:160]}
        detail["state"] = "completed"
        save_run(run_id, revision, "completed", detail)
    except Exception as exc:
        detail["state"] = "halted" if run_id in halted_runs else "incomplete"
        detail["error"] = str(exc)[:250]
        save_run(run_id, revision, detail["state"], detail)
        # Always record a terminal state before surfacing unexpected task failures.
        if not isinstance(
            exc,
            (
                RuntimeError,
                httpx.HTTPError,
                OSError,
                sqlite3.Error,
                ValueError,
                LookupError,
                TypeError,
            ),
        ):
            raise
    finally:
        if suggestion is not None and not suggestion.done():
            suggestion.cancel()


@app.get("/health")
async def health():
    peers = {}
    async with httpx.AsyncClient(
        timeout=2, trust_env=False, verify=tls_context()
    ) as client:
        for name, port, path in (
            ("discovery", 8102, "/health"),
            ("verification", 8103, "/health"),
            ("warden", 8104, "/v1/health"),
        ):
            try:
                base = os.getenv(f"LAB_{name.upper()}_URL", f"http://127.0.0.1:{port}")
                response = await client.get(f"{base}{path}")
                peers[name] = response.status_code == 200
            except httpx.HTTPError:
                peers[name] = False
    return {
        "component": "controller",
        "ready": all(peers.values()),
        "peers": peers,
        "production_activation": False,
        "warden_policy": {
            "policy_ref": POLICY,
            "max_requests_per_run": request_budget(),
        },
    }


@app.get("/v1/health")
async def contract_health():
    status = await health()
    return wire(
        {
            "mode": "lab",
            "revision": "live-lab-v5",
            "contract_version": "1.0",
            "ready": status["ready"],
        }
    )


@app.get("/v1/capabilities")
async def capabilities():
    status = await health()
    return wire(
        {
            "mode": "lab",
            "revision": "live-lab-v5",
            "contract_version": "1.0",
            "ready": status["ready"],
            "capabilities": ["live_lab_runs", "live_lab_findings"],
        }
    )


@app.get("/v1/session")
async def session(authorization: str = Header(default="")):
    require_reader(authorization)
    return wire({"authenticated": True})


@app.get("/v1/auth/session")
async def auth_session(authorization: str = Header(default="")):
    # Product's session admission contract. Admission only proves a valid reader token;
    # deploy and halt still require the operator token on their own routes. Rejections
    # use the V1 error envelope so Product reports 401 rather than an upstream outage.
    try:
        require_reader(authorization)
    except HTTPException:
        return JSONResponse(
            {
                "schema_version": "1.0",
                "request_id": f"r-{uuid.uuid4().hex[:16]}",
                "error": {
                    "code": "unauthenticated",
                    "message": "Authentication required",
                    "retryable": False,
                },
            },
            status_code=401,
            headers={"Cache-Control": "no-store"},
        )
    return wire({"authenticated": True, "mode": "lab"})


@app.post("/deploy")
async def deploy(event: Deployment, authorization: str = Header(default="")):
    require_operator(authorization)
    if (
        event.target_ref != TARGET
        or not re.fullmatch(r"lab-(?:rev|bench)-[1-9][0-9]*", event.revision)
        or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", event.event_id)
    ):
        raise HTTPException(422, "invalid scoped deployment")
    with sqlite3.connect(database) as db:
        prior = db.execute(
            "SELECT run_id,revision FROM deployments WHERE event_id=?",
            (event.event_id,),
        ).fetchone()
        if prior:
            if prior[1] != event.revision:
                raise HTTPException(409, "event ID reused for a different revision")
            return {"run_id": prior[0], "duplicate": True}
        if db.execute(
            "SELECT 1 FROM runs WHERE status IN ('queued','running')"
        ).fetchone():
            raise HTTPException(409, "previous deployment is still being evaluated")
        revisions = [
            int(row[0].rsplit("-", 1)[1])
            for row in db.execute("SELECT revision FROM deployments")
        ]
        if revisions and int(event.revision.rsplit("-", 1)[1]) <= max(revisions):
            raise HTTPException(409, "deployment revision is stale")
        run_id = f"run-{uuid.uuid4().hex[:16]}"
        received_at = timestamp()
        try:
            db.execute(
                "INSERT INTO deployments VALUES (?,?,?,?)",
                (event.event_id, event.revision, run_id, received_at),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "revision already submitted") from exc
        db.execute(
            "INSERT INTO runs VALUES (?,?,?,?)",
            (
                run_id,
                event.revision,
                "queued",
                json.dumps(
                    {
                        "run_id": run_id,
                        "revision": event.revision,
                        "state": "queued",
                        "timestamps": {"T0": received_at},
                        "inventory": [],
                        "tests": [],
                        "metrics": {},
                    }
                ),
            ),
        )
    task = asyncio.create_task(execute_run(run_id, event.revision, received_at))
    active_tasks.add(task)
    task.add_done_callback(active_tasks.discard)
    return {"run_id": run_id, "duplicate": False}


@app.get("/runs")
async def runs(authorization: str = Header(default="")):
    require_reader(authorization)
    with sqlite3.connect(database) as db:
        return [
            {
                "run_id": r[0],
                "revision": r[1],
                "status": r[2],
                "detail": json.loads(r[3]),
            }
            for r in db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 30")
        ]


@app.get("/runs/{run_id}")
async def run(run_id: str, authorization: str = Header(default="")):
    require_reader(authorization)
    with sqlite3.connect(database) as db:
        row = db.execute("SELECT detail FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        raise HTTPException(404, "unknown run")
    return json.loads(row[0])


@app.get("/findings")
async def findings(authorization: str = Header(default="")):
    require_reader(authorization)
    with sqlite3.connect(database) as db:
        return [json.loads(r[0]) for r in db.execute("SELECT evidence FROM findings")]


@app.post("/findings/{finding_id}/decision")
async def decide(
    finding_id: str, body: Decision, authorization: str = Header(default="")
):
    """A person confirms or dismisses a serious finding before its team is asked to act.

    This never changes the verdict: only fresh secure evidence can close a finding.
    """
    require_operator(authorization)
    with sqlite3.connect(database) as db:
        row = db.execute(
            "SELECT evidence FROM findings WHERE finding_id=?", (finding_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "unknown finding")
        finding = json.loads(row[0])
        review = finding.get("review")
        if not review or review["status"] == "not_required":
            raise HTTPException(409, "this finding does not need approval")
        if finding["status"] != "open":
            raise HTTPException(409, "this finding is already fixed")
        if finding["run_id"] != body.run_id:
            raise HTTPException(409, "newer evidence exists; review it first")
        status = {"confirm": "confirmed", "dismiss": "dismissed"}[body.decision]
        if review["status"] == status:
            raise HTTPException(409, f"already {status}")
        note = body.note.strip()
        if body.decision == "dismiss" and not note:
            raise HTTPException(422, "say why this is not a problem")
        review["history"].append(
            {
                "decision": body.decision,
                "note": note,
                "at": timestamp(),
                "run_id": body.run_id,
            }
        )
        review["status"] = status
        db.execute(
            "UPDATE findings SET evidence=? WHERE finding_id=?",
            (json.dumps(finding), finding_id),
        )
    return finding


@app.post("/runs/{run_id}/halt")
async def halt(run_id: str, authorization: str = Header(default="")):
    require_operator(authorization)
    with sqlite3.connect(database) as db:
        row = db.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "unknown run")
    if row[0] not in ("queued", "running"):
        raise HTTPException(409, "run is not active")
    halted_runs.add(run_id)
    outcome = await warden_call(
        "POST",
        f"/v1/runs/{run_id}/halt",
        os.environ["LAB_CONTROLLER_TOKEN"],
        {"reason_code": "operator_halt"},
    )
    for linked in (extended_run_id(run_id, kind) for kind in ("ext", "ai", "ai2")):
        try:
            await warden_call(
                "POST",
                f"/v1/runs/{linked}/halt",
                os.environ["LAB_CONTROLLER_TOKEN"],
                {"reason_code": "operator_halt"},
            )
        except RuntimeError:
            # A linked run may not have started; halted_runs still stops it before any request.
            continue
    return outcome
