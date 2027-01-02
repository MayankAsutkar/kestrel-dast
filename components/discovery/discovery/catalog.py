import hashlib
import json
from collections import defaultdict
from datetime import UTC, datetime

from .contracts import FixtureRow
from .inventory import reviewed_inventory


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def ref(prefix, *parts):
    digest = hashlib.sha256(canonical(parts).encode()).hexdigest()
    return f"{prefix}-{digest}"


def build_snapshot(
    target, revision, run_id, rows: list[FixtureRow], inventory_context=None
):
    grouped = defaultdict(list)
    observations = {}
    for row in rows:
        grouped[row.method, row.route_template].append(row)
        key = ref("observation", target, revision, run_id, row.evidence_ref)
        observations[key] = dict(
            row.model_dump(),
            origin="test_fixture",
            grade="observed",
            run_id=run_id,
            revision=revision,
            target_ref=target,
        )

    endpoints = []
    nodes = []
    edges = []
    signatures = {}
    reviews = (
        {(item.method, item.route_template): item for item in inventory_context.reviews}
        if inventory_context
        else {}
    )
    for (method, route), group in sorted(grouped.items()):
        endpoint_ref = ref("endpoint", target, method, route)
        source_refs = sorted({row.evidence_ref for row in group})
        roles = sorted({row.role for row in group})
        endpoints.append(
            dict(
                endpoint_ref=endpoint_ref,
                method=method,
                route_template=route,
                roles=roles,
                first_seen=min(
                    group, key=lambda row: datetime.fromisoformat(row.observed_at)
                ).observed_at,
                last_seen=max(
                    (row.observed_at for row in group if row.source == "traffic"),
                    key=datetime.fromisoformat,
                    default=None,
                ),
                sources=sorted({row.source for row in group}),
                classification="unknown",
                evidence_refs=source_refs,
                traffic_window_days=None,
                reachable=None,
                auth_exposure="unknown",
                data_categories=[],
                version_risk="unknown",
                owner_ref=None,
                recommendation="Review traffic history, ownership, access policy and data classification.",
            )
        )
        if inventory_context:
            endpoints[-1].update(
                reviewed_inventory(
                    group, inventory_context.window, reviews.get((method, route))
                )
            )
        signatures[endpoint_ref] = sorted(
            {
                (row.role, row.identity_ref, tuple(sorted(set(row.field_names))))
                for row in group
            }
        )
        nodes.append(
            dict(
                id=endpoint_ref,
                kind="endpoint",
                evidence_refs=source_refs,
                confidence=None,
            )
        )
        for role in roles:
            role_ref = ref("role", target, role)
            role_evidence = sorted(
                {row.evidence_ref for row in group if row.role == role}
            )
            edges.append(
                dict(
                    source_ref=role_ref,
                    target_ref=endpoint_ref,
                    relation="observed_role",
                    evidence_refs=role_evidence,
                    confidence=None,
                )
            )
    roles_to_evidence = defaultdict(set)
    for edge in edges:
        roles_to_evidence[edge["source_ref"]].update(edge["evidence_refs"])
    nodes.extend(
        dict(id=key, kind="role", evidence_refs=sorted(value), confidence=None)
        for key, value in sorted(roles_to_evidence.items())
    )
    snapshot_parts = (target, revision, run_id, observations)
    if inventory_context:
        snapshot_parts += (inventory_context.model_dump(),)
    snapshot = dict(
        snapshot_ref=ref("snapshot", *snapshot_parts),
        target_ref=target,
        revision=revision,
        created_at=datetime.now(UTC).isoformat(),
        endpoints=endpoints,
        nodes=nodes,
        edges=edges,
        capability_refs=[],
        observation_refs=sorted(observations),
    )
    return dict(
        snapshot=snapshot,
        signatures=signatures,
        observations=observations,
        inventory_context=inventory_context.model_dump() if inventory_context else None,
    )


def inventory_signatures(record):
    fields = (
        "classification",
        "reachable",
        "auth_exposure",
        "data_categories",
        "version_risk",
        "owner_ref",
        "sources",
    )
    return {
        endpoint["endpoint_ref"]: tuple(endpoint[field] for field in fields)
        for endpoint in record["snapshot"]["endpoints"]
    }


def compare(current, previous):
    snapshot = current["snapshot"]
    evidence = {
        r for endpoint in snapshot["endpoints"] for r in endpoint["evidence_refs"]
    }
    affected = set()
    if previous:
        before = previous["signatures"]
        after = current["signatures"]
        before_inventory = inventory_signatures(previous)
        after_inventory = inventory_signatures(current)
        affected = {
            key
            for key in before.keys() | after.keys()
            if before.get(key) != after.get(key)
            or before_inventory.get(key) != after_inventory.get(key)
        }
        evidence = {
            r
            for record in (current, previous)
            for endpoint in record["snapshot"]["endpoints"]
            if endpoint["endpoint_ref"] in affected
            for r in endpoint["evidence_refs"]
        }
    return dict(
        target_ref=snapshot["target_ref"],
        previous_snapshot_ref=previous["snapshot"]["snapshot_ref"]
        if previous
        else None,
        snapshot_ref=snapshot["snapshot_ref"],
        affected_refs=sorted(affected),
        evidence_refs=sorted(evidence),
        completeness="partial" if previous else "unknown",
    )


def inferred_spec(snapshot):
    paths = {}
    for endpoint in snapshot["endpoints"]:
        route = endpoint["route_template"]
        shape = "/".join(
            "{}" if part.startswith("{") else part for part in route.split("/")
        )
        # OpenAPI prohibits equivalent path templates with different parameter names.
        paths.setdefault(shape, []).append(endpoint)
    output = {}
    for endpoints in paths.values():
        templates = {item["route_template"] for item in endpoints}
        if len(templates) != 1:
            continue
        route = templates.pop()
        parameters = [
            dict(name=part[1:-1], **{"in": "path"}, required=True, schema={})
            for part in dict.fromkeys(route.split("/"))
            if part.startswith("{")
        ]
        output[route] = {
            item["method"].lower(): dict(
                parameters=parameters,
                responses={"default": {"description": "Response schema unknown"}},
                **{"x-evidence-refs": item["evidence_refs"]},
            )
            for item in endpoints
        }
    return {
        "openapi": "3.1.0",
        "info": {"title": "Kestrel offline inventory", "version": snapshot["revision"]},
        "paths": output,
        "x-inferred": True,
        "x-source-confidence": None,
        "x-limitations": [
            "Synthetic observations only",
            "Ambiguous templates omitted",
            "Types and auth unknown",
        ],
    }
