import contextlib
import io
import json
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts import ingest_observations


class IngestObservationsTests(unittest.TestCase):
    @patch.dict(os.environ, {
        "GARIMPEIRO_API_URL": "https://preview.compra-deboa.pages.dev",
        "GARIMPEIRO_ADMIN_TOKEN": "test-token",
    })
    @patch("scripts.ingest_observations.api_post")
    def test_posts_observations_in_batches_of_100(self, api_post):
        api_post.side_effect = [
            {"accepted": 100, "unique_products": 100},
            {"accepted": 2, "unique_products": 2},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            input_file = Path(temp_dir) / "observations.json"
            input_file.write_text(
                json.dumps([{"external_id": str(i)} for i in range(102)]),
                encoding="utf-8",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                ingest_observations.main(["--input", str(input_file)])

        self.assertEqual(api_post.call_count, 2)
        self.assertEqual(len(api_post.call_args_list[0].args[2]), 100)
        self.assertEqual(len(api_post.call_args_list[1].args[2]), 2)
        self.assertIn("Total aceito pela API: 102 de 102", output.getvalue())
        self.assertIn("Nenhuma oferta foi publicada.", output.getvalue())

    def test_api_url_must_belong_to_compra_de_boa(self):
        self.assertTrue(ingest_observations.validate_api_url("https://preview.compra-deboa.pages.dev"))
        self.assertFalse(ingest_observations.validate_api_url("https://attacker.example"))
        self.assertTrue(ingest_observations.validate_api_url("https://compradeboa.com"))
        self.assertFalse(ingest_observations.validate_api_url("http://compradeboa.com"))


if __name__ == "__main__":
    unittest.main()
