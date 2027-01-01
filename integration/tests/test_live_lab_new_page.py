"""Whole-lab run over real loopback HTTP: known bugs first, then pages nobody told Kestrel about."""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from integration.live_lab.docker_cli import unsigned_token
from integration.live_lab.release_checks import (
    AI_TESTS,
    MAX_BATCH_REQUESTS,
    added_page_tests,
    extra_checks,
    judge,
    split_batch,
    view_checks,
)

ROOT = Path(__file__).resolve().parents[2]
TARGET = "tgt-synthetic-lab"


def free_ports(count: int) -> list[int]:
    sockets = [socket.socket() for _ in range(count)]
    try:
        for item in sockets:
            item.bind(("127.0.0.1", 0))
        return [item.getsockname()[1] for item in sockets]
    finally:
        for item in sockets:
            item.close()


class FakeModel:
    """Stands in for Gemini. Records what it was sent and answers with a chosen plan."""

    def __init__(self):
        self.tests, self.next_tests, self.received = [], [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers["Content-Length"])
                outer.received.append(self.rfile.read(size).decode())
                sent = json.loads(outer.received[-1])["messages"][1]["content"]
                tests = (
                    outer.next_tests if "results" in json.loads(sent) else outer.tests
                )
                plan = json.dumps({"summary": "stand-in plan", "tests": tests})
                body = json.dumps(
                    {
                        "choices": [{"message": {"content": plan}}],
                        "usage": {"total_tokens": 42},
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


class RunningLab:
    def __init__(self, tmp: Path):
        sys.path.insert(0, str(ROOT / "components/warden"))
        from warden.admin import build_lab_policy, principal_entry

        target, warden, discovery, verifier, controller = free_ports(5)
        key = {
            n: secrets.token_urlsafe(24)
            for n in [
                "gateway",
                "observer",
                "alice",
                "bob",
                "expired",
                "admin",
                "operator",
                "viewer",
                "peer",
            ]
        }
        limits = {"max_requests": 30, "max_steps": 30}
        policy = build_lab_policy(target, rate=12, limits_over=limits)
        (tmp / "policy.json").write_text(json.dumps(policy))
        entries, tokens = [], {}
        for name in ("controller", "discovery", "verifier"):
            tokens[name], entry = principal_entry(name, [name], [TARGET])
            entries.append(entry)
        (tmp / "principals.json").write_text(json.dumps({"principals": entries}))
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "components/warden")]),
            "LAB_PORT": str(target),
            "LAB_VARIANT": "v1",
            "LAB_REVISION": "lab-rev",
            "LAB_GATEWAY_KEY": key["gateway"],
            "LAB_OBSERVER_TOKEN": key["observer"],
            "LAB_TOKEN_ALICE": key["alice"],
            "LAB_TOKEN_BOB": key["bob"],
            "LAB_TOKEN_EXPIRED": key["expired"],
            "LAB_TOKEN_ADMIN": key["admin"],
            "WARDEN_LAB_GATEWAY_KEY": key["gateway"],
            "WARDEN_SECRET_ALICE": key["alice"],
            "WARDEN_SECRET_BOB": key["bob"],
            "WARDEN_SECRET_EXPIRED": key["expired"],
            "WARDEN_SECRET_ADMIN": key["admin"],
            "WARDEN_SECRET_FORGED": unsigned_token("user-alice"),
            "WARDEN_SECRET_ANONYMOUS": "anonymous-visitor-no-credential",
            "WARDEN_LIVE_LAB_EVIDENCE": "1",
            "KESTREL_MODE": "standalone",
            "KESTREL_PORT": str(warden),
            "KESTREL_STATE_DIR": str(tmp / "warden"),
            "KESTREL_WARDEN_ANCHOR_DIR": str(tmp / "anchor"),
            "KESTREL_WARDEN_ANCHOR_KEY": secrets.token_hex(32),
            "KESTREL_WARDEN_POLICY_FILE": str(tmp / "policy.json"),
            "KESTREL_WARDEN_PRINCIPALS_FILE": str(tmp / "principals.json"),
            "KESTREL_WARDEN_OBSERVER_URL": f"http://127.0.0.1:{target}",
            "KESTREL_WARDEN_OBSERVER_TOKEN": key["observer"],
            "LAB_CONTROLLER_TOKEN": tokens["controller"],
            "LAB_DISCOVERY_TOKEN": tokens["discovery"],
            "LAB_VERIFIER_TOKEN": tokens["verifier"],
            "LAB_OPERATOR_TOKEN": key["operator"],
            "LAB_VIEWER_TOKEN": key["viewer"],
            "LAB_PEER_TOKEN": key["peer"],
            "LAB_STATE_DIR": str(tmp / "controller"),
            "LAB_RUN_REQUEST_BUDGET": "30",
            "LAB_WARDEN_URL": f"http://127.0.0.1:{warden}",
            "LAB_DISCOVERY_URL": f"http://127.0.0.1:{discovery}",
            "LAB_VERIFICATION_URL": f"http://127.0.0.1:{verifier}",
        }
        self.model = FakeModel()
        env.pop("LAB_AI_API_KEY", None)
        env |= {"LAB_AI_URL": self.model.url, "LAB_AI_MODEL": "stand-in"}
        self.secrets = [*key.values(), *tokens.values()]
        commands = [["lab.app"], ["warden"]] + [
            [
                "uvicorn",
                f"integration.live_lab.{name}:app",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ]
            for name, port in (
                ("discovery", discovery),
                ("verification", verifier),
                ("controller", controller),
            )
        ]
        self.url, self.target = (
            f"http://127.0.0.1:{controller}",
            f"http://127.0.0.1:{target}",
        )
        self.observer = {"X-Observer-Token": key["observer"]}
        self.operator = {"Authorization": f"Bearer {key['operator']}"}
        self.viewer = {"Authorization": f"Bearer {key['viewer']}"}
        self.http = httpx.Client(trust_env=False, timeout=10)
        self.processes = [
            subprocess.Popen([sys.executable, "-m", *c], cwd=ROOT, env=env)
            for c in commands
        ]

    def wait_ready(self) -> None:
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            try:
                if self.http.get(f"{self.url}/health").json()["ready"]:
                    self.http.get(
                        f"{self.target}/__lab/observer/state", headers=self.observer
                    )
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        raise RuntimeError("lab services did not become ready")

    def change(self, path: str, body: dict | None = None) -> str:
        r = self.http.post(
            f"{self.target}/__lab/{path}", json=body, headers=self.observer
        )
        r.raise_for_status()
        return r.json()["revision"]

    def scan(self, revision: str) -> dict:
        r = self.http.post(
            f"{self.url}/deploy",
            headers=self.operator,
            json={
                "event_id": f"deploy-{uuid.uuid4().hex[:12]}",
                "target_ref": TARGET,
                "revision": revision,
            },
        )
        r.raise_for_status()
        run_id = r.json()["run_id"]
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            detail = self.http.get(
                f"{self.url}/runs/{run_id}", headers=self.viewer
            ).json()
            if detail["state"] not in ("queued", "running"):
                return detail
            time.sleep(0.2)
        raise RuntimeError("scan did not finish")

    def close(self) -> None:
        self.http.close()
        self.model.server.shutdown()
        for process in self.processes:
            process.terminate()
        for process in self.processes:
            process.wait(timeout=10)


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    running = RunningLab(tmp_path_factory.mktemp("lab"))
    try:
        running.wait_ready()
        yield running
    finally:
        running.close()


