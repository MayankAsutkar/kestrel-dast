import json
import unittest

from capture_demo import capture, run
from discovery.normalize import normalize


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    async def test_capture_normalizes_and_discards_query_and_values(self):
        corpus, unresolved = normalize(await capture("one"))
        output = corpus.model_dump_json()
        self.assertEqual(unresolved, [])
        self.assertEqual(
            {row.route_template for row in corpus.observations},
            {"/cards/{param1}", "/shelves"},
        )
        for value in ("101", "102", "view=fixture", "Demo card", "Demo shelf"):
            self.assertNotIn(value, output)

    async def test_single_numeric_observation_is_unresolved(self):
        records = await capture("one")
        records.requests.pop(1)
        corpus, unresolved = normalize(records)
        self.assertEqual(unresolved, ["one-1"])
        self.assertEqual(
            [row.route_template for row in corpus.observations], ["/shelves"]
        )

    async def test_absolute_urls_are_rejected(self):
        records = await capture("one")
        records.requests[0].path = "https://fixture.invalid/cards/101"
        with self.assertRaises(ValueError):
            normalize(records)

    async def test_capture_through_revision_comparison(self):
        evidence = await run()
        before, after = evidence["snapshots"]
        self.assertEqual(len(before["endpoints"]), 2)
        self.assertEqual(len(after["endpoints"]), 2)
        for endpoint in after["endpoints"]:
            self.assertEqual(endpoint["sources"], ["traffic"])
            self.assertIsNotNone(endpoint["last_seen"])
            self.assertIsNone(endpoint["reachable"])
        self.assertEqual(evidence["impact"]["completeness"], "partial")
        self.assertEqual(
            evidence["impact"]["affected_refs"],
            [
                item["endpoint_ref"]
                for item in after["endpoints"]
                if item["route_template"] == "/cards/{param1}"
            ],
        )
        self.assertNotIn("view=fixture", json.dumps(evidence))
