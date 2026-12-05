import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/expire-offers.js";

function request(token = "secret") {
  return new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/expire-offers", {
    method: "POST",
    headers: token ? { authorization: `Bearer ${token}` } : {},
  });
}

test("expiration endpoint requires admin authorization", async () => {
  const response = await onRequestPost({ request: request("wrong"), env: { ADMIN_TOKEN: "secret", DB: {} } });
  assert.equal(response.status, 401);
});

test("expiration endpoint requires D1 binding", async () => {
  const response = await onRequestPost({ request: request(), env: { ADMIN_TOKEN: "secret" } });
  assert.equal(response.status, 503);
});

test("expiration compares normalized timestamps and reports affected rows", async () => {
  let sql = "";
  const db = {
    prepare(query) {
      sql = query;
      return { run: async () => ({ meta: { changes: 3 } }) };
    },
  };
  const response = await onRequestPost({ request: request(), env: { ADMIN_TOKEN: "secret", DB: db } });
  const payload = await response.json();
  assert.equal(response.status, 200);
  assert.equal(payload.expired, 3);
  assert.match(sql, /datetime\(expires_at\) <= datetime\('now'\)/);
  assert.match(sql, /status = 'published'/);
});
