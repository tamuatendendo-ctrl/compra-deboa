import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from serpapi_marketplace_search import build_query, discover_one_rotating, search_candidates


class SerpApiMarketplaceSearchTests(unittest.TestCase):
    def test_builds_clean_shopping_query_without_promo_or_price(self):
        query = build_query("Notebook Samsung Galaxy Book4 por R$ 2.999,90 - oferta")
        self.assertIn("Samsung Galaxy Book4", query)
        self.assertNotIn("2.999", query)
        self.assertNotIn("oferta", query)

    def test_requires_provider_key(self):
        with self.assertRaisesRegex(ValueError, "SERPAPI_API_KEY"):
            search_candidates("Notebook Samsung", "")

    def test_uses_google_shopping_engine_and_only_direct_marketplace_products(self):
        payload = {
            "shopping_results": [
                {
                    "title": "Notebook Samsung Galaxy Book4 16GB RAM 512GB SSD",
                    "product_link": "https://www.amazon.com.br/dp/B0ABCDE123",
                    "price": "R$ 2.999,90",
                    "source": "Amazon.com.br",
                },
                {
                    "title": "Notebook Samsung Galaxy Book4 16GB",
                    "product_link": "https://shopee.com.br/Notebook-i.12345.987654321",
                    "price": "R$ 2.899,00",
                    "source": "Shopee",
                },
                {
                    "title": "Notebook Samsung Galaxy Book4",
                    "product_link": "https://www.google.com/shopping/product/123",
                    "price": "R$ 2.999,90",
                    "source": "Google Shopping",
                },
                {
                    "title": "Página falsa",
                    "product_link": "https://amazon.com.br.evil.example/dp/B0ABCDE123",
                    "price": "R$ 1,00",
                    "source": "Fake",
                },
                {
                    "title": "Notebook Samsung Galaxy Book4",
                    "product_link": "https://www.amazon.com.br/dp/B0PRICE123",
                    "price": "2.999,90",
                    "extracted_price": 2999.90,
                    "source": "Amazon",
                },
            ],
            "organic_results": [
                {
                    "title": "Não deve ser usado como fallback orgânico",
                    "link": "https://www.amazon.com.br/dp/B0ORGANIC12",
                    "snippet": "R$ 1,00",
                }
            ],
        }
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        with patch("serpapi_marketplace_search.urllib.request.urlopen", return_value=response) as open_url:
            results = search_candidates("Notebook Samsung Galaxy Book4 16GB RAM 512GB SSD", "test-key")
        request = open_url.call_args.args[0]
        query = parse_qs(urlsplit(request.full_url).query)
        self.assertEqual(query["engine"], ["google_shopping"])
        self.assertEqual(query["gl"], ["br"])
        self.assertEqual(query["hl"], ["pt"])
        self.assertEqual(len(results), 3)
        self.assertEqual({item["marketplace_hint"] for item in results}, {"amazon", "shopee"})
        self.assertEqual(results[0]["product"]["external_id"], "B0ABCDE123")
        self.assertEqual(results[1]["product"]["external_id"], "987654321")
        self.assertEqual(results[0]["detected_price"], 2999.90)
        self.assertEqual(results[1]["detected_price"], 2899.00)
        self.assertIsNone(results[2]["detected_price"])
        self.assertEqual(results[0]["source"], "serpapi-google-shopping")
        self.assertTrue(all(item["status"] == "search_result_candidate" for item in results))

    def test_reports_filter_reasons_without_exposing_product_urls(self):
        payload = {"shopping_results": [
            {"title": "Produto Amazon", "product_link": "https://www.amazon.com.br/dp/B0ABCDE123"},
            {"title": "Resultado Google", "product_link": "https://www.google.com/shopping/product/123"},
            {"title": "Sem destino"},
            {"product_link": "https://www.amazon.com.br/dp/B0ABCDE124"},
            {"title": "Link sem identificador", "product_link": "https://www.amazon.com.br/resultado"},
        ]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", return_value=response):
            results = search_candidates("Produto Amazon", "test-key", diagnostics=diagnostics)
        self.assertEqual(len(results), 1)
        self.assertEqual(diagnostics["raw_shopping_results"], 5)
        self.assertEqual(diagnostics["accepted_marketplace_results"], 1)
        self.assertEqual(diagnostics["rejected_non_marketplace_or_indirect_url"], 1)
        self.assertEqual(diagnostics["rejected_missing_url"], 1)
        self.assertEqual(diagnostics["rejected_missing_title"], 1)
        self.assertEqual(diagnostics["rejected_invalid_marketplace_identity"], 1)
        self.assertEqual(diagnostics["marketplace_hosts_seen"], {"www.amazon.com.br": 2})
        self.assertNotIn("url", diagnostics)

    def test_unwraps_google_redirect_only_to_allowlisted_marketplace(self):
        from urllib.parse import quote
        wrapped = "https://www.google.com/url?url=" + quote("https://www.amazon.com.br/dp/B0ABCDE123", safe="")
        payload = {"shopping_results": [{
            "title": "Notebook Amazon",
            "product_link": wrapped,
            "source": "Amazon",
            "price": "R$ 2.999,90",
        }]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", return_value=response):
            results = search_candidates("Notebook Amazon", "test-key", diagnostics=diagnostics)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["url"], "https://www.amazon.com.br/dp/B0ABCDE123")
        self.assertEqual(diagnostics["url_hosts_by_field"]["product_link"], {"www.google.com": 1})
        self.assertEqual(diagnostics["source_labels_seen"], {"Amazon": 1})

    def test_google_redirect_to_unapproved_host_is_rejected(self):
        from urllib.parse import quote
        wrapped = "https://www.google.com/url?url=" + quote("https://evil.example/product/1", safe="")
        payload = {"shopping_results": [{"title": "Produto", "product_link": wrapped}]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", return_value=response):
            results = search_candidates("Produto", "test-key", diagnostics=diagnostics)
        self.assertEqual(results, [])
        self.assertEqual(diagnostics["rejected_non_marketplace_or_indirect_url"], 1)

    def test_deduplicates_same_direct_product(self):
        payload = {"shopping_results": [
            {"title": "Notebook Samsung Galaxy Book4", "product_link": "https://www.amazon.com.br/dp/B0ABCDE123?tag=one", "price": "R$ 2.999,90"},
            {"title": "Notebook Samsung Galaxy Book4", "product_link": "https://www.amazon.com.br/dp/B0ABCDE123?tag=two", "price": "R$ 2.899,90"},
        ]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        with patch("serpapi_marketplace_search.urllib.request.urlopen", return_value=response):
            results = search_candidates("Notebook Samsung Galaxy Book4", "test-key")
        self.assertEqual(len(results), 1)

    def test_rotating_discovery_makes_at_most_one_provider_query(self):
        leads = [{"lead_id": "a", "title": "Produto A"}, {"lead_id": "b", "title": "Produto B"}]
        with patch("serpapi_marketplace_search.search_candidates", return_value=[{"lead_id": "candidate"}]) as search:
            results, status = discover_one_rotating(leads, "test-key", rotation_seed=1)
        self.assertEqual(len(results), 1)
        self.assertEqual(search.call_count, 1)
        self.assertEqual(status["queries"], 1)
        self.assertEqual(status["provider"], "serpapi_google_shopping")
        self.assertEqual(status["source_lead_id"], "b")


if __name__ == "__main__":
    unittest.main()
