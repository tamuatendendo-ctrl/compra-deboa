-- Registra a confirmação humana de que o link foi gerado na conta de afiliado do operador.
-- A confirmação não é uma prova emitida pelo marketplace; é uma declaração operacional auditável.
ALTER TABLE affiliate_links ADD COLUMN affiliate_owner_confirmed INTEGER NOT NULL DEFAULT 0
  CHECK (affiliate_owner_confirmed IN (0, 1));
