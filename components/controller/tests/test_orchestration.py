import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from controller.orchestration import OrchestrationError, Orchestrator
from controller.peers import PeerClient


def future():
    return (datetime.now(UTC) + timedelta(hours=1)).isoformat()


class SyntheticPeers:
    def __init__(self, execute_error=False, decision="allowed"):
        self.calls = []
        self.execute_error = execute_error
        self.decision = decision

    async def call(self, service, method, path, data=None, idempotency_key=None):
        self.calls.append((service, path, idempotency_key))
        if path.endswith("/discover"):
            return {
                "snapshot_ref": "snap",
                "target_ref": "target",
                "revision": "rev1",
                "created_at": future(),
                "endpoints": [],
                "nodes": [],
                "edges": [],
                "capability_refs": [],
                "observation_refs": [],
            }
        if path.endswith("/plan"):
            return {
                "plans": [
                    {
                        "schema_version": "1.0",
                        "plan_id": "plan",
                        "target_ref": "target",
                        "snapshot_ref": "snap",
                        "policy_ref": "policy",
                        "invariant_ref": "invariant",
                        "capability_ref": "capability",
                        "fixture_ref": "fixture",
                        "oracle_ref": "oracle",
                        "limits_ref": "limits",
                        "expires_at": future(),
                        "evidence_requirements_ref": "schema",
                    }
                ],
                "unsupported_refs": [],
                "reason_codes": [],
            }
        if path.endswith("/authorize"):
            return {
                "decision_id": "decision",
                "plan_id": "plan",
                "plan_digest": "a" * 64,
                "status": self.decision,
                "allowed": self.decision == "allowed",
                "reason_code": "fixture",
                "audit_ref": "audit",
                "evaluated_at": future(),
            }
        if path.endswith("/approvals"):
            return {
                "items": [
                    {
                        "approval_id": "fixture-approval",
                        "plan_digest": "a" * 64,
                        "target_ref": "target",
                        "policy_ref": "policy",
                        "expires_at": future(),
                        "status": "awaiting_approval",
                    }
                ],
                "next_cursor": None,
            }
        if path.endswith("/execute"):
            if self.execute_error:
                raise TimeoutError()
            return {
                "status": "completed",
                "reason_code": "fixture",
                "evidence_refs": ["fixture-evidence"],
                "audit_refs": ["audit"],
            }
        if path.endswith("/verify"):
            return {
                "finding": {
                    "finding_id": "fixture-finding",
                    "fingerprint": "fp",
                    "target_ref": "target",
                    "revision": "rev1",
                    "invariant_ref": "invariant",
                    "title": "fixture",
                    "status": "inconclusive",
                    "severity": "unknown",
                    "confidence": None,
                    "evidence_refs": ["fixture-evidence"],
                    "owner_ref": None,
                    "business_impact": "fixture",
                    "suggested_fix": "review",
                    "updated_at": future(),
                },
                "status": "inconclusive",
                "reason_code": "fixture",
            }
        if path.endswith("/halt"):
            return {"status": "halted", "halt_ref": "halt", "in_flight_count": 0}
        raise AssertionError(path)


class InvalidDecisionPeers(SyntheticPeers):
    async def call(self, service, method, path, data=None, idempotency_key=None):
        result = await super().call(service, method, path, data, idempotency_key)
        if path.endswith("/authorize"):
            result["plan_id"] = "other-plan"
        return result


class RetryableError(Exception):
    retryable = True


class RetryPeers(SyntheticPeers):
    def __init__(self):
        super().__init__()
        self.attempts = 0

    async def call(self, service, method, path, data=None, idempotency_key=None):
        if path.endswith("/discover"):
            self.attempts += 1
            if self.attempts == 1:
                raise RetryableError()
        return await super().call(service, method, path, data, idempotency_key)


class UncertainHaltPeers(SyntheticPeers):
    async def call(self, service, method, path, data=None, idempotency_key=None):
        result = await super().call(service, method, path, data, idempotency_key)
        if path.endswith("/halt"):
            result["in_flight_count"] = 1
        return result


class OrchestrationTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / ".tmp"
        root.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=root)
        self.path = str(Path(self.tmp.name) / "runs.sqlite")
        self.peers = SyntheticPeers()
        self.scheduler = Orchestrator(self.path, self.peers)
        self.target = {
            "target_ref": "target",
            "revision": "rev1",
            "policy_ref": "policy",
            "authorized": True,
            "identity_refs": ["id"],
            "expires_at": future(),
            "environment": "synthetic_lab",
        }
        self.limits = {
            "limits_ref": "limits",
            "deadline_at": future(),
            "max_steps": 8,
            "max_requests": 6,
            "max_retries": 0,
            "max_model_calls": 0,
            "max_cost_minor": 0,
            "currency": "USD",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def create(self):
        return self.scheduler.create_run(self.target, self.limits, "key", "user")

    def test_pipeline_persists_actual_events_and_idempotency(self):
        run_id = self.create()["run_id"]
        self.assertEqual(self.create()["run_id"], run_id)
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "completed")
        self.assertEqual(len(self.scheduler.findings(run_id)), 1)
        self.assertEqual(self.scheduler.snapshot(run_id)["snapshot_ref"], "snap")
        events = self.scheduler.list_events(run_id)["items"]
        self.assertEqual([x["seq"] for x in events], list(range(1, len(events) + 1)))
        self.assertTrue(any(x["source"] == "fixture" for x in events))
        self.assertEqual(events[0]["source"], "actual")
        calls = len(self.peers.calls)
        asyncio.run(self.scheduler.advance(run_id))
        self.scheduler.get_run(run_id)
        self.assertEqual(len(self.peers.calls), calls)
        changed = dict(self.limits, max_steps=9)
        with self.assertRaises(OrchestrationError):
            self.scheduler.create_run(self.target, changed, "key", "user")

    def test_pending_and_halt_prevent_execute(self):
        self.peers.decision = "awaiting_approval"
        run_id = self.create()["run_id"]
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "awaiting_approval")
        self.assertFalse(
            any(path.endswith("/execute") for _, path, _ in self.peers.calls)
        )

    def test_timeout_is_uncertain_and_never_replayed(self):
        self.peers.execute_error = True
        run_id = self.create()["run_id"]
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "uncertain")
        restarted = Orchestrator(self.path, self.peers)
        asyncio.run(restarted.advance(run_id))
        self.assertEqual(
            sum(path.endswith("/execute") for _, path, _ in self.peers.calls), 1
        )

    def test_stale_inflight_lease_requires_manual_recovery(self):
        run_id = self.create()["run_id"]
        db = sqlite3.connect(self.path)
        try:
            db.execute(
                "UPDATE controller_runs SET status='running',inflight=1 WHERE run_id=?",
                (run_id,),
            )
            db.execute(
                "UPDATE controller_jobs SET state='leased',lease_until='2000-01-01T00:00:00+00:00' WHERE run_id=?",
                (run_id,),
            )
            db.commit()
        finally:
            db.close()
        self.assertEqual(self.scheduler.recover_stale(), 1)
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "uncertain")
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.peers.calls, [])

    def test_stale_pre_execution_lease_requeues_once(self):
        run_id = self.create()["run_id"]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE controller_runs SET status='running' WHERE run_id=?", (run_id,)
            )
            db.execute(
                "UPDATE controller_jobs SET state='leased',lease_until='2000-01-01T00:00:00+00:00' WHERE run_id=?",
                (run_id,),
            )
        self.assertEqual(self.scheduler.recover_stale(), 1)
        self.assertEqual(self.scheduler.recover_stale(), 0)
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "pending")
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "completed")
        self.assertEqual(
            sum(path.endswith("/execute") for _, path, _ in self.peers.calls), 1
        )

    def test_stale_post_execution_lease_is_uncertain(self):
        run_id = self.create()["run_id"]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE controller_runs SET status='running',inflight=0 WHERE run_id=?",
                (run_id,),
            )
            db.execute(
                "UPDATE controller_jobs SET state='leased',lease_until='2000-01-01T00:00:00+00:00' WHERE run_id=?",
                (run_id,),
            )
            db.execute(
                "INSERT INTO controller_operations VALUES (?,?,?,?,?,?,'responded',NULL)",
                ("op", run_id, "{}", "id", "rev1", "execute-key"),
            )
        self.assertEqual(self.scheduler.recover_stale(), 1)
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "uncertain")
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.peers.calls, [])

    def test_halt_queued_job_prevents_dispatch(self):
        run_id = self.create()["run_id"]
        first = asyncio.run(
            self.scheduler.halt(run_id, "operator_halt", "halt-key", "user")
        )
        second = asyncio.run(
            self.scheduler.halt(run_id, "operator_halt", "halt-key", "user")
        )
        self.assertEqual(first, second)
        self.assertEqual(
            sum(path.endswith("/halt") for _, path, _ in self.peers.calls), 1
        )
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "halted")
        self.assertFalse(
            any(path.endswith("/execute") for _, path, _ in self.peers.calls)
        )

    def test_request_limit_stops_before_execution(self):
        self.limits["max_requests"] = 2
        run_id = self.create()["run_id"]
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "failed")
        self.assertFalse(
            any(path.endswith("/execute") for _, path, _ in self.peers.calls)
        )

    def test_invalid_decision_binding_prevents_execution(self):
        self.peers = InvalidDecisionPeers()
        self.scheduler = Orchestrator(self.path, self.peers)
        run_id = self.create()["run_id"]
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "failed")
        self.assertFalse(
            any(path.endswith("/execute") for _, path, _ in self.peers.calls)
        )

    def test_retryable_discovery_is_bounded_and_counts_request(self):
        self.peers = RetryPeers()
        self.scheduler = Orchestrator(self.path, self.peers)
        self.limits["max_retries"] = 1
        run_id = self.create()["run_id"]
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "completed")
        self.assertEqual(self.peers.attempts, 2)

    def test_current_target_revision_is_rechecked_before_dispatch(self):
        import json

        run_id = self.create()["run_id"]
        db = sqlite3.connect(self.path)
        try:
            db.execute(
                "CREATE TABLE targets (target_ref TEXT PRIMARY KEY, profile TEXT NOT NULL)"
            )
            db.execute(
                "INSERT INTO targets VALUES (?,?)",
                ("target", json.dumps(dict(self.target, revision="rev2"))),
            )
            db.commit()
        finally:
            db.close()
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "failed")
        self.assertEqual(self.peers.calls, [])

    def test_duplicate_deployment_cannot_create_second_job(self):
        event = {"event_id": "deploy", "target_ref": "target", "revision": "rev1"}
        first = self.scheduler.create_run(
            self.target, self.limits, "first", "user", event
        )
        second = self.scheduler.create_run(
            self.target, self.limits, "second", "other-user", event
        )
        self.assertEqual(first["run_id"], second["run_id"])
        with self.assertRaises(OrchestrationError):
            self.scheduler.create_run(
                self.target, dict(self.limits, max_steps=9), "third", "user", event
            )

    def test_warden_inflight_halt_is_uncertain(self):
        self.peers = UncertainHaltPeers()
        self.scheduler = Orchestrator(self.path, self.peers)
        run_id = self.create()["run_id"]
        response = asyncio.run(
            self.scheduler.halt(run_id, "operator_halt", "halt-key", "user")
        )
        self.assertEqual(response["status"], "uncertain")
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "uncertain")
        self.assertEqual(
            asyncio.run(
                self.scheduler.halt(run_id, "operator_halt", "halt-key", "user")
            ),
            response,
        )

    def test_step_limit_counts_peer_operations(self):
        self.limits["max_steps"] = 2
        run_id = self.create()["run_id"]
        asyncio.run(self.scheduler.advance(run_id))
        self.assertEqual(self.scheduler.get_run(run_id)["status"], "failed")
        self.assertEqual(len(self.peers.calls), 2)

    def test_complete_lifecycle_with_real_standalone_peer_client(self):
        async def run():
            client = PeerClient("standalone")
            scheduler = Orchestrator(self.path, client)
            run_id = scheduler.create_run(
                self.target, self.limits, "real-client", "user"
            )["run_id"]
            await scheduler.advance(run_id)
            self.assertEqual(scheduler.get_run(run_id)["status"], "completed")
            self.assertEqual(scheduler.findings(run_id)[0]["status"], "inconclusive")
            self.assertTrue(
                scheduler.findings(run_id)[0]["evidence_refs"][0].startswith("fixture-")
            )
            await client.aclose()

        asyncio.run(run())

    def test_retest_uses_fresh_revision_and_new_authorization(self):
        async def run():
            client = PeerClient("standalone")
            scheduler = Orchestrator(self.path, client)
            original_id = scheduler.create_run(
                self.target, self.limits, "original", "user"
            )["run_id"]
            await scheduler.advance(original_id)
            finding = scheduler.findings(original_id)[0]
            target2 = dict(self.target, revision="rev2")
            retest_id = scheduler.create_run(
                target2, self.limits, "retest", "user", original_finding=finding
            )["run_id"]
            await scheduler.advance(retest_id)
            self.assertEqual(scheduler.get_run(retest_id)["status"], "completed")
            self.assertEqual(scheduler.findings(retest_id), [])
            result = scheduler.retest_results(retest_id)[0]
            self.assertEqual(result["revision"], "rev2")
            self.assertEqual(result["finding_id"], finding["finding_id"])
            self.assertEqual(result["outcome"], "inconclusive")
            await client.aclose()

        asyncio.run(run())

    def test_retest_rejects_unrelated_fresh_evidence(self):
        class TamperedPeer:
            def __init__(self, delegate):
                self.delegate = delegate

            async def call(
                self, service, method, path, data=None, idempotency_key=None
            ):
                result = await self.delegate.call(
                    service, method, path, data, idempotency_key
                )
                if path == "/v1/retest-result":
                    result["outcome"] = "fixed"
                    result["evidence_refs"] = ["unrelated-evidence"]
                return result

        async def run():
            client = PeerClient("standalone")
            scheduler = Orchestrator(self.path, TamperedPeer(client))
            original_id = scheduler.create_run(
                self.target, self.limits, "original", "user"
            )["run_id"]
            await scheduler.advance(original_id)
            finding = scheduler.findings(original_id)[0]
            retest = scheduler.create_run(
                dict(self.target, revision="rev2"),
                self.limits,
                "retest",
                "user",
                original_finding=finding,
            )["run_id"]
            await scheduler.advance(retest)
            self.assertEqual(scheduler.get_run(retest)["status"], "failed")
            self.assertEqual(scheduler.retest_results(retest), [])
            await client.aclose()

        asyncio.run(run())
