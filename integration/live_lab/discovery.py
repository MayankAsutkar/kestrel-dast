"""Live observations are acquired by the real Warden observe endpoint."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .common import LIMITS, TARGET, warden_call

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class DiscoverRequest(BaseModel):
    run_id: str
    revision: str
    fixture: Literal["main", "secondary", "release"] = "main"
    previous_active_paths: list[str] = Field(default_factory=list, max_length=32)


def review_details(classification: str, observed_fields: list[str]) -> dict:
    recommendation = {
        "zombie": "Confirm the route is no longer needed, then retire or restrict it.",
        "shadow": "Identify an owner and review whether this route should be documented or restricted.",
    }.get(classification, "Review this route against the approved API inventory.")
    return {
        "last_seen": None,
        "last_legitimate_at": None,
        "api_version": None,
        "classification_basis": "inferred",
        "classification_reason": {
            "active": "observed_navigation",
            "shadow": "script_reference_only",
            "zombie": "previously_active_retired_still_reachable",
        }.get(classification, "insufficient_evidence"),
        "confidence": "limited_to_lab"
        if classification in ("active", "zombie")
        else "limited"
        if classification == "shadow"
        else "unknown",
        "reachable": True,
        "auth_exposure": "unknown",
        "data_categories": [],
        "observed_fields": observed_fields,
        "version_risk": "unknown",
        "owner_ref": None,
        "recommendation": recommendation,
    }


def inferred_openapi(inventory: list[dict], revision: str) -> dict:
    """Project only observed routes; response shapes and auth remain unknown."""
    paths: dict[str, dict] = {}
    for item in inventory:
        path = item["path"]
        parameters = [
            {"name": part[1:-1], "in": "path", "required": True, "schema": {}}
            for part in path.split("/")
            if part.startswith("{") and part.endswith("}")
        ]
        paths.setdefault(path, {})[item["method"].lower()] = {
            "parameters": parameters,
            "responses": {"default": {"description": "Response schema not inferred"}},
            "x-evidence-refs": [item["evidence_ref"]],
            "x-inventory-classification": item["classification"],
            "x-observation-source": item.get("observation_source", "unknown"),
            "x-reachable": item.get("reachable"),
        }
    return {
        "openapi": "3.1.0",
        "info": {"title": "Kestrel live observed API", "version": revision},
        "paths": paths,
        "x-inferred": True,
        "x-limitations": [
            "Approved synthetic observations only",
            "Script references alone do not establish reachability",
            "Authentication and response schemas not inferred",
        ],
    }


@app.get("/health")
async def health():
    return {"component": "discovery", "ready": bool(os.getenv("LAB_DISCOVERY_TOKEN"))}


@app.post("/discover")
async def discover(req: DiscoverRequest, authorization: str = Header(default="")):
    if authorization != f"Bearer {os.environ['LAB_PEER_TOKEN']}":
        raise HTTPException(401, "unauthorized")
    observed = await warden_call(
        "POST",
        "/v1/observe",
        os.environ["LAB_DISCOVERY_TOKEN"],
        {
            "run_id": req.run_id,
            "target_ref": TARGET,
            "identity_ref": "id-alice",
            "approved_observation_capability_ref": {
                "main": "cap.observe_dynamic",
                "secondary": "cap.observe_secondary",
                "release": "cap.observe_release",
            }[req.fixture],
            "limits_ref": LIMITS,
        },
    )
    items = observed["items"]
    validated = []
    measurements = {}
    for item in items:
        if (
            item["target_ref"] != TARGET
            or item["run_id"] != req.run_id
            or item["source"] != "traffic"
        ):
            raise HTTPException(502, "observation provenance mismatch")
        raw = await warden_call(
            "GET",
            f"/v1/evidence/{item['evidence_ref']}",
            os.environ["LAB_DISCOVERY_TOKEN"],
        )
        rec, measurement = raw["record"], raw["measurement"]
        digest = hashlib.sha256(
            json.dumps(
                measurement, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()
        ).hexdigest()
        if (
            rec["evidence_ref"] != item["evidence_ref"]
            or rec["run_id"] != req.run_id
            or rec["target_ref"] != TARGET
            or rec["revision"] != req.revision
            or rec["source"] != "actual_lab"
            or rec["artifact_digest"] != digest
            or measurement["status_code"] != 200
            or measurement["truncated"]
            or measurement["redirect_blocked"]
            or measurement.get("execution_binding", {}).get("identity_ref")
            != item["identity_ref"]
            or measurement["allowlisted_fields_present"] != item["field_names"]
        ):
            raise HTTPException(502, "observation evidence mismatch")
        measurements[item["route_template"]] = measurement
        validated.append((item, rec, measurement))
    entry = measurements.get("/", {})
    navigation = set(entry.get("lab_navigation_links", []))
    retired = set(entry.get("lab_retired_links", []))
    script_routes = set().union(
        *(
            set(measurement.get("lab_script_routes", []))
            for measurement in measurements.values()
        )
    )
    inventory = []
    for item, rec, measurement in validated:
        path = item["route_template"]
        if not path.startswith(("/api/", "/travel/")):
            continue
        if path in navigation:
            classification = "active"
        elif (
            path in retired
            and path in req.previous_active_paths
            and measurement.get("lab_deprecated") is True
        ):
            classification = "zombie"
        elif path in script_routes:
            classification = "shadow"
        else:
            classification = "unknown"
        inventory.append(
            {
                "method": item["method"],
                "path": item["route_template"],
                "classification": classification,
                "identity_ref": item["identity_ref"],
                "revision": rec["revision"],
                "field_names": item["field_names"],
                "observed_at": item["observed_at"],
                "evidence_ref": item["evidence_ref"],
                **review_details(classification, item["field_names"]),
                "observation_source": "direct",
            }
        )
    # Per-booking pages named only in the deployed script. They are listed as found, not yet
    # opened: reachability and login requirements come from the checks that follow.
    views = []
    for item, rec, measurement in validated:
        for view in measurement.get("lab_booking_views", []):
            views.append(view)
            inventory.append(
                {
                    "method": "GET",
                    "path": f"/api/bookings/{{booking_id}}/{view}",
                    "classification": "shadow",
                    "identity_ref": item["identity_ref"],
                    "revision": rec["revision"],
                    "field_names": [],
                    "observed_at": item["observed_at"],
                    "evidence_ref": item["evidence_ref"],
                    **review_details("shadow", []),
                    "observation_source": "script",
                    "reachable": None,
                }
            )
    return {
        "run_id": req.run_id,
        "revision": req.revision,
        "booking_views": views,
        "inventory": inventory,
        "inferred_openapi": inferred_openapi(inventory, req.revision),
        "evidence_refs": [i["evidence_ref"] for i in items],
        "audit_refs": observed["audit_refs"],
    }
