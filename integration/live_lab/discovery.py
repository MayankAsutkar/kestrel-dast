"""Live observations are acquired by the real Warden observe endpoint."""
from __future__ import annotations

import os
import hashlib
import json

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from .common import LIMITS, TARGET, warden_call

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class DiscoverRequest(BaseModel):
    run_id: str
    revision: str


@app.get("/health")
async def health():
    return {"component": "discovery", "ready": bool(os.getenv("LAB_DISCOVERY_TOKEN"))}


@app.post("/discover")
async def discover(req: DiscoverRequest, authorization: str = Header(default="")):
    if authorization != f"Bearer {os.environ['LAB_PEER_TOKEN']}":
        raise HTTPException(401, "unauthorized")
    observed = await warden_call("POST", "/v1/observe", os.environ["LAB_DISCOVERY_TOKEN"], {
        "run_id": req.run_id, "target_ref": TARGET, "identity_ref": "id-alice",
        "approved_observation_capability_ref": "cap.observe_basic", "limits_ref": LIMITS,
    })
    items = observed["items"]
    inventory = []
    for item in items:
        if item["target_ref"] != TARGET or item["run_id"] != req.run_id or item["source"] != "traffic":
            raise HTTPException(502, "observation provenance mismatch")
        raw = await warden_call("GET", f"/v1/evidence/{item['evidence_ref']}", os.environ["LAB_DISCOVERY_TOKEN"])
        rec, measurement = raw["record"], raw["measurement"]
        digest = hashlib.sha256(json.dumps(measurement, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
        if (rec["evidence_ref"] != item["evidence_ref"] or rec["run_id"] != req.run_id or
            rec["target_ref"] != TARGET or rec["revision"] != req.revision or
            rec["source"] != "actual_lab" or rec["artifact_digest"] != digest or
            measurement["status_code"] != 200 or measurement["truncated"] or
            measurement["redirect_blocked"] or
            measurement.get("execution_binding", {}).get("identity_ref") != item["identity_ref"] or
            measurement["allowlisted_fields_present"] != item["field_names"]):
            raise HTTPException(502, "observation evidence mismatch")
        inventory.append({
            "method": item["method"], "path": item["route_template"],
            "classification": "active", "identity_ref": item["identity_ref"],
            "revision": rec["revision"],
            "field_names": item["field_names"], "observed_at": item["observed_at"],
            "evidence_ref": item["evidence_ref"],
        })
    return {"run_id": req.run_id, "revision": req.revision, "inventory": inventory,
            "evidence_refs": [i["evidence_ref"] for i in inventory],
            "audit_refs": observed["audit_refs"]}
