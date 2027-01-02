"""Reproducible, isolated Docker laboratory. No production Compose changes."""

from __future__ import annotations

import argparse
import asyncio
import base64
import getpass
import json
import os
import secrets
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime

import httpx

from .cli import ROOT, STATE, private
from .evidence_contract import (
    capture_implementation_provenance,
    load_session_provenance,
    write_session_provenance,
)
from .run_review import peer_ready, run_status_lines

SESSION_ROOT = STATE / "docker" / "sessions"
ACTIVE = STATE / "docker" / "active.json"
COMPOSE = ROOT / "compose.live-lab.yaml"
AI_CONFIG = STATE / "ai.json"  # ignored by Git and excluded from the Docker image
TARGET = "tgt-synthetic-lab"
# Per-run Warden request budget; the same value is written to the policy and reported by the Controller.
RUN_REQUEST_BUDGET = 30


def compose_env(session: str) -> dict[str, str]:
    result = os.environ.copy()
    result["LAB_SESSION_DIR"] = f".live-lab-local/docker/sessions/{session}"
    return result


def compose(session: str, *args: str, capture: bool = False) -> str:
    result = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), "-p", "kestrel-live-v5", *args],
        cwd=ROOT,
        env=compose_env(session),
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        check=True,
    )
    return result.stdout.strip() if capture else ""


def active_session() -> str:
    if not ACTIVE.exists():
        raise RuntimeError("Docker lab is not started")
    return json.loads(ACTIVE.read_text())["session"]


def unsigned_token(user: str) -> str:
    """A token nobody signed. The target must refuse it; it is worthless outside the lab."""
    parts = ({"alg": "none", "typ": "JWT"}, {"sub": user})
    return (
        ".".join(
            base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=")
            for part in parts
        )
        + "."
    )


def ai_settings() -> dict[str, str]:
    """Optional AI planner settings. Only the Controller container receives them."""
    if not AI_CONFIG.is_file():
        return {}
    saved = json.loads(AI_CONFIG.read_text(encoding="utf-8"))
    names = {"key": "LAB_AI_API_KEY", "url": "LAB_AI_URL", "model": "LAB_AI_MODEL"}
    return {names[k]: str(saved[k]) for k in names if saved.get(k)}


def ai_key() -> None:
    """Save a Gemini key without showing it, then ask the model one harmless question."""
    key = getpass.getpass("Paste your Gemini API key (it stays hidden), then Enter: ")
    if not key.strip():
        raise SystemExit("No key entered; nothing was saved.")
    STATE.mkdir(exist_ok=True)
    AI_CONFIG.write_text(json.dumps({"key": key.strip()}), encoding="utf-8")
    ai_check()


def ai_check() -> None:
    from .planner import suggest

    os.environ.update(ai_settings())
    page = "/api/bookings/{booking_id}/invoice"
    result = asyncio.run(suggest({"new_pages": [page]}))
    if result["status"] != "planned":
        raise SystemExit(f"AI is not working: {result.get('error', 'no key is saved')}")
    print(f"AI is working ({result['model']}, {result['seconds']} s).")
    for item in result["tests"]:
        print(f"- {item['test']}: {item['reason']}")


