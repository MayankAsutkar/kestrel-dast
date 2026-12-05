"""The fixture model is exercised through the real HTTP controller lifecycle."""

import asyncio

import httpx
import pytest

from controller.api import create_app
from controller.model_runtime import FixtureModelRuntime
from controller.models import MeteredFixtureProvider
from controller.orchestration import Orchestrator
from controller.peers import PeerClient


def test_model_suggestions_are_metered_and_pipeline_stays_rule_only_on_exhaustion(
    tmp_path,
):
    async def exercise():
        provider = MeteredFixtureProvider()
        app = create_app(
            {
                "state_dir": tmp_path,
                "identities": {
                    "operator": {
                        "identity_ref": "operator",
                        "roles": ["operator", "viewer"],
                        "targets": ["lab"],
                    }
                },
                "limits": {
                    "metered": {
                        "limits_ref": "metered",
                        "deadline_at": "2099-01-01T00:00:00Z",
                        "max_steps": 20,
                        "max_requests": 20,
                        "max_retries": 0,
                        "max_model_calls": 1,
                        "max_cost_minor": 1,
                        "currency": "TST",
                    },
                    "zero": {
                        "limits_ref": "zero",
                        "deadline_at": "2099-01-01T00:00:00Z",
                        "max_steps": 20,
                        "max_requests": 20,
                        "max_retries": 0,
                        "max_model_calls": 0,
                        "max_cost_minor": 0,
                        "currency": "TST",
                    },
                },
                "peers": PeerClient("standalone", scenario="model"),
                "fixture_model": {
                    "daily_cap": 1,
                    "approved_refs": ["fixture-capability"],
                    "provider": provider,
                },
            }
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://controller.local",
            ) as client,
        ):
            headers = {"Authorization": "Bearer operator"}

            async def post(path, data, key):
                return await client.post(
                    path,
                    headers={**headers, "Idempotency-Key": key},
                    json={"schema_version": "1.0", "request_id": key, "data": data},
                )

            target = {
                "target_ref": "lab",
                "policy_ref": "policy",
                "revision": "v1",
                "identity_refs": ["actor"],
                "expires_at": "2099-01-01T00:00:00Z",
                "environment": "synthetic_lab",
                "authorized": True,
            }
            assert (await post("/v1/targets", target, "target")).status_code == 200

            async def run(limit_ref, key):
                created = await post(
                    "/v1/runs",
                    {"target_ref": "lab", "revision": "v1", "limits_ref": limit_ref},
                    key,
                )
                assert created.status_code == 200, created.text
                run_id = created.json()["data"]["run_id"]
                for _ in range(100):
                    status = (
                        await client.get(f"/v1/runs/{run_id}", headers=headers)
                    ).json()["data"]["status"]
                    if status not in {"pending", "running"}:
                        break
                    await asyncio.sleep(0.05)
                assert status == "completed"
                usage = (
                    await client.get(f"/v1/runs/{run_id}/usage", headers=headers)
                ).json()["data"]
                events = (
                    await client.get(f"/v1/runs/{run_id}/events", headers=headers)
                ).json()["data"]["items"]
                return usage, events

            first, first_events = await run("metered", "one")
            assert provider.calls == 1
            assert (first["actual_minor"], first["model_calls"]) == (1, 1)
            assert first["measurement_source"] == "fixture"
            assert any(e["reason_code"] == "model_suggested" for e in first_events)
            for _ in range(3):
                for suffix in ("", "/events", "/inventory", "/findings", "/usage"):
                    assert (
                        await client.get(
                            f"/v1/runs/{first_events[0]['run_id']}{suffix}",
                            headers=headers,
                        )
                    ).status_code == 200
            assert provider.calls == 1
            second, second_events = await run("metered", "two")
            assert provider.calls == 1
            assert second["actual_minor"] == 0
            assert any(
                e["reason_code"] == "model_budget_unavailable" for e in second_events
            )
            zero, zero_events = await run("zero", "three")
            assert provider.calls == 1
            assert zero["actual_minor"] == 0
            assert any(
                e["reason_code"] == "model_budget_unavailable" for e in zero_events
            )

    asyncio.run(exercise())


@pytest.mark.parametrize("failure", ["malformed", "failed", "timeout"])
def test_model_provider_failure_does_not_stop_rule_pipeline(tmp_path, failure):
    async def exercise():
        provider = MeteredFixtureProvider(
            malformed=failure == "malformed",
            fail=failure == "failed",
            delay=0.1 if failure == "timeout" else 0,
        )
        runtime = FixtureModelRuntime(
            tmp_path / "model.sqlite3",
            mode="standalone",
            daily_cap=1,
            approved_refs=["fixture-capability"],
            provider=provider,
            timeout=0.01 if failure == "timeout" else 1,
        )
        peer = PeerClient("standalone", scenario="model")
        peer.attach_fixture_storage(str(tmp_path / "peers.sqlite3"))
        scheduler = Orchestrator(tmp_path / "runs.sqlite3", peer, model_runtime=runtime)
        target = {
            "target_ref": "lab",
            "policy_ref": "policy",
            "revision": "v1",
            "identity_refs": ["actor"],
            "expires_at": "2099-01-01T00:00:00Z",
            "environment": "synthetic_lab",
            "authorized": True,
        }
        limits = {
            "limits_ref": "limit",
            "deadline_at": "2099-01-01T00:00:00Z",
            "max_steps": 20,
            "max_requests": 20,
            "max_retries": 0,
            "max_model_calls": 1,
            "max_cost_minor": 1,
            "currency": "TST",
        }
        run_id = scheduler.create_run(target, limits, "run", "operator")["run_id"]
        await scheduler.advance(run_id)
        assert scheduler.get_run(run_id)["status"] == "completed"
        events = scheduler.list_events(run_id)["items"]
        expected = (
            "model_invalid_output"
            if failure == "malformed"
            else "model_provider_uncertain"
        )
        assert any(event["reason_code"] == expected for event in events)
        usage = runtime.usage(run_id)
        assert (
            usage["actual_minor" if failure == "malformed" else "uncertain_minor"] == 1
        )
        assert len(scheduler.findings(run_id)) == 1
        await peer.aclose()

    asyncio.run(exercise())
