import unittest
from unittest.mock import patch
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from discovery_engine import _ROBOTS_CACHE, extract_jsonld_products, marketplace_identity, parse_brl_price, product_observation, robots_allowed

class DiscoveryTests(unittest.TestCase):
    def test_brl_prices(self):
        self.assertEqual(parse_brl_price("R$ 1.299,90"), 1299.90)
        self.assertEqual(parse_brl_price("Oferta 89,90"), 89.90)
        self.assertEqual(parse_brl_price("89.90"), 89.90)
        self.assertEqual(parse_brl_price("1.299"), 1299.0)
        self.assertIsNone(parse_brl_price("sem preço"))
    def test_jsonld_product_to_observation(self):
        html = """<script type="application/ld+json">{"@type":"Product","name":"Mouse Gamer","sku":"B0ABC12345","url":"https://www.amazon.com.br/dp/B0ABC12345","offers":{"price":"89.90","priceCurrency":"BRL","availability":"https://schema.org/InStock"}}</script>"""
        product = extract_jsonld_products(html)[0]
        obs = product_observation(product, "https://ofertas.example/promo", "rss:ofertas.example")
        self.assertEqual((obs["marketplace"], obs["external_id"], obs["price"]), ("amazon","B0ABC12345",89.90))
        self.assertEqual(obs["availability"], "in_stock")
    def test_marketplace_url_ids(self):
        self.assertEqual(marketplace_identity("https://produto.mercadolivre.com.br/MLB-1234567890-item", {}), ("mercado-livre","MLB1234567890"))
        self.assertEqual(marketplace_identity("https://shopee.com.br/item-i.12345.987654321", {}), ("shopee","987654321"))
    def test_offer_url_identifies_marketplace_when_product_url_is_missing(self):
        product = {
            "@type": "Product",
            "name": "Mouse Gamer",
            "url": "https://ofertas.example/promo",
            "offers": {
                "url": "https://www.amazon.com.br/dp/B0ABC12345",
                "price": "89.90",
                "priceCurrency": "BRL",
                "availability": "https://schema.org/InStock",
            },
        }
        obs = product_observation(product, "https://ofertas.example/promo", "rss:ofertas.example")
        self.assertEqual((obs["marketplace"], obs["external_id"], obs["price"]),
                         ("amazon", "B0ABC12345", 89.90))

    def test_respects_robots_txt_disallow_rules(self):
        _ROBOTS_CACHE.clear()
        robots = b"User-agent: *\nDisallow: /private\n"
        with patch("discovery_engine.safe_fetch", return_value=(robots, "https://store.example/robots.txt")):
            self.assertFalse(robots_allowed("https://store.example/private/item", {"store.example"}))
            self.assertTrue(robots_allowed("https://store.example/public/item", {"store.example"}))

    def test_non_marketplace_is_not_ingested(self):
        self.assertIsNone(product_observation({"@type":"Product","name":"X","offers":{"price":"20"}}, "https://loja.example/p", "test"))
    def test_non_brl_is_not_ingested(self):
        p={"@type":"Product","name":"X","url":"https://amazon.com.br/dp/B0ABC12345","offers":{"price":"20","priceCurrency":"USD"}}
        self.assertIsNone(product_observation(p,"https://deals.example","test"))

if __name__ == "__main__": unittest.main()
