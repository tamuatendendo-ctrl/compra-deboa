import unittest
from urllib.parse import unquote_plus, urlsplit, parse_qs
from scripts.marketplace_search_tasks import build_tasks

class MarketplaceSearchTaskTests(unittest.TestCase):
    def test_creates_searches_for_only_the_three_monetization_marketplaces(self):
        tasks=build_tasks([{"lead_id":"a"*64,"title":"Notebook Lenovo IdeaPad promoção","source":"gatry.com"}])
        self.assertEqual(len(tasks),1)
        self.assertEqual(set(tasks[0]["marketplace_matches"]),{"amazon","shopee","mercado-livre"})
        self.assertTrue(all(item["search_url"].startswith("https://") for item in tasks[0]["marketplace_matches"].values()))
        self.assertTrue(all(item["affiliate_url"] is None and item["affiliate_link_status"]=="not_created" for item in tasks[0]["marketplace_matches"].values()))

    def test_preserves_marketplace_hint_as_unconfirmed_preference(self):
        tasks=build_tasks([{
            "lead_id":"b"*64,
            "title":"Notebook Lenovo IdeaPad 3",
            "marketplace_hint":"amazon",
        }])
        self.assertEqual(tasks[0]["marketplace_hint"],"amazon")
        self.assertEqual(tasks[0]["preferred_marketplace"],"amazon")
        self.assertFalse(tasks[0]["marketplace_matches"]["amazon"]["matched"])

    def test_search_query_removes_promotion_price_but_preserves_model_and_variant(self):
        tasks=build_tasks([{
            "title":"Panela de Arroz Elétrica Philco 5 Xícaras 1,6L PPAE01 220V por R$ 85,40 no Pix"
        }])
        for marketplace in ("amazon", "shopee", "mercado-livre"):
            url=tasks[0]["marketplace_matches"][marketplace]["search_url"]
            if marketplace == "amazon":
                query=parse_qs(urlsplit(url).query)["k"][0]
            elif marketplace == "shopee":
                query=parse_qs(urlsplit(url).query)["keyword"][0]
            else:
                query=unquote_plus(urlsplit(url).path.rsplit("/",1)[-1])
            self.assertEqual(query, "Panela de Arroz Elétrica Philco 5 Xícaras 1,6L PPAE01 220V")
            self.assertNotIn("85,40", query)
            self.assertNotIn("Pix", query)

    def test_skips_tavily_candidate_with_variant_conflict(self):
        leads=[{
            "lead_id":"c"*64,
            "title":"Liquidificador Philips Walita RI2110 vermelho 220V",
            "source":"tavily-search",
            "product":{"title":"Liquidificador Philips Walita RI2110 vermelho 220V",
                      "match_assessment":{"status":"variant_conflict","score":40}},
            "match_assessment":{"status":"variant_conflict","score":40},
        }]
        self.assertEqual(build_tasks(leads),[])

    def test_keeps_tavily_candidate_for_meaningful_manual_review(self):
        leads=[{
            "lead_id":"d"*64,
            "title":"Notebook ASUS TUF A16",
            "source":"tavily-search",
            "product":{"title":"Notebook ASUS TUF A16",
                      "match_assessment":{"status":"manual_review","score":45}},
            "match_assessment":{"status":"manual_review","score":45},
        }]
        self.assertEqual(len(build_tasks(leads)),1)

    def test_removes_marketplace_suffix_from_cross_marketplace_search_query(self):
        lead={
            "lead_id":"e"*64,
            "title":"Panela de Arroz Elétrica Philco PPAE01 127V | Amazon.com.br",
            "source":"tavily-search",
            "product":{"title":"Panela de Arroz Elétrica Philco PPAE01 127V | Amazon.com.br",
                      "match_assessment":{"status":"strong_candidate","score":100}},
            "match_assessment":{"status":"strong_candidate","score":100},
        }
        task=build_tasks([lead])[0]
        for item in task["marketplace_matches"].values():
            query=item["search_url"]
            self.assertNotIn("Amazon.com.br", query)
            self.assertNotIn("amazon.com.br", query.lower().replace("www.amazon.com.br/s?k=", ""))

    def test_empty_titles_are_ignored(self):
        self.assertEqual(build_tasks([{"title":" "},{}]),[])

if __name__=="__main__":
    unittest.main()