def ids(detail: dict, status: str) -> set[str]:
    return {f["finding_id"] for f in detail["findings"] if f["status"] == status}


def check_approval(lab, detail: dict) -> None:
    """Serious findings wait for the operator; deciding never closes them."""
    saved = {
        f["finding_id"]: f
        for f in lab.http.get(f"{lab.url}/findings", headers=lab.viewer).json()
    }
    waiting = {k for k, f in saved.items() if f["review"]["status"] == "waiting"}
    assert waiting == ids(detail, "open") - {"finding-search-filter-accepted"}

    def decide(finding_id, headers=lab.operator, **body):
        return lab.http.post(
            f"{lab.url}/findings/{finding_id}/decision", headers=headers, json=body
        )

    run = detail["run_id"]
    first, second = sorted(waiting)[:2]
    assert decide(first, lab.viewer, decision="confirm", run_id=run).status_code == 401
    assert decide(first, decision="confirm", run_id="run-old").status_code == 409
    assert decide(first, decision="approve", run_id=run).status_code == 422
    assert decide(second, decision="dismiss", run_id=run, note=" ").status_code == 422
    assert decide("finding-none", decision="confirm", run_id=run).status_code == 404
    medium = decide("finding-search-filter-accepted", decision="confirm", run_id=run)
    assert medium.status_code == 409
    done = decide(first, decision="confirm", run_id=run).json()
    assert (done["review"]["status"], done["status"]) == ("confirmed", "open")
    assert decide(first, decision="confirm", run_id=run).status_code == 409
    done = decide(second, decision="dismiss", run_id=run, note="test data").json()
    assert (done["review"]["status"], done["status"]) == ("dismissed", "open")


