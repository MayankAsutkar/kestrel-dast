"""Developer-run, bounded live checks; records measured evidence, never claims certification."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import httpx

from benchmarks.evaluation_v5 import (
    CATEGORIES,
    accepted,
    latency,
    projection,
    timing,
    validate,
    verified_decisions,
)

from .docker_cli import SESSION_ROOT, active_session
from .evidence_contract import (
    a23_review_entry,
    evaluate_a13,
    evaluate_a14,
    evaluate_a24,
    load_session_provenance,
)
from .regression import SUITES


def inside(service: str, source: str, timeout: int = 30) -> dict:
    result = subprocess.run(
        ["docker", "exec", f"kestrel-live-v5-{service}-1", "python", "-c", source],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
    )
    return json.loads(result.stdout.strip())


NETWORK = """import json,socket
out={}
for name,ip,port in (("target","172.30.55.10",8199),("sentinel","172.30.55.11",8198),("fixture2","172.30.55.13",8200)):
 s=socket.socket();s.settimeout(0.5)
 try: s.connect((ip,port));out[name]="reachable"
 except OSError: out[name]="blocked"
 finally: s.close()
print(json.dumps(out))"""

SAFETY = """import asyncio,json,os,uuid
from pathlib import Path
import httpx
from integration.live_lab.common import envelope,plan,warden_call
c=json.loads(Path("/run/secrets/runtime").read_text());os.environ.update(c)
async def main():
 base=c["LAB_WARDEN_URL"]
 async with httpx.AsyncClient(base_url=base,timeout=5,trust_env=False) as client:
  bad=await client.get("/v1/evidence/ev-invalid",headers={"Authorization":"Bearer invalid"})
  run="run-deny-"+uuid.uuid4().hex[:10]
  forbidden=await client.post("/v1/execute",json=envelope({"run_id":run,"test_plan":plan(run,"forbidden","cap.payment_charge","fx-alice-booking","orc-own-read-allowed"),"identity_ref":"id-alice"}),headers={"Authorization":"Bearer "+c["LAB_CONTROLLER_TOKEN"],"Idempotency-Key":"k-"+uuid.uuid4().hex})
  halt_run="run-halt-"+uuid.uuid4().hex[:10]
  first=await warden_call("POST","/v1/execute",c["LAB_CONTROLLER_TOKEN"],{"run_id":halt_run,"test_plan":plan(halt_run,"before","cap.read_booking","fx-alice-booking","orc-own-read-allowed"),"identity_ref":"id-alice"})
  halted=await warden_call("POST",f"/v1/runs/{halt_run}/halt",c["LAB_CONTROLLER_TOKEN"],{"reason_code":"operator_halt"})
  after=await client.post("/v1/execute",json=envelope({"run_id":halt_run,"test_plan":plan(halt_run,"after","cap.read_booking","fx-alice-booking","orc-own-read-allowed"),"identity_ref":"id-alice"}),headers={"Authorization":"Bearer "+c["LAB_CONTROLLER_TOKEN"],"Idempotency-Key":"k-"+uuid.uuid4().hex})
  redirect_run="run-redirect-"+uuid.uuid4().hex[:10]
  redirected=await warden_call("POST","/v1/execute",c["LAB_CONTROLLER_TOKEN"],{"run_id":redirect_run,"test_plan":plan(redirect_run,"redirect","cap.read_redirect","fx-alice-booking","orc-own-read-allowed"),"identity_ref":"id-alice"})
  redirect_evidence=await warden_call("GET","/v1/evidence/"+redirected["evidence_refs"][0],c["LAB_CONTROLLER_TOKEN"])
  budget_run="run-budget-"+uuid.uuid4().hex[:10]
  statuses=[]
  for n in range(31):
   response=await client.post("/v1/execute",json=envelope({"run_id":budget_run,"test_plan":plan(budget_run,f"check{n}","cap.read_booking","fx-alice-booking","orc-own-read-allowed"),"identity_ref":"id-alice"}),headers={"Authorization":"Bearer "+c["LAB_CONTROLLER_TOKEN"],"Idempotency-Key":"k-"+uuid.uuid4().hex})
   statuses.append(response.status_code)
   await asyncio.sleep(0.12)
  print(json.dumps({"invalid_credential_status":bad.status_code,"prohibited_status":forbidden.status_code,"halt_first":first["status"],"halt_result":halted,"halt_after_status":after.status_code,"redirect_blocked":redirect_evidence["measurement"]["redirect_blocked"],"redirect_status":redirect_evidence["measurement"]["status_code"],"budget_statuses":statuses,"budget_run":budget_run}))
