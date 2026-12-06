from fastapi.testclient import TestClient
from policy_support import review_for
from test_verification import fixture, input_for, inputs, measurement

from verification.api import create_app
from verification.repository import Repository


def test_sensitive_finding_requires_review_and_revocation_blocks_read(tmp_path):
    repo = Repository(tmp_path / "state.db")
    client = TestClient(create_app(repo, mode="standalone", token="service"))
    headers = {"Authorization": "Bearer service"}

    def post(path, data):
        return client.post(
            "/v1/" + path,
            headers={**headers, "Idempotency-Key": path},
            json={"schema_version": "1.0", "request_id": "r", "data": data},
        )

    inp = input_for(resource="booking-a")
    repo.install_review(review_for(inp))
    p = post("plan", inp.model_dump()).json()["data"]["plans"][0]
    with repo.connect() as db:
        b = repo.binding(db, p["plan_id"])
    item = fixture(b, measurement(b))
    repo.add_fixture(item)
    result = post("verify", inputs(b, item).model_dump()).json()["data"]
    assert result["status"] == result["finding"]["status"] == "review_required"
    assert result["finding"]["severity"] == "high"
    path = "/v1/findings/" + result["finding"]["finding_id"]
    assert client.get(path, headers=headers).json()["data"] == result["finding"]
    repo.revoke(b.run_id)
    assert client.get(path, headers=headers).status_code == 404
    assert post("verify", inputs(b, item).model_dump()).status_code == 409
