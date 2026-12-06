"""Held-out ownership measurements scored only after all API responses are collected."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from fastapi.testclient import TestClient
from policy_support import review_for
from test_verification import fixture, input_for, inputs, measurement

from verification.api import create_app
from verification.contracts import PlanInput
from verification.repository import Repository

HERE = Path(__file__).parent
CASE_HASH = "c1497ce533ad1a205c3f487c9dbf844bb86e33970fbfde4f12900347bd34aa50"
LABEL_HASH = "adde2107745db27204d8a024e1028434e0d7021c62832aca9ec3c489644f92e6"


def sealed_json(name, expected_hash):
    data = json.loads((HERE / name).read_text(encoding="utf-8"))
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert sha256(canonical).hexdigest() == expected_hash
    return data


def post(client, operation, data, case_id):
    request_id = f"{case_id}-{operation}"
    response = client.post(
        f"/v1/{operation}",
        headers={"Idempotency-Key": request_id},
        json={"schema_version": "1.0", "request_id": request_id, "data": data},
    )
    assert response.status_code == 200, (case_id, response.text)
    return response.json()["data"]


def evaluate_case(suite, row, state_path):
    case = {**suite["defaults"], **row}
    case_id = case["id"]
    repo = Repository(state_path)
    raw = input_for(
        suite["resource"], suite["target"], run_id=f"holdout-{case_id}"
    ).model_dump()
    raw["graph_snapshot"].update(
        revision=suite["revision"], snapshot_ref=f"snapshot-z-{case_id}"
    )
    raw["target_profile"].update(
        revision=suite["revision"], identity_refs=[case["identity"]]
    )
    request = PlanInput.model_validate(raw)
    repo.install_review(review_for(request, identity_ref=case["identity"]))

    app = create_app(repo, mode="standalone", token="synthetic-evaluator")
    with TestClient(
        app, headers={"Authorization": "Bearer synthetic-evaluator"}
    ) as client:
        result = post(client, "plan", request.model_dump(), case_id)
        assert len(result["plans"]) == 1, (case_id, result)
        with repo.connect() as db:
            binding = repo.binding(db, result["plans"][0]["plan_id"])
        observed = measurement(
            binding,
            observed_access=case["access"],
            readback_access=case["access"]
            if case["independently_corroborated"]
            else None,
            positive_control_passed=case["positive_control_passed"],
            negative_control_passed=case["negative_control_passed"],
            authentication_valid=case["authentication_valid"],
            observation_complete=case["observation_complete"],
        )
        item = fixture(
            binding,
            observed,
            evidence_ref=f"measurement-{case_id}",
            control_outcome=case["control_outcome"],
            result_summary=case["summary"],
            run_id=case.get("record_run", binding.run_id),
            revision=case.get("record_revision", binding.revision),
            target_ref=case.get("record_target", binding.plan.target_ref),
        )
        repo.add_fixture(item)
        response = post(client, "verify", inputs(binding, item).model_dump(), case_id)
    status = response["status"]
    if status in {"candidate", "review_required"}:
        assert response["finding"]["status"] == status
        assert response["finding"]["evidence_refs"] == [item.record.evidence_ref]
        return "violation"
    assert response["finding"] is None
    return {
        "not_observed": "secure",
        "inconclusive": "inconclusive",
        "unsupported": "unsupported",
    }[status]


def test_labelled_ownership_heldout(tmp_path):
    suite = sealed_json("cases.json", CASE_HASH)
    observed = {}
    for row in suite["cases"]:
        case_id = row["id"]
        assert case_id not in observed
        observed[case_id] = evaluate_case(suite, row, tmp_path / f"{case_id}.sqlite3")

    expected = sealed_json("labels.json", LABEL_HASH)
    assert observed.keys() == expected.keys()
    classes = ("violation", "secure", "inconclusive", "unsupported")
    confusion = Counter((expected[key], label) for key, label in observed.items())
    print(f"Expected rows and observed columns: {', '.join(classes)}")
    for label in classes:
        print(label, *(confusion[label, predicted] for predicted in classes))
    print(f"Synthetic observations evaluated: {len(observed)}")
    assert observed == expected
