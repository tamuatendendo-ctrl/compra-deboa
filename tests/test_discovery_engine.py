import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from discovery_engine import (
    extract_jsonld_products,
    marketplace_identity,
    parse_brl_price,
    product_observation,
)


class DiscoveryEngineTests(unittest.TestCase):
    def test_parses_brazilian_prices(self):
        self.assertEqual(parse_brl_price("Oferta por R$ 1.299,90"), 1299.90)
        self.assertEqual(parse_brl_price("R$ 89,90"), 89.90)
        self.assertIsNone(parse_brl_price("preço indisponível"))

    def test_extracts_jsonld_product(self):
        html = '''
        <script type="application/ld+json">
        {"@type":"Product","name":"Mouse Gamer","offers":{"price":"89.90","priceCurrency":"BRL"}}
        </script>
        '''
        products = extract_jsonld_products(html)
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]["name"], "Mouse Gamer")

    def test_identifies_marketplace_ids(self):
        self.assertEqual(
            marketplace_identity("https://www.amazon.com.br/dp/B0ABC12345", {}),
            ("amazon", "B0ABC12345"),
        )
        self.assertEqual(
            marketplace_identity("https://produto.mercadolivre.com.br/MLB-1234567890-mouse", {}),
            ("mercado-livre", "MLB1234567890"),
        )
        self.assertEqual(
            marketplace_identity("https://shopee.com.br/product/123/987654321", {}),
            ("shopee", "987654321"),
        )

    def test_uses_marketplace_url_from_offer(self):
        product = {
            "@type": "Product",
            "name": "Mouse Gamer",
            "offers": {
                "url": "https://www.amazon.com.br/dp/B0ABC12345",
                "price": "89.90",
                "priceCurrency": "BRL",
                "availability": "https://schema.org/InStock",
            },
        }
        observation = product_observation(product, "https://promosite.example/oferta", "rss:promosite.example")
        self.assertIsNotNone(observation)
        self.assertEqual(observation["marketplace"], "amazon")
        self.assertEqual(observation["external_id"], "B0ABC12345")
        self.assertEqual(observation["price"], 89.90)
        self.assertEqual(observation["product_url"], product["offers"]["url"])


if __name__ == "__main__":
    unittest.main()
