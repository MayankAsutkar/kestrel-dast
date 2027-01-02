"""Release, extra and follow-up checks accept only evidence bound to exactly that check."""

import asyncio
import hashlib
import json

import pytest
from fastapi import HTTPException

from integration.live_lab import verification
from integration.live_lab.common import POLICY, TARGET
from integration.live_lab.release_checks import expected_bindings

RUN = "run-linked-ext"


def acquire(monkeypatch, change=None):
    """Serve consistent Warden evidence, with one optional change before it is hashed."""
    expected = expected_bindings([])
    first = next(iter(expected))

    async def warden_call(method, path, token):
        name = path.rsplit("ev-", 1)[1]
        measurement = {
            "schema_ref": "http-observation.v1",
            "truncated": False,
            "redirect_blocked": False,
            "execution_binding": expected[name]
            | {
                "policy_ref": POLICY,
                "policy_revision": 1,
                "receipt_id": f"rcp-{name}",
            },
        }
        if change and name == first:
            change(measurement)
        raw = json.dumps(measurement, sort_keys=True, separators=(",", ":"))
        record = {
            "evidence_ref": f"ev-{name}",
            "run_id": RUN,
            "revision": "lab-rev-2",
            "target_ref": TARGET,
            "plan_id": f"{RUN}-{name}",
            "source": "actual_lab",
            "artifact_digest": hashlib.sha256(raw.encode()).hexdigest(),
            "audit_refs": ["aud-1", "aud-2"],
        }
        return {"record": record, "measurement": measurement}

    monkeypatch.setenv("LAB_VERIFIER_TOKEN", "offline-verifier")
    monkeypatch.setattr(verification, "warden_call", warden_call)
    request = verification.VerifyRequest(
        run_id=RUN,
        revision="lab-rev-2",
        evidence={name: f"ev-{name}" for name in expected},
    )
    return asyncio.run(verification.acquire(request, expected)), set(expected)


def test_consistent_evidence_is_accepted(monkeypatch):
    acquired, names = acquire(monkeypatch)
    assert set(acquired) == names


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.update(schema_ref="http-observation.v2"),
        lambda m: m.pop("schema_ref"),
        lambda m: m["execution_binding"].update(policy_revision=2),
        lambda m: m["execution_binding"].pop("policy_revision"),
        lambda m: m["execution_binding"].update(policy_ref="pol-other"),
        lambda m: m["execution_binding"].update(identity_ref="id-other"),
        lambda m: m["execution_binding"].update(receipt_id="other"),
        lambda m: m.update(truncated=True),
    ],
)
def test_evidence_from_another_schema_policy_or_identity_is_refused(
    monkeypatch, change
):
    with pytest.raises(HTTPException) as refused:
        acquire(monkeypatch, change)
    assert refused.value.status_code == 422
