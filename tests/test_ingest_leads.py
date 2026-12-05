import unittest
from scripts import ingest_leads


class IngestLeadsUrlTests(unittest.TestCase):
    def test_accepts_only_preview_and_canonical_production_hosts(self):
        self.assertTrue(ingest_leads.validate_api_url("https://preview.compra-deboa.pages.dev"))
        self.assertTrue(ingest_leads.validate_api_url("https://compradeboa.com"))
        self.assertFalse(ingest_leads.validate_api_url("https://evil.example"))
        self.assertFalse(ingest_leads.validate_api_url("http://compradeboa.com"))
        self.assertFalse(ingest_leads.validate_api_url("https://compradeboa.com.evil.example"))


if __name__ == "__main__":
    unittest.main()
