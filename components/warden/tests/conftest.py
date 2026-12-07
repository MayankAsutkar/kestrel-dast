"""Shared fixtures. The lab runs as a real subprocess on loopback; secrets are random per session.
Peers (controller etc.) are simulated only by the test code calling the Warden API."""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import time
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from warden.admin import TARGET, build_lab_policy, principal_entry
from warden.api import create_app
from warden.contracts import iso, utcnow
from warden.service import Settings

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_up(url: str, headers: dict | None = None, tries: int = 100) -> None:
    for _ in range(tries):
        try:
            httpx.get(url, headers=headers or {}, timeout=0.5, trust_env=False)
            return
        except httpx.HTTPError:
            time.sleep(0.1)
    raise RuntimeError(f"server did not start: {url}")


class Lab:
    def __init__(self, variant: str):
        self.variant = variant
        self.port = free_port()
        self.stub_port = free_port()
        self.gateway_key = secrets.token_hex(16)
        self.observer_token = secrets.token_hex(16)
        self.alice = "alice-" + secrets.token_hex(12)
        self.bob = "bob-" + secrets.token_hex(12)
        self.url = f"http://127.0.0.1:{self.port}"
        env = {
            **os.environ,
            "LAB_PORT": str(self.port),
            "STUB_PORT": str(self.stub_port),
            "LAB_VARIANT": variant,
            "LAB_GATEWAY_KEY": self.gateway_key,
            "LAB_OBSERVER_TOKEN": self.observer_token,
            "LAB_TOKEN_ALICE": self.alice,
            "LAB_TOKEN_BOB": self.bob,
            "LAB_EXTERNAL_STUB_URL": f"http://127.0.0.1:{self.stub_port}/external-hit",
            "PYTHONPATH": str(ROOT),
        }
        self.procs = [
            subprocess.Popen([sys.executable, "-m", "lab.external_stub"], cwd=ROOT, env=env),
            subprocess.Popen([sys.executable, "-m", "lab.app"], cwd=ROOT, env=env),
        ]
        wait_up(f"http://127.0.0.1:{self.stub_port}/__count")
        wait_up(f"{self.url}/health", {"X-Gateway-Key": self.gateway_key})

    def observer(self, path: str = "/__lab/observer/counters", **params):
        r = httpx.get(
            self.url + path,
            params=params,
            headers={"X-Observer-Token": self.observer_token},
            trust_env=False,
        )
        return r.json()

    def counters(self) -> dict:
        return self.observer()

    def stub_hits(self) -> int:
        return httpx.get(f"http://127.0.0.1:{self.stub_port}/__count", trust_env=False).json()[
            "hits"
        ]

    def reset(self) -> None:
        httpx.post(
            self.url + "/__lab/reset",
            headers={"X-Observer-Token": self.observer_token},
            trust_env=False,
        )

    def fault(self, on: bool) -> None:
        httpx.post(
            f"{self.url}/__lab/fault/{'on' if on else 'off'}",
            headers={"X-Observer-Token": self.observer_token},
            trust_env=False,
        )

    def stop(self) -> None:
        for p in self.procs:
            p.terminate()
        for p in self.procs:
            p.wait(timeout=10)


@pytest.fixture(scope="session")
def lab_vuln():
    lab = Lab("vulnerable")
    yield lab
    lab.stop()


@pytest.fixture(scope="session")
def lab_secure():
    lab = Lab("secure")
    yield lab
    lab.stop()


