"""Transactional case projection and paginated observation history for the private lab."""

from __future__ import annotations

import json

from .common import timestamp
from .run_review import LINKED_PARTS


class StaleEvidence(ValueError):
    """An evidence reference from an older run cannot prove a new observation."""


def _references(detail):
    yield from detail.get("discovery_evidence_refs", [])
    for check in detail.get("tests", []):
        if isinstance(check, dict) and check.get("evidence_ref"):
            yield check["evidence_ref"]


def _all_references(detail):
    yield from _references(detail)
    for name in LINKED_PARTS:
        if isinstance(detail.get(name), dict):
            yield from _references(detail[name])


def _linked_rules(detail):
    for name in LINKED_PARTS:
        for rule in detail.get(name, {}).get("rules", []):
            if not rule.get("same_cause_as"):
                yield rule


def initialize(db):
    # Run only once per existing lab database. Historical snapshots stay intact.
    db.executescript("""
        CREATE TABLE IF NOT EXISTS finding_events(
            id INTEGER PRIMARY KEY,
            finding_id TEXT NOT NULL,
            run_id TEXT NOT NULL,
            evidence TEXT NOT NULL,
            UNIQUE(finding_id, run_id)
        );
        CREATE INDEX IF NOT EXISTS events_history ON finding_events(finding_id, id DESC);
        CREATE TABLE IF NOT EXISTS inventory_history(path TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS accepted_evidence(
            evidence_ref TEXT PRIMARY KEY, run_id TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lab_migrations(name TEXT PRIMARY KEY);
    """)
    db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM lab_migrations WHERE name='history-v1'").fetchone():
        return
    previous = {}
    for run_id, revision, raw in db.execute(
        "SELECT run_id,revision,detail FROM runs WHERE status='completed' ORDER BY rowid"
    ):
        detail = json.loads(raw)
        remember_inventory(db, detail)
        references = list(_all_references(detail))
        for case in detail.get("findings") or [detail.get("finding")]:
            if not isinstance(case, dict) or not case.get("finding_id"):
                continue
            key = case["finding_id"]
            resolved = case.get("status") == "resolved"
            lifecycle = "resolved" if resolved else _lifecycle(previous.get(key))
            previous[key] = case
            event = {
                "run_id": run_id,
                "revision": revision,
                "lifecycle": lifecycle,
                "observed_at": case.get("resolved_at" if resolved else "confirmed_at"),
                "evidence_refs": case.get(
                    "retest_evidence_refs" if resolved else "evidence_refs", []
                ),
                "outcome": "secure" if resolved else "violation",
                # Do not retroactively certify a pre-gate observation.
                "accepted": detail.get("accepted"),
            }
            references.extend(event["evidence_refs"])
            _append(db, key, event)
        db.executemany(
            "INSERT OR IGNORE INTO accepted_evidence VALUES (?,?)",
            ((ref, run_id) for ref in references if isinstance(ref, str) and ref),
        )
    for key, raw in db.execute("SELECT finding_id,evidence FROM findings"):
        case = json.loads(raw)
        oldest = db.execute(
            "SELECT evidence FROM finding_events WHERE finding_id=? ORDER BY id LIMIT 1",
            (key,),
        ).fetchone()
        if not oldest:
            continue
        first = json.loads(oldest[0])
        if first.get("outcome") == "violation":
            case.update(
                first_run_id=first["run_id"],
                first_revision=first["revision"],
                original_evidence_refs=first["evidence_refs"],
                first_observed_at=first["observed_at"],
            )
        latest = json.loads(
            db.execute(
                "SELECT evidence FROM finding_events WHERE finding_id=? ORDER BY id DESC LIMIT 1",
                (key,),
            ).fetchone()[0]
        )
        case.update(
            last_observed_at=case.get("resolved_at") or case.get("confirmed_at"),
            latest_run_id=case.get("retest_run_id") or case.get("run_id"),
            lifecycle=latest["lifecycle"],
            history_source="legacy",
        )
        db.execute(
            "UPDATE findings SET evidence=? WHERE finding_id=?", (json.dumps(case), key)
        )
    db.execute("INSERT INTO lab_migrations(name) VALUES ('history-v1')")


def remember_inventory(db, detail):
    db.executemany(
        "INSERT OR IGNORE INTO inventory_history(path) VALUES (?)",
        (
            (item["path"],)
            for item in detail.get("inventory", [])
            if item.get("classification") == "active"
        ),
    )


def _lifecycle(previous):
    if not previous:
        return "new"
    return "reopened" if previous["status"] == "resolved" else "repeated"


def _append(db, key, event):
    db.execute(
        "INSERT INTO finding_events(finding_id,run_id,evidence) VALUES (?,?,?)",
        (key, event["run_id"], json.dumps(event)),
    )


def history(db, finding_id, before=None, limit=30):
    rows = db.execute(
        "SELECT id,evidence FROM finding_events WHERE finding_id=? AND id<? ORDER BY id DESC LIMIT ?",
        (finding_id, before if before is not None else 2**63 - 1, limit + 1),
    ).fetchall()
    return {
        "items": [{"id": row_id, **json.loads(raw)} for row_id, raw in rows[:limit]],
        "next_before": rows[limit - 1][0] if len(rows) > limit else None,
    }


