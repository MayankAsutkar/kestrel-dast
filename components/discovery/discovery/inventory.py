from datetime import datetime, timedelta


def reviewed_inventory(rows, window, review):
    """Project recorded fixture evidence into the existing inventory wire fields."""
    start = datetime.fromisoformat(window.starts_at)
    end = datetime.fromisoformat(window.ends_at)
    traffic = [
        datetime.fromisoformat(row.observed_at)
        for row in rows
        if row.source == "traffic"
    ]
    # Later observations must not suppress traffic in this closed review window.
    latest = max((stamp for stamp in traffic if stamp <= end), default=None)
    recent = latest is not None and start <= latest <= end
    historical = latest is not None and latest < start
    duration = end - start
    sufficient = window.complete and duration >= timedelta(days=90)

    classification = "unknown"
    recommendation = "Review the registry, traffic coverage and recorded reachability."
    if recent and review and review.registry_status == "unlisted":
        classification = "shadow"
        recommendation = (
            "Reconcile observed traffic with the reviewed endpoint registry."
        )
    elif recent:
        classification = "active"
        recommendation = "Review the endpoint in the next inventory cycle."
    elif (
        sufficient
        and historical
        and review
        and review.reachable is True
        and review.registry_status == "listed"
    ):
        classification = "zombie"
        recommendation = "Review retirement with the endpoint owner."

    refs = {window.evidence_ref}
    for row in rows:
        refs.add(row.evidence_ref)
    if review:
        refs.update(
            ref
            for ref in (review.registry_evidence_ref, review.detail_evidence_ref)
            if ref
        )
    return dict(
        last_seen=latest.isoformat().replace("+00:00", "Z") if latest else None,
        classification=classification,
        traffic_window_days=duration.days if window.complete else None,
        evidence_refs=sorted(refs),
        reachable=review.reachable if review else None,
        auth_exposure=review.auth_exposure if review else "unknown",
        data_categories=sorted(set(review.data_categories)) if review else [],
        version_risk=review.version_risk if review else "unknown",
        owner_ref=review.owner_ref if review else None,
        recommendation=recommendation,
    )
