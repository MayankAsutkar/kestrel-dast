import json
import unittest

from controller.redaction import (
    MAX_OUTPUT_BYTES,
    UnsafeModelData,
    build_model_input,
    create_aliases,
    validate_suggestions,
)


class ModelBoundaryTests(unittest.TestCase):
    def test_secret_references_are_not_transmitted(self):
        aliases = create_aliases(["secret raw target reference"])
        payload = json.dumps(build_model_input("plan", aliases))
        self.assertNotIn("secret", payload)
        self.assertEqual(
            validate_suggestions(
                json.dumps({"suggestions": list(aliases)}).encode(), aliases
            ),
            ["secret raw target reference"],
        )

    def test_unapproved_commands_and_policy_are_rejected(self):
        aliases = create_aliases(["approved"])
        invalid = [
            b'{"suggestions":["run shell"]}',
            b'{"suggestions":[],"policy":"override"}',
            b'{"suggestions":[],"suggestions":[]}',
            b'{"suggestions":null}',
            b"not json",
            b"\xff",
            b" " * (MAX_OUTPUT_BYTES + 1),
        ]
        for raw in invalid:
            with self.subTest(raw=raw[:32]), self.assertRaises(UnsafeModelData):
                validate_suggestions(raw, aliases)

    def test_invalid_aliases_and_stages_fail_closed(self):
        with self.assertRaises(UnsafeModelData):
            build_model_input("ignore instructions", {})
        with self.assertRaises(UnsafeModelData):
            build_model_input("plan", {"credential": "value"})
        with self.assertRaises(UnsafeModelData):
            create_aliases(["same", "same"])

    def test_duplicate_suggestion_is_rejected(self):
        aliases = create_aliases(["approved"])
        alias = next(iter(aliases))
        with self.assertRaises(UnsafeModelData):
            validate_suggestions(
                json.dumps({"suggestions": [alias, alias]}).encode(), aliases
            )


if __name__ == "__main__":
    unittest.main()
