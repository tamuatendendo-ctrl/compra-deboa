import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import transfer_approved_nike_to_production as transfer


class TransferNikeSafetyTests(unittest.TestCase):
    def test_sql_literal_escapes_single_quotes(self):
        self.assertEqual(transfer.literal("Nike's shoe"), "'Nike''s shoe'")

    def test_sql_literal_preserves_null_and_numbers(self):
        self.assertEqual(transfer.literal(None), "NULL")
        self.assertEqual(transfer.literal(12.5), "12.5")
        self.assertEqual(transfer.literal(True), "1")

    def test_one_row_rejects_ambiguous_source(self):
        with self.assertRaises(RuntimeError):
            transfer.one_row([{"id": 1}, {"id": 2}], "oferta")

    def test_transfer_requires_explicit_confirmation_before_cloudflare(self):
        with patch.dict(os.environ, {"CONFIRM_NIKE_TRANSFER": "", "CLOUDFLARE_API_TOKEN": "", "CLOUDFLARE_ACCOUNT_ID": ""}):
            with patch.object(transfer, "run_sql") as run_sql:
                with self.assertRaisesRegex(RuntimeError, "confirmação explícita"):
                    transfer.main()
                run_sql.assert_not_called()


if __name__ == "__main__":
    unittest.main()
