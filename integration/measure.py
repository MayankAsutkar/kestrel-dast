"""Bounded local orchestration timings. Fixture workload, not a DAST benchmark."""

import asyncio
import json
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for component in ("controller", "discovery", "verification", "warden", "product"):
    sys.path.insert(0, str(ROOT / "components" / component))
sys.path.insert(0, str(ROOT / "integration/tests"))
from controller.orchestration import Orchestrator
from test_compatibility import LIMITS, TARGET
from test_orchestration_v4 import RecordingPeers


async def measure():
    trials = []
    for index in range(5):
        peers = RecordingPeers()
        with tempfile.TemporaryDirectory() as directory:
            scheduler = Orchestrator(Path(directory) / "state.sqlite3", peers)
            row = {"trial": index + 1}
            cpu_start = time.process_time()
            try:
                for revision in ("v1", "v2"):
                    event = (
                        None
                        if revision == "v1"
                        else {
                            "event_id": f"fixture-deploy-{index}",
                            "target_ref": TARGET["target_ref"],
                            "revision": "v2",
                            "previous_revision": "v1",
                            "observed_at": "2026-12-06T00:00:00Z",
                            "source": "deploy",
                            "source_verified": True,
                            "affected_refs": [],
                            "evidence_refs": [],
                        }
                    )
                    run = scheduler.create_run(
                        {**TARGET, "revision": revision},
                        LIMITS,
                        revision,
                        "operator",
                        event=event,
                    )
                    count = len(peers.calls)
                    start = time.perf_counter()
                    await scheduler.advance(run["run_id"])
                    row[revision] = {
                        "wall_ms": round((time.perf_counter() - start) * 1000, 3),
                        "peer_calls": len(peers.calls) - count,
                        "status": scheduler.get_run(run["run_id"])["status"],
                    }
                    if not (row[revision]["status"] == "completed"):
                        raise ValueError("synthetic run did not complete")
                row["cpu_seconds"] = round(time.process_time() - cpu_start, 4)
                replay = scheduler.create_run(
                    {**TARGET, "revision": "v2"}, LIMITS, "v2", "operator", event=event
                )
                count = len(peers.calls)
                await scheduler.advance(replay["run_id"])
                row["duplicate_additional_peer_calls"] = len(peers.calls) - count
                if not (
                    replay["run_id"] == run["run_id"]
                    and row["duplicate_additional_peer_calls"] == 0
                ):
                    raise ValueError(
                        "replay changed run identity or repeated a peer call"
                    )
            finally:
                await peers.client.aclose()
            trials.append(row)
    report = {
        "provenance": "non-forwarding fixture peers, actual controller/SQLite execution",
        "platform": platform.platform(),
        "python": sys.version,
        "trials": trials,
        "median_full_fixture_ms": statistics.median(
            row["v1"]["wall_ms"] for row in trials
        ),
        "median_changed_fixture_ms": statistics.median(
            row["v2"]["wall_ms"] for row in trials
        ),
        "real_provider_calls": 0,
        "paid_cost": "not incurred; no provider dispatch",
        "local_compute_cost": "unpriced: existing workstation, no measured electricity/allocation rate",
        "cost_per_verified_finding": None,
        "limitation": "Fixture impact is unknown, so work is not pruned. No live full-vs-targeted speedup or true-finding claim.",
    }
    destination = ROOT / "components/controller/evidence/v4-measurements.json"
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {key: value for key, value in report.items() if key != "trials"}, indent=2
        )
    )


if __name__ == "__main__":
    asyncio.run(measure())
