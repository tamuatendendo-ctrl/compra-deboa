import unittest
from scripts.product_identity import identify_product, compare_products, find_product_candidates


class ProductIdentityTests(unittest.TestCase):
    def test_marketplace_id_is_strong_identity(self):
        a = identify_product("Samsung Galaxy S24 256GB", "amazon", "B0ABC12345")
        b = identify_product("Galaxy S24 Samsung 256 GB", "amazon", "B0ABC12345")
        self.assertTrue(compare_products(a, b)["merge_allowed"])

    def test_different_marketplace_ids_are_never_merged_by_title(self):
        a = identify_product("Samsung Galaxy S24 256GB", "amazon", "B0ABC12345")
        b = identify_product("Samsung Galaxy S24 256GB", "mercado-livre", "MLB1234567890")
        self.assertFalse(compare_products(a, b)["same_product"])
        self.assertFalse(compare_products(a, b)["merge_allowed"])

    def test_same_model_across_marketplaces_is_a_review_candidate_only(self):
        a = identify_product("Samsung Galaxy S24 Ultra 256GB", "amazon", "B0ABC12345")
        b = identify_product("Samsung Galaxy S24 Ultra 256GB", "mercado-livre", "MLB1234567890")
        comparison = compare_products(a, b)
        self.assertFalse(comparison["same_product"])
        self.assertTrue(comparison["candidate_match"])
        self.assertTrue(comparison["review_required"])
        self.assertFalse(comparison["merge_allowed"])

    def test_title_model_identity_is_review_only(self):
        a = identify_product("Notebook Lenovo IdeaPad 3 15ITL6 8GB")
        b = identify_product("Lenovo IdeaPad 3 15ITL6 8GB")
        comparison = compare_products(a, b)
        self.assertTrue(comparison["same_product"])
        self.assertFalse(comparison["merge_allowed"])
        self.assertEqual(comparison["confidence"], "medium")

    def test_variant_differences_are_preserved(self):
        a = identify_product("Samsung Galaxy S24 Ultra 256GB")
        b = identify_product("Samsung Galaxy S24 Plus 256GB")
        self.assertNotEqual(a["identity_key"], b["identity_key"])

    def test_candidate_generator_returns_review_pairs_without_merging(self):
        a = identify_product("Samsung Galaxy S24 Ultra 256GB", "amazon", "B0ABC12345")
        a.update({"marketplace":"amazon","external_id":"B0ABC12345","title":"Samsung Galaxy S24 Ultra 256GB"})
        b = identify_product("Samsung Galaxy S24 Ultra 256GB", "mercado-livre", "MLB1234567890")
        b.update({"marketplace":"mercado-livre","external_id":"MLB1234567890","title":"Samsung Galaxy S24 Ultra 256GB"})
        candidates = find_product_candidates([a,b])
        self.assertEqual(len(candidates), 1)
        self.assertTrue(candidates[0]["review_required"])
        self.assertFalse(candidates[0]["merge_allowed"])

    def test_color_and_compact_processor_models_are_preserved(self):
        black = identify_product("Apple iPhone 15 128GB Preto")
        blue = identify_product("Apple iPhone 15 128GB Azul")
        self.assertNotEqual(black["identity_key"], blue["identity_key"])
        intel = identify_product("Notebook Dell Intel Core i5 16GB")
        self.assertIn("i5", intel["model_tokens"])

    def test_ipx_water_resistance_rating_is_not_a_model(self):
        result = identify_product("Caixa de Som Oontz Clip 12W Bluetooth 5.0 IPX7 Preta")
        self.assertNotIn("ipx7", result["model_tokens"])


    def test_liter_capacity_is_not_misclassified_as_model_and_variant_is_review_candidate(self):
        a = identify_product("Geladeira Electrolux Side by Side IS4S 435L", "shopee", "123456")
        a.update({"marketplace": "shopee", "external_id": "123456", "title": "Geladeira Electrolux Side by Side IS4S 435L"})
        b = identify_product("Geladeira Electrolux Side by Side IS4S 440L", "amazon", "B0ABCDE123")
        b.update({"marketplace": "amazon", "external_id": "B0ABCDE123", "title": "Geladeira Electrolux Side by Side IS4S 440L"})
        self.assertIn("is4s", a["model_tokens"])
        self.assertNotIn("435l", a["model_tokens"])
        self.assertIn("435l", a["capacity_tokens"])
        self.assertIn("440l", b["capacity_tokens"])
        comparison = compare_products(a, b)
        self.assertFalse(comparison["same_product"])
        self.assertTrue(comparison["candidate_match"])
        self.assertTrue(comparison["review_required"])
        self.assertFalse(comparison["merge_allowed"])
        candidates = find_product_candidates([a, b])
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["left"]["capacity_tokens"], ["435l"])
        self.assertEqual(candidates[0]["right"]["capacity_tokens"], ["440l"])

    def test_insufficient_title_does_not_create_identity(self):
        result = identify_product("Fone bluetooth sem fio")
        self.assertIsNone(result["identity_key"])
        self.assertFalse(result["auto_merge_safe"])


if __name__ == "__main__":
    unittest.main()
