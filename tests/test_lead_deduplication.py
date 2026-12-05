import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lead_deduplication import annotate_duplicate_candidates, compare_leads, find_duplicate_lead_candidates


class LeadDeduplicationTests(unittest.TestCase):
    def test_flags_same_product_across_sources_without_merging(self):
        leads = [
            {
                "lead_id": "a" * 64,
                "title": "Air Fryer Oven Britânia 11L 8 funções 1800W painel digital",
                "category": "casa",
                "source": "derrubou.com.br",
                "detected_price": 459.0,
            },
            {
                "lead_id": "b" * 64,
                "title": "Air Fryer Oven Britânia 11L 8 Funções 1800W Painel Digital BAF11A",
                "category": "cozinha",
                "source": "gatry.com",
                "detected_price": 329.0,
            },
        ]
        candidates = find_duplicate_lead_candidates(leads)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["left_price"], 459.0)
        self.assertEqual(candidates[0]["right_price"], 329.0)
        self.assertTrue(candidates[0]["review_required"])
        self.assertFalse(candidates[0]["auto_merge"])

    def test_does_not_match_conflicting_colors(self):
        left = {"title": "Geladeira HQ 290L branca HQ-290RDF", "category": "casa"}
        right = {"title": "Geladeira HQ 290L prata HQ-290RDF", "category": "casa"}
        self.assertIsNone(compare_leads(left, right))

    def test_does_not_match_different_model_codes(self):
        left = {"title": "Notebook ASUS Vivobook X1500 Ryzen 5", "category": "informatica"}
        right = {"title": "Notebook ASUS Vivobook X1600 Ryzen 5", "category": "informatica"}
        self.assertIsNone(compare_leads(left, right))

    def test_requires_same_recognized_brand_and_category_family(self):
        left = {"title": "Air Fryer Oven Britânia 11L 1800W", "category": "casa"}
        other_brand = {"title": "Air Fryer Oven Mondial 11L 1800W", "category": "casa"}
        other_category = {"title": "Notebook Britânia 11L 1800W", "category": "informatica"}
        self.assertIsNone(compare_leads(left, other_brand))
        self.assertIsNone(compare_leads(left, other_category))

    def test_empty_or_generic_titles_are_not_candidates(self):
        self.assertIsNone(compare_leads({"title": ""}, {"title": "Air Fryer Britânia"}))
        self.assertEqual(find_duplicate_lead_candidates([]), [])

    def test_annotations_are_persisted_both_ways_without_changing_review_status(self):
        leads = [
            {"lead_id": "a" * 64, "title": "Air Fryer Oven Britânia 11L 1800W", "review_status": "new"},
            {"lead_id": "b" * 64, "title": "Air Fryer Oven Britânia 11L 1800W BAF11A", "review_status": "reviewed"},
        ]
        candidates = find_duplicate_lead_candidates(leads)
        annotate_duplicate_candidates(leads, candidates)
        self.assertTrue(leads[0]["product"]["duplicate_review_required"])
        self.assertEqual(leads[0]["product"]["possible_duplicate_leads"][0]["lead_id"], "b" * 64)
        self.assertEqual(leads[1]["product"]["possible_duplicate_leads"][0]["lead_id"], "a" * 64)
        self.assertEqual(leads[0]["review_status"], "new")
        self.assertEqual(leads[1]["review_status"], "reviewed")


if __name__ == "__main__":
    unittest.main()
