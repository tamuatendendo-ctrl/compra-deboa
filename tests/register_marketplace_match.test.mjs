import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/register-marketplace-match.js";

const URL = "https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/register-marketplace-match";
const leadId = "a".repeat(64);

function request(body, host = URL) {
  return new Request(host, {
    method: "POST",
    headers: { authorization: "Bearer secret", "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

function validBody(overrides = {}) {
  return {
    lead_id: leadId,
    marketplace: "amazon",
    title: "Fone Bluetooth Modelo X",
    external_id: "B0ABCDE123",
    product_url: "https://www.amazon.com.br/dp/B0ABCDE123",
    affiliate_url: "https://www.amazon.com.br/dp/B0ABCDE123?tag=conta-20",
    affiliate_owner_confirmed: true,
    current_price: "199,90",
    original_price: "299,90",
    shipping_price: "0",
    seller: "Loja oficial",
    ...overrides,
  };
}

function makeDb() {
  const calls = [];
  let firstCount = 0;
  const db = {
    prepare(sql) {
      return {
        bind(...values) {
          return {
            first: async () => {
              calls.push({ kind: "first", sql, values });
              firstCount += 1;
              return firstCount === 1 ? { lead_id: leadId } : null;
            },
            run: async () => {
              calls.push({ kind: "run", sql, values });
              return { meta: { changes: 1 } };
            },
          };
        },
      };
    },
  };
  return { db, calls };
}

test("marketplace match accepts a valid product ID for the selected marketplace", async () => {
  const { db, calls } = makeDb();
  const response = await onRequestPost({
    request: request(validBody({ external_id: "B0OTHER123" })),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  assert.equal(response.status, 201);
  assert.equal((await response.json()).registered, true);
  assert.ok(calls.some(call => call.sql.includes("INSERT INTO products")));
});

test("marketplace match requires owner confirmation and a higher reference price", async () => {
  const { db } = makeDb();
  const noOwner = await onRequestPost({
    request: request(validBody({ affiliate_owner_confirmed: false })),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  assert.equal(noOwner.status, 400);
  assert.equal((await noOwner.json()).error, "affiliate_owner_confirmation_required");

  const badReference = await onRequestPost({
    request: request(validBody({ original_price: "199.90" })),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  assert.equal(badReference.status, 400);
  assert.equal((await badReference.json()).error, "invalid_price_or_reference_price");
});

test("marketplace match parses Brazilian thousands separator without weakening price validation", async () => {
  const { db, calls } = makeDb();
  const response = await onRequestPost({
    request: request(validBody({ current_price: "589,90", original_price: "1.020", shipping_price: "0" })),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  assert.equal(response.status, 201);
  const observation = calls.find(call => call.kind === "run" && call.sql.includes("INSERT INTO price_observations"));
  assert.equal(observation.values[2], 589.9);
  assert.equal(observation.values[3], 1020);
  assert.equal(observation.values[4], 0);
});

test("marketplace match registers product, pending affiliate link and price observation", async () => {
  const { db, calls } = makeDb();
  const response = await onRequestPost({
    request: request(validBody()),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  const body = await response.json();
  assert.equal(response.status, 201);
  assert.equal(body.registered, true);
  assert.equal(body.product_key, "amazon:B0ABCDE123");
  assert.equal(body.affiliate_status, "pending");
  assert.equal(body.price_observation_saved, true);
  assert.equal(calls.filter(call => call.kind === "run").length, 5);
  assert.ok(calls.some(call => call.sql.includes("UPDATE marketplace_match_tasks SET status=")));
  assert.ok(calls.some(call => call.sql.includes("INSERT INTO affiliate_links")));
  assert.ok(calls.some(call => call.sql.includes("INSERT INTO price_observations")));
  assert.ok(calls.some(call => call.sql.includes("INSERT INTO offers")));
  assert.equal(body.offer_created, true);
  assert.equal(body.offer_status, "pending_affiliate");
});

test("Mercado Livre affiliate link keeps the registered product identity", async () => {
  const { db, calls } = makeDb();
  const body = validBody({
    marketplace: "mercado-livre",
    title: "Notebook ASUS TUF Gamer A16 FA607NUQ RTX 4050 Ryzen 7 16GB 512GB",
    external_id: "MLB73480457",
    product_url: "https://www.mercadolivre.com.br/p/MLB73480457?pdp_filters=item_id%3AMLB6982689078&wid=MLB6982689078",
    affiliate_url: "https://meli.la/1W8ZvLd",
    current_price: "7506.28",
    original_price: "8799.00",
    shipping_price: "0.00",
  });
  const response = await onRequestPost({ request: request(body), env: { ADMIN_TOKEN: "secret", DB: db } });
  assert.equal(response.status, 201);
  const affiliateInsert = calls.find(call => call.kind === "run" && call.sql.includes("INSERT INTO affiliate_links"));
  assert.ok(affiliateInsert);
  assert.equal(affiliateInsert.values[2], "MLB73480457");
  const productInsert = calls.find(call => call.kind === "run" && call.sql.includes("INSERT INTO products"));
  assert.ok(productInsert);
  assert.equal(productInsert.values[1], "mercado-livre");
  assert.equal(productInsert.values[2], "MLB73480457");
  const priceInsert = calls.find(call => call.kind === "run" && call.sql.includes("INSERT INTO price_observations"));
  assert.ok(priceInsert);
  assert.equal(priceInsert.values[2], 7506.28);
  assert.equal(priceInsert.values[3], 8799);
  assert.equal(priceInsert.values[4], 0);
  assert.equal(priceInsert.values[5], 7506.28);
});

test("Mercado Livre accepts the selected listing ID from an /up/ catalog URL", async () => {
  const { db, calls } = makeDb();
  const body = validBody({
    marketplace: "mercado-livre",
    title: "Nike Precision 8 Low Masculino",
    external_id: "MLB6574895730",
    product_url: "https://www.mercadolivre.com.br/tenis-nike-precision-8-low-masculino/up/MLBU3889580156?pdp_filters=item_id%3AMLB6574895730&wid=MLB6574895730",
    affiliate_url: "https://meli.la/1DZq6o5",
    current_price: "421.04",
    original_price: "599.99",
    shipping_price: "0.00",
  });
  const response = await onRequestPost({ request: request(body), env: { ADMIN_TOKEN: "secret", DB: db } });
  assert.equal(response.status, 201);
  const affiliateInsert = calls.find(call => call.kind === "run" && call.sql.includes("INSERT INTO affiliate_links"));
  assert.equal(affiliateInsert.values[2], "MLB6574895730");
  const productInsert = calls.find(call => call.kind === "run" && call.sql.includes("INSERT INTO products"));
  assert.equal(productInsert.values[2], "MLB6574895730");
});

test("manual Mercado Livre registration accepts catalog ID while URL carries listing ID", async () => {
  const { db, calls } = makeDb();
  const body = validBody({
    marketplace: "mercado-livre",
    title: "Nike Precision 8 Low Masculino",
    external_id: "MLBU3889580156",
    product_url: "https://www.mercadolivre.com.br/tenis-nike-precision-8-low-masculino/up/MLBU3889580156?pdp_filters=item_id%3AMLB6574895730&wid=MLB6574895730",
    affiliate_url: "https://meli.la/1DZq6o5",
    current_price: "421.04",
    original_price: "599.99",
    shipping_price: "0.00",
  });
  const response = await onRequestPost({ request: request(body), env: { ADMIN_TOKEN: "secret", DB: db } });
  assert.equal(response.status, 201);
  const productInsert = calls.find(call => call.kind === "run" && call.sql.includes("INSERT INTO products"));
  assert.equal(productInsert.values[2], "MLBU3889580156");
  const affiliateInsert = calls.find(call => call.kind === "run" && call.sql.includes("INSERT INTO affiliate_links"));
  assert.equal(affiliateInsert.values[2], "MLBU3889580156");
});

test("marketplace match is preview-only", async () => {
  const { db, calls } = makeDb();
  const response = await onRequestPost({
    request: request(validBody(), "https://compradeboa.com/api/admin/register-marketplace-match"),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  assert.equal(response.status, 403);
  assert.equal(calls.length, 0);
});
