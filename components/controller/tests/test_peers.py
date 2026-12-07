import asyncio

import httpx
import pytest

from controller.peers import PeerClient, PeerError


def run(coro):
    return asyncio.run(coro)


TARGET = {
    "target_ref": "synthetic-target",
    "policy_ref": "synthetic-policy",
    "revision": "v1",
    "identity_refs": ["synthetic-identity"],
    "expires_at": "2099-01-01T00:00:00Z",
    "environment": "synthetic_lab",
    "authorized": True,
}


def test_warden_receipts_read_only_transport():
    async def check():
        client = PeerClient("standalone")
        await client._clients["warden"].aclose()

        def respond(request):
            assert request.method == "GET"
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": request.headers["X-Request-ID"],
                    "data": {"items": [], "next_cursor": None},
                },
            )

        client._clients["warden"] = httpx.AsyncClient(
            base_url="http://fixture.local", transport=httpx.MockTransport(respond)
        )
        try:
            result = await client.call("warden", "GET", "/v1/runs/run-1/receipts")
            assert result == {"items": [], "next_cursor": None}
            with pytest.raises(PeerError, match="UNSUPPORTED"):
                await client.call(
                    "warden",
                    "POST",
                    "/v1/runs/run-1/receipts/rcp-1/reconcile",
                    {},
                    "key",
                )
            with pytest.raises(PeerError, match="UNSUPPORTED"):
                await client.call("warden", "GET", "/v1/runs/run-1/receipts/rcp-1")
        finally:
            await client.aclose()

    run(check())


LIMITS = {
    "limits_ref": "synthetic-limits",
    "deadline_at": "2099-01-01T00:00:00Z",
    "max_steps": 20,
    "max_requests": 10,
    "max_retries": 0,
    "max_model_calls": 0,
    "max_cost_minor": 0,
    "currency": "USD",
}


async def pipeline(client):
    discover = {
        "run_id": "synthetic-run",
        "target_profile": TARGET,
        "limits": LIMITS,
        "approved_observation_refs": [],
    }
    graph = await client.call(
        "discovery", "POST", "/v1/discover", discover, "discover-1"
    )
    duplicate = await client.call(
        "discovery", "POST", "/v1/discover", discover, "discover-1"
    )
    assert graph == duplicate
    assert graph["target_ref"] == TARGET["target_ref"] and graph["revision"] == "v1"
    data = {
        "run_id": "synthetic-run",
        "target_profile": TARGET,
        "graph_snapshot": graph,
        "limits": LIMITS,
    }
    plan = (await client.call("verification", "POST", "/v1/plan", data, "plan-1"))[
        "plans"
    ][0]
    args = {
        "run_id": "synthetic-run",
        "plan": plan,
        "identity_ref": "synthetic-identity",
    }
    decision = await client.call("warden", "POST", "/v1/authorize", args, "authorize-1")
    return plan, args, decision


def test_standalone_contract_and_duplicate_conflict():
    async def check():
        client = PeerClient("standalone")
        try:
            for service in ("discovery", "verification", "warden"):
                capability = await client.call(service, "GET", "/v1/capabilities")
                assert capability["contract_version"] == "1.0"
                assert capability["mode"] == "standalone"
            assert (
                await client.call(
                    "warden", "GET", "/v1/runs/synthetic-run/approvals", cursor="page-2"
                )
            )["items"] == []
            with pytest.raises(PeerError):
                await client.call(
                    "warden",
                    "GET",
                    "/v1/runs/synthetic-run/approvals",
                    cursor="bad\npage",
                )
            plan, args, decision = await pipeline(client)
            assert decision["allowed"] is True
            execution = await client.call(
                "warden", "POST", "/v1/execute", args, "execute-1"
            )
            assert execution["reason_code"] == "fixture_only"
            assert all(
                ref.startswith("fixture-evidence-")
                for ref in execution["evidence_refs"]
            )
            verified = await client.call(
                "verification",
                "POST",
                "/v1/verify",
                {
                    "run_id": "synthetic-run",
                    "plan": plan,
                    "evidence_refs": execution["evidence_refs"],
                    "revision": "v1",
                },
                "verify-1",
            )
            assert verified["finding"]["status"] == "inconclusive"
            assert verified["finding"]["title"].startswith("Synthetic")
            with pytest.raises(PeerError):
                await client.call(
                    "warden",
                    "POST",
                    "/v1/execute",
                    {**args, "identity_ref": "different"},
                    "execute-1",
                )
            await client.call(
                "warden",
                "POST",
                "/v1/runs/synthetic-run/halt",
                {"reason_code": "operator"},
                "halt-1",
            )
            after = await client.call(
                "warden", "POST", "/v1/execute", args, "execute-2"
            )
            assert after["status"] == "halted" and after["evidence_refs"] == []
        finally:
            await client.aclose()

    run(check())


