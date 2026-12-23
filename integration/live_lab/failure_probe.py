"""Bounded dependency-failure check in a disposable completed lab session."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime

import httpx

from .docker_cli import SESSION_ROOT, active_session, compose, event
from .evidence_contract import load_session_provenance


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
            for _ in range(30):
                response = client.get(
                    f"http://127.0.0.1:8112/runs/{run_id}", headers=headers
                )
                response.raise_for_status()
                detail = response.json()
                if detail["state"] not in ("queued", "running"):
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError("failure run did not reach a terminal state")
    finally:
        compose(session, "start", "discovery")
    with httpx.Client(timeout=3, trust_env=False) as client:
        for _ in range(30):
            health = client.get("http://127.0.0.1:8112/health").json()
            if health["ready"]:
                break
            time.sleep(0.2)
    provenance = load_session_provenance(folder, expected_session=session)
    result = {
        "session": session,
        "recorded_at": datetime.now(UTC).isoformat(),
        "implementation": provenance["implementation"],
        "run_id": run_id,
        "revision": revision,
        "state": detail["state"],
        "error": detail.get("error"),
        "health_restored": health["ready"],
        "tests_dispatched": len(detail.get("tests", [])),
    }
    (folder / "failure.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
