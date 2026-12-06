import json

import pytest
from fastapi.testclient import TestClient
from policy_support import review_for
from test_verification import fixture, input_for, inputs, measurement

from verification.api import create_app
from verification.repository import Repository


def test_local_evidence_reader_faults_do_not_create_findings(tmp_path, monkeypatch):
    repo = Repository(tmp_path / "state.db")
    inp = input_for()
    repo.install_review(review_for(inp))
    client = TestClient(create_app(repo, mode="standalone", token="test"))
    headers = {"Authorization": "Bearer test"}

    def post(route, key, data):
        return client.post(
            "/v1/" + route,
            headers={**headers, "Idempotency-Key": key},
            json={"schema_version": "1.0", "request_id": "request", "data": data},
        )

    plan_id = post("plan", "p", inp.model_dump()).json()["data"]["plans"][0]["plan_id"]
    with repo.connect() as db:
        binding = repo.binding(db, plan_id)
    item = fixture(binding, measurement(binding))
    body = inputs(binding, item).model_dump()

    def timeout(*args):
        raise TimeoutError()

    with monkeypatch.context() as patch:
        patch.setattr(repo, "evidence", timeout)
        assert post("verify", "v", body).status_code == 503
    repo.add_fixture(item)
    repo.add_fixture(item)
    with pytest.raises(ValueError):
        repo.add_fixture(fixture(binding, measurement(binding, observed_access=False)))
    raw = item.model_dump()
    raw["measurement"]["schema_ref"] = "unknown"
    with repo.connect() as db:
        db.execute(
            "UPDATE fixtures SET body=? WHERE id=?",
            (json.dumps(raw), item.record.evidence_ref),
        )
    unavailable = post("verify", "v", body).json()["data"]
    assert unavailable["status"] == "unsupported"
    assert unavailable["finding"] is None
    with repo.connect() as db:
        db.execute(
            "UPDATE fixtures SET body=? WHERE id=?", ("{}", item.record.evidence_ref)
        )
    invalid = post("verify", "v-new", body).json()["data"]
    assert invalid == {
        "status": "inconclusive",
        "reason_code": "invalid_evidence",
        "finding": None,
    }
