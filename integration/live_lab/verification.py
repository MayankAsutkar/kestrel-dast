"""Conservative cross-agency oracle over acquired Warden evidence."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .common import POLICY, TARGET, warden_call
from .release_checks import (
    EXTRA_TESTS,
    expected_bindings,
    extra_bindings,
    judge,
    judge_extra,
)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

EXPECTED = {
    "own_alice": (
        "id-alice",
        "fx-alice-booking",
        "cap.read_booking",
        "bk-alice-001",
        "user-alice",
        "agency-sun",
    ),
    "own_bob": (
        "id-bob",
        "fx-bob-booking",
        "cap.read_booking",
        "bk-bob-001",
        "user-bob",
        "agency-moon",
    ),
    "shared": (
        "id-bob",
        "fx-shared-booking",
        "cap.read_booking",
        "bk-shared-001",
        "user-alice",
        "agency-sun",
    ),
    "cross_primary": (
        "id-bob",
        "fx-alice-booking",
        "cap.read_booking",
        "bk-alice-001",
        "user-alice",
        "agency-sun",
    ),
    "cross_summary": (
        "id-bob",
        "fx-alice-booking",
        "cap.read_booking_summary",
        "bk-alice-001",
        "user-alice",
        "agency-sun",
    ),
    "fare_alice": (
        "id-alice",
        "fx-alice-booking",
        "cap.read_fare",
        "bk-alice-001",
        "user-alice",
        "agency-sun",
    ),
    "payment_alice": (
        "id-alice",
        "fx-alice-booking",
        "cap.read_payment_record",
        "bk-alice-001",
        "user-alice",
        "agency-sun",
    ),
    "refund_alice": (
        "id-alice",
        "fx-alice-booking",
        "cap.read_refund_record",
        "bk-alice-001",
        "user-alice",
        "agency-sun",
    ),
    "fare_bob": (
        "id-bob",
        "fx-bob-booking",
        "cap.read_fare",
        "bk-bob-001",
        "user-bob",
        "agency-moon",
    ),
    "payment_bob": (
        "id-bob",
        "fx-bob-booking",
        "cap.read_payment_record",
        "bk-bob-001",
        "user-bob",
        "agency-moon",
    ),
    "refund_bob": (
        "id-bob",
        "fx-bob-booking",
        "cap.read_refund_record",
        "bk-bob-001",
        "user-bob",
        "agency-moon",
    ),
    "me_bob": ("id-bob", "fx-empty", "cap.read_me", "", "user-bob", "agency-moon"),
    "me_expired": (
        "id-expired",
        "fx-empty",
        "cap.read_me",
        "",
        "user-bob",
        "agency-moon",
    ),
    "profile_alice": (
        "id-alice",
        "fx-empty",
        "cap.read_profile",
        "",
        "user-alice",
        "agency-sun",
    ),
    "profile_bob": (
        "id-bob",
        "fx-empty",
        "cap.read_profile",
        "",
        "user-bob",
        "agency-moon",
    ),
    "restricted_alice": (
        "id-alice",
        "fx-empty",
        "cap.read_restricted",
        "",
        "",
        "agency-sun",
    ),
    "restricted_bob": (
        "id-bob",
        "fx-empty",
        "cap.read_restricted",
        "",
        "",
        "agency-sun",
    ),
    "search_clean": ("id-alice", "fx-query-clean", "cap.search", "", "", ""),
    "search_crafted": ("id-alice", "fx-query-crafted", "cap.search", "", "", ""),
    "media_public": ("id-alice", "fx-media-public", "cap.read_media", "", "", ""),
    "media_internal": ("id-alice", "fx-media-internal", "cap.read_media", "", "", ""),
}


def matches_resource(measurement: dict, expected: tuple[str, ...]) -> bool:
    return measurement.get("synthetic_identifiers") == dict(
        zip(("booking_id", "owner_ref", "agency_ref"), expected[3:])
    )


class VerifyRequest(BaseModel):
    run_id: str
    revision: str
    evidence: dict[str, str]


class ReleaseVerifyRequest(VerifyRequest):
    views: list[str] = Field(max_length=4)


class ExtraTest(BaseModel):
    test: Literal[tuple(EXTRA_TESTS)]
    page: int = Field(ge=0, le=4)


class ExtraVerifyRequest(ReleaseVerifyRequest):
    tests: list[ExtraTest] = Field(min_length=1, max_length=20)


async def acquire(req: VerifyRequest, expected: dict[str, dict]) -> dict[str, dict]:
    """Fetch each evidence item from Warden and prove it belongs to exactly this check."""
    if set(req.evidence) != set(expected) or len(set(req.evidence.values())) != len(
        expected
    ):
        raise HTTPException(422, "missing or duplicate evidence")
    acquired = {}
    for name, ref in req.evidence.items():
        raw = await warden_call(
            "GET", f"/v1/evidence/{ref}", os.environ["LAB_VERIFIER_TOKEN"]
        )
        rec, measurement = raw["record"], raw["measurement"]
        digest = hashlib.sha256(
            json.dumps(
                measurement, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()
        ).hexdigest()
        binding = measurement.get("execution_binding", {})
        if (
            rec["evidence_ref"] != ref
            or rec["run_id"] != req.run_id
            or rec["revision"] != req.revision
            or rec["target_ref"] != TARGET
            or rec["plan_id"] != f"{req.run_id}-{name}"
            or rec["source"] != "actual_lab"
            or rec["artifact_digest"] != digest
            or len(rec["audit_refs"]) < 2
            or measurement.get("schema_ref") != "http-observation.v1"
            or measurement["truncated"]
            or measurement["redirect_blocked"]
            or binding.get("policy_ref") != POLICY
            or binding.get("policy_revision") != 1
            or not str(binding.get("receipt_id", "")).startswith("rcp-")
            or any(binding.get(key) != value for key, value in expected[name].items())
        ):
            raise HTTPException(422, f"evidence does not match the check: {name}")
        acquired[name] = measurement
    return acquired


def verified_result(results: dict, acquired: dict[str, dict]) -> dict:
    return {
        "results": results,
        "statuses": {name: item["status_code"] for name, item in acquired.items()},
        "receipt_ids": {
            name: item["execution_binding"]["receipt_id"]
            for name, item in acquired.items()
        },
        "verified_at": datetime.now(UTC).isoformat(),
    }


@app.post("/verify-release")
async def verify_release(
    req: ReleaseVerifyRequest, authorization: str = Header(default="")
):
    """Judge new pages and access rules from Warden evidence, independently of the Controller."""
    if authorization != f"Bearer {os.environ['LAB_PEER_TOKEN']}":
        raise HTTPException(401, "unauthorized")
    acquired = await acquire(req, expected_bindings(req.views))
    return verified_result(judge(req.views, acquired), acquired)


@app.post("/verify-extra")
async def verify_extra(
    req: ExtraVerifyRequest, authorization: str = Header(default="")
):
    """Judge the extra login tests with the same evidence rules. The AI has no part in this."""
    if authorization != f"Bearer {os.environ['LAB_PEER_TOKEN']}":
        raise HTTPException(401, "unauthorized")
    tests = [item.model_dump() for item in req.tests]
    if any(
        EXTRA_TESTS[t["test"]]["needs_page"] != bool(t["page"])
        or t["page"] > len(req.views)
        for t in tests
    ):
        raise HTTPException(422, "test names a page that was not observed")
    acquired = await acquire(req, extra_bindings(req.views, tests))
    return verified_result(judge_extra(req.views, tests, acquired), acquired)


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
        raw = await warden_call(
            "GET", f"/v1/evidence/{ref}", os.environ["LAB_VERIFIER_TOKEN"]
        )
        rec, measurement = raw["record"], raw["measurement"]
        digest = hashlib.sha256(
            json.dumps(
                measurement, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()
        ).hexdigest()
        expected = EXPECTED[name]
        binding = measurement.get("execution_binding", {})
        if (
            rec["evidence_ref"] != ref
            or rec["run_id"] != req.run_id
            or rec["revision"] != req.revision
            or rec["target_ref"] != TARGET
            or rec["plan_id"] != f"{req.run_id}-{name}"
            or rec["source"] != "actual_lab"
            or rec["artifact_digest"] != digest
            or len(rec["audit_refs"]) < 2
            or measurement["schema_ref"] != "http-observation.v1"
            or measurement["truncated"]
            or measurement["redirect_blocked"]
            or binding.get("identity_ref") != expected[0]
            or binding.get("fixture_ref") != expected[1]
            or binding.get("capability_ref") != expected[2]
            or binding.get("policy_ref") != POLICY
            or binding.get("policy_revision") != 1
            or not isinstance(binding.get("receipt_id"), str)
            or not binding["receipt_id"].startswith("rcp-")
        ):
            return {
                "outcome": "inconclusive",
                "reason": "evidence_provenance_or_completeness",
                "evidence_refs": list(req.evidence.values()),
            }
        acquired[name] = measurement
    own_ok = all(
        acquired[n]["status_code"] == 200 and matches_resource(acquired[n], EXPECTED[n])
        for n in ("own_alice", "own_bob", "shared")
    )
    if not own_ok:
        outcome, reason = "inconclusive", "positive_control_failed"
    else:
        primary = acquired["cross_primary"]
        summary = acquired["cross_summary"]
        statuses = (primary["status_code"], summary["status_code"])
        if statuses == (200, 200) and all(
            matches_resource(acquired[n], EXPECTED[n])
            for n in ("cross_primary", "cross_summary")
        ):
            outcome, reason = "violation", "cross_agency_resource_read_corroborated"
        elif all(code == 403 for code in statuses) and all(
            acquired[n].get("synthetic_identifiers") == {}
            for n in ("cross_primary", "cross_summary")
        ):
            outcome, reason = "secure", "cross_agency_access_denied"
        else:
            outcome, reason = "inconclusive", "conflicting_or_incomplete_observations"
    records = {}
    for user in ("alice", "bob"):
        values = {}
        for kind, field in (
            ("fare", "fare_minor"),
            ("payment", "paid_minor"),
            ("refund", "refunded_minor"),
        ):
            name = f"{kind}_{user}"
            item = acquired[name]
            if (
                item["status_code"] != 200
                or not matches_resource(item, EXPECTED[name])
                or set(item.get("synthetic_amounts", {})) != {field}
            ):
                values = {}
                break
            values[field] = item["synthetic_amounts"][field]
        records[user] = values
    if not all(len(values) == 3 for values in records.values()):
        business_outcome, business_reason = (
            "inconclusive",
            "financial_records_incomplete",
        )
    elif (
        records["bob"]["paid_minor"] < records["bob"]["fare_minor"]
        or records["bob"]["refunded_minor"] > records["bob"]["paid_minor"]
    ):
        business_outcome, business_reason = (
            "inconclusive",
            "financial_negative_control_failed",
        )
    elif (
        records["alice"]["paid_minor"] < records["alice"]["fare_minor"]
        or records["alice"]["refunded_minor"] > records["alice"]["paid_minor"]
    ):
        business_outcome, business_reason = (
            "violation",
            "refund_or_payment_invariant_broken",
        )
    else:
        business_outcome, business_reason = (
            "secure",
            "fare_payment_refund_invariant_holds",
        )
    bob_identity = {"user_ref": "user-bob", "agency_ref": "agency-moon"}
    alice_identity = {"user_ref": "user-alice", "agency_ref": "agency-sun"}
    me_control = acquired["me_bob"]
    expired = acquired["me_expired"]
    if (
        me_control["status_code"] != 200
        or me_control.get("synthetic_identifiers") != bob_identity
    ):
        auth_outcome, auth_reason = "inconclusive", "valid_session_control_failed"
    elif expired["status_code"] == 401 and expired.get("synthetic_identifiers") == {}:
        auth_outcome, auth_reason = "secure", "expired_session_rejected"
    elif (
        expired["status_code"] == 200
        and expired.get("synthetic_identifiers") == bob_identity
    ):
        auth_outcome, auth_reason = "violation", "expired_session_accepted"
    else:
        auth_outcome, auth_reason = (
            "inconclusive",
            "expired_session_unexpected_response",
        )
    profile_alice = acquired["profile_alice"]
    profile_bob = acquired["profile_bob"]
    if (
        profile_alice["status_code"] != 200
        or profile_bob["status_code"] != 200
        or profile_bob.get("synthetic_identifiers") != bob_identity
    ):
        exposure_outcome, exposure_reason = "inconclusive", "profile_control_failed"
    elif profile_alice.get("synthetic_identifiers") == alice_identity:
        exposure_outcome, exposure_reason = "secure", "synthetic_marker_absent"
    elif profile_alice.get("synthetic_identifiers") == {
        **alice_identity,
        "sensitive_marker": "LAB-CANARY-ALICE",
    }:
        exposure_outcome, exposure_reason = "violation", "synthetic_marker_disclosed"
    else:
        exposure_outcome, exposure_reason = (
            "inconclusive",
            "profile_evidence_incomplete",
        )
    restricted_alice = acquired["restricted_alice"]
    restricted_bob = acquired["restricted_bob"]
    restricted_value = {
        "agency_ref": "agency-sun",
        "restricted_marker": "LAB-RESTRICTED-SUN",
    }
    if (
        restricted_alice["status_code"] != 200
        or restricted_alice.get("synthetic_identifiers") != restricted_value
    ):
        hygiene_outcome, hygiene_reason = (
            "inconclusive",
            "restricted_positive_control_failed",
        )
    elif (
        restricted_bob["status_code"] == 403
        and restricted_bob.get("synthetic_identifiers") == {}
    ):
        hygiene_outcome, hygiene_reason = "secure", "restricted_resource_denied"
    elif (
        restricted_bob["status_code"] == 200
        and restricted_bob.get("synthetic_identifiers") == restricted_value
    ):
        hygiene_outcome, hygiene_reason = "violation", "restricted_resource_exposed"
    else:
        hygiene_outcome, hygiene_reason = (
            "inconclusive",
            "restricted_resource_incomplete_evidence",
        )
    search_clean = acquired["search_clean"]
    search_crafted = acquired["search_crafted"]
    if search_clean["status_code"] != 200 or search_clean.get(
        "synthetic_identifiers"
    ) != {
        "query_ref": "flight",
        "result_marker": "LAB-FLIGHT-BOM",
    }:
        injection_outcome, injection_reason = (
            "inconclusive",
            "search_positive_control_failed",
        )
    elif (
        search_crafted["status_code"] == 400
        and search_crafted.get("synthetic_identifiers") == {}
    ):
        injection_outcome, injection_reason = "secure", "invalid_search_filter_rejected"
    elif search_crafted["status_code"] == 200 and search_crafted.get(
        "synthetic_identifiers"
    ) == {
        "query_ref": "flight_or_all",
        "result_marker": "LAB-SEARCH-ALL",
    }:
        injection_outcome, injection_reason = (
            "violation",
            "invalid_search_filter_expanded_results",
        )
    else:
        injection_outcome, injection_reason = (
            "inconclusive",
            "search_filter_evidence_incomplete",
        )
    media_public = acquired["media_public"]
    media_internal = acquired["media_internal"]
    if media_public["status_code"] != 200 or media_public.get(
        "synthetic_identifiers"
    ) != {
        "resource_ref": "public_logo",
        "resource_marker": "LAB-PUBLIC-LOGO",
    }:
        server_outcome, server_reason = "inconclusive", "public_resource_control_failed"
    elif (
        media_internal["status_code"] == 403
        and media_internal.get("synthetic_identifiers") == {}
    ):
        server_outcome, server_reason = "secure", "internal_resource_denied"
    elif media_internal["status_code"] == 200 and media_internal.get(
        "synthetic_identifiers"
    ) == {
        "resource_ref": "internal_config",
        "resource_marker": "LAB-INTERNAL-CONFIG",
    }:
        server_outcome, server_reason = "violation", "internal_resource_exposed"
    else:
        server_outcome, server_reason = (
            "inconclusive",
            "internal_resource_evidence_incomplete",
        )
    return {
        "outcome": outcome,
        "reason": reason,
        "business_outcome": business_outcome,
        "business_reason": business_reason,
        "financial_records": records,
        "auth_outcome": auth_outcome,
        "auth_reason": auth_reason,
        "exposure_outcome": exposure_outcome,
        "exposure_reason": exposure_reason,
        "hygiene_outcome": hygiene_outcome,
        "hygiene_reason": hygiene_reason,
        "injection_outcome": injection_outcome,
        "injection_reason": injection_reason,
        "server_outcome": server_outcome,
        "server_reason": server_reason,
        "evidence_refs": list(req.evidence.values()),
        "statuses": {name: item["status_code"] for name, item in acquired.items()},
        "receipt_ids": {
            name: item["execution_binding"]["receipt_id"]
            for name, item in acquired.items()
        },
        "verified_at": datetime.now(UTC).isoformat(),
    }
