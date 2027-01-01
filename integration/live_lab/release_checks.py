"""General checks for pages and access rules that were not part of the seven reviewed rules.

These run in their own Warden run (own request budget) next to the fixed suite. Nothing here
contains a page name: the pages come from what Warden observed in the deployed revision.
"""

from __future__ import annotations

MAX_VIEWS = 4
OWNERS = {
    "alice": {
        "booking_id": "bk-alice-001",
        "owner_ref": "user-alice",
        "agency_ref": "agency-sun",
    },
    "bob": {
        "booking_id": "bk-bob-001",
        "owner_ref": "user-bob",
        "agency_ref": "agency-moon",
    },
}
VIEW_CAPABILITY = "cap.read_booking_view"
VIEW_TEMPLATE = "/api/bookings/{booking_id}/"

# name, identity, capability, fixture, oracle
IDENTITY_CHECKS = (
    ("session_control", "id-bob", "cap.read_me", "fx-empty", "orc-own-read-allowed"),
    ("token_forged", "id-forged", "cap.read_me", "fx-empty", "orc-owner-deny"),
    ("admin_control", "id-admin", "cap.read_admin", "fx-empty", "orc-own-read-allowed"),
    ("admin_as_agent", "id-alice", "cap.read_admin", "fx-empty", "orc-owner-deny"),
)


def extended_run_id(run_id: str, kind: str = "ext") -> str:
    return f"{run_id}-{kind}"


def view_checks(slot: int) -> tuple[tuple[str, str, str, str, str], ...]:
    """Both owners must get in; the other agency and a signed-out visitor must not."""
    allow, deny = "orc-own-read-allowed", "orc-owner-deny"
    return tuple(
        (
            f"page{slot}_{name}",
            identity,
            VIEW_CAPABILITY,
            f"fx-{owner}-view-{slot}",
            oracle,
        )
        for name, identity, owner, oracle in (
            ("alice_own", "id-alice", "alice", allow),
            ("bob_own", "id-bob", "bob", allow),
            ("bob_reads_alice", "id-bob", "alice", deny),
            ("alice_reads_bob", "id-alice", "bob", deny),
            ("visitor", "id-anonymous", "alice", deny),
        )
    )


def expected_bindings(views: list[str]) -> dict[str, dict]:
    """What Warden must have bound to each evidence item; used by the independent verifier."""
    result = {
        name: {"identity_ref": i, "capability_ref": c, "fixture_ref": f}
        for name, i, c, f, _ in IDENTITY_CHECKS
    }
    for slot, view in enumerate(views, 1):
        for name, identity, capability, fixture, _ in view_checks(slot):
            result[name] = {
                "identity_ref": identity,
                "capability_ref": capability,
                "fixture_ref": fixture,
                "route_template": VIEW_TEMPLATE + view,
            }
    return result


def _denied(item: dict) -> bool:
    return (
        item["status_code"] in (401, 403, 404)
        and item.get("synthetic_identifiers") == {}
    )


def _shows(item: dict, value: dict) -> bool:
    return item["status_code"] == 200 and item.get("synthetic_identifiers") == value


def _verdict(controls_ok: bool, probes: list[tuple[dict, dict]]) -> str:
    """A leak needs the protected record itself in the response, not only a 200 status."""
    if not controls_ok:
        return "inconclusive"
    if any(_shows(item, value) for item, value in probes):
        return "violation"
    if all(_denied(item) for item, _ in probes):
        return "secure"
    return "inconclusive"


def judge(views: list[str], got: dict[str, dict]) -> dict[str, dict]:
    """Verdict per rule instance, keyed by finding ID."""
    alice, bob = OWNERS["alice"], OWNERS["bob"]
    results = {}
    for slot, view in enumerate(views, 1):
        page = {
            name: got[f"page{slot}_{name}"]
            for name in (
                "alice_own",
                "bob_own",
                "bob_reads_alice",
                "alice_reads_bob",
                "visitor",
            )
        }
        controls = _shows(page["alice_own"], alice) and _shows(page["bob_own"], bob)
        results[f"finding-page-{view}-cross-agency"] = {
            "rule": "new_page_agency",
            "view": view,
            "outcome": _verdict(
                controls,
                [(page["bob_reads_alice"], alice), (page["alice_reads_bob"], bob)],
            ),
            "evidence_names": [
                f"page{slot}_{n}"
                for n in ("alice_own", "bob_own", "bob_reads_alice", "alice_reads_bob")
            ],
        }
        results[f"finding-page-{view}-no-login"] = {
            "rule": "new_page_login",
            "view": view,
            "outcome": _verdict(controls, [(page["visitor"], alice)]),
            "evidence_names": [f"page{slot}_alice_own", f"page{slot}_visitor"],
        }
    results["finding-unsigned-token-accepted"] = {
        "rule": "forged_token",
        "view": None,
        "outcome": _verdict(
            _shows(
                got["session_control"],
                {"user_ref": "user-bob", "agency_ref": "agency-moon"},
            ),
            [
                (
                    got["token_forged"],
                    {"user_ref": "user-alice", "agency_ref": "agency-sun"},
                )
            ],
        ),
        "evidence_names": ["session_control", "token_forged"],
    }
    admin = {"admin_marker": "LAB-ADMIN-AGENCIES"}
    results["finding-agent-opens-admin"] = {
        "rule": "admin_access",
        "view": None,
        "outcome": _verdict(
            _shows(got["admin_control"], admin), [(got["admin_as_agent"], admin)]
        ),
        "evidence_names": ["admin_control", "admin_as_agent"],
    }
    return results


