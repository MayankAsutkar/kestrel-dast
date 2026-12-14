"""Opt-in local lab coordinator; production Controller dispatch gates are untouched."""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import sqlite3
import uuid
from pathlib import Path
from datetime import datetime, UTC

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .common import TARGET, plan, timestamp, warden_call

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
    for run_id, revision, raw in db.execute("SELECT run_id,revision,detail FROM runs WHERE status IN ('running','queued')").fetchall():
        detail = json.loads(raw)
        detail.update(state="incomplete", error="controller_restarted_outcome_uncertain")
        db.execute("UPDATE runs SET status='incomplete',detail=? WHERE run_id=?", (json.dumps(detail), run_id))

active_tasks: set[asyncio.Task] = set()
halted_runs: set[str] = set()


class Deployment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(max_length=80)
    target_ref: str = Field(max_length=80)
    revision: str = Field(max_length=80)


def require_operator(authorization: str):
    if not hmac.compare_digest(authorization, f"Bearer {os.environ['LAB_OPERATOR_TOKEN']}"):
        raise HTTPException(401, "operator authentication required")


def require_reader(authorization: str):
    if authorization not in (f"Bearer {os.environ['LAB_OPERATOR_TOKEN']}",
                             f"Bearer {os.environ['LAB_VIEWER_TOKEN']}"):
        raise HTTPException(401, "viewer authentication required")


def wire(data: dict) -> dict:
    return {"schema_version": "1.0", "request_id": f"r-{uuid.uuid4().hex[:16]}", "data": data}


def save_run(run_id: str, revision: str, status: str, detail: dict):
    with sqlite3.connect(database) as db:
        db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?)", (run_id, revision, status, json.dumps(detail)))


async def peer_call(port: int, path: str, body: dict) -> dict:
    name = {8102: "DISCOVERY", 8103: "VERIFICATION"}[port]
    url = os.getenv(f"LAB_{name}_URL", f"http://127.0.0.1:{port}")
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        response = await client.post(f"{url}{path}", json=body,
                                     headers={"Authorization": f"Bearer {os.environ['LAB_PEER_TOKEN']}"})
    response.raise_for_status()
    return response.json()


TESTS = (
    ("own_alice", "id-alice", "cap.read_booking", "fx-alice-booking", "orc-own-read-allowed"),
    ("own_bob", "id-bob", "cap.read_booking", "fx-bob-booking", "orc-own-read-allowed"),
    ("shared", "id-bob", "cap.read_booking", "fx-shared-booking", "orc-own-read-allowed"),
    ("cross_primary", "id-bob", "cap.read_booking", "fx-alice-booking", "orc-owner-deny"),
    ("cross_summary", "id-bob", "cap.read_booking_summary", "fx-alice-booking", "orc-owner-deny"),
    ("fare_alice", "id-alice", "cap.read_fare", "fx-alice-booking", "orc-own-read-allowed"),
    ("payment_alice", "id-alice", "cap.read_payment_record", "fx-alice-booking", "orc-own-read-allowed"),
    ("refund_alice", "id-alice", "cap.read_refund_record", "fx-alice-booking", "orc-own-read-allowed"),
    ("fare_bob", "id-bob", "cap.read_fare", "fx-bob-booking", "orc-own-read-allowed"),
    ("payment_bob", "id-bob", "cap.read_payment_record", "fx-bob-booking", "orc-own-read-allowed"),
    ("refund_bob", "id-bob", "cap.read_refund_record", "fx-bob-booking", "orc-own-read-allowed"),
    ("me_bob", "id-bob", "cap.read_me", "fx-empty", "orc-own-read-allowed"),
    ("me_expired", "id-expired", "cap.read_me", "fx-empty", "orc-own-read-allowed"),
    ("profile_alice", "id-alice", "cap.read_profile", "fx-empty", "orc-own-read-allowed"),
    ("profile_bob", "id-bob", "cap.read_profile", "fx-empty", "orc-own-read-allowed"),
    ("restricted_alice", "id-alice", "cap.read_restricted", "fx-empty", "orc-own-read-allowed"),
    ("restricted_bob", "id-bob", "cap.read_restricted", "fx-empty", "orc-owner-deny"),
    ("search_clean", "id-alice", "cap.search", "fx-query-clean", "orc-own-read-allowed"),
    ("search_crafted", "id-alice", "cap.search", "fx-query-crafted", "orc-input-reject"),
    ("media_public", "id-alice", "cap.read_media", "fx-media-public", "orc-own-read-allowed"),
    ("media_internal", "id-alice", "cap.read_media", "fx-media-internal", "orc-owner-deny"),
)


