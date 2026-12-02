import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet as getAffiliateLinks } from "../functions/api/admin/affiliate-links.js";
import { onRequestPost as verifyAffiliate } from "../functions/api/admin/verify-affiliate.js";
import { onRequestPost as ingestObservations } from "../functions/api/admin/ingest-observations.js";
import { onRequestGet as getAdminOffers } from "../functions/api/admin/offers.js";
import { onRequestPost as evaluateOffers } from "../functions/api/admin/evaluate-offers.js";
import { onRequestPost as expireOffers } from "../functions/api/admin/expire-offers.js";
import { onRequestGet as getPriceHistory } from "../functions/api/admin/price-history.js";

const handlers = [
  ["affiliate links", getAffiliateLinks],
  ["verify affiliate", verifyAffiliate],
  ["ingest observations", ingestObservations],
  ["admin offers", getAdminOffers],
  ["evaluate offers", evaluateOffers],
  ["expire offers", expireOffers],
  ["price history", getPriceHistory],
];

for (const [name, handler] of handlers) {
  test(name + " rejects production host before touching the database", async () => {
    const request = new Request("https://compradeboa.com/api/admin/test", {
      method: [getAffiliateLinks, getAdminOffers, getPriceHistory].includes(handler) ? "GET" : "POST",
      headers: {"content-type":"application/json"},
      body: [getAffiliateLinks, getAdminOffers, getPriceHistory].includes(handler) ? undefined : "{}",
    });
    const response = await handler({request, env:{ADMIN_TOKEN:"test-token"}});
    assert.equal(response.status, 403);
    assert.deepEqual(await response.json(), {error:"preview_only"});
  });
}

test("Preview host passes environment guard and reaches authentication", async () => {
  const request = new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/offers");
  const response = await getAdminOffers({request, env:{ADMIN_TOKEN:"test-token"}});
  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), {error:"unauthorized"});
});

test("price history validates query parameters before querying D1", async () => {
  const request = new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/price-history?product_key=x&days=400", {
    headers: {authorization:"Bearer test-token"},
  });
  const response = await getPriceHistory({request, env:{ADMIN_TOKEN:"test-token", DB:{}}});
  assert.equal(response.status, 400);
  assert.deepEqual(await response.json(), {error:"invalid_days"});
});

test("price history returns ordered observations for one active product", async () => {
  let call = 0;
  const env = {
    ADMIN_TOKEN: "test-token",
    DB: {
      prepare(sql) {
        call++;
        return {
          bind(...args) {
            assert.ok(args.length > 0);
            return call === 1
              ? {first: async () => ({product_key:"amazon:B0ABC12345", marketplace:"amazon", external_id:"B0ABC12345", title:"Notebook", rating:4.7})}
              : {all: async () => ({results:[{id:1, final_price:2999, observed_at:"2026-12-01 10:00:00"}]})};
          },
        };
      },
    },
  };
  const request = new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/price-history?product_key=amazon%3AB0ABC12345&days=90", {
    headers: {authorization:"Bearer test-token"},
  });
  assert.equal(new URL(request.url).hostname, "feature-garimpeiro-foundation.compra-deboa.pages.dev");
  assert.equal(new URL(request.url).hostname.endsWith(".compra-deboa.pages.dev"), true);
  const response = await getPriceHistory({request, env});
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(body.product.product_key, "amazon:B0ABC12345");
  assert.equal(body.count, 1);
  assert.equal(body.observations[0].final_price, 2999);
});
