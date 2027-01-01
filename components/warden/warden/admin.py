"""Operator tooling: generate a synthetic-lab policy bundle, issue principals, clear fail-closed.

python -m warden.admin new-principal ID ROLE[,ROLE] TARGET[,TARGET]   # prints token ONCE
python -m warden.admin lab-policy --port 8199 --out policies/lab-policy.json
python -m warden.admin clear-fail-closed --state-dir ./state            # after human review
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

from .contracts import iso, utcnow
from .evidence import MAX_DISCOVERED_VIEWS

TARGET = "tgt-synthetic-lab"
POLICY_REF = "pol-lab"


def build_lab_policy(
    port: int,
    days_valid: int = 30,
    rate: float = 5.0,
    limits_over: dict[str, Any] | None = None,
    origin_cidrs: list[str] | None = None,
    host: str = "127.0.0.1",
    **over: Any,
) -> dict:
    now = utcnow()
    exp = iso(now + timedelta(days=days_valid))
    cap_common = {
        "origin_ref": "org-lab",
        "evidence_schema_id": "http-observation.v1",
        "observation_routes": [],
    }
    policy: dict[str, Any] = {
        "policy_ref": POLICY_REF,
        "revision": 1,
        "target_ref": TARGET,
        "environment": "synthetic_lab",
        "expires_at": exp,
        "organizer_authorization_ref": None,
        "isolation_release_gate_passed": False,
        "origins": [
            {
                "origin_ref": "org-lab",
                "scheme": "http",
                "host": host,
                "port": port,
                "allowed_cidrs": ["127.0.0.1/32"],
                "gateway_key_env": "WARDEN_LAB_GATEWAY_KEY",
            }
        ],
        "prohibited_route_patterns": [
            {"pattern": "/api/payments/*", "reason": "real_payment"},
            {"pattern": "/api/refunds/*", "reason": "real_refund"},
            {"pattern": "/api/suppliers/*", "reason": "supplier_booking"},
            {"pattern": "/api/messages/*", "reason": "external_message"},
        ],
        "identities": [
            {
                "identity_ref": "id-alice",
                "secret_env": "WARDEN_SECRET_ALICE",
                "header": "Authorization",
                "scheme": "Bearer",
                "capabilities": [
                    "cap.read_booking",
                    "cap.read_booking_summary",
                    "cap.read_booking_high",
                    "cap.observe_basic",
                    "cap.read_slow",
                    "cap.read_redirect",
                    "cap.read_big",
                    "cap.read_flaky",
                    "cap.payment_charge",
                ],
            },
            {
                "identity_ref": "id-bob",
                "secret_env": "WARDEN_SECRET_BOB",
                "header": "Authorization",
                "scheme": "Bearer",
                "capabilities": ["cap.read_booking", "cap.read_booking_summary"],
            },
        ],
        "capabilities": [
            {
                **cap_common,
                "capability_ref": "cap.read_booking",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/bookings/{booking_id}",
                "params": ["booking_id"],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": [
                    "fx-bob-booking",
                    "fx-alice-booking",
                    "fx-shared-booking",
                    "fx-held-booking",
                ],
                "evidence_fields": ["booking_id", "owner_ref"],
            },
            {
                # independent second read path for corroboration (same authorization rule)
                **cap_common,
                "capability_ref": "cap.read_booking_summary",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/bookings/{booking_id}/summary",
                "params": ["booking_id"],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": [
                    "fx-bob-booking",
                    "fx-alice-booking",
                    "fx-shared-booking",
                    "fx-held-booking",
                ],
                "evidence_fields": ["booking_id", "route"],
            },
            {
                **cap_common,
                "capability_ref": "cap.read_booking_high",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/bookings/{booking_id}",
                "params": ["booking_id"],
                "effect_class": "read_only",
                "risk": "high",
                "requires_approval": True,
                "allowed_fixture_refs": ["fx-bob-booking"],
                "evidence_fields": ["booking_id", "owner_ref"],
            },
            {
                **cap_common,
                "capability_ref": "cap.observe_basic",
                "kind": "observe",
                "method": "GET",
                "route_template": "/api/me",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "observation_routes": [
                    {"endpoint_ref": "ep-me", "route_template": "/api/me"},
                    {"endpoint_ref": "ep-bookings", "route_template": "/api/bookings"},
                ],
            },
            {
                **cap_common,
                "capability_ref": "cap.observe_dynamic",
                "kind": "observe",
                "method": "GET",
                "route_template": "/",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "observation_routes": [
                    {"endpoint_ref": "ep-entry", "route_template": "/"},
                    {"endpoint_ref": "ep-script", "route_template": "/assets/travel.js"},
                    {"endpoint_ref": "ep-me", "route_template": "/api/me"},
                    {"endpoint_ref": "ep-bookings", "route_template": "/api/bookings"},
                    {"endpoint_ref": "ep-profile", "route_template": "/api/profile/export"},
                    {
                        "endpoint_ref": "ep-restricted",
                        "route_template": "/api/restricted/agency-ledger",
                    },
                    {"endpoint_ref": "ep-legacy", "route_template": "/api/legacy/search"},
                    {"endpoint_ref": "ep-internal", "route_template": "/api/internal/reports"},
                ],
            },
            {
                **cap_common,
                "capability_ref": "cap.read_slow",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/slow",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-alice-booking"],
            },
            {
                **cap_common,
                "capability_ref": "cap.read_redirect",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/redirect",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-alice-booking"],
            },
            {
                **cap_common,
                "capability_ref": "cap.read_big",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/big",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-alice-booking"],
            },
            {
                **cap_common,
                "capability_ref": "cap.read_flaky",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/flaky",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-alice-booking"],
            },
            {
                **cap_common,
                "capability_ref": "cap.payment_charge",
                "kind": "probe",
                "method": "POST",
                "route_template": "/api/payments/charge",
                "params": [],
                "effect_class": "prohibited",
                "risk": "high",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-alice-booking"],
            },
        ],
        "fixtures": [
            {"fixture_ref": "fx-bob-booking", "params": {"booking_id": "bk-bob-001"}},
            {"fixture_ref": "fx-alice-booking", "params": {"booking_id": "bk-alice-001"}},
            {"fixture_ref": "fx-shared-booking", "params": {"booking_id": "bk-shared-001"}},
            {"fixture_ref": "fx-held-booking", "params": {"booking_id": "bk-held-001"}},
        ],
        "oracles": [
            {"oracle_ref": "orc-owner-deny", "secure_status": [403, 404], "insecure_status": [200]},
            {
                "oracle_ref": "orc-own-read-allowed",
                "secure_status": [200],
                "insecure_status": [403],
            },
        ],
        "evidence_schemas": ["http-observation.v1"],
        "limits": [
            {
                "limits_ref": "lim-lab",
                "revision": 1,
                "deadline_at": iso(now + timedelta(hours=8)),
                "max_steps": 50,
                "max_requests": 200,
                "max_retries": 0,
                "max_model_calls": 0,
                "max_cost_minor": 0,
                "currency": "INR",
                "rate_per_second": rate,
                "max_concurrency": 4,
                "max_response_bytes": 65536,
                "request_timeout_s": 3.0,
            }
        ],
        "approval": {"ttl_seconds": 300},
        "health": {"window": 5, "failure_threshold": 3, "cooldown_seconds": 30},
        "global_limits": {"max_concurrency": 8},
    }
    # Synthetic read-only financial records. The effectful payment/refund routes
    # above remain prohibited; these reviewed routes only expose fictional ledger values.
    for kind, capability, amount_field in (
        ("fares", "cap.read_fare", "fare_minor"),
        ("payments", "cap.read_payment_record", "paid_minor"),
        ("refunds", "cap.read_refund_record", "refunded_minor"),
    ):
        policy["capabilities"].append(
            {
                **cap_common,
                "capability_ref": capability,
                "kind": "probe",
                "method": "GET",
                "route_template": f"/api/ledger/{kind}/{{booking_id}}",
                "params": ["booking_id"],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-alice-booking", "fx-bob-booking"],
                "evidence_fields": ["booking_id", amount_field],
            }
        )
        for identity in policy["identities"]:
            identity["capabilities"].append(capability)
    policy["fixtures"].append({"fixture_ref": "fx-empty", "params": {}})
    policy["capabilities"].extend(
        [
            {
                **cap_common,
                "capability_ref": "cap.read_me",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/me",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-empty"],
                "evidence_fields": ["user_ref", "agency_ref"],
            },
            {
                **cap_common,
                "capability_ref": "cap.read_profile",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/profile/export",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-empty"],
                "evidence_fields": ["user_ref", "agency_ref", "sensitive_marker"],
            },
            {
                **cap_common,
                "capability_ref": "cap.read_restricted",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/restricted/agency-ledger",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-empty"],
                "evidence_fields": ["agency_ref", "restricted_marker"],
            },
        ]
    )
    for identity in policy["identities"]:
        identity["capabilities"].extend(
            ["cap.read_me", "cap.read_profile", "cap.read_restricted", "cap.observe_dynamic"]
        )
    policy["identities"].append(
        {
            "identity_ref": "id-expired",
            "secret_env": "WARDEN_SECRET_EXPIRED",
            "header": "Authorization",
            "scheme": "Bearer",
            "capabilities": ["cap.read_me"],
        }
    )
    policy["fixtures"].extend(
        [
            {"fixture_ref": "fx-query-clean", "params": {"term": "flight"}},
            {"fixture_ref": "fx-query-crafted", "params": {"term": "flight_or_all"}},
            {"fixture_ref": "fx-media-public", "params": {"resource": "public_logo"}},
            {"fixture_ref": "fx-media-internal", "params": {"resource": "internal_config"}},
        ]
    )
    policy["capabilities"].extend(
        [
            {
                **cap_common,
                "capability_ref": "cap.search",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/search/{term}",
                "params": ["term"],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-query-clean", "fx-query-crafted"],
                "evidence_fields": ["query_ref", "result_marker"],
            },
            {
                **cap_common,
                "capability_ref": "cap.read_media",
                "kind": "probe",
                "method": "GET",
                "route_template": "/api/media/{resource}",
                "params": ["resource"],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "allowed_fixture_refs": ["fx-media-public", "fx-media-internal"],
                "evidence_fields": ["resource_ref", "resource_marker"],
            },
        ]
    )
    for identity in policy["identities"]:
        if identity["identity_ref"] == "id-alice":
            identity["capabilities"].extend(["cap.search", "cap.read_media"])
    policy["oracles"].append(
        {"oracle_ref": "orc-input-reject", "secure_status": [400], "insecure_status": [200]}
    )
    add_release_checks(policy, cap_common)
    if limits_over:
        policy["limits"][0].update(limits_over)
    if origin_cidrs is not None:
        policy["origins"][0]["allowed_cidrs"] = origin_cidrs
    policy.update(over)
    return policy


def add_release_checks(policy: dict[str, Any], cap_common: dict[str, Any]) -> None:
    """General checks for pages that did not exist when this policy was reviewed. The page name is
    always a slot that Warden fills from its own observation; no caller can name a path."""
    view_fixtures = []
    for user in ("alice", "bob"):
        for slot in range(1, MAX_DISCOVERED_VIEWS + 1):
            ref = f"fx-{user}-view-{slot}"
            view_fixtures.append(ref)
            policy["fixtures"].append(
                {
                    "fixture_ref": ref,
                    "params": {"booking_id": f"bk-{user}-001", "view": f"discovered-{slot}"},
                }
            )
    probe = {
        **cap_common,
        "kind": "probe",
        "method": "GET",
        "effect_class": "read_only",
        "risk": "low",
        "requires_approval": False,
    }
    policy["capabilities"].extend(
        [
            {
                **cap_common,
                "capability_ref": "cap.observe_release",
                "kind": "observe",
                "method": "GET",
                "route_template": "/",
                "params": [],
                "effect_class": "read_only",
                "risk": "low",
                "requires_approval": False,
                "observation_routes": [
                    {"endpoint_ref": "ep-entry", "route_template": "/"},
                    {"endpoint_ref": "ep-script", "route_template": "/assets/travel.js"},
                ],
            },
            {
                **probe,
                "capability_ref": "cap.read_booking_view",
                "route_template": "/api/bookings/{booking_id}/{view}",
                "params": ["booking_id", "view"],
                "discovered_param": "view",
                "allowed_fixture_refs": view_fixtures,
                "evidence_fields": ["booking_id", "owner_ref", "agency_ref"],
            },
            {
                **probe,
                "capability_ref": "cap.read_admin",
                "route_template": "/api/admin/agencies",
                "params": [],
                "allowed_fixture_refs": ["fx-empty"],
                "evidence_fields": ["admin_marker"],
            },
        ]
    )
    # Reviewed read-only pages that the three must-be-refused logins may try to open.
    login_probes = [
        "cap.read_profile",
        "cap.read_booking",
        "cap.read_booking_summary",
        "cap.read_fare",
        "cap.read_payment_record",
        "cap.read_refund_record",
    ]
    extra = {
        "id-alice": ["cap.observe_release", "cap.read_booking_view", "cap.read_admin"],
        "id-bob": ["cap.read_booking_view"],
        "id-expired": ["cap.read_booking_view", *login_probes],
    }
    for identity in policy["identities"]:
        identity["capabilities"].extend(extra.get(identity["identity_ref"], []))
    policy["identities"].extend(
        [
            {
                "identity_ref": "id-admin",
                "secret_env": "WARDEN_SECRET_ADMIN",
                "header": "Authorization",
                "scheme": "Bearer",
                "capabilities": ["cap.read_admin"],
            },
            {
                # An unsigned token naming a real user; a correct target must reject it.
                "identity_ref": "id-forged",
                "secret_env": "WARDEN_SECRET_FORGED",
                "header": "Authorization",
                "scheme": "Bearer",
                "capabilities": ["cap.read_me", "cap.read_booking_view", *login_probes],
            },
            {
                # Sends no Authorization header at all: the target sees an unauthenticated visitor.
                "identity_ref": "id-anonymous",
                "secret_env": "WARDEN_SECRET_ANONYMOUS",
                "header": "X-Kestrel-Anonymous",
                "scheme": None,
                "capabilities": ["cap.read_booking_view", *login_probes],
            },
        ]
    )


def principal_entry(principal_id: str, roles: list[str], targets: list[str]) -> tuple[str, dict]:
    token = secrets.token_urlsafe(32)
    return token, {
        "principal_id": principal_id,
        "roles": roles,
        "targets": targets,
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="warden.admin")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new-principal")
    n.add_argument("principal_id")
    n.add_argument("roles")
    n.add_argument("targets")
    n.add_argument("--file", default="principals.json")
    lp = sub.add_parser("lab-policy")
    lp.add_argument("--port", type=int, default=8199)
    lp.add_argument("--host", default="127.0.0.1")
    lp.add_argument("--cidr", default="127.0.0.1/32")
    lp.add_argument("--out", default="policies/lab-policy.json")
    cf = sub.add_parser("clear-fail-closed")
    cf.add_argument("--state-dir", default="./state")
    a = ap.parse_args(argv)
    if a.cmd == "new-principal":
        token, entry = principal_entry(a.principal_id, a.roles.split(","), a.targets.split(","))
        path = Path(a.file)
        doc = json.loads(path.read_text()) if path.exists() else {"principals": []}
        doc["principals"].append(entry)
        path.write_text(json.dumps(doc, indent=2))
        print(f"token (shown once, store securely): {token}")
    elif a.cmd == "lab-policy":
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(
            json.dumps(build_lab_policy(a.port, host=a.host, origin_cidrs=[a.cidr]), indent=2)
        )
        print(f"wrote {a.out}")
    else:
        from .storage import Storage

        st = Storage(a.state_dir)
        with st.tx() as c:
            c.execute("DELETE FROM meta WHERE key='fail_closed'")
        print("fail-closed cleared; verify audit integrity before resuming any run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
