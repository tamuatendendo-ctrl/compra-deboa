import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from discover_offers import preserve_marketplace_hints


class DiscoverOffersTests(unittest.TestCase):
    def test_preserves_marketplace_hint_without_claiming_a_match(self):
        leads = [
            {"title": "Produto A", "marketplace_hint": "amazon"},
            {"title": "Produto B", "marketplace_hint": None},
            {"title": "Produto C", "marketplace_hint": "shopee", "product": {"title": "Produto C"}},
        ]
        result = preserve_marketplace_hints(leads)
        self.assertIs(result, leads)
        self.assertEqual(result[0]["product"], {"marketplace_hint": "amazon"})
        self.assertNotIn("product", result[1])
        self.assertEqual(result[2]["product"], {"title": "Produto C"})


if __name__ == "__main__":
    unittest.main()
