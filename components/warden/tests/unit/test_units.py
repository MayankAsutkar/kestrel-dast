"""Pure-logic tests that need no lab: contract strictness, digest binding, audit chain under
concurrency, policy validation, atomic reservation, auth config."""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import timedelta

import pytest
from pydantic import ValidationError

from tests.conftest import plan
from warden.admin import TARGET, build_lab_policy, principal_entry
from warden.audit import Anchor, Audit
from warden.auth import Authenticator, AuthError
from warden.contracts import TestPlan, canonical_json, iso, utcnow
from warden.limits import Dispatcher
from warden.policy import PolicyError, evaluate_plan, parse_policy, plan_binding
from warden.storage import Storage

NOW = utcnow()


def pol(**kw):
    return parse_policy(build_lab_policy(8199, **kw), "standalone", NOW)


def test_canonical_json_is_sorted_compact_utf8_and_rejects_nan():
    assert canonical_json({"b": 1, "a": "é"}) == '{"a":"é","b":1}'.encode()
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})


def test_testplan_is_strict():
    TestPlan.model_validate(plan())
    for bad in ({"extra": 1}, {"schema_version": "2.0"}, {"plan_id": "has space"}):
        with pytest.raises(ValidationError):
            TestPlan.model_validate({**plan(), **bad})
    with pytest.raises(ValidationError):
        TestPlan.model_validate({k: v for k, v in plan().items() if k != "oracle_ref"})


def test_digest_binds_run_identity_plan_policy_limits_and_capability():
    p = pol()
    tp = TestPlan.model_validate(plan(plan_id="p1"))
    _, base = plan_binding(p, "run-1", "id-alice", tp)
    assert plan_binding(p, "run-1", "id-alice", tp)[1] == base  # deterministic
    assert plan_binding(p, "run-2", "id-alice", tp)[1] != base
    assert plan_binding(p, "run-1", "id-bob", tp)[1] != base
    assert plan_binding(p, "run-1", "id-alice", tp.model_copy(update={"plan_id": "p2"}))[1] != base
    assert plan_binding(pol(revision=2), "run-1", "id-alice", tp)[1] != base
    assert plan_binding(pol(limits_over={"max_requests": 7}), "run-1", "id-alice", tp)[1] != base
    other = build_lab_policy(8199)
    other["capabilities"][0]["evidence_fields"] = ["booking_id"]
    assert plan_binding(parse_policy(other, "standalone", NOW), "run-1", "id-alice", tp)[1] != base


def _cap(d, ref):
    """Look capabilities up by reference so adding a capability never shifts these cases."""
    return next(c for c in d["capabilities"] if c["capability_ref"] == ref)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["capabilities"][0].update(route_template="/api/payments/{booking_id}"),
        lambda d: d["capabilities"][0].update(method="POST"),
        lambda d: _cap(d, "cap.read_booking_high").update(requires_approval=False),
        lambda d: d["limits"][0].update(rate_per_second=1000),
        lambda d: d["limits"][0].update(max_concurrency=0),
        lambda d: d["limits"][0].update(max_response_bytes=10**9),
        lambda d: d.update(environment="approved_staging"),
        lambda d: d.update(expires_at=iso(utcnow() - timedelta(seconds=1))),
        lambda d: d["origins"][0].update(allowed_cidrs=[]),
        lambda d: d["identities"][0]["capabilities"].append("cap.nope"),
        lambda d: d["capabilities"].append(dict(d["capabilities"][0])),  # duplicate
        lambda d: d.update(unexpected="x"),
        lambda d: _cap(d, "cap.payment_charge").update(requires_approval=True),
        lambda d: d["fixtures"][0]["params"].update(booking_id="../x"),
    ],
)
def test_policy_validation_rejects_unsafe_bundles(mutate):
    d = build_lab_policy(8199)
    mutate(d)
    with pytest.raises(PolicyError):
        parse_policy(d, "standalone", utcnow())


def test_staging_needs_integrated_mode_organizer_authorization_and_gate():
    d = build_lab_policy(8199, environment="approved_staging")
    with pytest.raises(PolicyError):
        parse_policy(d, "integrated", NOW)
    d["organizer_authorization_ref"] = "org-auth-1"
    with pytest.raises(PolicyError):
        parse_policy(d, "integrated", NOW)
    d["isolation_release_gate_passed"] = True
    parse_policy(d, "integrated", NOW)
    with pytest.raises(PolicyError):
        parse_policy(d, "standalone", NOW)


def test_evaluate_plan_default_deny_reasons():
    p = pol()

    def ev(identity="id-alice", **kw):
        tp = TestPlan.model_validate(plan(**kw))
        return evaluate_plan(p, "r", identity, tp, NOW)

    assert ev().status == "allowed"
    prohibited = ev(capability="cap.payment_charge", fixture="fx-alice-booking")
    assert prohibited.reason_code == "prohibited_action"
    assert ev(capability="cap.observe_basic").reason_code == "capability_not_executable"
    assert ev(capability="nope").reason_code == "unknown_capability"
    assert ev(identity="id-ghost").reason_code == "identity_not_permitted"
    assert ev(target_ref="tgt-x").reason_code == "target_not_authorized"
    assert ev(policy_ref="pol-x").reason_code == "policy_ref_mismatch"
    assert ev(fixture="fx-ghost").reason_code == "fixture_not_permitted"
    assert ev(oracle_ref="orc-ghost").reason_code == "unsupported_oracle"
    assert ev(limits_ref="lim-ghost").reason_code == "unknown_limits"
    assert ev(evidence_requirements_ref="other.v9").reason_code == "unsupported_evidence_schema"
    assert ev(expires_at=iso(NOW - timedelta(seconds=1))).status == "expired"
    assert ev(capability="cap.read_booking_high").requires_approval is True


