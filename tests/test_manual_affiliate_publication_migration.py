import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ManualAffiliatePublicationMigrationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        for name in [
            "0001_garimpeiro.sql", "0002_discovery_leads.sql",
            "0003_affiliate_owner_confirmation.sql", "0004_admin_sessions.sql",
            "0005_marketplace_match_tasks.sql", "0006_publication_telegram.sql",
            "0007_manual_affiliate_publication.sql",
        ]:
            self.db.executescript((ROOT / "migrations" / name).read_text(encoding="utf-8"))
        self.db.execute(
            "INSERT INTO products(product_key,marketplace,external_id,title,product_url) VALUES(?,?,?,?,?)",
            ("amazon:B0BXQ2KWLL", "amazon", "B0BXQ2KWLL", "Oakley HSTN", "https://www.amazon.com.br/dp/B0BXQ2KWLL"),
        )

    def tearDown(self):
        self.db.close()

    def insert_link(self, status="pending", confirmed=1, url="https://amzn.to/example"):
        self.db.execute(
            """INSERT INTO affiliate_links(product_key,marketplace,external_id,affiliate_url,source,verification_status,affiliate_owner_confirmed)
            VALUES(?,?,?,?,?,?,?)""",
            ("amazon:B0BXQ2KWLL", "amazon", "B0BXQ2KWLL", url, "manual", status, confirmed),
        )

    def publish(self):
        self.db.execute(
            """INSERT INTO offers(offer_id,product_key,status,current_price,reference_price,expires_at)
            VALUES('offer-manual','amazon:B0BXQ2KWLL','published',589.90,1020,datetime('now','+2 days'))"""
        )

    def test_manual_confirmed_pending_affiliate_link_can_publish(self):
        self.insert_link()
        self.publish()
        self.assertEqual(self.db.execute("SELECT status FROM offers").fetchone()[0], "published")
        self.assertEqual(self.db.execute("SELECT verification_status FROM affiliate_links").fetchone()[0], "pending")

    def test_unconfirmed_pending_affiliate_link_cannot_publish(self):
        self.insert_link(confirmed=0)
        with self.assertRaises(sqlite3.IntegrityError):
            self.publish()

    def test_non_marketplace_affiliate_host_cannot_publish(self):
        self.insert_link(url="https://evil.example/redirect")
        with self.assertRaises(sqlite3.IntegrityError):
            self.publish()


if __name__ == "__main__":
    unittest.main()
