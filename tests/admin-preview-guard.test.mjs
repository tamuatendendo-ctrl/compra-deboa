import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet as getAffiliateLinks } from "../functions/api/admin/affiliate-links.js";
import { onRequestPost as verifyAffiliate } from "../functions/api/admin/verify-affiliate.js";
import { onRequestPost as ingestObservations } from "../functions/api/admin/ingest-observations.js";
import { onRequestGet as getAdminOffers } from "../functions/api/admin/offers.js";
import { onRequestPost as evaluateOffers } from "../functions/api/admin/evaluate-offers.js";
import { onRequestPost as expireOffers } from "../functions/api/admin/expire-offers.js";

const handlers = [
  ["affiliate links", getAffiliateLinks],
  ["verify affiliate", verifyAffiliate],
  ["ingest observations", ingestObservations],
  ["admin offers", getAdminOffers],
  ["evaluate offers", evaluateOffers],
  ["expire offers", expireOffers],
];

for (const [name, handler] of handlers) {
  test(name + " rejects production host before touching the database", async () => {
    const request = new Request("https://compradeboa.com/api/admin/test", {
      method: handler === getAffiliateLinks || handler === getAdminOffers ? "GET" : "POST",
      headers: {"content-type":"application/json"},
      body: handler === getAffiliateLinks || handler === getAdminOffers ? undefined : "{}",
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
