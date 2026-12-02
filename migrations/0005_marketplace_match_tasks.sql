-- Fila independente de correspondência por marketplace para cada lead.
CREATE TABLE IF NOT EXISTS marketplace_match_tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  lead_id TEXT NOT NULL REFERENCES discovery_leads(lead_id) ON DELETE CASCADE,
  marketplace TEXT NOT NULL CHECK (marketplace IN ('amazon', 'shopee', 'mercado-livre')),
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'searching', 'no_match', 'candidate_registered', 'verified', 'rejected')),
  search_query TEXT NOT NULL,
  candidate_product_key TEXT,
  notes TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (lead_id, marketplace)
);
CREATE INDEX IF NOT EXISTS idx_marketplace_match_tasks_status
  ON marketplace_match_tasks(status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_marketplace_match_tasks_lead
  ON marketplace_match_tasks(lead_id, marketplace);