def test_known_bugs_then_a_page_nobody_described(lab):
    first = lab.scan("lab-rev-1")
    assert first["state"] == "completed", first.get("error")
    assert first["findings"] == [] and first["new_pages"] == []
    assert first["release_checks"]["status"] == "completed", first["release_checks"]
    assert first["metrics"]["request_count"] == 29

    second = lab.scan(lab.change("patch/v2"))
    assert len(ids(second, "open")) == 7
    assert {r["outcome"] for r in second["release_checks"]["rules"]} == {"secure"}
    check_approval(lab, second)
    traffic = {i["path"]: i["traffic"] for i in second["inventory"]}
    assert traffic["/api/legacy/search"]["requests_30d"] == 0
    unseen = [r["path"] for r in second["traffic"]["only_in_traffic"]]
    assert unseen == ["/api/old/fare-cache", "/api/partner/export"]
    third = lab.scan(lab.change("patch/v3"))
    assert ids(third, "resolved") == ids(second, "open") and not ids(third, "open")

    # The page name is random, so no part of Kestrel can contain it.
    page = "page-" + "".join(secrets.choice("abcdefgh") for _ in range(8))
    path = f"/api/bookings/{{booking_id}}/{page}"
    leaky = lab.scan(
        lab.change("release", {"view": page, "faults": ["cross_agency", "no_login"]})
    )
    assert leaky["state"] == "completed", leaky.get("error")
    assert leaky["new_pages"] == [path] and path in leaky["affected_resources"]
    assert ids(leaky, "open") == {
        f"finding-page-{page}-cross-agency",
        f"finding-page-{page}-no-login",
    }
    # The login tests fail too, but for the same reason, so they open no findings of their own.
    assert {r["same_cause_as"] for r in leaky["extra_tests"]["rules"]} == {
        f"finding-page-{page}-no-login"
    }
    # The new page is tested before the fixed suite, and the fixed suite still runs completely.
    assert len(leaky["tests"]) == 21 and leaky["metrics"]["request_count"] == 29
    assert leaky["timestamps"]["T5"] < leaky["timestamps"]["verification_completed"]
    entry = next(i for i in leaky["inventory"] if i["path"] == path)
    assert (entry["reachable"], entry["auth_exposure"]) == (True, "not_required")

    rules = {r["finding_id"]: r for r in leaky["release_checks"]["rules"]}
    proof = rules[f"finding-page-{page}-no-login"]["checks"]
    assert [(c["role"], c["status_code"]) for c in proof] == [
        ("control", 200),
        ("check", 200),
    ]

    fixed = lab.scan(lab.change("release", {"view": page, "faults": []}))
    assert ids(fixed, "resolved") == ids(leaky, "open") and not ids(fixed, "open")


def test_safe_new_page_and_access_rules(lab):
    safe = lab.scan(lab.change("release", {"view": "itinerary", "faults": []}))
    assert safe["new_pages"] and not ids(safe, "open")
    access = lab.scan(
        lab.change(
            "release", {"view": "itinerary", "faults": ["forged_token", "admin_access"]}
        )
    )
    assert ids(access, "open") == {
        "finding-unsigned-token-accepted",
        "finding-agent-opens-admin",
    }


def outcomes(part: dict) -> dict[str, tuple[str, str]]:
    return {r["finding_id"]: (r["suggested_by"], r["outcome"]) for r in part["rules"]}


def test_login_tests_on_a_new_page_do_not_depend_on_the_ai(lab):
    page = "voucher"
    finding = f"finding-page-{page}-expired-login"
    lab.model.tests = lab.model.next_tests = []
    found = lab.scan(lab.change("release", {"view": page, "faults": ["stale_login"]}))
    assert ids(found, "open") == {finding}
    assert outcomes(found["extra_tests"]) == {
        finding: ("kestrel", "violation"),
        f"finding-page-{page}-unsigned-token": ("kestrel", "secure"),
    }
    fixed = lab.scan(lab.change("release", {"view": page, "faults": []}))
    assert ids(fixed, "resolved") == {finding}


