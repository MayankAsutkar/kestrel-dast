"""Executable standalone example: drive a running product server end to end.

Prerequisites (two terminals, see README):
  1. fixture controller on 127.0.0.1:8195 with KESTREL_FIXTURE_TOKENS set
  2. product server on 127.0.0.1:8105 (KESTREL_MODE=standalone)

Usage:
  KESTREL_DEMO_TOKEN=<token you configured> python scripts/demo_flow.py [--out-dir DIR]

Uses only the product's public HTTP API, exactly like the browser UI. Prints
what happened; it never invents a value. The token is read from the
environment and never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx

TARGET = {
    "target_ref": "lab-1",
    "policy_ref": "fixture-policy",
    "revision": "r1",
    "identity_refs": ["fixture-identity"],
    "expires_at": "2099-01-01T00:00:00Z",
    "environment": "synthetic_lab",
    "authorized": True,
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", default="http://127.0.0.1:8105")
    parser.add_argument("--out-dir", default=None, help="write report.json/report.md here")
    parser.add_argument("--timeout", type=float, default=60.0, help="max seconds to wait for the run")
    args = parser.parse_args()
    token = os.environ.get("KESTREL_DEMO_TOKEN")
    if not token:
        print("Set KESTREL_DEMO_TOKEN to a token configured on the controller.", file=sys.stderr)
        return 2

    with httpx.Client(base_url=args.product, timeout=15, trust_env=False) as c:
        meta = c.get("/api/meta").json()["data"]
        print(f"data origin      : {meta['data_origin']}")
        print(
            f"controller       : reachable={meta['controller']['reachable']} "
            f"compatible={meta['controller']['compatible']} reason={meta['controller']['reason']}"
        )
        if not meta["controller"]["compatible"]:
            print("Controller not usable; stopping (no fixture substitution).")
            return 1
        csrf = c.post("/api/session", json={"token": token}).json()["data"]["csrf"]
        origin = {"Origin": args.product}

        def post(path, data):
            res = c.post(
                path,
                json={"data": data},
                headers={"X-Kestrel-CSRF": csrf, "Idempotency-Key": str(uuid.uuid4()), **origin},
            )
            body = res.json()
            if res.status_code >= 400:
                raise SystemExit(
                    f"{path} -> {res.status_code} {body['error']['code']}: {body['error']['message']}"
                )
            return body["data"]

        post("/api/v1/targets", TARGET)
        run = post(
            "/api/v1/runs", {"target_ref": "lab-1", "revision": "r1", "limits_ref": "fixture-model-limits"}
        )
        run_id = run["run_id"]
        print(f"run started      : {run_id} (explicit authenticated POST)")

        deadline = time.monotonic() + args.timeout
        approved = False
        status = None
        while time.monotonic() < deadline:
            status = c.get(f"/api/v1/runs/{run_id}").json()["data"]
            if status["status"] == "awaiting_approval" and not approved:
                ap = c.get(f"/api/v1/runs/{run_id}/approvals").json()["data"]["items"][0]
                print(f"approval pending : digest {ap['plan_digest'][:16]}… (approving exact digest)")
                post(
                    f"/api/v1/approvals/{ap['approval_id']}/decision",
                    {"decision": "approve", "plan_digest": ap["plan_digest"], "reason_code": "demo_reviewed"},
                )
                approved = True
            elif status["status"] in {"completed", "halted", "denied", "failed", "uncertain"}:
                break
            time.sleep(0.5)
        print(f"run status       : {status['status']} (stage {status['stage']})")

        events = c.get(f"/api/v1/runs/{run_id}/events").json()["data"]["items"]
        print(f"events           : {len(events)} ordered, sources={sorted({e['source'] for e in events})}")
        findings = c.get(f"/api/v1/runs/{run_id}/findings").json()["data"]
        print(
            f"findings page 1  : {[f['status'] for f in findings['items']]} "
            f"next_cursor={findings['next_cursor']}"
        )
        usage = c.get(f"/api/v1/runs/{run_id}/usage").json()["data"]
        print(
            f"usage            : actual={usage['actual_minor']} reserved={usage['reserved_minor']} "
            f"uncertain={usage['uncertain_minor']} {usage['currency']} [{usage['measurement_source']}]"
        )
        audit = c.get(f"/api/v1/runs/{run_id}/audit").json()["data"]
        v = audit["verification"]
        print(
            f"audit            : {len(audit['items'])} records, integrity={v['integrity']}, "
            f"completeness={v['completeness']}"
        )
        report = c.get(f"/api/v1/runs/{run_id}/report.json")
        report_md = c.get(f"/api/v1/runs/{run_id}/report.md")
        print(
            f"report export    : json {report.status_code} ({len(report.content)} bytes), "
            f"md {report_md.status_code} ({len(report_md.content)} bytes), "
            f"redactions_applied={report.json()['redactions_applied']}"
        )
        if args.out_dir:
            out = Path(args.out_dir)
            out.mkdir(parents=True, exist_ok=True)
            (out / f"report-{run_id}.json").write_text(json.dumps(report.json(), indent=2), encoding="utf-8")
            (out / f"report-{run_id}.md").write_text(report_md.text, encoding="utf-8")
            print(f"written to       : {out}")
        c.delete("/api/session", headers={"X-Kestrel-CSRF": csrf, **origin})
    return 0


if __name__ == "__main__":
    sys.exit(main())
