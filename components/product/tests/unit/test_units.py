"""Unit tests: config fail-closed, client hardening, sanitizer, sessions."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from server import reports
from server.config import ConfigError, load_settings
from server.controller_client import MAX_RESPONSE_BYTES, ControllerClient, UpstreamError
from server.sessions import SessionCapacityError, SessionStore

# ------------------------------------------------------------------ config


def test_config_defaults_are_standalone_loopback():
    s = load_settings({})
    assert s.mode == "standalone"
    assert s.port == 8105
    assert s.bind_host == "127.0.0.1"
    assert s.controller_url == "http://127.0.0.1:8195"
    assert s.cookie_secure is False
    assert s.data_origin_label == "STANDALONE FIXTURE — NOT LIVE"


@pytest.mark.parametrize(
    "env",
    [
        {"KESTREL_MODE": "demo"},
        {"KESTREL_MODE": "integrated"},  # missing URL: no silent fixture fallback
        {
            "KESTREL_MODE": "integrated",
            "KESTREL_CONTROLLER_URL": "https://c.example",
            "KESTREL_COOKIE_SECURE": "0",
        },
        {"KESTREL_CONTROLLER_URL": "http://10.0.0.5:8100"},  # standalone must be loopback
        {"KESTREL_CONTROLLER_URL": "http://user:pw@127.0.0.1:8195"},
        {"KESTREL_CONTROLLER_URL": "http://127.0.0.1:8195/v1"},
        {"KESTREL_CONTROLLER_URL": "http://127.0.0.1:8195?x=1"},
        {"KESTREL_CONTROLLER_URL": "file:///etc/passwd"},
        {"KESTREL_CONTRACT_VERSION": "2.0"},
        {"KESTREL_PORT": "70000"},
        {"KESTREL_PORT": "abc"},
        {"KESTREL_UPSTREAM_TIMEOUT_MS": "10"},
        {"KESTREL_BIND_HOST": "0.0.0.0"},  # needs explicit opt-in
        {"KESTREL_BIND_HOST": "localhost; rm"},
    ],
)
def test_config_fails_closed(env):
    with pytest.raises(ConfigError):
        load_settings(env)


def test_config_integrated_and_container_bind():
    s = load_settings(
        {
            "KESTREL_MODE": "integrated",
            "KESTREL_CONTROLLER_URL": "https://controller.internal.example/",
            "KESTREL_BIND_HOST": "0.0.0.0",
            "KESTREL_ALLOW_NON_LOOPBACK_BIND": "1",
        }
    )
    assert s.controller_url == "https://controller.internal.example"
    assert s.cookie_secure is True
    assert s.bind_host == "0.0.0.0"
    assert s.data_origin_label == "INTEGRATED — LIVE CONTROLLER"


# ------------------------------------------------------------------ client


def test_config_bounds_idle_timeout_by_absolute_timeout():
    with pytest.raises(ConfigError):
        load_settings({"KESTREL_SESSION_TTL_S": "300", "KESTREL_SESSION_IDLE_TTL_S": "301"})
    settings = load_settings({"KESTREL_SESSION_TTL_S": "300", "KESTREL_SESSION_IDLE_TTL_S": "120"})
    assert settings.session_idle_ttl_seconds == 120


def _client(handler) -> ControllerClient:
    return ControllerClient("http://127.0.0.1:1", 1.0, transport=httpx.MockTransport(handler))


def _call(client, *args, **kwargs):
    async def go():
        try:
            return await client.call(*args, **kwargs)
        finally:
            await client.aclose()

    return asyncio.run(go())


def _env(data) -> dict:
    return {"schema_version": "1.0", "request_id": "r", "data": data}


def test_client_sends_token_and_envelope_and_unwraps():
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers.get("authorization")
        seen["idem"] = request.headers.get("idempotency-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_env({"ok": True}))

    data = _call(
        _client(handler), "POST", "/v1/runs", token="t0k", data={"a": 1}, idempotency_key="k-12345678"
    )
    assert data == {"ok": True}
    assert seen["auth"] == "Bearer t0k"
    assert seen["idem"] == "k-12345678"
    assert seen["body"]["schema_version"] == "1.0" and seen["body"]["data"] == {"a": 1}


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(200, content=b"not json"), "invalid_upstream"),
        (httpx.Response(200, content=b"[" * 100_000), "invalid_upstream"),
        (
            httpx.Response(200, content=b'{"schema_version":"1.0","request_id":"r","data":{},"data":{}}'),
            "invalid_upstream",
        ),
        (
            httpx.Response(200, content=b'{"schema_version":"1.0","request_id":"r","data":{"x":NaN}}'),
            "invalid_upstream",
        ),
        (httpx.Response(200, json=[1, 2]), "invalid_upstream"),
        (
            httpx.Response(200, json={"schema_version": "0.9", "request_id": "r", "data": {}}),
            "version_mismatch",
        ),
        (httpx.Response(200, json={**_env({}), "extra": 1}), "invalid_upstream"),
        (httpx.Response(302, headers={"location": "http://evil.example/"}), "invalid_upstream"),
        (httpx.Response(500, json={"oops": True}), "version_mismatch"),
        (
            httpx.Response(500, json={"schema_version": "1.0", "request_id": "r", "error": {"code": "x"}}),
            "invalid_upstream",
        ),
    ],
)
def test_client_rejects_bad_upstream(response, code):
    with pytest.raises(UpstreamError) as info:
        _call(_client(lambda request: response), "GET", "/v1/health")
    assert info.value.code == code


def test_client_maps_error_envelope_and_truncates_message():
    body = {
        "schema_version": "1.0",
        "request_id": "r",
        "error": {"code": "denied", "message": "m" * 500, "retryable": False},
    }
    with pytest.raises(UpstreamError) as info:
        _call(_client(lambda r: httpx.Response(403, json=body)), "GET", "/v1/health")
    assert (info.value.status, info.value.code) == (403, "denied")
    assert len(info.value.message) == 300


def test_client_caps_response_size_while_streaming():
    big = (
        b'{"schema_version":"1.0","request_id":"r","data":{"x":"' + b"a" * (MAX_RESPONSE_BYTES + 10) + b'"}}'
    )

    def handler(request):
        return httpx.Response(200, stream=httpx.ByteStream(big))

    with pytest.raises(UpstreamError) as info:
        _call(_client(handler), "GET", "/v1/health")
    assert "too large" in info.value.message


def test_client_refuses_non_contract_paths():
    with pytest.raises(UpstreamError):
        _call(_client(lambda r: httpx.Response(200, json=_env({}))), "GET", "http://evil.example/v1/x")


def test_client_unreachable_is_dependency_unavailable():
    def handler(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(UpstreamError) as info:
        _call(_client(handler), "GET", "/v1/health")
    assert (info.value.status, info.value.code, info.value.retryable) == (503, "dependency_unavailable", True)


# --------------------------------------------------------------- sanitizer


@pytest.mark.parametrize(
    ("raw", "must_not_contain", "must_contain"),
    [
        ("Authorization: Bearer abc.def-123", "abc.def-123", "Authorization: Bearer [REDACTED]"),
        ("jwt eyJhbGciOi.eyJzdWIiOiJ4.c2lnbmF0dXJl here", "eyJhbGciOi", "[REDACTED_JWT]"),
        ("password=hunter2&x=1", "hunter2", "password=[REDACTED]"),
        ('api_key: "sk-live-xyz"', "sk-live-xyz", "api_key: [REDACTED]"),
        ("card 4111 1111 1111 1111 ok", "4111 1111", "[REDACTED_NUMBER]"),
        ("bidi ‮gnp.exe and \x00null", "‮", "bidi gnp.exe"),
    ],
)
def test_sanitizer_redacts(raw, must_not_contain, must_contain):
    s = reports.Sanitizer()
    out = s.text(raw)
    assert must_not_contain not in out
    assert must_contain in out


def test_sanitizer_keeps_non_secrets_and_counts_once():
    s = reports.Sanitizer()
    assert s.text("order 1234567890123 total 99") == "order 1234567890123 total 99"  # fails Luhn
    assert s.text("token_count: 12, input_tokens=4") == "token_count: 12, input_tokens=4"
    s.text("Authorization: Bearer abcdef")
    assert s.redactions == 1
    assert len(s.text("x" * 5000)) == reports.MAX_STRING


def _finding(i, status, title):
    return {
        "finding_id": f"f{i}",
        "fingerprint": f"fp{i}",
        "target_ref": "lab-1",
        "revision": "r1",
        "invariant_ref": "BI-01",
        "title": title,
        "status": status,
        "severity": "unknown",
        "confidence": None,
        "evidence_refs": [],
        "owner_ref": None,
        "business_impact": "x",
        "suggested_fix": "y",
        "updated_at": "2026-01-01T00:00:00Z",
    }


def _report(**over):
    base = dict(
        settings_mode="standalone",
        data_origin="STANDALONE FIXTURE — NOT LIVE",
        product_revision="test",
        controller=reports.available(
            {"mode": "standalone_fixture", "revision": "fx", "contract_version": "1.0", "ready": True}
        ),
        run=reports.available(
            {
                "run_id": "r1",
                "target_ref": "lab-1",
                "revision": "r1",
                "status": "completed",
                "stage": "REPORT",
                "started_at": None,
                "ended_at": None,
            }
        ),
        events=reports.available([]),
        findings=reports.available(
            [
                _finding(1, "confirmed", "A"),
                _finding(2, "candidate", "B <script>"),
                _finding(3, "candidate", "C"),
            ]
        ),
        inventory=reports.unavailable("not_found", "Inventory not produced yet"),
        usage=reports.unavailable("dependency_unavailable", "Controller timed out"),
        audit=reports.available(
            {
                "items": [],
                "next_cursor": None,
                "verification": {
                    "integrity": "unknown",
                    "record_count": 0,
                    "checked_at": "2026-01-01T00:00:00Z",
                    "completeness": "unknown",
                },
            }
        ),
        generated_at="2026-01-01T00:00:00+00:00",
    )
    base.update(over)
    return reports.build_report(**base)


def test_report_groups_and_section_states():
    r = _report()
    assert r["report_schema"] == "kestrel.product.report" and r["report_version"] == "1.0"
    assert r["findings"]["data"]["counts"] == {
        "confirmed": 1,
        "review_required": 0,
        "reopened": 0,
        "candidate": 2,
        "inconclusive": 0,
        "resolved": 0,
    }
    assert r["inventory"] == {
        "status": "unavailable",
        "reason_code": "not_found",
        "message": "Inventory not produced yet",
    }
    for name in ("inferred_openapi", "retest_results", "evidence_content"):
        assert r[name]["status"] == "unsupported"
    assert r["limitations"][0].startswith("STANDALONE FIXTURE — NOT LIVE")


def test_report_integrated_has_no_fixture_disclaimer():
    r = _report(settings_mode="integrated", data_origin="INTEGRATED — LIVE CONTROLLER")
    assert not any("FIXTURE" in line for line in r["limitations"])


def test_markdown_escapes_and_labels_sections():
    text = reports.report_markdown(_report())
    assert "<script>" not in text and "&lt;script&gt;" in text
    assert r"_Unavailable_ — not\_found" in text  # inventory section
    assert "## Not available through Contract V1" in text
    assert r"inferred\_openapi" in text


def test_md_escaper():
    assert reports.md("[x](javascript:alert(1))") == r"\[x\]\(javascript:alert\(1\)\)"
    assert reports.md("<b>&") == "&lt;b&gt;&amp;"
    assert reports.md(None) == "unknown"


# ---------------------------------------------------------------- sessions


def test_session_store_ttl_capacity_and_csrf():
    now = [1000.0]
    store = SessionStore(60, 2, clock=lambda: now[0])
    a = store.create("tok-a")
    now[0] += 1
    b = store.create("tok-b")
    now[0] += 1
    with pytest.raises(SessionCapacityError):
        store.create("tok-c")
    assert store.get(a.session_id) is a and store.get(b.session_id) is b
    assert store.csrf_ok(b, b.csrf) and not store.csrf_ok(b, a.csrf) and not store.csrf_ok(b, None)
    assert not store.csrf_ok(b, "\u00e9" + b.csrf[1:])
    assert not store.csrf_ok(b, b.csrf + "x")
    now[0] += 61
    assert store.get(b.session_id) is None and len(store) == 0
    assert store.create("tok-c")
    for bad in ("", "a b", "x" * 5000, "tab\there"):
        with pytest.raises(ValueError):
            store.create(bad)


def test_session_remembers_bounded_runs():
    store = SessionStore(60, 2)
    s = store.create("tok")
    for i in range(60):
        s.remember_run(f"run-{i}")
    s.remember_run("run-59")
    assert len(s.run_ids) == 50 and s.run_ids[0] == "run-59"


def test_session_idle_expiry_and_absolute_lifetime():
    now = [1000.0]
    store = SessionStore(180, 2, clock=lambda: now[0], idle_ttl_seconds=60)
    session = store.create("tok")
    now[0] += 50
    assert store.get(session.session_id) is session
    now[0] += 50
    assert store.get(session.session_id) is session
    now[0] = 1180
    assert store.get(session.session_id) is None  # absolute lifetime is never extended


def test_session_idle_timeout_expires_inactive_session():
    now = [1000.0]
    store = SessionStore(180, 2, clock=lambda: now[0], idle_ttl_seconds=60)
    session = store.create("tok")
    now[0] += 61
    assert store.get(session.session_id) is None
