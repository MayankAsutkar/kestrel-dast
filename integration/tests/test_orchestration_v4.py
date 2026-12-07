import asyncio
import copy

import httpx
import pytest
from controller.orchestration import Orchestrator
from controller.peers import PeerClient, PeerError
from server.schemas import Finding, GraphSnapshot, Run, RunEvent
from test_compatibility import LIMITS, TARGET


class RecordingPeers:
    mode = "standalone"

    def __init__(self, corrupt=None):
        self.client = PeerClient("standalone")
        self.calls = []
        self.corrupt = corrupt

    async def call(
        self, service, method, path, data=None, idempotency_key=None, **kwargs
    ):
        self.calls.append((path, copy.deepcopy(data)))
        result = await self.client.call(
            service, method, path, data, idempotency_key, **kwargs
        )
        if path == "/v1/plan" and self.corrupt:
            extra = copy.deepcopy(result["plans"][0])
            if self.corrupt == "late_invalid":
                extra["plan_id"] = "invalid-second-plan"
                extra["target_ref"] = "other-target"
            result["plans"].append(extra)
        return result


@pytest.mark.parametrize("corrupt", ["duplicate", "late_invalid"])
def test_rejects_entire_plan_batch_before_authorization(tmp_path, corrupt):
    async def check():
        peers = RecordingPeers(corrupt)
        try:
            scheduler = Orchestrator(tmp_path / "controller.sqlite3", peers)
            run = scheduler.create_run(TARGET, LIMITS, "run", "operator")
            await scheduler.advance(run["run_id"])
            assert scheduler.get_run(run["run_id"])["status"] == "failed"
            assert not any(
                path in {"/v1/authorize", "/v1/execute"} for path, _ in peers.calls
            )
        finally:
            await peers.client.aclose()

    asyncio.run(check())


def test_revision_context_reuse_and_actual_product_decoding(tmp_path):
    async def check():
        peers = RecordingPeers()
        try:
            scheduler = Orchestrator(tmp_path / "controller.sqlite3", peers)
            first = scheduler.create_run(TARGET, LIMITS, "first", "operator")
            await scheduler.advance(first["run_id"])
            assert scheduler.get_run(first["run_id"])["status"] == "completed"
            snapshot = scheduler.snapshot(first["run_id"])
            target = {**TARGET, "revision": "v2"}
            event = {
                "event_id": "deploy-v2",
                "target_ref": TARGET["target_ref"],
                "revision": "v2",
                "previous_revision": "v1",
                "observed_at": "2026-12-06T00:00:00Z",
                "source": "deploy",
                "source_verified": True,
                "affected_refs": [],
                "evidence_refs": [],
            }
            second = scheduler.create_run(
                target, LIMITS, "second", "operator", event=event
            )
            await scheduler.advance(second["run_id"])
            run = scheduler.get_run(second["run_id"])
            assert run["status"] == "completed"
            Run.model_validate(run)
            GraphSnapshot.model_validate(scheduler.snapshot(second["run_id"]))
            impacts = [data for path, data in peers.calls if path == "/v1/impact"]
            assert impacts[0]["previous_snapshot_ref"] == snapshot["snapshot_ref"]
            assert scheduler.previous_snapshot(target, event, "other-operator") is None
            assert (
                scheduler.previous_snapshot(
                    {**target, "policy_ref": "changed"}, event, "operator"
                )
                is None
            )
            assert (
                scheduler.previous_snapshot(
                    target, {**event, "previous_revision": "missing"}, "operator"
                )
                is None
            )
            events = scheduler.list_events(second["run_id"], 0, 100)["items"]
            for item in events:
                RunEvent.model_validate(item)
            proof_events = [
                item for item in events if item["reason_code"] == "execution_returned"
            ]
            assert proof_events and proof_events[0]["evidence_refs"]
            assert proof_events[0]["source"] == "fixture"
            for finding in scheduler.findings(second["run_id"]):
                Finding.model_validate(finding)
        finally:
            await peers.client.aclose()

    asyncio.run(check())


def test_total_transport_deadline_bounds_slow_stream():
    class SlowStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(20):
                await asyncio.sleep(0.02)
                yield b" "

    async def check():
        peers = PeerClient("standalone", timeout=0.05)
        await peers._clients["warden"].aclose()
        peers._clients["warden"] = httpx.AsyncClient(
            base_url="http://fixture.local",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, stream=SlowStream())
            ),
        )
        try:
            with pytest.raises(PeerError) as error:
                await peers.call("warden", "POST", "/v1/execute", {}, "slow-fixture")
            assert error.value.code == "DEPENDENCY_TIMEOUT"
            assert error.value.uncertain and not error.value.retryable
        finally:
            await peers.aclose()

    asyncio.run(check())
