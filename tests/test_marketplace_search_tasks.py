import unittest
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

    def test_empty_titles_are_ignored(self):
        self.assertEqual(build_tasks([{"title":" "},{}]),[])

if __name__=="__main__":
    unittest.main()