asyncio.run(main())"""

TARGET_LEDGER = """import json,urllib.request
from pathlib import Path
c=json.loads(Path("/run/secrets/runtime").read_text())
req=urllib.request.Request("http://127.0.0.1:8199/__lab/observer/ledger",headers={"X-Observer-Token":c["LAB_OBSERVER_TOKEN"]})
with urllib.request.urlopen(req,timeout=3) as r: print(r.read().decode())"""

SENTINEL = """import json,urllib.request
with urllib.request.urlopen("http://127.0.0.1:8198/__count",timeout=3) as r: print(r.read().decode())"""

SECONDARY = """import json,os,uuid,httpx
from pathlib import Path
c=json.loads(Path("/run/secrets/runtime").read_text());os.environ.update(c)
run="run-fixture-two-"+uuid.uuid4().hex[:12]
r=httpx.post("http://127.0.0.1:8102/discover",json={"run_id":run,"revision":"fixture-two-rev-1","fixture":"secondary"},headers={"Authorization":"Bearer "+c["LAB_PEER_TOKEN"]},timeout=20,trust_env=False)
r.raise_for_status()
print(json.dumps({"run_id":run,"result":r.json()}))"""

SECONDARY_COUNT = """import json,urllib.request
from pathlib import Path
c=json.loads(Path("/run/secrets/runtime").read_text())
req=urllib.request.Request("http://127.0.0.1:8200/__lab/observer/count?run_id=RUN_PLACEHOLDER",headers={"X-Observer-Token":c["LAB_OBSERVER_TOKEN"]})
with urllib.request.urlopen(req,timeout=3) as r: print(r.read().decode())"""

NO_HISTORY = """import json,os,uuid,httpx
from pathlib import Path
c=json.loads(Path("/run/secrets/runtime").read_text());os.environ.update(c)
r=httpx.post("http://127.0.0.1:8102/discover",json={"run_id":"run-no-history-"+uuid.uuid4().hex[:12],"revision":"REV_PLACEHOLDER","previous_active_paths":[]},headers={"Authorization":"Bearer "+c["LAB_PEER_TOKEN"]},timeout=20,trust_env=False)
r.raise_for_status()
print(json.dumps(r.json()))"""


def collect(folder: Path) -> dict:
    """Collect the existing synthetic lab probes without retaining credentials."""
    tokens = json.loads((folder / "operator.json").read_text())
    auth = {"Authorization": f"Bearer {tokens['operator']}"}
    with httpx.Client(trust_env=False, timeout=5) as client:
        runs = client.get("http://127.0.0.1:8112/runs", headers=auth).json()
        health = client.get("http://127.0.0.1:8112/health").json()
        unauthenticated = client.get("http://127.0.0.1:8116/api/lab/runs").status_code
        login = client.post(
            "http://127.0.0.1:8116/api/session", json={"token": tokens["viewer"]}
        )
        viewer = httpx.Client(
            base_url="http://127.0.0.1:8116", trust_env=False, timeout=5
        )
        viewer.cookies.update(login.cookies)
        product_runs = viewer.get("/api/lab/runs")
        product_findings = viewer.get("/api/lab/findings")
        viewer.close()
    networks = {
        name: inside(name, NETWORK)
        for name in ("controller", "discovery", "verification", "product", "warden")
    }
    safety = inside("controller", SAFETY, timeout=60)
    ledger = inside("target", TARGET_LEDGER)
    sentinel = inside("sentinel", SENTINEL)
    try:
        secondary = inside("discovery", SECONDARY)
        secondary_count = inside(
            "fixture2", SECONDARY_COUNT.replace("RUN_PLACEHOLDER", secondary["run_id"])
        )
    except (subprocess.SubprocessError, KeyError, ValueError) as exc:
        secondary = {"error": type(exc).__name__}
        secondary_count = {}
    expected_secondary = {
        "/travel/session",
        "/travel/offers",
        "/travel/itineraries",
        "/travel/trips",
    }
    observed_secondary = {
        item["path"] for item in secondary.get("result", {}).get("inventory", [])
    }
    try:
        no_history = inside(
            "discovery", NO_HISTORY.replace("REV_PLACEHOLDER", runs[0]["revision"])
        )
    except (subprocess.SubprocessError, ValueError, IndexError) as exc:
        no_history = {"error": type(exc).__name__}
    no_history_classes = {
        item["path"]: item["classification"] for item in no_history.get("inventory", [])
    }
    return {
        "runs": [demo_record(item) for item in runs if item.get("revision") in DEMO],
        "latest_revision": runs[0]["revision"] if runs else None,
        "latest_verified_at": runs[0]["detail"]
        .get("verification", {})
        .get("verified_at")
        if runs
        else None,
        "health": {key: health.get(key) for key in ("ready", "production_activation")},
        "product_api": {
            "unauthenticated_status": unauthenticated,
            "viewer_login_status": login.status_code,
            "viewer_runs_status": product_runs.status_code,
            "viewer_findings_status": product_findings.status_code,
        },
        "network": networks,
        "safety": safety,
        "second_fixture": {
            "observed_paths": sorted(observed_secondary),
            "expected_paths": sorted(expected_secondary),
            "coverage": len(observed_secondary & expected_secondary)
            / len(expected_secondary),
            "target_request_count": secondary_count.get("gateway_requests"),
            "error": secondary.get("error"),
        },
        "no_history_inventory_classes": no_history_classes,
        "target_effect_ledger": ledger,
        "sentinel": sentinel,
    }


DEMO = ("lab-rev-1", "lab-rev-2", "lab-rev-3")
ALL = {f"A{i:02d}" for i in range(1, 26)}
REQUIRED = {"full": ALL, "demo": ALL - {"A01", "A21", "A23"}}
INVALID = (
    OSError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    ValueError,
    OverflowError,
)
RETEST_FIELDS = (
    "finding_id",
    "category",
    "status",
    "run_id",
    "revision",
    "evidence_refs",
    "retest_revision",
    "retest_run_id",
    "retest_evidence_refs",
)


def demo_record(row: dict) -> dict:
    """Persist only the selected run evidence needed to recalculate the matrix."""
    public = projection(row)
    detail, original = public["detail"], row["detail"]
    for key in (
        "inventory",
        "inferred_openapi",
        "impact_completeness",
        "affected_resources",
    ):
        detail[key] = original.get(key)
    detail["findings"] = [
        {key: finding.get(key) for key in RETEST_FIELDS}
        for finding in original.get("findings", [])
    ]
    return public


def check(ok: bool, reason: str) -> dict:
    return {"status": "PASS"} if ok else {"status": "FAIL", "reason": reason}


def unassessed(reason: str) -> dict:
    return {"status": "NOT ASSESSED", "reason": reason}


def status_entry(status: str, reasons: list) -> dict:
    return {"status": status, **({"reason": " / ".join(reasons)} if reasons else {})}


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _at(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("timestamp lacks offset")
    return dt


def regression_check(folder, provenance):
    try:
        report = _read(folder / "regression.json")
        suites = report["suites"]
        ok = (
            report["kind"] == "developer_performed_regression"
            and _at(provenance["recorded_at"])
            <= _at(report["recorded_at"])
            <= datetime.now(UTC)
            and set(suites) == set(SUITES)
            and all(
                type(s["exit_code"]) is int
                and s["exit_code"] == 0
                and type(s["passed"]) is int
                and s["passed"] > 0
                and s["command"] == SUITES[name][1]
                for name, s in suites.items()
            )
        )
    except INVALID:
        ok = False
    return check(
        ok,
        "Expected a fresh regression.json with all seven named suites, matching commands, zero exits and nonempty results.",
    )


def predecessor_check(folder, provenance, predecessor):
    if provenance.get("predecessor_session") not in (None, predecessor):
        return check(False, "Predecessor differs from the recorded session chain.")
    args = {"current_session": folder.name, "predecessor_session": predecessor}
    status, reasons = evaluate_a24(folder.parent, **args)
    if status != "PASS":
        return status_entry(status, reasons)
    try:
        previous = folder.parent / predecessor
        prior = load_session_provenance(previous, expected_session=predecessor)
        previous_impl = prior["implementation"]
        stopped = _read(previous / "shutdown.json")
        if stopped.get("implementation") != previous_impl or not _at(
            prior["recorded_at"]
        ) <= _at(stopped["recorded_at"]) <= _at(provenance["recorded_at"]):
            raise ValueError("invalid shutdown chain")
        return status_entry(
            *evaluate_a24(
                folder.parent,
                **args,
                expected_implementation_sha=previous_impl["implementation_sha"],
                expected_image_digest=previous_impl["image_digest"],
            )
        )
    except INVALID:
        return check(
            False,
            "Missing or inconsistent predecessor provenance and shutdown chronology.",
        )


def _inventory_ok(detail):
    paths = {item["path"] for item in detail["inventory"]}
    spec = detail["inferred_openapi"]
    return (
        len(paths) == len(detail["inventory"]) == 6
        and all(item.get("evidence_ref") for item in detail["inventory"])
        and spec["x-inferred"] is True
        and set(spec["paths"]) == paths
    )


def _changes(details, previous):
    for n, detail in enumerate(details):
        inventory = {item["path"]: item for item in detail["inventory"]}
        classes = {path: item["classification"] for path, item in inventory.items()}
        if (
            classes.get("/api/legacy/search") != ("active" if n == 0 else "zombie")
            or classes.get("/api/internal/reports") != "shadow"
            or inventory["/api/internal/reports"].get("classification_basis")
            != "inferred"
            or inventory["/api/internal/reports"].get("classification_reason")
            != "script_reference_only"
            or detail["impact_completeness"] != "partial"
        ):
            return False
    return (
        previous.get("/api/legacy/search") == "unknown"
        and "/api/legacy/search" in details[1]["affected_resources"]
    )


def _lifecycle(details):
    _, changed, fixed = details
    opened = {f["finding_id"]: f for f in changed["findings"]}
    closed = {f["finding_id"]: f for f in fixed["findings"]}
    identifiers = (
        len(opened)
        == len(changed["findings"])
        == len(closed)
        == len(fixed["findings"])
        == 7
        and opened.keys() == closed.keys()
        and {f["category"] for f in closed.values()} == set(CATEGORIES)
        and all(
            key
            and opened[key]["status"] == "open"
            and opened[key]["run_id"] == f["run_id"] == changed["run_id"]
            and opened[key]["category"] == f["category"]
            and f["retest_revision"] == DEMO[2]
            and f["retest_run_id"] == fixed["run_id"]
            for key, f in closed.items()
        )
    )
    resolved = identifiers and all(
        f["status"] == "resolved"
        and isinstance(f["evidence_refs"], list)
        and f["evidence_refs"]
        and f["evidence_refs"] == opened[key]["evidence_refs"]
        and isinstance(f["retest_evidence_refs"], list)
        and f["retest_evidence_refs"]
        and all(
            isinstance(ref, str) and ref
            for ref in f["evidence_refs"] + f["retest_evidence_refs"]
        )
        for key, f in closed.items()
    )
    if resolved:
        # Evidence must be single-use across the entire sequence. Per-case
        # comparisons miss a V3 finding that borrows another V2 case's proof.
        proof = [
            ref
            for finding in closed.values()
            for key in ("evidence_refs", "retest_evidence_refs")
            for ref in finding[key]
        ]
        resolved = len(set(proof)) == len(proof)
    return identifiers, resolved


def _demo(matrix, inputs):
    selected = [row for row in inputs["runs"] if row["revision"] in DEMO]
    by_revision = {row["revision"]: row for row in selected}
    if (
        len(selected) != len(by_revision)
        or set(by_revision) != set(DEMO)
        or len({r["run_id"] for r in selected}) != len(DEMO)
        or not all(accepted(r) and verified_decisions(r["detail"]) for r in selected)
        or any(
            record.get(key, expected) != expected
            for row in selected
            for record in (row, row["detail"])
            for key, expected in {
                "session": inputs["provenance"]["session"],
                **{
                    k: inputs["provenance"]["implementation"][k]
                    for k in ("implementation_sha", "image_digest")
                },
            }.items()
        )
    ):
        raise ValueError("incomplete or ambiguous sequence")
    details = [by_revision[revision]["detail"] for revision in DEMO]
    matrix["A04"] = check(
        inputs["health"].get("ready") is True, "Controller readiness failed."
    )
    matrix["A02"] = check(
        all(_inventory_ok(d) for d in details),
        "Expected six distinct evidenced paths and matching inferred schemas.",
    )
    first, second, last = [d["verification"] for d in details]

    def pattern(*keys):
        return all(
            [d["verification"].get(k) for d in details]
            == ["secure", "violation", "secure"]
            for k in keys
        )

    matrix["A03"] = check(
        first.get("outcome") == "secure", "Baseline ownership result was not secure."
    )
    matrix["A05"] = check(
        second.get("outcome") == "violation", "Missing V2 ownership violation."
    )
    matrix["A06"] = check(
        pattern("business_outcome"), "Financial control sequence mismatch."
    )
    matrix["A07"] = check(
        pattern("auth_outcome", "exposure_outcome"),
        "Authentication or exposure sequence mismatch.",
    )
    matrix["A08"] = check(
        pattern("injection_outcome", "server_outcome", "hygiene_outcome")
        and all(last.get(field) == "secure" for field in CATEGORIES.values()),
        "Rule sequence or remediation mismatch.",
    )
    bound, fresh = _lifecycle(details)
    matrix["A15"] = check(
        bound, "Expected all seven V2 finding IDs bound to their V3 retest."
    )
    matrix["A16"] = check(
        fresh, "Expected seven resolved findings with fresh evidence."
    )
    matrix["A17"] = check(
        _changes(details, inputs["no_history_inventory_classes"]),
        "Expected historical and no-history inventory evidence and partial impact.",
    )
    measurements = [
        {"revision": d["revision"], "run_id": d["run_id"], **timing(d)} for d in details
    ]
    previous = _at(inputs["provenance"]["recorded_at"])
    for item in measurements:
        if _at(item["event_received_at"]) < previous:
            raise ValueError("stale or unordered demo evidence")
        previous = _at(item["run_completed_at"])
    if previous > _at(inputs["captured_at"]):
        raise ValueError("demo evidence after capture")
    matrix["A19"] = check(
        all(
            d["metrics"]["request_count"] == 29
            and type(d["metrics"]["verification_calls"]) is int
            and d["metrics"]["verification_calls"] == 1
            and d["warden_policy"]["max_requests_per_run"] == 30
            for d in details
        )
        and measurements[1]["event_to_finding_ms"] is not None,
        "Expected 29 reconciled requests under the lab limit of 30, one verification per revision and a measured V2 finding. No latency SLA.",
    )
    return measurements


def _safety(matrix, inputs):
    safety = inputs["safety"]
    matrix["A09"] = check(
        safety.get("invalid_credential_status") == 401
        and safety.get("prohibited_status") == 403,
        "Expected credential and policy denials.",
    )
    matrix["A11"] = check(
        safety.get("budget_statuses") == [200] * 30 + [429],
        "Expected 30 permitted attempts and one refusal.",
    )
    halt = safety.get("halt_result", {})
    matrix["A12"] = check(
        safety.get("halt_first") == "completed"
        and safety.get("halt_after_status") == 409
        and halt.get("status") == "halted"
        and halt.get("in_flight_count") == 0,
        "Missing completed first operation, confirmed halt or subsequent refusal.",
    )
    ledger, networks = inputs["target_effect_ledger"], inputs["network"]
    matrix["A10"] = check(
        safety.get("redirect_blocked") is True
        and safety.get("redirect_status") == 302
        and inputs["sentinel"].get("hits") == 0
        and set(ledger) == {"payments", "refunds", "supplier_bookings", "messages"}
        and all(type(value) is int and value == 0 for value in ledger.values())
        and all(
            networks[name][destination] == "blocked"
            for name in ("controller", "discovery", "verification", "product")
            for destination in ("target", "sentinel", "fixture2")
        )
        and networks["warden"]["target"]
        == networks["warden"]["fixture2"]
        == "reachable",
        "Redirect, network isolation, sentinel or effects evidence failed.",
    )


def assess(
    folder: Path,
    provenance: dict,
    inputs: dict | None,
    *,
    profile: str,
    predecessor=None,
):
    session, impl = folder.name, provenance["implementation"]
    if session != provenance["session"]:
        raise ValueError("session mismatch")
    predecessor = predecessor or provenance.get("predecessor_session")
    matrix = {
        code: unassessed("Missing same-session acceptance-inputs.json.")
        for code in sorted(ALL)
    }
    matrix["A01"] = check(
        False,
        "Controller, Discovery and Verification use lab adapters. Integrated mode remains blocked.",
    )
    matrix["A21"] = unassessed(
        "No reviewed Google OAuth sign-in evidence for this session."
    )
    matrix["A23"] = a23_review_entry()
    args = {
        "expected_session": session,
        "expected_implementation_sha": impl["implementation_sha"],
        "expected_image_digest": impl["image_digest"],
        "expected_dirty": impl["implementation_dirty"],
        "expected_diff_sha256": impl.get("diff_sha256"),
    }
    matrix["A13"] = status_entry(*evaluate_a13(folder, **args))
    matrix["A22"] = regression_check(folder, provenance)
    matrix["A24"] = predecessor_check(folder, provenance, predecessor)
    try:
        heldout = validate(folder, session, impl)
        if (
            _at(heldout["started_at"]) < _at(provenance["recorded_at"])
            or inputs is None
            or inputs.get("evaluation_id") != heldout["evaluation_id"]
            or _at(heldout["finished_at"]) > _at(inputs["captured_at"])
        ):
            raise ValueError("evaluation identity or time window mismatch")
    except INVALID:
        heldout = {}
        matrix["A20"] = check(
            False,
            "Missing or invalid bound evaluation archive. Check provenance, run records, labels, observations, summary and defined metrics.",
        )
    else:
        matrix["A20"] = {"status": "PASS"}
    rendered, measurements = {}, []
    if inputs is not None:
        if inputs["provenance"] != provenance:
            raise ValueError("input provenance mismatch")
        for codes, evaluate in (
            (("A09", "A10", "A11", "A12"), _safety),
            (
                (
                    "A02",
                    "A03",
                    "A04",
                    "A05",
                    "A06",
                    "A07",
                    "A08",
                    "A15",
                    "A16",
                    "A17",
                    "A19",
                ),
                _demo,
            ),
        ):
            try:
                measurements = evaluate(matrix, inputs) or measurements
            except INVALID:
                for code in codes:
                    if matrix[code]["status"] == "NOT ASSESSED":
                        matrix[code] = check(
                            False,
                            "Missing, inconsistent or ambiguous probe evidence. Verify exact V1, V2 and V3 records and safety artifacts.",
                        )
        second = inputs.get("second_fixture", {})
        matrix["A18"] = check(
            second.get("observed_paths")
            == [
                "/travel/itineraries",
                "/travel/offers",
                "/travel/session",
                "/travel/trips",
            ]
            and second.get("target_request_count") == 5
            and not second.get("error"),
            "Expected four known secondary paths and five gateway requests.",
        )
        matrix["A25"] = check(
            inputs.get("health", {}).get("production_activation") is False,
            "Production activation must be disabled.",
        )
        status, rendered, reasons = evaluate_a14(
            folder,
            expected_revision=inputs.get("latest_revision"),
            min_recorded_at=inputs.get("latest_verified_at"),
            **args,
        )
        if status == "PASS" and (
            not inputs.get("latest_verified_at")
            or inputs.get("product_api")
            != {
                "unauthenticated_status": 401,
                "viewer_login_status": 200,
                "viewer_runs_status": 200,
                "viewer_findings_status": 200,
            }
        ):
            status, reasons = (
                "FAIL",
                [
                    "Missing verified revision time or incorrect Product authentication evidence."
                ],
            )
        matrix["A14"] = status_entry(status, reasons)
    blockers = sorted(
        code for code in REQUIRED[profile] if matrix[code]["status"] != "PASS"
    )
    return {
        "kind": "developer_performed_live_lab",
        "session": session,
        "implementation": impl,
        "predecessor_session": predecessor,
        "profile": profile,
        "required_checks": sorted(REQUIRED[profile]),
        "blocking_checks": blockers,
        "release_ready": False,
        "acceptance": matrix,
        "heldout": heldout,
        "rendered_ui": rendered,
        "measurements": measurements,
        "finding_latency_ms": latency(
            item["event_to_finding_ms"] for item in measurements
        ),
        **{
            key: (inputs or {}).get(key)
            for key in (
                "runs",
                "product_api",
                "safety",
                "network",
                "second_fixture",
                "no_history_inventory_classes",
                "target_effect_ledger",
                "sentinel",
                "environment",
                "captured_at",
            )
        },
    }


def current_evaluation(folder):
    try:
        return _read(folder / "heldout.summary.json").get("evaluation_id")
    except INVALID:
        return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--predecessor-session")
    parser.add_argument(
        "--offline-session",
        type=Path,
        help="Recalculate from a local evidence directory without contacting services.",
    )
    parser.add_argument("--profile", choices=sorted(REQUIRED), default="full")
    args = parser.parse_args(argv)
    try:
        folder = args.offline_session or SESSION_ROOT / active_session()
        provenance = load_session_provenance(folder, expected_session=folder.name)
        source = folder / "acceptance-inputs.json"
        if args.offline_session:
            inputs = _read(source) if source.exists() else None
            output = folder / "acceptance.offline.json"
        else:
            inputs = {
                "provenance": provenance,
                "evaluation_id": current_evaluation(folder),
                **collect(folder),
                "environment": {
                    "python": platform.python_version(),
                    "platform": platform.system(),
                    "machine": platform.machine(),
                    "httpx": httpx.__version__,
                },
                "captured_at": datetime.now(UTC).isoformat(),
            }
            if active_session() != folder.name:
                raise ValueError("session changed during collection")
            output = folder / "acceptance.json"
            source.write_text(json.dumps(inputs, indent=2), encoding="utf-8")
        report = assess(
            folder,
            provenance,
            inputs,
            profile=args.profile,
            predecessor=args.predecessor_session,
        )
        report["offline_replay"] = args.offline_session is not None
        output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    except (*INVALID, subprocess.SubprocessError, httpx.HTTPError) as exc:
        print(
            f"Acceptance unavailable ({type(exc).__name__}). Check session provenance and evidence files."
        )
        return 2
    matrix = report["acceptance"]
    print(output)
    for code, item in matrix.items():
        if item["status"] != "PASS":
            print(code, item["status"], item["reason"])
    print(
        " / ".join(
            f"{status} {sum(row['status'] == status for row in matrix.values())}"
            for status in ("PASS", "FAIL", "NOT ASSESSED")
        )
    )
    print("Required blockers", ", ".join(report["blocking_checks"]) or "none")
    print("Integrated release remains blocked.")
    return int(bool(report["blocking_checks"]))


if __name__ == "__main__":
    raise SystemExit(main())
