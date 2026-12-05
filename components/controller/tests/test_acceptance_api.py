"""End-to-end tests use synthetic in-process peers, not application targets."""

import asyncio
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import httpx

from controller.api import create_app


def test_fixture_lifecycle_reads_scope_and_retest(tmp_path):
    async def exercise():
        identities = {
            "alpha": {
                "identity_ref": "a",
                "roles": ["operator", "viewer", "deployer"],
                "targets": ["lab"],
            },
            "beta": {
                "identity_ref": "b",
                "roles": ["operator", "viewer"],
                "targets": ["other"],
            },
        }
        limits = {
            "limit": {
                "limits_ref": "limit",
                "deadline_at": "2099-01-01T00:00:00Z",
                "max_steps": 20,
                "max_requests": 20,
                "max_retries": 1,
                "max_model_calls": 0,
                "max_cost_minor": 0,
                "currency": "USD",
            }
        }
        app = create_app(
            {"state_dir": tmp_path, "identities": identities, "limits": limits}
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://controller.local",
            ) as client,
        ):

            async def post(path, body, key, token="alpha"):
                return await client.post(
                    path,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Idempotency-Key": key,
                    },
                    json={"schema_version": "1.0", "request_id": "test", "data": body},
                )

            target = {
                "target_ref": "lab",
                "policy_ref": "policy",
                "revision": "v1",
                "identity_refs": ["lab-id"],
                "expires_at": "2099-01-01T00:00:00Z",
                "environment": "synthetic_lab",
                "authorized": True,
            }
            assert (await post("/v1/targets", target, "target")).status_code == 200
            event = {
                "event_id": "event",
                "target_ref": "lab",
                "revision": "v2",
                "previous_revision": "v1",
                "observed_at": datetime.now(UTC).isoformat(),
                "source": "deploy",
                "source_verified": False,
                "affected_refs": [],
                "evidence_refs": [],
            }
            assert (await post("/v1/events/deploy", event, "event")).status_code == 200
            request = {
                "target_ref": "lab",
                "revision": "v2",
                "limits_ref": "limit",
                "event_id": "event",
            }
            response = await post("/v1/runs", request, "start")
            assert response.status_code == 200
            run_id = response.json()["data"]["run_id"]
            duplicate = await post("/v1/runs", request, "different-key")
            assert duplicate.status_code in (200, 409)
            if duplicate.status_code == 200:
                assert duplicate.json()["data"]["run_id"] == run_id
            for _ in range(100):
                run = (
                    await client.get(
                        f"/v1/runs/{run_id}", headers={"Authorization": "Bearer alpha"}
                    )
                ).json()["data"]
                if run["status"] not in {"pending", "running"}:
                    break
                await asyncio.sleep(0.05)
            assert run["status"] == "completed"
            assert (
                await client.get(
                    f"/v1/runs/{run_id}", headers={"Authorization": "Bearer beta"}
                )
            ).status_code == 403
            assert (await client.get(f"/v1/runs/{run_id}/events")).status_code == 401
            auth = {"Authorization": "Bearer alpha"}
            events = (
                await client.get(f"/v1/runs/{run_id}/events", headers=auth)
            ).json()["data"]["items"]
            assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
            assert any(e["source"] == "fixture" for e in events)
            later = (
                await client.get(f"/v1/runs/{run_id}/events?after_seq=5", headers=auth)
            ).json()["data"]["items"]
            assert later and all(e["seq"] > 5 for e in later)
            results = (
                await client.get(f"/v1/runs/{run_id}/findings", headers=auth)
            ).json()["data"]["items"]
            assert (
                await client.get(f"/v1/runs/{run_id}/findings?cursor=1", headers=auth)
            ).json()["data"]["items"] == []
            assert (
                await client.get(f"/v1/runs/{run_id}/findings?cursor=bad", headers=auth)
            ).status_code == 400
            finding_id = results[0]["finding_id"]
            assert (
                await post(
                    f"/v1/findings/{finding_id}/retest",
                    {"revision": "v2", "limits_ref": "limit"},
                    "same-revision",
                )
            ).status_code == 409
            next_event = {
                **event,
                "event_id": "event-v3",
                "previous_revision": "v2",
                "revision": "v3",
                "observed_at": datetime.now(UTC).isoformat(),
            }
            assert (
                await post("/v1/events/deploy", next_event, "event-v3")
            ).status_code == 200
            with closing(sqlite3.connect(app.state.db_path)) as db:
                before = tuple(
                    db.execute(
                        "SELECT (SELECT count(*) FROM controller_jobs), (SELECT count(*) FROM budget_reservations)"
                    ).fetchone()
                )
            for _ in range(3):
                for suffix in ("", "/events", "/inventory", "/findings", "/usage"):
                    assert (
                        await client.get(f"/v1/runs/{run_id}{suffix}", headers=auth)
                    ).status_code == 200
            with closing(sqlite3.connect(app.state.db_path)) as db:
                after = tuple(
                    db.execute(
                        "SELECT (SELECT count(*) FROM controller_jobs), (SELECT count(*) FROM budget_reservations)"
                    ).fetchone()
                )
            assert before == after
            assert (
                await post(
                    f"/v1/findings/{finding_id}/retest",
                    {"revision": "v1", "limits_ref": "limit"},
                    "stale",
                )
            ).status_code == 409
            retest = await post(
                f"/v1/findings/{finding_id}/retest",
                {"revision": "v3", "limits_ref": "limit"},
                "retest",
            )
            assert retest.status_code == 200
            retest_id = retest.json()["data"]["run_id"]
            for _ in range(100):
                status = (
                    await client.get(f"/v1/runs/{retest_id}", headers=auth)
                ).json()["data"]["status"]
                if status not in {"pending", "running"}:
                    break
                await asyncio.sleep(0.05)
            assert status == "completed"
            assert (
                await client.get(f"/v1/findings/{finding_id}", headers=auth)
            ).status_code == 200
            assert (
                await client.get(f"/v1/runs/{retest_id}/findings", headers=auth)
            ).json()["data"]["items"] == []

    asyncio.run(exercise())
