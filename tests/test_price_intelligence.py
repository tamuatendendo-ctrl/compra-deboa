import unittest
from datetime import datetime, timezone, timedelta
from scripts.price_intelligence import analyze_price_history


class PriceIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
        self.history = [
            {"price": value, "observed_at": (self.now - timedelta(days=i)).isoformat()}
            for i, value in enumerate([100, 98, 102, 101, 99, 500])
        ]

    def test_uses_median_not_average_and_flags_inflated_reference(self):
        result = analyze_price_history(self.history, 70, as_of=self.now, suspicious_reference_price=150)
        self.assertEqual(result["median_price"], 100.5)
        self.assertTrue(result["reference_price_suspicious"])
        self.assertAlmostEqual(result["current_vs_median_discount_percent"], 30.35, places=2)

    def test_insufficient_history_does_not_claim_discount(self):
        result = analyze_price_history(self.history[:3], 70, as_of=self.now)
        self.assertFalse(result["history_sufficient"])
        self.assertIsNone(result["median_price"])
        self.assertIsNone(result["current_vs_median_discount_percent"])

    def test_ignores_future_invalid_and_old_observations(self):
        values = self.history + [
            {"price": 1, "observed_at": (self.now + timedelta(days=1)).isoformat()},
            {"price": -5, "observed_at": self.now.isoformat()},
            {"price": 2, "observed_at": (self.now - timedelta(days=120)).isoformat()},
            {"price": 10, "observed_at": "not-a-date"},
        ]
        result = analyze_price_history(values, 70, as_of=self.now)
        self.assertEqual(result["observations_used"], 6)
        self.assertEqual(result["lowest_observed_price"], 98)

    def test_rejects_non_finite_current_price(self):
        with self.assertRaises(ValueError):
            analyze_price_history(self.history, float("nan"), as_of=self.now)

    def test_ignores_non_finite_observations_and_parses_reference_safely(self):
        values = self.history + [{"price": float("inf"), "observed_at": self.now.isoformat()}]
        result = analyze_price_history(values, 70, as_of=self.now, suspicious_reference_price="not-a-price")
        self.assertEqual(result["observations_used"], 6)
        self.assertFalse(result["reference_price_suspicious"])

    def test_deduplicates_same_timestamp_and_price(self):
        values = self.history + [self.history[0]]
        result = analyze_price_history(values, 70, as_of=self.now)
        self.assertEqual(result["observations_used"], 6)


if __name__ == "__main__":
    unittest.main()
