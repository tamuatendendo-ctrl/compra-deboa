import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from discover_offers import preserve_marketplace_hints, integrate_marketplace_observations, build_discovered_products
from product_identity import find_product_candidates


class DiscoverOffersTests(unittest.TestCase):

    def test_build_discovered_products_enriches_identity_and_generates_variant_review_pair(self):
        leads = [
            {"title": "Geladeira Electrolux IS4S 435L", "product": {
                "marketplace": "amazon", "external_id": "B0ABCDE123",
                "title": "Geladeira Electrolux Side by Side IS4S 435L",
            }},
            {"title": "Geladeira Electrolux IS4S 440L", "product": {
                "marketplace": "shopee", "external_id": "22893986927",
                "title": "Geladeira Electrolux Side by Side IS4S 440L",
            }},
        ]
        products = build_discovered_products(leads)
        self.assertEqual(len(products), 2)
        self.assertEqual(products[0]["model_family_key"], products[1]["model_family_key"])
        self.assertNotEqual(products[0]["model_variant_key"], products[1]["model_variant_key"])
        candidates = find_product_candidates(products)
        self.assertEqual(len(candidates), 1)
        self.assertTrue(candidates[0]["review_required"])
        self.assertFalse(candidates[0]["merge_allowed"])
        self.assertEqual(candidates[0]["left"]["capacity_tokens"], ["435l"])
        self.assertEqual(candidates[0]["right"]["capacity_tokens"], ["440l"])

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
