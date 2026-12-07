"""Explicit baseline wire adapters; these mappings never grant authority.

The shared schema remains a review candidate. Live dispatch stays disabled until
D01-D07 have owner agreement and an independent safety review. There is no
environment flag that can substitute for that review.
"""

INTEGRATION_BLOCKERS = (
    "D01_service_identity_review_pending",
    "D02_limits_resolution_review_pending",
    "D03_approval_delegation_review_pending",
    "D04_authoritative_receipts_pending",
    "D05_observation_evidence_agreement_pending",
    "D07_independent_containment_review_pending",
)


def dispatch_allowed(mode: str) -> bool:
    return mode == "standalone" or not INTEGRATION_BLOCKERS


def wire_payload(service: str, path: str, data: dict) -> dict:
    """Adapt controller domain names to actual baseline peer DTO names.

    No fields are dropped. Conflicting aliases reject, and peer validation still
    applies. This helper is only used by the real HTTP adapter.
    """
    mapping = {}
    if service == "discovery" and path == "/v1/discover":
        mapping = {
            "target_profile": "TargetProfile",
            "limits": "Limits",
            "change_event": "ChangeEvent",
        }
    elif service == "discovery" and path == "/v1/impact":
        mapping = {"change_event": "ChangeEvent"}
    elif service == "verification":
        if path in {"/v1/verify", "/v1/retest-result"}:
            mapping = {"plan": "test_plan"}
        elif path == "/v1/plan":
            mapping = {"suggestion_refs": "model_suggestion_refs"}
    elif service == "warden" and path in {"/v1/authorize", "/v1/execute"}:
        mapping = {"plan": "test_plan"}
    result = dict(data)
    for source, destination in mapping.items():
        if source in result:
            if destination in result:
                raise ValueError("conflicting wire aliases")
            result[destination] = result.pop(source)
    return result


def peer_is_ready(service: str, value: dict) -> bool:
    """Strictly accept the baseline readiness spellings, never truthy strings."""
    if value.get("contract_version") != "1.0" or value.get("mode") != "integrated":
        return False
    key = "readiness" if service in {"verification", "warden"} else "ready"
    other = "ready" if key == "readiness" else "readiness"
    return value.get(key) is True and (other not in value or value[other] is True)
