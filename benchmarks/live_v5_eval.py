"""Developer-controlled held-out fault combinations; labels never enter service containers."""

from __future__ import annotations

import json
import secrets
import subprocess
import time
import uuid
from datetime import UTC, datetime

import httpx

from benchmarks.evaluation_v5 import CATEGORIES, evaluate, save, start
from integration.live_lab.cli import ROOT
from integration.live_lab.docker_cli import SESSION_ROOT, active_session
from integration.live_lab.evidence_contract import load_session_provenance

PATCH = """import json,sys,urllib.request
from pathlib import Path
c=json.loads(Path("/run/secrets/runtime").read_text())
body=json.dumps({"faults":json.loads(sys.argv[1])}).encode()
req=urllib.request.Request("http://127.0.0.1:8199/__lab/benchmark",data=body,headers={"X-Observer-Token":c["LAB_OBSERVER_TOKEN"],"Content-Type":"application/json"})
with urllib.request.urlopen(req,timeout=5) as r: print(r.read().decode())"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def main() -> None:
    clean = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if clean:
        raise RuntimeError("commit the implementation before held-out evaluation")
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    session = active_session()
    folder = SESSION_ROOT / session
    provenance = load_session_provenance(folder, expected_session=session)
    implementation = provenance["implementation"]
    if (
        implementation.get("implementation_dirty") is not False
        or implementation["implementation_sha"] != commit
    ):
        raise RuntimeError(
            "active lab session does not match the clean evaluation build"
        )
    operator = json.loads((folder / "operator.json").read_text())["operator"]
    auth = {"Authorization": f"Bearer {operator}"}
    rng = secrets.SystemRandom()
    names = list(CATEGORIES)
    configurations = [[], names[:]] + [rng.sample(names, size) for size in (2, 4)]
    rng.shuffle(configurations)
    labels: list[dict] = []
    bindings: list[dict] = []
    records: list[dict] = []
    metadata = start(folder, session, implementation, _now())
    began = time.monotonic()
    interrupted = True
    try:
        with httpx.Client(timeout=8, trust_env=False) as client:
            for index, faults in enumerate(configurations, 1):
                changed = subprocess.run(
                    [
                        "docker",
                        "exec",
                        "kestrel-live-v5-target-1",
                        "python",
                        "-c",
                        PATCH,
                        json.dumps(faults),
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=10,
                )
                revision = json.loads(changed.stdout.strip())["revision"]
                event = client.post(
                    "http://127.0.0.1:8112/deploy",
                    headers=auth,
                    json={
                        "event_id": f"heldout-{uuid.uuid4().hex[:16]}",
                        "target_ref": "tgt-synthetic-lab",
                        "revision": revision,
                    },
                )
                event.raise_for_status()
                event_result = event.json()
                if event_result.get("duplicate") is not False:
                    raise RuntimeError("a repeated event cannot be scored")
                run_id = event_result["run_id"]
                bindings.append({"revision": revision, "run_id": run_id})
                labels.extend(
                    {
                        "revision": revision,
                        "category": category,
                        "expected": "violation" if category in faults else "secure",
                    }
                    for category in CATEGORIES
                )
                run = None
                for _ in range(150):
                    runs = client.get("http://127.0.0.1:8112/runs", headers=auth)
                    runs.raise_for_status()
                    matches = [item for item in runs.json() if item["run_id"] == run_id]
                    if len(matches) > 1:
                        records.extend(matches)
                        raise RuntimeError("duplicate observations for a bound run")
                    run = matches[0] if matches else None
                    if run and run["status"] not in ("queued", "running"):
                        break
                    time.sleep(0.2)
                if run is not None:
                    records.append(run)
                if (
                    run is None
                    or run["status"] != "completed"
                    or run["revision"] != revision
                ):
                    raise RuntimeError(
                        f"held-out run incomplete: {revision}: {run and run['status']}"
                    )
                print(f"configuration {index}/4: {revision}, {run_id}, {run['status']}")
        interrupted = False
    finally:
        # Snapshot the terminal responses as they were observed. Never re-select a
        # rolling revision prefix from the Controller's bounded history.
        metadata.update(
            finished_at=_now(),
            duration_ms=round((time.monotonic() - began) * 1000, 3),
            interrupted=interrupted or session != active_session(),
        )
        trial = evaluate(
            metadata=metadata, bindings=bindings, labels=labels, records=records
        )
        save(folder, trial)
    summary = trial["summary"]
    print(f"{summary['evaluation_id']}: {summary['status']}, {summary['counts']}")
    if summary["status"] != "complete":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
