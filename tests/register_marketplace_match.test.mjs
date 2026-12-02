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

test("marketplace match requires an exact product ID in the marketplace URL", async () => {
  const { db, calls } = makeDb();
  const response = await onRequestPost({
    request: request(validBody({ external_id: "B0OTHER123" })),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  assert.equal(response.status, 400);
  assert.equal((await response.json()).error, "product_url_id_mismatch");
  assert.equal(calls.length, 0);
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
  assert.equal(calls.filter(call => call.kind === "run").length, 4);
  assert.ok(calls.some(call => call.sql.includes("UPDATE marketplace_match_tasks SET status=")));
  assert.ok(calls.some(call => call.sql.includes("INSERT INTO affiliate_links")));
  assert.ok(calls.some(call => call.sql.includes("INSERT INTO price_observations")));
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
