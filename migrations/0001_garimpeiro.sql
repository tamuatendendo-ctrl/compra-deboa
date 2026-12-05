-- Compra de Boa: base inicial do garimpeiro
-- Aplicar no Cloudflare D1 antes de habilitar qualquer publicação automática.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS products (
  product_key TEXT PRIMARY KEY,
  marketplace TEXT NOT NULL CHECK (marketplace IN ('amazon', 'mercado-livre', 'shopee')),
  external_id TEXT,
  title TEXT NOT NULL,
  category TEXT,
  category_label TEXT,
  image_url TEXT,
  affiliate_url TEXT,
  seller_name TEXT,
  rating REAL,
  review_count INTEGER,
  active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
  first_seen_at TEXT NOT NULL DEFAULT (datetime('now')),
  last_seen_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (marketplace, external_id)
);



-- Catálogo de links afiliados associados explicitamente ao produto.
-- A publicação exige status='verified'; links ausentes ou não verificados
-- mantêm a oferta em pending_affiliate e nunca podem ser publicados.
CREATE TABLE IF NOT EXISTS affiliate_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_key TEXT NOT NULL REFERENCES products(product_key),
  marketplace TEXT NOT NULL CHECK (marketplace IN ('amazon', 'mercado-livre', 'shopee')),
  external_id TEXT,
  affiliate_url TEXT NOT NULL UNIQUE,
  source TEXT NOT NULL CHECK (source IN ('manual', 'catalog_import', 'official_api')),
  verification_status TEXT NOT NULL DEFAULT 'pending'
    CHECK (verification_status IN ('pending', 'verified', 'invalid', 'revoked')),
  verified_at TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (product_key),
  UNIQUE (marketplace, external_id)
);

CREATE INDEX IF NOT EXISTS idx_affiliate_links_status
  ON affiliate_links(verification_status, updated_at DESC);

CREATE TABLE IF NOT EXISTS price_observations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_key TEXT NOT NULL REFERENCES products(product_key),
  observed_at TEXT NOT NULL DEFAULT (datetime('now')),
  price REAL NOT NULL CHECK (price >= 0),
  original_price REAL,
  shipping_price REAL,
  coupon_discount REAL,
  final_price REAL NOT NULL CHECK (final_price >= 0),
  currency TEXT NOT NULL DEFAULT 'BRL',
  availability TEXT NOT NULL DEFAULT 'unknown',
  source TEXT NOT NULL,
  UNIQUE (product_key, observed_at, source)
);

CREATE INDEX IF NOT EXISTS idx_price_observations_product_time
  ON price_observations(product_key, observed_at DESC);

CREATE TABLE IF NOT EXISTS offers (
  offer_id TEXT PRIMARY KEY,
  product_key TEXT NOT NULL REFERENCES products(product_key),
  status TEXT NOT NULL CHECK (status IN ('candidate', 'pending_affiliate', 'approved', 'published', 'expired', 'rejected')),
  score INTEGER NOT NULL DEFAULT 0 CHECK (score BETWEEN 0 AND 100),
  current_price REAL NOT NULL CHECK (current_price >= 0),
  reference_price REAL,
  discount_percent REAL,
  validation_json TEXT NOT NULL DEFAULT '{}',
  detected_at TEXT NOT NULL DEFAULT (datetime('now')),
  validated_at TEXT,
  expires_at TEXT,
  published_at TEXT,
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_offers_status_updated
  ON offers(status, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_offers_product_detected
  ON offers(product_key, detected_at DESC);

CREATE TABLE IF NOT EXISTS publication_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  offer_id TEXT NOT NULL REFERENCES offers(offer_id),
  channel TEXT NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('publish', 'update', 'unpublish', 'error')),
  external_reference TEXT,
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS source_runs (
  run_id TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running', 'success', 'partial', 'failed')),
  items_seen INTEGER NOT NULL DEFAULT 0,
  items_changed INTEGER NOT NULL DEFAULT 0,
  error_message TEXT,
  started_at TEXT NOT NULL DEFAULT (datetime('now')),
  finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_source_runs_source_started
  ON source_runs(source, started_at DESC);

-- Mantém marketplace e ID externo do vínculo consistentes com o produto.
CREATE TRIGGER IF NOT EXISTS trg_affiliate_link_product_match_insert
BEFORE INSERT ON affiliate_links
WHEN NOT EXISTS (
  SELECT 1 FROM products p
  WHERE p.product_key = NEW.product_key
    AND p.marketplace = NEW.marketplace
    AND p.external_id IS NEW.external_id
)
BEGIN
  SELECT RAISE(ABORT, 'affiliate link does not match product identity');
END;

CREATE TRIGGER IF NOT EXISTS trg_affiliate_link_product_match_update
BEFORE UPDATE OF product_key, marketplace, external_id ON affiliate_links
WHEN NOT EXISTS (
  SELECT 1 FROM products p
  WHERE p.product_key = NEW.product_key
    AND p.marketplace = NEW.marketplace
    AND p.external_id IS NEW.external_id
)
BEGIN
  SELECT RAISE(ABORT, 'affiliate link does not match product identity');
END;

-- Defesa no próprio banco: uma oferta nunca pode entrar em published sem link verificado.
CREATE TRIGGER IF NOT EXISTS trg_offer_publish_requires_verified_affiliate_insert
BEFORE INSERT ON offers
WHEN NEW.status = 'published'
 AND NOT EXISTS (
   SELECT 1
   FROM affiliate_links al
   WHERE al.product_key = NEW.product_key
     AND al.verification_status = 'verified'
     AND al.affiliate_url IS NOT NULL
 )
BEGIN
  SELECT RAISE(ABORT, 'cannot publish offer without verified affiliate link');
END;

CREATE TRIGGER IF NOT EXISTS trg_offer_publish_requires_verified_affiliate_update
BEFORE UPDATE OF status, product_key ON offers
WHEN NEW.status = 'published'
 AND NOT EXISTS (
   SELECT 1
   FROM affiliate_links al
   WHERE al.product_key = NEW.product_key
     AND al.verification_status = 'verified'
     AND al.affiliate_url IS NOT NULL
 )
BEGIN
  SELECT RAISE(ABORT, 'cannot publish offer without verified affiliate link');
END;


-- Defesa adicional: oferta publicada precisa ter expiração explícita.
CREATE TRIGGER IF NOT EXISTS trg_offer_publish_requires_expiry_insert
BEFORE INSERT ON offers
WHEN NEW.status = 'published'
 AND (NEW.expires_at IS NULL OR datetime(NEW.expires_at) IS NULL)
BEGIN
  SELECT RAISE(ABORT, 'published offer requires a valid expiration');
END;

CREATE TRIGGER IF NOT EXISTS trg_offer_publish_requires_expiry_update
BEFORE UPDATE OF status, expires_at ON offers
WHEN NEW.status = 'published'
 AND (NEW.expires_at IS NULL OR datetime(NEW.expires_at) IS NULL)
BEGIN
  SELECT RAISE(ABORT, 'published offer requires a valid expiration');
END;
