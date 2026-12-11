import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet } from "../functions/api/offers.js";

test("public catalog includes published offers with no expiry", async () => {
  let query = "";
  const rows = [{ offer_id: "offer-no-expiry", expires_at: null }];
  const DB = { prepare(sql) { query = sql; return { all: async () => ({ results: rows }) }; } };
  const response = await onRequestGet({ env: { DB } });
  const payload = await response.json();
  assert.equal(response.status, 200);
  assert.deepEqual(payload.offers, rows);
  assert.match(query, /o\.expires_at IS NULL OR datetime\(o\.expires_at\) > datetime\('now'\)/);
});
