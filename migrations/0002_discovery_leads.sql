-- Leads descobertos pelo motor de pesquisa, separados de produtos/ofertas.
-- O estado de revisão é preservado entre execuções do coletor.
CREATE TABLE IF NOT EXISTS discovery_leads (
  lead_id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  description TEXT,
  url TEXT NOT NULL,
  source TEXT,
  domain TEXT,
  category TEXT,
  discovery_score INTEGER NOT NULL DEFAULT 0 CHECK (discovery_score BETWEEN 0 AND 100),
  detected_price REAL CHECK (detected_price IS NULL OR detected_price > 0),
  published_at TEXT,
  age_hours REAL,
  discovery_status TEXT NOT NULL,
  signals_json TEXT NOT NULL DEFAULT '[]',
  product_json TEXT,
  review_status TEXT NOT NULL DEFAULT 'new'
    CHECK (review_status IN ('new', 'reviewed', 'ignored')),
  first_seen_at TEXT NOT NULL DEFAULT (datetime('now')),
  last_seen_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_discovery_leads_review_score
  ON discovery_leads(review_status, discovery_score DESC, last_seen_at DESC);

CREATE INDEX IF NOT EXISTS idx_discovery_leads_domain_seen
  ON discovery_leads(domain, last_seen_at DESC);
