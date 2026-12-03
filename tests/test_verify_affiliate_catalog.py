import contextlib
import io
import os
import unittest
from unittest.mock import patch

from scripts import verify_affiliate_catalog


class VerifyAffiliateCatalogTests(unittest.TestCase):
    @patch.dict(os.environ, {
        "GARIMPEIRO_API_URL": "https://preview.compra-deboa.pages.dev",
        "GARIMPEIRO_ADMIN_TOKEN": "test-token",
    })
    @patch("scripts.verify_affiliate_catalog.time.sleep")
    @patch("scripts.verify_affiliate_catalog.api_request")
    def test_processes_all_pages_and_verifies_each_pending_link(self, api_request, _sleep):
        api_request.side_effect = [
            {"pending": [{"id": 1, "product_key": "shopee:11111"}],
             "next_cursor": 1, "has_more": True},
            {"status": "verified", "product_id": "11111"},
            {"pending": [{"id": 2, "product_key": "amazon:B012345678"}],
             "next_cursor": None, "has_more": False},
            {"status": "pending", "reason": "external_id_unconfirmed"},
        ]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            verify_affiliate_catalog.main()

        self.assertEqual(api_request.call_count, 4)
        self.assertEqual(api_request.call_args_list[0].args[2], "/api/admin/affiliate-links?after_id=0&limit=250")
        self.assertEqual(api_request.call_args_list[2].args[2], "/api/admin/affiliate-links?after_id=1&limit=250")
        self.assertIn("verified: 1", output.getvalue())
        self.assertIn("pending: 1", output.getvalue())
        self.assertIn("Nenhuma oferta foi publicada.", output.getvalue())

    @patch.dict(os.environ, {"GARIMPEIRO_API_URL": "http://preview.compra-deboa.pages.dev", "GARIMPEIRO_ADMIN_TOKEN": "token"})
    def test_rejects_non_https_api_url(self):
        with self.assertRaises(SystemExit):
            verify_affiliate_catalog.main()

    def test_accepts_production_domain_and_rejects_untrusted_host(self):
        self.assertTrue(verify_affiliate_catalog.validate_api_url("https://compradeboa.com"))
        self.assertFalse(verify_affiliate_catalog.validate_api_url("https://evil.example"))


if __name__ == "__main__":
    unittest.main()
