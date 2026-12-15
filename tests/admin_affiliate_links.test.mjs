import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet } from "../functions/api/admin/affiliate-links.js";

const request = (url, token = "secret") => new Request(url, {
  headers: token ? { authorization: `Bearer ${token}` } : {},
});

test("pending affiliate links require admin authorization", async () => {
  const response = await onRequestGet({ request: request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/affiliate-links", "wrong"), env: { ADMIN_TOKEN: "secret", DB: {} } });
  assert.equal(response.status, 401);
});

test("pending affiliate links validate cursor and limit", async () => {
  const db = { prepare() { throw new Error("database should not be queried"); } };
  const invalidCursor = await onRequestGet({ request: request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/affiliate-links?after_id=-1"), env: { ADMIN_TOKEN: "secret", DB: db } });
  const invalidLimit = await onRequestGet({ request: request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/affiliate-links?limit=501"), env: { ADMIN_TOKEN: "secret", DB: db } });
  const invalidMarketplace = await onRequestGet({ request: request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/affiliate-links?marketplace=unknown"), env: { ADMIN_TOKEN: "secret", DB: db } });
  assert.equal(invalidCursor.status, 400);
  assert.equal(invalidLimit.status, 400);
  assert.equal(invalidMarketplace.status, 400);
});

test("pending affiliate links return stable cursor pagination", async () => {
  let sql = "";
  let values = [];
  const db = {
    prepare(query) {
      if (query.includes("verification_status = 'pending'")) sql = query;
      const all = async () => ({ results: query.includes("verification_status = 'pending'") ? [
        { id: 11, product_key: "shopee:11111" },
        { id: 12, product_key: "shopee:22222" },
        { id: 13, product_key: "shopee:33333" },
      ] : [] });
      return { all, bind(...args) {
        if (query.includes("verification_status = 'pending'")) values = args;
        return { all };
      } };
    },
  };
  const response = await onRequestGet({ request: request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/affiliate-links?after_id=10&limit=2&marketplace=shopee&q=fone"), env: { ADMIN_TOKEN: "secret", DB: db } });
  const payload = await response.json();
  assert.equal(response.status, 200);
  assert.equal(payload.count, 2);
  assert.equal(payload.next_cursor, 12);
  assert.equal(payload.has_more, true);
  assert.equal(payload.pending[1].id, 12);
  assert.deepEqual(values, [10, "shopee", "shopee", "fone", "fone", 3]);
  assert.match(sql, /al\.id > \?/);
  assert.match(sql, /ORDER BY al\.id ASC/);
});
