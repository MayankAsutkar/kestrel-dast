"""Executable standalone example: drive a running product server end to end.

Prerequisites (two terminals, see README):
  1. fixture controller on 127.0.0.1:8195 with KESTREL_FIXTURE_TOKENS set
  2. product server on 127.0.0.1:8105 (KESTREL_MODE=standalone)

Usage:
  KESTREL_DEMO_TOKEN=<token you configured> python scripts/demo_flow.py [--reuse-target] [--out-dir DIR]

Uses only the product's public HTTP API, exactly like the browser UI. Prints
what happened; it never invents a value. The token is read from the
environment and never printed.
"""

from __future__ import annotations

import argparse
import math
import os
import re
import sys
import time
import uuid
from contextlib import ExitStack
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


class DemoError(Exception):
    """The fixture did not produce a usable demonstration result."""


def checked(response: httpx.Response) -> httpx.Response:
    if response.status_code != 200:
        raise DemoError(f"{response.request.url.path} returned HTTP {response.status_code}")
    return response


def wait_for_run(c, run_id, timeout, post):
    deadline = time.monotonic() + timeout
    approved = False
    last = "no status received"

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise DemoError(f"Timed out waiting for {run_id} ({last})")
        return min(seconds, 15.0)

    path = f"/api/v1/runs/{run_id}"
    while True:
        run = checked(c.get(path, timeout=remaining())).json()["data"]
        last = run["status"]
        remaining()  # A late response must not authorize an approval or export.
        if (run["run_id"], run["target_ref"], run["revision"]) != (
            run_id,
            TARGET["target_ref"],
            TARGET["revision"],
        ):
            raise DemoError(f"Run identity mismatch for {run_id}")
        if last == "completed" and run["stage"] == "REPORT":
            return run
        if last not in {"pending", "running", "awaiting_approval"}:
            raise DemoError(f"Run {run_id} did not complete at REPORT: {last} (stage {run['stage']})")
        if last == "awaiting_approval" and not approved:
            items = checked(c.get(f"{path}/approvals", timeout=remaining())).json()["data"]["items"]
            if (
                len(items) != 1
                or items[0]["target_ref"] != run["target_ref"]
                or items[0]["status"] != "pending"
            ):
                raise DemoError(f"Expected one pending approval for {run_id}")
            ap = items[0]
            print(f"approval pending : digest {ap['plan_digest'][:16]}… (approving exact digest)")
            post(
                f"/api/v1/approvals/{ap['approval_id']}/decision",
                {"decision": "approve", "plan_digest": ap["plan_digest"], "reason_code": "demo_reviewed"},
                timeout=remaining(),
            )
            approved = True
        time.sleep(min(0.5, remaining()))


