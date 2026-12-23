"""Product backend tests (real product logic, fixture peer = contract test)."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from benchmarks.scoring.metrics import retest_accuracy
from tests.conftest import DEPLOYER, OPERATOR, TARGET, VIEWER, Harness

RUN_GETS = [
    "/api/v1/runs/{run}",
    "/api/v1/runs/{run}/events",
    "/api/v1/runs/{run}/inventory",
    "/api/v1/runs/{run}/findings",
    "/api/v1/runs/{run}/usage",
    "/api/v1/runs/{run}/audit",
    "/api/v1/runs/{run}/approvals",
    "/api/v1/runs/{run}/report.json",
    "/api/v1/runs/{run}/report.md",
]


# ---------------------------------------------------------------- T-T01


def test_static_ui_and_health_served(harness):
    page = harness.client.get("/")
    assert page.status_code == 200
    assert "Kestrel — Security Console" in page.text
    for asset in ("/js/app.js", "/js/pages.js", "/js/logic.js", "/css/app.css"):
        assert harness.client.get(asset).status_code == 200
    health = harness.client.get("/v1/health").json()
    assert health["schema_version"] == "1.0"
    assert health["data"] == {
        "mode": "standalone",
        "revision": "unknown",
        "contract_version": "1.0",
        "ready": True,
    }
    caps = harness.client.get("/v1/capabilities").json()["data"]
    assert "mission_control_ui" in caps["capabilities"]
    assert "inferred_openapi" in caps["unsupported"]


def test_static_root_does_not_expose_source(harness):
    for path in ("/server/app.py", "/../server/app.py", "/app.py", "/.env", "/tests/conftest.py"):
        res = harness.client.get(path)
        assert res.status_code == 404, path
        assert "create_app" not in res.text


def test_meta_labels_fixture_data(harness):
    meta = harness.client.get("/api/meta").json()["data"]
    assert meta["data_origin"] == "STANDALONE FIXTURE — NOT LIVE"
    assert meta["controller"]["health"]["mode"] == "standalone_fixture"
    assert meta["controller"]["compatible"] is True


def test_security_headers(harness):
    res = harness.client.get("/")
    csp = res.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp
    assert "frame-ancestors 'none'" in csp
    assert res.headers["x-content-type-options"] == "nosniff"
    assert harness.client.get("/v1/health").headers["cache-control"] == "no-store"


# ------------------------------------------------------- auth / session


def test_requires_session(harness):
    res = harness.client.get("/api/v1/runs/fx-run-0001")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "unauthenticated"


def test_login_cookie_flags_and_token_never_returned(harness):
    res = harness.login()
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert OPERATOR not in res.text
    info = harness.client.get("/api/session")
    assert info.json()["data"]["authenticated"] is True
    assert OPERATOR not in info.text


def test_invalid_token_is_rejected_before_session_allocation(harness):
    response = harness.client.post("/api/session", json={"token": "not-a-controller-token"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
    assert harness.client.cookies.get("kestrel_session") is None
    assert len(harness.app.state.sessions) == 0


def test_successful_reauthentication_rotates_session_and_csrf(harness):
    first = harness.login()
    old_id = harness.client.cookies.get("kestrel_session")
    old_csrf = first.json()["data"]["csrf"]
    second = harness.client.post("/api/session", json={"token": OPERATOR})
    assert second.status_code == 200
    assert harness.client.cookies.get("kestrel_session") != old_id
    assert second.json()["data"]["csrf"] != old_csrf
    assert len(harness.app.state.sessions) == 1
    assert harness.app.state.sessions.get(old_id) is None


def test_login_rejects_bad_payloads(harness):
    for body in ({"token": ""}, {"token": "a b"}, {"token": 5}, {"token": "x", "extra": 1}, []):
        assert harness.client.post("/api/session", json=body).status_code == 400


def test_new_login_at_capacity_does_not_evict_existing_session(make_harness):
    h = make_harness(env={"KESTREL_MAX_SESSIONS": "1"})
    h.login()
    original_cookie = h.client.cookies.get("kestrel_session")
    rejected = h.client.post("/api/session", json={"token": "invalid-synthetic-token"})
    assert rejected.status_code == 401
    h.client.cookies.clear()
    rejected = h.client.post("/api/session", json={"token": VIEWER})
    assert rejected.status_code == 503
    assert rejected.json()["error"]["code"] == "session_capacity"
    h.client.cookies.set("kestrel_session", original_cookie)
    assert h.client.cookies.get("kestrel_session") == original_cookie
    assert h.client.get("/api/session").json()["data"]["authenticated"] is True


def test_login_requires_valid_upstream_credentials_before_admission(make_harness):
    h = make_harness(env={"KESTREL_MAX_SESSIONS": "1"})
    for token in ("invalid-synthetic-token", "test-deployer-token"):
        response = h.client.post("/api/session", json={"token": token})
        assert response.status_code == 401
        assert "set-cookie" not in response.headers
        assert len(h.app.state.sessions) == 0
    h.login()
    assert len(h.app.state.sessions) == 1


def test_login_fails_closed_when_upstream_unavailable_or_incompatible(make_harness):
    for scenario in ("unavailable", "stale_version", "delayed"):
        h = make_harness(scenario=scenario, delay=0.3, env={"KESTREL_UPSTREAM_TIMEOUT_MS": "100"})
        response = h.client.post("/api/session", json={"token": OPERATOR})
        assert response.status_code == 503
        assert "set-cookie" not in response.headers
        assert len(h.app.state.sessions) == 0


def test_shared_upstream_admission_limit_returns_429_and_preserves_session(harness, monkeypatch):
    from fixtures.controller import fixture_controller

    monkeypatch.setattr(fixture_controller, "SESSION_ADMISSION_LIMIT", 2)
    harness.login()
    response = harness.client.post("/api/session", json={"token": "invalid-synthetic-token"})
    assert response.status_code == 401
    limited = harness.client.post("/api/session", json={"token": VIEWER})
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "60"
    assert "set-cookie" not in limited.headers
    assert len(harness.app.state.sessions) == 1
    assert harness.client.get("/api/session").json()["data"]["authenticated"] is True


def test_login_rejects_fixture_admission_in_integrated_mode(make_harness):
    h = make_harness(env={"KESTREL_MODE": "integrated", "KESTREL_CONTROLLER_URL": "http://controller:8101"})
    response = h.client.post("/api/session", json={"token": OPERATOR})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "controller_mode_mismatch"
    assert len(h.app.state.sessions) == 0


def test_login_rejects_oversized_stream_without_content_length(harness):
    def chunks():
        yield b'{"token":"'
        yield b"x" * (64 * 1024)
        yield b'"}'

    response = harness.client.post("/api/session", content=chunks())
    assert response.status_code == 413


def test_invalid_content_length_is_rejected(harness):
    response = harness.client.post("/api/session", content=b"{}", headers={"content-length": "invalid"})
    assert response.status_code == 400


def test_oversized_mutation_stream_is_rejected(harness):
    harness.login()
    response = harness.client.post(
        "/api/v1/targets",
        content=iter([b"x" * (64 * 1024), b"x"]),
        headers={"X-Kestrel-CSRF": harness.csrf, "Idempotency-Key": "large-body-0001"},
    )
    assert response.status_code == 413
    assert harness.state.mutations == 0


def test_mutation_requires_csrf_and_idempotency(harness):
    harness.login()
    no_csrf = harness.post("/api/v1/targets", TARGET, csrf=False)
    assert no_csrf.status_code == 403 and no_csrf.json()["error"]["code"] == "csrf_failed"
    bad = harness.client.post(
        "/api/v1/targets",
        json={"data": TARGET},
        headers={"X-Kestrel-CSRF": harness.csrf},
    )
    assert bad.status_code == 400
    assert harness.state.mutations == 0


def test_cross_origin_post_refused(harness):
    harness.login()
    res = harness.post("/api/v1/targets", TARGET, headers={"Origin": "http://evil.example"})
    assert res.status_code == 403
    assert harness.state.mutations == 0


def test_logout_requires_csrf_and_clears_session(harness):
    harness.login()
    assert harness.client.delete("/api/session").status_code == 403
    res = harness.client.delete("/api/session", headers={"X-Kestrel-CSRF": harness.csrf})
    assert res.status_code == 200
    assert harness.client.get("/api/v1/runs/x").status_code == 401


def test_upstream_401_destroys_session(harness):
    harness.login()
    harness.state.tokens = {key: value for key, value in harness.state.tokens.items() if key != OPERATOR}
    res = harness.client.get("/api/v1/runs/fx-run-0001")
    assert res.status_code == 401
    assert harness.client.get("/api/session").json()["data"]["authenticated"] is False


def test_invalid_token_never_creates_a_session(harness):
    res = harness.client.post("/api/session", json={"token": "not-a-real-token"})
    assert res.status_code == 401
    assert harness.client.get("/api/session").json()["data"]["authenticated"] is False


# --------------------------------------------- T-T02 explicit start, GETs


def test_get_requests_are_side_effect_free(harness):
    harness.login()
    run = harness.start_run()
    before = harness.state.mutations
    runs_before = len(harness.state.runs)
    for path in RUN_GETS:
        assert harness.client.get(path.format(run=run)).status_code in {200, 404}
    harness.client.get("/api/meta")
    harness.client.get("/v1/health")
    assert harness.state.mutations == before
    assert len(harness.state.runs) == runs_before


def test_start_requires_explicit_authenticated_post(harness):
    assert harness.client.get("/api/v1/runs").status_code in {404, 405}
    harness.login()
    run = harness.start_run()
    assert re.fullmatch(r"fx-run-\d{4}", run)
    assert harness.client.get("/api/session").json()["data"]["run_ids"] == [run]


def test_idempotent_replay_does_not_duplicate_run(harness):
    harness.login()
    harness.post("/api/v1/targets", TARGET)
    body = {"target_ref": "lab-1", "revision": "r1", "limits_ref": "lab-limits"}
    first = harness.post("/api/v1/runs", body, key="same-key-123")
    second = harness.post("/api/v1/runs", body, key="same-key-123")
    assert first.json()["data"] == second.json()["data"]
    assert len(harness.state.runs) == 1


def test_viewer_cannot_start_runs(harness):
    harness.login(VIEWER)
    res = harness.post("/api/v1/targets", TARGET)
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "denied"


def test_invalid_request_bodies_never_forwarded(harness):
    harness.login()
    cases = [
        ("/api/v1/targets", {**TARGET, "authorized": "yes"}),
        ("/api/v1/targets", {**TARGET, "extra": 1}),
        ("/api/v1/targets", {**TARGET, "expires_at": "2099-01-01T00:00:00+05:30"}),
        ("/api/v1/runs", {"target_ref": "lab-1"}),
        ("/api/v1/runs/fx-run-0001/halt", {"reason_code": ""}),
        ("/api/v1/approvals/a1/decision", {"decision": "maybe", "plan_digest": "0" * 64, "reason_code": "x"}),
    ]
    for path, data in cases:
        res = harness.post(path, data)
        assert res.status_code == 400, (path, res.text)
        assert res.json()["error"]["code"] == "invalid_schema"
    assert harness.state.mutations == 0


def test_path_parameters_validated(harness):
    harness.login()
    for path in ("/api/v1/runs/..%2Fhealth", "/api/v1/runs/a%20b/events", "/api/v1/findings/%3Cx%3E"):
        assert harness.client.get(path).status_code in {400, 404}
    assert harness.client.get("/api/v1/runs/r1/findings?cursor=%0A").status_code == 400


# ----------------------------------------------- T-T03 events & failures


def test_events_ordered_and_fixture_labelled(harness):
    harness.login()
    run = harness.start_run()
    page = harness.client.get(f"/api/v1/runs/{run}/events").json()
    assert page["meta"]["data_origin"] == "STANDALONE FIXTURE — NOT LIVE"
    seqs = [e["seq"] for e in page["data"]["items"]]
    assert seqs == sorted(seqs) and seqs[0] == 1
    assert {e["source"] for e in page["data"]["items"]} == {"fixture"}
    status = harness.client.get(f"/api/v1/runs/{run}").json()["data"]["status"]
    assert status == "awaiting_approval"
    later = harness.client.get(f"/api/v1/runs/{run}/events?after_seq={seqs[-1]}").json()
    assert later["data"]["items"] == []


def test_scenario_denied(make_harness):
    h = make_harness(scenario="denied")
    h.login()
    res = h.client.get("/api/v1/runs/fx-run-0001")
    assert res.status_code == 403 and res.json()["error"]["code"] == "denied"


def test_controller_not_ready_propagates_to_product_readiness(make_harness):
    """D06 / Prem's request: reachable + compatible is not enough; the Controller's
    own V1 `ready` flag must be honoured, and nothing is converted to success."""
    h = make_harness(scenario="not_ready")
    for path in ("/v1/health", "/v1/capabilities"):
        data = h.client.get(path).json()["data"]
        assert data["ready"] is False, path
    meta = h.client.get("/api/meta").json()["data"]["controller"]
    assert meta["reachable"] is True and meta["compatible"] is True
    assert meta["ready"] is False and meta["reason"] == "controller_not_ready"
    assert meta["health"]["ready"] is False

    ok = make_harness(scenario="valid")
    assert ok.client.get("/v1/health").json()["data"]["ready"] is True
    assert ok.client.get("/api/meta").json()["data"]["controller"]["reason"] is None


def test_scenario_unavailable_shows_no_data(make_harness):
    h = make_harness()
    h.login()
    h.state.scenario = "unavailable"
    res = h.client.get("/api/v1/runs/fx-run-0001/findings")
    assert res.status_code == 503
    body = res.json()
    assert "data" not in body and body["error"]["code"] == "dependency_unavailable"
    assert h.client.get("/v1/health").json()["data"]["ready"] is False
    meta = h.client.get("/api/meta").json()["data"]
    assert meta["controller"]["reachable"] is False


def test_scenario_malformed_rejected(make_harness):
    h = make_harness()
    h.login()
    run = h.start_run()
    h.state.scenario = "malformed"
    for path in RUN_GETS[:7]:
        res = h.client.get(path.format(run=run))
        assert res.status_code == 502, path
        assert res.json()["error"]["code"] == "invalid_upstream"
        assert "data" not in res.json()


def test_scenario_stale_version_rejected(make_harness):
    h = make_harness()
    h.login()
    h.state.scenario = "stale_version"
    res = h.client.get("/api/v1/runs/fx-run-0001")
    assert res.status_code == 503  # health also stale -> controller not compatible
    meta = h.client.get("/api/meta").json()["data"]
    assert meta["controller"]["reachable"] is False
    assert meta["controller"]["reason"] == "version_mismatch"


def test_scenario_empty_is_truthful(make_harness):
    h = make_harness(scenario="empty")
    h.login()
    run = h.start_run()
    assert h.client.get(f"/api/v1/runs/{run}/findings").json()["data"]["items"] == []
    inv = h.client.get(f"/api/v1/runs/{run}/inventory")
    assert inv.status_code == 404
    audit = h.client.get(f"/api/v1/runs/{run}/audit").json()["data"]
    assert audit["verification"]["integrity"] == "unknown"
    assert audit["items"] == []


def test_scenario_delayed_times_out_truthfully(make_harness):
    h = make_harness(delay=0.5, env={"KESTREL_UPSTREAM_TIMEOUT_MS": "150"})
    h.login()
    h.state.scenario = "delayed"
    res = h.client.get("/api/v1/runs/fx-run-0001")
    assert res.status_code in {503, 504}
    assert res.json()["error"]["code"] == "dependency_unavailable"


def test_out_of_order_events_rejected(harness):
    harness.login()
    run = harness.start_run()
    events = harness.fixture.state.fixture.runs[run].events
    events[0], events[1] = events[1], events[0]
    res = harness.client.get(f"/api/v1/runs/{run}/events")
    assert res.status_code == 502


# ----------------------------------------------- T-T04 inventory / graph


def test_inventory_unknowns_preserved(harness):
    harness.login()
    run = harness.start_run()
    snap = harness.client.get(f"/api/v1/runs/{run}/inventory").json()["data"]
    unknown = [e for e in snap["endpoints"] if e["classification"] == "unknown"]
    assert unknown and unknown[0]["last_seen"] is None and unknown[0]["reachable"] is None
    assert any(edge["confidence"] is None for edge in snap["edges"])


# ------------------------------------------ T-T05 findings and reports


def test_findings_paginated_and_statuses_preserved(harness):
    harness.login()
    run = harness.start_run()
    harness.approve(run)
    first = harness.client.get(f"/api/v1/runs/{run}/findings").json()["data"]
    assert first["next_cursor"] == "2"
    second = harness.client.get(f"/api/v1/runs/{run}/findings?cursor=2").json()["data"]
    statuses = [f["status"] for f in first["items"] + second["items"]]
    assert statuses == ["confirmed", "candidate", "inconclusive", "review_required"]


def test_untrusted_text_returned_as_data_not_markup(harness):
    harness.login()
    run = harness.start_run()
    harness.approve(run)
    raw = harness.client.get(f"/api/v1/runs/{run}/findings?cursor=0")
    assert raw.headers["content-type"].startswith("application/json")
    title = raw.json()["data"]["items"][1]["title"]
    assert "<img" in title  # preserved as data; the UI renders it via textContent


@pytest.mark.parametrize("extension", ["md", "json"])
@pytest.mark.parametrize(("scenario", "status"), [("valid", 404), ("denied", 403), ("malformed", 502)])
def test_report_requires_an_existing_readable_run(harness, scenario, status, extension):
    harness.login()
    harness.state.scenario = scenario
    response = harness.client.get(f"/api/v1/runs/missing/report.{extension}")
    assert response.status_code == status
    assert "content-disposition" not in response.headers
    assert "error" in response.json()
    assert harness.state.reads <= 1  # No secondary requests after a failed run read.


def test_report_json_sections_and_redaction(harness):
    harness.login()
    run = harness.start_run()
    harness.approve(run)
    res = harness.client.get(f"/api/v1/runs/{run}/report.json")
    assert res.status_code == 200
    assert "attachment" in res.headers["content-disposition"]
    report = res.json()
    assert report["report_schema"] == "kestrel.product.report"
    assert report["product"]["data_origin"] == "STANDALONE FIXTURE — NOT LIVE"
    groups = report["findings"]["data"]["groups"]
    assert len(groups["confirmed"]) == 1 and len(groups["candidate"]) == 1
    assert report["inferred_openapi"]["status"] == "unsupported"
    text = json.dumps(report)
    assert "fixture-should-be-redacted" not in text
    assert report["redactions_applied"] >= 1
    assert OPERATOR not in text


def test_report_marks_unavailable_sections(make_harness):
    h = make_harness(scenario="empty")
    h.login()
    run = h.start_run()
    report = h.client.get(f"/api/v1/runs/{run}/report.json").json()
    assert report["inventory"]["status"] == "unavailable"
    assert report["inventory"]["reason_code"] == "not_found"
    assert report["usage"]["status"] == "available"


def test_report_does_not_publish_partial_findings_as_complete(harness, monkeypatch):
    import server.app as product_app

    harness.login()
    run = harness.start_run()
    harness.approve(run)
    monkeypatch.setattr(product_app, "MAX_PAGES", 1)
    report = harness.client.get(f"/api/v1/runs/{run}/report.json").json()
    assert report["findings"]["status"] == "unavailable"
    assert report["findings"]["reason_code"] == "pagination_incomplete"
    assert "data" not in report["findings"]


def test_markdown_report_escapes_untrusted(harness):
    harness.login()
    run = harness.start_run()
    harness.approve(run)
    md = harness.client.get(f"/api/v1/runs/{run}/report.md").text
    assert "<img" not in md and "<script>" not in md
    assert "&lt;img src=x onerror=alert" in md
    assert "STANDALONE FIXTURE" in md
    assert "This entry is **not** a confirmed vulnerability." in md


def test_ticket_download(harness):
    harness.login()
    run = harness.start_run()
    harness.approve(run)
    fid = f"fx-finding-{run}-2"
    res = harness.client.get(f"/api/v1/findings/{fid}/ticket.md")
    assert res.status_code == 200
    assert "fixture-should-be-redacted" not in res.text
    assert "REDACTED" in res.text
    assert "<script>" not in res.text


# --------------------------------------- T-T06 approvals and cost fields


def test_approval_binds_exact_digest(harness):
    harness.login()
    run = harness.start_run()
    approval = harness.client.get(f"/api/v1/runs/{run}/approvals").json()["data"]["items"][0]
    wrong = harness.post(
        f"/api/v1/approvals/{approval['approval_id']}/decision",
        {"decision": "approve", "plan_digest": "f" * 64, "reason_code": "x"},
    )
    assert wrong.status_code == 409
    ok = harness.approve(run)
    assert ok.status_code == 200
    data = ok.json()["data"]
    assert data["reviewer_ref"] == "fx-operator-1"  # from auth, not the client
    again = harness.approve(run)
    assert again.status_code == 409


def test_viewer_cannot_approve(harness):
    harness.login()
    run = harness.start_run()
    harness.login(VIEWER)
    res = harness.approve(run)
    assert res.status_code == 403


def test_usage_fields_passed_with_measurement_source(harness):
    harness.login()
    harness.post("/api/v1/targets", TARGET)
    run = harness.post(
        "/api/v1/runs", {"target_ref": "lab-1", "revision": "r1", "limits_ref": "fixture-model-limits"}
    ).json()["data"]["run_id"]
    usage = harness.client.get(f"/api/v1/runs/{run}/usage").json()["data"]
    assert usage["measurement_source"] == "fixture"
    assert (usage["actual_minor"], usage["reserved_minor"], usage["uncertain_minor"]) == (120, 40, 15)


# ------------------------------------------------------ T-T07 halt/retest


def test_halt_before_execution_confirmed(harness):
    harness.login()
    run = harness.start_run()
    res = harness.post(f"/api/v1/runs/{run}/halt", {"reason_code": "operator_stop"})
    assert res.json()["data"]["status"] == "halted"
    assert res.json()["data"].get("in_flight_count") is None


def test_halt_during_execution_uncertain(make_harness):
    h = make_harness(step_seconds=1000)
    h.login()
    run = h.start_run()
    # Advance fixture time to the approval gate deterministically.
    h.fixture.state.fixture.runs[run].created -= 1000 * 4
    h.client.get(f"/api/v1/runs/{run}")
    h.approve(run)
    status = h.client.get(f"/api/v1/runs/{run}").json()["data"]["stage"]
    assert status == "EXECUTE"
    res = h.post(f"/api/v1/runs/{run}/halt", {"reason_code": "operator_stop"})
    assert res.json()["data"]["status"] == "uncertain"


def _deploy_fixture_revision(harness, token=DEPLOYER):
    with TestClient(harness.fixture) as client:
        return client.post(
            "/v1/events/deploy",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "deploy-0001"},
            json={
                "schema_version": "1.0",
                "data": {
                    "event_id": "fixture-r2",
                    "source": "deploy",
                    "target_ref": "lab-1",
                    "previous_revision": "r1",
                    "revision": "r2",
                },
            },
        )


def test_retest_requires_new_revision(harness):
    harness.login()
    run = harness.start_run()
    harness.approve(run)
    fid = f"fx-finding-{run}-1"
    same = harness.post(f"/api/v1/findings/{fid}/retest", {"revision": "r1", "limits_ref": "lab-limits"})
    assert same.status_code == 409
    # The CI deployer moves the target to r2 (not the product UI).
    before = harness.state.mutations
    deploy = harness.client.post("/v1/events/deploy", json={})  # no product route
    assert deploy.status_code in {404, 405}
    assert harness.state.mutations == before
    assert _deploy_fixture_revision(harness, OPERATOR).status_code == 403
    assert (
        harness.post(
            f"/api/v1/findings/{fid}/retest", {"revision": "r2", "limits_ref": "lab-limits"}
        ).status_code
        == 409
    )
    assert _deploy_fixture_revision(harness).status_code == 200
    ok = harness.post(f"/api/v1/findings/{fid}/retest", {"revision": "r2", "limits_ref": "lab-limits"})
    assert ok.status_code == 200
    assert ok.json()["data"]["run_id"] in harness.client.get("/api/session").json()["data"]["run_ids"]


def _start_retest(h, index=1, *, wait=False):
    h.login()
    original = h.start_run()
    assert h.approve(original).status_code == 200
    primary = h.client.get(f"/api/v1/runs/{original}/report.json").json()
    assert primary["retest_results"]["data"]["items"] == []
    assert _deploy_fixture_revision(h).status_code == 200
    if wait:
        h.state.step_seconds = 3600
    fid = f"fx-finding-{original}-{index}"
    result = h.post(f"/api/v1/findings/{fid}/retest", {"revision": "r2", "limits_ref": "lab-limits"})
    assert result.status_code == 200
    return primary, fid, result.json()["data"]["run_id"]


@pytest.mark.parametrize(
    ("preset", "index", "outcome"),
    [
        ("fixed", 1, "fixed"),
        ("still_present", 1, "still_present"),
        ("inconclusive", 1, "inconclusive"),
        ("fixed", 3, "inconclusive"),
    ],
)
def test_synthetic_retest_outcome_survives_both_exports_and_scoring(make_harness, preset, index, outcome):
    h = make_harness(retest_outcome=preset)
    primary, fid, run = _start_retest(h, index)
    report = h.client.get(f"/api/v1/runs/{run}/report.json").json()
    assert report["run"]["data"]["status"] == "completed"
    assert report["retest_results"]["status"] == "available"
    assert report["retest_results"]["data"]["run_id"] == run
    (result,) = report["retest_results"]["data"]["items"]
    assert result["source"] == "fixture"
    assert result["finding_id"] == fid
    assert result["target_ref"] == "lab-1"
    assert (result["previous_revision"], result["revision"]) == ("r1", "r2")
    assert result["outcome"] == outcome
    assert bool(result["evidence_refs"]) == (outcome != "inconclusive")
    final = report["events"]["data"]["items"][-1]
    assert final["reason_code"] == f"fixture_retest_{outcome}"
    assert final["evidence_refs"] == result["evidence_refs"]
    assert fid in final["summary"]
    md = h.client.get(f"/api/v1/runs/{run}/report.md").text
    assert "## Synthetic retest outcome" in md and fid in md and "r1 → r2" in md
    assert "No new findings were recorded." in md
    assert f"Outcome: **{outcome.replace('_', ' ')}**" in md
    labels = {"retest_expectations": [{"invariant_ref": result["invariant_ref"], "expected": "resolved"}]}
    metric = retest_accuracy([report], labels, primary=primary)
    assert metric["value"]["value"] == {"fixed": 1.0, "still_present": 0.0, "inconclusive": None}[outcome]
    assert h.client.get(f"/api/v1/findings/{fid}").json()["data"]["revision"] == "r1"


def test_incomplete_and_halted_retests_have_no_verdict(harness):
    _, fid, run = _start_retest(harness, wait=True)
    for status in ("pending", "halted"):
        if status == "halted":
            assert harness.post(f"/api/v1/runs/{run}/halt", {"reason_code": "stop"}).status_code == 200
        report = harness.client.get(f"/api/v1/runs/{run}/report.json").json()
        assert report["run"]["data"]["status"] == status
        (result,) = report["retest_results"]["data"]["items"]
        assert result["finding_id"] == fid and result["outcome"] == "unavailable"
        assert result["evidence_refs"] == []
        assert "Outcome: **unavailable**" in harness.client.get(f"/api/v1/runs/{run}/report.md").text


@pytest.mark.parametrize(
    "change",
    [
        {"revision": "r3"},
        {"target_ref": "other"},
        {"evidence_refs": []},
        {"source": "actual"},
        {"finding_id": "fx-finding-fx-run-0001-3"},
        {"previous_revision": "r0"},
        {"invariant_ref": "wrong"},
        {"evidence_refs": [" "]},
    ],
)
def test_invalid_fixture_retest_result_is_never_published(harness, change):
    _, _, run = _start_retest(harness)
    harness.state.runs[run].retest.update(change)
    report = harness.client.get(f"/api/v1/runs/{run}/report.json").json()
    section = report["retest_results"]
    assert section["status"] == "unavailable" and "data" not in section
    assert "Outcome: **fixed**" not in harness.client.get(f"/api/v1/runs/{run}/report.md").text


# ----------------------------------------------------- T-T09 mode switch


def test_integrated_mode_refuses_fixture_controller():
    h = Harness(
        env={
            "KESTREL_MODE": "integrated",
            "KESTREL_CONTROLLER_URL": "https://controller.internal.example",
            "KESTREL_COOKIE_SECURE": "1",
        }
    )
    with h.client:
        meta = h.client.get("/api/meta").json()["data"]
        assert meta["data_origin"] == "INTEGRATED — LIVE CONTROLLER"
        assert meta["controller"]["compatible"] is False
        assert meta["controller"]["reason"] == "controller_mode_mismatch"
        assert h.client.get("/v1/health").json()["data"]["ready"] is False
        # Session cookies are Secure in integrated mode, so use a fresh store directly.
        session = h.app.state.sessions.create(OPERATOR)
        h.client.cookies.set("kestrel_session", session.session_id)
        res = h.client.get("/api/v1/runs/fx-run-0001")
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "controller_mode_mismatch"
        assert "data" not in res.json()
        assert h.state.reads == 0  # no fixture data was even requested


def test_unknown_api_route_404(harness):
    harness.login()
    assert harness.client.get("/api/v1/warden/approvals").status_code == 404
    assert harness.client.get("/api/v1/events/deploy").status_code == 404


def test_finding_display_responses_are_redacted(harness):
    harness.login()
    run = harness.start_run()
    harness.approve(run)
    page = harness.client.get(f"/api/v1/runs/{run}/findings?cursor=0").text
    one = harness.client.get(f"/api/v1/findings/fx-finding-{run}-2").text
    for text in (page, one):
        assert "fixture-should-be-redacted" not in text
        assert "Bearer [REDACTED]" in text
        assert "<img" in text  # markup is preserved as data; the UI renders it as text


def test_candidate_projection_projects_sanitized_verification_and_refuses_live_claim():
    import httpx
    from fastapi.testclient import TestClient

    from server.app import create_app
    from server.config import load_settings

    evidence_payload = {"status": "unavailable"}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/auth/session":
            assert request.headers.get("Authorization") == f"Bearer {OPERATOR}"
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": "a",
                    "data": {"authenticated": True, "mode": "standalone_fixture"},
                },
            )
        if request.url.path == "/v1/health":
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": "h",
                    "data": {
                        "mode": "standalone_fixture",
                        "revision": "r1",
                        "contract_version": "1.0",
                        "ready": True,
                    },
                },
            )
        if request.url.path == "/v1/capabilities":
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": "c",
                    "data": {
                        "mode": "standalone_fixture",
                        "revision": "r1",
                        "contract_version": "1.0",
                        "ready": True,
                        "capabilities": [],
                    },
                },
            )
        if request.url.path == "/v1/auth/session":
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": "s",
                    "data": {"authenticated": True, "mode": "standalone_fixture"},
                },
            )
        if request.url.path == "/v1/candidate/runs/run-cand-1":
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": "candidate-projection",
                    "data": {
                        "source": "synthetic_candidate",
                        "verified_live_finding": False,
                        "inventory": {"status": "unavailable"},
                        "evidence": evidence_payload,
                        "receipts": {"items": [], "next_cursor": None},
                    },
                },
            )
        return httpx.Response(404)

    app = create_app(
        load_settings({"KESTREL_MODE": "standalone"}),
        transport=httpx.MockTransport(handler),
    )
    with TestClient(app) as client:
        assert client.post("/api/session", json={"token": OPERATOR}).status_code == 200
        unavail = client.get("/api/v1/candidate/runs/run-cand-1")
        assert unavail.status_code == 200
        assert unavail.json()["data"]["evidence"] == {"status": "unavailable"}

        evidence_payload = {
            "status": "available",
            "data": {
                "status": "review_required",
                "outcome": "violation",
                "reason_code": "candidate_ownership_violation",
                "source": "actual_lab",
                "verified_live_finding": False,
                "evidence_grade": "corroborated",
                "finding": {
                    "finding_id": "cf-1",
                    "fingerprint": "cf-1",
                    "target_ref": "lab-1",
                    "revision": "rev-1",
                    "invariant_ref": "ownership-v1",
                    "title": "Candidate violation <img src=x onerror=alert(1)>",
                    "status": "review_required",
                    "severity": "high",
                    "verified_live_finding": False,
                    "source": "actual_lab",
                    "evidence_refs": ["ev-1"],
                    "owner_ref": "id-alice",
                    "business_impact": "Bearer candidate-secret-token leaked",
                    "suggested_fix": "Review authorization",
                    "updated_at": "2026-01-01T00:00:05Z",
                },
                "provenance": {
                    "evidence_ref": "ev-1",
                    "provenance_refs": ["primary", "readback"],
                    "audit_refs": ["audit-1"],
                    "policy_ref": "pol-lab",
                    "policy_revision": 1,
                },
                "redacted": True,
                "evaluated_at": "2026-01-01T00:00:05Z",
            },
        }
        avail = client.get("/api/v1/candidate/runs/run-cand-1")
        assert avail.status_code == 200
        body = avail.json()["data"]
        assert body["verified_live_finding"] is False
        assert body["evidence"]["status"] == "available"
        ev_data = body["evidence"]["data"]
        assert ev_data["verified_live_finding"] is False
        assert "candidate-secret-token" not in json.dumps(body)
        assert "Bearer [REDACTED]" in ev_data["finding"]["business_impact"]
        assert "<img" in ev_data["finding"]["title"]

        evidence_payload["data"]["verified_live_finding"] = True
        assert client.get("/api/v1/candidate/runs/run-cand-1").status_code == 502

        evidence_payload = {
            "status": "unsupported",
            "reason_code": "unsupported_schema",
        }
        unsupp = client.get("/api/v1/candidate/runs/run-cand-1")
        assert unsupp.status_code == 200
        assert unsupp.json()["data"]["evidence"]["status"] == "unsupported"


def test_fixture_controls_require_role_even_during_outage(harness):
    from fastapi.testclient import TestClient

    with TestClient(harness.fixture) as client:
        path = "/fixture/scenario/unavailable"
        assert client.post(path).status_code == 401
        assert client.post(path, headers={"Authorization": "Bearer " + VIEWER}).status_code == 403
        assert client.get("/fixture/state").status_code == 401
        operator = {"Authorization": "Bearer " + OPERATOR}
        assert client.post(path, headers=operator).status_code == 200
        assert client.post("/fixture/scenario/valid", headers=operator).status_code == 200


def test_browser_session_admission_rejects_simple_content_type_and_different_scheme(harness):
    assert (
        harness.client.post(
            "/api/session", content=json.dumps({"token": OPERATOR}), headers={"Content-Type": "text/plain"}
        ).status_code
        == 400
    )
    assert (
        harness.client.post(
            "/api/session", json={"token": OPERATOR}, headers={"Origin": "https://testserver"}
        ).status_code
        == 403
    )
    assert len(harness.app.state.sessions) == 0


def test_concurrent_admission_is_bounded_and_failed_validation_releases_slot(harness, monkeypatch):
    import asyncio
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from server import app

    entered = threading.Event()
    release = threading.Event()
    original = harness.app.state.client.call

    async def invalid_reply(*args, **kwargs):
        entered.set()
        await asyncio.to_thread(release.wait, 5)
        return {"authenticated": "yes", "mode": "standalone"}

    monkeypatch.setattr(app, "MAX_SESSION_ADMISSIONS_IN_FLIGHT", 1)
    monkeypatch.setattr(harness.app.state.client, "call", invalid_reply)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(harness.client.post, "/api/session", json={"token": OPERATOR})
        try:
            assert entered.wait(5)
            busy = harness.client.post("/api/session", json={"token": VIEWER})
            assert busy.status_code == 429
            assert "set-cookie" not in busy.headers
        finally:
            release.set()
        assert pending.result(timeout=5).status_code == 502
    assert len(harness.app.state.sessions) == 0
    monkeypatch.setattr(harness.app.state.client, "call", original)
    assert harness.login().status_code == 200
