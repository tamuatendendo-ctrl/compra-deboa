import unittest
from unittest.mock import MagicMock, patch
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from discover_offers import integrate_marketplace_observations
from discovery_engine import DEFAULT_FEEDS, DEFAULT_QUERIES, EXCLUDED_SOURCE_DOMAINS, EXCLUDED_SOURCE_TERMS, _ROBOTS_CACHE, canonical_url, classify_category, discover, extract_jsonld_products, fetch_feed_data, feed_entries, marketplace_identity, parse_brl_price, parse_google_batch_response, product_observation, resolve_google_news_url, robots_allowed, resolve_public_ip, score_lead, search_feed_url, is_product_promotion_candidate, feed_marketplace_hint

class DiscoveryTests(unittest.TestCase):
    def test_feed_entries_recovers_valid_items_when_rss_root_is_malformed(self):
        xml = """<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item><title>Oferta A</title><link>https://example.com/a</link><description>Produto A</description></item>
          <item><title>Oferta B</title><link>https://example.com/b</link></item>
        </channe>
        """
        entries = feed_entries(xml)
        self.assertEqual([item["title"] for item in entries], ["Oferta A", "Oferta B"])
        self.assertEqual([item["url"] for item in entries], ["https://example.com/a", "https://example.com/b"])

    def test_brl_prices(self):
        self.assertEqual(parse_brl_price("R$ 1.299,90"), 1299.90)
        self.assertEqual(parse_brl_price("Oferta 89,90"), 89.90)
        self.assertEqual(parse_brl_price("89.90"), 89.90)
        self.assertEqual(parse_brl_price("1.299"), 1299.0)
        self.assertEqual(parse_brl_price("de R$ 1.299,90 por R$ 899,90"), 899.90)
        self.assertIsNone(parse_brl_price("R$ 274,55 R$ 799,90 no Pix > Ou R$ 289,00"))
        self.assertEqual(parse_brl_price("Notebook ASUS TUF A16 Ryzen 7 RTX 4050 16 GB 512 GB SSD 144 Hz por R$ 7.506,28"), 7506.28)
        self.assertEqual(parse_brl_price("Notebook RTX 3050 16GB 512GB SSD 144 Hz"), None)
        self.assertIsNone(parse_brl_price("Samsung Galaxy Z Fold6 512GB 12GB RAM Tela 7.60 Azul"))
        self.assertIsNone(parse_brl_price("sem preço"))
        self.assertEqual(parse_brl_price("R$ 269,90 em 6x R$ 44,98"), 269.90)
        self.assertEqual(parse_brl_price("R$ 229,99 ou em até 12x de R$ 28,55"), 229.99)
        self.assertIsNone(parse_brl_price("Em até 12x de R$ 28,55 com juros"))
        self.assertIsNone(parse_brl_price("Compre R$ 200,00 na loja e ganhe até R$ 40,00 de desconto no frete"))
        self.assertIsNone(parse_brl_price("Compre R$ 200,00 na loja e ganhe até R$ 40,00 de desconto no frete"))
        self.assertIsNone(parse_brl_price("6x R$ 44,98"))
    def test_tavily_query_uses_clean_product_identity(self):
        from scripts.tavily_marketplace_search import build_query
        query = build_query("Panela Philco PPAE01 220V por R$ 85,40 no Pix")
        self.assertEqual(query, "Panela Philco PPAE01 220V")
        self.assertNotIn("R$", query)
        self.assertNotIn("Pix", query)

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


    def test_rejects_editorial_roundups_and_buying_guides(self):
        rejected = [
            'Black Friday: cinco pontos para conferir antes de comprar geladeira',
            'A partir de R$ 21: confira 7 ofertas relâmpago do Mercado Livre',
            'Melhores cartões para aproveitar a Black Friday',
            'Guia de compra: como escolher ar-condicionado',
        ]
        for title in rejected:
            with self.subTest(title=title):
                self.assertFalse(is_product_promotion_candidate(title, 'Confira dicas e ofertas'))

    def test_accepts_specific_product_promotion(self):
        self.assertTrue(is_product_promotion_candidate('Notebook Acer Nitro com RTX 5070 por R$ 5.070 em promoção'))

    def test_derrubou_rss_is_explicit_and_maps_marketplace(self):
        feed = "https://derrubou.com.br/feed/loja/mercado-livre.xml"
        self.assertIn(feed, DEFAULT_FEEDS)
        self.assertEqual(feed_marketplace_hint(feed), "mercado-livre")
        self.assertIsNone(feed_marketplace_hint("https://derrubou.com.br/feed/loja/unknown.xml"))

    def test_dedicated_deal_feed_supplies_signal_but_not_product_identity(self):
        title = "Kit com 2 camisetas básicas Hering por R$ 54,99"
        self.assertFalse(is_product_promotion_candidate(title))
        self.assertTrue(is_product_promotion_candidate(title, source_is_deal_feed=True))
        self.assertFalse(is_product_promotion_candidate(
            "Air fryer grande por R$ 299", source_is_deal_feed=True
        ))

    def test_derrubou_lead_gets_deal_source_priority(self):
        result = score_lead("Kit com 2 camisetas básicas Hering por R$ 54,99", "Derrubou", 54.99)
        self.assertEqual(result["score"], 75)
        self.assertIn("fonte_direta_de_ofertas", result["signals"])

    def test_rejects_generic_product_titles_without_recognizable_brand_or_model(self):
        rejected = [
            "Oferta notebook gamer com desconto por R$ 2.999",
            "Promoção air fryer grande por R$ 299",
            "Oferta ar-condicionado inverter 12 mil BTUs por R$ 1.800",
            "Cupom cafeteira moderna por R$ 199",
        ]
        for title in rejected:
            with self.subTest(title=title):
                self.assertFalse(is_product_promotion_candidate(title))

    def test_accepts_recognized_brands_and_model_families(self):
        accepted = [
            "Cupom air fryer Mondial Family 5L por R$ 299",
            "Oferta placa de vídeo RTX 5070 por R$ 5.000",
            "Promoção notebook Lenovo IdeaPad 3 por R$ 2.500",
            "Oferta fone JBL Tune 520BT por R$ 199",
        ]
        for title in accepted:
            with self.subTest(title=title):
                self.assertTrue(is_product_promotion_candidate(title))
    def test_ranks_promotional_product_leads(self):
        result = score_lead("Promoção notebook gamer por R$ 2.999,90", "Pelando", 2999.90)
        self.assertGreaterEqual(result["score"], 65)
        self.assertEqual(result["category"], "informatica")
        self.assertIn("termo_promocional", result["signals"])
        self.assertIn("preco_identificado_no_titulo", result["signals"])

    def test_editorial_results_receive_penalty(self):
        result = score_lead("Review e análise do novo notebook")
        self.assertIn("conteudo_editorial", result["signals"])
        self.assertLess(result["score"], 20)

    def test_direct_deal_source_and_specific_identity_raise_manual_priority(self):
        result = score_lead("Liquidificador Philips Walita RI2110", "gatry.com", 59.90)
        self.assertEqual(result["score"], 75)
        self.assertIn("identidade_produto_especifica", result["signals"])
        self.assertIn("fonte_direta_de_ofertas", result["signals"])

    def test_canonical_url_removes_tracking_parameters(self):
        self.assertEqual(
            canonical_url("https://loja.example/produto?utm_source=feed&id=123&gclid=abc"),
            canonical_url("https://loja.example/produto?id=123"),
        )

    def test_extracts_product_rating_only_with_explicit_in_stock_offer(self):
        product = {
            "@type": "Product", "name": "Notebook", "sku": "B0ABC12345",
            "url": "https://www.amazon.com.br/dp/B0ABC12345",
            "aggregateRating": {"@type": "AggregateRating", "ratingValue": "4.7"},
            "offers": {
                "@type": "Offer", "price": "2999.90", "priceCurrency": "BRL",
                "availability": "https://schema.org/InStock",
            },
        }
        obs = product_observation(product, "https://publisher.example/deal", "test")
        self.assertEqual(obs["product_rating"], 4.7)
        self.assertEqual(obs["category"], "informatica")

    def test_rejects_price_without_explicit_offer_evidence(self):
        cases = [
            {"@type": "Product", "name": "Notebook", "sku": "B0ABC12345",
             "url": "https://www.amazon.com.br/dp/B0ABC12345", "price": "2999.90"},
            {"@type": "Product", "name": "Notebook", "sku": "B0ABC12345",
             "url": "https://www.amazon.com.br/dp/B0ABC12345",
             "offers": {"price": "2999.90", "priceCurrency": "BRL"}},
            {"@type": "Product", "name": "Notebook", "sku": "B0ABC12345",
             "url": "https://www.amazon.com.br/dp/B0ABC12345",
             "offers": {"price": "2999.90", "availability": "https://schema.org/InStock"}},
            {"@type": "Product", "name": "Notebook", "sku": "B0ABC12345",
             "url": "https://www.amazon.com.br/dp/B0ABC12345",
             "offers": {"price": "2999.90", "priceCurrency": "BRL",
                        "availability": "https://schema.org/OutOfStock"}},
        ]
        for product in cases:
            with self.subTest(product=product):
                self.assertIsNone(product_observation(
                    product, "https://publisher.example/deal", "test"
                ))

    def test_selects_in_stock_offer_when_multiple_offers_exist(self):
        product = {
            "@type": "Product", "name": "Mouse Gamer", "sku": "B0ABC12345",
            "url": "https://www.amazon.com.br/dp/B0ABC12345",
            "offers": [
                {"price": "79.90", "priceCurrency": "BRL",
                 "availability": "https://schema.org/OutOfStock"},
                {"price": "89.90", "priceCurrency": "BRL",
                 "availability": "https://schema.org/InStock"},
            ],
        }
        obs = product_observation(product, "https://publisher.example/deal", "test")
        self.assertEqual(obs["price"], 89.90)
        self.assertEqual(obs["availability"], "in_stock")

    def test_discovery_distributes_entries_across_feeds_and_caps_decoding(self):
        feed_one = """<rss><channel><item><title>Oferta notebook Lenovo IdeaPad 3 gamer R$ 2.000</title><link>https://news.google.com/rss/articles/one</link><source>Publisher One</source></item><item><title>Oferta notebook Acer Nitro gamer R$ 1.900</title><link>https://news.google.com/rss/articles/one-b</link></item></channel></rss>""".encode("utf-8")
        feed_two = """<rss><channel><item><title>Promoção celular Samsung R$ 1.500</title><link>https://news.google.com/rss/articles/two</link><source>Publisher Two</source></item></channel></rss>""".encode("utf-8")
        with patch("discovery_engine.DEFAULT_FEEDS", []):
            with patch("discovery_engine.safe_fetch", side_effect=[(feed_one, "https://news.google.com/rss/search?q=one"), (feed_two, "https://news.google.com/rss/search?q=two")]):
                with patch("discovery_engine.resolve_google_news_url", return_value="https://publisher.example/deal") as resolver:
                    result = discover(
                        queries=["one", "two"], allowed_domains=set(),
                        max_entries=2, max_google_resolutions=1,
                    )
        self.assertEqual(result.feeds_read, 2)
        self.assertEqual(result.entries_seen, 2)
        self.assertEqual(result.google_resolutions_attempted, 1)
        self.assertEqual(result.google_resolutions_succeeded, 1)
        self.assertEqual(resolver.call_count, 1)
        self.assertEqual({lead["status"] for lead in result.leads}, {"lead_only", "google_news_link_unresolved"})

    def test_google_news_resolution_rotates_between_runs(self):
        feeds = [
            (f'<rss><channel><item><title>Oferta notebook Lenovo IdeaPad 3 R$ 2.000</title><link>https://news.google.com/rss/articles/{key}</link></item></channel></rss>').encode("utf-8")
            for key in ("article-a", "article-b", "article-c")
        ]
        def resolved_url(url, timeout):
            return "https://publisher.example/" + url.rsplit("/", 1)[-1]
        selected = []
        for seed in (0, 1):
            with patch("discovery_engine.DEFAULT_FEEDS", []):
                with patch("discovery_engine.safe_fetch", side_effect=[(feed, "https://news.google.com/rss/search") for feed in feeds]):
                    with patch("discovery_engine.resolve_google_news_url", side_effect=resolved_url) as resolver:
                        discover(queries=["one", "two", "three"], allowed_domains=set(),
                                 max_entries=3, max_google_resolutions=1, rotation_seed=seed)
                    selected.append(resolver.call_args.args[0])
        self.assertIn("article-a", selected[0])
        self.assertIn("article-b", selected[1])

    def test_rss_descriptions_are_sanitized_and_used_for_price_detection(self):
        xml = """<rss><channel><item><title>Oferta Notebook</title><link>https://news.google.com/rss/articles/example</link><description>&lt;p&gt;Por apenas R$ 2.999,90 com frete grátis&lt;/p&gt;</description><source>Pelando</source></item></channel></rss>""".encode("utf-8")
        entry = feed_entries(xml)[0]
        self.assertEqual(entry["description"], "Por apenas R$ 2.999,90 com frete grátis")
        self.assertEqual(parse_brl_price(entry["description"]), 2999.90)

    def test_default_rss_source_and_promobit_exclusion(self):
        self.assertIn("https://derrubou.com.br/feed/loja/mercado-livre.xml", DEFAULT_FEEDS)
        self.assertIn("promobit", EXCLUDED_SOURCE_TERMS)
        self.assertIn("promobit.com.br", EXCLUDED_SOURCE_DOMAINS)

    def test_resolved_promobit_publisher_is_excluded(self):
        feed = """<rss><channel><item><title>Oferta notebook Lenovo IdeaPad 3 R$ 2.000</title><link>https://news.google.com/rss/articles/promobit</link><source>Publisher</source></item></channel></rss>""".encode("utf-8")
        with patch("discovery_engine.DEFAULT_FEEDS", []):
            with patch("discovery_engine.safe_fetch", return_value=(feed,"https://news.google.com/rss/search")):
                with patch("discovery_engine.resolve_google_news_url", return_value="https://www.promobit.com.br/oferta/example"):
                    result = discover(queries=["one"],allowed_domains={"promobit.com.br"},max_entries=1,max_google_resolutions=1)
        self.assertEqual(result.leads, [])
        self.assertEqual(result.pages_skipped,1)

    def test_google_batch_response_extracts_https_publisher_url(self):
        payload = ')]}' + '\\n' + '[["wrb.fr","Fbv4je","[\\\"garturlres\\\",\\\"https://publisher.example/deal\\\",1]",null,null,null,"generic"]]'
        self.assertEqual(parse_google_batch_response(payload), "https://publisher.example/deal")

    def test_google_batch_response_rejects_non_https_publisher_url(self):
        payload = ')]}' + '\\n' + '[["wrb.fr","Fbv4je","[\\\"garturlres\\\",\\\"http://publisher.example/deal\\\",1]",null,null,null,"generic"]]'
        self.assertIsNone(parse_google_batch_response(payload))

    def test_google_news_resolver_uses_signature_and_rpc_without_fetching_publisher(self):
        page = b'<html data-n-a-sg="signed" data-n-a-ts="12345"></html>'
        response = MagicMock()
        response.__enter__.return_value.read.return_value = (
            b')]}\\' + b'\\n' +
            b'[["wrb.fr","Fbv4je","[\\\"garturlres\\\",\\\"https://publisher.example/deal\\\",1]",null,null,null,"generic"]]'
        )
        opener = MagicMock()
        opener.open.return_value = response
        with patch("discovery_engine.safe_fetch", return_value=(page, "https://news.google.com/rss/articles/id")):
            with patch("discovery_engine.urllib.request.build_opener", return_value=opener):
                result = resolve_google_news_url("https://news.google.com/rss/articles/id")
        self.assertEqual(result, "https://publisher.example/deal")
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://news.google.com/_/DotsSplashUi/data/batchexecute")
        self.assertEqual(request.get_method(), "POST")

    def test_dns_resolution_rejects_private_or_mixed_addresses(self):
        public_record = (2, 1, 6, "", ("8.8.8.8", 443))
        private_record = (2, 1, 6, "", ("127.0.0.1", 443))
        with patch("discovery_engine.socket.getaddrinfo", return_value=[public_record]):
            self.assertEqual(resolve_public_ip("store.example"), "8.8.8.8")
        with patch("discovery_engine.socket.getaddrinfo", return_value=[public_record, private_record]):
            with self.assertRaises(Exception):
                resolve_public_ip("store.example")

    def test_feed_fetch_retries_rate_limit_once_and_respects_retry_after(self):
        error = __import__("urllib.error").error.HTTPError(
            "https://news.google.com/rss/search?q=test", 429, "Too Many Requests",
            {"Retry-After":"2"}, None,
        )
        with patch("discovery_engine.safe_fetch", side_effect=[error, (b"<rss/>", "https://news.google.com/rss/search?q=test")]):
            with patch("discovery_engine.time.sleep") as sleep:
                result = fetch_feed_data("https://news.google.com/rss/search?q=test", {"news.google.com"})
        self.assertEqual(result[0], b"<rss/>")
        sleep.assert_called_once_with(2.0)

    def test_search_queries_default_to_recent_seven_days_and_preserve_custom_window(self):
        recent = search_feed_url("notebook promoção")
        custom = search_feed_url("notebook promoção when:1d")
        self.assertIn("when%3A7d", recent)
        self.assertIn("when%3A1d", custom)
        self.assertNotIn("when%3A7d", custom)

    def test_smart_tv_is_classified_as_audio_video(self):
        from discovery_engine import classify_category
        self.assertEqual(classify_category("Smart TV 55 polegadas OLED"), "audio_video")

    def test_household_utility_products_are_classified(self):
        from discovery_engine import classify_category
        self.assertEqual(classify_category("Esponja de microfibra"), "casa")
        self.assertEqual(classify_category("Kit com 4 pilhas recarregáveis AA"), "casa")
        self.assertEqual(classify_category("Conjunto 4 xícaras de chá com pires"), "casa")


    def test_default_search_strategy_uses_only_auxiliary_deal_communities(self):
        self.assertEqual(DEFAULT_QUERIES, [])

    def test_discovery_accepts_only_physical_product_promotions(self):
        self.assertTrue(is_product_promotion_candidate("Oferta notebook Lenovo por R$ 2.999"))
        self.assertFalse(is_product_promotion_candidate("Cupom air fryer", "Por apenas R$ 299,90"))
        self.assertTrue(is_product_promotion_candidate("Cupom air fryer Mondial Family 5L", "Por apenas R$ 299,90"))
        self.assertFalse(is_product_promotion_candidate("Ar-condicionado inverter de 12 mil BTUs na Black Friday tem desconto"))
        self.assertFalse(is_product_promotion_candidate("Oferta notebook", "Por apenas R$ 2.999"))
        self.assertTrue(is_product_promotion_candidate("Ótimo desconto! Notebook Acer Nitro com RTX 5070 por R$ 5.070"))
        self.assertTrue(is_product_promotion_candidate("Oferta iPhone 15 128GB por R$ 3.999"))
        self.assertFalse(is_product_promotion_candidate("Notebook Lenovo", "Oferta por apenas R$ 2.999"))
        self.assertFalse(is_product_promotion_candidate("Notebook Lenovo", "Produto em promoção com desconto"))
        self.assertFalse(is_product_promotion_candidate("Oferta de notebook Lenovo", "Review e análise completa"))
        self.assertFalse(is_product_promotion_candidate("Notícia sobre novo carro elétrico"))
        self.assertFalse(is_product_promotion_candidate("Review de notebook gamer"))
        self.assertFalse(is_product_promotion_candidate("Promoção de ações da empresa"))
        self.assertFalse(is_product_promotion_candidate("Oferta carro elétrico com desconto"))
        self.assertFalse(is_product_promotion_candidate("Promoção de motocicleta"))
        self.assertFalse(is_product_promotion_candidate(
            "Cupom Mercado Livre CUPOM5000TVSSG: R$ 5000 OFF em itens selecionados",
            "Código de desconto para itens selecionados", source_is_deal_feed=True
        ))
        self.assertEqual(classify_category("Cupom Mercado Livre CUPOM5000TVSSG"), "outros")
        self.assertFalse(is_product_promotion_candidate("Oferta notebook", "Notícia sobre mercado financeiro e bitcoin"))

    def test_google_product_candidate_becomes_price_observation(self):
        leads = [{
            "lead_id": "a" * 64,
            "title": "Geladeira HQ 230L por R$ 1.709",
            "detected_price": 1899.90,
            "category": "casa",
            "product": {
                "marketplace": "shopee",
                "external_id": "987654321",
                "title": "Geladeira Consul 399L Frost Free",
                "product_url": "https://shopee.com.br/Geladeira-i.12345.987654321",
                "original_price": 2199.90,
                "availability": None,
            },
        }]
        class Result:
            observations = []
        result = Result()
        integrate_marketplace_observations(result, leads)
        self.assertEqual(len(result.observations), 1)
        obs = result.observations[0]
        self.assertEqual((obs["marketplace"], obs["external_id"]), ("shopee", "987654321"))
        self.assertEqual(obs["price"], 1899.90)
        self.assertEqual(obs["reference_price"], 2199.90)
        self.assertEqual(obs["availability"], "unknown")
        self.assertEqual(leads[0]["status"], "structured_product_found")
        self.assertEqual(leads[0]["product"]["identity_basis"], "marketplace_id")
        self.assertTrue(obs["observed_at"])

    def test_google_product_candidate_without_direct_product_identity_is_not_observation(self):
        leads = [{
            "title": "Geladeira HQ 230L",
            "detected_price": 1709.00,
            "product": {"marketplace": "shopee", "external_id": "987654321"},
        }]
        class Result:
            observations = []
        result = Result()
        integrate_marketplace_observations(result, leads)
        self.assertEqual(result.observations, [])
        self.assertNotEqual(leads[0].get("status"), "structured_product_found")

    def test_non_marketplace_is_not_ingested(self):
        self.assertIsNone(product_observation({"@type":"Product","name":"X","offers":{"price":"20"}}, "https://loja.example/p", "test"))
    def test_non_brl_is_not_ingested(self):
        p={"@type":"Product","name":"X","url":"https://amazon.com.br/dp/B0ABC12345","offers":{"price":"20","priceCurrency":"USD"}}
        self.assertIsNone(product_observation(p,"https://deals.example","test"))


    def test_expanded_product_categories(self):
        from discovery_engine import classify_category
        cases = {
            "Headset gamer sem fio": "audio_video",
            "Cabo USB-C 2 metros": "informatica",
            "Carregador rápido USB": "informatica",
            "Polo masculina": "moda",
            "Camisa oficial": "moda",
            "Maionese tradicional": "cozinha",
            "Café torrado e moído": "cozinha",
            "Lixadeira roto orbital": "ferramentas",
            "Protetor solar FPS 50": "beleza",
            "Quebra-cabeça 1000 peças": "brinquedos",
            "Action figure colecionável": "brinquedos",
            "Garrafa térmica 1 litro": "casa",
            "Squeeze esportivo": "casa",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(classify_category(title), expected)



    def test_long_tail_categories_from_live_discovery(self):
        from discovery_engine import classify_category
        cases = {
            "Buró, Cocô - O Jogo, 2-5 jogadores": "games",
            "Biblioteca Estoica - Box com 3 Livros": "livros",
            "Papel Recicle A4 Multiuso 75g": "papelaria",
            "Sérum Facial Nivea Luminous630": "beleza",
            "Babador de Silicone para Bebê": "infantil",
            "Blender Power Inox Oster": "casa",
            "Barbatanas de mão especiais de silicone": "esporte",
            "Coleção Bluey Universo das Cores": "brinquedos",
            "John Frieda Go Blonder Shampoo": "beleza",
            "Combo Caixa Térmica 32 L": "casa",
            "Pentel Lapiseira 0.7mm Azul": "papelaria",
            "Barbie Bateria Infantil Fabulosa": "brinquedos",
            "Coleção Minhas Primeiras 101 Palavras": "livros",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(classify_category(title), expected)



    def test_remaining_live_gatry_lead_categories(self):
        from discovery_engine import classify_category
        cases = {
            "Buró, Cocô - O Jogo, 2-5 jogadores": "games",
            "Coleção Aprenda com Diversão na Selva": "livros",
            "Papel Recicle A4 Multiuso 75g": "papelaria",
            "Sérum Facial Nivea Luminous630 Skin Glow": "beleza",
            "Barbatanas de mão especiais de silicone": "esporte",
            "John Frieda Go Blonder Lightening Shamp-245Ml": "beleza",
            "John Frieda Soro Regular 50ml": "beleza",
            "Coleção Minhas Primeiras 101 Palavras - Box com 3 Livrinhos": "livros",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(classify_category(title), expected)


if __name__ == "__main__": unittest.main()
