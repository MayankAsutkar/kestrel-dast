"""Synthetic approval checkpoint/restart tests; no target network traffic."""

import asyncio
import json
import sqlite3
from contextlib import closing

import pytest

from controller.orchestration import OrchestrationError, Orchestrator
from controller.peers import PeerClient


def setup(tmp_path):
    path = str(tmp_path / "controller.sqlite")
    peer_path = str(tmp_path / "fixture.sqlite")
    peer = PeerClient("standalone", scenario="pending")
    peer.attach_fixture_storage(peer_path)
    scheduler = Orchestrator(path, peer)
    target = {
        "target_ref": "lab",
        "policy_ref": "policy",
        "revision": "rev",
        "identity_refs": ["actor"],
        "expires_at": "2099-01-01T00:00:00Z",
        "environment": "synthetic_lab",
        "authorized": True,
    }
    limits = {
        "limits_ref": "limits",
        "deadline_at": "2099-01-01T00:00:00Z",
        "max_steps": 20,
        "max_requests": 20,
        "max_retries": 0,
        "max_model_calls": 0,
        "max_cost_minor": 0,
        "currency": "USD",
    }
    run_id = scheduler.create_run(target, limits, "run", "operator")["run_id"]
    return path, peer_path, peer, scheduler, run_id


def test_pending_approval_survives_restart_and_resumes_once(tmp_path):
    async def exercise():
        path, peer_path, peer, scheduler, run_id = setup(tmp_path)
        await scheduler.advance(run_id)
        assert scheduler.get_run(run_id)["status"] == "awaiting_approval"
        await peer.aclose()
        peer = PeerClient("standalone", scenario="pending")
        peer.attach_fixture_storage(peer_path)
        scheduler = Orchestrator(path, peer)
        items = (await peer.call("warden", "GET", f"/v1/runs/{run_id}/approvals"))[
            "items"
        ]
        assert len(items) == 1
        pending = items[0]
        decision = await peer.call(
            "warden",
            "POST",
            f"/v1/approvals/{pending['approval_id']}/decision",
            {
                "decision": "approve",
                "plan_digest": pending["plan_digest"],
                "reason_code": "test",
            },
            idempotency_key="review",
            reviewer_ref="reviewer",
        )
        with pytest.raises(OrchestrationError):
            scheduler.resume_after_approval(
                run_id, {**decision, "plan_digest": "0" * 64}
            )
        scheduler.resume_after_approval(run_id, decision)
        scheduler.resume_after_approval(run_id, decision)
        await scheduler.advance(run_id)
        assert scheduler.get_run(run_id)["status"] == "completed"
        scheduler.resume_after_approval(run_id, decision)
        await scheduler.advance(run_id)
        with closing(sqlite3.connect(path)) as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM controller_operations WHERE run_id=?",
                    (run_id,),
                ).fetchone()[0]
                == 1
            )
            state = json.loads(
                db.execute(
                    "SELECT state_json FROM controller_approval_checkpoints WHERE run_id=?",
                    (run_id,),
                ).fetchone()[0]
            )
            assert state["requests"] == 3
        await peer.aclose()

    asyncio.run(exercise())


def test_denied_or_halted_approval_never_resumes(tmp_path):
    async def exercise():
        _, _, peer, scheduler, run_id = setup(tmp_path)
        await scheduler.advance(run_id)
        pending = (await peer.call("warden", "GET", f"/v1/runs/{run_id}/approvals"))[
            "items"
        ][0]
        decision = await peer.call(
            "warden",
            "POST",
            f"/v1/approvals/{pending['approval_id']}/decision",
            {
                "decision": "deny",
                "plan_digest": pending["plan_digest"],
                "reason_code": "test",
            },
            idempotency_key="deny",
            reviewer_ref="reviewer",
        )
        scheduler.resume_after_approval(run_id, decision)
        assert scheduler.get_run(run_id)["status"] == "denied"
        await scheduler.advance(run_id)
        assert scheduler.get_run(run_id)["status"] == "denied"
        await peer.aclose()

    asyncio.run(exercise())


def test_halt_while_waiting_for_approval_prevents_execution(tmp_path):
    async def exercise():
        _, _, peer, scheduler, run_id = setup(tmp_path)
        await scheduler.advance(run_id)
        pending = (await peer.call("warden", "GET", f"/v1/runs/{run_id}/approvals"))[
            "items"
        ][0]
        halted = await scheduler.halt(run_id, "operator_halt", "halt", "operator")
        assert halted["status"] == "halted"
        decision = await peer.call(
            "warden",
            "POST",
            f"/v1/approvals/{pending['approval_id']}/decision",
            {
                "decision": "approve",
                "plan_digest": pending["plan_digest"],
                "reason_code": "late",
            },
            idempotency_key="late",
            reviewer_ref="reviewer",
        )
        with pytest.raises(OrchestrationError, match="stale or mismatched"):
            scheduler.resume_after_approval(run_id, decision)
        await scheduler.advance(run_id)
        assert scheduler.get_run(run_id)["status"] == "halted"
        with closing(sqlite3.connect(scheduler.path)) as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM controller_operations WHERE run_id=?",
                    (run_id,),
                ).fetchone()[0]
                == 0
            )
        await peer.aclose()

    asyncio.run(exercise())
