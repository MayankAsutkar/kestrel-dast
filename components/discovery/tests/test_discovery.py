import tempfile
import unittest

import httpx

from discovery.api import create_app
from discovery.catalog import inferred_spec


from fixture_requests import envelope, payload


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name
        self.client = self.connect(create_app(self.path))
        self.addAsyncCleanup(self.client.aclose)

    @staticmethod
    def connect(app):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local"
        )

    async def post(self, path, data, key="first", version="1.0"):
        return await self.client.post(
            path, json=envelope(data, version), headers={"Idempotency-Key": key}
        )

    async def test_inventory_and_roles(self):
        response = await self.post(
            "/v1/discover", payload(refs=["a1", "a2", "a3", "a1"])
        )
        self.assertEqual(response.status_code, 200, response.text)
        graph = response.json()["data"]
        self.assertEqual(len(graph["observation_refs"]), 3)
        self.assertEqual(len(graph["endpoints"]), 2)
        endpoint = next(e for e in graph["endpoints"] if e["method"] == "GET")
        self.assertEqual(endpoint["roles"], ["editor", "reader"])
        self.assertEqual(endpoint["classification"], "unknown")
        self.assertIsNone(endpoint["reachable"])
        self.assertIsNone(endpoint["last_seen"])
        self.assertEqual(endpoint["auth_exposure"], "unknown")
        ids = {node["id"] for node in graph["nodes"]}
        for edge in graph["edges"]:
            self.assertIn(edge["source_ref"], ids)
            self.assertIn(edge["target_ref"], ids)
            self.assertTrue(edge["evidence_refs"])

    async def test_persistence_and_idempotency(self):
        original = payload()
        first = await self.post("/v1/discover", original)
        self.assertEqual(first.status_code, 200, first.text)
        async with self.connect(create_app(self.path)) as restarted:
            snapshot = first.json()["data"]
            read = await restarted.get(f"/v1/snapshots/{snapshot['snapshot_ref']}")
            self.assertEqual(read.json()["data"], snapshot)
            replay = await restarted.post(
                "/v1/discover",
                json=envelope(original),
                headers={"Idempotency-Key": "first"},
            )
            self.assertEqual(replay.json()["data"], snapshot)
        original["run_id"] = "different"
        self.assertEqual((await self.post("/v1/discover", original)).status_code, 409)

    async def test_contract_errors(self):
        self.assertEqual(
            (await self.post("/v1/discover", payload(), version="2.0")).status_code, 409
        )
        self.assertEqual(
            (await self.post("/v1/discover", payload(refs=["unknown"]))).status_code,
            422,
        )
        data = payload()
        data["TargetProfile"]["identity_refs"] = ["i-reader"]
        self.assertEqual((await self.post("/v1/discover", data)).status_code, 403)
        data["script"] = "untrusted"
        invalid = await self.post("/v1/discover", data)
        self.assertEqual(invalid.status_code, 400)
        self.assertNotIn("untrusted", invalid.text)
        oversized = await self.client.post("/v1/discover", content=b"x" * 65_537)
        self.assertEqual(oversized.status_code, 400)
        self.assertEqual(
            (
                await self.client.post("/v1/discover", json=envelope(payload()))
            ).status_code,
            400,
        )

    async def test_partial_diff_and_missing_history(self):
        first = (await self.post("/v1/discover", payload())).json()["data"]
        next_data = payload("rev-b", ["b1", "b2", "b3", "b4"])
        second = (await self.post("/v1/discover", next_data, "second")).json()["data"]
        change = dict(
            event_id="fixture-event",
            target_ref="catalog",
            revision="rev-b",
            previous_revision="rev-a",
            observed_at=next_data["Limits"]["deadline_at"],
            source="deploy",
            source_verified=False,
            affected_refs=[],
            evidence_refs=[],
        )
        req = dict(
            snapshot_ref=second["snapshot_ref"],
            previous_snapshot_ref=first["snapshot_ref"],
            ChangeEvent=change,
        )
        result = (await self.post("/v1/impact", req)).json()["data"]
        self.assertEqual(result["completeness"], "partial")
        self.assertEqual(
            set(result["affected_refs"]),
            {
                item["endpoint_ref"]
                for item in second["endpoints"]
                if item["method"] == "POST" or item["route_template"].startswith("/v2")
            },
        )
        replay = await self.post("/v1/impact", req, "event-replay")
        self.assertEqual(replay.json()["data"], result)
        change["source"] = "traffic"
        conflict = await self.post("/v1/impact", req, "event-conflict")
        self.assertEqual(conflict.status_code, 409)
        change["source"] = "deploy"
        req["previous_snapshot_ref"] = None
        self.assertEqual(
            (await self.post("/v1/impact", req, "missing")).json()["data"][
                "completeness"
            ],
            "unknown",
        )

    async def test_distinct_application_and_spec(self):
        response = await self.post(
            "/v1/discover", payload(refs=["x1", "x2", "x3"], target="archive")
        )
        graph = response.json()["data"]
        self.assertEqual(
            {e["route_template"] for e in graph["endpoints"]},
            {"/collections/{collectionRef}", "/shelves"},
        )
        spec = (
            await self.client.get(f"/v1/snapshots/{graph['snapshot_ref']}/openapi")
        ).json()["data"]
        self.assertTrue(spec["x-inferred"])
        self.assertEqual(
            spec["paths"]["/collections/{collectionRef}"]["get"]["parameters"][0][
                "name"
            ],
            "collectionRef",
        )
        self.assertEqual(len(graph["edges"]), 3)

    async def test_ambiguous_templates_are_omitted_from_spec(self):
        snapshot = {
            "revision": "r",
            "endpoints": [
                {
                    "route_template": "/items/{id}",
                    "method": "GET",
                    "evidence_refs": ["a"],
                },
                {
                    "route_template": "/items/{sku}",
                    "method": "POST",
                    "evidence_refs": ["b"],
                },
            ],
        }
        self.assertEqual(inferred_spec(snapshot)["paths"], {})

    async def test_integrated_mode_fails_closed(self):
        async with self.connect(create_app(self.path, mode="integrated")) as client:
            self.assertEqual((await client.get("/v1/health")).status_code, 503)
            self.assertEqual(
                (
                    await client.post("/v1/discover", json=envelope(payload()))
                ).status_code,
                503,
            )
