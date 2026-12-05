import unittest
from scripts.affiliate_verifier import identify_destination, verify_affiliate_destination


class AffiliateVerifierTests(unittest.TestCase):
    def test_amazon_asin(self):
        url = "https://www.amazon.com.br/dp/B0ABC12345?tag=example"
        self.assertEqual(identify_destination("amazon", url), "B0ABC12345")
        self.assertEqual(verify_affiliate_destination("amazon", "B0ABC12345", url)["status"], "verified")

    def test_amazon_wrong_product_is_invalid(self):
        result = verify_affiliate_destination("amazon", "B0ABC12345", "https://amazon.com.br/dp/B000000000")
        self.assertEqual(result["status"], "invalid")

    def test_mercado_livre_item(self):
        url = "https://produto.mercadolivre.com.br/MLB-1234567890-produto-exemplo"
        self.assertEqual(identify_destination("mercado-livre", url), "MLB1234567890")

    def test_shopee_item(self):
        url = "https://shopee.com.br/product/12345/987654321"
        self.assertEqual(identify_destination("shopee", url), "987654321")

    def test_shortener_or_unknown_destination_stays_pending(self):
        result = verify_affiliate_destination("shopee", "987654321", "https://s.shopee.com.br/abc")
        self.assertEqual(result["status"], "pending")

    def test_unconfirmed_external_id_stays_pending(self):
        self.assertEqual(verify_affiliate_destination("amazon", None, "https://amazon.com.br/dp/B0ABC12345")["status"], "pending")

    def test_non_https_rejected(self):
        self.assertIsNone(identify_destination("amazon", "http://amazon.com.br/dp/B0ABC12345"))


if __name__ == "__main__":
    unittest.main()
