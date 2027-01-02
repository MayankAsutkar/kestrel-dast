"""Traffic comparison: windows, booking addresses and routes that crawling cannot see."""

from integration.live_lab.traffic import compare, summarize

HEADER = "days_ago,method,path,agency,logged_in,status,requests\n"


def item(path, fields=()):
    return {
        "method": "GET",
        "path": path,
        "owner_ref": None,
        "observed_fields": list(fields),
    }


def test_windows_booking_addresses_and_logins(tmp_path):
    log = tmp_path / "log.csv"
    log.write_text(
        HEADER + "30,GET,/api/bookings/bk-1/summary,agency-sun,yes,200,5\n"
        "31,GET,/api/bookings/bk-2/summary,agency-moon,yes,200,7\n"
        "90,GET,/api/open,,no,200,3\n"
        "2,GET,/api/open,,no,401,100\n"
        "91,GET,/api/ancient,agency-sun,yes,200,9\n"
    )
    routes = summarize(log)
    summary = routes[("GET", "/api/bookings/{booking_id}/summary")]
    assert (summary["requests_30d"], summary["requests_90d"]) == (5, 12)
    assert (summary["last_seen_days_ago"], summary["agencies"]) == (30, 2)
    assert routes[("GET", "/api/open")]["opened_without_login"] == 3
    assert ("GET", "/api/ancient") not in routes


def test_sample_log_shows_zombie_shadow_and_unseen_routes():
    inventory = [
        item("/api/me", ["user_ref"]),
        item("/api/legacy/search"),
        item("/api/internal/reports"),
        item("/api/bookings/{booking_id}/brand-new"),
    ]
    result = compare(inventory)
    me, legacy, internal, new = inventory
    assert me["traffic"]["requests_30d"] > 0 and me["likely_data"] == ["user identity"]
    assert legacy["traffic"]["requests_30d"] == 0 < legacy["traffic"]["requests_90d"]
    assert "still answers" in legacy["traffic"]["note"]
    assert internal["owner_ref"] is None and internal["traffic"]["requests_30d"] > 0
    assert "Not used once" in new["traffic"]["note"]
    assert new["owner_ref"] == "Bookings API team"
    unseen = {r["path"]: r for r in result["only_in_traffic"]}
    assert result["source"] == "sample"
    assert unseen["/api/partner/export"]["opened_without_login"] > 0
    assert "/api/legacy/search" not in unseen
    assert "/api/bookings/{booking_id}" not in unseen, "the fixed checks test it"


def test_sample_is_labelled_across_repeated_identities_and_never_proves_use():
    rows = [item("/api/me"), item("/api/me"), {"path": "/api/unknown", "method": "GET"}]
    rows[1]["owner_ref"] = "registered-owner"
    rows[1]["owner_source"] = "registry"
    report = compare(rows)
    assert rows[0]["traffic"] == rows[1]["traffic"]
    assert rows[0]["owner_source"] == rows[0]["traffic"]["source"] == "sample"
    assert rows[1]["owner_ref"] == "registered-owner"
    assert rows[1]["owner_source"] == "registry"
    assert rows[2]["owner_ref"] is None
    assert "requests_90d" not in rows[2]["traffic"]
    assert all("last_legitimate_at" not in row for row in rows)
    assert all(
        r["source"] == "sample" and r["path"] != "/api/me"
        for r in report["only_in_traffic"]
    )


def test_shared_script_does_not_become_direct_observation():
    from integration.live_lab.discovery import inferred_openapi

    rows = [
        {
            **item(path),
            "classification": "shadow",
            "evidence_ref": "ev-script",
            "observation_source": "script",
            "reachable": None,
        }
        for path in ("/api/bookings/{booking_id}/a", "/api/bookings/{booking_id}/b")
    ]
    compare(rows)
    paths = inferred_openapi(rows, "sample-v1")["paths"]
    assert len(paths) == 2
    for path in paths.values():
        op = path["get"]
        assert op["x-observation-source"] == "script" and op["x-reachable"] is None
        assert op["x-evidence-refs"] == ["ev-script"]
