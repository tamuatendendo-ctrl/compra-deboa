import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from tavily_marketplace_search import build_query, discover_one_rotating, search_candidates, inspect_product_page


class TavilyMarketplaceSearchTests(unittest.TestCase):
    def test_builds_clean_product_query_without_exact_phrase_or_promotion(self):
        self.assertEqual(build_query('Notebook "ASUS" por R$ 2.999,90 no Pix'), "Notebook ASUS")
        self.assertEqual(build_query("Panela Philco PPAE01 220V por R$ 85,40"), "Panela Philco PPAE01 220V")

    def test_requires_provider_key(self):
        with self.assertRaisesRegex(ValueError, "TAVILY_API_KEY"):
            search_candidates("Notebook Samsung", "")

    def test_only_returns_direct_marketplace_results(self):
        payload = {"results": [
            {"title": "Notebook Samsung Galaxy Book4", "url": "https://www.amazon.com.br/dp/B0ABCDE123",
             "content": "Oferta por R$ 2.999,90"},
            {"title": "Notebook Samsung Galaxy Book4", "url": "https://shopee.com.br/Notebook-i.12345.987654321",
             "content": "R$ 2.899,00"},
            {"title": "Notebook Samsung Galaxy Book4", "url": "https://www.amazon.com.br/dp/B0ABCDE123?ref_=tracking",
             "content": "R$ 2.999,90"},
            {"title": "Matéria sobre promoção", "url": "https://example.com/noticia", "content": "R$ 1,00"},
            {"title": "Página falsa", "url": "https://amazon.com.br.evil.example/dp/B0ABCDE123", "content": "R$ 1,00"},
            {"title": "Produto sem identificador na URL", "url": "https://www.amazon.com.br/s?k=notebook", "content": "Confira o produto"},
            {"title": "Segurança — Mercado Livre", "url": "https://produto.mercadolivre.com.br/MLB-7665070666-notebook-exemplo-_JM", "content": "Verifique se você é humano"},
            {"title": "Ops! Seu navegador não é mais aceito!", "url": "https://www.amazon.com.br/dp/B0ABCDEF12", "content": "Atualize seu navegador"},
            {"title": "Mercado Livre", "url": "https://www.mercadolivre.com.br/liquidificador-solac/p/MLB19451273", "content": "This page requires JavaScript to work"},
        ]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        with patch("tavily_marketplace_search.urllib.request.urlopen", return_value=response) as open_url:
            with patch("tavily_marketplace_search.inspect_product_page", return_value=(None, "not_checked")):
                results = search_candidates("Notebook Samsung Galaxy Book4", "test-key")
        request = open_url.call_args.args[0]
        sent = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.tavily.com/search")
        self.assertEqual(sent["include_domains"], ["amazon.com.br", "shopee.com.br", "mercadolivre.com.br"])
        self.assertEqual(len(results), 2)
        self.assertEqual({x["marketplace_hint"] for x in results}, {"amazon", "shopee"})
        self.assertEqual(results[0]["product"]["external_id"], "B0ABCDE123")
        self.assertEqual(results[1]["product"]["external_id"], "987654321")
        self.assertTrue(all(x["product"]["identity_basis"] == "marketplace_id" for x in results))
        self.assertEqual(results[0]["detected_price"], 2999.90)
        self.assertEqual(results[1]["detected_price"], 2899.00)
        self.assertTrue(all(x["status"] == "search_result_candidate" for x in results))

    def test_variant_conflict_in_search_snippet_blocks_page_inspection(self):
        payload = {"results": [{
            "title": "Notebook ASUS TUF Gamer A16 FA607NUQ NVIDIA RTX 4050 ...",
            "url": "https://www.amazon.com.br/dp/B0H4HL7ZBZ",
            "content": "Notebook ASUS TUF Gaming A16 FA607NUQ 8GB RAM 512GB SSD Ryzen 7 RTX 4050",
        }]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        with patch("tavily_marketplace_search.urllib.request.urlopen", return_value=response):
            with patch("tavily_marketplace_search.inspect_product_page") as inspect:
                results = search_candidates(
                    "Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050 16 GB 512 GB SSD",
                    "test-key",
                )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["match_assessment"]["status"], "variant_conflict")
        self.assertEqual(results[0]["page_validation"], "skipped_low_match_confidence")
        inspect.assert_not_called()

    def test_product_page_inspection_respects_robots_txt(self):
        with patch("tavily_marketplace_search.robots_allowed", return_value=False):
            with patch("tavily_marketplace_search.safe_fetch") as fetch:
                observation, status = inspect_product_page(
                    "https://www.amazon.com.br/dp/B08KGVNHLL", "amazon", "B08KGVNHLL"
                )
        self.assertIsNone(observation)
        self.assertEqual(status, "blocked_by_robots")
        fetch.assert_not_called()

    def test_product_page_reports_missing_offer_metadata_precisely(self):
        html = "<html><head><title>Produto WAP</title></head><body>Conteúdo público</body></html>"
        with patch("tavily_marketplace_search.robots_allowed", return_value=True):
            with patch("tavily_marketplace_search.safe_fetch", return_value=(
                html.encode(), "https://www.amazon.com.br/dp/B08KGVNHLL"
            )):
                with patch("tavily_marketplace_search.extract_jsonld_products", return_value=[]):
                    observation, status = inspect_product_page(
                        "https://www.amazon.com.br/dp/B08KGVNHLL", "amazon", "B08KGVNHLL"
                    )
        self.assertIsNone(observation)
        self.assertEqual(status, "page_loaded_without_price_metadata")

    def test_product_page_accepts_explicit_brl_in_stock_meta_when_jsonld_missing(self):
        html = """
        <html><head>
        <meta property="og:title" content="Tênis Puma Smash V2">
        <meta property="og:price:amount" content="229.99">
        <meta property="og:price:currency" content="BRL">
        <meta property="og:availability" content="instock">
        </head><body></body></html>
        """
        with patch("tavily_marketplace_search.robots_allowed", return_value=True):
            with patch("tavily_marketplace_search.safe_fetch", return_value=(
                html.encode(), "https://www.amazon.com.br/dp/B08KGVNHLL"
            )):
                with patch("tavily_marketplace_search.extract_jsonld_products", return_value=[]):
                    observation, status = inspect_product_page(
                        "https://www.amazon.com.br/dp/B08KGVNHLL", "amazon", "B08KGVNHLL"
                    )
        self.assertEqual(status, "meta_offer_verified")
        self.assertEqual(observation["price"], 229.99)
        self.assertEqual(observation["availability"], "in_stock")
        self.assertEqual(observation["source"], "marketplace-public-meta")

    def test_product_page_requires_structured_brl_in_stock_offer(self):
        product = {
            "@type": "Product",
            "name": "Tênis Puma Smash V2",
            "url": "https://www.amazon.com.br/dp/B08KGVNHLL",
            "offers": {
                "price": "229.99",
                "priceCurrency": "BRL",
                "availability": "https://schema.org/InStock",
            },
        }
        with patch("tavily_marketplace_search.robots_allowed", return_value=True):
            with patch("tavily_marketplace_search.safe_fetch", return_value=(b"<html/>", "https://www.amazon.com.br/dp/B08KGVNHLL")):
                with patch("tavily_marketplace_search.extract_jsonld_products", return_value=[product]):
                    observation, status = inspect_product_page(
                        "https://www.amazon.com.br/dp/B08KGVNHLL", "amazon", "B08KGVNHLL"
                    )
        self.assertEqual(status, "structured_offer_verified")
        self.assertEqual(observation["price"], 229.99)
        self.assertEqual(observation["availability"], "in_stock")

    def test_rotation_makes_at_most_one_provider_query(self):
        leads = [{"lead_id": "a", "title": "Produto A"}, {"lead_id": "b", "title": "Produto B"}]
        with patch("tavily_marketplace_search.search_candidates", return_value=[{"lead_id": "candidate"}]) as search:
            results, status = discover_one_rotating(leads, "test-key", rotation_seed=1)
        self.assertEqual(len(results), 1)
        self.assertEqual(search.call_count, 1)
        self.assertEqual(search.call_args.args[0], "Produto B")
        self.assertEqual(status["queries"], 1)
        self.assertEqual(status["provider"], "tavily")

    def test_rotation_prioritizes_identifiable_products_over_generic_leads(self):
        leads = [
            {"lead_id": "a", "title": "Kit com 4 Pilhas Recarregáveis AA Luatek NiMH 1800mAh 1,2V"},
            {"lead_id": "b", "title": "Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050 16GB 512GB SSD"},
            {"lead_id": "c", "title": "Samsung Galaxy S24 Ultra 256GB smartphone"},
            {"lead_id": "d", "title": "Fone Sony WH1000XM5 Bluetooth"},
            {"lead_id": "e", "title": "Produto para casa"},
        ]
        with patch("tavily_marketplace_search.search_candidates", return_value=[]) as search:
            _, status = discover_one_rotating(leads, "test-key", rotation_seed=0)
        self.assertEqual(search.call_args.args[0], leads[1]["title"])
        self.assertEqual(status["eligible_leads"], 5)
        self.assertGreaterEqual(status["qualified_leads"], 3)
        self.assertGreater(status["source_lead_priority"], 0)
        with patch("tavily_marketplace_search.search_candidates", return_value=[]) as search_next:
            _, next_status = discover_one_rotating(leads, "test-key", rotation_seed=1)
        self.assertNotEqual(search_next.call_args.args[0], search.call_args.args[0])
        self.assertEqual(next_status["queries"], 1)


if __name__ == "__main__":
    unittest.main()
