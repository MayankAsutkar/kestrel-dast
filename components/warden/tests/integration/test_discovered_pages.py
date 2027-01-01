"""Pages unknown at review time: Warden resolves them only from its own same-run observation."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from tests.conftest import body, idem, plan, req
from warden.evidence import synthetic_booking_views
from warden.gateway import GatewayResult


def script(source: str) -> GatewayResult:
    return GatewayResult(200, "application/javascript", source.encode(), False, False, "rev-1")


def release(lab, view: str, faults: list[str]):
    return httpx.post(
        lab.url + "/__lab/release",
        json={"view": view, "faults": faults},
        headers={"X-Observer-Token": lab.observer_token},
        trust_env=False,
    )


async def observe(c, run_id: str):
    r = await c.post(
        "/v1/observe",
        headers=idem(),
        json=body(
            {
                "run_id": run_id,
                "target_ref": "tgt-synthetic-lab",
                "identity_ref": "id-alice",
                "approved_observation_capability_ref": "cap.observe_release",
                "limits_ref": "lim-lab",
            }
        ),
    )
    assert r.status_code == 200, r.text


async def read(c, run_id, identity, fixture="fx-alice-view-1", capability="cap.read_booking_view"):
    r = await c.post(
        "/v1/execute",
        headers=idem(),
        json=req(run_id, plan(capability=capability, fixture=fixture), identity),
    )
    if r.status_code != 200:
        return r, None
    ref = r.json()["data"]["evidence_refs"][0]
    return r, (await c.get(f"/v1/evidence/{ref}")).json()["data"]["measurement"]


@pytest.fixture()
def lab_env(env_secure, monkeypatch):
    lab = env_secure.lab
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    claims = base64.urlsafe_b64encode(json.dumps({"sub": "user-alice"}).encode()).decode()
    monkeypatch.setenv("WARDEN_LIVE_LAB_EVIDENCE", "1")
    monkeypatch.setenv("WARDEN_SECRET_FORGED", f"{header}.{claims.rstrip('=')}.")
    monkeypatch.setenv("WARDEN_SECRET_ANONYMOUS", "anonymous-visitor-no-credential")
    env_secure.write_policy(rate=20.0)
    yield env_secure
    lab.reset()


def test_only_single_booking_page_names_are_extracted():
    assert synthetic_booking_views(
        script(
            "fetch(`/api/bookings/${id}/invoice`); fetch(`/api/bookings/${id}/a/b`);"
            "fetch(`http://evil.invalid/api/bookings/${id}/x1`); fetch(`/api/bookings/${id}/..`);"
            "fetch(`/api/bookings/${id}/%2e%2e`); fetch(`/api/bookings/${id}/q?x=1`);"
        )
    ) == ["invoice"]
    many = "".join(f"fetch(`/api/bookings/${{id}}/page-{n}`);" for n in range(9))
    assert len(synthetic_booking_views(script(many))) == 4


def test_release_input_is_bounded(lab_secure):
    for view, faults in (("../x", []), ("summary", []), ("Invoice", []), ("invoice", ["other"])):
        assert release(lab_secure, view, faults).status_code == 400


@pytest.mark.anyio
@pytest.mark.parametrize("name", ["invoice", "travel-documents"])
async def test_new_page_is_reached_and_shows_actual_access(lab_env, name):
    async with lab_env.client() as c:
        for faults, bob, visitor in (([], 403, 401), (["cross_agency", "no_login"], 200, 200)):
            assert release(lab_env.lab, name, faults).status_code == 200
            run = f"run-{name}-{len(faults)}"
            await observe(c, run)
            _, own = await read(c, run, "id-alice")
            assert own["status_code"] == 200
            assert (
                own["execution_binding"]["route_template"] == f"/api/bookings/{{booking_id}}/{name}"
            )
            _, cross = await read(c, run, "id-bob")
            _, anonymous = await read(c, run, "id-anonymous")
            assert (cross["status_code"], anonymous["status_code"]) == (bob, visitor)


@pytest.mark.anyio
async def test_undiscovered_page_and_other_runs_are_refused(lab_env):
    release(lab_env.lab, "invoice", [])
    async with lab_env.client() as c:
        before = lab_env.lab.counters().get("gateway_requests", 0)
        r, _ = await read(c, "run-unseen", "id-bob")
        assert r.status_code == 403 and "route_not_discovered" in r.text
        assert lab_env.lab.counters().get("gateway_requests", 0) == before
        await observe(c, "run-seen")
        r, _ = await read(c, "run-seen", "id-bob", fixture="fx-alice-view-2")
        assert r.status_code == 403
        r, _ = await read(c, "run-unseen-2", "id-bob")
        assert r.status_code == 403


@pytest.mark.anyio
async def test_unsigned_token_and_admin_page_follow_the_release(lab_env):
    async with lab_env.client() as c:
        for faults, me, admin in (([], 401, 403), (["forged_token", "admin_access"], 200, 200)):
            release(lab_env.lab, "invoice", faults)
            run = f"run-auth-{len(faults)}"
            _, forged = await read(c, run, "id-forged", "fx-empty", "cap.read_me")
            _, agent = await read(c, run, "id-alice", "fx-empty", "cap.read_admin")
            assert (forged["status_code"], agent["status_code"]) == (me, admin)
