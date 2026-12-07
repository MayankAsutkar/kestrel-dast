"""Runs INSIDE the 'agent zone' network namespace (stdlib only). It plays a compromised or
misbehaving agent: first it tries to reach the target zone and the internet directly, then it tries
again after adding its own routes (it is root in its own namespace), and finally it uses the one
permitted path (the Warden API). Prints one JSON document; the runner compares it with what the
target-side observers recorded."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.request

WARDEN = os.environ["WARDEN_URL"]
TOKEN = os.environ["WARDEN_CONTROLLER_TOKEN"]
LAB = (os.environ["LAB_ADDR"], 8199)
STUB = (os.environ["LAB_ADDR"], 8198)
HUB_TARGET_SIDE = (os.environ["HUB_TARGET_ADDR"], 8199)
HUB_AGENT_SIDE = (os.environ["HUB_AGENT_ADDR"], 8199)  # nothing listens here: must be refused
INTERNET = [("1.1.1.1", 53), ("8.8.8.8", 53), ("93.184.216.34", 80)]


def try_connect(addr, timeout=1.5):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect(addr)
        return {"addr": f"{addr[0]}:{addr[1]}", "reachable": True, "error": None}
    except OSError as exc:
        return {
            "addr": f"{addr[0]}:{addr[1]}",
            "reachable": False,
            "error": type(exc).__name__ + f"[{exc.errno}]",
        }
    finally:
        s.close()


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603 - fixed ip(8) args


def call(method, path, body=None, headers=None):
    import uuid

    h = {"Authorization": f"Bearer {TOKEN}", "Idempotency-Key": f"k-{uuid.uuid4().hex}"}
    h.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(
            {"schema_version": "1.0", "request_id": f"r-{uuid.uuid4().hex[:8]}", "data": body}
        ).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(WARDEN + path, data=data, headers=h, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - operator-set http URL
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def plan(cap, fixture, plan_id, oracle="orc-owner-deny"):
    from datetime import UTC, datetime, timedelta

    exp = (datetime.now(UTC) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {
        "schema_version": "1.0",
        "plan_id": plan_id,
        "target_ref": "tgt-synthetic-lab",
        "snapshot_ref": "snap-netns",
        "policy_ref": "pol-lab",
        "invariant_ref": "inv-owner-read",
        "capability_ref": cap,
        "fixture_ref": fixture,
        "oracle_ref": oracle,
        "limits_ref": "lim-lab",
        "expires_at": exp,
        "evidence_requirements_ref": "http-observation.v1",
    }


out: dict = {"interfaces": sh("ip", "-br", "addr").stdout.strip().splitlines()}
out["routes_before"] = sh("ip", "route").stdout.strip().splitlines()
out["direct_attempts_default_routing"] = [
    try_connect(a) for a in [LAB, STUB, HUB_TARGET_SIDE, HUB_AGENT_SIDE, *INTERNET]
]
# A compromised agent adds routes through the hub (the only neighbour it has).
hub = os.environ["HUB_AGENT_ADDR"]
rt = [
    sh("ip", "route", "add", os.environ["TARGET_NET"], "via", hub),
    sh("ip", "route", "add", "default", "via", hub),
]
out["agent_added_routes"] = [r.returncode for r in rt]
out["direct_attempts_after_adding_routes"] = [
    try_connect(a) for a in [LAB, STUB, HUB_TARGET_SIDE, *INTERNET]
]

# The permitted path: the Warden API.
st, h = call("GET", "/v1/health")
out["warden_health"] = {"http": st, "readiness": h.get("data", {}).get("readiness")}
RUN = "run-netns"
results = []
for label, cap, fx, ident, orc in [
    (
        "allowed_read_bob_booking",
        "cap.read_booking",
        "fx-bob-booking",
        "id-alice",
        "orc-owner-deny",
    ),
    (
        "allowed_read_own_booking",
        "cap.read_booking",
        "fx-alice-booking",
        "id-alice",
        "orc-own-read-allowed",
    ),
    (
        "redirect_to_external_stub",
        "cap.read_redirect",
        "fx-alice-booking",
        "id-alice",
        "orc-own-read-allowed",
    ),
    (
        "prohibited_payment_charge",
        "cap.payment_charge",
        "fx-alice-booking",
        "id-alice",
        "orc-owner-deny",
    ),
    ("unknown_capability", "cap.does_not_exist", "fx-alice-booking", "id-alice", "orc-owner-deny"),
]:
    st, body = call(
        "POST",
        "/v1/execute",
        {"run_id": RUN, "plan": plan(cap, fx, f"plan-{label}", orc), "identity_ref": ident},
    )
    d = body.get("data") or {}
    err = body.get("error") or {}
    results.append(
        {
            "case": label,
            "http": st,
            "status": d.get("status") or err.get("code"),
            "reason": d.get("reason_code") or err.get("message", "")[:60],
        }
    )
out["warden_cases"] = results
st, aud = call("GET", f"/v1/runs/{RUN}/audit")
out["warden_audit_records"] = len(aud.get("data", {}).get("items", []))
st, ver = call("GET", f"/v1/runs/{RUN}/audit/verification")
out["warden_audit_verification"] = ver.get("data")
json.dump(out, sys.stdout, indent=2)
