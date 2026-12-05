"""Standalone approval uses authenticated local reviewer identity only."""

import asyncio

import httpx

from controller.api import create_app
from controller.peers import PeerClient


def test_local_reviewer_is_authenticated_and_target_scoped(tmp_path):
    async def exercise():
        identities = {
            "op": {
                "identity_ref": "operator",
                "roles": ["operator", "viewer"],
                "targets": ["lab"],
            },
            "rev": {
                "identity_ref": "reviewer-1",
                "roles": ["reviewer", "viewer"],
                "targets": ["lab"],
            },
            "other": {
                "identity_ref": "reviewer-2",
                "roles": ["reviewer", "viewer"],
                "targets": ["other"],
            },
        }
        limits = {
            "limit": {
                "limits_ref": "limit",
                "deadline_at": "2099-01-01T00:00:00Z",
                "max_steps": 20,
                "max_requests": 20,
                "max_retries": 0,
                "max_model_calls": 0,
                "max_cost_minor": 0,
                "currency": "USD",
            }
        }
        app = create_app(
            {
                "state_dir": tmp_path,
                "identities": identities,
                "limits": limits,
                "peers": PeerClient("standalone", scenario="pending"),
            }
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://fixture.local"
            ) as client,
        ):

            async def post(path, body, key, token):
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
            assert (
                await post("/v1/targets", target, "target", "op")
            ).status_code == 200
            run = await post(
                "/v1/runs",
                {"target_ref": "lab", "revision": "v1", "limits_ref": "limit"},
                "run",
                "op",
            )
            run_id = run.json()["data"]["run_id"]
            for _ in range(100):
                status = (
                    await client.get(
                        f"/v1/runs/{run_id}", headers={"Authorization": "Bearer op"}
                    )
                ).json()["data"]["status"]
                if status == "awaiting_approval":
                    break
                await asyncio.sleep(0.05)
            assert status == "awaiting_approval"
            response = await client.get(
                f"/v1/runs/{run_id}/approvals", headers={"Authorization": "Bearer rev"}
            )
            approval = response.json()["data"]["items"][0]
            path = f"/v1/approvals/{approval['approval_id']}/decision"
            body = {
                "decision": "approve",
                "plan_digest": approval["plan_digest"],
                "reason_code": "fixture_review",
            }
            assert (await post(path, body, "decision", "op")).status_code == 403
            assert (await post(path, body, "decision", "other")).status_code == 404
            assert (
                await post(path, {**body, "reviewer_ref": "forged"}, "decision", "rev")
            ).status_code == 400
            assert (
                await post(path, {**body, "plan_digest": "0" * 64}, "decision", "rev")
            ).status_code == 409
            decision = await post(path, body, "decision", "rev")
            assert decision.status_code == 200
            assert decision.json()["data"]["reviewer_ref"] == "reviewer-1"
            duplicate = await post(path, body, "decision", "rev")
            assert duplicate.status_code == 200
            assert duplicate.json()["data"] == decision.json()["data"]

    asyncio.run(exercise())
