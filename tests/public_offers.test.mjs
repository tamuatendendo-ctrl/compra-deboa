import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet } from "../functions/api/offers.js";

test("public offers require a D1 binding", async () => {
  const response = await onRequestGet({ env: {} });
  assert.equal(response.status, 503);
});

test("public offers include verified links and manually confirmed pending links", async () => {
  let sql = "";
  const db = {
    prepare(query) {
      sql = query;
      return { all: async () => ({ results: [] }) };
    },
  };
  const response = await onRequestGet({ env: { DB: db } });
  const payload = await response.json();
  assert.equal(response.status, 200);
  assert.deepEqual(payload.offers, []);
  assert.match(sql, /p\.active = 1/);
  assert.match(sql, /al\.verification_status = 'verified'/);
  assert.match(sql, /al\.verification_status = 'pending' AND al\.affiliate_owner_confirmed = 1/);
  assert.match(sql, /datetime\(o\.expires_at\) > datetime\('now'\)/);
});
