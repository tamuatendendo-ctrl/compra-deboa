import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from marketplace_candidate_match import assess_marketplace_candidate


class MarketplaceCandidateMatchTests(unittest.TestCase):
    def test_promotional_price_does_not_reduce_product_identity_score(self):
        result = assess_marketplace_candidate(
            "Tênis Smash V2 Puma por R$ 229,99",
            "Tênis Puma Smash v2 | Amazon.com.br",
        )
        self.assertEqual(result["status"], "strong_candidate")
        self.assertEqual(result["score"], 100)
        self.assertNotIn("229", result["missing_tokens"])

    def test_numeric_prefix_model_code_ending_in_letters_is_shared(self):
        result = assess_marketplace_candidate(
            "Geladeira HQ defrost 290 litros branca HQ-290RDF",
            "Geladeira HQ 290RDF branca 290 litros",
        )
        self.assertIn("290rdf", result["source_model_codes"])
        self.assertIn("290rdf", result["candidate_model_codes"])
        self.assertEqual(result["status"], "strong_candidate")

    def test_same_model_and_variant_is_strong_candidate_not_confirmed(self):
        result = assess_marketplace_candidate(
            "Panela de Arroz Philco PPAE01 1,6L 220V",
            "Panela Elétrica Philco PPAE01 1,6L 220V",
        )
        self.assertEqual(result["status"], "strong_candidate")
        self.assertFalse(result["is_confirmed_match"])

    def test_voltage_conflict_blocks_strong_match(self):
        result = assess_marketplace_candidate(
            "Panela de Arroz Philco PPAE01 1,6L 220V",
            "Panela Elétrica Philco PPAE01 1,6L 110V",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertEqual(result["variant_conflicts"][0]["spec"], "voltage")

    def test_capacity_conflict_blocks_strong_match(self):
        result = assess_marketplace_candidate(
            "Panela de Arroz Philco PPAE01 1,6L",
            "Panela Elétrica Philco PPAE01 5L",
        )
        self.assertEqual(result["status"], "variant_conflict")

    def test_notebook_ram_conflict_is_detected_when_storage_also_matches(self):
        result = assess_marketplace_candidate(
            "Notebook ASUS Vivobook 15 Ryzen 7 5825U 16GB 512GB SSD",
            "Notebook ASUS Vivobook 15 Ryzen 7 5825U 8GB 512GB SSD",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertEqual(result["variant_conflicts"][0]["spec"], "gb")

    def test_explicit_ram_conflict_is_detected_even_when_storage_is_omitted(self):
        result = assess_marketplace_candidate(
            "Notebook ASUS Vivobook 15 Ryzen 7 5825U 16GB RAM 512GB SSD",
            "Notebook ASUS Vivobook 15 Ryzen 7 5825U 8GB RAM",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertTrue(any(x["spec"] == "ram" for x in result["variant_conflicts"]))

    def test_truncated_specs_do_not_create_false_conflict(self):
        result = assess_marketplace_candidate(
            "Notebook ASUS Vivobook 15 Ryzen 7 5825U 16GB 512GB SSD",
            "Notebook ASUS Vivobook 15 Ryzen 7 5825U 8GB ...",
        )
        self.assertNotEqual(result["status"], "variant_conflict")

    def test_brand_conflict_rejects_similar_specs_from_another_brand(self):
        result = assess_marketplace_candidate(
            "Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050 16GB 512GB SSD 144Hz",
            "Notebook HP Victus Ryzen 5 8645HS RTX 4050 16GB 512GB SSD 144Hz",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertTrue(any(x["spec"] == "brand" for x in result["variant_conflicts"]))

    def test_different_explicit_product_model_code_is_rejected(self):
        result = assess_marketplace_candidate(
            "Notebook ASUS Vivobook 15 BQ451 Intel Core 5 16GB 512GB SSD",
            "Notebook ASUS Vivobook 15 BQ381W Intel Core 5 16GB 512GB SSD",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertTrue(any(x["spec"] == "model" for x in result["variant_conflicts"]))

    def test_wap_product_model_codes_with_one_digit_are_compared(self):
        result = assess_marketplace_candidate(
            "Air Fryer elétrica WAP Barbecue Heat 8 em 1 digital WC AB1030 (220V)",
            "Air Fryer Oven Digital Inox WAP Prosdócimo WAOD3",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertTrue(any(x["spec"] == "model" for x in result["variant_conflicts"]))
        self.assertIn("ab1030", result["source_model_codes"])
        self.assertIn("waod3", result["candidate_model_codes"])

    def test_ipx_water_resistance_rating_is_not_a_model_code(self):
        result = assess_marketplace_candidate(
            "Caixa de Som Oontz Clip 12W Bluetooth 5.0 IPX7 Preta",
            "Caixa de Som Bluetooth JBL Charge 6",
        )
        self.assertNotIn("ipx7", result["source_model_codes"])
        self.assertNotIn("ipx7", result["candidate_model_codes"])
        self.assertFalse(any(item.get("spec") == "model" for item in result["variant_conflicts"]))

    def test_missing_voltage_requires_manual_review(self):
        result = assess_marketplace_candidate(
            "Secador Philco PSA3250 127V",
            "Secador Philco PSA3250",
        )
        self.assertEqual(result["status"], "manual_review")
        self.assertTrue(result["missing_voltage"])

    def test_different_voltage_is_variant_conflict(self):
        result = assess_marketplace_candidate(
            "Secador Philco PSA3250 127V",
            "Secador Philco PSA3250 220V",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertTrue(any(x["spec"] == "voltage" for x in result["variant_conflicts"]))

    def test_acer_same_family_but_different_cpu_is_variant_conflict(self):
        result = assess_marketplace_candidate(
            "Notebook Gamer Acer Nitro V 16 RTX 5060 8GB Intel Core 7 240H 16GB RAM DDR5 512GB SSD ANV16-I31-70Z0",
            "Notebook Gamer Acer Nitro V16 Intel Core 5 210H 16GB RAM SSD 512GB",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertTrue(any(x["spec"] in {"cpu_tier", "cpu_model"} for x in result["variant_conflicts"]))

    def test_same_acer_family_with_different_sku_suffix_requires_review(self):
        result = assess_marketplace_candidate(
            "Notebook Gamer Acer Nitro V 16 RTX 5060 8GB Intel Core 7 240H 16GB RAM DDR5 512GB SSD ANV16-I31-70Z0",
            "Notebook Gamer Acer Nitro V 16 RTX 5060 Intel Core 7 240H 16GB RAM 512GB SSD ANV16-I31-70WA",
        )
        self.assertEqual(result["status"], "manual_review")
        self.assertTrue(result["partial_model_code_match"])

    def test_missing_product_model_code_requires_manual_review(self):
        result = assess_marketplace_candidate(
            "Air Fryer elétrica WAP Barbecue Heat WC AB1030 220V",
            "Air Fryer elétrica WAP Barbecue Heat digital 220V",
        )
        self.assertEqual(result["status"], "manual_review")
        self.assertTrue(result["missing_model_code"])

    def test_missing_explicit_color_requires_manual_review(self):
        result = assess_marketplace_candidate(
            "Smartband Samsung Galaxy Fit3 Grafite",
            "Smartband Samsung Galaxy Fit3",
        )
        self.assertEqual(result["status"], "manual_review")

    def test_explicit_color_conflict_is_rejected(self):
        result = assess_marketplace_candidate(
            "Smartband Samsung Galaxy Fit3 Grafite",
            "Smartband Samsung Galaxy Fit3 Rosa",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertTrue(any(x["spec"] == "color" for x in result["variant_conflicts"]))

    def test_category_similarity_without_brand_or_model_is_only_manual_review(self):
        result = assess_marketplace_candidate(
            "Lixadeira Roto Orbital 110V 125mm Velocidade Variável Coletor de Pó Madeira Parede",
            "Lixadeira Roto Orbital Elétrica 5 polegadas 500W Velocidade Variável Coletor de Pó para Madeira",
        )
        self.assertEqual(result["score"], 70)
        self.assertEqual(result["status"], "manual_review")

    def test_same_category_different_brand_and_model_is_related_opportunity(self):
        result = assess_marketplace_candidate(
            "Geladeira HQ duplex 230 litros HQ230RDFS",
            "Geladeira LG Frost Free 509L Inverter GC-B187PQAM",
        )
        self.assertEqual(result["status"], "variant_conflict")
        self.assertTrue(result["related_candidate"])
        self.assertEqual(result["match_level"], "related")
        self.assertFalse(result["is_confirmed_match"])

    def test_voltage_conflict_is_not_a_related_alternative(self):
        result = assess_marketplace_candidate(
            "Panela de Arroz Philco PPAE01 220V",
            "Panela de Arroz Mondial 110V",
        )
        self.assertFalse(result["related_candidate"])

    def test_different_dualsense_color_is_related_same_category_variant(self):
        result = assess_marketplace_candidate(
            "Controle sem fio Sony DualSense para PS5 branco CFI-ZCT1W",
            "Controle DualSense Sony Chroma Indigo azul CFI-ZCT1W",
        )
        self.assertEqual(result["source_category"], "controle_videogame")
        self.assertEqual(result["candidate_category"], "controle_videogame")
        self.assertTrue(result["related_candidate"])
        self.assertEqual(result["match_level"], "related")

    def test_paper_notebook_is_not_related_to_gaming_computer(self):
        result = assess_marketplace_candidate(
            "Notebook ASUS TUF Gaming A16 FA607NUQ Ryzen 7 RTX 4050 16GB 512GB SSD",
            "The Best Ideas Gag Notebook Lined Journal",
        )
        self.assertEqual(result["source_category"], "notebook")
        self.assertIsNone(result["candidate_category"])
        self.assertFalse(result["related_candidate"])
        self.assertEqual(result["match_level"], "review")

    def test_unrelated_product_is_low_relevance(self):
        result = assess_marketplace_candidate(
            "Garrafa Squeeze Stitch Disney 670ML",
            "Garrafa Azul Love 670ml Plástica Capricho",
        )
        self.assertEqual(result["status"], "low_relevance")
        self.assertFalse(result["is_confirmed_match"])


if __name__ == "__main__":
    unittest.main()
