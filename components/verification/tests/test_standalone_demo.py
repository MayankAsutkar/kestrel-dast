"""Run with python -m pytest -qs tests/test_standalone_demo.py to see the fixture decisions."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from policy_support import review_for
from test_retest import new_request
from test_verification import fixture, input_for, inputs, measurement

from verification.api import create_app
from verification.contracts import Finding
from verification.repository import Repository


def test_standalone_fixture_demo():
    with TemporaryDirectory() as directory:
        repo = Repository(Path(directory) / "demo.sqlite3")
        app = create_app(repo, mode="standalone", token="fixture-demo-token")
        with TestClient(app) as client:
            headers = {"Authorization": "Bearer fixture-demo-token"}

            def post(operation, data):
                response = client.post(
                    f"/v1/{operation}",
                    headers={**headers, "Idempotency-Key": operation},
                    json={
                        "schema_version": "1.0",
                        "request_id": f"demo-{operation}",
                        "data": data,
                    },
                )
                assert response.status_code == 200, response.text
                return response.json()["data"]

            def ingest_observation(plan_metadata, evidence_ref, observed_access):
                # Fixtures and approvals are provisioned only by the local harness.
                with repo.connect() as db:
                    binding = repo.binding(db, plan_metadata["plan_id"])
                item = fixture(
                    binding,
                    measurement(binding, observed_access=observed_access),
                    evidence_ref=evidence_ref,
                )
                repo.add_fixture(item)
                return binding, item

            initial = input_for()
            repo.install_review(review_for(initial))
            (first_plan,) = post("plan", initial.model_dump())["plans"]
            first_binding, before = ingest_observation(
                first_plan, "demo-original-evidence", True
            )
            verified = post("verify", inputs(first_binding, before).model_dump())
            finding = verified["finding"]
            lookup_path = "/v1/findings/" + finding["finding_id"]
            assert client.get(lookup_path, headers=headers).json()["data"] == finding

            retest, _ = new_request(repo, Finding.model_validate(finding))
            (second_plan,) = post("retest-plan", retest.model_dump())["plans"]
            second_binding, after = ingest_observation(
                second_plan, "demo-retest-evidence", False
            )
            result = post(
                "retest-result",
                {
                    "finding": finding,
                    "test_plan": second_plan,
                    "evidence_refs": [after.record.evidence_ref],
                    "revision": second_binding.revision,
                },
            )
            final = client.get(lookup_path, headers=headers).json()["data"]
            assert before.record.source == after.record.source == "test_fixture"
            assert (finding["status"], finding["severity"], finding["revision"]) == (
                "candidate",
                "medium",
                "r1",
            )
            assert (result["outcome"], result["reason_code"], final["status"]) == (
                "fixed",
                "fixed_for_this_test",
                "resolved",
            )
            assert finding["evidence_refs"] == [before.record.evidence_ref]
            assert (
                final["evidence_refs"]
                == result["evidence_refs"]
                == [after.record.evidence_ref]
            )
            print(
                json.dumps(
                    {
                        "source": before.record.source,
                        "original": {
                            key: finding[key]
                            for key in (
                                "revision",
                                "status",
                                "severity",
                                "evidence_refs",
                            )
                        },
                        "retest": {
                            key: result[key]
                            for key in (
                                "revision",
                                "outcome",
                                "reason_code",
                                "evidence_refs",
                            )
                        },
                        "current_status": final["status"],
                    }
                )
            )