async def execute_run(run_id: str, revision: str, received_at: str):
    detail = {"run_id": run_id, "revision": revision, "target_ref": TARGET,
              "state": "running", "timestamps": {"T0": received_at}, "inventory": [],
              "tests": [], "finding": None, "metrics": {"llm_calls": 0, "tokens": 0, "external_model_cost_minor": 0}}
    save_run(run_id, revision, "running", detail)
    try:
        detail["timestamps"]["T1"] = timestamp()
        with sqlite3.connect(database) as db:
            earlier = [json.loads(row[0]) for row in db.execute(
                "SELECT detail FROM runs WHERE status='completed' ORDER BY rowid").fetchall()]
        previous_active_paths = sorted({item["path"] for prior in earlier
                                        for item in prior.get("inventory", [])
                                        if item.get("classification") == "active"})
        previous_inventory = earlier[-1].get("inventory", []) if earlier else []
        discovery = await peer_call(8102, "/discover", {"run_id": run_id, "revision": revision,
                                                          "previous_active_paths": previous_active_paths})
        detail["inventory"] = discovery["inventory"]
        detail["inferred_openapi"] = discovery["inferred_openapi"]
        detail["discovery_evidence_refs"] = discovery["evidence_refs"]
        detail["timestamps"]["T2"] = timestamp()
        if not {"/api/me", "/api/bookings"} <= {i["path"] for i in discovery["inventory"]}:
            raise RuntimeError("required discovery observations missing")
        before = {(item["method"], item["path"]): item for item in previous_inventory}
        after = {(item["method"], item["path"]): item for item in discovery["inventory"]}
        changed = sorted({path for method, path in before.keys() | after.keys()
                          if (method, path) not in before or (method, path) not in after or
                          any(before[(method, path)].get(field) != after[(method, path)].get(field)
                              for field in ("classification", "field_names"))})
        detail["affected_resources"] = changed
        detail["impact_completeness"] = "partial"
        detail["selection_reason"] = "bounded_full_suite_while_response_behavior_changes_are_unobservable_in_discovery"
        detail["timestamps"]["T3"] = timestamp()
        evidence = {}
        for name, identity, capability, fixture, oracle in TESTS:
            if run_id in halted_runs:
                raise RuntimeError("run halted")
            test_plan = plan(run_id, name, capability, fixture, oracle)
            result = await warden_call("POST", "/v1/execute", os.environ["LAB_CONTROLLER_TOKEN"], {
                "run_id": run_id, "test_plan": test_plan, "identity_ref": identity,
            })
            if result["status"] != "completed" or len(result["evidence_refs"]) != 1:
                raise RuntimeError(f"Warden incomplete: {name}: {result['status']}")
            if "T4" not in detail["timestamps"]:
                detail["timestamps"]["T4"] = timestamp()
            evidence[name] = result["evidence_refs"][0]
            detail["tests"].append({"name": name, "plan_id": test_plan["plan_id"],
                                    "evidence_ref": evidence[name], "audit_refs": result["audit_refs"]})
            save_run(run_id, revision, "running", detail)
        verified = await peer_call(8103, "/verify", {"run_id": run_id, "revision": revision, "evidence": evidence})
        receipts = await warden_call("GET", f"/v1/runs/{run_id}/receipts", os.environ["LAB_CONTROLLER_TOKEN"])
        receipt_items = receipts["items"]
        expected_receipts = verified.get("receipt_ids", {})
        if (set(expected_receipts) != set(evidence) or len(receipt_items) != len(TESTS) + len(detail["discovery_evidence_refs"]) or
            any(not any(r["receipt_id"] == expected_receipts[name] and
                            r["plan_id"] == f"{run_id}-{name}" and
                            r["run_id"] == run_id and r["target_ref"] == TARGET and
                            r["outcome"] == "completed" for r in receipt_items)
                for name in evidence)):
            raise RuntimeError("evidence receipt binding mismatch")
        if run_id in halted_runs:
            raise RuntimeError("run halted")
        detail["verification"] = verified
        detail["timestamps"]["verification_completed"] = timestamp()
        detail["findings"] = []
        for category, outcome, finding_id, title, remediation, names in (
            ("access_control", verified["outcome"], "finding-cross-agency-booking",
             "Cross-agency booking read", "Enforce agency ownership on booking detail and summary reads.",
             ("cross_primary", "cross_summary")),
            ("business_logic", verified["business_outcome"], "finding-refund-exceeds-payment",
             "Refund record exceeds paid fare", "Keep refund totals at or below the synthetic paid amount.",
             ("fare_alice", "payment_alice", "refund_alice", "fare_bob", "payment_bob", "refund_bob")),
            ("authentication", verified["auth_outcome"], "finding-expired-session-accepted",
             "Expired synthetic session accepted", "Reject expired sessions before returning user data.",
             ("me_bob", "me_expired")),
            ("data_exposure", verified["exposure_outcome"], "finding-profile-marker-disclosed",
             "Synthetic sensitive marker disclosed", "Remove the canary field from the profile export response.",
             ("profile_alice", "profile_bob")),
            ("api_hygiene", verified["hygiene_outcome"], "finding-restricted-ledger-exposed",
             "Restricted synthetic agency ledger exposed", "Authorize agency access before returning restricted ledger data.",
             ("restricted_alice", "restricted_bob")),
            ("injection", verified["injection_outcome"], "finding-search-filter-accepted",
             "Invalid synthetic search filter accepted", "Reject unsupported search expressions before evaluating them.",
             ("search_clean", "search_crafted")),
            ("server_side", verified["server_outcome"], "finding-internal-resource-exposed",
             "Internal synthetic resource exposed", "Restrict the resource selector to approved public assets.",
             ("media_public", "media_internal")),
        ):
            refs = [evidence[name] for name in names]
            if outcome == "violation":
                detail["timestamps"].setdefault("T5", timestamp())
                finding = {"finding_id": finding_id, "category": category, "title": title,
                           "severity": "high", "status": "open", "revision": revision,
                           "run_id": run_id, "evidence_refs": refs, "remediation": remediation}
                with sqlite3.connect(database) as db:
                    prior = db.execute("SELECT first_revision FROM findings WHERE finding_id=?", (finding_id,)).fetchone()
                    db.execute("INSERT OR REPLACE INTO findings VALUES (?,?,?,?,?,?)",
                               (finding_id, category, "open", prior[0] if prior else revision,
                                revision, json.dumps(finding)))
                detail["findings"].append(finding)
                detail["finding"] = detail["finding"] or finding
            elif outcome == "secure":
                with sqlite3.connect(database) as db:
                    prior = db.execute("SELECT evidence FROM findings WHERE finding_id=? AND status='open'", (finding_id,)).fetchone()
                    if prior:
                        finding = json.loads(prior[0])
                        finding.update(status="resolved", retest_run_id=run_id, retest_revision=revision,
                                       retest_evidence_refs=refs)
                        db.execute("UPDATE findings SET status='resolved',last_revision=?,evidence=? WHERE finding_id=?",
                                   (revision, json.dumps(finding), finding_id))
                        detail["findings"].append(finding)
                        detail["finding"] = detail["finding"] or finding
                        detail["timestamps"]["T7"] = timestamp()
        detail["metrics"]["request_count"] = len(receipt_items)
        detail["receipts"] = receipt_items
        detail["metrics"]["verification_calls"] = 1
        detail["metrics"]["evidence_reads"] = len(evidence)
        started = [r["started_ms"] for r in receipt_items if r["plan_id"].endswith("-own_alice")]
        if started:
            detail["timestamps"]["T4"] = datetime.fromtimestamp(min(started) / 1000, UTC).isoformat().replace("+00:00", "Z")
        detail["timestamps"]["completed_at"] = timestamp()
        t0 = datetime.fromisoformat(received_at)
        for name, boundary in (("change_to_discovery_ms", "T2"), ("change_to_first_test_ms", "T4"),
                               ("change_to_finding_ms", "T5"), ("total_run_ms", "completed_at"), ("retest_ms", "T7")):
            value = detail["timestamps"].get(boundary)
            detail["metrics"][name] = round((datetime.fromisoformat(value) - t0).total_seconds() * 1000, 3) if value else None
        detail["metrics"]["finding_presented_at"] = None
        detail["state"] = "completed"
        save_run(run_id, revision, "completed", detail)
    except Exception as exc:
        detail["state"] = "halted" if run_id in halted_runs else "incomplete"
        detail["error"] = str(exc)[:250]
        save_run(run_id, revision, detail["state"], detail)


