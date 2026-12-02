import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from serpapi_marketplace_search import build_query, discover_one_rotating, search_candidates


class SerpApiMarketplaceSearchTests(unittest.TestCase):
    def test_builds_bounded_query(self):
        query = build_query("Notebook Samsung Galaxy Book4")
        self.assertIn("site:amazon.com.br", query)
        self.assertIn("site:shopee.com.br", query)
        self.assertIn("site:mercadolivre.com.br", query)

    def test_requires_provider_key(self):
        with self.assertRaisesRegex(ValueError, "SERPAPI_API_KEY"):
            search_candidates("Notebook Samsung", "")

    def test_only_returns_direct_marketplace_product_pages(self):
        payload = {
            "organic_results": [
                {
                    "title": "Notebook Samsung Galaxy Book4",
                    "link": "https://www.amazon.com.br/dp/B0ABCDE123",
                    "snippet": "Oferta por R$ 2.999,90",
                },
                {
                    "title": "Notebook Samsung Galaxy Book4",
                    "link": "https://www.google.com/shopping/product/123",
                    "snippet": "R$ 2.999,90",
                },
                {
                    "title": "Notebook Samsung Galaxy Book4",
                    "link": "https://shopee.com.br/Notebook-i.12345.987654321",
                    "snippet": "R$ 2.899,00",
                },
                {
                    "title": "Página falsa",
                    "link": "https://amazon.com.br.evil.example/dp/B0ABCDE123",
                    "snippet": "R$ 1,00",
                },
            ]
        }
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        with patch("serpapi_marketplace_search.urllib.request.urlopen", return_value=response) as open_url:
            results = search_candidates("Notebook Samsung Galaxy Book4", "test-key")
        request = open_url.call_args.args[0]
        self.assertIn("gl=br", request.full_url)
        self.assertNotIn("location=", request.full_url)
        self.assertEqual(len(results), 2)
        self.assertEqual({item["marketplace_hint"] for item in results}, {"amazon", "shopee"})
        self.assertEqual(results[0]["product"]["external_id"], "B0ABCDE123")
        self.assertEqual(results[1]["product"]["external_id"], "987654321")
        self.assertTrue(all(item["status"] == "search_result_candidate" for item in results))

    def test_rotating_discovery_makes_at_most_one_provider_query(self):
        leads = [{"lead_id": "a", "title": "Produto A"}, {"lead_id": "b", "title": "Produto B"}]
        with patch("serpapi_marketplace_search.search_candidates", return_value=[{"lead_id": "candidate"}]) as search:
            results, status = discover_one_rotating(leads, "test-key", rotation_seed=1)
        self.assertEqual(len(results), 1)
        self.assertEqual(search.call_count, 1)
        self.assertEqual(search.call_args.args[0], "Produto B")
        self.assertEqual(status["queries"], 1)
        self.assertEqual(status["source_lead_id"], "b")


if __name__ == "__main__":
    unittest.main()
