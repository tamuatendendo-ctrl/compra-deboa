"""Testes de segurança do importador e das regras críticas do banco."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMPORTER = ROOT / "scripts" / "import_affiliate_catalog.py"
CATALOG = ROOT / "catalogo-shopee-teste-250.json"
MIGRATION = ROOT / "migrations" / "0001_garimpeiro.sql"
OWNER_MIGRATION = ROOT / "migrations" / "0003_affiliate_owner_confirmation.sql"


class GarimpeiroTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(MIGRATION.read_text(encoding="utf-8"))
        self.db.executescript(OWNER_MIGRATION.read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def import_catalog(self, source=CATALOG):
        generated = subprocess.run(
            [sys.executable, str(IMPORTER), str(source)],
            check=True, capture_output=True, text=True,
        )
        self.db.executescript(generated.stdout)
        return generated.stdout


    def test_affiliate_owner_confirmation_defaults_to_false(self):
        self.import_catalog()
        confirmed = self.db.execute(
            "SELECT affiliate_owner_confirmed FROM affiliate_links LIMIT 1"
        ).fetchone()[0]
        self.assertEqual(confirmed, 0)

    def test_catalog_imports_every_item_as_pending(self):
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        self.import_catalog()
        products = self.db.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        links = self.db.execute("SELECT COUNT(*) FROM affiliate_links").fetchone()[0]
        verified = self.db.execute(
            "SELECT COUNT(*) FROM affiliate_links WHERE verification_status='verified'"
        ).fetchone()[0]
        unique_urls = self.db.execute(
            "SELECT COUNT(DISTINCT affiliate_url) FROM affiliate_links"
        ).fetchone()[0]
        self.assertEqual(products, len(catalog))
        self.assertEqual(links, len(catalog))
        self.assertEqual(unique_urls, len(catalog))
        self.assertEqual(verified, 0)

    def test_catalog_import_preserves_valid_product_rating(self):
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        item = catalog[0]
        self.import_catalog()
        rating = self.db.execute(
            "SELECT rating FROM products WHERE product_key=?",
            (f"{item['store']}:{item['id']}",),
        ).fetchone()[0]
        self.assertEqual(rating, item["rating"])

    def test_reimport_preserves_verified_link_only_when_identity_is_unchanged(self):
        self.import_catalog()
        product_key, affiliate_url, external_id = self.db.execute(
            "SELECT product_key, affiliate_url, external_id FROM affiliate_links LIMIT 1"
        ).fetchone()
        self.db.execute(
            "UPDATE affiliate_links SET verification_status='verified', verified_at=datetime('now') WHERE product_key=?",
            (product_key,),
        )
        self.import_catalog()
        status = self.db.execute(
            "SELECT verification_status FROM affiliate_links WHERE product_key=?",
            (product_key,),
        ).fetchone()[0]
        self.assertEqual(status, "verified")

        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        item = next(item for item in catalog if f"{item['store']}:{item['id']}" == product_key)
        item["affiliateUrl"] = item["affiliateUrl"] + "?changed=1"
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_catalog = Path(temp_dir) / "catalog.json"
            temp_catalog.write_text(json.dumps([item]), encoding="utf-8")
            generated = subprocess.run(
                [sys.executable, str(IMPORTER), str(temp_catalog)],
                check=True, capture_output=True, text=True,
            )
        self.db.executescript(generated.stdout)
        status = self.db.execute(
            "SELECT verification_status FROM affiliate_links WHERE product_key=?",
            (product_key,),
        ).fetchone()[0]
        self.assertEqual(status, "pending")

    def test_importer_rejects_product_rating_outside_range(self):
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))[:1]
        catalog[0]["rating"] = 5.5
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_catalog = Path(temp_dir) / "catalog.json"
            temp_catalog.write_text(json.dumps(catalog), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(IMPORTER), str(temp_catalog)],
                capture_output=True, text=True,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Avaliação inválida", result.stderr)

    def test_duplicate_affiliate_url_is_rejected_by_importer(self):
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))[:2]
        catalog[1]["affiliateUrl"] = catalog[0]["affiliateUrl"]
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_catalog = Path(temp_dir) / "catalog.json"
            temp_catalog.write_text(json.dumps(catalog), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(IMPORTER), str(temp_catalog)],
                capture_output=True, text=True,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("URL afiliada reutilizada", result.stderr)

    def test_pending_link_cannot_publish_offer(self):
        self.import_catalog()
        product_key = self.db.execute(
            "SELECT product_key FROM products LIMIT 1"
        ).fetchone()[0]
        with self.assertRaisesRegex(sqlite3.IntegrityError, "verified affiliate"):
            self.db.execute(
                """INSERT INTO offers
                (offer_id, product_key, status, current_price, expires_at)
                VALUES ('offer-pending', ?, 'published', 10, datetime('now', '+1 day'))""",
                (product_key,),
            )

    def test_product_marketplace_mismatch_is_rejected(self):
        self.import_catalog()
        product_key = self.db.execute(
            "SELECT product_key FROM products LIMIT 1"
        ).fetchone()[0]
        with self.assertRaisesRegex(sqlite3.IntegrityError, "does not match"):
            self.db.execute(
                """INSERT INTO affiliate_links
                (product_key, marketplace, external_id, affiliate_url, source)
                VALUES (?, 'shopee', NULL, 'https://s.shopee.com.br/unique-test', 'manual')""",
                (product_key,),
            )

    def test_verified_link_without_expiry_cannot_publish(self):
        self.import_catalog()
        product_key = self.db.execute(
            "SELECT product_key FROM products LIMIT 1"
        ).fetchone()[0]
        self.db.execute(
            """UPDATE affiliate_links SET verification_status='verified'
            WHERE product_key=?""",
            (product_key,),
        )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "requires a valid expiration"):
            self.db.execute(
                """INSERT INTO offers
                (offer_id, product_key, status, current_price)
                VALUES ('offer-no-expiry', ?, 'published', 10)""",
                (product_key,),
            )

    def test_published_offer_cannot_lose_expiry(self):
        self.import_catalog()
        product_key = self.db.execute(
            "SELECT product_key FROM products LIMIT 1"
        ).fetchone()[0]
        self.db.execute(
            "UPDATE affiliate_links SET verification_status='verified' WHERE product_key=?",
            (product_key,),
        )
        self.db.execute(
            """INSERT INTO offers
            (offer_id, product_key, status, current_price, expires_at)
            VALUES ('offer-expiry', ?, 'published', 10, datetime('now', '+1 day'))""",
            (product_key,),
        )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "requires a valid expiration"):
            self.db.execute("UPDATE offers SET expires_at=NULL WHERE offer_id='offer-expiry'")

    def test_iso8601_expiration_comparison_expires_only_past_offers(self):
        self.import_catalog()
        product_key = self.db.execute(
            "SELECT product_key FROM products LIMIT 1"
        ).fetchone()[0]
        self.db.execute(
            "UPDATE affiliate_links SET verification_status='verified' WHERE product_key=?",
            (product_key,),
        )
        past = self.db.execute(
            "SELECT strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-1 hour')"
        ).fetchone()[0]
        future = self.db.execute(
            "SELECT strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '+1 hour')"
        ).fetchone()[0]
        self.db.executemany(
            """INSERT INTO offers
            (offer_id, product_key, status, current_price, expires_at)
            VALUES (?, ?, 'published', 10, ?)""",
            [("offer-iso-past", product_key, past), ("offer-iso-future", product_key, future)],
        )
        self.db.execute(
            """UPDATE offers SET status='expired'
            WHERE status='published' AND expires_at IS NOT NULL
              AND datetime(expires_at) <= datetime('now')"""
        )
        statuses = dict(self.db.execute(
            "SELECT offer_id, status FROM offers WHERE offer_id LIKE 'offer-iso-%'"
        ).fetchall())
        self.assertEqual(statuses["offer-iso-past"], "expired")
        self.assertEqual(statuses["offer-iso-future"], "published")

    def test_verified_link_allows_publish(self):
        self.import_catalog()
        product_key, marketplace, external_id = self.db.execute(
            "SELECT product_key, marketplace, external_id FROM products LIMIT 1"
        ).fetchone()
        self.db.execute(
            """UPDATE affiliate_links SET verification_status='verified',
            verified_at=datetime('now') WHERE product_key=?""",
            (product_key,),
        )
        self.db.execute(
            """INSERT INTO offers
            (offer_id, product_key, status, current_price, expires_at)
            VALUES ('offer-verified', ?, 'published', 10, datetime('now', '+1 day'))""",
            (product_key,),
        )
        self.assertEqual(
            self.db.execute("SELECT status FROM offers WHERE offer_id='offer-verified'").fetchone()[0],
            "published",
        )


if __name__ == "__main__":
    unittest.main()
