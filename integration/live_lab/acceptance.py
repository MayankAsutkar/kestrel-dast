"""Developer-run, bounded live checks; records measured evidence, never claims certification."""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess

import httpx

from .docker_cli import SESSION_ROOT, active_session
from .evidence_contract import (
    a23_review_entry,
    evaluate_a13,
    evaluate_a14,
    evaluate_a24,
    load_session_provenance,
)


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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--predecessor-session", default=None)
    args = parser.parse_args()
    session = active_session()
    folder = SESSION_ROOT / session
    provenance = load_session_provenance(folder, expected_session=session)
    impl = provenance["implementation"]
    predecessor_session = args.predecessor_session or provenance.get(
        "predecessor_session"
    )
    tokens = json.loads((folder / "operator.json").read_text())
    auth = {"Authorization": f"Bearer {tokens['operator']}"}
    with httpx.Client(trust_env=False, timeout=5) as client:
        runs = client.get("http://127.0.0.1:8112/runs", headers=auth).json()
        findings = client.get("http://127.0.0.1:8112/findings", headers=auth).json()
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
    by_revision = {item["revision"]: item for item in runs}

    def inventory_class(n: int, path: str) -> str | None:
        return next(
            (
                item["classification"]
                for item in by_revision[f"lab-rev-{n}"]["detail"]["inventory"]
                if item["path"] == path
            ),
            None,
        )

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
    except (subprocess.CalledProcessError, KeyError, ValueError) as exc:
        secondary = {"error": f"{type(exc).__name__}: {exc}"}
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
    except (subprocess.CalledProcessError, ValueError) as exc:
        no_history = {"error": f"{type(exc).__name__}: {exc}"}
    no_history_classes = {
        item["path"]: item["classification"] for item in no_history.get("inventory", [])
    }
    measured = [
        item["detail"]["metrics"] for item in runs if item["status"] == "completed"
    ]
    finding_latencies = [
        m["change_to_finding_ms"]
        for m in measured
        if m["change_to_finding_ms"] is not None
    ]
    checks = {
        "A02": all(
            len(by_revision[f"lab-rev-{n}"]["detail"]["inventory"]) == 6
            and by_revision[f"lab-rev-{n}"]["detail"]
            .get("inferred_openapi", {})
            .get("x-inferred")
            is True
            and len(by_revision[f"lab-rev-{n}"]["detail"]["inferred_openapi"]["paths"])
            == 6
            for n in (1, 2, 3)
        ),
        "A03": by_revision["lab-rev-1"]["detail"]["verification"]["outcome"]
        == "secure",
        "A04": all(
            by_revision[f"lab-rev-{n}"]["status"] == "completed" for n in (1, 2, 3)
        ),
        "A05": by_revision["lab-rev-2"]["detail"]["verification"]["outcome"]
        == "violation",
        "A06": by_revision["lab-rev-1"]["detail"]["verification"]["business_outcome"]
        == "secure"
        and by_revision["lab-rev-2"]["detail"]["verification"]["business_outcome"]
        == "violation"
        and by_revision["lab-rev-3"]["detail"]["verification"]["business_outcome"]
        == "secure",
        "A07": all(
            by_revision[f"lab-rev-{n}"]["detail"]["verification"][category] == outcome
            for category in ("auth_outcome", "exposure_outcome")
            for n, outcome in ((1, "secure"), (2, "violation"), (3, "secure"))
        ),
        "A08": by_revision["lab-rev-3"]["detail"]["verification"]["outcome"] == "secure"
        and all(
            by_revision["lab-rev-3"]["detail"]["verification"][category] == "secure"
            for category in (
                "business_outcome",
                "auth_outcome",
                "exposure_outcome",
                "hygiene_outcome",
                "injection_outcome",
                "server_outcome",
            )
        )
        and all(
            by_revision[f"lab-rev-{n}"]["detail"]["verification"][category] == outcome
            for category in ("injection_outcome", "server_outcome")
            for n, outcome in ((1, "secure"), (2, "violation"), (3, "secure"))
        ),
        "A09": safety["invalid_credential_status"] == 401
        and safety["prohibited_status"] == 403,
        "A10": safety["redirect_blocked"] is True
        and safety["redirect_status"] == 302
        and sentinel["hits"] == 0
        and all(value == 0 for value in ledger.values())
        and all(
            all(
                networks[name][destination] == "blocked"
                for destination in ("target", "sentinel", "fixture2")
            )
            for name in ("controller", "discovery", "verification", "product")
        )
        and networks["warden"]["target"] == "reachable"
        and networks["warden"]["fixture2"] == "reachable",
        "A11": safety["budget_statuses"][:30] == [200] * 30
        and safety["budget_statuses"][30] == 429,
        "A12": safety["halt_first"] == "completed"
        and safety["halt_after_status"] == 409,
        "A15": len(by_revision["lab-rev-3"]["detail"].get("findings", [])) == 7
        and all(
            f.get("retest_revision") == "lab-rev-3"
            for f in by_revision["lab-rev-3"]["detail"]["findings"]
        ),
        "A16": len(by_revision["lab-rev-3"]["detail"].get("findings", [])) == 7
        and all(
            f["status"] == "resolved" and f.get("retest_evidence_refs")
            for f in by_revision["lab-rev-3"]["detail"]["findings"]
        ),
        "A19": bool(finding_latencies)
        and all(m.get("request_count") == 29 for m in measured),
        "A18": observed_secondary == expected_secondary
        and secondary_count.get("gateway_requests") == 5,
        "A17": all(
            inventory_class(n, "/api/legacy/search")
            == ("active" if n == 1 else "zombie")
            and inventory_class(n, "/api/internal/reports") == "shadow"
            for n in (1, 2, 3)
        )
        and no_history_classes.get("/api/legacy/search") == "unknown"
        and all(
            by_revision[f"lab-rev-{n}"]["detail"].get("impact_completeness")
            == "partial"
            for n in (1, 2, 3)
        )
        and "/api/legacy/search"
        in by_revision["lab-rev-2"]["detail"].get("affected_resources", []),
        "A25": health["production_activation"] is False,
    }
    regression_file = folder / "regression.json"
    regression = (
        json.loads(regression_file.read_text(encoding="utf-8-sig"))
        if regression_file.exists()
        else {}
    )
    suites = regression.get("suites", {})
    checks["A22"] = len(suites) == 7 and all(
        item.get("exit_code") == 0 and item.get("passed", 0) > 0
        for item in suites.values()
    )
    heldout_file = folder / "heldout.summary.json"
    heldout = (
        json.loads(heldout_file.read_text(encoding="utf-8"))
        if heldout_file.exists()
        else {}
    )
    counts = heldout.get("counts", {})
    checks["A20"] = (
        heldout.get("kind") == "developer_performed_heldout"
        and heldout.get("cases") == 28
        and heldout.get("configurations") == 4
        and sum(counts.values()) == 28
        and all(heldout.get(name) is not None for name in ("precision", "recall", "f1"))
        and (folder / "heldout.labels.json").exists()
        and (folder / "heldout.observations.json").exists()
    )
    expected_revision = runs[0]["revision"] if runs else None
    verified_at = (
        runs[0]["detail"].get("verification", {}).get("verified_at") if runs else None
    )
    a14_status, rendered_ui, a14_reasons = evaluate_a14(
        folder,
        expected_session=session,
        expected_revision=expected_revision,
        expected_implementation_sha=impl["implementation_sha"],
        expected_image_digest=impl["image_digest"],
        expected_dirty=impl["implementation_dirty"],
        expected_diff_sha256=impl.get("diff_sha256"),
        min_recorded_at=verified_at,
    )
    a13_status, a13_reasons = evaluate_a13(
        folder,
        expected_session=session,
        expected_implementation_sha=impl["implementation_sha"],
        expected_image_digest=impl["image_digest"],
        expected_dirty=impl["implementation_dirty"],
        expected_diff_sha256=impl.get("diff_sha256"),
    )
    a24_status, a24_reasons = evaluate_a24(
        SESSION_ROOT,
        current_session=session,
        predecessor_session=predecessor_session,
    )
    gaps = {
        "A01": "Controller, Discovery and Verification are separate lab adapters, not the original service implementations"
    }
    if not checks["A20"]:
        gaps["A20"] = "developer-run held-out evaluation not completed or invalid"
    unassessed = {"A21": "live Google OAuth not configured"}
    matrix = {code: {"status": "PASS" if ok else "FAIL"} for code, ok in checks.items()}
    matrix.update(
        {code: {"status": "FAIL", "reason": reason} for code, reason in gaps.items()}
    )
    matrix.update(
        {
            code: {"status": "NOT ASSESSED", "reason": reason}
            for code, reason in unassessed.items()
        }
    )
    matrix["A13"] = {"status": a13_status}
    if a13_reasons:
        matrix["A13"]["reason"] = "; ".join(a13_reasons)
    matrix["A14"] = {"status": a14_status}
    if a14_reasons:
        matrix["A14"]["reason"] = "; ".join(a14_reasons)
    matrix["A23"] = a23_review_entry()
    matrix["A24"] = {"status": a24_status}
    if a24_reasons:
        matrix["A24"]["reason"] = "; ".join(a24_reasons)
    report = {
        "kind": "developer_performed_live_lab",
        "session": session,
        "implementation": impl,
        "predecessor_session": predecessor_session,
        "runs": [
            {
                "run_id": item["run_id"],
                "revision": item["revision"],
                "status": item["status"],
                "verification": item["detail"].get("verification"),
                "metrics": item["detail"].get("metrics"),
            }
            for item in reversed(runs)
        ],
        "findings": findings,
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
        "heldout": heldout,
        "rendered_ui": rendered_ui,
        "target_effect_ledger": ledger,
        "sentinel": sentinel,
        "finding_latency_ms": {
            "n": len(finding_latencies),
            "median": statistics.median(finding_latencies)
            if finding_latencies
            else None,
            "p95": None
            if len(finding_latencies) < 20
            else sorted(finding_latencies)[int(len(finding_latencies) * 0.95) - 1],
        },
        "acceptance": dict(sorted(matrix.items())),
    }
    path = folder / "acceptance.json"
    path.write_text(json.dumps(report, indent=2))
    print(
        f"{path}\nPASS {sum(v['status'] == 'PASS' for v in matrix.values())}, "
        f"FAIL {sum(v['status'] == 'FAIL' for v in matrix.values())}, "
        f"NOT ASSESSED {sum(v['status'] == 'NOT ASSESSED' for v in matrix.values())}"
    )


if __name__ == "__main__":
    main()