def test_audit_chain_is_contiguous_under_concurrent_writers(tmp_path):
    store = Storage(tmp_path / "s")
    audit = Audit(store, Anchor(tmp_path / "a", "k" * 32))

    def work(i):
        for j in range(15):
            audit.append(f"run-{i % 3}", None, "org|GET /x", "denied", f"r{j}")

    ts = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert audit.verify_integrity() == ("valid", 120, "chain and anchors consistent")
    seqs = [r["seq"] for r in store.query("SELECT seq FROM audit ORDER BY seq")]
    assert seqs == list(range(1, 121))


def test_audit_without_anchor_cannot_claim_valid(tmp_path):
    store = Storage(tmp_path / "s")
    Audit(store, Anchor(tmp_path / "a", "k" * 32)).append("r", None, "d", "denied", "x")
    assert Audit(store, Anchor(None, None)).verify_integrity()[0] == "unknown"


def test_reservation_is_atomic_across_threads(tmp_path):
    store = Storage(tmp_path / "s")
    p = pol(limits_over={"max_concurrency": 3, "max_requests": 100}, rate=20.0)
    lim = p.limits["lim-lab"]
    d = Dispatcher(store)
    out = []

    def go(i):
        out.append(d.reserve("run", TARGET, f"p{i}", lim, p, None))

    ts = [threading.Thread(target=go, args=(i,)) for i in range(20)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sum(r.ok for r in out) == 3
    assert {r.reason_code for r in out if not r.ok} == {"concurrency_limit"}


def test_auth_config_is_fail_closed(tmp_path):
    assert not Authenticator(None).ready
    bad = tmp_path / "p.json"
    bad.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "principal_id": "x",
                        "roles": ["root"],
                        "targets": [TARGET],
                        "token_sha256": "00" * 32,
                    }
                ]
            }
        )
    )
    assert not Authenticator(bad).ready
    wild = tmp_path / "w.json"
    _, e = principal_entry("svc", ["service"], ["*"])
    wild.write_text(json.dumps({"principals": [e]}))
    assert not Authenticator(wild).ready
    ok = tmp_path / "ok.json"
    tok, e = principal_entry("svc", ["service"], [TARGET])
    ok.write_text(json.dumps({"principals": [e]}))
    a = Authenticator(ok)
    assert a.authenticate(f"Bearer {tok}").principal_id == "svc"
    assert e["token_sha256"] == hashlib.sha256(tok.encode()).hexdigest()
    for bad_header in (None, "", "Basic abc", "Bearer wrong"):
        with pytest.raises(AuthError):
            a.authenticate(bad_header)
    with pytest.raises(AuthError) as ei:
        Authenticator(None).authenticate(f"Bearer {tok}")
    assert ei.value.status == 503


def test_reserve_refuses_halted_run_global_halt_and_fail_closed(tmp_path):
    from warden.halt import GLOBAL, HaltRegistry

    store = Storage(tmp_path / "s")
    p = pol()
    lim = p.limits["lim-lab"]
    d = Dispatcher(store)
    HaltRegistry(store).halt("run-a", "stop", "op")
    r = d.reserve("run-a", TARGET, "p1", lim, p, None)
    assert (r.ok, r.status, r.reason_code) == (False, "halted", "run_halted")
    assert d.reserve("run-b", TARGET, "p1", lim, p, None).ok
    HaltRegistry(store).halt(GLOBAL, "stop_all", "op")
    assert d.reserve("run-b", TARGET, "p2", lim, p, None).status == "halted"
    store.set_meta("fail_closed", "test")
    with store.tx() as c:
        c.execute("DELETE FROM halts")
    assert d.reserve("run-c", TARGET, "p3", lim, p, None).reason_code == "fail_closed"


def test_approval_is_consumed_exactly_once_under_concurrency(tmp_path):
    from warden.approvals import Approvals

    store = Storage(tmp_path / "s")
    p = pol(rate=20.0, limits_over={"max_concurrency": 8})
    lim = p.limits["lim-lab"]
    ap = Approvals(store)
    row = ap.request(
        "run",
        "p",
        "d" * 64,
        TARGET,
        "pol-lab",
        "controller",
        300,
        iso(utcnow() + timedelta(hours=1)),
    )
    ap.decide(row["approval_id"], "approve", "d" * 64, "ok", "reviewer-1")
    d = Dispatcher(store)
    out = []

    def go(i):
        out.append(d.reserve("run", TARGET, f"p{i}", lim, p, row["approval_id"]))

    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sum(r.ok for r in out) == 1
    assert {r.reason_code for r in out if not r.ok} == {"approval_invalid"}


def test_evidence_purge_removes_only_old_records(tmp_path):
    import sqlite3

    from warden.evidence import EvidenceStore

    store = Storage(tmp_path / "s")
    ev = EvidenceStore(store)
    m = {
        "schema_ref": "http-observation.v1",
        "status_code": 200,
        "content_type": "other",
        "body_bytes": 1,
        "truncated": False,
        "redirect_blocked": False,
        "allowlisted_fields_present": [],
    }
    old = ev.save("r", "p", TARGET, "v", "o", "unknown", m, [], [], "actual_lab", [])
    new = ev.save("r", "p", TARGET, "v", "o", "unknown", m, [], [], "actual_lab", [])
    db = sqlite3.connect(tmp_path / "s" / "warden.db")
    db.execute(
        "UPDATE evidence SET created_at=? WHERE evidence_ref=?",
        (iso(utcnow() - timedelta(days=40)), old),
    )
    db.commit()
    db.close()
    assert ev.purge_older_than(30) == 1
    assert ev.get(old) is None and ev.get(new) is not None
