"""Operator-run rehearsal for a selected synthetic V5 challenge."""

from __future__ import annotations

import argparse
import json
import subprocess
import time
import uuid

import httpx

from benchmarks.challenge_v5 import BASE, CHALLENGE_PATTERN, bind, finalize, record
from benchmarks.live_v5_eval import PATCH
from integration.live_lab.docker_cli import SESSION_ROOT, active_session
from integration.live_lab.evidence_contract import load_session_provenance


def run_selected(challenge_id: str, *, score: bool = True) -> dict:
    if not CHALLENGE_PATTERN.fullmatch(challenge_id):
        raise ValueError("challenge ID must be 16 lowercase hexadecimal characters")
    folder = BASE / "private" / challenge_id
    selection = json.loads((folder / "selection.private.json").read_text())
    public = json.loads((BASE / "public" / f"{challenge_id}.json").read_text())
    if public["status"] != "selected" or selection["challenge_id"] != challenge_id:
        raise ValueError("challenge is not a fresh selected challenge")
    if (folder / "bindings.private.json").exists():
        raise ValueError("challenge already has bindings; inspect it before retrying")
    session = active_session()
    provenance = load_session_provenance(
        SESSION_ROOT / session, expected_session=session
    )
    implementation = provenance["implementation"]
    credentials = json.loads((SESSION_ROOT / session / "operator.json").read_text())
    headers = {"Authorization": f"Bearer {credentials['operator']}"}
    operator_rows = []
    selected_runs = []
    with httpx.Client(timeout=8, trust_env=False) as client:
        for config in selection["configurations"]:
            changed = subprocess.run(
                [
                    "docker",
                    "exec",
                    "kestrel-live-v5-target-1",
                    "python",
                    "-c",
                    PATCH,
                    json.dumps(config["faults"]),
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            revision = json.loads(changed.stdout.strip())["revision"]
            response = client.post(
                "http://127.0.0.1:8112/deploy",
                headers=headers,
                json={
                    "event_id": f"challenge-{uuid.uuid4().hex[:16]}",
                    "target_ref": "tgt-synthetic-lab",
                    "revision": revision,
                },
            )
            response.raise_for_status()
            run_id = response.json()["run_id"]
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                runs_response = client.get(
                    "http://127.0.0.1:8112/runs", headers=headers
                )
                runs_response.raise_for_status()
                matches = [
                    item for item in runs_response.json() if item["run_id"] == run_id
                ]
                if len(matches) > 1:
                    raise ValueError("duplicate Controller run ID")
                run = matches[0] if matches else None
                if run is not None and run["status"] not in {"queued", "running"}:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError(f"challenge run {run_id} did not finish")
            if run["status"] != "completed" or run["revision"] != revision:
                raise RuntimeError(
                    f"challenge run {run_id} is not completed at {revision}"
                )
            if active_session() != session:
                raise ValueError("session changed before recording observations")
            selected_runs.append(
                {
                    **run,
                    "session": session,
                    "implementation_sha": implementation["implementation_sha"],
                    "image_digest": implementation["image_digest"],
                }
            )
            bind(challenge_id, config["ordinal"], run_id)
            operator_rows.append(
                {
                    "ordinal": config["ordinal"],
                    "configuration_id": config["configuration_id"],
                    "revision": revision,
                    "run_id": run_id,
                    "status": run["status"],
                }
            )
            print(f"configuration {config['ordinal']}: {revision}, {run_id}, completed")
        runs_path = folder / "controller-runs.private.json"
        runs_path.write_text(json.dumps(selected_runs), encoding="utf-8")
    (folder / "operator-runs.private.json").write_text(
        json.dumps(operator_rows, indent=2), encoding="utf-8"
    )
    record(challenge_id, runs_path)
    return (
        finalize(challenge_id)
        if score
        else json.loads((BASE / "public" / f"{challenge_id}.json").read_text())
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--challenge-id", required=True)
    parser.add_argument("--no-finalize", action="store_true")
    args = parser.parse_args()
    result = run_selected(args.challenge_id, score=not args.no_finalize)
    print(
        json.dumps(
            {
                "challenge_id": result["challenge_id"],
                "status": result["status"],
                "run_ids": result["run_ids"],
                "scorecard": result["scorecard"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
