import sqlite3
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class DiscoveryLeadSchemaTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript((ROOT / "migrations/0001_garimpeiro.sql").read_text(encoding="utf-8"))
        self.db.executescript((ROOT / "migrations/0002_discovery_leads.sql").read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def test_persists_leads_and_defaults_review_status_to_new(self):
        self.db.execute(
            "INSERT INTO discovery_leads (lead_id,title,url,discovery_score,discovery_status) VALUES (?,?,?,?,?)",
            ("a" * 64, "Notebook em oferta", "https://publisher.example/deal", 80, "lead_only"),
        )
        row = self.db.execute(
            "SELECT review_status, discovery_score FROM discovery_leads WHERE lead_id = ?",
            ("a" * 64,),
        ).fetchone()
        self.assertEqual(row, ("new", 80))

    def test_review_status_survives_reingestion_upsert(self):
        self.db.execute(
            "INSERT INTO discovery_leads (lead_id,title,url,discovery_score,discovery_status,review_status) VALUES (?,?,?,?,?,?)",
            ("b" * 64, "Notebook", "https://publisher.example/deal", 70, "lead_only", "reviewed"),
        )
        self.db.execute(
            "UPDATE discovery_leads SET title=?, discovery_score=?, last_seen_at=datetime('now') WHERE lead_id=?",
            ("Notebook atualizado", 90, "b" * 64),
        )
        row = self.db.execute(
            "SELECT title, discovery_score, review_status FROM discovery_leads WHERE lead_id=?",
            ("b" * 64,),
        ).fetchone()
        self.assertEqual(row, ("Notebook atualizado", 90, "reviewed"))

    def test_score_and_review_status_constraints_are_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "INSERT INTO discovery_leads (lead_id,title,url,discovery_score,discovery_status) VALUES (?,?,?,?,?)",
                ("c" * 64, "Bad", "https://publisher.example/deal", 101, "lead_only"),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "INSERT INTO discovery_leads (lead_id,title,url,discovery_score,discovery_status,review_status) VALUES (?,?,?,?,?,?)",
                ("d" * 64, "Bad", "https://publisher.example/deal", 50, "lead_only", "published"),
            )


if __name__ == "__main__":
    unittest.main()