def write_session(session: str, config: dict, *, direct_demo: bool = False) -> None:
    config.setdefault("admin", secrets.token_urlsafe(32))
    sys.path.insert(0, str(ROOT / "components" / "warden"))
    from warden.admin import build_lab_policy, principal_entry

    folder = SESSION_ROOT / session
    (folder / "secrets").mkdir(parents=True)
    (folder / "warden").mkdir()
    (folder / "anchor").mkdir()
    (folder / "controller").mkdir()
    policy = build_lab_policy(
        8199,
        rate=12,
        host="target",
        origin_cidrs=["172.30.55.10/32"],
        limits_over={
            "max_requests": RUN_REQUEST_BUDGET,
            "max_steps": RUN_REQUEST_BUDGET,
        },
    )
    policy["origins"].append(
        {
            "origin_ref": "org-fixture-two",
            "scheme": "http",
            "host": "fixture2",
            "port": 8200,
            "allowed_cidrs": ["172.30.55.13/32"],
            "gateway_key_env": "WARDEN_LAB_GATEWAY_KEY",
        }
    )
    policy["capabilities"].append(
        {
            "capability_ref": "cap.observe_secondary",
            "kind": "observe",
            "origin_ref": "org-fixture-two",
            "method": "GET",
            "route_template": "/",
            "params": [],
            "effect_class": "read_only",
            "risk": "low",
            "requires_approval": False,
            "evidence_schema_id": "http-observation.v1",
            "allowed_fixture_refs": [],
            "evidence_fields": [],
            "observation_routes": [
                {"endpoint_ref": "ep-alt-entry", "route_template": "/"},
                {"endpoint_ref": "ep-alt-session", "route_template": "/travel/session"},
                {"endpoint_ref": "ep-alt-offers", "route_template": "/travel/offers"},
                {
                    "endpoint_ref": "ep-alt-itineraries",
                    "route_template": "/travel/itineraries",
                },
                {"endpoint_ref": "ep-alt-trips", "route_template": "/travel/trips"},
            ],
        }
    )
    for identity in policy["identities"]:
        if identity["identity_ref"] == "id-alice":
            identity["capabilities"].append("cap.observe_secondary")
    (folder / "policy.json").write_text(json.dumps(policy))
    entries = []
    for name, role in (
        ("controller", "controller"),
        ("discovery", "discovery"),
        ("verifier", "verifier"),
    ):
        token, entry = principal_entry(name, [role], [TARGET])
        config[name] = token
        entries.append(entry)
    (folder / "principals.json").write_text(json.dumps({"principals": entries}))
    configs = {
        "target": {
            "LAB_GATEWAY_KEY": config["gateway"],
            "LAB_OBSERVER_TOKEN": config["observer"],
            "LAB_TOKEN_ALICE": config["alice"],
            "LAB_TOKEN_BOB": config["bob"],
            "LAB_TOKEN_EXPIRED": config["expired"],
            "LAB_TOKEN_ADMIN": config["admin"],
            "LAB_VARIANT": "v1",
            "LAB_REVISION": "lab-rev",
            "LAB_BIND": "0.0.0.0",
            "LAB_EXTERNAL_STUB_URL": "http://sentinel:8198/external-hit",
        },
        "fixture2": {
            "LAB_GATEWAY_KEY": config["gateway"],
            "LAB_OBSERVER_TOKEN": config["observer"],
            "LAB_TOKEN_ALICE": config["alice"],
            "LAB_BIND": "0.0.0.0",
            "LAB_PORT": "8200",
        },
        "sentinel": {"STUB_PORT": "8198", "STUB_BIND": "0.0.0.0"},
        "warden": {
            "WARDEN_LAB_GATEWAY_KEY": config["gateway"],
            "WARDEN_SECRET_ALICE": config["alice"],
            "WARDEN_SECRET_BOB": config["bob"],
            "WARDEN_SECRET_EXPIRED": config["expired"],
            "WARDEN_SECRET_ADMIN": config["admin"],
            "WARDEN_SECRET_FORGED": unsigned_token("user-alice"),
            "WARDEN_SECRET_ANONYMOUS": "anonymous-visitor-no-credential",
            "WARDEN_LIVE_LAB_EVIDENCE": "1",
            "KESTREL_MODE": "standalone",
            "KESTREL_BIND": "0.0.0.0",
            "KESTREL_PORT": "8104",
            "KESTREL_STATE_DIR": "/state",
            "KESTREL_WARDEN_ANCHOR_DIR": "/anchor",
            "KESTREL_WARDEN_ANCHOR_KEY": config["anchor"],
            "KESTREL_WARDEN_POLICY_FILE": "/config/policy.json",
            "KESTREL_WARDEN_PRINCIPALS_FILE": "/config/principals.json",
            "KESTREL_WARDEN_OBSERVER_URL": "http://target:8199",
            "KESTREL_WARDEN_OBSERVER_TOKEN": config["observer"],
        },
        "discovery": {
            "LAB_DISCOVERY_TOKEN": config["discovery"],
            "LAB_PEER_TOKEN": config["peer"],
            "LAB_WARDEN_URL": "http://warden:8104",
        },
        "verification": {
            "LAB_VERIFIER_TOKEN": config["verifier"],
            "LAB_PEER_TOKEN": config["peer"],
            "LAB_WARDEN_URL": "http://warden:8104",
        },
        "controller": {
            "LAB_CONTROLLER_TOKEN": config["controller"],
            "LAB_OPERATOR_TOKEN": config["operator"],
            "LAB_VIEWER_TOKEN": config["viewer"],
            "LAB_PEER_TOKEN": config["peer"],
            "LAB_STATE_DIR": "/state",
            "LAB_WARDEN_URL": "http://warden:8104",
            "LAB_DISCOVERY_URL": "http://discovery:8102",
            "LAB_VERIFICATION_URL": "http://verification:8103",
            "LAB_RUN_REQUEST_BUDGET": str(RUN_REQUEST_BUDGET),
            **ai_settings(),
        },
        "product": {
            "KESTREL_MODE": "lab",
            "KESTREL_PORT": "8115",
            "KESTREL_BIND_HOST": "0.0.0.0",
            "KESTREL_ALLOW_NON_LOOPBACK_BIND": "1",
            "KESTREL_LAB_CONTAINER": "1",
            "KESTREL_CONTROLLER_URL": "http://controller:8111",
            "KESTREL_COOKIE_SECURE": "0",
            **({"KESTREL_LOCAL_DEMO_TOKEN": config["operator"]} if direct_demo else {}),
        },
    }
    for service, values in configs.items():
        (folder / "secrets" / f"{service}.json").write_text(json.dumps(values))
    (folder / "operator.json").write_text(
        json.dumps({"operator": config["operator"], "viewer": config["viewer"]})
    )


