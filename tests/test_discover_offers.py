import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from discover_offers import preserve_marketplace_hints, integrate_marketplace_observations


class DiscoverOffersTests(unittest.TestCase):
    def test_only_structured_verified_offer_is_promoted_to_observation(self):
        from types import SimpleNamespace
        result = SimpleNamespace(observations=[])
        leads = [
            {
                "status": "search_result_candidate",
                "detected_price": None,
                "product": {"marketplace": "amazon", "external_id": "B0ABC12345"},
                "structured_observation": {
                    "marketplace": "amazon", "external_id": "B0ABC12345",
                    "title": "Tênis Puma Smash V2", "price": 229.99,
                    "availability": "in_stock",
                    "product_url": "https://www.amazon.com.br/dp/B0ABC12345",
                },
            },
            {"status": "search_result_candidate", "structured_observation": None},
        ]
        integrated = integrate_marketplace_observations(result, leads)
        self.assertEqual(len(result.observations), 1)
        self.assertEqual(integrated[0]["status"], "structured_product_found")
        self.assertEqual(integrated[0]["detected_price"], 229.99)
        self.assertEqual(integrated[0]["product"]["availability"], "in_stock")
        self.assertEqual(integrated[1]["status"], "search_result_candidate")

    def test_duplicate_marketplace_identity_is_not_ingested_twice(self):
        from types import SimpleNamespace
        result = SimpleNamespace(observations=[{"marketplace": "amazon", "external_id": "B0ABC12345"}])
        leads = [{
            "status": "search_result_candidate",
            "structured_observation": {
                "marketplace": "amazon", "external_id": "B0ABC12345",
                "title": "Produto", "price": 10.0,
            },
        }]
        integrate_marketplace_observations(result, leads)
        self.assertEqual(len(result.observations), 1)
        self.assertEqual(leads[0]["status"], "search_result_candidate")

    def test_preserves_marketplace_hint_without_claiming_a_match(self):
        leads = [
            {"title": "Produto A", "marketplace_hint": "amazon"},
            {"title": "Produto B", "marketplace_hint": None},
            {"title": "Produto C", "marketplace_hint": "shopee", "product": {"title": "Produto C"}},
        ]
        result = preserve_marketplace_hints(leads)
        self.assertIs(result, leads)
        self.assertEqual(result[0]["product"], {"marketplace_hint": "amazon"})
        self.assertNotIn("product", result[1])
        self.assertEqual(result[2]["product"], {"title": "Produto C"})


if __name__ == "__main__":
    unittest.main()
