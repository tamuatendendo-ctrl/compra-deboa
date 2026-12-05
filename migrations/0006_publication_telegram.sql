-- Publicação no site e fila de distribuição Telegram.
-- Schema obrigatório para a publicação da oferta e entrega estruturada ao Telegram.
ALTER TABLE products ADD COLUMN product_url TEXT;

CREATE TABLE IF NOT EXISTS telegram_deliveries (
  offer_id TEXT PRIMARY KEY REFERENCES offers(offer_id),
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sent')),
  attempts INTEGER NOT NULL DEFAULT 0,
  telegram_message_id TEXT,
  last_error TEXT,
  sent_at TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_telegram_deliveries_status
  ON telegram_deliveries(status, created_at);

CREATE UNIQUE INDEX IF NOT EXISTS idx_publication_site_once
  ON publication_events(offer_id) WHERE channel='site' AND action='publish';

-- Migration 0006: schema de publicação e distribuição Telegram.
