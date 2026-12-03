import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PublicationTelegramSchemaTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        for name in [
            "0001_garimpeiro.sql", "0002_discovery_leads.sql",
            "0003_affiliate_owner_confirmation.sql", "0004_admin_sessions.sql",
            "0005_marketplace_match_tasks.sql", "0006_publication_telegram.sql",
        ]:
            self.db.executescript((ROOT / "migrations" / name).read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def test_product_page_column_and_telegram_outbox_exist(self):
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(products)")}
        self.assertIn("product_url", columns)
        tables = {row[0] for row in self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        self.assertIn("telegram_deliveries", tables)

    def test_published_offer_can_create_site_event_and_telegram_delivery_once(self):
        self.db.execute(
            "INSERT INTO products(product_key,marketplace,external_id,title,product_url) VALUES(?,?,?,?,?)",
            ("amazon:B000000001", "amazon", "B000000001", "Produto teste", "https://www.amazon.com.br/dp/B000000001"),
        )
        self.db.execute(
            """INSERT INTO affiliate_links(product_key,marketplace,external_id,affiliate_url,source,verification_status,affiliate_owner_confirmed)
            VALUES(?,?,?,?,?,'verified',1)""",
            ("amazon:B000000001", "amazon", "B000000001", "https://amzn.to/example", "manual"),
        )
        self.db.execute(
            """INSERT INTO offers(offer_id,product_key,status,current_price,reference_price,expires_at)
            VALUES('offer-1','amazon:B000000001','published',80,100,datetime('now','+2 days'))"""
        )
        self.db.execute(
            """INSERT OR IGNORE INTO publication_events(offer_id,channel,action,external_reference)
            VALUES('offer-1','site','publish','https://www.amazon.com.br/dp/B000000001')"""
        )
        self.db.execute("INSERT OR IGNORE INTO telegram_deliveries(offer_id,status) VALUES('offer-1','pending')")
        self.db.execute(
            """INSERT OR IGNORE INTO publication_events(offer_id,channel,action,external_reference)
            VALUES('offer-1','site','publish','https://www.amazon.com.br/dp/B000000001')"""
        )
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM publication_events WHERE offer_id='offer-1' AND channel='site' AND action='publish'"
        ).fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT status FROM telegram_deliveries WHERE offer_id='offer-1'"
        ).fetchone()[0], "pending")

    def test_telegram_delivery_requires_existing_offer(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO telegram_deliveries(offer_id) VALUES('missing')")


if __name__ == "__main__":
    unittest.main()
