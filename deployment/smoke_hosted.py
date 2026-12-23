"""Check a specific Kestrel synthetic deployment on Render using only Python.

The default is read-only. To consume a fresh demo lab, pass --lab and supply
KESTREL_DEMO_TOKEN privately in the process environment. Never pass a token
on the command line. No report, cookie or credential is written to disk.
"""

import argparse
import json
import os
import re
import secrets
import sys
import time
from datetime import UTC, datetime, timedelta
from http.client import HTTPException, HTTPSConnection
from http.cookies import CookieError, SimpleCookie

LABEL = "STANDALONE FIXTURE — NOT LIVE"
SESSION = "/api/session"
API = "/api/v1"


class CheckError(Exception):
    """Only constant messages and validated fixture paths may be printed."""


def require(condition, message):
    if not condition:
        raise CheckError(message)


class Demo:
    def __init__(self, origin, revision):
        require(
            re.fullmatch(
                r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.onrender\.com", origin
            ),
            "Use the exact HTTPS Render origin without a slash, path or port.",
        )
        require(
            re.fullmatch(r"[0-9a-f]{40}", revision),
            "Supply the full lowercase Git commit SHA.",
        )
        self.origin = origin
        self.revision = revision
        self.cookie = None
        self.csrf = None

    def request(self, path, method="GET", payload=None):
        if method == "POST":
            self.check_deployment()
        headers = {"Origin": self.origin, "Cache-Control": "no-cache"}
        if self.cookie:
            headers["Cookie"] = "kestrel_session=" + self.cookie.value
        if method != "GET" and self.csrf:
            headers["X-Kestrel-CSRF"] = self.csrf
            headers["Idempotency-Key"] = secrets.token_hex(16)
        if payload is not None:
            headers["Content-Type"] = "application/json"
        # HTTPSConnection verifies TLS, ignores ambient proxies and never follows redirects.
        timeout = 120 if path == "/readyz" and not self.cookie else 15
        conn = HTTPSConnection(self.origin.removeprefix("https://"), timeout=timeout)
        try:
            body = json.dumps(payload).encode() if payload is not None else None
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            if response.status == 409 and path == API + "/targets":
                raise CheckError("Lab already registered. Choose a fresh --lab.")
            require(
                response.status == 200,
                f"{method} {path} returned HTTP {response.status}.",
            )
            if method == "POST" and path == SESSION:
                for line in response.headers.get_all("Set-Cookie", []):
                    cookie = SimpleCookie(line).get("kestrel_session")
                    if cookie:
                        self.cookie = cookie
            raw = response.read(2_000_001)
            require(len(raw) <= 2_000_000, f"Oversized response at {path}.")
            markdown = path.endswith("/report.md")
            expected = "text/markdown" if markdown else "application/json"
            require(
                response.headers.get_content_type() == expected,
                f"Unexpected content at {path}.",
            )
            if markdown:
                return raw.decode("utf-8")
            result = json.loads(raw)
            return (
                result
                if path == "/readyz" or path.endswith("/report.json")
                else result["data"]
            )
        finally:
            conn.close()

    def check_deployment(self):
        require(self.request("/readyz")["ready"] is True, "Render demo is not ready.")
        meta = self.request("/api/meta")
        require(
            meta["product_revision"] == self.revision, "Unexpected deployment revision."
        )
        controller = meta["controller"]
        require(
            meta["synthetic_demo"] is True
            and meta["google_auth_enabled"] is False
            and meta["product_mode"] == "standalone"
            and meta["data_origin"] == LABEL
            and all(
                controller[key] is True for key in ("reachable", "compatible", "ready")
            )
            and controller["health"]["mode"] == "standalone_fixture"
            and controller["health"]["ready"] is True,
            "Expected a ready standalone synthetic demo.",
        )

    def post(self, path, data):
        return self.request(API + path, "POST", {"data": data})

    def exercise(self, lab):
        require(
            re.fullmatch(r"lab-[1-9]", lab), "Select one unused lab-1 through lab-9."
        )
        token = os.environ.get("KESTREL_DEMO_TOKEN", "")
        require(
            re.fullmatch(r"[A-Za-z0-9_-]{43,128}", token),
            "Set a valid KESTREL_DEMO_TOKEN privately.",
        )
        try:
            session = self.request(SESSION, "POST", {"token": token})
            self.csrf = session["csrf"]
            require(
                session["authenticated"] is True
                and self.csrf
                and self.cookie
                and self.cookie["secure"]
                and self.cookie["httponly"]
                and self.cookie["samesite"].lower() == "strict"
                and not self.cookie["domain"],
                "Expected a protected demo session.",
            )
            self.run_fixture(lab)
        finally:
            if self.cookie:
                if not self.csrf:
                    self.csrf = self.request(SESSION)["csrf"]
                self.request(SESSION, "DELETE")
                # Check the old cookie against server-side state before discarding it.
                require(
                    self.request(SESSION)["authenticated"] is False,
                    "Logout was not confirmed.",
                )
                self.cookie = self.csrf = None

    def run_fixture(self, lab):
        registered = self.post(
            "/targets",
            {
                "target_ref": lab,
                "revision": "r1",
                "environment": "synthetic_lab",
                "policy_ref": "fixture-policy",
                "identity_refs": ["fixture-identity"],
                "expires_at": (datetime.now(UTC) + timedelta(hours=1))
                .isoformat()
                .replace("+00:00", "Z"),
                "authorized": True,
            },
        )
        require(
            registered["target_ref"] == lab and registered["readiness"] == "registered",
            "Registration failed.",
        )
        first = self.post(
            "/runs", {"target_ref": lab, "revision": "r1", "limits_ref": "lab-limits"}
        )
        run_id = first["run_id"]
        run = self.wait_for_run(lab, run_id, "r1")
        inventory = self.request(f"{API}/runs/{run_id}/inventory")
        require(
            inventory["snapshot_ref"] == f"fx-snapshot-{run_id}"
            and inventory["target_ref"] == lab
            and inventory["revision"] == "r1"
            and inventory["endpoints"]
            and inventory["nodes"],
            "Missing or mismatched fixture inventory.",
        )
        report = self.check_reports(run)
        finding = f"fx-finding-{run_id}-1"
        require(
            any(
                item["finding_id"] == finding
                for item in report["findings"]["data"]["groups"]["confirmed"]
            ),
            "Missing confirmed synthetic finding.",
        )
        print("Synthetic r1 approval, inventory and both reports passed.")
        retest = self.post(
            f"/findings/{finding}/retest",
            {"revision": "r2", "limits_ref": "lab-limits"},
        )
        require(retest["run_id"] != run_id, "Expected a distinct retest run.")
        self.check_reports(self.wait_for_run(lab, retest["run_id"], "r2"), finding)

    def wait_for_run(self, lab, run_id, revision):
        require(re.fullmatch(r"fx-run-[0-9]+", run_id), "Unexpected fixture run ID.")
        path = f"{API}/runs/{run_id}"
        deadline = time.monotonic() + 90
        approved = False
        while time.monotonic() < deadline:
            run = self.request(path)
            require(
                run["run_id"] == run_id
                and run["target_ref"] == lab
                and run["revision"] == revision,
                "Run identity mismatch.",
            )
            if run["status"] == "completed":
                require(
                    run["stage"] == "REPORT" and (approved or revision == "r2"),
                    "Missing approval or report.",
                )
                return run
            if run["status"] == "awaiting_approval":
                require(
                    revision == "r1" and not approved, "Unexpected approval request."
                )
                (item,) = self.request(path + "/approvals")["items"]
                require(
                    item["approval_id"] == f"fx-approval-{run_id}"
                    and item["status"] == "pending"
                    and item["target_ref"] == lab
                    and re.fullmatch(r"[0-9a-f]{64}", item["plan_digest"]),
                    "Unexpected synthetic approval.",
                )
                self.post(
                    f"/approvals/fx-approval-{run_id}/decision",
                    {
                        "plan_digest": item["plan_digest"],
                        "decision": "approve",
                        "reason_code": "demo_reviewed",
                    },
                )
                approved = True
            else:
                require(
                    run["status"] in ("pending", "running"),
                    "Synthetic run stopped early.",
                )
            time.sleep(1)
        raise CheckError("Timed out waiting for the fixture run.")

    def check_reports(self, run, finding=None):
        path = f"{API}/runs/{run['run_id']}/report."
        report = self.request(path + "json")
        lines = self.request(path + "md").splitlines()
        require(
            report["report_schema"] == "kestrel.product.report"
            and report["product"]["revision"] == self.revision
            and report["product"]["data_origin"] == LABEL
            and report["run"] == {"status": "available", "data": run}
            and lines[0] == f"# Kestrel run report — {LABEL}"
            and f"- Run: {run['run_id']} — target {run['target_ref']} @ {run['revision']}"
            in lines
            and "- Status: completed (stage REPORT)" in lines,
            "Report does not match the completed synthetic run.",
        )
        if finding:
            retests = report["retest_results"]["data"]
            (item,) = retests["items"]
            require(
                retests["run_id"] == run["run_id"]
                and item["source"] == "fixture"
                and item["finding_id"] == finding
                and item["target_ref"] == run["target_ref"]
                and item["previous_revision"] == "r1"
                and item["revision"] == "r2"
                and item["outcome"] == "fixed"
                and item["evidence_refs"]
                and any(
                    line.startswith(f"- Original finding: {finding} (")
                    for line in lines
                )
                and "- Revision: r1 → r2" in lines
                and "- Outcome: **fixed**" in lines,
                "Missing scripted r2 outcome in the retest reports.",
            )
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--origin", required=True, help="https://<your-service>.onrender.com"
    )
    parser.add_argument(
        "--revision",
        required=True,
        help="Exact 40-character Git commit deployed on Render",
    )
    parser.add_argument(
        "--lab", help="Run the authenticated demo in an unused lab-1 through lab-9"
    )
    args = parser.parse_args()
    try:
        demo = Demo(args.origin, args.revision)
        if args.lab is None:
            demo.check_deployment()
            print("Read-only deployment readiness, revision and synthetic mode passed.")
        else:
            demo.exercise(args.lab)
            print("Synthetic r2 fixed outcome, both reports and logout passed.")
    except CheckError as exc:
        print(f"Check failed: {exc}", file=sys.stderr)
        return 1
    except (
        OSError,
        HTTPException,
        CookieError,
        ValueError,
        LookupError,
        TypeError,
        AttributeError,
        RecursionError,
    ) as exc:
        # Network and decoding errors may carry headers or raw response content.
        print(
            f"Check failed ({type(exc).__name__}). Verify the service and session.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