def validate_exports(report, report_md, run, origin):
    data = report.json()
    if (
        report.headers.get("content-type", "").partition(";")[0] != "application/json"
        or data["report_schema"] != "kestrel.product.report"
        or data["product"]["data_origin"] != origin
        or data["run"] != {"status": "available", "data": run}
    ):
        raise DemoError(f"JSON report does not match completed run {run['run_id']}")

    # Only check the Run section. The same ID can appear in unrelated event or finding text.
    lines = report_md.text.splitlines()
    section = lines.index("## Run") + 1 if lines.count("## Run") == 1 else None
    if (
        report_md.headers.get("content-type", "").partition(";")[0] != "text/markdown"
        or not lines
        or lines[0] != f"# Kestrel run report — {origin}"
        or section is None
        or lines[section : section + 2]
        != [
            f"- Run: {run['run_id']} — target {run['target_ref']} @ {run['revision']}",
            "- Status: completed (stage REPORT)",
        ]
    ):
        raise DemoError(f"Markdown report does not match completed run {run['run_id']}")
    return data


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", default="http://127.0.0.1:8105")
    parser.add_argument("--out-dir", default=None, help="write the validated JSON and Markdown reports here")
    parser.add_argument(
        "--reuse-target",
        action="store_true",
        help="use the existing lab-1 registration at r1 without changing it",
    )
    parser.add_argument("--timeout", type=float, default=60.0, help="max seconds to wait for the run")
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and greater than zero")
    token = os.environ.get("KESTREL_DEMO_TOKEN")
    if not token:
        print("Set KESTREL_DEMO_TOKEN to a token configured on the controller.", file=sys.stderr)
        return 2

    try:
        run_demo(args, token)
    except DemoError as exc:
        print(f"Demo failed: {exc}", file=sys.stderr)
        return 1
    except httpx.TimeoutException:
        print("Demo failed: HTTP request timed out", file=sys.stderr)
        return 1
    except (httpx.HTTPError, OSError, KeyError, TypeError, ValueError) as exc:
        print(f"Demo failed: request, response or file error ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 0


def run_demo(args, token):
    with httpx.Client(base_url=args.product, timeout=15, trust_env=False) as c, ExitStack() as cleanup:
        meta = checked(c.get("/api/meta")).json()["data"]
        print(f"data origin      : {meta['data_origin']}")
        print(
            f"controller       : reachable={meta['controller']['reachable']} "
            f"compatible={meta['controller']['compatible']} reason={meta['controller']['reason']}"
        )
        controller = meta["controller"]
        if (
            not controller["compatible"]
            or not controller["ready"]
            or controller["health"]["mode"] != "standalone_fixture"
        ):
            raise DemoError("This example requires a ready standalone fixture controller")
        csrf = checked(c.post("/api/session", json={"token": token})).json()["data"]["csrf"]
        origin = {"Origin": args.product}
        cleanup.callback(c.delete, "/api/session", headers={"X-Kestrel-CSRF": csrf, **origin})

        def post(path, data, *, timeout=15):
            res = c.post(
                path,
                json={"data": data},
                headers={"X-Kestrel-CSRF": csrf, "Idempotency-Key": str(uuid.uuid4()), **origin},
                timeout=timeout,
            )
            return checked(res).json()["data"]

        if args.reuse_target:
            print(f"using target     : {TARGET['target_ref']} @ {TARGET['revision']} (existing registration)")
        else:
            post("/api/v1/targets", TARGET)
        run = post(
            "/api/v1/runs",
            {
                "target_ref": TARGET["target_ref"],
                "revision": TARGET["revision"],
                "limits_ref": "fixture-model-limits",
            },
        )
        run_id = run["run_id"]
        if not re.fullmatch(r"fx-run-[0-9]+", run_id):
            raise DemoError("Invalid fixture run ID")
        print(f"run started      : {run_id} (explicit authenticated POST)")

        status = wait_for_run(c, run_id, args.timeout, post)
        print(f"run status       : {status['status']} (stage {status['stage']})")

        events = checked(c.get(f"/api/v1/runs/{run_id}/events")).json()["data"]["items"]
        print(f"events           : {len(events)} ordered, sources={sorted({e['source'] for e in events})}")
        findings = checked(c.get(f"/api/v1/runs/{run_id}/findings")).json()["data"]
        print(
            f"findings page 1  : {[f['status'] for f in findings['items']]} "
            f"next_cursor={findings['next_cursor']}"
        )
        usage = checked(c.get(f"/api/v1/runs/{run_id}/usage")).json()["data"]
        print(
            f"usage            : actual={usage['actual_minor']} reserved={usage['reserved_minor']} "
            f"uncertain={usage['uncertain_minor']} {usage['currency']} [{usage['measurement_source']}]"
        )
        audit = checked(c.get(f"/api/v1/runs/{run_id}/audit")).json()["data"]
        v = audit["verification"]
        print(
            f"audit            : {len(audit['items'])} records, integrity={v['integrity']}, "
            f"completeness={v['completeness']}"
        )
        report = checked(c.get(f"/api/v1/runs/{run_id}/report.json"))
        report_md = checked(c.get(f"/api/v1/runs/{run_id}/report.md"))
        data = validate_exports(report, report_md, status, meta["data_origin"])
        print(
            f"report export    : json {report.status_code} ({len(report.content)} bytes), "
            f"md {report_md.status_code} ({len(report_md.content)} bytes), "
            f"redactions_applied={data['redactions_applied']}"
        )
        if args.out_dir:
            out = Path(args.out_dir)
            out.mkdir(parents=True, exist_ok=True)
            (out / f"report-{run_id}.json").write_bytes(report.content)
            (out / f"report-{run_id}.md").write_bytes(report_md.content)
            print(f"written to       : {out}")


if __name__ == "__main__":
    sys.exit(main())
