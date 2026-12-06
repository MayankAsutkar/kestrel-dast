import pytest

from tests.conftest import idem, plan, req


@pytest.mark.anyio
async def test_execute_vulnerable_lab_records_fail(env_vuln):
    async with env_vuln.client() as c:
        h = await c.get("/v1/health")
        assert h.status_code == 200, h.text
        r = await c.post("/v1/execute", json=req("run-1", plan()), headers=idem())
        assert r.status_code == 200, r.text
        ref = r.json()["data"]["evidence_refs"][0]
        e = await c.get(f"/v1/evidence/{ref}")
        assert e.json()["data"]["record"]["control_outcome"] == "fail"