@pytest.mark.parametrize(
    "scenario,status", [("denied", "denied"), ("pending", "awaiting_approval")]
)
def test_policy_outcomes(scenario, status):
    async def check():
        client = PeerClient("standalone", scenario=scenario)
        try:
            _, args, decision = await pipeline(client)
            assert decision["status"] == status and not decision["allowed"]
            result = await client.call(
                "warden", "POST", "/v1/execute", args, "execute-1"
            )
            assert result["evidence_refs"] == []
        finally:
            await client.aclose()

    run(check())


@pytest.mark.parametrize(
    "scenario,code",
    [
        ("incompatible", "INCOMPATIBLE_CONTRACT"),
        ("invalid", "INVALID_SCHEMA"),
        ("timeout", "DEPENDENCY_TIMEOUT"),
        ("unavailable", "DEPENDENCY_ERROR"),
    ],
)
def test_failure_modes(scenario, code):
    async def check():
        client = PeerClient("standalone", scenario=scenario)
        try:
            with pytest.raises(PeerError) as exc:
                await client.call(
                    "warden",
                    "POST",
                    "/v1/execute",
                    {"run_id": "run", "plan": {}, "identity_ref": "identity"},
                    "execute",
                )
            assert exc.value.code == code
            assert exc.value.uncertain
        finally:
            await client.aclose()

    run(check())


def test_integrated_never_substitutes_fixture_and_restricts_routes():
    async def check():
        with pytest.raises(ValueError):
            PeerClient("integrated")
        urls = {
            name: "http://127.0.0.1:1"
            for name in ("discovery", "verification", "warden")
        }
        tokens = {name: f"local-test-{name}" for name in urls}
        client = PeerClient("integrated", urls=urls, tokens=tokens, timeout=0.2)
        try:
            with pytest.raises(PeerError) as exc:
                await client.call("discovery", "POST", "/v1/discover", {}, "one")
            assert exc.value.code in {"DEPENDENCY_UNAVAILABLE", "DEPENDENCY_TIMEOUT"}
            with pytest.raises(PeerError) as exc:
                await client.call(
                    "warden", "POST", "/v1/arbitrary-target-url", {}, "two"
                )
            assert exc.value.code == "UNSUPPORTED"
        finally:
            await client.aclose()

    run(check())


def test_integrated_rejects_reused_or_invalid_peer_credentials():
    urls = {
        name: "http://127.0.0.1:1" for name in ("discovery", "verification", "warden")
    }
    tokens = {name: f"local-test-{name}" for name in urls}
    with pytest.raises(ValueError, match="distinct"):
        PeerClient(
            "integrated", urls=urls, tokens={**tokens, "warden": tokens["verification"]}
        )
    with pytest.raises(ValueError, match="invalid peer configuration"):
        PeerClient("integrated", urls=urls, tokens={**tokens, "warden": []})
    with pytest.raises(ValueError, match="invalid peer configuration"):
        PeerClient("integrated", urls=urls, tokens={**tokens, "warden": ""})
    with pytest.raises(ValueError, match="invalid peer configuration"):
        PeerClient(
            "integrated",
            urls=urls,
            tokens={**tokens, "warden": " " + tokens["verification"]},
        )
