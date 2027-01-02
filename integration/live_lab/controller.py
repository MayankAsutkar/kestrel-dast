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
from contextlib import closing, contextmanager
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import finding_history
from .common import (
    POLICY,
    TARGET,
    WardenRefusal,
    plan,
    timestamp,
    tls_context,
    warden_call,
)
from .evidence_contract import FULL_SHA_RE, IMAGE_DIGEST_RE
from .handoff import current_cases, decide_finding, initialize_tickets, install_tickets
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
from .run_review import (
    LINKED_PARTS,
    combined_verdict,
    consistent_rules,
    financial_record,
    financial_text,
    overall_verdict,
    peer_ready,
    proof_complete,
    record_audit,
)
from .traffic import compare

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
state = Path(os.environ.get("LAB_STATE_DIR", ".live-lab-local"))
state.mkdir(parents=True, exist_ok=True)
database = state / "controller.sqlite3"


@contextmanager
def connection():
    # A sqlite3 context manager ends the transaction but does not close the handle.
    with closing(sqlite3.connect(database)) as db, db:
        yield db


def finalize_interrupted_groups(detail):
    """Only a confirmed stop for this exact group can produce a halted label."""
    stop = detail.get("stop") or {}
    for name in LINKED_PARTS:
        part = detail.get(name)
        if not isinstance(part, dict) or part.get("status") not in (
            "running",
            "stopping",
            "halted",
        ):
            continue
        confirmed = (
            stop.get("status") == "halted"
            and stop.get("acknowledged_at")
            and part.get("run_id")
            and part["run_id"] in (stop.get("acknowledged_run_ids") or [])
        )
        part.update(
            status="halted" if confirmed else "incomplete",
            review_required=True,
            accepted=False,
        )


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS deployments(event_id TEXT PRIMARY KEY, revision TEXT UNIQUE NOT NULL, run_id TEXT NOT NULL, received_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, revision TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS findings(finding_id TEXT PRIMARY KEY, category TEXT NOT NULL, status TEXT NOT NULL, first_revision TEXT NOT NULL, last_revision TEXT NOT NULL, evidence TEXT NOT NULL);
    """)
    initialize_tickets(db)
    finding_history.initialize(db)
    # An interrupted run is never silently replayed after a process restart.
    for run_id, revision, raw in db.execute(
        "SELECT run_id,revision,detail FROM runs WHERE status IN ('running','queued','stopping')"
    ).fetchall():
        detail = json.loads(raw)
        detail.update(
            state="incomplete",
            error="controller_restarted_outcome_uncertain",
            accepted=False,
            review_required=True,
        )
        detail.setdefault("timestamps", {})["completed_at"] = timestamp()
        if detail.get("stop") and not detail["stop"].get("acknowledged_at"):
            detail["stop"]["status"] = "unconfirmed"
        finalize_interrupted_groups(detail)
        log_review_safely(db, detail)
        db.execute(
            "UPDATE runs SET status='incomplete',detail=? WHERE run_id=?",
            (json.dumps(detail), run_id),
        )


def log_review_safely(db, detail):
    # A secondary journal failure must not discard the terminal review record.
    db.execute("SAVEPOINT review_events")
    try:
        finding_history.log_review(db, detail)
    except sqlite3.Error:
        db.execute("ROLLBACK TO review_events")
        detail["history_error"] = "review_history_write_failed"
    finally:
        db.execute("RELEASE review_events")


with connection() as db:
    initialize(db)


active_tasks: set[asyncio.Task] = set()
halted_runs: set[str] = set()
stop_signals: dict[str, asyncio.Event] = {}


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


install_tickets(app, connection, require_reader, require_operator)


@app.get("/role")
async def current_role(authorization: str = Header(default="")):
    require_reader(authorization)
    operator = bearer_matches(authorization, os.environ["LAB_OPERATOR_TOKEN"])
    return {"role": "operator" if operator else "viewer"}


def request_budget() -> int | None:
    """Per-run request limit written into the Warden policy at lab start (None if not configured)."""
    value = os.environ.get("LAB_RUN_REQUEST_BUDGET", "")
    return int(value) if re.fullmatch(r"[0-9]{1,10}", value) else None


def build_information():
    """Only the Docker launcher's validated, public build fields may reach a report."""
    sha = os.getenv("LAB_IMPLEMENTATION_SHA", "")
    image = os.getenv("LAB_IMAGE_DIGEST", "")
    dirty = os.getenv("LAB_IMPLEMENTATION_DIRTY", "")
    if (
        not FULL_SHA_RE.fullmatch(sha)
        or not IMAGE_DIGEST_RE.fullmatch(image)
        or dirty not in ("true", "false")
    ):
        return {}
    return {
        "implementation_sha": sha,
        "implementation_dirty": dirty == "true",
        "image_digest": image,
        "build_id": "image-"
        + image.removeprefix("sha256:")[:12]
        + ("-dirty" if dirty == "true" else ""),
    }


def wire(data: dict) -> dict:
    return {
        "schema_version": "1.0",
        "request_id": f"r-{uuid.uuid4().hex[:16]}",
        "data": data,
    }


def _store_run(db, detail):
    written = db.execute(
        """INSERT INTO runs VALUES (?,?,?,?)
           ON CONFLICT(run_id) DO UPDATE SET status=excluded.status,detail=excluded.detail
           WHERE runs.revision=excluded.revision AND runs.status IN ('queued','running','stopping')
             AND (runs.status != 'stopping' OR excluded.status IN ('stopping','halted','incomplete'))""",
        (detail["run_id"], detail["revision"], detail["state"], json.dumps(detail)),
    )
    if written.rowcount != 1:
        raise ValueError("stale run update")


def save_run(run_id: str, revision: str, status: str, detail: dict):
    if run_id in halted_runs and status == "running":
        return
    with connection() as db:
        _store_run(
            db, {**detail, "run_id": run_id, "revision": revision, "state": status}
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
        "title": "Payment and cumulative refund integrity",
        "severity": "critical",
        "severity_reason": "A payment shortfall or excess refund could reduce revenue. No real loss was measured.",
        "owner_team": "Payments team",
        "business_rule": "Payment must cover the fare. Cumulative refunds cannot exceed payment.",
        "expected": "For every booking, refunded amount <= paid amount and paid amount >= fare.",
        "potential_impact": "A booking may be underpaid or reimbursed above the amount received.",
        "remediation": "Reconcile payments against fares and enforce a cumulative refund cap in the ledger.",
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
    if not isinstance(verified, dict):
        verified = {}
    statuses = verified.get("statuses")
    if not isinstance(statuses, dict):
        statuses = {}
    rows = [
        {
            "category": r["category"],
            "finding_id": r["finding_id"],
            "title": r["title"],
            **{
                k: r[k]
                for k in (
                    *RULE_TEXT,
                    "severity",
                    "severity_reason",
                    "owner_team",
                    "remediation",
                )
            },
            "owner_source": "sample laboratory assignment",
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
    for row in rows:
        if row["outcome"] not in ("secure", "violation", "inconclusive"):
            row["outcome"] = "inconclusive"
        if row["category"] == "business_logic":
            facts = financial_record(verified.get("financial_records"))
            row.update(financial=facts, **financial_text(facts))
    return rows


def run_verdict(rows):
    return overall_verdict(rows, {r["category"] for r in RULES})


async def execute_check(
    pacer: Pacer, run_id: str, test_plan: dict, identity: str, *, parent=None
):
    """One Warden execution. Only a rate refusal, where nothing was sent, is tried again."""
    for attempt in range(4):
        await pacer.wait()
        check_stopped(parent or run_id)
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
    check_stopped(run_id)
    save_run(run_id, revision, "running", detail)
    await pacer.wait()
    check_stopped(run_id)
    seen = await peer_call(
        8102,
        "/discover",
        {"run_id": linked, "revision": revision, "fixture": "release"},
    )
    if (
        seen.get("run_id") != linked
        or seen.get("revision") != revision
        or seen.get("booking_views") != detail["booking_views"]
    ):
        raise RuntimeError("linked inventory changed")
    record["pages"] = seen["booking_views"]
    checks, extra_body = select(record["pages"])
    record.update(
        revision=revision,
        target_ref=TARGET,
        warden_policy=detail["warden_policy"],
        planned_checks=len(checks),
        metrics={"verification_calls": 0},
        discovery_audit_refs=seen["audit_refs"],
        discovery_evidence_refs=seen["evidence_refs"],
        timestamps={"T0": detail["timestamps"]["T0"]},
    )
    evidence = {}
    for name, identity, capability, fixture, oracle in checks:
        if run_id in halted_runs:
            raise RuntimeError("run halted")
        test_plan = plan(linked, name, capability, fixture, oracle)
        result = await execute_check(pacer, linked, test_plan, identity, parent=run_id)
        if (
            result["status"] != "completed"
            or not isinstance(result["evidence_refs"], list)
            or len(result["evidence_refs"]) != 1
            or not isinstance(result["evidence_refs"][0], str)
        ):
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
    record["timestamps"]["verification_completed"] = timestamp()
    record["metrics"]["verification_calls"] = 1
    record["execution_complete"] = len(record["tests"]) == record["planned_checks"]
    record["verification"] = verified
    record["statuses"] = verified["statuses"]
    issue = await collect_audit(record, linked=True)
    check_stopped(run_id)
    record["request_count"] = record["metrics"]["request_count"]
    record["timestamps"]["completed_at"] = timestamp()
    if issue:
        raise RuntimeError(issue)
    return verified["results"], evidence


def note_rule(
    record: dict, rule: dict, finding_id: str, result: dict, evidence: dict[str, str]
) -> None:
    """Stage linked results. No case or approval changes precede acceptance."""
    names = result["evidence_names"]
    record["rules"].append(
        {
            **{
                k: rule[k]
                for k in (
                    *RULE_TEXT,
                    "category",
                    "severity",
                    "severity_reason",
                    "owner_team",
                    "remediation",
                )
            },
            "finding_id": finding_id,
            "title": rule["title"],
            "owner_source": "sample laboratory assignment",
            "observed_at": timestamp(),
            "evidence_refs": [evidence[name] for name in names],
            "evidence_run_id": record["run_id"],
            "reason": rule.get("observed")
            if result["outcome"] == "violation"
            else rule["expected"]
            if result["outcome"] == "secure"
            else None,
            "extra_test": rule.get("extra_test"),
            "affected_page": rule.get("affected_page"),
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


def unfinished(run_id: str, record: dict, exc: Exception) -> None:
    """Fixed rules keep their own result; an interrupted linked part is reported as such."""
    record["status"] = "stopping" if run_id in halted_runs else "incomplete"
    record["error"] = "linked_result_unavailable_or_inconsistent"


LINKED_ERRORS = (
    RuntimeError,
    httpx.HTTPError,
    LookupError,
    ValueError,
    TypeError,
    AttributeError,
    OSError,
)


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
            note_rule(record, rule, finding_id, result, evidence)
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
    with connection() as db:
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
    check_stopped(run_id)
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
        check_stopped(run_id)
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
            note_rule(record, rule, finding_id, result, evidence)
        record["status"] = "completed"
    except LINKED_ERRORS as exc:
        unfinished(run_id, record, exc)
        if run_id in halted_runs:
            raise


async def execute_run(run_id: str, revision: str, received_at: str):
    detail = {
        **build_information(),
        "run_id": run_id,
        "revision": revision,
        "target_ref": TARGET,
        "state": "running",
        "execution_complete": False,
        "accepted": False,
        "review_required": False,
        "overall_verdict": "inconclusive",
        "evidence_complete": False,
        "audit_integrity": "unknown",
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
    pacer = Pacer()
    suggestion: asyncio.Task | None = None
    problem = "controller_storage_unavailable"
    try:
        check_stopped(run_id)
        save_run(run_id, revision, "running", detail)
        detail["timestamps"]["T1"] = timestamp()
        with connection() as db:
            previous_active_paths = [
                row[0]
                for row in db.execute(
                    "SELECT path FROM inventory_history ORDER BY path"
                )
            ]
            previous = db.execute(
                "SELECT detail FROM runs WHERE status='completed' ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        previous_inventory = (
            json.loads(previous[0]).get("inventory", []) if previous else []
        )
        problem = "discovery_evidence_unavailable_or_inconsistent"
        discovery = await peer_call(
            8102,
            "/discover",
            {
                "run_id": run_id,
                "revision": revision,
                "previous_active_paths": previous_active_paths,
            },
        )
        if discovery.get("run_id") != run_id or discovery.get("revision") != revision:
            raise RuntimeError(problem)
        detail["inventory"] = discovery["inventory"]
        if "booking_views" in discovery:
            detail["traffic"] = compare(detail["inventory"])
        detail["inferred_openapi"] = discovery["inferred_openapi"]
        detail["discovery_evidence_refs"] = discovery["evidence_refs"]
        detail["discovery_audit_refs"] = discovery.get("audit_refs")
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
        # Older inventory records do not declare the linked lab profile.
        # Absence of the field is distinct from an observed empty list.
        if "booking_views" in discovery:
            detail["booking_views"] = discovery["booking_views"]
            check_stopped(run_id)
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
        problem = "warden_execution_incomplete"
        save_run(run_id, revision, "running", detail)
        for name, identity, capability, fixture, oracle in TESTS:
            check_stopped(run_id)
            test_plan = plan(run_id, name, capability, fixture, oracle)
            result = await execute_check(pacer, run_id, test_plan, identity)
            if (
                result["status"] != "completed"
                or not isinstance(result["evidence_refs"], list)
                or len(result["evidence_refs"]) != 1
                or not isinstance(result["evidence_refs"][0], str)
            ):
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
            detail["execution_complete"] = len(detail["tests"]) == len(TESTS)
            save_run(run_id, revision, "running", detail)
        check_stopped(run_id)
        problem = "verification_evidence_unavailable_or_inconsistent"
        verified = await peer_call(
            8103,
            "/verify",
            {"run_id": run_id, "revision": revision, "evidence": evidence},
        )
        detail["timestamps"]["verification_completed"] = timestamp()
        detail["verification"] = verified
        detail["rules"] = rule_verdicts(verified, evidence)
        detail["overall_verdict"] = run_verdict(detail["rules"])
        detail["observations"] = finding_history.observations(
            detail["rules"], RULES, evidence
        )
        detail["metrics"].update(verification_calls=1, evidence_reads=len(evidence))
        save_run(run_id, revision, "running", detail)
        check_stopped(run_id)
        problem = "warden_audit_unavailable"
        issue = await collect_audit(detail)
        check_stopped(run_id)
        if issue:
            problem = issue
            raise RuntimeError(issue)
        if suggestion is not None:
            problem = "linked_evidence_unavailable_or_inconsistent"
            if not new_pages:
                await run_release_checks(run_id, detail, pacer)
            check_stopped(run_id)
            await run_extra_tests(run_id, detail, pacer, suggestion)
            check_stopped(run_id)
            detail["metrics"]["extra_request_count"] = sum(
                detail[part].get("request_count", 0)
                for part in ("extra_tests", "follow_up_tests")
            )
            detail["metrics"]["release_request_count"] = detail["release_checks"].get(
                "request_count"
            )
        detail["pacing"] = pacer.summary()
        detail["overall_verdict"] = combined_verdict(detail)
        if not consistent_rules(detail):
            problem = "rule_verdicts_inconclusive"
            raise RuntimeError(problem)
        financial = next(
            row for row in detail["rules"] if row["category"] == "business_logic"
        )
        kind = financial["financial"]["kind"]
        if kind == "insufficient_evidence" or (
            (kind in ("within_rule", "fare_mismatch"))
            != (financial["outcome"] == "secure")
        ):
            problem = "financial_observation_inconsistent"
            raise RuntimeError(problem)
        # Store the observations before attempting the all-or-nothing acceptance write.
        problem = "acceptance_transaction_failed"
        save_run(run_id, revision, "running", detail)
        accept(detail)
    except (Exception, asyncio.CancelledError) as exc:
        # Avoid serializing exception strings, upstream responses or raw credentials.
        if isinstance(exc, finding_history.StaleEvidence):
            problem = "evidence_reference_reused"
            detail["evidence_complete"] = False
        stopping = run_id in halted_runs
        if stopping and run_id in stop_signals:
            await stop_signals[run_id].wait()
        if stopping or "receipt_reconciliation" not in detail:
            await collect_audit(detail)
        detail["pacing"] = pacer.summary()
        detail["overall_verdict"] = combined_verdict(detail)
        await record_interruption(detail, problem)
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
                AttributeError,
                OverflowError,
            ),
        ):
            raise
    finally:
        if suggestion is not None and not suggestion.done():
            suggestion.cancel()
        stop_signals.pop(run_id, None)
        halted_runs.discard(run_id)


def check_stopped(run_id):
    if run_id in halted_runs:
        raise RuntimeError("run halted")


async def collect_audit(detail, *, linked=False):
    """Read-only snapshots for completed, stopped and interrupted work."""

    async def read(resource):
        try:
            return await warden_call(
                "GET",
                f"/v1/runs/{detail['run_id']}/{resource}",
                os.environ["LAB_CONTROLLER_TOKEN"],
            )
        except (
            RuntimeError,
            httpx.HTTPError,
            OSError,
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
        ):
            return None

    receipts, records, verification = await asyncio.gather(
        read("receipts"), read("audit"), read("audit/verification")
    )
    return record_audit(detail, receipts, records, verification, linked=linked)


def finish_times(detail):
    timestamps = detail["timestamps"]
    timestamps["completed_at"] = timestamp()
    if not detail.get("new_pages") and detail.get("receipt_reconciliation", {}).get(
        "matched"
    ):
        started = next(
            (
                r["started_ms"]
                for r in detail["receipts"]
                if r["plan_id"].endswith("-own_alice")
            ),
            None,
        )
        if started is not None:
            timestamps["T4"] = (
                datetime.fromtimestamp(started / 1000, UTC)
                .isoformat()
                .replace("+00:00", "Z")
            )
    start = datetime.fromisoformat(timestamps["T0"])
    for name, boundary in (
        ("change_to_discovery_ms", "T2"),
        ("change_to_first_test_ms", "T4"),
        ("change_to_verification_ms", "verification_completed"),
        ("change_to_finding_ms", "T5"),
        ("total_run_ms", "completed_at"),
        ("retest_ms", "T7"),
    ):
        value = timestamps.get(boundary)
        detail["metrics"][name] = (
            round((datetime.fromisoformat(value) - start).total_seconds() * 1000, 3)
            if value
            else None
        )
    detail["metrics"]["finding_presented_at"] = None


def accept(detail):
    # Rollback must also discard uncommitted case projections and timestamps in memory.
    if not consistent_rules(detail) or not proof_complete(detail):
        raise ValueError("inconsistent acceptance proof")
    candidate = deepcopy(detail)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute(
            "SELECT status FROM runs WHERE run_id=?", (detail["run_id"],)
        ).fetchone()
        if current != ("running",):
            raise RuntimeError("run no longer eligible")
        finding_history.apply_accepted(db, candidate)
        candidate.update(state="completed", accepted=True, review_required=False)
        finish_times(candidate)
        _store_run(db, candidate)


async def record_interruption(detail, problem):
    run_id = detail["run_id"]
    if run_id in stop_signals:
        await stop_signals[run_id].wait()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute(
            "SELECT status,detail FROM runs WHERE run_id=?", (run_id,)
        ).fetchone()
        if current and current[0] not in ("running", "queued", "stopping"):
            return
        stop = json.loads(current[1]).get("stop") if current else None
        status = "incomplete"
        if stop:
            count = detail["metrics"].get("request_count")
            stop.update(
                final_receipt_count=count,
                unfinished_checks=detail["planned_checks"] - len(detail["tests"]),
            )
            detail["stop"] = stop
            if stop.get("acknowledged_at"):
                status, problem = "halted", "operator_halt"
            else:
                problem = "operator_halt_unconfirmed"
        finalize_interrupted_groups(detail)
        detail.update(state=status, error=problem, accepted=False, review_required=True)
        finish_times(detail)
        log_review_safely(db, detail)
        _store_run(db, detail)


@app.get("/health")
async def health():
    async def check(client, name, port, path):
        base = os.getenv(f"LAB_{name.upper()}_URL", f"http://127.0.0.1:{port}")
        try:
            response = await client.get(f"{base}{path}")
            return name, peer_ready(name, response)
        except (
            httpx.HTTPError,
            RuntimeError,
            AttributeError,
            ValueError,
            TypeError,
            OSError,
        ):
            return name, False

    async with httpx.AsyncClient(
        timeout=2, trust_env=False, verify=tls_context()
    ) as client:
        peers = dict(
            await asyncio.gather(
                check(client, "discovery", 8102, "/health"),
                check(client, "verification", 8103, "/health"),
                check(client, "warden", 8104, "/v1/health"),
            )
        )
    budget = request_budget()
    # cap.observe_dynamic defines eight possible observations in the lab
    # policy. This is a planning figure, never a measured request count.
    full_suite = len(TESTS) + 8
    return {
        "component": "controller",
        "ready": all(peers.values()),
        "peers": peers,
        "production_activation": False,
        "warden_policy": {
            "policy_ref": POLICY,
            "max_requests_per_run": budget,
            "full_suite_requests": full_suite,
            "budget_insufficient": budget < full_suite if budget is not None else None,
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
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute(
            "SELECT run_id,revision FROM deployments WHERE event_id=?",
            (event.event_id,),
        ).fetchone()
        if prior:
            if prior[1] != event.revision:
                raise HTTPException(409, "event ID reused for a different revision")
            return {"run_id": prior[0], "duplicate": True}
        if db.execute(
            "SELECT 1 FROM runs WHERE status IN ('queued','running','stopping')"
        ).fetchone():
            raise HTTPException(409, "previous deployment is still being evaluated")
        latest = max(
            (
                int(row[0].rsplit("-", 1)[1])
                for row in db.execute("SELECT revision FROM deployments")
            ),
            default=0,
        )
        if int(event.revision.rsplit("-", 1)[1]) <= latest:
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
                        **build_information(),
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
    with connection() as db:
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
    with connection() as db:
        row = db.execute("SELECT detail FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        raise HTTPException(404, "unknown run")
    return json.loads(row[0])


@app.get("/findings")
async def findings(authorization: str = Header(default="")):
    require_reader(authorization)
    with connection() as db:
        return current_cases(db, finding_history.current_findings(db))


@app.get("/findings/{finding_id}/history")
async def finding_events(
    finding_id: str,
    before: int | None = Query(default=None, ge=1, lt=2**63),
    limit: int = Query(default=30, ge=1, le=100),
    authorization: str = Header(default=""),
):
    require_reader(authorization)
    with connection() as db:
        if not db.execute(
            "SELECT 1 FROM findings WHERE finding_id=?", (finding_id,)
        ).fetchone():
            raise HTTPException(404, "unknown finding")
        return finding_history.history(db, finding_id, before, limit)


@app.post("/findings/{finding_id}/decision")
async def decide(
    finding_id: str, body: Decision, authorization: str = Header(default="")
):
    """A person confirms or dismisses a serious finding before its team is asked to act.

    This never changes the verdict: only fresh secure evidence can close a finding.
    """
    require_operator(authorization)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        return decide_finding(
            db, finding_id, body.run_id, body.decision, body.note.strip()
        )


@app.post("/runs/{run_id}/halt")
async def halt(run_id: str, authorization: str = Header(default="")):
    require_operator(authorization)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT status,detail FROM runs WHERE run_id=?", (run_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "unknown run")
        if row[0] not in ("queued", "running"):
            raise HTTPException(409, "run is not active")
        detail = json.loads(row[1])
        stop = {
            "requested_at": timestamp(),
            "status": "stopping",
            "acknowledged_at": None,
            "in_flight": None,
            "final_receipt_count": None,
            "unfinished_checks": len(TESTS) - len(detail.get("tests", [])),
        }
        detail.update(state="stopping", stop=stop)
        _store_run(db, detail)
    halted_runs.add(run_id)
    signal = stop_signals[run_id] = asyncio.Event()

    async def request_stop(active_id):
        outcome = await warden_call(
            "POST",
            f"/v1/runs/{active_id}/halt",
            os.environ["LAB_CONTROLLER_TOKEN"],
            {"reason_code": "operator_halt"},
        )
        if (
            not isinstance(outcome, dict)
            or outcome.get("status") != "halted"
            or type(outcome.get("in_flight_count")) is not int
            or outcome["in_flight_count"] < 0
            or not isinstance(outcome.get("halt_ref"), str)
            or not re.fullmatch(r"halt-[A-Za-z0-9_-]{1,100}", outcome["halt_ref"])
        ):
            raise RuntimeError("unconfirmed stop")
        return outcome

    try:
        # A parent stop must reach each active child even if another halt fails.
        children = [
            extended_run_id(run_id, kind)
            for key, kind in LINKED_PARTS.items()
            if detail.get(key, {}).get("status") == "running"
        ]
        replies = await asyncio.gather(
            *(request_stop(rid) for rid in [run_id, *children]), return_exceptions=True
        )
        if any(isinstance(reply, BaseException) for reply in replies):
            raise RuntimeError("unconfirmed stop")
        stop.update(
            acknowledged_at=timestamp(),
            in_flight=sum(reply["in_flight_count"] for reply in replies),
            status="halted",
            halt_ref=replies[0]["halt_ref"],
            linked_halt_refs=[reply["halt_ref"] for reply in replies[1:]],
            acknowledged_run_ids=[run_id, *children],
        )
        return {**stop, "in_flight_count": stop["in_flight"]}
    except (
        RuntimeError,
        httpx.HTTPError,
        KeyError,
        ValueError,
        OSError,
        TypeError,
        AttributeError,
    ):
        stop["status"] = "unconfirmed"
        raise HTTPException(
            503, "controller stopped locally, Warden confirmation unavailable"
        ) from None
    finally:
        try:
            with connection() as db:
                _store_run(db, detail)
        finally:
            signal.set()
