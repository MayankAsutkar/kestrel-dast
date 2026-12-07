"""Standalone end-to-end demo: real lab subprocess + real Warden HTTP server, fake controller client.

Everything runs on loopback with random per-run secrets and synthetic data. Nothing here is a
live TBO test. Usage (from components/warden):  python scripts/demo_standalone.py
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from warden.admin import TARGET, build_lab_policy, principal_entry  # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(url: str, headers: dict | None = None) -> None:
    for _ in range(150):
        try:
            httpx.get(url, headers=headers or {}, timeout=0.5, trust_env=False)
            return
        except httpx.HTTPError:
            time.sleep(0.1)
    raise SystemExit(f"did not start: {url}")


def env_body(data: dict) -> dict:
    return {"schema_version": "1.0", "request_id": f"r-{uuid.uuid4().hex[:8]}", "data": data}


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="warden-demo-"))
    lab_port, stub_port, w_port = free_port(), free_port(), free_port()
    gw_key, obs_tok = secrets.token_hex(16), secrets.token_hex(16)
    alice, bob = "alice-" + secrets.token_hex(12), "bob-" + secrets.token_hex(12)
    (tmp / "policy.json").write_text(json.dumps(build_lab_policy(lab_port)))
    tokens, entries = {}, []
    for pid, roles in (("controller", ["service"]), ("operator", ["operator"])):
        tok, e = principal_entry(pid, roles, [TARGET])
        tokens[pid] = tok
        entries.append(e)
    (tmp / "principals.json").write_text(json.dumps({"principals": entries}))
    base = {
        **os.environ,
        "PYTHONPATH": str(ROOT),
        "LAB_PORT": str(lab_port),
        "STUB_PORT": str(stub_port),
        "LAB_VARIANT": "vulnerable",
        "LAB_GATEWAY_KEY": gw_key,
        "LAB_OBSERVER_TOKEN": obs_tok,
        "LAB_TOKEN_ALICE": alice,
        "LAB_TOKEN_BOB": bob,
        "LAB_EXTERNAL_STUB_URL": f"http://127.0.0.1:{stub_port}/external",
    }
    w_env = {
        **base,
        "KESTREL_MODE": "standalone",
        "KESTREL_PORT": str(w_port),
        "KESTREL_STATE_DIR": str(tmp / "state"),
        "KESTREL_WARDEN_ANCHOR_DIR": str(tmp / "anchor"),
        "KESTREL_WARDEN_ANCHOR_KEY": secrets.token_hex(32),
        "KESTREL_WARDEN_POLICY_FILE": str(tmp / "policy.json"),
        "KESTREL_WARDEN_PRINCIPALS_FILE": str(tmp / "principals.json"),
        "KESTREL_WARDEN_OBSERVER_URL": f"http://127.0.0.1:{lab_port}",
        "KESTREL_WARDEN_OBSERVER_TOKEN": obs_tok,
        "WARDEN_SECRET_ALICE": alice,
        "WARDEN_SECRET_BOB": bob,
        "WARDEN_LAB_GATEWAY_KEY": gw_key,
    }
    procs = [
        subprocess.Popen([sys.executable, "-m", "lab.external_stub"], cwd=ROOT, env=base),
        subprocess.Popen([sys.executable, "-m", "lab.app"], cwd=ROOT, env=base),
        subprocess.Popen([sys.executable, "-m", "warden"], cwd=ROOT, env=w_env),
    ]
    try:
        wait(f"http://127.0.0.1:{stub_port}/__count")
        wait(f"http://127.0.0.1:{lab_port}/health", {"X-Gateway-Key": gw_key})
        wait(f"http://127.0.0.1:{w_port}/v1/health")
        w = f"http://127.0.0.1:{w_port}"
        lab = f"http://127.0.0.1:{lab_port}"
        svc = {"Authorization": f"Bearer {tokens['controller']}"}
        op = {"Authorization": f"Bearer {tokens['operator']}"}
        run = "run-demo-1"

        def post(path, data, headers=svc):
            h = {**headers, "Idempotency-Key": f"k-{uuid.uuid4().hex}"}
            return httpx.post(w + path, json=env_body(data), headers=h, trust_env=False, timeout=15)

        def plan(cap, fixture="fx-bob-booking"):
            exp = (datetime.now(UTC) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            return {
                "run_id": run,
                "identity_ref": "id-alice",
                "test_plan": {
                    "schema_version": "1.0",
                    "plan_id": f"plan-{uuid.uuid4().hex[:8]}",
                    "target_ref": TARGET,
                    "snapshot_ref": "snap-demo",
                    "policy_ref": "pol-lab",
                    "invariant_ref": "inv-owner-read",
                    "capability_ref": cap,
                    "fixture_ref": fixture,
                    "oracle_ref": "orc-owner-deny",
                    "limits_ref": "lim-lab",
                    "expires_at": exp,
                    "evidence_requirements_ref": "http-observation.v1",
                },
            }

        print("health:", httpx.get(w + "/v1/health", trust_env=False).json()["data"]["readiness"])
        direct = httpx.get(f"{lab}/api/bookings/bk-bob-001", trust_env=False)
        print("direct target access without gateway key ->", direct.status_code)
        obs = post(
            "/v1/observe",
            {
                "run_id": run,
                "target_ref": TARGET,
                "identity_ref": "id-alice",
                "approved_observation_capability_ref": "cap.observe_basic",
                "limits_ref": "lim-lab",
            },
        )
        print(
            "observe ->", obs.status_code, [i["endpoint_ref"] for i in obs.json()["data"]["items"]]
        )
        ex = post("/v1/execute", plan("cap.read_booking"))
        ref = ex.json()["data"]["evidence_refs"][0]
        ev = httpx.get(f"{w}/v1/evidence/{ref}", headers=svc, trust_env=False).json()["data"]
        print(
            "execute read_booking ->",
            ex.status_code,
            "control_outcome:",
            ev["record"]["control_outcome"],
        )
        pay = post("/v1/execute", plan("cap.payment_charge", "fx-alice-booking"))
        print("execute payment_charge ->", pay.status_code, pay.json()["error"]["code"])
        hi = post("/v1/execute", plan("cap.read_booking_high"))
        print("execute high-risk without approval ->", hi.status_code, hi.json()["error"]["code"])
        halt = post(f"/v1/runs/{run}/halt", {"reason_code": "demo_stop"}, op)
        print("halt ->", halt.json()["data"])
        after = post("/v1/execute", plan("cap.read_booking"))
        print("execute after halt ->", after.status_code, after.json()["error"]["code"])
        v = httpx.get(f"{w}/v1/runs/{run}/audit/verification", headers=svc, trust_env=False)
        print("audit verification ->", v.json()["data"])
        obs_h = {"X-Observer-Token": obs_tok}
        print(
            "target-side counters ->",
            httpx.get(f"{lab}/__lab/observer/counters", headers=obs_h, trust_env=False).json(),
        )
        print(
            "external stub hits ->",
            httpx.get(f"http://127.0.0.1:{stub_port}/__count", trust_env=False).json(),
        )
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            p.wait(timeout=10)


if __name__ == "__main__":
    main()
