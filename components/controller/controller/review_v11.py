"""Inactive offline Controller consumer. No execute method or runtime import."""

import json
import sqlite3

from contracts.review_v11 import canonical

from .orchestration import GraphSnapshot, ImpactSet


class CandidateController:
    def __init__(self, path, discovery, bearer):
        self.path, self.discovery, self.bearer = str(path), discovery, bearer
        with sqlite3.connect(self.path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS candidate_inventory (run_id TEXT PRIMARY KEY, target_ref TEXT NOT NULL, body TEXT NOT NULL, impact TEXT NOT NULL)"
            )

    def refresh(self, *, run_id, target_ref):
        graph = GraphSnapshot.model_validate(
            self.discovery.refresh(self.bearer, run_id=run_id, target_ref=target_ref)
        )
        if graph.target_ref != target_ref:
            raise ValueError("cross-target snapshot")
        impact = ImpactSet.model_validate(
            self.discovery.impact(
                self.bearer,
                run_id=run_id,
                target_ref=target_ref,
                snapshot_ref=graph.snapshot_ref,
                previous_snapshot_ref=None,
            )
        )
        with sqlite3.connect(self.path) as db:
            db.execute(
                "INSERT OR REPLACE INTO candidate_inventory VALUES (?,?,?,?)",
                (
                    run_id,
                    target_ref,
                    canonical(graph.model_dump()).decode(),
                    canonical(impact.model_dump()).decode(),
                ),
            )
        return graph

    def inventory(self, *, run_id, target_ref):
        with sqlite3.connect(self.path) as db:
            row = db.execute(
                "SELECT body FROM candidate_inventory WHERE run_id=? AND target_ref=?",
                (run_id, target_ref),
            ).fetchone()
        if row is None:
            raise ValueError("inventory unavailable")
        return GraphSnapshot.model_validate(json.loads(row[0])).model_dump()

    async def refresh_via_transport(self, client, *, run_id, target_ref):
        graph = GraphSnapshot.model_validate(
            await client.call("refresh", {"run_id": run_id, "target_ref": target_ref})
        )
        if graph.target_ref != target_ref:
            raise ValueError("cross-target snapshot")
        impact = ImpactSet.model_validate(
            await client.call(
                "impact",
                {
                    "run_id": run_id,
                    "target_ref": target_ref,
                    "snapshot_ref": graph.snapshot_ref,
                    "previous_snapshot_ref": None,
                },
            )
        )
        if impact.snapshot_ref != graph.snapshot_ref or impact.target_ref != target_ref:
            raise ValueError("impact binding mismatch")
        with sqlite3.connect(self.path) as db:
            db.execute(
                "INSERT OR REPLACE INTO candidate_inventory VALUES (?,?,?,?)",
                (
                    run_id,
                    target_ref,
                    canonical(graph.model_dump()).decode(),
                    canonical(impact.model_dump()).decode(),
                ),
            )
        return graph