class Env:
    """A Warden app wired to a lab, with tokens for each role."""

    def __init__(
        self,
        tmp: Path,
        lab: Lab,
        policy_over: dict | None = None,
        observer: bool = True,
        relay: bool = False,
    ):
        self.lab = lab
        tmp.mkdir(parents=True, exist_ok=True)
        self.tmp = tmp
        self.state = tmp / "state"
        self.anchor = tmp / "anchor"
        self.policy_path = tmp / "policy.json"
        self.principals_path = tmp / "principals.json"
        self.policy_over = policy_over or {}
        self._rev = 0
        self.write_policy()
        self.tokens: dict[str, str] = {}
        entries = []
        for pid, roles in (
            ("controller", ["service"]),
            ("other-service", ["service"]),
            ("reviewer-1", ["reviewer"]),
            ("operator-1", ["operator"]),
            ("viewer-1", ["viewer"]),
            ("ctl", ["controller"]),
            ("disc", ["discovery"]),
            ("verif", ["verifier"]),
        ):
            tok, e = principal_entry(pid, roles, [TARGET])
            self.tokens[pid] = tok
            entries.append(e)
        tok, e = principal_entry("foreign", ["service"], ["tgt-other"])
        self.tokens["foreign"] = tok
        entries.append(e)
        self.principals_path.write_text(json.dumps({"principals": entries}))
        os.environ["WARDEN_SECRET_ALICE"] = lab.alice
        os.environ["WARDEN_SECRET_BOB"] = lab.bob
        os.environ["WARDEN_LAB_GATEWAY_KEY"] = lab.gateway_key
        self.settings = Settings(
            mode="standalone",
            port=0,
            state_dir=str(self.state),
            anchor_dir=str(self.anchor),
            anchor_key=secrets.token_hex(32),
            policy_file=str(self.policy_path),
            principals_file=str(self.principals_path),
            observer_url=lab.url if observer else None,
            observer_token=lab.observer_token if observer else None,
            revision="test",
            allow_reviewer_relay=relay,
        )
        self.app = create_app(self.settings)

    def write_policy(self, **over) -> None:
        # Policy revisions are immutable (W-D02): every rewrite is a new, higher revision.
        self._rev += 1
        merged = {"revision": self._rev, **self.policy_over, **over}
        self.policy_path.write_text(json.dumps(build_lab_policy(self.lab.port, **merged)))

    def restart(self):
        self.app.state.svc.close()
        self.app = create_app(self.settings)

    def client(self, who: str = "controller") -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://warden.test",
            headers={"Authorization": f"Bearer {self.tokens[who]}"} if who else {},
            timeout=20.0,
        )

    def close(self) -> None:
        self.app.state.svc.close()


def plan(
    capability: str = "cap.read_booking",
    fixture: str = "fx-bob-booking",
    plan_id: str | None = None,
    **over,
) -> dict:
    p = {
        "schema_version": "1.0",
        "plan_id": plan_id or f"plan-{uuid.uuid4().hex[:10]}",
        "target_ref": TARGET,
        "snapshot_ref": "snap-1",
        "policy_ref": "pol-lab",
        "invariant_ref": "inv-owner-read",
        "capability_ref": capability,
        "fixture_ref": fixture,
        "oracle_ref": "orc-owner-deny",
        "limits_ref": "lim-lab",
        "expires_at": iso(utcnow() + timedelta(minutes=10)),
        "evidence_requirements_ref": "http-observation.v1",
    }
    p.update(over)
    return p


def body(data: dict, rid: str | None = None) -> dict:
    return {"schema_version": "1.0", "request_id": rid or f"r-{uuid.uuid4().hex[:8]}", "data": data}


def idem() -> dict:
    return {"Idempotency-Key": f"k-{uuid.uuid4().hex}"}


def req(run_id: str, p: dict, identity: str = "id-alice") -> dict:
    return body({"run_id": run_id, "test_plan": p, "identity_ref": identity})


@pytest.fixture()
def env_vuln(tmp_path, lab_vuln):
    lab_vuln.reset()
    lab_vuln.fault(False)
    e = Env(tmp_path, lab_vuln)
    yield e
    e.close()


@pytest.fixture()
def env_secure(tmp_path, lab_secure):
    lab_secure.reset()
    e = Env(tmp_path, lab_secure)
    yield e
    e.close()


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"
