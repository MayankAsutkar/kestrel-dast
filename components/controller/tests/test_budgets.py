"""Tests for the isolated ledger, not provider billing or integration."""

import concurrent.futures
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from controller.budgets import BudgetError, BudgetGovernor


class BudgetTests(unittest.TestCase):
    def setUp(self):
        # SQLite must be able to write inside the component sandbox on Windows.
        temp_root = Path(__file__).resolve().parents[1] / ".tmp"
        temp_root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=temp_root)
        self.path = Path(self.temp.name) / "state.sqlite"
        self.g = BudgetGovernor(self.path)
        self.g.configure("USD", 100, 20)
        self.g.register_run("run", 100, 20, 1000)
        self.g.register_price("price-v1", "fixture-provider", "USD")

    def tearDown(self):
        self.temp.cleanup()

    def reserve(self, key, amount=10, tokens=10):
        return self.g.reserve(
            key, "run", key, "fixture-provider", "price-v1", amount, tokens
        )

    def test_concurrent_claims_obey_cap(self):
        def claim(i):
            try:
                self.reserve(str(i), 10)
                return True
            except BudgetError:
                return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
            outcomes = list(executor.map(claim, range(20)))
        self.assertEqual(sum(outcomes), 10)
        self.assertEqual(self.g.usage("run")["reserved_minor"], 100)

    def test_cross_process_claims_obey_cap(self):
        code = """import sys
from controller.budgets import BudgetGovernor, BudgetError
try:
    BudgetGovernor(sys.argv[1]).reserve(sys.argv[2], 'run', sys.argv[2], 'fixture-provider', 'price-v1', 10, 10)
except BudgetError:
    sys.exit(10)
"""
        workers = [
            subprocess.Popen(
                [sys.executable, "-c", code, str(self.path), f"process-{i}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=Path(__file__).resolve().parents[1],
            )
            for i in range(20)
        ]
        outcomes = [worker.wait(timeout=30) for worker in workers]
        self.assertEqual(outcomes.count(0), 10)
        self.assertEqual(outcomes.count(10), 10)
        self.assertEqual(self.g.usage("run")["reserved_minor"], 100)

    def test_uncertain_survives_restart_and_idempotent_settlement(self):
        self.reserve("a", 75)
        self.g.uncertain("a", "request-a")
        self.g = BudgetGovernor(self.path)
        self.assertEqual(self.g.usage("run")["uncertain_minor"], 75)
        with self.assertRaises(BudgetError):
            self.reserve("b", 26)
        self.g.settle("a", 70, 9, "price-v1", "request-a")
        self.g.settle("a", 70, 9, "price-v1", "request-a")
        self.assertEqual(self.g.usage("run")["actual_minor"], 70)
        with self.assertRaises(BudgetError):
            self.g.settle("a", 69, 9, "price-v1", "request-a")

    def test_duplicate_and_price_mismatch(self):
        self.reserve("a")
        self.reserve("a")
        self.assertEqual(self.g.usage("run")["model_calls"], 1)
        with self.assertRaises(BudgetError):
            self.reserve("a", 11)
        with self.assertRaises(BudgetError):
            self.g.settle("a", 1, 1, "other-price", "request")
        self.assertEqual(self.g.usage("run")["reserved_minor"], 10)

    def test_daily_cap_across_runs(self):
        self.g.register_run("other", 100, 5, 100)
        self.reserve("a", 80)
        with self.assertRaises(BudgetError):
            self.g.reserve("b", "other", "b", "fixture-provider", "price-v1", 21, 10)

    def test_invalid_and_overflow(self):
        for value in (-1, True, 2**63):
            with self.assertRaises(BudgetError):
                self.reserve("a", value)
        self.reserve("a", 10)
        with self.assertRaises(BudgetError):
            self.g.settle("a", 11, 10, "price-v1", "request")
        self.assertEqual(self.g.usage("run")["reserved_minor"], 10)

    def test_zero_budget_denies_positive_reservation(self):
        self.g.register_run("zero", 0, 1, 10)
        with self.assertRaises(BudgetError):
            self.g.reserve("a", "zero", "a", "fixture-provider", "price-v1", 1, 1)


if __name__ == "__main__":
    unittest.main()
