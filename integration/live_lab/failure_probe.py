"""Bounded dependency-failure check in a disposable completed lab session."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime

import httpx

from .docker_cli import SESSION_ROOT, active_session, compose, event
from .evidence_contract import load_session_provenance


def wait_for_terminal(client: httpx.Client, run_id: str, headers: dict) -> dict:
    deadline = time.monotonic() + 30
    while True:
        response = client.get(f"http://127.0.0.1:8112/runs/{run_id}", headers=headers)
        response.raise_for_status()
        detail = response.json()
        if detail["state"] not in ("queued", "running"):
            return detail
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError("failure run did not reach a terminal state")
        time.sleep(min(0.2, remaining))


def wait_for_recovery(client: httpx.Client) -> bool:
    deadline = time.monotonic() + 15
    while True:
        response = client.get("http://127.0.0.1:8112/health")
        response.raise_for_status()
        if response.json()["ready"] is True:
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(0.2, remaining))


def qualifies(detail: dict, health_restored: bool) -> bool:
    return (
        detail.get("state") == "incomplete"
        and bool(detail.get("error"))
        and isinstance(detail.get("tests"), list)
        and len(detail["tests"]) == 0
        and health_restored
    )


def main() -> None:
    session = active_session()
    folder = SESSION_ROOT / session
    credentials = json.loads((folder / "operator.json").read_text())
    headers = {"Authorization": f"Bearer {credentials['operator']}"}
    compose(session, "stop", "discovery")
    try:
        revision = compose(
            session,
            "exec",
            "-T",
            "target",
            "python",
            "-m",
            "integration.live_lab.switch",
            "v2",
            capture=True,
        ).splitlines()[-1]
        run_id = event(session, revision)["run_id"]
        with httpx.Client(timeout=3, trust_env=False) as client:
            detail = wait_for_terminal(client, run_id, headers)
    finally:
        compose(session, "start", "discovery")
    with httpx.Client(timeout=3, trust_env=False) as client:
        health_restored = wait_for_recovery(client)
    if not qualifies(detail, health_restored):
        raise RuntimeError(
            "failure probe did not produce qualifying failure and recovery evidence"
        )
    provenance = load_session_provenance(folder, expected_session=session)
    result = {
        "session": session,
        "recorded_at": datetime.now(UTC).isoformat(),
        "implementation": provenance["implementation"],
        "run_id": run_id,
        "revision": revision,
        "state": detail["state"],
        "error": detail.get("error"),
        "health_restored": health_restored,
        "tests_dispatched": len(detail.get("tests", [])),
    }
    (folder / "failure.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