def current_findings(db):
    # The catalogue is bounded. Only a small, indexed tail travels on each dashboard poll.
    db.execute("BEGIN")
    result = []
    for key, raw in db.execute(
        "SELECT finding_id,evidence FROM findings ORDER BY finding_id"
    ):
        item = json.loads(raw)
        item["history_count"] = db.execute(
            "SELECT COUNT(*) FROM finding_events WHERE finding_id=?", (key,)
        ).fetchone()[0]
        item["occurrences"] = history(db, key, limit=10)["items"]
        result.append(item)
    return result


def observations(rules, definitions, evidence):
    return [
        {
            "finding_id": row["finding_id"],
            "category": row["category"],
            "outcome": row["outcome"],
            "reason": row.get("reason"),
            "evidence_refs": [
                evidence[n] for n in definition["evidence"] if n in evidence
            ],
        }
        for row, definition in zip(rules, definitions, strict=True)
    ]


def _event(detail, observation, lifecycle, at, accepted):
    return {
        "run_id": detail["run_id"],
        "revision": detail["revision"],
        "observed_at": at,
        "lifecycle": lifecycle,
        "outcome": observation["outcome"],
        "evidence_refs": observation["evidence_refs"],
        "accepted": accepted,
    }


def log_review(db, detail):
    """An untrusted retest is visible in history but cannot mutate an accepted case."""
    for observation in [*detail.get("observations", []), *_linked_rules(detail)]:
        key = observation["finding_id"]
        if db.execute("SELECT 1 FROM findings WHERE finding_id=?", (key,)).fetchone():
            state = (
                "inconclusive"
                if observation["outcome"] == "inconclusive"
                else "under_review"
            )
            _append(db, key, _event(detail, observation, state, timestamp(), False))


def apply_accepted(db, detail):
    """Only called inside the same transaction as the completed run snapshot."""
    if not (
        detail["execution_complete"]
        and detail["evidence_complete"]
        and detail["audit_integrity"] == "valid"
        and detail["receipt_reconciliation"]["matched"]
    ):
        raise ValueError("cannot accept incomplete evidence")
    changed = []
    run_id, revision = detail["run_id"], detail["revision"]
    # This insert and all case mutations share a transaction. A duplicate from
    # any prior accepted run aborts even if the last case used different refs.
    for ref in _all_references(detail):
        result = db.execute(
            "INSERT INTO accepted_evidence VALUES (?,?) ON CONFLICT(evidence_ref) DO NOTHING",
            (ref, run_id),
        )
        if result.rowcount != 1:
            raise StaleEvidence
    fixed = zip(detail["rules"], detail["observations"], strict=True)
    linked = ((row, row) for row in _linked_rules(detail))
    for row, observation in [*fixed, *linked]:
        key = row["finding_id"]
        prior = db.execute(
            "SELECT evidence FROM findings WHERE finding_id=?", (key,)
        ).fetchone()
        previous = json.loads(prior[0]) if prior else None
        refs = observation["evidence_refs"]
        at = row.get("observed_at") or timestamp()
        if row["outcome"] == "violation":
            lifecycle = _lifecycle(previous)
            first = previous or {}
            case = {
                **{
                    k: v
                    for k, v in row.items()
                    if k not in ("checks", "outcome", "reason")
                },
                "status": "open",
                "revision": revision,
                "run_id": run_id,
                "evidence_refs": refs,
                "confirmed_at": at,
                "observed_reason": row.get("observed_reason", row.get("reason")),
                "first_run_id": first.get("first_run_id", first.get("run_id", run_id)),
                "first_revision": first.get(
                    "first_revision", first.get("revision", revision)
                ),
                "first_observed_at": first.get(
                    "first_observed_at", first.get("confirmed_at", at)
                ),
                "original_evidence_refs": first.get(
                    "original_evidence_refs", first.get("evidence_refs", refs)
                ),
            }
            # A decision authorizes this observation only. Retain the prior journal
            # on repeats and reopenings without carrying forward the approval.
            case["review"] = {
                "status": "waiting"
                if row["severity"] in ("high", "critical")
                else "not_required",
                "history": first.get("review", {}).get("history", []),
            }
            detail["timestamps"]["T5"] = min(at, detail["timestamps"].get("T5", at))
        elif row["outcome"] == "secure":
            if not previous or previous["status"] != "open":
                continue
            if (
                not refs
                or set(refs).intersection(previous.get("evidence_refs", []))
                or previous["run_id"] == run_id
            ):
                raise ValueError("retest lacks fresh evidence")
            lifecycle = "resolved"
            case = {
                **previous,
                "status": "resolved",
                "retest_run_id": run_id,
                "retest_revision": revision,
                "retest_evidence_refs": refs,
                "retest_reason": row.get("reason"),
                "resolved_at": at,
            }
            detail["timestamps"]["T7"] = at
        else:
            raise ValueError("unresolved rule")
        case.update(lifecycle=lifecycle, last_observed_at=at, latest_run_id=run_id)
        _append(db, key, _event(detail, observation, lifecycle, at, True))
        db.execute(
            """INSERT INTO findings VALUES (?,?,?,?,?,?)
               ON CONFLICT(finding_id) DO UPDATE SET status=excluded.status,
               last_revision=excluded.last_revision, evidence=excluded.evidence""",
            (
                key,
                row["category"],
                case["status"],
                case["first_revision"],
                revision,
                json.dumps(case),
            ),
        )
        changed.append(case)
    detail["findings"] = changed
    detail["finding"] = next(
        (case for case in changed if case["status"] == "open"),
        changed[0] if changed else None,
    )
    remember_inventory(db, detail)