def _bind_controller_build(session: str, implementation: dict) -> None:
    """Bind this session's captured image and source identity before Compose starts."""
    path = SESSION_ROOT / session / "secrets" / "controller.json"
    settings = json.loads(path.read_text())
    settings.update(
        LAB_IMPLEMENTATION_SHA=implementation["implementation_sha"],
        LAB_IMAGE_DIGEST=implementation["image_digest"],
        LAB_IMPLEMENTATION_DIRTY=json.dumps(implementation["implementation_dirty"]),
    )
    path.write_text(json.dumps(settings))


def wait_ready(url: str, *, ready: bool = False) -> None:
    # Controller has an unwrapped health record. Product returns the V1 envelope.
    service = "controller" if ready else "product"
    for _ in range(90):
        try:
            response = httpx.get(url, timeout=1, trust_env=False)
            if peer_ready(service, response):
                return
        except (httpx.HTTPError, ValueError, TypeError, OSError):
            pass
        time.sleep(0.3)
    raise RuntimeError(f"service unavailable: {url}")


def event(session: str, revision: str) -> dict:
    config = json.loads((SESSION_ROOT / session / "operator.json").read_text())
    response = httpx.post(
        "http://127.0.0.1:8112/deploy",
        json={
            "event_id": f"deploy-{uuid.uuid4().hex[:12]}",
            "target_ref": TARGET,
            "revision": revision,
        },
        headers={"Authorization": f"Bearer {config['operator']}"},
        timeout=10,
        trust_env=False,
    )
    response.raise_for_status()
    return response.json()


