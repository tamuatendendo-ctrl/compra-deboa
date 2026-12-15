import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet } from "../functions/api/admin/offers.js";

function request(url, token = "secret") {
  return new Request(url, { headers: token ? { authorization: `Bearer ${token}` } : {} });
}

test("admin offers endpoint rejects missing or invalid authorization", async () => {
  const response = await onRequestGet({
    request: request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/offers", ""),
    env: { ADMIN_TOKEN: "secret", DB: {} },
  });
  assert.equal(response.status, 401);
});

test("admin offers endpoint validates status and limit", async () => {
  const env = { ADMIN_TOKEN: "secret", DB: {} };
  const badStatus = await onRequestGet({
    request: request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/offers?status=unknown"),
    env,
  });
  assert.equal(badStatus.status, 400);
  const badLimit = await onRequestGet({
    request: request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/offers?limit=101"),
    env,
  });
  assert.equal(badLimit.status, 400);
});

test("admin offers endpoint returns read-only cursor-paginated records", async () => {
  let bindings;
  let sql;
  const env = {
    ADMIN_TOKEN: "secret",
    DB: {
      prepare(query) {
        sql = query;
        return {
          bind(...args) {
            bindings = args;
            return {
              all: async () => ({
                results: [
                  { offer_id: "auto:a", validation_json: '{"reasons":["historico_insuficiente"]}', status: "candidate" },
                  { offer_id: "auto:b", validation_json: "{}", status: "approved" },
                  { offer_id: "auto:c", validation_json: "{}", status: "candidate" },
                ],
              }),
            };
          },
        };
      },
    },
  };
  const response = await onRequestGet({
    request: request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/offers?status=candidate&after_offer_id=auto%3A0&limit=2&q=sony"),
    env,
  });
  const payload = await response.json();
  assert.equal(response.status, 200);
  assert.equal(payload.count, 2);
  assert.equal(payload.has_more, true);
  assert.equal(payload.next_cursor, "auto:b");
  assert.equal(payload.read_only, true);
  assert.deepEqual(payload.offers[0].validation.reasons, ["historico_insuficiente"]);
  assert.deepEqual(bindings, ["candidate", "candidate", "auto:0", "sony", "sony", 3]);
  assert.match(sql, /ORDER BY o\.offer_id ASC/);
});