RELEASE_RULES = {
    "new_page_agency": {
        "category": "access_control",
        "title": "New booking page leaks other agencies' bookings",
        "severity": "high",
        "severity_reason": "One agency can read another agency's booking on a page added by this deployment.",
        "owner_team": "Bookings API team",
        "business_rule": "Every booking page, including new ones, may show a booking only to its own agency.",
        "expected": "The owner sees the booking; another agency is denied and receives no booking data.",
        "observed": "Another agency's login received this booking's data on the new page.",
        "potential_impact": "Competing agencies could read each other's bookings and traveller details.",
        "remediation": "Apply the shared booking ownership check to this page before returning data.",
    },
    "new_page_login": {
        "category": "authentication",
        "title": "New booking page opens without signing in",
        "severity": "critical",
        "severity_reason": "Anyone who knows the address can read booking data; no account is needed.",
        "owner_team": "Bookings API team",
        "business_rule": "Every booking page requires a signed-in user.",
        "expected": "A signed-out visitor is denied and receives no booking data.",
        "observed": "The new page returned booking data to a visitor who was not signed in.",
        "potential_impact": "Booking data could be read by anyone on the internet.",
        "remediation": "Require a valid session on this page before loading the booking.",
    },
    "forged_token": {
        "category": "authentication",
        "title": "Unsigned login token accepted",
        "severity": "critical",
        "severity_reason": "Anyone can write a token naming another user and be accepted as that user.",
        "owner_team": "Identity team",
        "business_rule": "Only tokens issued and signed by the platform may identify a user.",
        "expected": "An unsigned token is rejected and returns no identity.",
        "observed": "A token that nobody signed was accepted and returned another user's identity.",
        "potential_impact": "An attacker could act as any agency user without a password.",
        "remediation": "Verify the token signature and reject tokens that declare no algorithm.",
    },
    "admin_access": {
        "category": "access_control",
        "title": "Normal agent can open an admin page",
        "severity": "critical",
        "severity_reason": "A normal agency account reaches administration data for all agencies.",
        "owner_team": "Platform team",
        "business_rule": "Administration pages are available only to administrators.",
        "expected": "An agency agent is denied; an administrator is allowed.",
        "observed": "A normal agency login received administration data.",
        "potential_impact": "A sub-agent could gain administrator access across agencies.",
        "remediation": "Check the administrator role on the server for every administration page.",
    },
}

# Extra login tests: a login that must be refused tries to open a page that holds customer data.
# Kestrel always runs the tests for added booking pages. An AI planner chooses among the others,
# because running all of them would not fit in one run's request budget.
MAX_EXTRA = 6  # tests the AI may choose each time it is asked
MAX_BATCH_REQUESTS = 20  # leaves room for discovery (8) in one run's 30 requests
PLACES = {
    "page": ("New booking page", VIEW_CAPABILITY, VIEW_TEMPLATE, "Bookings API team"),
    "profile": (
        "Profile export",
        "cap.read_profile",
        "/api/profile/export",
        "Identity team",
    ),
    "booking": (
        "Booking details page",
        "cap.read_booking",
        "/api/bookings/{booking_id}",
        "Bookings API team",
    ),
    "summary": (
        "Booking summary page",
        "cap.read_booking_summary",
        "/api/bookings/{booking_id}/summary",
        "Bookings API team",
    ),
    "fare": (
        "Fare record",
        "cap.read_fare",
        "/api/ledger/fares/{booking_id}",
        "Payments team",
    ),
    "payment": (
        "Payment record",
        "cap.read_payment_record",
        "/api/ledger/payments/{booking_id}",
        "Payments team",
    ),
    "refund": (
        "Refund record",
        "cap.read_refund_record",
        "/api/ledger/refunds/{booking_id}",
        "Payments team",
    ),
}
LOGINS = {
    "visitor": {
        "identity": "id-anonymous",
        "owner": "alice",
        "title": "opens without signing in",
        "rule": "must require a signed-in user",
        "question": "a visitor who is not signed in",
        "fix": "Require a valid session before returning any data.",
    },
    "expired_login": {
        "identity": "id-expired",
        "owner": "bob",
        "title": "accepts an expired login",
        "rule": "must refuse a login that has expired",
        "question": "a login that has already expired",
        "fix": "Use the shared session check so expired logins are refused.",
    },
    "unsigned_token": {
        "identity": "id-forged",
        "owner": "alice",
        "title": "accepts an unsigned login token",
        "rule": "must accept only login tokens signed by the platform",
        "question": "a login token that nobody signed",
        "fix": "Verify the token signature before returning any data.",
    },
}
EXTRA_TESTS = {
    f"{place}_{login}": {
        "place": place,
        "needs_page": place == "page",
        "identity": who["identity"],
        "owner": who["owner"],
        "capability": capability,
        "route": route,
        "owner_team": team,
        "title": f"{name} {who['title']}",
        "business_rule": f"{name}: {who['rule']}.",
        "question": f"Can {who['question']} open the {name.lower()}?",
        "remediation": who["fix"],
    }
    for place, (name, capability, route, team) in PLACES.items()
    for login, who in LOGINS.items()
    # A signed-out visitor on an added page is already one of the release checks above.
    if (place, login) != ("page", "visitor")
}
AI_TESTS = tuple(name for name, info in EXTRA_TESTS.items() if not info["needs_page"])


