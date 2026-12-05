"""Offline synthetic controller demonstration; no target or paid model calls."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from controller.api import create_app
from controller.budgets import BudgetGovernor
from controller.models import FixtureGateway, MeteredFixtureProvider
from controller.orchestration import Orchestrator
from controller.peers import PeerClient, PeerError
from controller.reconciliation import FixtureReconciler, canonical


async def main() -> None:
    root = Path(__file__).resolve().parents[1] / ".tmp"
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as state:
        limits = {
            "lab-limits": {
                "limits_ref": "lab-limits",
                "deadline_at": "2099-01-01T00:00:00Z",
                "max_steps": 30,
                "max_requests": 30,
                "max_retries": 1,
                "max_model_calls": 0,
                "max_cost_minor": 0,
                "currency": "USD",
            }
        }
        config = {
            "state_dir": state,
            "mode": "standalone",
            "identities": {
                "synthetic-token": {
                    "identity_ref": "demo-operator",
                    "roles": ["operator", "viewer", "deployer", "reviewer"],
                    "targets": ["synthetic-lab"],
                }
            },
            "limits": limits,
        }
        app = create_app(config)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://controller.local",
                headers={"Authorization": "Bearer synthetic-token"},
            ) as client,
        ):

            async def post(path, data, key):
                response = await client.post(
                    path,
                    headers={"Idempotency-Key": key},
                    json={"schema_version": "1.0", "request_id": key, "data": data},
                )
                if response.status_code >= 400:
                    raise RuntimeError(
                        f"{path}: {response.status_code} {response.text}"
                    )
                return response.json()["data"]

            health = (await client.get("/v1/health")).json()
            print("Standalone health:", json.dumps(health["data"]))
            target = {
                "target_ref": "synthetic-lab",
                "policy_ref": "fixture-policy",
                "revision": "v1",
                "identity_refs": ["fixture-identity"],
                "expires_at": "2099-01-01T00:00:00Z",
                "environment": "synthetic_lab",
                "authorized": True,
            }
            print("Target:", json.dumps(await post("/v1/targets", target, "target")))
            event = {
                "event_id": "synthetic-deploy",
                "target_ref": "synthetic-lab",
                "revision": "v2",
                "previous_revision": "v1",
                "observed_at": datetime.now(UTC).isoformat(),
                "source": "deploy",
                "source_verified": True,
                "affected_refs": [],
                "evidence_refs": [],
            }
            print(
                "Deploy:", json.dumps(await post("/v1/events/deploy", event, "deploy"))
            )
            duplicate = await post("/v1/events/deploy", event, "deploy-again")
            print("Duplicate deploy:", json.dumps(duplicate))
            if not duplicate["duplicate"]:
                raise RuntimeError("duplicate deployment was not detected")
            run = await post(
                "/v1/runs",
                {
                    "target_ref": "synthetic-lab",
                    "revision": "v2",
                    "limits_ref": "lab-limits",
                    "event_id": "synthetic-deploy",
                },
                "run",
            )
            run_id = run["run_id"]
            for _ in range(100):
                run = (await client.get(f"/v1/runs/{run_id}")).json()["data"]
                if run["status"] not in {"pending", "running"}:
                    break
                await asyncio.sleep(0.05)
            print("Run:", json.dumps(run))
            print(
                "Events:",
                json.dumps(
                    (await client.get(f"/v1/runs/{run_id}/events")).json()["data"]
                ),
            )
            findings = (await client.get(f"/v1/runs/{run_id}/findings")).json()["data"]
            print("Fixture findings:", json.dumps(findings))
            if run["status"] != "completed":
                raise RuntimeError("fixture lifecycle did not complete")
            if not findings["items"]:
                raise RuntimeError("fixture finding unavailable")
            if findings["items"]:
                finding_id = findings["items"][0]["finding_id"]
                new_event = {
                    **event,
                    "event_id": "synthetic-deploy-v3",
                    "previous_revision": "v2",
                    "revision": "v3",
                    "observed_at": datetime.now(UTC).isoformat(),
                }
                await post("/v1/events/deploy", new_event, "deploy-v3")
                retest = await post(
                    f"/v1/findings/{finding_id}/retest",
                    {"revision": "v3", "limits_ref": "lab-limits"},
                    "retest",
                )
                for _ in range(100):
                    retest = (await client.get(f"/v1/runs/{retest['run_id']}")).json()[
                        "data"
                    ]
                    if retest["status"] not in {"pending", "running"}:
                        break
                    await asyncio.sleep(0.05)
                print("Retest:", json.dumps(retest))
                if retest["status"] != "completed":
                    raise RuntimeError("fixture retest did not complete")
            halt_run = await post(
                "/v1/runs",
                {
                    "target_ref": "synthetic-lab",
                    "revision": "v3",
                    "limits_ref": "lab-limits",
                    "event_id": "synthetic-deploy-v3",
                },
                "halt-run",
            )
            halted = await post(
                f"/v1/runs/{halt_run['run_id']}/halt",
                {"reason_code": "demo_halt"},
                "halt",
            )
            print("Halt result:", json.dumps(halted))
            if halted["status"] != "halted":
                raise RuntimeError("fixture halt was not confirmed")
        restarted = create_app(config)
        async with (
            restarted.router.lifespan_context(restarted),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=restarted),
                base_url="http://controller.local",
                headers={"Authorization": "Bearer synthetic-token"},
            ) as client,
        ):
            print(
                "Run after restart:",
                json.dumps((await client.get(f"/v1/runs/{run_id}")).json()["data"]),
            )
        ledger = BudgetGovernor(Path(state) / "fixture-budget.sqlite3")
        ledger.configure("TST", 1, 1)
        ledger.register_run("fixture-run", 1, 1, 2)
        ledger.register_price("fixture-price-v1", "fixture-provider", "TST")
        gateway = FixtureGateway(ledger, MeteredFixtureProvider())
        metered = gateway.suggest("fixture-run", "one", "plan", ["approved-ref"])
        exhausted = gateway.suggest("fixture-run", "two", "plan", ["approved-ref"])
        print("Synthetic metered call:", metered.status)
        print("Synthetic budget exhaustion:", exhausted.status)
        if (metered.status, exhausted.status) != ("suggested", "budget_unavailable"):
            raise RuntimeError("fixture budget did not enforce its cap")
        print("Synthetic ledger:", json.dumps(ledger.usage("fixture-run")))

        approval_config = {
            **config,
            "state_dir": str(Path(state) / "approval"),
            "peers": PeerClient("standalone", scenario="pending"),
        }
        approval_app = create_app(approval_config)
        async with (
            approval_app.router.lifespan_context(approval_app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=approval_app),
                base_url="http://controller.local",
                headers={"Authorization": "Bearer synthetic-token"},
            ) as client,
        ):

            async def pending_post(path, data, key):
                response = await client.post(
                    path,
                    headers={"Idempotency-Key": key},
                    json={"schema_version": "1.0", "request_id": key, "data": data},
                )
                response.raise_for_status()
                return response.json()["data"]

            await pending_post("/v1/targets", target, "approval-target")
            pending_run = await pending_post(
                "/v1/runs",
                {
                    "target_ref": "synthetic-lab",
                    "revision": "v1",
                    "limits_ref": "lab-limits",
                },
                "approval-run",
            )
            pending_id = pending_run["run_id"]
            for _ in range(100):
                pending_status = (await client.get(f"/v1/runs/{pending_id}")).json()[
                    "data"
                ]["status"]
                if pending_status == "awaiting_approval":
                    break
                await asyncio.sleep(0.05)
            if pending_status != "awaiting_approval":
                raise RuntimeError("fixture approval was not requested")
            print("Pending approval:", pending_id)

        # The controller and local Warden double both reopen their durable state.
        approval_config["peers"] = PeerClient("standalone", scenario="pending")
        approval_app = create_app(approval_config)
        async with (
            approval_app.router.lifespan_context(approval_app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=approval_app),
                base_url="http://controller.local",
                headers={"Authorization": "Bearer synthetic-token"},
            ) as client,
        ):
            approval = (await client.get(f"/v1/runs/{pending_id}/approvals")).json()[
                "data"
            ]["items"][0]
            decision = await client.post(
                f"/v1/approvals/{approval['approval_id']}/decision",
                headers={"Idempotency-Key": "review-decision"},
                json={
                    "schema_version": "1.0",
                    "request_id": "review-decision",
                    "data": {
                        "decision": "approve",
                        "plan_digest": approval["plan_digest"],
                        "reason_code": "fixture_review",
                    },
                },
            )
            decision.raise_for_status()
            for _ in range(100):
                resumed_status = (await client.get(f"/v1/runs/{pending_id}")).json()[
                    "data"
                ]["status"]
                if resumed_status not in {"pending", "running"}:
                    break
                await asyncio.sleep(0.05)
            print("Approval after restart:", resumed_status)
            if resumed_status != "completed":
                raise RuntimeError("approved fixture run did not complete")

        model_provider = MeteredFixtureProvider()
        model_config = {
            **config,
            "state_dir": str(Path(state) / "model"),
            "peers": PeerClient("standalone", scenario="model"),
            "limits": {
                "model-limit": {
                    **limits["lab-limits"],
                    "limits_ref": "model-limit",
                    "currency": "TST",
                    "max_model_calls": 1,
                    "max_cost_minor": 1,
                }
            },
            "fixture_model": {
                "daily_cap": 1,
                "approved_refs": ["fixture-capability"],
                "provider": model_provider,
            },
        }
        model_app = create_app(model_config)
        async with (
            model_app.router.lifespan_context(model_app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=model_app),
                base_url="http://controller.local",
                headers={"Authorization": "Bearer synthetic-token"},
            ) as client,
        ):

            async def model_post(path, data, key):
                response = await client.post(
                    path,
                    headers={"Idempotency-Key": key},
                    json={"schema_version": "1.0", "request_id": key, "data": data},
                )
                response.raise_for_status()
                return response.json()["data"]

            await model_post("/v1/targets", target, "model-target")
            for key in ("model-first", "model-exhausted"):
                item = await model_post(
                    "/v1/runs",
                    {
                        "target_ref": "synthetic-lab",
                        "revision": "v1",
                        "limits_ref": "model-limit",
                    },
                    key,
                )
                for _ in range(100):
                    status = (await client.get(f"/v1/runs/{item['run_id']}")).json()[
                        "data"
                    ]["status"]
                    if status not in {"pending", "running"}:
                        break
                    await asyncio.sleep(0.05)
                if status != "completed":
                    raise RuntimeError("metered fixture pipeline failed")
                usage = (await client.get(f"/v1/runs/{item['run_id']}/usage")).json()[
                    "data"
                ]
                print("Fixture model pipeline:", key, json.dumps(usage))
            if model_provider.calls != 1:
                raise RuntimeError("fixture daily cap was not enforced")

        class LostFixtureExecution:
            """Drops only the synthetic execute response after durable dispatch."""

            def __init__(self):
                self.peer = PeerClient("standalone")
                self.peer.attach_fixture_storage(
                    str(Path(state) / "uncertain-peers.sqlite3")
                )

            async def call(
                self, service, method, path, data=None, idempotency_key=None
            ):
                if service == "warden" and path == "/v1/execute":
                    raise PeerError("DEPENDENCY_TIMEOUT", uncertain=True)
                return await self.peer.call(
                    service, method, path, data, idempotency_key
                )

            async def aclose(self):
                await self.peer.aclose()

        uncertain_peer = LostFixtureExecution()
        uncertain_path = Path(state) / "uncertain-controller.sqlite3"
        uncertain_scheduler = Orchestrator(uncertain_path, uncertain_peer)
        uncertain_run = uncertain_scheduler.create_run(
            target, limits["lab-limits"], "uncertain-demo", "demo-operator"
        )["run_id"]
        await uncertain_scheduler.advance(uncertain_run)
        if uncertain_scheduler.get_run(uncertain_run)["status"] != "uncertain":
            raise RuntimeError("lost fixture execution was not marked uncertain")
        await uncertain_scheduler.advance(uncertain_run)
        with closing(sqlite3.connect(uncertain_path)) as db:
            operation_id, operation_status = db.execute(
                "SELECT operation_id,status FROM controller_operations WHERE run_id=?",
                (uncertain_run,),
            ).fetchone()
        if operation_status != "dispatching":
            raise RuntimeError("uncertain operation marker was not durable")
        receipt = {
            "operation_id": operation_id,
            "run_id": uncertain_run,
            "outcome": "not_executed",
            "source": "test_fixture",
        }
        fixture_key = b"synthetic-receipt-authority-key-32!!"
        signature = hmac.new(
            fixture_key, canonical(receipt).encode(), hashlib.sha256
        ).hexdigest()
        reconciled = FixtureReconciler(uncertain_path, fixture_key).reconcile(
            receipt, signature
        )
        print(
            "Uncertain fixture operation:",
            operation_status,
            "signed fixture receipt:",
            reconciled,
        )
        await uncertain_peer.aclose()

        integrated = create_app(
            {
                **config,
                "state_dir": str(Path(state) / "integrated"),
                "mode": "integrated",
            }
        )
        async with (
            integrated.router.lifespan_context(integrated),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=integrated),
                base_url="http://controller.local",
            ) as client,
        ):
            integrated_health = (await client.get("/v1/health")).json()["data"]
            print("Integrated without configured peers:", json.dumps(integrated_health))
            if integrated_health["ready"]:
                raise RuntimeError("integrated mode unexpectedly ready without peers")
        failed = create_app(
            {
                **config,
                "state_dir": str(Path(state) / "unavailable"),
                "peers": PeerClient("standalone", scenario="unavailable"),
            }
        )
        async with (
            failed.router.lifespan_context(failed),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=failed),
                base_url="http://controller.local",
                headers={"Authorization": "Bearer synthetic-token"},
            ) as client,
        ):

            async def failing_post(path, data, key):
                response = await client.post(
                    path,
                    headers={"Idempotency-Key": key},
                    json={"schema_version": "1.0", "request_id": key, "data": data},
                )
                response.raise_for_status()
                return response.json()["data"]

            await failing_post("/v1/targets", target, "target")
            bad_run = await failing_post(
                "/v1/runs",
                {
                    "target_ref": "synthetic-lab",
                    "revision": "v1",
                    "limits_ref": "lab-limits",
                },
                "bad-run",
            )
            for _ in range(100):
                bad_run = (await client.get(f"/v1/runs/{bad_run['run_id']}")).json()[
                    "data"
                ]
                if bad_run["status"] not in {"pending", "running"}:
                    break
                await asyncio.sleep(0.05)
            print("Unavailable fixture peer:", json.dumps(bad_run))
            if bad_run["status"] != "failed":
                raise RuntimeError("unavailable fixture peer did not fail the run")
        print("Fixture-origin records only; no real services or target were contacted.")


if __name__ == "__main__":
    asyncio.run(main())
