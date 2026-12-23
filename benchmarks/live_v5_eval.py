"""Developer-controlled held-out fault combinations; labels never enter service containers."""

from __future__ import annotations

import json
import math
import secrets
import statistics
import subprocess
import time
import uuid

import httpx

from integration.live_lab.cli import ROOT
from integration.live_lab.docker_cli import SESSION_ROOT, active_session

CATEGORIES = {
    "access_control": "outcome",
    "business_logic": "business_outcome",
    "authentication": "auth_outcome",
    "data_exposure": "exposure_outcome",
    "api_hygiene": "hygiene_outcome",
    "injection": "injection_outcome",
    "server_side": "server_outcome",
}

PATCH = """import json,sys,urllib.request
from pathlib import Path
c=json.loads(Path("/run/secrets/runtime").read_text())
body=json.dumps({"faults":json.loads(sys.argv[1])}).encode()
req=urllib.request.Request("http://127.0.0.1:8199/__lab/benchmark",data=body,headers={"X-Observer-Token":c["LAB_OBSERVER_TOKEN"],"Content-Type":"application/json"})
with urllib.request.urlopen(req,timeout=5) as r: print(r.read().decode())"""


def percentile(values: list[float], pct: float) -> float | None:
    return sorted(values)[math.ceil(len(values) * pct) - 1] if values else None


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
    operator = json.loads((folder / "operator.json").read_text())["operator"]
    auth = {"Authorization": f"Bearer {operator}"}
    rng = secrets.SystemRandom()
    names = list(CATEGORIES)
    configurations = [[], names[:]] + [rng.sample(names, size) for size in (2, 4)]
    rng.shuffle(configurations)
    labels: list[dict] = []
    observations: list[dict] = []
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
            labels.extend(
                {
                    "revision": revision,
                    "category": category,
                    "expected": "violation" if category in faults else "secure",
                }
                for category in CATEGORIES
            )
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
            run_id = event.json()["run_id"]
            run = None
            for _ in range(150):
                runs = client.get("http://127.0.0.1:8112/runs", headers=auth)
                runs.raise_for_status()
                run = next(
                    (item for item in runs.json() if item["run_id"] == run_id), None
                )
                if run and run["status"] not in ("queued", "running"):
                    break
                time.sleep(0.2)
            if run is None or run["status"] != "completed":
                raise RuntimeError(
                    f"held-out run incomplete: {revision}: {run and run['status']}"
                )
            verified = run["detail"]["verification"]
            for category, field in CATEGORIES.items():
                observations.append(
                    {
                        "revision": revision,
                        "run_id": run_id,
                        "category": category,
                        "observed": verified[field],
                    }
                )
            print(f"configuration {index}/4: {revision}, {run_id}, {run['status']}")
    # Labels are host-only ignored files, never copied into the service image or sent to the detector.
    label_path = folder / "heldout.labels.json"
    observation_path = folder / "heldout.observations.json"
    label_path.write_text(json.dumps(labels, indent=2), encoding="utf-8")
    observation_path.write_text(json.dumps(observations, indent=2), encoding="utf-8")
    expected = {
        (item["revision"], item["category"]): item["expected"] for item in labels
    }
    counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "inconclusive": 0}
    for item in observations:
        actual = item["observed"]
        truth = expected[(item["revision"], item["category"])]
        if actual not in ("secure", "violation"):
            counts["inconclusive"] += 1
        elif actual == "violation" and truth == "violation":
            counts["tp"] += 1
        elif actual == "violation":
            counts["fp"] += 1
        elif truth == "violation":
            counts["fn"] += 1
        else:
            counts["tn"] += 1
    precision = (
        counts["tp"] / (counts["tp"] + counts["fp"])
        if counts["tp"] + counts["fp"]
        else None
    )
    recall = (
        counts["tp"] / (counts["tp"] + counts["fn"])
        if counts["tp"] + counts["fn"]
        else None
    )
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall
        else None
    )
    with httpx.Client(timeout=8, trust_env=False) as client:
        runs = client.get("http://127.0.0.1:8112/runs", headers=auth).json()
    evaluated = [item for item in runs if item["revision"].startswith("lab-bench-")]
    finding_latencies = [
        item["detail"]["metrics"]["change_to_finding_ms"]
        for item in evaluated
        if item["detail"]["metrics"]["change_to_finding_ms"] is not None
    ]
    report = {
        "kind": "developer_performed_heldout",
        "implementation_sha": commit,
        "session": session,
        "configurations": len(configurations),
        "cases": len(observations),
        "counts": counts,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "request_count": sum(
            item["detail"]["metrics"]["request_count"] for item in evaluated
        ),
        "verification_calls": sum(
            item["detail"]["metrics"]["verification_calls"] for item in evaluated
        ),
        "llm_calls": sum(item["detail"]["metrics"]["llm_calls"] for item in evaluated),
        "external_model_cost_minor": sum(
            item["detail"]["metrics"]["external_model_cost_minor"] for item in evaluated
        ),
        "finding_latency_ms": {
            "n": len(finding_latencies),
            "median": statistics.median(finding_latencies)
            if finding_latencies
            else None,
            "p95_nearest_rank": percentile(finding_latencies, 0.95),
        },
        "labels_path": label_path.name,
        "observations_path": observation_path.name,
        "limitations": [
            "Developer-owned labels; no independent evaluator",
            "Known synthetic application; randomized fault combinations only",
            "No unsupported or inconclusive cases in this binary score",
        ],
    }
    result_path = folder / "heldout.summary.json"
    result_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{result_path}: {counts}, precision={precision}, recall={recall}, f1={f1}")
    if counts["inconclusive"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
