import contextlib
import io
import os
import unittest
from unittest.mock import patch

from scripts import evaluate_offers


class EvaluateOffersCliTests(unittest.TestCase):
    @patch.dict(os.environ, {
        "GARIMPEIRO_API_URL": "https://preview.compra-deboa.pages.dev",
        "GARIMPEIRO_ADMIN_TOKEN": "test-token",
    })
    @patch("scripts.evaluate_offers.evaluate_batch")
    def test_follows_all_cursors_without_publishing(self, evaluate_batch):
        evaluate_batch.side_effect = [
            {"evaluated": 100, "approved": 20, "candidates": 70, "pending_affiliate": 10,
             "has_more": True, "next_cursor": "shopee:100"},
            {"evaluated": 4, "approved": 1, "candidates": 2, "pending_affiliate": 1,
             "has_more": False, "next_cursor": None},
        ]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            evaluate_offers.main()

        self.assertEqual(evaluate_batch.call_count, 2)
        self.assertEqual(evaluate_batch.call_args_list[0].args[2], "")
        self.assertEqual(evaluate_batch.call_args_list[1].args[2], "shopee:100")
        self.assertIn("Total avaliado: 104", output.getvalue())
        self.assertIn("Publicadas: 0", output.getvalue())

    def test_api_url_must_belong_to_compra_de_boa(self):
        self.assertTrue(evaluate_offers.validate_api_url("https://preview.compra-deboa.pages.dev"))
        self.assertFalse(evaluate_offers.validate_api_url("https://untrusted.example"))
        self.assertTrue(evaluate_offers.validate_api_url("https://compradeboa.com"))\n        self.assertFalse(evaluate_offers.validate_api_url("https://evil.example"))


if __name__ == "__main__":
    unittest.main()
