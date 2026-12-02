import unittest
from scripts.offer_engine import evaluate_offer


class OfferEngineTests(unittest.TestCase):
    def good_offer(self, **overrides):
        values = dict(
            current_price=70, reference_price=100, shipping_price=0,
            coupon_discount=0, availability="in_stock",
            affiliate_verified=True, seller_rating=4.8,
            price_history=[100, 98, 105, 100, 102, 99],
            latest_price_observation_age_hours=1,
        )
        values.update(overrides)
        return evaluate_offer(**values)

    def test_strong_offer_is_approved_but_never_published_by_engine(self):
        result = self.good_offer()
        self.assertEqual(result["status"], "approved")
        self.assertGreaterEqual(result["score"], 70)
        self.assertFalse(result["publishable"])

    def test_missing_affiliate_is_pending(self):
        result = self.good_offer(affiliate_verified=False)
        self.assertEqual(result["status"], "pending_affiliate")
        self.assertFalse(result["publishable"])

    def test_insufficient_history_never_approves(self):
        result = self.good_offer(price_history=[100, 99])
        self.assertEqual(result["status"], "candidate")
        self.assertIn("historico_insuficiente", result["reasons"])

    def test_shipping_and_coupon_are_in_final_price(self):
        result = self.good_offer(current_price=80, shipping_price=10, coupon_discount=20)
        self.assertEqual(result["current_price"], 70)

    def test_out_of_stock_never_approves(self):
        result = self.good_offer(availability="out_of_stock")
        self.assertEqual(result["status"], "candidate")

    def test_invalid_price_rejected(self):
        with self.assertRaises(ValueError):
            self.good_offer(current_price=0)

    def test_stale_or_untimestamped_price_never_approves(self):
        stale = self.good_offer(latest_price_observation_age_hours=25)
        missing = self.good_offer(latest_price_observation_age_hours=None)
        self.assertEqual(stale["status"], "candidate")
        self.assertEqual(missing["status"], "candidate")
        self.assertIn("preco_desatualizado_ou_sem_timestamp", stale["reasons"])

    def test_inflated_reference_price_is_flagged_and_cannot_approve(self):
        result = self.good_offer(reference_price=150)
        self.assertTrue(result["reference_price_suspicious"])
        self.assertEqual(result["status"], "candidate")
        self.assertIn("preco_referencia_suspeito", result["reasons"])

    def test_coupon_cannot_exceed_subtotal(self):
        with self.assertRaises(ValueError):
            self.good_offer(current_price=80, shipping_price=10, coupon_discount=100)

    def test_invalid_history_value_is_rejected(self):
        with self.assertRaises(ValueError):
            self.good_offer(price_history=[100, 99, 98, 97, float("nan")])


if __name__ == "__main__":
    unittest.main()
