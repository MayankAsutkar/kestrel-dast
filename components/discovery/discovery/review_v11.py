"""Inactive Discovery V1.1 candidate with a fixed reviewed observation source.

The deployed V1 FastAPI factory does not import this module. The observer is
injected once, so a request cannot supply an arbitrary URL or fixture corpus.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from contracts.review_v11 import (
    AuthenticatedRevisionEvent,
    ReviewedObservationBatch,
    ReviewedRunContext,
    RevisionEventInput,
    ScopedIdentityRegistry,
    canonical,
    digest,
)


class CandidateDiscovery:
    def __init__(
        self,
        database: str | Path,
        identities: ScopedIdentityRegistry,
        contexts: list[ReviewedRunContext],
        observer,
    ):
        if len({context.run_id for context in contexts}) != len(contexts):
            raise ValueError("duplicate reviewed run")
        self.database = str(database)
        self.identities = identities
        self.contexts = {context.run_id: context for context in contexts}
        self.observer = observer
        with sqlite3.connect(self.database) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS revision_events (event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, body TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS snapshots (snapshot_ref TEXT PRIMARY KEY, run_id TEXT NOT NULL, target_ref TEXT NOT NULL, revision TEXT NOT NULL, body TEXT NOT NULL)"
            )

    def _context(self, run_id: str, target_ref: str) -> ReviewedRunContext:
        context = self.contexts.get(run_id)
        if context is None or context.target_ref != target_ref:
            raise ValueError("unknown reviewed run")
        if datetime.fromisoformat(context.expires_at) <= datetime.now(timezone.utc):
            raise ValueError("reviewed run expired")
        return context

    def record_revision_event(
        self, bearer: str, value: dict
    ) -> AuthenticatedRevisionEvent:
        event = RevisionEventInput.model_validate(value)
        principal = self.identities.require(
            bearer, role="deployer", target_ref=event.target_ref, run_id=event.run_id
        )
        context = self._context(event.run_id, event.target_ref)
        if (
            event.event_id != context.revision_event_ref
            or event.revision != context.revision
        ):
            raise ValueError("event is not bound to reviewed revision")
        if datetime.fromisoformat(event.observed_at) > datetime.now(timezone.utc):
            raise ValueError("future deployment event")
        recorded = AuthenticatedRevisionEvent(
            **event.model_dump(), principal_id=principal.principal_id
        )
        encoded = canonical(recorded.model_dump()).decode()
        with sqlite3.connect(self.database) as db:
            row = db.execute(
                "SELECT body FROM revision_events WHERE event_id=?", (event.event_id,)
            ).fetchone()
            if row is not None and row[0] != encoded:
                raise ValueError("conflicting revision event")
            db.execute(
                "INSERT OR IGNORE INTO revision_events VALUES (?,?,?)",
                (event.event_id, event.run_id, encoded),
            )
        return recorded

    def refresh(self, bearer: str, *, run_id: str, target_ref: str) -> dict:
        self.identities.require(
            bearer, role="controller", target_ref=target_ref, run_id=run_id
        )
        context = self._context(run_id, target_ref)
        with sqlite3.connect(self.database) as db:
            event = db.execute(
                "SELECT body FROM revision_events WHERE event_id=? AND run_id=?",
                (context.revision_event_ref, run_id),
            ).fetchone()
        if event is None:
            raise ValueError("authenticated revision event required")
        # observer is a fixed injected Warden adapter, never a caller URL.
        batch = ReviewedObservationBatch.model_validate(self.observer.fetch(context))
        identities = set()
        evidence_refs = set()
        for item in batch.items:
            if (
                item.run_id != run_id
                or item.target_ref != target_ref
                or item.revision != context.revision
                or item.context_digest != context.binding_digest
                or item.identity_ref != context.identity_ref
                or item.policy_ref != context.policy_ref
                or item.policy_revision != context.policy_revision
                or item.limits_ref != context.limits_ref
                or item.observation_capability_ref != context.observation_capability_ref
                or item.source != "synthetic_fixture"
            ):
                raise ValueError("observation binding mismatch")
            if item.observation_id in identities or item.evidence_ref in evidence_refs:
                raise ValueError("duplicate observation or evidence")
            identities.add(item.observation_id)
            evidence_refs.add(item.evidence_ref)
        items = sorted(batch.items, key=lambda item: item.observation_id)
        grouped = defaultdict(list)
        for item in items:
            grouped[item.method, item.route_template].append(item)
        endpoints = []
        nodes = []
        for (method, route), group in sorted(grouped.items()):
            endpoint_ref = group[0].endpoint_ref
            if any(item.endpoint_ref != endpoint_ref for item in group):
                raise ValueError("conflicting endpoint identity")
            refs = sorted(item.evidence_ref for item in group)
            endpoints.append(
                {
                    "endpoint_ref": endpoint_ref,
                    "method": method,
                    "route_template": route,
                    "roles": [],
                    "first_seen": min(item.observed_at for item in group),
                    "last_seen": max(item.observed_at for item in group),
                    "sources": ["warden_review_candidate"],
                    "classification": "unknown",
                    "evidence_refs": refs,
                    "traffic_window_days": None,
                    "reachable": None,
                    "auth_exposure": "unknown",
                    "data_categories": [],
                    "version_risk": "unknown",
                    "owner_ref": None,
                    "recommendation": "Review access, ownership, traffic coverage and data classification.",
                }
            )
            nodes.append(
                {
                    "id": endpoint_ref,
                    "kind": "endpoint",
                    "evidence_refs": refs,
                    "confidence": None,
                }
            )
        snapshot_ref = "snapshot-" + digest(
            {
                "context": context.model_dump(),
                "observations": [item.model_dump() for item in items],
            }
        )
        result = {
            "snapshot_ref": snapshot_ref,
            "target_ref": target_ref,
            "revision": context.revision,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "endpoints": endpoints,
            "nodes": nodes,
            "edges": [],
            "capability_refs": [context.observation_capability_ref],
            "observation_refs": sorted(identities),
        }
        with sqlite3.connect(self.database) as db:
            existing = db.execute(
                "SELECT body FROM snapshots WHERE snapshot_ref=?", (snapshot_ref,)
            ).fetchone()
            if existing:
                return json.loads(existing[0])
            db.execute(
                "INSERT INTO snapshots VALUES (?,?,?,?,?)",
                (
                    snapshot_ref,
                    run_id,
                    target_ref,
                    context.revision,
                    canonical(result).decode(),
                ),
            )
        return result

    def snapshot(
        self, bearer: str, *, run_id: str, target_ref: str, snapshot_ref: str
    ) -> dict:
        self.identities.require(
            bearer, role="controller", target_ref=target_ref, run_id=run_id
        )
        with sqlite3.connect(self.database) as db:
            row = db.execute(
                "SELECT body FROM snapshots WHERE snapshot_ref=? AND run_id=? AND target_ref=?",
                (snapshot_ref, run_id, target_ref),
            ).fetchone()
        if row is None:
            raise ValueError("snapshot not found in scope")
        return json.loads(row[0])

    def impact(
        self,
        bearer: str,
        *,
        run_id: str,
        target_ref: str,
        snapshot_ref: str,
        previous_snapshot_ref: str | None,
        previous_run_id: str | None = None,
    ) -> dict:
        current = self.snapshot(
            bearer, run_id=run_id, target_ref=target_ref, snapshot_ref=snapshot_ref
        )
        previous = None
        if previous_snapshot_ref is not None:
            previous = self.snapshot(
                bearer,
                run_id=previous_run_id or run_id,
                target_ref=target_ref,
                snapshot_ref=previous_snapshot_ref,
            )
            if (
                previous["revision"] == current["revision"]
                and previous_snapshot_ref != snapshot_ref
            ):
                raise ValueError("ambiguous same-revision history")
            context = self._context(run_id, target_ref)
            with sqlite3.connect(self.database) as db:
                event = db.execute(
                    "SELECT body FROM revision_events WHERE event_id=? AND run_id=?",
                    (context.revision_event_ref, run_id),
                ).fetchone()
            if (
                event is None
                or json.loads(event[0])["previous_revision"] != previous["revision"]
            ):
                raise ValueError("previous revision is not authenticated history")
        before = (
            {item["endpoint_ref"]: item for item in previous["endpoints"]}
            if previous
            else {}
        )
        after = {item["endpoint_ref"]: item for item in current["endpoints"]}
        affected = (
            sorted(
                key
                for key in before.keys() | after.keys()
                if before.get(key) != after.get(key)
            )
            if previous
            else []
        )
        return {
            "target_ref": target_ref,
            "previous_snapshot_ref": previous_snapshot_ref,
            "snapshot_ref": snapshot_ref,
            "affected_refs": affected,
            "evidence_refs": sorted(
                {ref for item in current["endpoints"] for ref in item["evidence_refs"]}
            ),
            "completeness": "partial" if previous else "unknown",
        }
