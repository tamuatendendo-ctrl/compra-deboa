-- A expiração controla somente a retirada automática do site.
-- A ausência de validade não pode impedir a publicação manual da oferta.
DROP TRIGGER IF EXISTS trg_offer_publish_requires_expiry_insert;
DROP TRIGGER IF EXISTS trg_offer_publish_requires_expiry_update;
