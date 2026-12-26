import unittest

from report import summarize_returns, summarize_sales


class SummaryTests(unittest.TestCase):
    def test_sales_totals_sorted_largest_first(self):
        rows = [
            {"region": "North", "amount": "10.50"},
            {"region": "South", "amount": "30"},
            {"region": "North", "amount": "5.25"},
        ]
        self.assertEqual(summarize_sales(rows), [["South", "30.00"], ["North", "15.75"]])

    def test_returns_totals_per_region(self):
        rows = [
            {"region": "East", "amount": "2.00"},
            {"region": "East", "amount": "3.50"},
            {"region": "West", "amount": "1"},
        ]
        self.assertEqual(summarize_returns(rows), [["East", "5.50"], ["West", "1.00"]])

    def test_amounts_are_totalled_to_cents(self):
        rows = [{"region": "North", "amount": "0.1"}, {"region": "North", "amount": "0.2"}]
        self.assertEqual(summarize_sales(rows), [["North", "0.30"]])
