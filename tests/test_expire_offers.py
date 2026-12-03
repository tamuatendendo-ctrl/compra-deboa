import contextlib
import io
import os
import unittest
from unittest.mock import patch

from scripts import expire_offers


class ExpireOffersCliTests(unittest.TestCase):
    @patch.dict(os.environ, {
        "GARIMPEIRO_API_URL": "https://preview.compra-deboa.pages.dev",
        "GARIMPEIRO_ADMIN_TOKEN": "test-token",
    })
    @patch("scripts.expire_offers.expire_offers", return_value={"expired": 4})
    def test_expires_only_via_preview_api(self, expire):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            expire_offers.main()
        self.assertEqual(expire.call_count, 1)
        self.assertIn("Ofertas expiradas nesta execução: 4", output.getvalue())
        self.assertIn("Nenhuma oferta foi aprovada ou publicada.", output.getvalue())

    def test_accepts_preview_and_production_but_rejects_untrusted_hosts(self):
        self.assertTrue(expire_offers.validate_api_url("https://compradeboa.com"))
        self.assertFalse(expire_offers.validate_api_url("https://evil.example"))
        self.assertTrue(expire_offers.validate_api_url("https://preview.compra-deboa.pages.dev"))


if __name__ == "__main__":
    unittest.main()
