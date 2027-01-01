"""Local developer runner for the bounded Warden-backed laboratory."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx

from .run_review import peer_ready, run_status_lines

ROOT = Path(__file__).resolve().parents[2]
RUN_REQUEST_BUDGET = 25
STATE = ROOT / ".live-lab-local"
CONFIG = STATE / "private.json"
PIDS = STATE / "pids.json"
TARGET = "tgt-synthetic-lab"
HEALTH_URLS = {
    "sentinel": "http://127.0.0.1:8198/__count",
    "target": "http://127.0.0.1:8199/health",
    "warden": "http://127.0.0.1:8104/v1/health",
    "discovery": "http://127.0.0.1:8102/health",
    "verification": "http://127.0.0.1:8103/health",
    "controller": "http://127.0.0.1:8111/health",
    "product": "http://127.0.0.1:8115/v1/health",
}


def private() -> dict:
    STATE.mkdir(exist_ok=True)
    if CONFIG.exists():
        value = json.loads(CONFIG.read_text())
        if "viewer" not in value or "expired" not in value:
            value.setdefault("viewer", secrets.token_urlsafe(32))
            value.setdefault("expired", secrets.token_urlsafe(32))
            CONFIG.write_text(json.dumps(value))
        return value
    value = {
        name: secrets.token_urlsafe(32)
        for name in (
            "gateway",
            "observer",
            "alice",
            "bob",
            "expired",
            "controller",
            "discovery",
            "verifier",
            "operator",
            "viewer",
            "peer",
            "anchor",
        )
    }
    CONFIG.write_text(json.dumps(value))
    return value


def available(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def wait(url: str, headers: dict | None = None):
    name = next((key for key, value in HEALTH_URLS.items() if value == url), None)
    if name is None:
        raise ValueError("unknown laboratory service")
    for _ in range(80):
        try:
            response = httpx.get(url, headers=headers, timeout=0.5, trust_env=False)
            if peer_ready(name, response):
                return
        except (httpx.HTTPError, ValueError, TypeError, OSError):
            pass
        time.sleep(0.15)
    raise RuntimeError(f"service did not become healthy: {url}")


def start():
    if PIDS.exists():
        raise RuntimeError("lab PID file exists; run status or stop before starting")
    for port in (8199, 8198, 8104, 8102, 8103, 8111, 8115):
        if not available(port):
            raise RuntimeError(f"port {port} is already occupied")
    sys.path.insert(0, str(ROOT / "components" / "warden"))
    from warden.admin import build_lab_policy, principal_entry

    cfg = private()
    if not (STATE / "policy.json").exists():
        policy = build_lab_policy(
            8199,
            rate=12,
            limits_over={
                "max_requests": RUN_REQUEST_BUDGET,
                "max_steps": RUN_REQUEST_BUDGET,
            },
        )
        (STATE / "policy.json").write_text(json.dumps(policy))
    if not (STATE / "principals.json").exists():
        entries = []
        for name, role in (
            ("controller", "controller"),
            ("discovery", "discovery"),
            ("verifier", "verifier"),
        ):
            token, entry = principal_entry(name, [role], [TARGET])
            cfg[name] = token
            entries.append(entry)
        (STATE / "principals.json").write_text(json.dumps({"principals": entries}))
    CONFIG.write_text(json.dumps(cfg))
    session_state = STATE / "sessions" / uuid.uuid4().hex
    session_state.mkdir(parents=True)
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("LAB_", "WARDEN_", "KESTREL_"))
    }
    env["PYTHONPATH"] = os.pathsep.join(
        (
            str(ROOT),
            str(ROOT / "components" / "warden"),
            str(ROOT / "components" / "product"),
        )
    )
    service_envs = {
        "sentinel": {"STUB_PORT": "8198"},
        "target": {
            "LAB_GATEWAY_KEY": cfg["gateway"],
            "LAB_OBSERVER_TOKEN": cfg["observer"],
            "LAB_TOKEN_ALICE": cfg["alice"],
            "LAB_TOKEN_BOB": cfg["bob"],
            "LAB_TOKEN_EXPIRED": cfg["expired"],
            "LAB_VARIANT": "v1",
            "LAB_REVISION": "lab-rev",
            "LAB_EXTERNAL_STUB_URL": "http://127.0.0.1:8198/external-hit",
        },
        "warden": {
            "WARDEN_LAB_GATEWAY_KEY": cfg["gateway"],
            "WARDEN_SECRET_ALICE": cfg["alice"],
            "WARDEN_SECRET_BOB": cfg["bob"],
            "WARDEN_SECRET_EXPIRED": cfg["expired"],
            "WARDEN_LIVE_LAB_EVIDENCE": "1",
            "KESTREL_MODE": "standalone",
            "KESTREL_PORT": "8104",
            "KESTREL_STATE_DIR": str(STATE / "warden-state"),
            "KESTREL_WARDEN_ANCHOR_DIR": str(STATE / "anchor"),
            "KESTREL_WARDEN_ANCHOR_KEY": cfg["anchor"],
            "KESTREL_WARDEN_POLICY_FILE": str(STATE / "policy.json"),
            "KESTREL_WARDEN_PRINCIPALS_FILE": str(STATE / "principals.json"),
            "KESTREL_WARDEN_OBSERVER_URL": "http://127.0.0.1:8199",
            "KESTREL_WARDEN_OBSERVER_TOKEN": cfg["observer"],
        },
        "discovery": {
            "LAB_DISCOVERY_TOKEN": cfg["discovery"],
            "LAB_PEER_TOKEN": cfg["peer"],
        },
        "verification": {
            "LAB_VERIFIER_TOKEN": cfg["verifier"],
            "LAB_PEER_TOKEN": cfg["peer"],
        },
        "controller": {
            "LAB_CONTROLLER_TOKEN": cfg["controller"],
            "LAB_RUN_REQUEST_BUDGET": str(RUN_REQUEST_BUDGET),
            "LAB_OPERATOR_TOKEN": cfg["operator"],
            "LAB_VIEWER_TOKEN": cfg["viewer"],
            "LAB_PEER_TOKEN": cfg["peer"],
            "LAB_STATE_DIR": str(session_state),
        },
        "product": {
            "KESTREL_MODE": "lab",
            "KESTREL_PORT": "8115",
            "KESTREL_CONTROLLER_URL": "http://127.0.0.1:8111",
            "KESTREL_COOKIE_SECURE": "0",
        },
    }
    processes = {}
    commands = {
        "sentinel": [sys.executable, "-m", "lab.external_stub"],
        "target": [sys.executable, "-m", "lab.app"],
        "warden": [sys.executable, "-m", "warden"],
        "discovery": [
            sys.executable,
            "-m",
            "uvicorn",
            "integration.live_lab.discovery:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8102",
        ],
        "verification": [
            sys.executable,
            "-m",
            "uvicorn",
            "integration.live_lab.verification:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8103",
        ],
        "controller": [
            sys.executable,
            "-m",
            "uvicorn",
            "integration.live_lab.controller:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8111",
        ],
        "product": [sys.executable, "-m", "server.app"],
    }
    try:
        for name, command in commands.items():
            process_env = env.copy()
            process_env.update(service_envs[name])
            with open(STATE / f"{name}.log", "a", encoding="utf-8") as log:
                process = subprocess.Popen(
                    command,
                    cwd=ROOT,
                    env=process_env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            processes[name] = process.pid
            wait(
                HEALTH_URLS[name],
                {"X-Gateway-Key": cfg["gateway"]} if name == "target" else None,
            )
        PIDS.write_text(json.dumps(processes))
        event = {
            "event_id": f"deploy-{uuid.uuid4().hex[:12]}",
            "target_ref": TARGET,
            "revision": "lab-rev-1",
        }
        response = httpx.post(
            "http://127.0.0.1:8111/deploy",
            json=event,
            headers={"Authorization": f"Bearer {cfg['operator']}"},
            trust_env=False,
        )
        response.raise_for_status()
        print(
            f"LIVE LAB Command Center: http://127.0.0.1:8115/#/lab  baseline run: {response.json()['run_id']}"
        )
        print("Sign in with operator or viewer token from .live-lab-local/private.json")
        print("Network containment: local loopback only; Docker isolation NOT verified")
    except BaseException:
        for pid in processes.values():
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False
            )
        raise


def deploy(variant: str):
    if not PIDS.exists():
        raise RuntimeError("lab is not started")
    cfg = private()
    response = httpx.post(
        f"http://127.0.0.1:8199/__lab/patch/{variant}",
        headers={"X-Observer-Token": cfg["observer"]},
        trust_env=False,
    )
    response.raise_for_status()
    revision = response.json()["revision"]
    event = {
        "event_id": f"deploy-{uuid.uuid4().hex[:12]}",
        "target_ref": TARGET,
        "revision": revision,
    }
    response = httpx.post(
        "http://127.0.0.1:8111/deploy",
        json=event,
        headers={"Authorization": f"Bearer {cfg['operator']}"},
        trust_env=False,
    )
    response.raise_for_status()
    print(json.dumps({"revision": revision, **response.json()}))


def status():
    if not PIDS.exists():
        print("stopped")
        return
    cfg = private()
    for name, url in HEALTH_URLS.items():
        try:
            response = httpx.get(
                url,
                headers={"X-Gateway-Key": cfg["gateway"]} if name == "target" else None,
                timeout=2,
                trust_env=False,
            )
            ready = peer_ready(name, response)
            print(
                f"{name}: {'ready' if ready else 'degraded'} (HTTP {response.status_code})"
            )
            if name == "controller" and ready:
                policy = response.json().get("warden_policy")
                if (
                    isinstance(policy, dict)
                    and policy.get("budget_insufficient") is True
                ):
                    print(
                        "The configured request budget cannot cover the full laboratory suite."
                    )
        except (httpx.HTTPError, ValueError, TypeError, OSError):
            print(f"{name}: unavailable")
    try:
        response = httpx.get(
            "http://127.0.0.1:8111/runs",
            headers={"Authorization": f"Bearer {cfg['operator']}"},
            timeout=3,
            trust_env=False,
        )
        response.raise_for_status()
        for line in run_status_lines(response.json()):
            print(line)
    except (httpx.HTTPError, ValueError, TypeError, OSError):
        print("Controller run records unavailable")


def stop():
    if not PIDS.exists():
        print("stopped")
        return
    for pid in json.loads(PIDS.read_text()).values():
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False
        )
    PIDS.unlink()
    print("stopped; state and audit retained")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "v2", "v3", "status", "stop"))
    action = parser.parse_args().action
    if action == "start":
        start()
    elif action in ("v2", "v3"):
        deploy(action)
    elif action == "status":
        status()
    else:
        stop()


if __name__ == "__main__":
    main()