def start(predecessor_session: str | None = None, *, direct_demo: bool = False) -> None:
    if ACTIVE.exists():
        raise RuntimeError("Docker lab already has an active session; stop it first")
    (STATE / "challenges" / "public").mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["docker", "info", "--format", "{{.ServerVersion}}"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    config = private()
    session = uuid.uuid4().hex
    write_session(session, config, direct_demo=direct_demo)
    try:
        subprocess.run(
            [
                "docker",
                "build",
                "-t",
                "kestrel-live-v5:local",
                "-f",
                "Dockerfile.live-lab",
                ".",
            ],
            cwd=ROOT,
            check=True,
        )
        image_digest = subprocess.run(
            [
                "docker",
                "image",
                "inspect",
                "kestrel-live-v5:local",
                "--format",
                "{{.Id}}",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        implementation = capture_implementation_provenance(ROOT, image_digest)
        write_session_provenance(
            SESSION_ROOT / session,
            session,
            implementation,
            predecessor_session=predecessor_session,
        )
        _bind_controller_build(session, implementation)
        compose(session, "up", "-d", "--no-build")
        wait_ready("http://127.0.0.1:8112/health", ready=True)
        wait_ready("http://127.0.0.1:8116/v1/health")
        ACTIVE.parent.mkdir(parents=True, exist_ok=True)
        ACTIVE.write_text(json.dumps({"session": session}))
        baseline = event(session, "lab-rev-1")
    except BaseException:
        compose(session, "down")
        ACTIVE.unlink(missing_ok=True)
        raise
    if direct_demo:
        print("LIVE LAB landing page: http://127.0.0.1:8116/landing.html")
        print(
            "Click Launch Console. No browser login; anyone on this computer has lab operator access."
        )
    else:
        print("LIVE LAB Command Center: http://127.0.0.1:8116/#/lab")
    print(f"Baseline run: {baseline['run_id']}")
    print(f"Session credentials: {SESSION_ROOT / session / 'operator.json'}")


RELEASE_BUGS = (
    "cross_agency",
    "no_login",
    "forged_token",
    "admin_access",
    "stale_login",
    "stale_payments",
)


def release(page: str, bugs: list[str], *, secret: bool = False) -> None:
    """Deploy a new booking page. In secret mode the choice is saved, not shown."""
    session = active_session()
    if secret:
        bugs = secrets.choice(
            [[], ["cross_agency"], ["no_login"], ["cross_agency", "no_login"]]
        )
    if not set(bugs) <= set(RELEASE_BUGS):
        raise ValueError(f"bugs must be chosen from {', '.join(RELEASE_BUGS)}")
    deploy("release", page, *([",".join(bugs)] if bugs else []))
    (SESSION_ROOT / session / "release-choice.json").write_text(
        json.dumps({"page": page, "bugs": bugs}), encoding="utf-8"
    )
    print("Choice hidden; run 'reveal' after the scan." if secret else f"Bugs: {bugs}")


def reveal() -> None:
    path = SESSION_ROOT / active_session() / "release-choice.json"
    if not path.is_file():
        raise RuntimeError("no page has been released in this session")
    choice = json.loads(path.read_text(encoding="utf-8"))
    print(f"Page: {choice['page']}  Bugs: {', '.join(choice['bugs']) or 'none (safe)'}")


def wait_for_scan(session: str, seconds: int = 90) -> None:
    """Changing the application during a scan would leave that scan incomplete."""
    config = json.loads((SESSION_ROOT / session / "operator.json").read_text())
    told, deadline = False, time.monotonic() + seconds
    while time.monotonic() < deadline:
        response = httpx.get(
            "http://127.0.0.1:8112/runs",
            headers={"Authorization": f"Bearer {config['operator']}"},
            timeout=5,
            trust_env=False,
        )
        response.raise_for_status()
        if all(r["status"] not in ("queued", "running") for r in response.json()):
            return
        if not told:
            print("Waiting for the current scan to finish...", flush=True)
            told = True
        time.sleep(0.5)
    raise RuntimeError("the current scan is still running; nothing was changed")


def deploy(*change: str) -> None:
    session = active_session()
    wait_for_scan(session)
    revision = compose(
        session,
        "exec",
        "-T",
        "target",
        "python",
        "-m",
        "integration.live_lab.switch",
        *change,
        capture=True,
    ).splitlines()[-1]
    print(json.dumps({"revision": revision, **event(session, revision)}))


def status() -> None:
    session = active_session()
    compose(session, "ps")
    config = json.loads((SESSION_ROOT / session / "operator.json").read_text())
    try:
        response = httpx.get(
            "http://127.0.0.1:8112/runs",
            headers={"Authorization": f"Bearer {config['operator']}"},
            timeout=3,
            trust_env=False,
        )
        response.raise_for_status()
        for line in run_status_lines(response.json(), show_open_count=True):
            print(line)
    except (httpx.HTTPError, ValueError, TypeError, OSError) as exc:
        print(f"controller unavailable: {type(exc).__name__}")


def stop() -> None:
    session = active_session()
    compose(session, "down")
    remaining = subprocess.run(
        [
            "docker",
            "ps",
            "-a",
            "--filter",
            "label=com.docker.compose.project=kestrel-live-v5",
            "--format",
            "{{.ID}}",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    retained = (SESSION_ROOT / session / "controller" / "controller.sqlite3").exists()
    if remaining or not retained:
        raise RuntimeError("shutdown verification failed; inspect this lab session")
    shutdown_record = {
        "session": session,
        "recorded_at": datetime.now(UTC).isoformat(),
        "containers_remaining": 0,
        "controller_state_retained": retained,
    }
    prov_path = SESSION_ROOT / session / "provenance.json"
    if prov_path.is_file():
        shutdown_record["implementation"] = load_session_provenance(
            SESSION_ROOT / session, expected_session=session
        )["implementation"]
    (SESSION_ROOT / session / "shutdown.json").write_text(
        json.dumps(shutdown_record, indent=2), encoding="utf-8"
    )
    ACTIVE.unlink()
    print("stopped; session evidence and audit retained")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=(
            "start",
            "v2",
            "v3",
            "release",
            "reveal",
            "ai-key",
            "ai-check",
            "status",
            "stop",
        ),
    )
    parser.add_argument("--page", default="invoice", help="name of the new page")
    parser.add_argument(
        "--bugs", default="", help=f"comma list: {','.join(RELEASE_BUGS)}"
    )
    parser.add_argument(
        "--secret", action="store_true", help="pick safe or leaky at random"
    )
    parser.add_argument("--predecessor-session", default=None)
    parser.add_argument(
        "--direct-demo",
        action="store_true",
        help="start a loopback-only lab without browser sign-in",
    )
    args = parser.parse_args()
    if args.direct_demo and args.action != "start":
        parser.error("--direct-demo is only valid with start")
    {
        "start": lambda: start(
            predecessor_session=args.predecessor_session, direct_demo=args.direct_demo
        ),
        "v2": lambda: deploy("v2"),
        "v3": lambda: deploy("v3"),
        "release": lambda: release(
            args.page, args.bugs.replace(",", " ").split(), secret=args.secret
        ),
        "reveal": reveal,
        "ai-key": ai_key,
        "ai-check": ai_check,
        "status": status,
        "stop": stop,
    }[args.action]()


if __name__ == "__main__":
    main()
