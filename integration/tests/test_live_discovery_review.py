from integration.live_lab.discovery import review_details


def test_review_details_preserve_unknowns_for_authenticated_observation():
    details = review_details("shadow", ["route_status"])

    assert details["reachable"] is True
    assert details["auth_exposure"] == "unknown"
    assert details["last_seen"] is None
    assert details["data_categories"] == []
    assert details["observed_fields"] == ["route_status"]
    assert details["version_risk"] == "unknown"
    assert details["owner_ref"] is None
    assert "owner" in details["recommendation"]


def test_zombie_recommendation_calls_for_retirement_review():
    assert "retire" in review_details("zombie", [])["recommendation"]
