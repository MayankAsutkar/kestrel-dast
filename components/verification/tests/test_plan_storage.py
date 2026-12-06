from fastapi.testclient import TestClient
from policy_support import review_for
from test_verification import input_for

from verification.api import create_app
from verification.repository import Repository


def test_revocation_blocks_idempotent_replay_and_new_planning(tmp_path):
    db = Repository(tmp_path / "state.db")
    payload = input_for()
    review = review_for(payload)
    db.install_review(review)
    client = TestClient(create_app(db, mode="standalone", token="local"))
    headers = {"Authorization": "Bearer local", "Idempotency-Key": "same"}
    body = {"schema_version": "1.0", "request_id": "req", "data": payload.model_dump()}
    first = client.post("/v1/plan", headers=headers, json=body)
    assert len(first.json()["data"]["plans"]) == 1
    db.revoke(review.run_id)
    assert client.post("/v1/plan", headers=headers, json=body).status_code == 409
    rejected = client.post(
        "/v1/plan", headers={**headers, "Idempotency-Key": "new"}, json=body
    )
    assert rejected.json()["data"]["plans"] == []
