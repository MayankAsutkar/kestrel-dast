"""Run fixture requests through the API and print measured, reproducible evidence."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx

from discovery.api import create_app
from discovery.catalog import ref
from fixture_requests import envelope, payload


async def demo():
    with TemporaryDirectory() as directory:
        transport = httpx.ASGITransport(app=create_app(directory, mode="standalone"))
        async with httpx.AsyncClient(
            transport=transport, base_url="http://local"
        ) as client:
            started = perf_counter()

            async def post(route, data, key):
                response = await client.post(
                    route, json=envelope(data), headers={"Idempotency-Key": key}
                )
                response.raise_for_status()
                return response.json()["data"]

            before = await post("/v1/discover", payload(), "revision-a")
            after_data = payload("rev-b", ["b1", "b2", "b3", "b4"])
            after = await post("/v1/discover", after_data, "revision-b")
            archive = await post(
                "/v1/discover",
                payload(refs=["x1", "x2", "x3"], target="archive"),
                "archive-a",
            )
            impact = await post(
                "/v1/impact",
                {
                    "snapshot_ref": after["snapshot_ref"],
                    "previous_snapshot_ref": before["snapshot_ref"],
                    "ChangeEvent": {
                        "event_id": "demo-event",
                        "target_ref": "catalog",
                        "revision": "rev-b",
                        "previous_revision": "rev-a",
                        "observed_at": after["created_at"],
                        "source": "deploy",
                        "source_verified": False,
                        "affected_refs": [],
                        "evidence_refs": [],
                    },
                },
                "impact",
            )
            elapsed = round(1000 * (perf_counter() - started), 2)

    expected = json.loads(
        (Path(__file__).parent / "evidence" / "archive-labels.json").read_text()
    )
    endpoints = {item["endpoint_ref"]: item for item in archive["endpoints"]}
    actual_routes = {
        f"{item['method']} {item['route_template']}" for item in endpoints.values()
    }
    roles = {
        ref("role", archive["target_ref"], role): role
        for item in endpoints.values()
        for role in item["roles"]
    }
    actual_edges = {
        f"{roles.get(edge['source_ref'], 'unknown')} {endpoints[edge['target_ref']]['method']} "
        f"{endpoints[edge['target_ref']]['route_template']}"
        for edge in archive["edges"]
    }
    expected_routes = set(expected["routes"])
    expected_edges = set(expected["edges"])
    return {
        "origin": "test_fixture",
        "elapsed_ms": elapsed,
        "endpoint_matches": len(actual_routes & expected_routes),
        "endpoint_labels": len(expected_routes),
        "endpoint_predictions": len(actual_routes),
        "edge_matches": len(actual_edges & expected_edges),
        "edge_labels": len(expected_edges),
        "edge_predictions": len(actual_edges),
        "snapshots": [before, after, archive],
        "impact": impact,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(demo()), indent=2))
