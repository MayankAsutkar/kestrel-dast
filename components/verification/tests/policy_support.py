from datetime import timedelta

from verification.contracts import parse_utc
from verification.planning import digest
from verification.policy import POLICY, FixtureReview, ResourcePolicy


def review_for(inp, **changes):
    """Author a custodian record for a synthetic test. Never called by service code."""
    graph = inp.graph_snapshot
    actor = changes.get("identity_ref", "synthetic-identity")
    relationship = {
        "synthetic-shared": "shared",
        "synthetic-delegated": "delegated",
    }.get(actor, "private")
    root_cause = (
        "secondary-private-read"
        if actor == "synthetic-secondary-identity"
        else "private-read"
    )
    data = {
        "source": "test_fixture",
        "decision": "approved",
        "reviewer_ref": "fixture-custodian",
        "policy_ref": POLICY,
        "policy_revision": "fixture-ownership-policy-rev-1",
        "limits_revision": "limits-1",
        "run_id": inp.run_id,
        "identity_ref": "synthetic-identity",
        "role": "synthetic_reader",
        "target_ref": graph.target_ref,
        "revision": graph.revision,
        "snapshot_ref": graph.snapshot_ref,
        "snapshot_digest": digest(graph.model_dump()),
        "revision_index": {"r1": 1, "r2": 2, "r3": 3}.get(graph.revision, 1),
        "reviewed_at": (parse_utc(graph.created_at) - timedelta(seconds=1)).isoformat(),
        "expires_at": inp.target_profile.expires_at,
        "limits": inp.limits,
        "resources": [
            ResourcePolicy(
                resource_ref=n.id,
                fixture_ref="fixture-" + n.id,
                scope_ref=n.id,
                root_cause_ref=root_cause,
                relationship=relationship,
                impact="sensitive" if n.id == "booking-a" else "ordinary",
                owner_ref=None,
            )
            for n in graph.nodes
            if n.kind == "protected_resource"
        ],
    }
    data.update(changes)
    return FixtureReview.model_validate(data)
