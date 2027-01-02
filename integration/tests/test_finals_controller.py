"""Controller acceptance, history and stop tests. All peers return in-memory fixture records."""

import asyncio
import importlib
import itertools
import json
import statistics
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from integration.live_lab.run_review import financial_record, financial_text

OPERATOR = "Bearer offline-operator"
VIEWER = "Bearer offline-viewer"
FIXTURE_FARE = {"fare_minor": 12000, "paid_minor": 12000, "refunded_minor": 3000}
CONTROL = {"fare_minor": 9000, "paid_minor": 9000, "refunded_minor": 0}


@pytest.fixture
def controller(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("LAB_OPERATOR_TOKEN", "offline-operator")
    monkeypatch.setenv("LAB_VIEWER_TOKEN", "offline-viewer")
    monkeypatch.setenv("LAB_CONTROLLER_TOKEN", "offline-service")
    monkeypatch.setenv("LAB_RUN_REQUEST_BUDGET", "30")
    import integration.live_lab.controller as module

    return importlib.reload(module)


def test_aggregate_128_and_invalid_results(controller):
    for bits in itertools.product(("secure", "violation"), repeat=7):
        values = {r["verdict"]: v for r, v in zip(controller.RULES, bits, strict=True)}
        rows = controller.rule_verdicts(values, {})
        assert [r["outcome"] for r in rows] == list(bits)
        assert controller.run_verdict(rows) == (
            "violation" if "violation" in bits else "secure"
        )
    good = [{"category": r["category"], "outcome": "secure"} for r in controller.RULES]
    for malformed in (
        None,
        [],
        {},
        [None],
        [*good, good[0]],
        good[1:],
        [*good, {"category": "other", "outcome": "secure"}],
    ):
        assert controller.run_verdict(malformed) == "inconclusive"
    for bad in (None, [], 1, "inconclusive", "invalid"):
        rows = [*good[1:], {**good[0], "outcome": bad}]
        assert controller.run_verdict(rows) == "inconclusive"
        assert (
            controller.run_verdict([*rows, {**good[1], "outcome": "violation"}])
            == "violation"
        )


@pytest.mark.parametrize(
    "change, kind, excess, shortfall, percent",
    [
        ({}, "within_rule", 0, 0, 0),
        ({"paid_minor": 10000}, "underpayment", 0, 2000, 16.67),
        ({"paid_minor": 18000}, "fare_mismatch", 0, 0, 50),
        ({"refunded_minor": 15000}, "excess_refund", 3000, 0, 25),
        (
            {"paid_minor": 0, "refunded_minor": 1},
            "underpayment_and_excess_refund",
            1,
            12000,
            None,
        ),
    ],
)
def test_financial_explanations(change, kind, excess, shortfall, percent):
    facts = financial_record({"alice": FIXTURE_FARE | change, "bob": CONTROL})
    assert facts["kind"] == kind and facts["control"] == CONTROL
    assert (
        facts["excess_minor"],
        facts["shortfall_minor"],
        facts["discrepancy_percent"],
    ) == (excess, shortfall, percent)
    assert facts["currency"] is None
    text = financial_text(facts)
    if kind == "underpayment":
        assert "refund" not in text["title"].lower() and "2,000" in text["title"]
    if kind == "excess_refund":
        assert "3,000" in text["title"] and "cumulative" in text["remediation"]
        assert "No actual loss" in text["potential_impact"]


def test_percentages_round_exact_halves_up_like_the_dashboard():
    def facts(**change):
        return financial_record({"alice": FIXTURE_FARE | change, "bob": CONTROL})

    assert facts(refunded_minor=12015)["refund_excess_percent"] == 0.13
    assert facts(paid_minor=11985)["shortfall_percent"] == 0.13
    assert facts(paid_minor=12015)["discrepancy_percent"] == 0.13


@pytest.mark.parametrize(
    "row",
    [
        None,
        {},
        {"alice": FIXTURE_FARE},
        {"alice": FIXTURE_FARE, "bob": CONTROL | {"refunded_minor": 10000}},
        {"alice": FIXTURE_FARE | {"paid_minor": False}, "bob": CONTROL},
        {"alice": FIXTURE_FARE | {"paid_minor": 2**53}, "bob": CONTROL},
    ],
)
def test_missing_financial_evidence(row):
    assert financial_record(row)["kind"] == "insufficient_evidence"


def peer(name):
    if name == "sentinel":
        return {"hits": 0}
    if name == "target":
        return {"status": "ok", "variant": "v1"}
    if name == "controller":
        return {
            "component": "controller",
            "ready": True,
            "production_activation": False,
            "peers": {"warden": True, "verification": True, "discovery": True},
        }
    if name == "product":
        return {
            "schema_version": "1.0",
            "request_id": "r-test",
            "meta": {"mode": "lab", "data_origin": "synthetic"},
            "data": {
                "mode": "lab",
                "contract_version": "1.0",
                "revision": "offline",
                "ready": True,
            },
        }
    if name == "warden":
        return {
            "schema_version": "1.0",
            "request_id": "r-demo",
            "data": {
                "mode": "standalone",
                "revision": "test",
                "contract_version": "1.0",
                "readiness": True,
                "supported_capabilities": ["cap.test"],
            },
        }
    return {"component": name, "ready": True}


class HealthPeers:
    def __init__(self, responses, seconds=0):
        self.responses = responses
        self.seconds = seconds

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def get(self, url):
        await asyncio.sleep(self.seconds)
        name = (
            "discovery"
            if "8102" in url
            else "verification"
            if "8103" in url
            else "warden"
        )
        status, payload = self.responses.get(name, (200, peer(name)))
        if isinstance(payload, Exception):
            raise payload
        return SimpleNamespace(status_code=status, json=lambda: payload)


@pytest.mark.parametrize(
    "service,bad",
    [
        ("sentinel", {"hits": False}),
        ("sentinel", {"hits": 1}),
        ("target", {"status": "error", "variant": "v1"}),
        ("warden", {"ready": True}),
        ("discovery", {"component": "discovery", "ready": False}),
        ("verification", {"component": "verification", "ready": 1}),
        ("controller", {**peer("controller"), "ready": "false"}),
        ("controller", {**peer("controller"), "peers": {"warden": True}}),
        ("controller", {**peer("controller"), "production_activation": True}),
        (
            "product",
            {**peer("product"), "data": {**peer("product")["data"], "ready": False}},
        ),
        (
            "product",
            {**peer("product"), "data": {**peer("product")["data"], "ready": "false"}},
        ),
        (
            "product",
            {
                **peer("product"),
                "data": {**peer("product")["data"], "mode": "standalone"},
            },
        ),
    ],
)
def test_cli_waits_ignore_false_or_malformed_health(monkeypatch, service, bad):
    from integration.live_lab import cli, docker_cli

    monkeypatch.setattr(cli.time, "sleep", lambda _: None)

    def recorded(*args, **kwargs):
        return next(responses)

    monkeypatch.setattr(cli.httpx, "get", recorded)
    waits = [lambda: cli.wait(cli.HEALTH_URLS[service])]
    if service in ("controller", "product"):
        waits.append(
            lambda: docker_cli.wait_ready("mock-health", ready=service == "controller")
        )
    for wait in waits:
        responses = iter(
            [
                httpx.Response(200, json=bad),
                httpx.Response(200, text="not-json"),
                httpx.Response(200, json=[]),
                httpx.Response(503, json=peer(service)),
                httpx.Response(200, json=peer(service)),
            ]
        )
        wait()
        assert next(responses, None) is None


@pytest.mark.parametrize(
    "name,status,payload",
    [
        ("discovery", 200, {"component": "discovery", "ready": False}),
        ("verification", 200, {"component": "verification", "ready": 1}),
        ("verification", 200, {"component": "discovery", "ready": True}),
        ("discovery", 200, []),
        ("verification", 200, ValueError("unreadable JSON")),
        ("verification", 200, RuntimeError("peer unavailable")),
        ("warden", 200, {"ready": True}),
        (
            "warden",
            200,
            {**peer("warden"), "data": {**peer("warden")["data"], "ready": False}},
        ),
        (
            "warden",
            200,
            {
                "schema_version": "1.0",
                "request_id": "r-demo",
                "data": {"readiness": True},
            },
        ),
        (
            "warden",
            200,
            {**peer("warden"), "data": {**peer("warden")["data"], "readiness": False}},
        ),
        ("warden", 503, peer("warden")),
        ("verification", 200, httpx.ReadTimeout("mock timeout")),
    ],
)
def test_false_or_invalid_readiness(controller, monkeypatch, name, status, payload):
    provider = HealthPeers({name: (status, payload)})
    monkeypatch.setattr(controller.httpx, "AsyncClient", lambda **_: provider)
    result = asyncio.run(controller.health())
    assert not result["ready"] and result["peers"][name] is False
    assert sum(result["peers"].values()) == 2
    provider.responses.clear()
    assert asyncio.run(controller.contract_health())["data"]["ready"] is True


def test_timed_health_replay(controller, monkeypatch):
    """Diagnostic measurement with no fragile wall-clock assertions."""
    provider = HealthPeers(
        {
            n: (200, {"component": n, "ready": False})
            for n in ("discovery", "verification")
        },
        0.020,
    )
    monkeypatch.setattr(controller.httpx, "AsyncClient", lambda **_: provider)

    async def samples():
        times = []
        for _ in range(12):
            start = time.perf_counter()
            status = await controller.health()
            times.append((time.perf_counter() - start) * 1000)
        return status, times

    result, times = asyncio.run(samples())
    print(
        f"12 samples, 3 mock peers delayed 20 ms each, median {statistics.median(times):.2f} ms, ready={result['ready']}"
    )
    assert result["ready"] is False and result["peers"] == {
        "discovery": False,
        "verification": False,
        "warden": True,
    }


@pytest.mark.parametrize(
    "budget, insufficient", [("25", True), ("30", False), ("", None), ("²", None)]
)
def test_budget_warning_does_not_alter_peer_readiness(
    controller, monkeypatch, budget, insufficient
):
    monkeypatch.setenv("LAB_RUN_REQUEST_BUDGET", budget)
    monkeypatch.setattr(controller.httpx, "AsyncClient", lambda **_: HealthPeers({}))
    result = asyncio.run(controller.health())
    assert result["ready"] and all(result["peers"].values())
    assert result["warden_policy"]["budget_insufficient"] is insufficient
    assert result["warden_policy"]["full_suite_requests"] == 29


class RecordedRun:
    """Fabricate synthetic records only. No target, credentials, sockets or Warden dispatcher."""

    def __init__(self, controller, number, violations=(), error=None):
        self.c = controller
        self.run = f"run-offline-{number}"
        self.revision = f"lab-rev-{number}"
        self.error = error
        self.violations = violations
        self.receipts, self.records = [], []
        self.proofs = {}
        self.stop_count = 0
        self.block = None
        self.trigger = None
        self.halt_trigger = None
        self.halt_block = None

    def dispatch_proof(self, plan, status_code=200):
        i = len(self.receipts) + 1
        receipt_id = f"rcp-{i}"
        refs = []
        now = int(time.time() * 1000)
        self.receipts.append(
            {
                "receipt_id": receipt_id,
                "target_ref": self.c.TARGET,
                "run_id": self.run,
                "plan_id": plan,
                "outcome": "completed",
                "state": "completed",
                "started_ms": now,
                "ended_ms": now,
                "replay_blocked": False,
            }
        )
        for decision, status in (
            ("forward_attempt", None),
            ("forward_result", status_code),
        ):
            n = len(self.records) + 1
            refs.append(f"aud-{n}")
            self.records.append(
                {
                    "run_id": self.run,
                    "plan_id": plan,
                    "sequence": n,
                    "decision": decision,
                    "audit_ref": refs[-1],
                    "response_status": status,
                }
            )
        run = (
            "run-offline-1"
            if self.error == "previous_evidence" and i == 14
            else self.run
        )
        return receipt_id, refs, f"ev-{run}-{i}"

    async def peer_call(self, port, path, body):
        if path == "/discover":
            values = [
                self.dispatch_proof(f"obs-{self.run}-cap.observe_dynamic")
                for _ in range(8)
            ]
            return {
                "run_id": self.run,
                "revision": self.revision,
                "inferred_openapi": {},
                "evidence_refs": [v[2] for v in values],
                "audit_refs": [ref for v in values for ref in v[1]],
                "inventory": [
                    {
                        "method": "GET",
                        "path": p,
                        "classification": "active",
                        "revision": self.revision,
                        "evidence_ref": "ev-foreign"
                        if self.error == "inventory_binding"
                        else values[i][2],
                    }
                    for i, p in enumerate(("/api/me", "/api/bookings"))
                ],
            }
        assert path == "/verify"
        proof = {
            r["verdict"]: "violation" if r["category"] in self.violations else "secure"
            for r in self.c.RULES
        }
        amounts = FIXTURE_FARE
        if "business_logic" in self.violations:
            amounts = amounts | {"refunded_minor": 15000}
        if self.error == "inconclusive":
            proof["auth_outcome"] = "inconclusive"
        if self.error == "missing_rule":
            proof.pop("auth_outcome")
        if self.error == "contradictory_finance":
            amounts = amounts | {"refunded_minor": 14000}
        if self.error == "verification_receipt":
            self.proofs["own_alice"] = "rcp-absent"
        refs = list(body["evidence"].values())
        if self.error == "evidence":
            refs[1] = refs[0]
        return {
            **proof,
            "financial_records": {"alice": amounts, "bob": CONTROL},
            "statuses": {k: self.status_code(k) for k in self.proofs},
            "receipt_ids": self.proofs,
            "evidence_refs": dict.fromkeys(refs)
            if self.error == "evidence_type"
            else refs,
        }

    def status_code(self, name):
        # The saved secure controls reject these checks. Every other recorded
        # response in the fixed suite is an HTTP 200, including the violations.
        if name == "media_internal" and self.error == "contradictory_status":
            return 200
        if (
            name in ("cross_primary", "cross_summary")
            and "access_control" not in self.violations
        ):
            return 403
        if name == "restricted_bob" and "api_hygiene" not in self.violations:
            return 403
        if name == "search_crafted" and "injection" not in self.violations:
            return 400
        if name == "me_expired" and "authentication" not in self.violations:
            return 401
        if name == "media_internal" and "server_side" not in self.violations:
            return 403
        return 200

    async def warden_call(self, method, path, token, data=None):
        if path == "/v1/execute":
            name = data["test_plan"]["plan_id"].removeprefix(self.run + "-")
            rid, refs, evidence = self.dispatch_proof(
                data["test_plan"]["plan_id"], self.status_code(name)
            )
            self.proofs[name] = rid
            if self.trigger:
                self.trigger.set()
                await self.block.wait()
            return {
                "status": "completed",
                "evidence_refs": [evidence],
                "audit_refs": refs,
            }
        if path.endswith("/halt"):
            self.stop_count += 1
            self.halt_trigger.set()
            await self.halt_block.wait()
            if self.error == "missing_halt":
                raise RuntimeError("private")
            return {
                "status": "halted",
                "halt_ref": "halt-synthetic",
                "in_flight_count": 1,
            }
        assert method == "GET" and path.startswith(f"/v1/runs/{self.run}/")
        if path.endswith("/receipts"):
            rows = self.receipts.copy()
            if self.error == "receipt_count":
                rows.pop()
            if self.error == "receipt_replay":
                rows[0] = rows[1]
            if self.error == "other_run":
                rows[0] = {**rows[0], "run_id": "run-other"}
            if self.error == "uncertain":
                rows[0] = {**rows[0], "outcome": "uncertain"}
            if self.error == "bad_time":
                rows[-1] = {**rows[-1], "ended_ms": 10**80}
            return {
                "items": rows,
                "next_cursor": "cursor" if self.error == "truncated_page" else None,
            }
        if path.endswith("/audit"):
            if self.error == "audit_unavailable":
                raise httpx.ReadTimeout("secret")
            records = self.records.copy()
            if self.error == "audit_count":
                records.pop()
            if self.error == "unexpected_decision":
                records.append(
                    {
                        **records[-1],
                        "decision": "denied",
                        "sequence": len(records) + 1,
                        "audit_ref": "aud-extra",
                    }
                )
            if self.error == "audit_binding":
                records[0] = {**records[0], "audit_ref": "aud-other"}
            if self.error == "audit_status":
                records[-1] = {**records[-1], "response_status": 200}
            return {"items": records, "next_cursor": None}
        assert path.endswith("/audit/verification")
        if self.error == "unavailable":
            raise RuntimeError("private-token-must-not-appear")
        return {
            "integrity": self.error
            if self.error in ("invalid", "unknown")
            else "valid",
            "completeness": "unknown"
            if self.error == "independent_count"
            else "verified",
            "checked_at": "2000-01-01T00:00:00Z"
            if self.error == "stale_audit"
            else "2999-01-01T00:00:00Z"
            if self.error == "future_audit"
            else self.c.timestamp(),
            "record_count": 1 if self.error == "chain_short" else 2000,
        }

    async def play(self, monkeypatch):
        # These are already recorded responses with no I/O to pace. Run the
        # real Pacer with the same virtual clock as its dedicated tests.
        from test_live_lab_pacing import pacer

        monkeypatch.setattr(self.c, "Pacer", lambda: pacer()[0])
        monkeypatch.setattr(self.c, "peer_call", self.peer_call)
        monkeypatch.setattr(self.c, "warden_call", self.warden_call)
        await self.c.execute_run(self.run, self.revision, self.c.timestamp())
        return await self.c.run(self.run, VIEWER)


def test_cli_status_uses_complete_accepted_evidence(
    controller, monkeypatch, tmp_path, capsys
):
    from integration.live_lab import cli, docker_cli
    from integration.live_lab.run_review import RULE_FIELDS

    assert RULE_FIELDS == {r["category"]: r["verdict"] for r in controller.RULES}
    rows = []
    for number, category in enumerate([*RULE_FIELDS, None], 1):
        d = asyncio.run(
            RecordedRun(controller, number, [category] if category else []).play(
                monkeypatch
            )
        )
        assert d["accepted"] and d["overall_verdict"] == (
            "violation" if category else "secure"
        )
        rows.append(
            {
                "run_id": d["run_id"],
                "revision": d["revision"],
                "status": "completed",
                "detail": d,
            }
        )
    clean = rows[-1]
    audit = clean["detail"]["warden_audit"]
    verified = clean["detail"]["verification"]
    for field, value in [
        ("accepted", False),
        ("rules", []),
        ("verification", {"outcome": "secure"}),
        (
            "verification",
            {**verified, "statuses": {**verified["statuses"], "me_expired": 200}},
        ),
        ("warden_audit", {**audit, "checked_at": "2999-01-01T00:00:00Z"}),
        ("warden_audit", {**audit, "checked_at": "2000-01-01T00:00:00Z"}),
        ("finding", {"run_id": clean["run_id"], "status": "open"}),
        ("receipt_reconciliation", {"matched": True}),
        ("warden_policy", {}),
        ("evidence_complete", "false"),
        ("review_required", True),
        ("receipts", []),
    ]:
        rows.append({**clean, "detail": {**clean["detail"], field: value}})
    for state in ("incomplete", "halted", "failed", "running", "queued", "stopping"):
        rows.append(
            {**clean, "status": state, "detail": {**clean["detail"], "state": state}}
        )

    operator = tmp_path / "operator.json"
    operator.write_text(json.dumps({"operator": "offline"}))
    monkeypatch.setattr(cli, "PIDS", operator)
    monkeypatch.setattr(
        cli, "private", lambda: {"operator": "offline", "gateway": "offline"}
    )
    monkeypatch.setattr(docker_cli, "active_session", lambda: tmp_path.name)
    monkeypatch.setattr(docker_cli, "compose", lambda *args: None)
    monkeypatch.setattr(docker_cli, "SESSION_ROOT", tmp_path.parent)

    def response(url, **kwargs):
        if url.endswith("/runs"):
            data = rows
        else:
            name = next(key for key, value in cli.HEALTH_URLS.items() if value == url)
            data = peer(name)
            if name == "verification":
                data["ready"] = False
        return httpx.Response(200, json=data, request=httpx.Request("GET", url))

    monkeypatch.setattr(cli.httpx, "get", response)
    for runner in (cli, docker_cli):
        runner.status()
        output = capsys.readouterr().out
        if runner is cli:
            assert "verification: degraded (HTTP 200)" in output
        results = [
            line.split()[-1] for line in output.splitlines() if line.startswith("run-")
        ]
        assert results[:7] == ["violation"] * 7
        assert results[7] == "secure"
        assert len(results) == len(rows)
        assert "secure" not in results[8:]


@pytest.mark.parametrize("dirty", [True, False])
def test_only_session_build_fields_reach_controller_snapshots(
    controller, monkeypatch, tmp_path, dirty
):
    from integration.live_lab import docker_cli

    monkeypatch.setattr(docker_cli, "SESSION_ROOT", tmp_path)
    path = tmp_path / "offline" / "secrets" / "controller.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"LAB_CONTROLLER_TOKEN": "private-mock-credential"}))
    provenance = {
        "image_digest": "sha256:" + "1" * 64,
        "implementation_sha": "a" * 40,
        "implementation_dirty": dirty,
        "diff_sha256": "unrelated-field",
    }
    docker_cli._bind_controller_build("offline", provenance)
    settings = json.loads(path.read_text())
    assert settings["LAB_CONTROLLER_TOKEN"] == "private-mock-credential"
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    snapshot = asyncio.run(RecordedRun(controller, 1).play(monkeypatch))
    assert snapshot["accepted"]
    assert snapshot["implementation_sha"] == provenance["implementation_sha"]
    assert snapshot["image_digest"] == provenance["image_digest"]
    assert snapshot["implementation_dirty"] is dirty
    assert snapshot["build_id"] == "image-" + "1" * 12 + ("-dirty" if dirty else "")
    assert "unrelated-field" not in json.dumps(snapshot)
    assert "private-mock-credential" not in json.dumps(snapshot)
    monkeypatch.setenv("LAB_IMAGE_DIGEST", "invalid-private-value")
    assert controller.build_information() == {}


@pytest.mark.parametrize(
    "error",
    [
        "unavailable",
        "invalid",
        "unknown",
        "independent_count",
        "audit_unavailable",
        "receipt_count",
        "receipt_replay",
        "other_run",
        "uncertain",
        "truncated_page",
        "audit_count",
        "unexpected_decision",
        "audit_binding",
        "audit_status",
        "chain_short",
        "verification_receipt",
        "evidence",
        "inventory_binding",
        "evidence_type",
        "bad_time",
        "stale_audit",
        "future_audit",
        "contradictory_status",
        "missing_budget",
        "missing_rule",
        "inconclusive",
        "contradictory_finance",
    ],
)
def test_rejects_untrusted_retests(controller, monkeypatch, error):
    first = asyncio.run(
        RecordedRun(controller, 1, ["business_logic"]).play(monkeypatch)
    )
    assert first["accepted"] and first["overall_verdict"] == "violation"
    assert first["verification"]["outcome"] == "secure"
    assert first["findings"][0]["financial"]["excess_minor"] == 3000
    assert (
        first["metrics"]["request_count"] == 29
        and first["receipt_reconciliation"]["matched"]
    )
    assert (
        first["warden_audit"]["record_count"] == 2000
    )  # chain-wide, not a request total
    if error == "missing_budget":
        monkeypatch.delenv("LAB_RUN_REQUEST_BUDGET")
    failed = asyncio.run(
        RecordedRun(controller, 2, ["authentication"], error).play(monkeypatch)
    )
    assert (
        failed["state"] == "incomplete"
        and not failed["accepted"]
        and failed["review_required"]
    )
    assert (
        failed["execution_complete"]
        and failed["observations"]
        and failed["findings"] == []
    )
    assert "private-token" not in json.dumps(failed)
    assert failed["error"] and not failed["metrics"]["change_to_finding_ms"]
    if error == "missing_budget":
        assert failed["error"] == "request_budget_unavailable"
    if error == "future_audit":
        assert not failed["receipt_reconciliation"]["matched"]
    if error == "contradictory_status":
        assert failed["error"] == "rule_verdicts_inconclusive"
    [case] = asyncio.run(controller.findings(VIEWER))
    assert case["status"] == "open" and case["run_id"] == first["run_id"]
    assert case["occurrences"][0]["accepted"] is False
    assert case["occurrences"][0]["lifecycle"] == "under_review"
    assert case["original_evidence_refs"] == first["findings"][0]["evidence_refs"]


def test_acceptance_write_rolls_back_all_case_changes(controller, monkeypatch):
    first = asyncio.run(
        RecordedRun(controller, 1, ["access_control"]).play(monkeypatch)
    )
    with controller.connection() as db:
        db.execute("""CREATE TRIGGER fail_second BEFORE INSERT ON findings
            WHEN NEW.category='business_logic' BEGIN SELECT RAISE(ABORT,'interrupted privately'); END""")
    second = asyncio.run(
        RecordedRun(controller, 2, ["business_logic"]).play(monkeypatch)
    )
    assert (
        second["state"] == "incomplete"
        and second["error"] == "acceptance_transaction_failed"
    )
    assert (
        second["findings"] == []
        and "T7" not in second["timestamps"]
        and "T5" not in second["timestamps"]
    )
    assert second["observations"][1]["outcome"] == "violation"
    with controller.connection() as db:
        [(status, raw)] = db.execute("SELECT status,evidence FROM findings").fetchall()
    assert status == "open" and json.loads(raw) == first["findings"][0]
    [case] = asyncio.run(controller.findings(VIEWER))
    assert [x["lifecycle"] for x in case["occurrences"]] == ["under_review", "new"]


def test_review_journal_failure_keeps_terminal_record(controller, monkeypatch):
    first = asyncio.run(
        RecordedRun(controller, 1, ["business_logic"]).play(monkeypatch)
    )
    with controller.connection() as db:
        db.execute("""CREATE TRIGGER journal_failure BEFORE INSERT ON finding_events
            BEGIN SELECT RAISE(ABORT,'internal error'); END""")
    rejected = asyncio.run(
        RecordedRun(controller, 2, error="unknown").play(monkeypatch)
    )
    assert rejected["state"] == "incomplete" and not rejected["accepted"]
    assert rejected["history_error"] == "review_history_write_failed"
    assert rejected["observations"] and "internal error" not in json.dumps(rejected)
    [case] = asyncio.run(controller.findings(VIEWER))
    assert case["run_id"] == first["run_id"] and case["history_count"] == 1


def test_terminal_snapshots_and_evidence_are_single_use(controller, monkeypatch):
    first = asyncio.run(
        RecordedRun(controller, 1, ["business_logic"]).play(monkeypatch)
    )
    second = asyncio.run(
        RecordedRun(controller, 2, ["business_logic"]).play(monkeypatch)
    )
    with pytest.raises(ValueError, match="stale run update"):
        controller.save_run(first["run_id"], first["revision"], "running", {})
    assert asyncio.run(controller.run(first["run_id"], VIEWER)) == first
    importlib.reload(controller)
    rejected = asyncio.run(
        RecordedRun(controller, 3, error="previous_evidence").play(monkeypatch)
    )
    assert (
        rejected["state"] == "incomplete"
        and rejected["error"] == "evidence_reference_reused"
    )
    assert not rejected["evidence_complete"] and not rejected["accepted"]
    [case] = asyncio.run(controller.findings(VIEWER))
    assert case["status"] == "open" and case["run_id"] == second["run_id"]
    third = asyncio.run(
        RecordedRun(controller, 4, ["authentication"]).play(monkeypatch)
    )
    assert third["accepted"] and third["finding"]["status"] == "open"
    assert [case["status"] for case in third["findings"]] == ["resolved", "open"]


def test_legacy_findings_upgrade_once_and_retain_original_evidence(controller):
    # Reopen a separate, old-format database without the new projection.
    controller.database = controller.database.with_name("legacy.sqlite3")
    key = controller.RULES[0]["finding_id"]
    with controller.connection() as db:
        db.executescript("""
            CREATE TABLE runs(run_id TEXT PRIMARY KEY, revision TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL);
            CREATE TABLE findings(finding_id TEXT PRIMARY KEY, category TEXT NOT NULL, status TEXT NOT NULL, first_revision TEXT NOT NULL, last_revision TEXT NOT NULL, evidence TEXT NOT NULL);
        """)
        for number in [1, 2]:
            case = {
                "finding_id": key,
                "status": "open",
                "category": "access_control",
                "run_id": f"run-original-{number}",
                "revision": f"lab-rev-{number}",
                "evidence_refs": [f"ev-old-{number}"],
                "confirmed_at": controller.timestamp(),
            }
            old = {"finding": case} if number == 1 else {"findings": [case]}
            db.execute(
                "INSERT INTO runs VALUES(?,?,'completed',?)",
                (case["run_id"], case["revision"], json.dumps(old)),
            )
        db.execute(
            "INSERT INTO findings VALUES(?,'access_control','open','lab-rev-1','lab-rev-2',?)",
            (key, json.dumps(case)),
        )
    for _ in range(2):
        with controller.connection() as db:
            controller.initialize(db)
    [upgraded] = asyncio.run(controller.findings(VIEWER))
    assert upgraded["run_id"] == "run-original-2"
    assert upgraded["first_run_id"] == "run-original-1"
    assert upgraded["original_evidence_refs"] == ["ev-old-1"]
    assert upgraded["evidence_refs"] == ["ev-old-2"]
    assert upgraded["history_count"] == 2 and upgraded["lifecycle"] == "repeated"
    assert all(event["accepted"] is None for event in upgraded["occurrences"])


def test_case_history_and_restart(controller, monkeypatch):
    first, repeat, resolved, reopened = [
        asyncio.run(
            RecordedRun(controller, i, ["business_logic"] if i != 3 else []).play(
                monkeypatch
            )
        )
        for i in (1, 2, 3, 4)
    ]
    assert (
        first["overall_verdict"] == "violation"
        and resolved["overall_verdict"] == "secure"
    )
    assert [d["finding"]["lifecycle"] for d in (first, repeat, resolved, reopened)] == [
        "new",
        "repeated",
        "resolved",
        "reopened",
    ]
    assert resolved["finding"]["retest_run_id"] == resolved["run_id"]
    assert resolved["finding"]["run_id"] == repeat["run_id"]
    assert not set(resolved["finding"]["retest_evidence_refs"]).intersection(
        repeat["finding"]["evidence_refs"]
    )
    assert "retest_run_id" not in reopened["finding"]
    for number in range(5, 39):
        controller.save_run(
            f"run-padding-{number}", f"lab-rev-{number}", "completed", {}
        )
    importlib.reload(controller)
    with TestClient(controller.app) as client:
        client.headers["Authorization"] = VIEWER
        [case] = client.get("/findings").json()
        assert case["history_count"] == 4 and case["status"] == "open"
        assert (
            case["first_run_id"] == first["run_id"]
            and case["latest_run_id"] == reopened["run_id"]
        )
        assert case["original_evidence_refs"] == first["finding"]["evidence_refs"]
        assert case["first_observed_at"] == first["finding"]["confirmed_at"]
        assert not any(
            x["run_id"] == first["run_id"] for x in client.get("/runs").json()
        )
        assert client.get(f"/runs/{first['run_id']}").json() == first
        path = f"/findings/{case['finding_id']}/history"
        page = client.get(path + "?limit=2").json()
        older = client.get(path + f"?limit=2&before={page['next_before']}").json()
        assert older["next_before"] is None
        assert [x["lifecycle"] for x in page["items"] + older["items"]] == [
            "reopened",
            "resolved",
            "repeated",
            "new",
        ]
        assert (
            page["items"][1]["evidence_refs"]
            == resolved["finding"]["retest_evidence_refs"]
        )
        assert client.get(path + "?limit=200").status_code == 422
        assert client.get(path, headers={"Authorization": "bad"}).status_code == 401


@pytest.fixture
def agreeing_rows(controller, monkeypatch):
    """Compare each saved run row with its evidence. Reports refuse a row that disagrees."""
    states, write = [], controller._store_run

    def checked(db, detail):
        write(db, detail)
        *row, saved = db.execute(
            "SELECT run_id,revision,status,detail FROM runs WHERE run_id=?",
            (detail["run_id"],),
        ).fetchone()
        saved = json.loads(saved)
        assert row == [saved["run_id"], saved["revision"], saved["state"]]
        states.append(row[2])

    monkeypatch.setattr(controller, "_store_run", checked)
    return states


@pytest.mark.parametrize("violations", [[], ["business_logic"]])
def test_completed_runs_never_disagree_with_their_evidence(
    controller, agreeing_rows, monkeypatch, violations
):
    asyncio.run(RecordedRun(controller, 1, violations).play(monkeypatch))
    assert set(agreeing_rows) == {"running", "completed"}


@pytest.mark.parametrize("failure", [None, "missing_halt"])
def test_stop_while_waiting_for_mocked_result(
    controller, agreeing_rows, monkeypatch, failure
):
    async def play():
        recorded = RecordedRun(controller, 1, [], failure)
        recorded.trigger = asyncio.Event()
        recorded.block = asyncio.Event()
        recorded.halt_trigger = asyncio.Event()
        recorded.halt_block = asyncio.Event()
        task = asyncio.create_task(recorded.play(monkeypatch))
        await asyncio.wait_for(recorded.trigger.wait(), timeout=3)
        assert await controller.current_role(VIEWER) == {"role": "viewer"}
        assert await controller.current_role(OPERATOR) == {"role": "operator"}
        with pytest.raises(HTTPException) as denied:
            await controller.halt(recorded.run, VIEWER)
        assert denied.value.status_code == 401
        halt = asyncio.create_task(controller.halt(recorded.run, OPERATOR))
        await asyncio.wait_for(recorded.halt_trigger.wait(), timeout=3)
        stopping = await controller.run(recorded.run, VIEWER)
        assert stopping["state"] == "stopping" and stopping["stop"]["requested_at"]
        with pytest.raises(HTTPException) as repeated:
            await controller.halt(recorded.run, OPERATOR)
        assert repeated.value.status_code == 409
        recorded.block.set()
        await asyncio.sleep(0)
        assert not task.done()
        recorded.halt_block.set()
        if failure:
            with pytest.raises(HTTPException) as unavailable:
                await halt
            assert unavailable.value.status_code == 503
        else:
            assert (await halt)["status"] == "halted"
        result = await asyncio.wait_for(task, timeout=3)
        assert recorded.stop_count == 1 and len(recorded.proofs) == 1
        assert result["state"] == ("incomplete" if failure else "halted")
        assert result["stop"]["requested_at"] == stopping["stop"]["requested_at"]
        assert result["stop"]["in_flight"] == (None if failure else 1)
        assert result["stop"]["final_receipt_count"] == 9
        assert result["stop"]["unfinished_checks"] == len(controller.TESTS) - 1
        assert result["review_required"] and not result["accepted"]
        assert not controller.halted_runs and not controller.stop_signals
        return result

    result = asyncio.run(play())
    assert set(agreeing_rows) == {"running", "stopping", result["state"]}
    importlib.reload(controller)
    assert asyncio.run(controller.run(result["run_id"], VIEWER)) == result


def test_stop_interrupted_by_restart(controller):
    controller.save_run(
        "run-abandoned",
        "lab-rev-9",
        "stopping",
        {
            "stop": {"requested_at": controller.timestamp()},
            "release_checks": {"run_id": "run-abandoned-ext", "status": "running"},
            "tests": [{"evidence_ref": "ev-existing"}],
        },
    )
    importlib.reload(controller)
    row = asyncio.run(controller.run("run-abandoned", VIEWER))
    assert (
        row["state"] == "incomplete" and row["review_required"] and not row["accepted"]
    )
    assert row["stop"]["status"] == "unconfirmed" and row["stop"]["requested_at"]
    assert row["tests"][0]["evidence_ref"] == "ev-existing"
    assert row["release_checks"]["status"] == "incomplete"
    assert not row["release_checks"]["accepted"]


def test_review_does_not_transfer_to_reopened_finding(controller, monkeypatch):
    def replay(number, violating):
        return asyncio.run(
            RecordedRun(
                controller, number, ["business_logic"] if violating else []
            ).play(monkeypatch)
        )

    first = replay(1, True)
    case = first["finding"]
    key = case["finding_id"]
    with controller.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        controller.decide_finding(db, key, first["run_id"], "confirm", "Checked")
    assert replay(2, False)["finding"]["lifecycle"] == "resolved"
    reopened = replay(3, True)["finding"]
    assert reopened["lifecycle"] == "reopened"
    assert reopened["review"]["status"] == "waiting"
    assert [r["run_id"] for r in reopened["review"]["history"]] == [first["run_id"]]
    with TestClient(controller.app) as client:
        response = client.get(f"/tickets/{key}", headers={"Authorization": VIEWER})
        assert response.json()["status"] == "awaiting_review"
        assert response.json()["decisions"][0]["decision"] == "approved"
        stale = client.post(
            f"/findings/{key}/decision",
            headers={"Authorization": OPERATOR},
            json={"run_id": first["run_id"], "decision": "confirm"},
        )
        assert stale.status_code == 409


@pytest.mark.parametrize("acknowledge", [True, False])
def test_linked_stop_is_not_reported_until_confirmed(
    controller, monkeypatch, acknowledge
):
    root = "run-linked"
    child = controller.extended_run_id(root, "ext")
    seen = []

    async def stop_only(method, path, *_):
        assert method == "POST" and path.endswith("/halt")
        seen.append(path)
        if child in path and not acknowledge:
            raise RuntimeError("missing child acknowledgement")
        return {"status": "halted", "in_flight_count": 0, "halt_ref": "halt-1"}

    monkeypatch.setattr(controller, "warden_call", stop_only)
    detail = {
        "run_id": root,
        "revision": "lab-rev-9",
        "timestamps": {"T0": controller.timestamp()},
        "tests": [],
        "planned_checks": 0,
        "metrics": {},
        "state": "running",
        "release_checks": {"run_id": child, "status": "running", "rules": []},
    }
    controller.save_run(root, detail["revision"], "running", detail)

    async def play():
        if acknowledge:
            await controller.halt(root, OPERATOR)
        else:
            with pytest.raises(HTTPException) as error:
                await controller.halt(root, OPERATOR)
            assert error.value.status_code == 503
        controller.unfinished(root, detail["release_checks"], RuntimeError())
        assert detail["release_checks"]["status"] != "halted"
        await controller.record_interruption(detail, "test_interruption")
        return await controller.run(root, VIEWER)

    row = asyncio.run(play())
    assert len(seen) == 2
    assert (
        row["state"]
        == row["release_checks"]["status"]
        == ("halted" if acknowledge else "incomplete")
    )
    assert not row["accepted"] and row["release_checks"]["review_required"]
