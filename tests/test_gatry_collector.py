import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gatry_collector import collect_gatry

class GatryCollectorTests(unittest.TestCase):
    def test_extracts_public_promotion_without_following_marketplace_link(self):
        html = b"""<html><body><article class='promotion'><a href='/promocoes/abc/produto-x'>Notebook Lenovo IdeaPad 3</a><span>R$ 2.499,90</span><span>Amazon</span></article></body></html>"""
        with patch("gatry_collector.robots_allowed", return_value=True), patch("gatry_collector.safe_fetch", return_value=(html, "https://gatry.com/promocoes")):
            leads, errors = collect_gatry()
        self.assertEqual(errors, [])
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["source"], "gatry.com")
        self.assertEqual(leads[0]["detected_price"], 2499.90)
        self.assertEqual(leads[0]["marketplace_hint"], "amazon")
        self.assertEqual(leads[0]["status"], "lead_only")
        self.assertIn("/promocoes/abc/produto-x", leads[0]["url"])

    def test_skips_editorial_article_even_when_it_mentions_a_product_and_price(self):
        html = b"""<article><a href='/promocoes/abc/guia-geladeira'>Black Friday: cinco pontos para conferir antes de comprar geladeira</a><span>R$ 2.499,90</span><span>Amazon</span></article>"""
        with patch("gatry_collector.robots_allowed", return_value=True), patch("gatry_collector.safe_fetch", return_value=(html, "https://gatry.com/promocoes")):
            leads, errors = collect_gatry()
        self.assertEqual(errors, [])
        self.assertEqual(leads, [])

    def test_rejects_coupon_code_as_product_opportunity(self):
        html = b"""<article><a href='/promocoes/abc/cupom-mercado-livre'>Cupom Mercado Livre CUPOM5000TVSSG: R$ 5000 OFF em itens selecionados</a><span>Use o código no carrinho</span></article>"""
        with patch("gatry_collector.robots_allowed", return_value=True), patch("gatry_collector.safe_fetch", return_value=(html, "https://gatry.com/promocoes")):
            leads, errors = collect_gatry()
        self.assertEqual(errors, [])
        self.assertEqual(leads, [])

    def test_fails_closed_when_robots_is_unavailable_or_disallows(self):
        with patch("gatry_collector.robots_allowed", return_value=False):
            leads, errors = collect_gatry()
        self.assertEqual(leads, [])
        self.assertTrue(errors)

    def test_skips_entries_without_detectable_price(self):
        html = b"""<a href='/promocoes/abc/produto-x'>Notebook Lenovo IdeaPad 3</a>"""
        with patch("gatry_collector.robots_allowed", return_value=True), patch("gatry_collector.safe_fetch", return_value=(html, "https://gatry.com/promocoes")):
            leads, errors = collect_gatry()
        self.assertEqual(leads, [])
        self.assertEqual(errors, [])

    def test_skips_generic_product_cards_without_brand_or_model(self):
        html = b"""<article><a href='/promocoes/abc/notebook-gamer'>Notebook gamer com desconto</a><span>R$ 2.499,90</span><span>Amazon</span></article>"""
        with patch("gatry_collector.robots_allowed", return_value=True), patch("gatry_collector.safe_fetch", return_value=(html, "https://gatry.com/promocoes")):
            leads, errors = collect_gatry()
        self.assertEqual(leads, [])
        self.assertEqual(errors, [])

    def test_parses_single_quoted_and_reordered_anchor_attributes(self):
        html = b"""<article><a data-id='one' href='/promocoes/a/item-a'>Notebook Lenovo IdeaPad 3</a><span>R$ 2.499,90</span><span>Amazon</span></article><article><a class='deal' href='/promocoes/b/item-b' data-id='two'>Fone JBL Tune 520BT</a><span>R$ 89,90</span><span>Shopee</span></article>"""
        with patch("gatry_collector.robots_allowed", return_value=True), patch("gatry_collector.safe_fetch", return_value=(html, "https://gatry.com/promocoes")):
            leads, errors = collect_gatry()
        self.assertEqual(errors, [])
        self.assertEqual(len(leads), 2)
        self.assertEqual([item["detected_price"] for item in leads], [2499.90, 89.90])
        self.assertEqual([item["marketplace_hint"] for item in leads], ["amazon", "shopee"])

    def test_price_and_marketplace_are_scoped_to_each_card(self):
        html = b"""<article><a href='/promocoes/a/item-a'>Notebook Lenovo IdeaPad 3</a><span>R$ 2.499,90</span><span>Amazon</span></article><article><a href='/promocoes/b/item-b'>Fone JBL Tune 520BT</a><span>R$ 89,90</span><span>Shopee</span></article>"""
        with patch("gatry_collector.robots_allowed", return_value=True), patch("gatry_collector.safe_fetch", return_value=(html, "https://gatry.com/promocoes")):
            leads, errors = collect_gatry()
        self.assertEqual(errors, [])
        self.assertEqual(len(leads), 2)
        self.assertEqual([x["detected_price"] for x in leads], [2499.90, 89.90])
        self.assertEqual([x["marketplace_hint"] for x in leads], ["amazon", "shopee"])

if __name__ == "__main__":
    unittest.main()
