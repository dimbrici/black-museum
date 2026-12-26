import unittest

from pricing import quote


class QuoteTests(unittest.TestCase):
    def test_small_order_pays_shipping(self):
        self.assertEqual(quote([["10.00", 2]], "", None), "24.99")

    def test_order_of_50_or_more_ships_free(self):
        self.assertEqual(quote([["30.00", 2]], "", None), "60.00")

    def test_gold_tier_takes_ten_percent_off(self):
        self.assertEqual(quote([["100.00", 1]], "gold", None), "90.00")
