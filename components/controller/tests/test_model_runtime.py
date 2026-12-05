import asyncio

from controller.model_runtime import FixtureModelRuntime
from controller.models import MeteredFixtureProvider, ProviderResult


def test_fixture_budget_and_persisted_usage(tmp_path):
    path = tmp_path / "fixture-model.sqlite"
    provider = MeteredFixtureProvider()
    runtime = FixtureModelRuntime(
        path,
        mode="standalone",
        daily_cap=1,
        approved_refs=["approved"],
        provider=provider,
    )
    limits = {"currency": "TST", "max_model_calls": 2, "max_cost_minor": 2}
    result = asyncio.run(
        runtime.suggest("run", limits, ["approved", "secret-candidate"])
    )
    assert result.suggestions == ("approved",)
    assert "approved" not in str(provider.last_payload)
    assert "secret-candidate" not in str(provider.last_payload)
    assert (
        asyncio.run(runtime.suggest("run", limits, ["approved"], key="retry")).status
        == "budget_unavailable"
    )
    restarted = FixtureModelRuntime(
        path, mode="standalone", daily_cap=1, approved_refs=["approved"]
    )
    usage = restarted.usage("run")
    assert (
        usage["actual_minor"],
        usage["input_tokens"],
        usage["output_tokens"],
        usage["measurement_source"],
    ) == (1, 1, 1, "fixture")


def test_timeout_and_exhaustion_fail_closed(tmp_path):
    runtime = FixtureModelRuntime(
        tmp_path / "ledger.sqlite",
        mode="standalone",
        daily_cap=5,
        approved_refs=["ref"],
        provider=MeteredFixtureProvider(delay=0.2),
        timeout=0.01,
    )
    limits = {"currency": "TST", "max_model_calls": 1, "max_cost_minor": 1}
    assert (
        asyncio.run(runtime.suggest("run", limits, ["ref"])).status
        == "provider_uncertain"
    )
    assert runtime.usage("run")["uncertain_minor"] == 1
    assert (
        asyncio.run(runtime.suggest("run", limits, ["ref"])).status
        == "budget_unavailable"
    )
    assert runtime.provider.calls == 0
    assert (
        asyncio.run(
            runtime.suggest("zero", {**limits, "max_cost_minor": 0}, ["ref"])
        ).status
        == "budget_unavailable"
    )
    assert (
        asyncio.run(
            runtime.suggest("wrong", {**limits, "currency": "USD"}, ["ref"])
        ).status
        == "fixture_currency_required"
    )
    assert (
        asyncio.run(runtime.suggest("filtered", limits, ["not-approved"])).status
        == "rule_only"
    )


def test_unapproved_output_cannot_grant_suggestions(tmp_path):
    provider = MeteredFixtureProvider()
    provider.generate = lambda payload, request_ref: ProviderResult(  # type: ignore[method-assign]
        b'{"suggestions":["unapproved"],"execute":"any"}', 1, 1, 1, request_ref
    )
    runtime = FixtureModelRuntime(
        tmp_path / "unsafe.sqlite",
        mode="standalone",
        daily_cap=2,
        approved_refs=["safe"],
        provider=provider,
    )
    result = asyncio.run(
        runtime.suggest(
            "run",
            {"currency": "TST", "max_model_calls": 1, "max_cost_minor": 1},
            ["safe"],
        )
    )
    assert result.status == "invalid_output"
    assert result.suggestions == ()
    assert runtime.usage("run")["actual_minor"] == 1


def test_concurrent_duplicate_is_reserved_only_once(tmp_path):
    provider = MeteredFixtureProvider(delay=0.01)
    runtime = FixtureModelRuntime(
        tmp_path / "concurrent.sqlite",
        mode="standalone",
        daily_cap=5,
        approved_refs=["safe"],
        provider=provider,
    )
    limits = {"currency": "TST", "max_model_calls": 5, "max_cost_minor": 5}

    async def run():
        return await asyncio.gather(
            *(runtime.suggest("run", limits, ["safe"], key="same") for _ in range(2))
        )

    results = asyncio.run(run())
    assert sorted(result.status for result in results) == [
        "budget_unavailable",
        "suggested",
    ]
    assert provider.calls == 1
    assert runtime.usage("run")["model_calls"] == 1
