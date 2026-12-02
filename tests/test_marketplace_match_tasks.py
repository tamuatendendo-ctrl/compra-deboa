import sqlite3
import unittest
from pathlib import Path

class MarketplaceMatchQueueMigrationTests(unittest.TestCase):
    def test_migration_creates_independent_tasks_per_lead_and_marketplace(self):
        migration = Path(__file__).resolve().parents[1] / "migrations" / "0005_marketplace_match_tasks.sql"
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE discovery_leads (lead_id TEXT PRIMARY KEY);
        """)
        db.executescript(migration.read_text(encoding="utf-8"))
        db.execute("INSERT INTO discovery_leads(lead_id) VALUES (?)", ("a" * 64,))
        for marketplace in ("amazon", "shopee", "mercado-livre"):
            db.execute(
                "INSERT INTO marketplace_match_tasks(lead_id,marketplace,search_query) VALUES(?,?,?)",
                ("a" * 64, marketplace, "produto teste"),
            )
        self.assertEqual(
            db.execute("SELECT COUNT(*) FROM marketplace_match_tasks WHERE lead_id=?", ("a" * 64,)).fetchone()[0],
            3,
        )
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO marketplace_match_tasks(lead_id,marketplace,search_query) VALUES(?,?,?)",
                ("a" * 64, "amazon", "duplicado"),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO marketplace_match_tasks(lead_id,marketplace,search_query,status) VALUES(?,?,?,?)",
                ("a" * 64, "amazon", "invalido", "published"),
            )

    def test_migration_enforces_lead_foreign_key(self):
        migration = Path(__file__).resolve().parents[1] / "migrations" / "0005_marketplace_match_tasks.sql"
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("CREATE TABLE discovery_leads (lead_id TEXT PRIMARY KEY);")
        db.executescript(migration.read_text(encoding="utf-8"))
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO marketplace_match_tasks(lead_id,marketplace,search_query) VALUES(?,?,?)",
                ("b" * 64, "amazon", "produto teste"),
            )

if __name__ == "__main__":
    unittest.main()