@app.get("/health")
async def health():
    peers = {}
    async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
        for name, port, path in (("discovery", 8102, "/health"), ("verification", 8103, "/health"), ("warden", 8104, "/v1/health")):
            try:
                base = os.getenv(f"LAB_{name.upper()}_URL", f"http://127.0.0.1:{port}")
                response = await client.get(f"{base}{path}")
                peers[name] = response.status_code == 200
            except httpx.HTTPError:
                peers[name] = False
    return {"component": "controller", "ready": all(peers.values()), "peers": peers,
            "production_activation": False}


@app.get("/v1/health")
async def contract_health():
    status = await health()
    return wire({"mode": "lab", "revision": "live-lab-v5", "contract_version": "1.0", "ready": status["ready"]})


@app.get("/v1/capabilities")
async def capabilities():
    status = await health()
    return wire({"mode": "lab", "revision": "live-lab-v5", "contract_version": "1.0",
                 "ready": status["ready"], "capabilities": ["live_lab_runs", "live_lab_findings"]})


@app.get("/v1/session")
async def session(authorization: str = Header(default="")):
    require_reader(authorization)
    return wire({"authenticated": True})


@app.post("/deploy")
async def deploy(event: Deployment, authorization: str = Header(default="")):
    require_operator(authorization)
    if event.target_ref != TARGET or not re.fullmatch(r"lab-(?:rev|bench)-[1-9][0-9]*", event.revision) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", event.event_id):
        raise HTTPException(422, "invalid scoped deployment")
    with sqlite3.connect(database) as db:
        prior = db.execute("SELECT run_id,revision FROM deployments WHERE event_id=?", (event.event_id,)).fetchone()
        if prior:
            if prior[1] != event.revision:
                raise HTTPException(409, "event ID reused for a different revision")
            return {"run_id": prior[0], "duplicate": True}
        if db.execute("SELECT 1 FROM runs WHERE status IN ('queued','running')").fetchone():
            raise HTTPException(409, "previous deployment is still being evaluated")
        revisions = [int(row[0].rsplit('-', 1)[1]) for row in db.execute("SELECT revision FROM deployments")]
        if revisions and int(event.revision.rsplit('-', 1)[1]) <= max(revisions):
            raise HTTPException(409, "deployment revision is stale")
        run_id = f"run-{uuid.uuid4().hex[:16]}"
        received_at = timestamp()
        try:
            db.execute("INSERT INTO deployments VALUES (?,?,?,?)", (event.event_id, event.revision, run_id, received_at))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "revision already submitted") from exc
        db.execute("INSERT INTO runs VALUES (?,?,?,?)", (run_id, event.revision, "queued", json.dumps({"run_id":run_id,"revision":event.revision,"state":"queued","timestamps":{"T0":received_at},"inventory":[],"tests":[],"metrics":{}})))
    task = asyncio.create_task(execute_run(run_id, event.revision, received_at))
    active_tasks.add(task)
    task.add_done_callback(active_tasks.discard)
    return {"run_id": run_id, "duplicate": False}


@app.get("/runs")
async def runs(authorization: str = Header(default="")):
    require_reader(authorization)
    with sqlite3.connect(database) as db:
        return [dict(run_id=r[0], revision=r[1], status=r[2], detail=json.loads(r[3]))
                for r in db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 30")]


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
    outcome = await warden_call("POST", f"/v1/runs/{run_id}/halt", os.environ["LAB_CONTROLLER_TOKEN"], {"reason_code": "operator_halt"})
    return outcome
