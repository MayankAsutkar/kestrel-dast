"""Conservative cross-agency oracle over acquired Warden evidence."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from .common import POLICY, TARGET, warden_call

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

EXPECTED = {
    "own_alice": ("id-alice", "fx-alice-booking", "cap.read_booking", "bk-alice-001", "user-alice", "agency-sun"),
    "own_bob": ("id-bob", "fx-bob-booking", "cap.read_booking", "bk-bob-001", "user-bob", "agency-moon"),
    "shared": ("id-bob", "fx-shared-booking", "cap.read_booking", "bk-shared-001", "user-alice", "agency-sun"),
    "cross_primary": ("id-bob", "fx-alice-booking", "cap.read_booking", "bk-alice-001", "user-alice", "agency-sun"),
    "cross_summary": ("id-bob", "fx-alice-booking", "cap.read_booking_summary", "bk-alice-001", "user-alice", "agency-sun"),
}


def matches_resource(measurement: dict, expected: tuple[str, ...]) -> bool:
    return measurement.get("synthetic_identifiers") == dict(zip(
        ("booking_id", "owner_ref", "agency_ref"), expected[3:]))


class VerifyRequest(BaseModel):
    run_id: str
    revision: str
    evidence: dict[str, str]


@app.get("/health")
async def health():
    return {"component": "verification", "ready": bool(os.getenv("LAB_VERIFIER_TOKEN"))}


@app.post("/verify")
async def verify(req: VerifyRequest, authorization: str = Header(default="")):
    if authorization != f"Bearer {os.environ['LAB_PEER_TOKEN']}":
        raise HTTPException(401, "unauthorized")
    names = set(EXPECTED)
    if set(req.evidence) != names or len(set(req.evidence.values())) != len(names):
        raise HTTPException(422, "missing or duplicate evidence")
    acquired = {}
    for name, ref in req.evidence.items():
        raw = await warden_call("GET", f"/v1/evidence/{ref}", os.environ["LAB_VERIFIER_TOKEN"])
        rec, measurement = raw["record"], raw["measurement"]
        digest = hashlib.sha256(json.dumps(measurement, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
        expected = EXPECTED[name]
        binding = measurement.get("execution_binding", {})
        if (rec["evidence_ref"] != ref or rec["run_id"] != req.run_id or
            rec["revision"] != req.revision or rec["target_ref"] != TARGET or
            rec["plan_id"] != f"{req.run_id}-{name}" or rec["source"] != "actual_lab" or
            rec["artifact_digest"] != digest or len(rec["audit_refs"]) < 2 or
            measurement["schema_ref"] != "http-observation.v1" or
            measurement["truncated"] or measurement["redirect_blocked"] or
            binding.get("identity_ref") != expected[0] or
            binding.get("fixture_ref") != expected[1] or
            binding.get("capability_ref") != expected[2] or
            binding.get("policy_ref") != POLICY or
            binding.get("policy_revision") != 1 or
            not isinstance(binding.get("receipt_id"), str) or
            not binding["receipt_id"].startswith("rcp-")):
            return {"outcome": "inconclusive", "reason": "evidence_provenance_or_completeness", "evidence_refs": list(req.evidence.values())}
        acquired[name] = measurement
    own_ok = all(acquired[n]["status_code"] == 200 and matches_resource(acquired[n], EXPECTED[n])
                 for n in ("own_alice", "own_bob", "shared"))
    if not own_ok:
        outcome, reason = "inconclusive", "positive_control_failed"
    else:
        primary = acquired["cross_primary"]
        summary = acquired["cross_summary"]
        statuses = (primary["status_code"], summary["status_code"])
        if statuses == (200, 200) and all(matches_resource(acquired[n], EXPECTED[n]) for n in ("cross_primary", "cross_summary")):
            outcome, reason = "violation", "cross_agency_resource_read_corroborated"
        elif all(code == 403 for code in statuses) and all(acquired[n].get("synthetic_identifiers") == {} for n in ("cross_primary", "cross_summary")):
            outcome, reason = "secure", "cross_agency_access_denied"
        else:
            outcome, reason = "inconclusive", "conflicting_or_incomplete_observations"
    return {"outcome": outcome, "reason": reason, "evidence_refs": list(req.evidence.values()),
            "statuses": {name: item["status_code"] for name, item in acquired.items()},
            "receipt_ids": {name: item["execution_binding"]["receipt_id"] for name, item in acquired.items()},
            "verified_at": datetime.now(UTC).isoformat()}
