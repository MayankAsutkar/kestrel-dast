from datetime import UTC, datetime, timedelta


def payload(revision="rev-a", refs=None, target="catalog"):
    expires = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    return {
        "run_id": f"run-{target}-{revision}",
        "TargetProfile": {
            "target_ref": target,
            "policy_ref": "fixture-policy",
            "revision": revision,
            "identity_refs": ["i-reader", "i-editor", "i-curator", "i-visitor"],
            "expires_at": expires,
            "environment": "synthetic_lab",
            "authorized": True,
        },
        "Limits": {
            "limits_ref": "fixture-limits",
            "deadline_at": expires,
            "max_steps": 1,
            "max_requests": 0,
            "max_retries": 0,
            "max_model_calls": 0,
            "max_cost_minor": 0,
            "currency": "INR",
        },
        "approved_observation_refs": refs if refs is not None else ["a1", "a2", "a3"],
    }


def envelope(data, version="1.0"):
    return {"schema_version": version, "request_id": "test-request", "data": data}
