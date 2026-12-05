import tempfile
import unittest
from pathlib import Path

from controller.budgets import BudgetGovernor
from controller.models import FixtureGateway, MeteredFixtureProvider, rule_only


class FixtureGatewayTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / ".tmp"
        root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.governor = BudgetGovernor(Path(self.temp.name) / "budget.sqlite")
        self.governor.configure("TEST", 2, 2)
        self.governor.register_run("run", 2, 2, 4)
        self.governor.register_price("fixture-price-v1", "fixture-provider", "TEST")

    def tearDown(self):
        self.temp.cleanup()

    def test_minimization_settlement_and_duplicate(self):
        provider = MeteredFixtureProvider()
        gateway = FixtureGateway(self.governor, provider)
        result = gateway.suggest("run", "once", "plan", ["private-ref"])
        self.assertEqual(result.suggestions, ("private-ref",))
        self.assertNotIn("private-ref", str(provider.last_payload))
        self.assertEqual(self.governor.usage("run")["actual_minor"], 1)
        self.assertEqual(
            gateway.suggest("run", "once", "plan", ["private-ref"]).status,
            "budget_unavailable",
        )
        self.assertEqual(provider.calls, 1)

    def test_bad_output_is_metered_and_discarded(self):
        result = FixtureGateway(
            self.governor, MeteredFixtureProvider(malformed=True)
        ).suggest("run", "bad", "plan", ["ref"])
        self.assertEqual(result.status, "invalid_output")
        self.assertEqual(result.suggestions, ())
        self.assertEqual(self.governor.usage("run")["actual_minor"], 1)

    def test_failed_provider_retains_uncertain_and_no_retry(self):
        provider = MeteredFixtureProvider(fail=True)
        gateway = FixtureGateway(self.governor, provider)
        self.assertEqual(
            gateway.suggest("run", "failure", "plan", ["ref"]).status,
            "provider_uncertain",
        )
        self.assertEqual(
            BudgetGovernor(self.governor.path).usage("run")["uncertain_minor"], 1
        )
        self.assertEqual(
            gateway.suggest("run", "failure", "plan", ["ref"]).status,
            "budget_unavailable",
        )
        self.assertEqual(provider.calls, 1)

    def test_exhaustion_and_rule_only(self):
        provider = MeteredFixtureProvider()
        gateway = FixtureGateway(self.governor, provider)
        for key in ("a", "b"):
            self.assertEqual(
                gateway.suggest("run", key, "report", []).status, "suggested"
            )
        self.assertEqual(
            gateway.suggest("run", "c", "report", []).status, "budget_unavailable"
        )
        self.assertEqual(provider.calls, 2)
        self.assertEqual(rule_only().suggestions, ())
