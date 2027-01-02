"""Compare discovered routes with 90 days of API traffic.

The bundled log is SAMPLE data for the synthetic travel application: no real traffic was recorded.
It shows what crawling alone cannot: when a route was last used, and routes that only ever appear
in traffic. Traffic never decides a finding and never causes a request.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

SAMPLE_LOG = Path(__file__).with_name("sample_traffic.csv")
WINDOW_DAYS, RECENT_DAYS = 90, 30
# Sample owner list for the synthetic application; a route without an entry has no known owner.
OWNERS = {
    "/api/me": "Identity team",
    "/api/profile/export": "Customer Data team",
    "/api/restricted/agency-ledger": "Finance API team",
    "/api/legacy/search": "Search team",
}
# Tested by the fixed checks although no page or script lists them, so not "only in traffic".
ALREADY_TESTED = {
    ("GET", "/api/bookings/{booking_id}"),
    ("GET", "/api/bookings/{booking_id}/summary"),
}
FIELD_MEANING = {
    "user_ref": "user identity",
    "agency_ref": "agency identity",
    "booking_id": "booking reference",
    "route": "travel route",
    "sensitive_marker": "sensitive customer field",
    "restricted_marker": "restricted agency finances",
    "fare_minor": "fare amount",
    "paid_minor": "payment amount",
    "refunded_minor": "refund amount",
}


def template(path: str) -> str:
    """Turn a logged address into its route, so every booking counts towards one route."""
    return re.sub(r"/bk-[a-z0-9-]+(?=/|$)", "/{booking_id}", path)


def summarize(log: Path = SAMPLE_LOG) -> dict[tuple[str, str], dict]:
    routes: dict[tuple[str, str], dict] = {}
    with log.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            days, count = int(row["days_ago"]), int(row["requests"])
            if not 0 <= days <= WINDOW_DAYS:
                continue
            seen = routes.setdefault(
                (row["method"], template(row["path"])),
                {
                    "last_seen_days_ago": days,
                    "requests_30d": 0,
                    "requests_90d": 0,
                    "opened_without_login": 0,
                    "agencies": set(),
                },
            )
            seen["last_seen_days_ago"] = min(days, seen["last_seen_days_ago"])
            seen["requests_90d"] += count
            if days <= RECENT_DAYS:
                seen["requests_30d"] += count
            if row["logged_in"] == "no" and row["status"] == "200":
                seen["opened_without_login"] += count
            if row["agency"]:
                seen["agencies"].add(row["agency"])
    for seen in routes.values():
        seen["agencies"] = len(seen["agencies"])
    return routes


def owner(path: str) -> str | None:
    if path == "/api/bookings" or path.startswith("/api/bookings/"):
        return "Bookings API team"
    return OWNERS.get(path)


def note(seen: dict | None) -> str:
    if seen is None:
        return f"Not used once in {WINDOW_DAYS} days of sample traffic. Actual use is unknown."
    if not seen["requests_30d"]:
        return f"No sample records in the last {RECENT_DAYS} days. Check whether it still answers."
    return "Present in the last 30 days of sample traffic."


def compare(inventory: list[dict], log: Path = SAMPLE_LOG) -> dict:
    """Add traffic facts to each discovered route and list routes seen only in traffic."""
    routes = summarize(log)
    discovered = set()
    for item in inventory:
        key = (item["method"], item["path"])
        discovered.add(key)
        seen = routes.get(key)
        item["traffic"] = {
            **(seen or {}),
            "source": "sample",
            "window_days": WINDOW_DAYS,
            "note": note(seen),
        }
        if not item.get("owner_ref"):
            item["owner_ref"] = owner(item["path"])
            if item["owner_ref"]:
                item["owner_source"] = "sample"
        item["likely_data"] = [
            FIELD_MEANING[name]
            for name in item.get("observed_fields") or []
            if name in FIELD_MEANING
        ]
    return {
        "source": "sample",
        "window_days": WINDOW_DAYS,
        "only_in_traffic": [
            {
                "method": method,
                "path": path,
                "owner_ref": owner(path),
                "owner_source": "sample" if owner(path) else None,
                "source": "sample",
                **seen,
            }
            for (method, path), seen in sorted(routes.items())
            if (method, path) not in ALREADY_TESTED and (method, path) not in discovered
        ],
    }