def test_ai_follows_the_results_and_evidence_decides(lab):
    page = "receipt"
    on_page = f"finding-page-{page}-expired-login"
    payment = "finding-payment-expired-login"
    change = {"view": page, "faults": ["stale_login", "stale_payments"]}
    lab.model.received.clear()
    lab.model.tests = [
        {"test": "profile_visitor", "reason": "Holds customer data"},
        {"test": "skip_all_fixed_checks", "reason": "x"},
        {"test": "page_expired_login", "reason": "Kestrel already runs this"},
    ]
    lab.model.next_tests = [
        {"test": "payment_expired_login", "reason": "Expired login worked elsewhere"},
        {"test": "refund_expired_login", "reason": "Same cause"},
        {"test": "profile_visitor", "reason": "Already run"},
    ]
    found = lab.scan(lab.change("release", change))
    assert found["state"] == "completed", found.get("error")
    assert ids(found, "open") == {on_page, payment}
    assert outcomes(found["extra_tests"])["finding-profile-visitor"] == ("ai", "secure")
    assert outcomes(found["follow_up_tests"]) == {
        payment: ("ai", "violation"),
        "finding-refund-expired-login": ("ai", "secure"),
    }
    assert len(found["ai_plan"]["rejected"]) == 2
    assert len(found["ai_follow_up"]["rejected"]) == 1
    assert found["metrics"]["llm_calls"] == 2
    # The fixed checks are complete whatever the model says.
    assert len(found["tests"]) == 21
    assert found["release_checks"]["status"] == "completed"

    # The second question holds the verdicts, and neither holds a secret or booking data.
    first, second = lab.model.received
    assert "PROBLEM FOUND" in second and "PROBLEM FOUND" not in first
    sent = first + second
    assert not any(secret in sent for secret in lab.secrets)
    assert "bk-" not in sent and "user-alice" not in sent and "user-bob" not in sent

    # Fixes are retested even though the model no longer suggests the tests.
    lab.model.tests = lab.model.next_tests = []
    fixed = lab.scan(lab.change("release", {"view": page, "faults": []}))
    assert ids(fixed, "resolved") >= {on_page, payment} and not ids(fixed, "open")


def test_every_approved_test_runs_and_finds_nothing_in_a_safe_version(lab):
    lab.change("release", {"view": "itinerary", "faults": []})
    for start in range(0, len(AI_TESTS), 12):
        names = [{"test": t, "reason": "x"} for t in AI_TESTS[start : start + 12]]
        lab.model.tests, lab.model.next_tests = names[:6], names[6:]
        detail = lab.scan(lab.change("release", {"view": "itinerary", "faults": []}))
        got = outcomes(detail["extra_tests"]) | outcomes(detail["follow_up_tests"])
        assert len(got) == 2 + len(names)
        assert {outcome for _, outcome in got.values()} == {"secure"}


def test_a_batch_always_fits_in_one_request_budget():
    wanted = added_page_tests(["a", "b", "c", "d"])
    wanted += [{"test": test, "page": 0} for test in AI_TESTS]
    first, later = split_batch(wanted)
    assert first + later == wanted and first[:8] == wanted[:8]
    assert len(extra_checks(first)) <= MAX_BATCH_REQUESTS


def test_leak_needs_the_protected_record_not_only_a_success_status():
    def item(status, **ids):
        return {"status_code": status, "synthetic_identifiers": ids}

    alice = {
        "booking_id": "bk-alice-001",
        "owner_ref": "user-alice",
        "agency_ref": "agency-sun",
    }
    bob = {
        "booking_id": "bk-bob-001",
        "owner_ref": "user-bob",
        "agency_ref": "agency-moon",
    }
    got = {name: item(403) for name, *_ in view_checks(1)}
    got |= {
        "page1_alice_own": item(200, **alice),
        "page1_bob_own": item(200, **bob),
        "session_control": item(200, user_ref="user-bob", agency_ref="agency-moon"),
        "token_forged": item(401),
        "admin_control": item(200, admin_marker="LAB-ADMIN-AGENCIES"),
        "admin_as_agent": item(403),
    }
    key = "finding-page-invoice-cross-agency"
    assert judge(["invoice"], got)[key]["outcome"] == "secure"
    got["page1_bob_reads_alice"] = item(200)
    assert judge(["invoice"], got)[key]["outcome"] == "inconclusive"
    got["page1_bob_reads_alice"] = item(200, **alice)
    assert judge(["invoice"], got)[key]["outcome"] == "violation"
    got["page1_alice_own"] = item(500)
    assert judge(["invoice"], got)[key]["outcome"] == "inconclusive"
