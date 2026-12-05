import unittest

from controller.budgets import BudgetError, conservative_cost


class PricingTests(unittest.TestCase):
    def test_rounds_combined_cost_up(self):
        self.assertEqual(conservative_cost(1, 1, 1, 1, 1000), 1)
        self.assertEqual(conservative_cost(500, 500, 1, 1, 1000), 1)
        self.assertEqual(conservative_cost(501, 500, 1, 1, 1000), 2)
        self.assertEqual(conservative_cost(0, 0, 2, 3, 1000), 0)

    def test_invalid_and_overflow(self):
        for args in [
            (1, 1, 1, 1, 0),
            (True, 1, 1, 1, 1),
            (-1, 1, 1, 1, 1),
            (2**63 - 1, 1, 2, 1, 1),
        ]:
            with self.assertRaises(BudgetError):
                conservative_cost(*args)
