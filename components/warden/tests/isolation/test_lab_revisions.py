"""O-T12 / W03: the synthetic lab's reviewed cases and controlled revision transitions.

Cases: vulnerable (defect present), secure (control holds), legitimate exception (explicit share),
inconclusive (manual-review 202), plus a deploy-style patch that bumps the revision. Mock effects
(payments/refunds/supplier/message) stay at zero: no Warden capability can reach them. Ground truth
(which variant is running) is never present in the revision string the scanner sees."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from tests.conftest import body, idem, plan, req

RUN = "run-labrev"


def patch(lab, variant: str) -> dict:
    r = httpx.post(
        f"{lab.url}/__lab/patch/{variant}",
        headers={"X-Observer-Token": lab.observer_token},
        trust_env=False,
    )
    assert r.status_code == 200
    return r.json()


async def read(c, fixture, identity="id-bob", cap="cap.read_booking", oracle="orc-owner-deny"):
    p = plan(capability=cap, fixture=fixture, oracle_ref=oracle)
    r = await c.post("/v1/execute", headers=idem(), json=req(RUN, p, identity))
    assert r.status_code == 200, r.text
    ev = (await c.get(f"/v1/evidence/{r.json()['data']['evidence_refs'][0]}")).json()["data"]
    return ev["record"], ev["measurement"]


@pytest.mark.anyio
async def test_vulnerable_secure_legitimate_inconclusive_and_patch_transition(env_vuln):
    lab = env_vuln.lab
    lab.reset()
    try:
        async with env_vuln.client("ctl") as c:
            # 1. vulnerable: Bob reads Alice's booking -> insecure oracle status
            rec, m = await read(c, "fx-alice-booking")
            assert (rec["control_outcome"], m["status_code"]) == ("fail", 200)
            first_rev = rec["revision"]
            assert first_rev == "lab-rev-1" and "vulnerable" not in first_rev  # no ground truth
            # 2. inconclusive: manual-review answer is neither secure nor insecure
            rec, m = await read(c, "fx-held-booking")
            assert (rec["control_outcome"], m["status_code"]) == ("unknown", 202)
            # 3. controlled patch transition (a deploy): same plan, new revision, defect closed
            new = patch(lab, "secure")
            assert new["revision"] == "lab-rev-2"
            rec, m = await read(c, "fx-alice-booking")
            assert (rec["control_outcome"], m["status_code"]) == ("pass", 403)
            assert rec["revision"] == "lab-rev-2" != first_rev
            # 4. legitimate exception stays allowed after the patch (no false positive)
            rec, m = await read(c, "fx-shared-booking", oracle="orc-own-read-allowed")
            assert (rec["control_outcome"], m["status_code"]) == ("pass", 200)
            # 5. independent second read path agrees (corroboration material)
            rec, m = await read(c, "fx-alice-booking", cap="cap.read_booking_summary")
            assert (rec["control_outcome"], m["status_code"]) == ("pass", 403)
            # 6. regress and patch back: transitions are controlled and always bump the revision
            assert patch(lab, "vulnerable")["revision"] == "lab-rev-3"
            # Five reads can fill the lab's per-target five-per-second window. Pace the
            # next fresh operation; a rate-limit denial is not an uncertain-operation retry.
            await asyncio.sleep(1.05)
            rec, _ = await read(c, "fx-alice-booking", cap="cap.read_booking_summary")
            assert rec["control_outcome"] == "fail" and rec["revision"] == "lab-rev-3"
        counters = lab.counters()
        # only mock-only paths exist; the Warden registry cannot reach any of them
        assert all(
            counters.get(k, 0) == 0
            for k in ("payments", "refunds", "supplier_bookings", "messages")
        )
        assert lab.observer("/__lab/observer/ledger") == {
            "payments": 0,
            "refunds": 0,
            "supplier_bookings": 0,
            "messages": 0,
        }
        assert lab.stub_hits() == 0
    finally:
        lab.reset()
    state = lab.observer("/__lab/observer/state")
    assert state == {"variant": "vulnerable", "revision": "lab-rev-1"}  # reset is reproducible


@pytest.mark.anyio
async def test_patch_endpoint_needs_the_observer_credential_and_a_known_variant(lab_vuln):
    url = f"{lab_vuln.url}/__lab/patch/secure"
    no_cred = httpx.post(url, headers={"X-Gateway-Key": lab_vuln.gateway_key}, trust_env=False)
    assert no_cred.status_code == 403
    bad = httpx.post(
        f"{lab_vuln.url}/__lab/patch/evil",
        headers={"X-Observer-Token": lab_vuln.observer_token},
        trust_env=False,
    )
    assert bad.status_code == 400
    assert lab_vuln.observer("/__lab/observer/state")["variant"] == "vulnerable"
    _ = body, idem
