import unittest
from scripts.smoke_test_preview import ENDPOINTS, validate_preview_url


class PreviewSmokeTests(unittest.TestCase):
    def test_accepts_branch_preview_host(self):
        self.assertTrue(validate_preview_url("https://feature-garimpeiro-foundation.compra-deboa.pages.dev"))

    def test_rejects_production_root_and_non_https(self):
        self.assertFalse(validate_preview_url("https://compra-deboa.pages.dev"))
        self.assertFalse(validate_preview_url("http://feature.compra-deboa.pages.dev"))
        self.assertFalse(validate_preview_url("https://feature.compra-deboa.pages.dev.evil.example"))

    def test_smoke_test_is_read_only_and_covers_admin_queues(self):
        self.assertEqual(len(ENDPOINTS), 5)
        self.assertTrue(any("marketplace-tasks" in endpoint for endpoint in ENDPOINTS))
        self.assertTrue(all(endpoint.startswith("/api/admin/") for endpoint in ENDPOINTS))
        self.assertFalse(any("POST" in endpoint for endpoint in ENDPOINTS))


if __name__ == "__main__":
    unittest.main()
