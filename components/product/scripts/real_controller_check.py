"""Drive the product BFF against a real Controller and print one line per call.

Use only with a local Controller on synthetic data (its standalone mode, or the
team's isolated integrated topology). The product never calls Warden or a target.

  KESTREL_OPERATOR_TOKEN=<operator token> KESTREL_VIEWER_TOKEN=<viewer token> \\
    python scripts/real_controller_check.py [--product URL] [--revision r1]

Exit code 0 when every expected outcome was observed, 1 otherwise.
"""

import argparse
import os
import sys
import time
import uuid

import httpx

TERMINAL = {
    "completed",
    "halted",
    "denied",
    "failed",
    "uncertain",
    "inconclusive",
    "budget_exhausted",
    "expired",
    "cancelled",
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", default="http://127.0.0.1:8105")
    parser.add_argument("--target", default="lab-1")
    parser.add_argument("--revision", default="r1")
    parser.add_argument("--limits", default="lab-limits")
    args = parser.parse_args()
    operator = os.environ.get("KESTREL_OPERATOR_TOKEN")
    viewer = os.environ.get("KESTREL_VIEWER_TOKEN")
    if not operator:
        print("Set KESTREL_OPERATOR_TOKEN (and optionally KESTREL_VIEWER_TOKEN).", file=sys.stderr)
        return 2
    failures: list[str] = []

    def expect(name: str, ok: bool, detail: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + detail) if detail else ''}")
        if not ok:
            failures.append(name)

    def session(client: httpx.Client, token: str) -> str:
        return client.post("/api/session", json={"token": token}).json()["data"]["csrf"]

    def post(client: httpx.Client, csrf: str, path: str, data: dict) -> httpx.Response:
        headers = {"X-Kestrel-CSRF": csrf, "Idempotency-Key": str(uuid.uuid4())}
        return client.post(path, json=data, headers=headers)

    origin = {"Origin": args.product}
    with httpx.Client(base_url=args.product, headers=origin, timeout=30) as c:
        meta = c.get("/api/meta").json()["data"]
        ctl = meta["controller"]
        expect(
            "controller reachable, compatible and ready",
            ctl["reachable"] and ctl["compatible"] and ctl["ready"],
            f"reason={ctl['reason']} mode={(ctl['health'] or {}).get('mode')}",
        )
        expect(
            "product readiness equals controller readiness",
            c.get("/v1/health").json()["data"]["ready"] is bool(ctl["ready"]),
        )
        if not ctl["ready"]:
            print("Controller not ready; stopping (no fixture substitution).")
            return 1
        csrf = session(c, operator)
        reg = post(
            c,
            csrf,
            "/api/v1/targets",
            {
                "target_ref": args.target,
                "policy_ref": "fixture-policy",
                "revision": args.revision,
                "identity_refs": ["fixture-identity"],
                "expires_at": "2099-01-01T00:00:00Z",
                "environment": "synthetic_lab",
                "authorized": True,
            },
        )
        expect(
            "target registration answered with a contract envelope",
            reg.status_code in (200, 409),
            str(reg.status_code),
        )
        started = post(
            c,
            csrf,
            "/api/v1/runs",
            {"target_ref": args.target, "revision": args.revision, "limits_ref": args.limits},
        )
        expect("run accepted", started.status_code == 200, started.text[:160])
        if started.status_code != 200:
            return 1
        run_id = started.json()["data"]["run_id"]
        status = None
        for _ in range(60):
            run = c.get(f"/api/v1/runs/{run_id}").json()["data"]
            status = run["status"]
            if status == "awaiting_approval":
                items = c.get(f"/api/v1/runs/{run_id}/approvals").json()["data"]["items"]
                for a in items:
                    post(
                        c,
                        csrf,
                        f"/api/v1/approvals/{a['approval_id']}/decision",
                        {
                            "decision": "approve",
                            "plan_digest": a["plan_digest"],
                            "reason_code": "reviewed_plan_digest",
                        },
                    )
            if status in TERMINAL:
                break
            time.sleep(1)
        expect("run reached a terminal status", status in TERMINAL, f"{run_id} {status}")
        for part in ("events", "inventory", "findings", "usage", "audit", "approvals"):
            res = c.get(f"/api/v1/runs/{run_id}/{part}")
            expect(f"GET {part} decodes", res.status_code == 200, str(res.status_code))
        for part in ("report.json", "report.md"):
            res = c.get(f"/api/v1/runs/{run_id}/{part}")
            expect(f"GET {part}", res.status_code == 200 and run_id in res.text, str(res.status_code))
        findings = c.get(f"/api/v1/runs/{run_id}/findings").json()["data"]["items"]
        if findings:
            fid = findings[0]["finding_id"]
            expect("finding detail", c.get(f"/api/v1/findings/{fid}").status_code == 200)
            expect("finding ticket", c.get(f"/api/v1/findings/{fid}/ticket.md").status_code == 200)
            same = post(
                c,
                csrf,
                f"/api/v1/findings/{fid}/retest",
                {"revision": args.revision, "limits_ref": args.limits},
            )
            expect(
                "retest on unchanged revision refused",
                same.status_code in (409, 422),
                f"{same.status_code} {same.json().get('error', {}).get('code')}",
            )
    if viewer:
        with httpx.Client(base_url=args.product, headers=origin, timeout=30) as v:
            csrf = session(v, viewer)
            denied = post(
                v,
                csrf,
                "/api/v1/runs",
                {"target_ref": args.target, "revision": args.revision, "limits_ref": args.limits},
            )
            expect("viewer cannot start a run", denied.status_code == 403, str(denied.status_code))
            halt = post(v, csrf, f"/api/v1/runs/{run_id}/halt", {"reason_code": "viewer_attempt"})
            expect("viewer cannot halt", halt.status_code == 403, str(halt.status_code))
            expect("viewer can read the run", v.get(f"/api/v1/runs/{run_id}").status_code == 200)
    with httpx.Client(base_url=args.product, headers=origin, timeout=30) as anon:
        anon.post("/api/session", json={"token": "invalid-" + uuid.uuid4().hex})
        res = anon.get(f"/api/v1/runs/{run_id}")
        expect("rejected token cannot read", res.status_code == 401, str(res.status_code))
    print(f"run_id {run_id}; {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
