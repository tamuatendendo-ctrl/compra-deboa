import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from serpapi_marketplace_search import _detail_lookup_eligible, _installment_total, _shopping_price_details, build_query, discover_one_rotating, search_candidates


class SerpApiMarketplaceSearchTests(unittest.TestCase):
    def test_builds_clean_shopping_query_without_promo_or_price(self):
        query = build_query("Notebook Samsung Galaxy Book4 por R$ 2.999,90 - oferta")
        self.assertIn("laptop Samsung Galaxy Book4", query)
        self.assertNotIn("2.999", query)
        self.assertNotIn("oferta", query)

    def test_focuses_shopping_query_on_explicit_brand_and_model_code(self):
        self.assertEqual(
            build_query("Philco Secador de Cabelos PSA3250 Íons Tourmaline 2100W 127V"),
            "Secador Philco PSA3250",
        )
        self.assertEqual(
            build_query("Geladeira HQ duplex 230 litros cinza HQ230RDFS por R$ 1.709"),
            "Geladeira HQ HQ230RDFS",
        )
        self.assertEqual(
            build_query("Geladeira HQ defrost 290 litros branca HQ-290RDF por R$ 1.769"),
            "Geladeira HQ 290RDF",
        )
        self.assertEqual(
            build_query("Notebook Samsung Galaxy Book4 16GB RAM 512GB SSD"),
            "laptop Samsung Galaxy Book4",
        )
        self.assertEqual(
            build_query("Air Fryer elétrica WAP Barbecue Heat 8 em 1 digital WC AB1030 (220V)"),
            "Air Fryer WAP AB1030",
        )
        self.assertEqual(
            build_query("JBL Quantum 100M2 Fone de Ouvido Gamer com Fio e Microfone Removível Preto"),
            "Fone JBL Quantum 100M2",
        )
        self.assertEqual(
            build_query("Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD"),
            "laptop Lenovo IdeaPad 15IAU7",
        )
        self.assertEqual(
            build_query("Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050 16GB RAM 512GB SSD"),
            "laptop ASUS TUF FA607NUQ",
        )
        self.assertEqual(
            build_query("Controle sem fio Sony DualSense para PS5 branco CFI-ZCT1W por R$ 399"),
            "Controle Sony DualSense ZCT1W",
        )

    def test_skips_detail_lookup_for_mixed_model_codes_that_may_be_accessories(self):
        assessment = {
            "status": "manual_review",
            "score": 40,
            "source_model_codes": ["bfr37"],
            "candidate_model_codes": ["bfr37", "bfr38"],
            "partial_model_code_match": True,
            "missing_model_code": False,
            "variant_conflicts": [],
        }
        self.assertFalse(_detail_lookup_eligible(assessment))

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
        self.assertEqual(results[0]["source_lead"]["lead_id"], "b")
        self.assertEqual(results[0]["product"]["source_lead_id"], "b")
        self.assertEqual(results[0]["opportunity_classification"]["type"], "strong_candidate")
        self.assertFalse(results[0]["opportunity_classification"]["is_confirmed_match"])


    def test_rotation_prefers_model_coded_leads_over_generic_products(self):
        leads = [
            {"lead_id": "generic", "title": "Air Fryer Oven Britânia 11L 8 funções 1800W painel digital"},
            {"lead_id": "model", "title": "Air Fryer elétrica WAP Barbecue Heat WC AB1030 220V"},
        ]
        with patch("serpapi_marketplace_search.search_candidates", return_value=[]) as search:
            _, status = discover_one_rotating(leads, "test-key", rotation_seed=0)
        self.assertEqual(status["source_lead_id"], "model")
        self.assertEqual(search.call_count, 1)

    def test_resolves_google_shopping_product_to_allowlisted_marketplace_stores_with_one_detail_query(self):
        shopping_payload = {
            "shopping_results": [{
                "title": "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD",
                "product_link": "https://www.google.com/shopping/product/123",
                "product_id": "123456789",
                "source": "Google Shopping",
            }]
        }
        product_payload = {
            "product_results": {
                "title": "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD",
                "stores": [
                    {
                        "name": "Amazon.com.br",
                        "title": "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD",
                        "link": "https://www.amazon.com.br/dp/B0ABCDE123",
                        "price": "R$ 2.499,90",
                        "details_and_offers": ["Em estoque", "Entrega grátis"],
                    },
                    {
                        "name": "Shopee",
                        "title": "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD",
                        "link": "https://shopee.com.br/Notebook-i.12345.987654321",
                        "price": "R$ 2.399,90",
                        "details_and_offers": ["In stock"],
                    },
                    {
                        "name": "Loja falsa",
                        "title": "Notebook Lenovo IdeaPad 3 8GB RAM",
                        "link": "https://evil.example/product/1",
                        "price": "R$ 1,00",
                    },
                    {
                        "name": "Mercado Livre",
                        "title": "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 512GB SSD",
                        "link": "https://produto.mercadolivre.com.br/MLB-1234567890-notebook-lenovo",
                        "price": "R$ 2.599,00",
                    },
                ],
            }
        }
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            results = search_candidates("Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD", "test-key", diagnostics=diagnostics)
        self.assertEqual(open_url.call_count, 2)
        detail_query = parse_qs(urlsplit(open_url.call_args_list[1].args[0].full_url).query)
        self.assertEqual(detail_query["engine"], ["google_product"])
        self.assertEqual(detail_query["product_id"], ["123456789"])
        self.assertEqual(detail_query["offer_view"], ["true"])
        self.assertEqual(len(results), 3)
        self.assertEqual({item["marketplace_hint"] for item in results}, {"amazon", "shopee", "mercado-livre"})
        self.assertEqual(results[0]["product"]["seller"], "Amazon.com.br")
        self.assertEqual(results[0]["detected_price"], 2499.90)
        self.assertEqual(results[0]["product"]["availability"], "available")
        self.assertEqual(diagnostics["product_details_queries"], 1)
        self.assertEqual(diagnostics["total_serpapi_queries"], 2)
        self.assertEqual(diagnostics["product_details_accepted_stores"], 3)
        self.assertEqual(diagnostics["product_details_rejected_stores"]["non_marketplace_or_unsafe_url"], 1)
        self.assertNotIn("store_product_mismatch", diagnostics["product_details_rejected_stores"])

    def test_prefers_exact_offer_token_for_immersive_stores_and_only_resolves_one_product(self):
        shopping_payload = {"shopping_results": [
            {"title": "Notebook Lenovo IdeaPad 3 15IAU7", "immersive_product_page_token": "exact-token", "product_id": "111"},
            {"title": "Notebook Lenovo IdeaPad 5 15IAL7", "product_id": "222"},
        ]}
        product_payload = {"product_results": {"title": "Notebook Lenovo IdeaPad 3 15IAU7", "stores": []}}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            search_candidates("Notebook Lenovo IdeaPad 3 15IAU7", "test-key", diagnostics=diagnostics)
        self.assertEqual(open_url.call_count, 3)
        query = parse_qs(urlsplit(open_url.call_args_list[1].args[0].full_url).query)
        self.assertEqual(query["engine"], ["google_immersive_product"])
        self.assertEqual(query["page_token"], ["exact-token"])
        self.assertEqual(query["more_stores"], ["true"])
        self.assertNotIn("product_id", query)
        self.assertEqual(diagnostics["product_details_identifier"], "page_token")
        self.assertEqual(diagnostics["product_details_engine"], "google_immersive_product")
        self.assertEqual(diagnostics["total_serpapi_queries"], 3)

    def test_skips_product_details_when_shopping_already_returns_marketplace_candidates(self):
        shopping_payload = {"shopping_results": [{
            "title": "Notebook Lenovo IdeaPad 3 15IAU7",
            "product_link": "https://www.amazon.com.br/dp/B0ABCDE123",
            "product_id": "123",
        }]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(shopping_payload).encode()
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", return_value=response) as open_url:
            results = search_candidates("Notebook Lenovo IdeaPad 3 15IAU7", "test-key", diagnostics=diagnostics)
        self.assertEqual(open_url.call_count, 1)
        self.assertEqual(len(results), 1)
        self.assertEqual(diagnostics["total_serpapi_queries"], 1)
        self.assertEqual(diagnostics["product_details_queries"], 0)

    def test_allows_paid_detail_query_for_related_same_category_different_model(self):
        shopping_payload = {"shopping_results": [{
            "title": "Air Fryer Oven Digital Inox WAP Prosdócimo WAOD3 220V",
            "source": "Amazon.com.br - Retail",
            "immersive_product_page_token": "wrong-model-token",
        }]}
        product_payload = {"product_results": {
            "title": "Air Fryer Oven Digital Inox WAP Prosdócimo WAOD3 220V",
            "stores": [{
                "name": "Amazon.com.br",
                "title": "Air Fryer Oven Digital Inox WAP Prosdócimo WAOD3 220V",
                "link": "https://www.amazon.com.br/dp/B0RELAT123",
                "price": "R$ 599,90",
            }],
        }}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            results = search_candidates(
                "Air Fryer elétrica WAP Barbecue Heat 8 em 1 digital WC AB1030 (220V)",
                "test-key", diagnostics=diagnostics,
            )
        self.assertEqual(open_url.call_count, 2)
        self.assertEqual(diagnostics["product_details_queries"], 1)
        self.assertEqual(diagnostics["product_details_status"], "ok")
        self.assertEqual(diagnostics["product_details_shopping_match_assessment"]["match_level"], "related")
        self.assertEqual(len(results), 1)

    def test_allows_paid_lookup_for_manual_review_with_shared_exact_model_anchor(self):
        shopping_payload = {"shopping_results": [{
            "title": "Notebook ASUS TUF Gaming A16 FA607NUQ 16GB RAM 512GB SSD",
            "source": "Horizon Play",
            "immersive_product_page_token": "same-model-token",
        }]}
        product_payload = {"product_results": {
            "title": "Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050 16GB RAM 512GB SSD",
            "stores": [{
                "name": "Amazon.com.br",
                "title": "Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050 16GB RAM 512GB SSD",
                "link": "https://www.amazon.com.br/dp/B0ABCDE123",
                "price": "R$ 5.999,00",
            }],
        }}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            results = search_candidates(
                "Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050 16GB RAM 512GB SSD 144Hz",
                "test-key", diagnostics=diagnostics,
            )
        self.assertEqual(open_url.call_count, 2)
        self.assertEqual(diagnostics["product_details_queries"], 1)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["product"]["external_id"], "B0ABCDE123")

    def test_allows_abbreviated_store_title_when_parent_product_is_exact(self):
        source_title = "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD"
        shopping_payload = {"shopping_results": [{
            "title": source_title,
            "source": "Google Shopping",
            "product_id": "123456789",
        }]}
        product_payload = {"product_results": {
            "title": source_title,
            "stores": [{
                "name": "Amazon.com.br",
                "title": "Notebook Lenovo IdeaPad 3",
                "link": "https://www.amazon.com.br/dp/B0ABCDE123",
                "price": "R$ 2.499,90",
            }],
        }}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses):
            results = search_candidates(source_title, "test-key")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["product"]["external_id"], "B0ABCDE123")
        self.assertEqual(results[0]["match_assessment"]["status"], "strong_candidate")

    def test_uses_next_store_page_only_when_first_page_has_no_eligible_marketplace_offer(self):
        source_title = "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD"
        shopping_payload = {"shopping_results": [{
            "title": source_title,
            "source": "Google Shopping",
            "immersive_product_page_token": "page-token",
        }]}
        first_page = {"product_results": {
            "title": source_title,
            "stores": [{
                "name": "Loja externa",
                "title": source_title,
                "link": "https://www.example.com/produto",
            }],
        }, "stores_next_page_token": "next-stores-token"}
        second_page = {"product_results": {
            "title": source_title,
            "stores": [{
                "name": "Amazon.com.br",
                "title": source_title,
                "link": "https://www.amazon.com.br/dp/B0ABCDE123",
                "price": "R$ 2.499,90",
            }],
        }}
        responses = []
        for payload in (shopping_payload, first_page, second_page):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            results = search_candidates(source_title, "test-key", diagnostics=diagnostics)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["product"]["external_id"], "B0ABCDE123")
        self.assertEqual(open_url.call_count, 3)
        second_detail_query = parse_qs(urlsplit(open_url.call_args_list[2].args[0].full_url).query)
        self.assertEqual(second_detail_query["next_page_token"], ["next-stores-token"])
        self.assertEqual(diagnostics["product_details_queries"], 2)
        self.assertTrue(diagnostics["product_details_pagination_used"])

    def test_does_not_paginate_when_first_store_page_has_an_eligible_offer(self):
        source_title = "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD"
        shopping_payload = {"shopping_results": [{
            "title": source_title,
            "source": "Google Shopping",
            "immersive_product_page_token": "page-token",
        }]}
        product_payload = {"product_results": {
            "title": source_title,
            "stores": [{
                "name": "Amazon.com.br",
                "title": source_title,
                "link": "https://www.amazon.com.br/dp/B0ABCDE123",
                "price": "R$ 2.499,90",
            }],
        }, "stores_next_page_token": "unused-token"}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            results = search_candidates(source_title, "test-key", diagnostics=diagnostics)
        self.assertEqual(len(results), 1)
        self.assertEqual(open_url.call_count, 2)
        self.assertEqual(diagnostics["product_details_queries"], 1)
        self.assertFalse(diagnostics["product_details_pagination_used"])

    def test_prefers_best_product_match_when_preferred_marketplace_has_no_valid_candidate(self):
        source_title = "Britânia Fritadeira Air Fryer BFR37 Revestimento Dura Mais 4,2L 1500W 127V"
        shopping_payload = {"shopping_results": [
            {
                "title": "Cesto Completo Air Fryer Britania Bfr37 Bfr38 Original",
                "source": "Amazon.com.br - Seller",
                "immersive_product_page_token": "accessory-token",
            },
            {
                "title": "Air Fryer Fritadeira BFR37 1500W Britânia 4,2L",
                "source": "Britânia",
                "immersive_product_page_token": "brand-token",
            },
            {
                "title": "Fritadeira Air Fryer Britânia BFR37 4,2L 1500W Revestimento Dura Mais - Preto",
                "source": "Uau CAIXA",
                "immersive_product_page_token": "best-match-token",
            },
            {
                "title": "Britânia Bfr37 fritadeira air fryer preto 4,2L",
                "source": "Shopee",
                "immersive_product_page_token": "marketplace-token",
            },
        ]}
        product_payload = {"product_results": {
            "title": "Fritadeira Air Fryer Britânia BFR37 4,2L 1500W Revestimento Dura Mais - Preto",
            "stores": [],
        }}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            search_candidates(source_title, "test-key", diagnostics=diagnostics, preferred_marketplace="amazon")
        query = parse_qs(urlsplit(open_url.call_args_list[1].args[0].full_url).query)
        self.assertEqual(query["page_token"], ["marketplace-token"])
        self.assertEqual(diagnostics["product_details_attempted_items"][0]["source"], "Shopee")
        self.assertIn("Shopee", [item["source"] for item in diagnostics["product_details_attempted_items"]])

    def test_prefers_preferred_marketplace_token_over_higher_score_external_store(self):
        source_title = "Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050 16GB RAM 512GB SSD"
        shopping_payload = {"shopping_results": [
            {
                "title": "Notebook Gamer ASUS TUF A16 FA607NUQ Ryzen 7 RTX 4050 16GB RAM 512GB SSD",
                "source": "Horizon Play",
                "immersive_product_page_token": "external-token",
            },
            {
                "title": "Laptop Gamer Asus Tuf Gaming A16 FA607NUQ",
                "source": "Mercado Livre",
                "immersive_product_page_token": "marketplace-token",
            },
        ]}
        product_payload = {"product_results": {
            "title": source_title,
            "stores": [{
                "name": "Mercado Livre",
                "title": source_title,
                "link": "https://produto.mercadolivre.com.br/MLB-1234567890-notebook-asus-tuf",
                "price": "R$ 6.999,00",
                "original_price": "R$ 7.999,00",
                "discount": "12% off",
            }],
        }}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            results = search_candidates(
                source_title, "test-key", diagnostics=diagnostics,
                preferred_marketplace="mercado-livre",
            )
        query = parse_qs(urlsplit(open_url.call_args_list[1].args[0].full_url).query)
        self.assertEqual(query["engine"], ["google_immersive_product"])
        self.assertEqual(query["page_token"], ["marketplace-token"])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["marketplace_hint"], "mercado-livre")
        self.assertEqual(results[0]["product"]["original_price"], 7999.00)
        self.assertGreater(results[0]["product"]["discount_percentage"], 0)

    def test_rotating_discovery_passes_marketplace_hint_to_search(self):
        leads = [{"lead_id": "a", "title": "Notebook ASUS TUF A16 FA607NUQ", "marketplace_hint": "mercado-livre"}]
        with patch("serpapi_marketplace_search.search_candidates", return_value=[{"lead_id": "candidate"}]) as search:
            discover_one_rotating(leads, "test-key", rotation_seed=0)
        self.assertEqual(search.call_args.kwargs["preferred_marketplace"], "mercado-livre")

    def test_installment_price_is_normalized_to_full_total(self):
        item = {
            "price": "R$ 36,64",
            "extracted_price": 36.64,
            "installments_description": "3x de R$ 36,64",
            "monthly_payment_duration": 3,
            "total": "R$ 109,92",
            "extracted_total": 109.92,
        }
        price, evidence = _shopping_price_details(item)
        self.assertEqual(price, 109.92)
        self.assertEqual(evidence, "google_product_total_brl")

    def test_installment_price_without_total_uses_explicit_installment_math(self):
        item = {
            "price": "R$ 36,64",
            "installments_description": "3x de R$ 36,64",
            "monthly_payment_duration": 3,
        }
        price, evidence = _shopping_price_details(item)
        self.assertEqual(price, 109.92)
        self.assertEqual(evidence, "google_product_calculated_installment_total_brl")

    def test_full_price_is_not_replaced_by_lower_installment_amount(self):
        item = {
            "price": "R$ 109,90",
            "installments_description": "3x de R$ 36,63",
            "monthly_payment_duration": 3,
            "total": "R$ 109,90",
        }
        price, evidence = _shopping_price_details(item)
        self.assertEqual(price, 109.90)
        self.assertEqual(evidence, "google_product_explicit_brl")

    def test_installment_total_is_preserved_separately_from_cash_price(self):
        item = {
            "price": "R$ 126,09",
            "installments_description": "12x de R$ 126,09 (com juros)",
            "monthly_payment_duration": 12,
            "total": "R$ 1.194,99",
        }
        price, evidence = _shopping_price_details(item)
        self.assertEqual(price, 1194.99)
        self.assertEqual(evidence, "google_product_total_brl")
        self.assertEqual(_installment_total(item), 1513.08)

    def test_marketplace_identity_prefers_listing_item_id_over_catalog_id(self):
        from discovery_engine import marketplace_identity
        url = "https://www.mercadolivre.com.br/smart-tv-lg/p/MLB55927567?pdp_filters=item_id%3AMLB6224960422"
        self.assertEqual(marketplace_identity(url, {}), ("mercado-livre", "MLB6224960422"))

    def test_rejects_marketplace_price_above_source_deal_and_keeps_installment_total(self):
        source_title = "Philco Secador de Cabelos PSA3250 Íons Tourmaline 2100W 127V"
        shopping_payload = {"shopping_results": [{
            "title": source_title,
            "source": "Amazon.com.br - Retail",
            "product_id": "google-product-psa3250",
        }]}
        product_payload = {"product_results": {
            "title": "Philco Secador de Cabelos PSA3250 Íons Tourmaline 2100W",
            "stores": [
                {
                    "name": "Amazon.com.br - Retail",
                    "title": "Philco Secador de Cabelos PSA3250 Íons Tourmaline 2100W 127V",
                    "link": "https://www.amazon.com.br/dp/B0CWLKZ1XN",
                    "price": "R$ 36,64",
                    "extracted_price": 36.64,
                    "installments_description": "3x de R$ 36,64",
                    "monthly_payment_duration": 3,
                    "total": "R$ 109,92",
                    "details_and_offers": ["Em estoque on-line", "Frete grátis"],
                },
                {
                    "name": "Shopee",
                    "title": "Philco Secador de Cabelos PSA3250 2100W 127V",
                    "link": "https://shopee.com.br/product/307785200/23498083623",
                    "price": "R$ 246,91",
                    "details_and_offers": ["Em estoque on-line"],
                },
            ],
        }}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses):
            results = search_candidates(source_title, "test-key", diagnostics=diagnostics, source_price=109.90)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["detected_price"], 109.92)
        self.assertEqual(results[0]["product"]["price_evidence"], "google_product_total_brl")
        self.assertEqual(results[0]["product"]["price_comparison"], "near_source_price")
        self.assertEqual(diagnostics["product_details_rejected_stores"]["price_above_source"], 1)

    def test_product_details_failure_is_non_fatal_and_counted(self):
        shopping_payload = {"shopping_results": [{
            "title": "Notebook Lenovo IdeaPad 3 15IAU7",
            "product_link": "https://www.google.com/shopping/product/123",
            "product_id": "123",
        }]}
        shopping_response = MagicMock()
        shopping_response.__enter__.return_value.read.return_value = json.dumps(shopping_payload).encode()
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=[shopping_response, RuntimeError("temporary failure")]) as open_url:
            diagnostics = {}
            results = search_candidates("Notebook Lenovo IdeaPad 3 15IAU7", "test-key", diagnostics=diagnostics)
        self.assertEqual(results, [])
        self.assertEqual(open_url.call_count, 2)
        self.assertEqual(diagnostics["product_details_status"], "error")
        self.assertEqual(diagnostics["total_serpapi_queries"], 2)


    def test_prefers_marketplace_origin_product_for_single_details_query(self):
        shopping_payload = {"shopping_results": [
            {
                "title": "Notebook Acer Nitro V 16 RTX 5060 16GB RAM 512GB SSD",
                "source": "Magalu",
                "product_id": "magalu-product",
            },
            {
                "title": "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD",
                "source": "Amazon.com.br - Retail",
                "immersive_product_page_token": "amazon-exact-offer",
                "product_id": "amazon-product",
            },
            {
                "title": "Notebook Samsung Galaxy Book4 16GB RAM",
                "source": "Shopee",
                "product_id": "shopee-product",
            },
        ]}
        product_payload = {"product_results": {"title": "Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD", "stores": []}}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            search_candidates("Notebook Lenovo IdeaPad 3 15IAU7 8GB RAM 256GB SSD", "test-key", diagnostics=diagnostics)
        query = parse_qs(urlsplit(open_url.call_args_list[1].args[0].full_url).query)
        self.assertEqual(open_url.call_count, 3)
        self.assertEqual(query["engine"], ["google_immersive_product"])
        self.assertEqual(query["page_token"], ["amazon-exact-offer"])
        self.assertEqual(query["more_stores"], ["true"])
        self.assertEqual(diagnostics["product_details_source_label"], "Amazon.com.br - Retail")


    def test_uses_page_token_only_when_shopping_result_has_no_product_id(self):
        shopping_payload = {"shopping_results": [{
            "title": "Notebook Lenovo IdeaPad 3 15IAU7",
            "source": "Amazon.com.br",
            "immersive_product_page_token": "token-only",
        }]}
        product_payload = {"product_results": {"title": "Notebook Lenovo IdeaPad 3 15IAU7", "stores": []}}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            search_candidates("Notebook Lenovo IdeaPad 3 15IAU7", "test-key", diagnostics=diagnostics)
        query = parse_qs(urlsplit(open_url.call_args_list[1].args[0].full_url).query)
        self.assertEqual(query["engine"], ["google_immersive_product"])
        self.assertEqual(query["page_token"], ["token-only"])
        self.assertEqual(query["more_stores"], ["true"])
        self.assertEqual(diagnostics["product_details_identifier"], "page_token")


    def test_product_id_fallback_requests_extended_google_product_offers(self):
        shopping_payload = {"shopping_results": [{
            "title": "Notebook Lenovo IdeaPad 3 15IAU7",
            "source": "Amazon.com.br",
            "product_id": "product-only",
        }]}
        product_payload = {"product_results": {"title": "Notebook Lenovo IdeaPad 3 15IAU7", "stores": []}}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            search_candidates("Notebook Lenovo IdeaPad 3 15IAU7", "test-key", diagnostics=diagnostics)
        query = parse_qs(urlsplit(open_url.call_args_list[1].args[0].full_url).query)
        self.assertEqual(query["engine"], ["google_product"])
        self.assertEqual(query["product_id"], ["product-only"])
        self.assertEqual(query["offer_view"], ["true"])
        self.assertEqual(diagnostics["product_details_identifier"], "product_id")
        self.assertEqual(diagnostics["product_details_engine"], "google_product")


    def test_skips_variant_conflict_and_selects_best_matching_marketplace_result(self):
        shopping_payload = {"shopping_results": [
            {
                "title": "Bicicleta Elétrica Honeywhale B20 440W 35KM/H",
                "source": "Shopee",
                "product_id": "wrong-variant",
                "immersive_product_page_token": "wrong-token",
            },
            {
                "title": "Bicicleta Elétrica Honeywhale BW02 790W 45KM autonomia aro 20",
                "source": "Mercado Livre",
                "product_id": "right-product",
                "immersive_product_page_token": "right-token",
            },
        ]}
        product_payload = {"product_results": {"title": "Bicicleta Elétrica Honeywhale BW02 790W 45KM autonomia aro 20", "stores": []}}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            search_candidates("Bicicleta Elétrica Honeywhale BW02 790W 45KM autonomia aro 20", "test-key", diagnostics=diagnostics)
        query = parse_qs(urlsplit(open_url.call_args_list[1].args[0].full_url).query)
        self.assertEqual(open_url.call_count, 3)
        self.assertEqual(query["page_token"], ["right-token"])
        self.assertEqual(diagnostics["product_details_attempted_items"][0]["source"], "Mercado Livre")
        self.assertEqual(diagnostics["product_details_shopping_match_assessment"]["status"], "strong_candidate")

    def test_allows_related_category_lookup_even_when_model_conflicts(self):
        shopping_payload = {"shopping_results": [{
            "title": "Bicicleta Elétrica Honeywhale B20 440W 35KM/H",
            "source": "Shopee",
            "product_id": "wrong-product",
            "immersive_product_page_token": "wrong-token",
        }]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(shopping_payload).encode()
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", return_value=response) as open_url:
            results = search_candidates("Bicicleta Elétrica Honeywhale BW02 790W 45KM autonomia aro 20", "test-key", diagnostics=diagnostics)
        self.assertEqual(open_url.call_count, 2)
        self.assertEqual(results, [])
        self.assertEqual(diagnostics["product_details_queries"], 1)
        self.assertEqual(diagnostics["product_details_shopping_match_assessment"]["match_level"], "related")
        self.assertEqual(diagnostics["total_serpapi_queries"], 2)


    def test_accepts_commercial_alternative_with_different_brand_model_size_and_voltage(self):
        source_title = "Geladeira Consul CRM39AB Frost Free 340L 127V"
        shopping_payload = {"shopping_results": [{
            "title": "Refrigerador Electrolux Frost Free Duplex 431L 220V",
            "source": "Google Shopping",
            "immersive_product_page_token": "alternative-token",
        }]}
        product_payload = {"product_results": {
            "title": "Refrigerador Electrolux Frost Free Duplex 431L 220V",
            "stores": [{
                "name": "Shopee",
                "title": "Geladeira Electrolux Frost Free Duplex 431L 220V",
                "link": "https://shopee.com.br/product/123456/987654321",
                "price": "R$ 2.899,00",
                "details_and_offers": ["Em estoque on-line"],
            }],
        }}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses):
            results = search_candidates(source_title, "test-key", diagnostics=diagnostics)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Geladeira Electrolux Frost Free Duplex 431L 220V")
        self.assertEqual(results[0]["detected_price"], 2899.00)
        self.assertEqual(results[0]["marketplace_hint"], "shopee")
        self.assertEqual(results[0]["match_assessment"]["source_category"], "geladeira")
        self.assertEqual(results[0]["match_assessment"]["candidate_category"], "geladeira")


    def test_falls_through_duplicate_model_to_different_category_product(self):
        source_title = "Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050"
        shopping_payload = {"shopping_results": [
            {"title": "Notebook ASUS TUF Gaming A16 FA607NUQ", "source": "Amazon.com.br", "immersive_product_page_token": "same-model-1"},
            {"title": "Notebook ASUS TUF A16 FA607NUQ 16GB", "source": "Mercado Livre", "immersive_product_page_token": "same-model-2"},
            {"title": "Notebook Acer Nitro V ANV15 Core i5 RTX 4050", "source": "Shopee", "immersive_product_page_token": "alternative-model"},
        ]}
        empty_payload = {"product_results": {"title": "Notebook ASUS TUF Gaming A16 FA607NUQ", "stores": []}}
        alternative_payload = {"product_results": {
            "title": "Notebook Acer Nitro V ANV15 Core i5 RTX 4050",
            "stores": [{
                "name": "Shopee",
                "title": "Notebook Acer Nitro V ANV15 Core i5 RTX 4050 16GB RAM 512GB SSD",
                "link": "https://shopee.com.br/product/12345/987654321",
                "price": "R$ 3.999,00",
            }],
        }}
        responses = []
        for payload in (shopping_payload, empty_payload, alternative_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses) as open_url:
            results = search_candidates(source_title, "test-key", diagnostics=diagnostics)
        self.assertEqual(open_url.call_count, 3)
        self.assertEqual(len(results), 1)
        self.assertIn("Acer Nitro", results[0]["title"])
        self.assertEqual(results[0]["detected_price"], 3999.00)
        self.assertEqual(diagnostics["product_details_attempted_items"][1]["title"], "Notebook Acer Nitro V ANV15 Core i5 RTX 4050")
        self.assertGreaterEqual(diagnostics["shopping_results_skipped_before_detail"]["duplicate_product_model"], 1)


    def test_accepts_different_speaker_brand_and_model_as_commercial_alternative(self):
        source_title = "Caixa de Som OontZ Clip 12W Bluetooth IPX7"
        shopping_payload = {"shopping_results": [{
            "title": "JBL Go 4 Bluetooth Speaker portátil à prova d'água",
            "source": "Mercado Livre",
            "immersive_product_page_token": "speaker-alternative",
        }]}
        product_payload = {"product_results": {
            "title": "JBL Go 4 Bluetooth Speaker portátil",
            "stores": [{
                "name": "Mercado Livre",
                "title": "Caixa de Som JBL Go 4 Bluetooth portátil",
                "link": "https://produto.mercadolivre.com.br/MLB-9876543210-caixa-som-jbl-go-4",
                "price": "R$ 229,90",
            }],
        }}
        responses = []
        for payload in (shopping_payload, product_payload):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            responses.append(response)
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", side_effect=responses):
            results = search_candidates(source_title, "test-key", diagnostics=diagnostics)
        self.assertEqual(len(results), 1)
        self.assertIn("JBL Go 4", results[0]["title"])
        self.assertEqual(results[0]["detected_price"], 229.90)


    def test_skips_same_category_result_with_zero_product_relevance(self):
        shopping_payload = {"shopping_results": [{
            "title": "H Aa// Wzx/gamepad Joystick De 2,4 G Com Controle Sem 2026.",
            "source": "Mercado Livre",
            "immersive_product_page_token": "unrelated-gamepad-token",
        }]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(shopping_payload).encode()
        diagnostics = {}
        with patch("serpapi_marketplace_search.urllib.request.urlopen", return_value=response) as open_url:
            results = search_candidates(
                "Controle sem fio Sony DualSense para PS5 branco CFI-ZCT1W",
                "test-key", diagnostics=diagnostics,
            )
        self.assertEqual(open_url.call_count, 1)
        self.assertEqual(results, [])
        self.assertEqual(diagnostics["product_details_queries"], 0)
        self.assertEqual(
            diagnostics["shopping_results_skipped_before_detail"]["manual_review"],
            1,
        )

if __name__ == "__main__":
    unittest.main()