def added_page_tests(views: list[str]) -> list[dict]:
    """Every login test for every added booking page. These never depend on the AI."""
    return [
        {
            "test": test,
            "page": page,
            "reason": "Always run on added booking pages.",
            "source": "kestrel",
        }
        for page in range(1, len(views) + 1)
        for test, info in EXTRA_TESTS.items()
        if info["needs_page"]
    ]


def extra_name(item: dict) -> str:
    return f"extra_{item['test']}_{item['page']}"


def control_name(item: dict) -> str:
    info = EXTRA_TESTS[item["test"]]
    place = f"page{item['page']}" if item["page"] else info["place"]
    return f"control_{place}_{info['owner']}"


def extra_checks(tests: list[dict]) -> tuple[tuple[str, str, str, str, str], ...]:
    """Each extra test is paired with the real user's own access as its control."""
    result = {}
    for item in tests:
        info = EXTRA_TESTS[item["test"]]
        owner, capability = info["owner"], info["capability"]
        if info["needs_page"]:
            fixture = f"fx-{owner}-view-{item['page']}"
        elif info["place"] == "profile":
            fixture = "fx-empty"
        else:
            fixture = f"fx-{owner}-booking"
        for name, identity, oracle in (
            (control_name(item), f"id-{owner}", "orc-own-read-allowed"),
            (extra_name(item), info["identity"], "orc-owner-deny"),
        ):
            result[name] = (name, identity, capability, fixture, oracle)
    return tuple(result.values())


def split_batch(tests: list[dict]) -> tuple[list[dict], list[dict]]:
    """First the tests that fit in one run's request budget with their controls, then the rest."""
    for count in range(len(tests), 0, -1):
        if len(extra_checks(tests[:count])) <= MAX_BATCH_REQUESTS:
            return tests[:count], tests[count:]
    return [], tests


def extra_bindings(views: list[str], tests: list[dict]) -> dict[str, dict]:
    result = {}
    for name, identity, capability, fixture, _ in extra_checks(tests):
        result[name] = {
            "identity_ref": identity,
            "capability_ref": capability,
            "fixture_ref": fixture,
        }
        if capability == VIEW_CAPABILITY:
            slot = int(fixture.rsplit("-", 1)[1])
            result[name]["route_template"] = VIEW_TEMPLATE + views[slot - 1]
    return result


def extra_finding_id(item: dict, views: list[str]) -> str:
    place, login = item["test"].split("_", 1)
    if item["page"]:
        place = f"page-{views[item['page'] - 1]}"
    return f"finding-{place}-{login.replace('_', '-')}"


def judge_extra(
    views: list[str], tests: list[dict], got: dict[str, dict]
) -> dict[str, dict]:
    results = {}
    for item in tests:
        info = EXTRA_TESTS[item["test"]]
        control, name = control_name(item), extra_name(item)
        record, probe = OWNERS[info["owner"]], got[name]
        if info["place"] == "profile":
            record = {
                "user_ref": record["owner_ref"],
                "agency_ref": record["agency_ref"],
            }
            # Another rule judges extra profile fields; a leak here is the user's own record.
            if record.items() <= (probe.get("synthetic_identifiers") or {}).items():
                probe = {**probe, "synthetic_identifiers": record}
        base = got[control]
        base_ids = base.get("synthetic_identifiers") or {}
        controls = base["status_code"] == 200 and record.items() <= base_ids.items()
        results[extra_finding_id(item, views)] = {
            "test": item["test"],
            "view": views[item["page"] - 1] if item["page"] else None,
            "outcome": _verdict(controls, [(probe, record)]),
            "evidence_names": [control, name],
        }
    return results
