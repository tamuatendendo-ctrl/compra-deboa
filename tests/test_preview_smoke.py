import json
import unittest
from unittest.mock import MagicMock, patch
from scripts.smoke_test_preview import ENDPOINTS, USER_AGENT, check_endpoint, validate_api_url


class PreviewSmokeTests(unittest.TestCase):
    def test_accepts_branch_preview_and_production_hosts(self):
        self.assertTrue(validate_api_url("https://feature-garimpeiro-foundation.compra-deboa.pages.dev"))
        self.assertTrue(validate_api_url("https://compradeboa.com"))

    def test_rejects_production_root_and_non_https(self):
        self.assertFalse(validate_api_url("https://compra-deboa.pages.dev"))
        self.assertFalse(validate_api_url("http://feature.compra-deboa.pages.dev"))
        self.assertFalse(validate_api_url("https://feature.compra-deboa.pages.dev.evil.example"))
        self.assertFalse(validate_api_url("https://compradeboa.com.evil.example"))

    def test_smoke_test_is_read_only_and_covers_admin_queues(self):
        self.assertEqual(len(ENDPOINTS), 5)
        self.assertTrue(any("marketplace-tasks" in endpoint for endpoint in ENDPOINTS))
        self.assertTrue(all(endpoint.startswith("/api/admin/") for endpoint in ENDPOINTS))
        self.assertFalse(any("POST" in endpoint for endpoint in ENDPOINTS))

    def test_smoke_request_uses_descriptive_user_agent(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        response.__enter__.return_value.read.return_value = b'{"ok":true}'
        with patch("scripts.smoke_test_preview.urllib.request.urlopen", return_value=response) as open_url:
            result = check_endpoint("https://preview.compra-deboa.pages.dev", "token", ENDPOINTS[0])
        self.assertTrue(result["ok"])
        request = open_url.call_args.args[0]
        self.assertEqual(request.get_header("User-agent"), USER_AGENT)

    def test_smoke_test_reports_non_json_response_body(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        response.__enter__.return_value.read.return_value = b"<html>route fallback</html>"
        with patch("scripts.smoke_test_preview.urllib.request.urlopen", return_value=response):
            result = check_endpoint("https://preview.compra-deboa.pages.dev", "token", ENDPOINTS[-1])
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 200)
        self.assertEqual(result["error"], "invalid_json_response")
        self.assertIn("route fallback", result["body_preview"])

    def test_smoke_test_confirms_marketplace_hint_persistence(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        response.__enter__.return_value.read.return_value = (
            b'{"leads":[{"product":{"marketplace_hint":"amazon"}}]}'
        )
        with patch("scripts.smoke_test_preview.urllib.request.urlopen", return_value=response):
            result = check_endpoint("https://preview.compra-deboa.pages.dev", "token", ENDPOINTS[2])
        self.assertTrue(result["ok"])
        self.assertEqual(result["leads_returned"], 1)
        self.assertEqual(result["marketplace_hints_persisted"], 1)

    def test_smoke_test_warns_when_sample_has_no_marketplace_hints(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        response.__enter__.return_value.read.return_value = b'{"leads":[{"title":"Produto"}]}'
        with patch("scripts.smoke_test_preview.urllib.request.urlopen", return_value=response):
            result = check_endpoint("https://preview.compra-deboa.pages.dev", "token", ENDPOINTS[2])
        self.assertTrue(result["ok"])
        self.assertEqual(result["warning"], "no_marketplace_hints_in_sample")


if __name__ == "__main__":
    unittest.main()
