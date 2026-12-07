"""Local SQLite state; no shared component tables."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from . import retest, triage
from .core import Binding, FixtureEvidence, Verdict, verify
from .policy import SCHEMA, FixtureReview


class UnknownEvidenceSchema(ValueError):
    pass


class Repository:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise ValueError("Unsupported Verification database version")
            if str(self.path) != ":memory:":
                db.execute("PRAGMA journal_mode = WAL")
                db.execute("PRAGMA synchronous = NORMAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS fixture_reviews (run_id TEXT PRIMARY KEY, body TEXT NOT NULL,
                  active INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS p1_mock_reviews (run_id TEXT PRIMARY KEY, body TEXT NOT NULL,
                  active INTEGER NOT NULL DEFAULT 1);
                CREATE INDEX IF NOT EXISTS review_retest_scope ON fixture_reviews(
                    json_extract(body,'$.retest_finding_id'), json_extract(body,'$.target_ref'),
                    json_extract(body,'$.revision'), json_extract(body,'$.snapshot_ref')) WHERE active=1;
                CREATE TABLE IF NOT EXISTS run_plans (run_id TEXT, plan_id TEXT UNIQUE, PRIMARY KEY(run_id, plan_id));
                CREATE TABLE IF NOT EXISTS plans (id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS fixtures (id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS findings (id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS history (id TEXT, revision TEXT, body TEXT,
                  PRIMARY KEY(id, revision));
                CREATE TABLE IF NOT EXISTS requests (operation TEXT, key TEXT, digest TEXT, response TEXT,
                  PRIMARY KEY(operation,key));
                PRAGMA user_version=1;
            """)
            triage.install_schema(db)
            retest.install_schema(db)
            db.execute(
                "CREATE INDEX IF NOT EXISTS retest_plans_by_finding ON retest_plans(finding_id)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS triage_decisions_by_rev ON triage_decisions(revision)"
            )

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def available(self):
        # Readiness must not create a missing database on a GET.
        uri = Path(self.path).resolve().as_uri() + "?mode=ro"
        try:
            with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
                db.execute("SELECT plan_id FROM retest_results LIMIT 0")
            return True
        except sqlite3.Error:
            return False

    def install_review(self, review: FixtureReview):
        """Trusted local fixture provisioning only. No HTTP route can write reviews."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT body FROM fixture_reviews WHERE run_id=?", (review.run_id,)
            ).fetchone()
            if old:
                if FixtureReview.model_validate_json(old[0]) != review:
                    raise ValueError("fixture review is immutable")
                return
            db.execute(
                "INSERT INTO fixture_reviews(run_id,body) VALUES (?,?)",
                (review.run_id, review.model_dump_json()),
            )

    def revoke(self, run_id):
        with self.connect() as db:
            db.execute("UPDATE fixture_reviews SET active=0 WHERE run_id=?", (run_id,))
            db.execute("UPDATE p1_mock_reviews SET active=0 WHERE run_id=?", (run_id,))

    def review(self, db, run_id):
        row = db.execute(
            "SELECT body FROM fixture_reviews WHERE run_id=? AND active=1", (run_id,)
        ).fetchone()
        return FixtureReview.model_validate_json(row[0]) if row else None

    def retest_reviews(self, db, finding_id, target, revision, snapshot):
        rows = db.execute(
            """SELECT body FROM fixture_reviews WHERE active=1
                              AND json_extract(body,'$.retest_finding_id')=?
                              AND json_extract(body,'$.target_ref')=?
                              AND json_extract(body,'$.revision')=?
                              AND json_extract(body,'$.snapshot_ref')=?""",
            (finding_id, target, revision, snapshot),
        )
        return [FixtureReview.model_validate_json(row[0]) for row in rows]

    def save_binding(self, db, binding):
        old = self.binding(db, binding.plan.plan_id)
        if old and old.canonical() != binding.canonical():
            raise ValueError("conflicting plan binding")
        if old is None:
            db.execute(
                "INSERT INTO plans VALUES (?,?)",
                (binding.plan.plan_id, binding.model_dump_json()),
            )

    def store_plans(self, db, result, bindings, limits):
        """Charge each distinct fixture plan once across requests in this run."""
        if not bindings:
            return result
        run_id = bindings[0].run_id
        existing = {
            row[0]
            for row in db.execute(
                "SELECT plan_id FROM run_plans WHERE run_id=?", (run_id,)
            )
        }
        cap = min(limits.max_steps, limits.max_requests, 20)
        candidate_bindings = []
        planned_new = 0
        for binding in bindings:
            plan_id = binding.plan.plan_id
            if plan_id not in existing:
                if len(existing) + planned_new >= cap:
                    continue
                planned_new += 1
            candidate_bindings.append(binding)

        if candidate_bindings:
            plan_ids = list(dict.fromkeys(b.plan.plan_id for b in candidate_bindings))
            placeholders = ",".join("?" for _ in plan_ids)
            stored_rows = {
                row[0]: row[1]
                for row in db.execute(
                    f"SELECT id, body FROM plans WHERE id IN ({placeholders})",
                    plan_ids,
                )
            }
            new_plans = []
            seen_new_plans: set[str] = set()
            for binding in candidate_bindings:
                plan_id = binding.plan.plan_id
                raw_old = stored_rows.get(plan_id)
                if raw_old is not None:
                    parsed_old = json.loads(raw_old)
                    if "plan_digest" in parsed_old:
                        if parsed_old.get("binding_version") == "p1-mock-1":
                            from .invariants_p1 import P1Binding

                            old = P1Binding.model_validate(parsed_old)
                        else:
                            old = Binding.model_validate(parsed_old)
                        if old.canonical() != binding.canonical():
                            raise ValueError("conflicting plan binding")
                elif plan_id not in seen_new_plans:
                    seen_new_plans.add(plan_id)
                    new_plans.append((plan_id, binding.model_dump_json()))
            if new_plans:
                db.executemany("INSERT INTO plans VALUES (?,?)", new_plans)
            seen_run_plans: set[str] = set()
            new_run_plans = []
            for binding in candidate_bindings:
                pid = binding.plan.plan_id
                if pid not in existing and pid not in seen_run_plans:
                    seen_run_plans.add(pid)
                    new_run_plans.append((run_id, pid))
            if new_run_plans:
                db.executemany("INSERT INTO run_plans VALUES (?,?)", new_run_plans)
                existing.update(pid for _, pid in new_run_plans)

        kept = [binding.plan.model_dump() for binding in candidate_bindings]
        reasons = list(result["reason_codes"])
        if len(kept) < len(bindings) and "budget_exhausted" not in reasons:
            reasons.append("budget_exhausted")
        return {**result, "plans": kept, "reason_codes": reasons}

    def install_p1_review(self, review):
        """Trusted local P1 mock review provisioning only."""
        from .invariants_p1 import MockP1Review

        if not isinstance(review, MockP1Review):
            raise TypeError("MockP1Review instance required")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT body FROM p1_mock_reviews WHERE run_id=?", (review.run_id,)
            ).fetchone()
            if old:
                if MockP1Review.model_validate_json(old[0]) != review:
                    raise ValueError("p1 mock review is immutable")
                return
            db.execute(
                "INSERT INTO p1_mock_reviews(run_id,body) VALUES (?,?)",
                (review.run_id, review.model_dump_json()),
            )

    def p1_review(self, db, run_id):
        from .invariants_p1 import MockP1Review

        row = db.execute(
            "SELECT body FROM p1_mock_reviews WHERE run_id=? AND active=1", (run_id,)
        ).fetchone()
        return MockP1Review.model_validate_json(row[0]) if row else None

    def p1_binding(self, db, key):
        from .invariants_p1 import P1Binding

        row = db.execute("SELECT body FROM plans WHERE id=?", (key,)).fetchone()
        if row is None:
            return None
        parsed = json.loads(row[0])
        if parsed.get("binding_version") != "p1-mock-1":
            return None
        return P1Binding.model_validate(parsed)

    def active_p1_binding(self, db, key):
        binding = self.p1_binding(db, key)
        if binding and binding.current(
            self.p1_review(db, binding.run_id), datetime.now(UTC)
        ):
            return binding
        return None

    def add_p1_fixture(self, item):
        from .invariants_p1 import P1FixtureEvidence

        if (
            not isinstance(item, P1FixtureEvidence)
            or item.record.source != "test_fixture"
        ):
            raise ValueError("mock fixture source required")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT body FROM fixtures WHERE id=?", (item.record.evidence_ref,)
            ).fetchone()
            if row:
                if json.loads(row[0]) != item.model_dump(mode="json"):
                    raise ValueError("fixture evidence references are immutable")
                return
            db.execute(
                "INSERT INTO fixtures VALUES (?,?)",
                (item.record.evidence_ref, item.model_dump_json()),
            )

    def assess_p1(self, db, payload, binding):
        from .invariants_p1 import P1_SCHEMAS, P1FixtureEvidence, verify_p1

        if not payload.evidence_refs:
            return verify_p1(payload, binding, [])
        unique_refs = list(dict.fromkeys(payload.evidence_refs))
        placeholders = ",".join("?" for _ in unique_refs)
        rows = {
            row[0]: row[1]
            for row in db.execute(
                f"SELECT id, body FROM fixtures WHERE id IN ({placeholders})",
                unique_refs,
            )
        }
        items = []
        try:
            for ref in payload.evidence_refs:
                raw = rows.get(ref)
                if raw is None:
                    continue
                stored = json.loads(raw)
                if (
                    isinstance(stored, dict)
                    and isinstance(stored.get("measurement"), dict)
                    and stored["measurement"].get("schema_ref") not in P1_SCHEMAS
                ):
                    return Verdict("inconclusive", "unsupported_evidence_schema")
                items.append(P1FixtureEvidence.model_validate(stored))
        except (ValidationError, json.JSONDecodeError):
            return Verdict("inconclusive", "invalid_evidence")
        return verify_p1(payload, binding, items)

    def binding(self, db, key):
        row = db.execute("SELECT body FROM plans WHERE id=?", (key,)).fetchone()
        if row is None:
            return None
        parsed = json.loads(row[0])
        # Historical starter rows and opt-in P1 bindings are excluded from P0 Binding lookups.
        if "plan_digest" not in parsed or parsed.get("binding_version") == "p1-mock-1":
            return None
        return Binding.model_validate(parsed)

    def active_binding(self, db, key):
        binding = self.binding(db, key)
        if binding and binding.current(
            self.review(db, binding.run_id), datetime.now(UTC)
        ):
            return binding
        return None

    def add_fixture(self, item: FixtureEvidence):
        # Local test harness only; deliberately no HTTP upload endpoint.
        if item.record.source != "test_fixture":
            raise ValueError("fixture source required")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT body FROM fixtures WHERE id=?", (item.record.evidence_ref,)
            ).fetchone()
            if row:
                if json.loads(row[0]) != item.model_dump(mode="json"):
                    raise ValueError("fixture evidence references are immutable")
                return
            db.execute(
                "INSERT INTO fixtures VALUES (?,?)",
                (item.record.evidence_ref, item.model_dump_json()),
            )

    def evidence(self, db, refs):
        if not refs:
            return []
        unique_refs = list(dict.fromkeys(refs))
        placeholders = ",".join("?" for _ in unique_refs)
        rows = {
            row[0]: row[1]
            for row in db.execute(
                f"SELECT id, body FROM fixtures WHERE id IN ({placeholders})",
                unique_refs,
            )
        }
        records = []
        for ref in refs:
            raw = rows.get(ref)
            if raw is not None:
                stored = json.loads(raw)
                if (
                    isinstance(stored, dict)
                    and isinstance(stored.get("measurement"), dict)
                    and stored["measurement"].get("schema_ref") != SCHEMA
                ):
                    raise UnknownEvidenceSchema()
                records.append(FixtureEvidence.model_validate(stored))
        return records

    def assess(self, db, payload, binding, *, evidence_loader=None):
        try:
            items = (
                evidence_loader(payload.evidence_refs)
                if evidence_loader is not None
                else self.evidence(db, payload.evidence_refs)
            )
        except UnknownEvidenceSchema:
            return Verdict("inconclusive", "unsupported_evidence_schema")
        except (ValidationError, json.JSONDecodeError):
            return Verdict("inconclusive", "invalid_evidence")
        return verify(payload, binding, items)

    def get_finding(self, db, key):
        head = triage.current_head(db, key)
        return head.finding if head else None

    def active_any_binding(self, db, key, *, allow_p1: bool = False):
        binding = self.active_binding(db, key)
        if binding is not None or not allow_p1:
            return binding
        return self.active_p1_binding(db, key)

    def authorized_head(self, db, key, *, allow_p1: bool = False):
        head = triage.current_head(db, key)
        if head is None:
            return None, None
        binding = self.active_any_binding(db, head.plan_id, allow_p1=allow_p1)
        if binding is None:
            return None, None
        return head, binding

    def authorized_read(self, db, key):
        head, _ = self.authorized_head(db, key)
        return head.finding if head else None
