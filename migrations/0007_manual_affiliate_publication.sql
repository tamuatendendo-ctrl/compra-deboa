-- Permite publicação manual quando o operador confirmou a titularidade do link.
-- A verificação automática continua pendente; não altera verification_status para verified.
DROP TRIGGER IF EXISTS trg_offer_publish_requires_verified_affiliate_insert;
DROP TRIGGER IF EXISTS trg_offer_publish_requires_verified_affiliate_update;

CREATE TRIGGER trg_offer_publish_requires_verified_affiliate_insert
BEFORE INSERT ON offers
WHEN NEW.status = 'published'
 AND NOT EXISTS (
   SELECT 1
   FROM affiliate_links al
   WHERE al.product_key = NEW.product_key
     AND al.affiliate_url IS NOT NULL
     AND (
       al.verification_status = 'verified'
       OR (
         al.verification_status = 'pending'
         AND al.affiliate_owner_confirmed = 1
         AND (
           (al.marketplace = 'amazon' AND (
             lower(al.affiliate_url) GLOB 'https://link.amazon/*' OR
             lower(al.affiliate_url) GLOB 'https://amzn.to/*' OR
             lower(al.affiliate_url) GLOB 'https://amazon.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://www.amazon.com.br/*'
           )) OR
           (al.marketplace = 'mercado-livre' AND (
             lower(al.affiliate_url) GLOB 'https://meli.la/*' OR
             lower(al.affiliate_url) GLOB 'https://mercadolivre.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://www.mercadolivre.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://produto.mercadolivre.com.br/*'
           )) OR
           (al.marketplace = 'shopee' AND (
             lower(al.affiliate_url) GLOB 'https://s.shopee.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://shopee.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://www.shopee.com.br/*'
           ))
         )
       )
     )
 )
BEGIN
  SELECT RAISE(ABORT, 'cannot publish offer without verified or manually confirmed affiliate link');
END;

CREATE TRIGGER trg_offer_publish_requires_verified_affiliate_update
BEFORE UPDATE OF status, product_key ON offers
WHEN NEW.status = 'published'
 AND NOT EXISTS (
   SELECT 1
   FROM affiliate_links al
   WHERE al.product_key = NEW.product_key
     AND al.affiliate_url IS NOT NULL
     AND (
       al.verification_status = 'verified'
       OR (
         al.verification_status = 'pending'
         AND al.affiliate_owner_confirmed = 1
         AND (
           (al.marketplace = 'amazon' AND (
             lower(al.affiliate_url) GLOB 'https://link.amazon/*' OR
             lower(al.affiliate_url) GLOB 'https://amzn.to/*' OR
             lower(al.affiliate_url) GLOB 'https://amazon.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://www.amazon.com.br/*'
           )) OR
           (al.marketplace = 'mercado-livre' AND (
             lower(al.affiliate_url) GLOB 'https://meli.la/*' OR
             lower(al.affiliate_url) GLOB 'https://mercadolivre.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://www.mercadolivre.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://produto.mercadolivre.com.br/*'
           )) OR
           (al.marketplace = 'shopee' AND (
             lower(al.affiliate_url) GLOB 'https://s.shopee.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://www.shopee.com.br/*' OR
             lower(al.affiliate_url) GLOB 'https://shopee.com.br/*'
           ))
         )
       )
     )
 )
BEGIN
  SELECT RAISE(ABORT, 'cannot publish offer without verified or manually confirmed affiliate link');
END;
