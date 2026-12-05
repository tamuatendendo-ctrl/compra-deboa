import unittest
from scripts.offer_engine import evaluate_offer


class OfferEngineTests(unittest.TestCase):
    def good_offer(self, **overrides):
        values = dict(
            current_price=80, reference_price=100, shipping_price=0,
            coupon_discount=0, availability="in_stock",
            affiliate_verified=True, latest_price_observation_age_hours=1,
        )
        values.update(overrides)
        return evaluate_offer(**values)

    def test_twenty_reais_savings_qualifies_without_history(self):
        result = self.good_offer()
        self.assertEqual(result["savings_brl"], 20)
        self.assertTrue(result["qualifies"])
        self.assertEqual(result["status"], "candidate")
        self.assertFalse(result["publishable"])

    def test_less_than_twenty_does_not_qualify(self):
        result = self.good_offer(current_price=81)
        self.assertFalse(result["qualifies"])
        self.assertIn("desconto_inferior_a_20_reais", result["reasons"])

    def test_missing_affiliate_is_pending(self):
        self.assertEqual(self.good_offer(affiliate_verified=False)["status"], "pending_affiliate")

    def test_shipping_and_coupon_are_in_final_price(self):
        result = self.good_offer(current_price=100, reference_price=140, shipping_price=10, coupon_discount=20)
        self.assertEqual(result["current_price"], 90)
        self.assertEqual(result["savings_brl"], 50)

    def test_out_of_stock_is_reported_from_product_page(self):
        self.assertIn("produto_indisponivel_na_pagina", self.good_offer(availability="out_of_stock")["reasons"])

    def test_invalid_price_rejected(self):
        with self.assertRaises(ValueError):
            self.good_offer(current_price=0)

    def test_stale_price_is_reported(self):
        result = self.good_offer(latest_price_observation_age_hours=25)
        self.assertIn("preco_desatualizado_ou_sem_timestamp", result["reasons"])

    def test_coupon_cannot_exceed_subtotal(self):
        with self.assertRaises(ValueError):
            self.good_offer(current_price=80, shipping_price=10, coupon_discount=100)


if __name__ == "__main__":
    unittest.main()
