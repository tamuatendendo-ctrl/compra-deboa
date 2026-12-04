import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/evaluate-offers.js";

const makeRequest = (token = "secret") => new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/evaluate-offers", {
  method: "POST",
  headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
  body: "{}",
});

test("evaluation requires admin authorization", async () => {
  const response = await onRequestPost({ request: makeRequest("wrong"), env: { ADMIN_TOKEN: "secret", DB: {} } });
  assert.equal(response.status, 401);
});

test("evaluation requires D1 binding", async () => {
  const response = await onRequestPost({ request: makeRequest(), env: { ADMIN_TOKEN: "secret" } });
  assert.equal(response.status, 503);
});

test("evaluation excludes inactive products and safely returns an empty batch", async () => {
  let sql = "";
  const db = {
    prepare(query) {
      sql = query;
      return { bind: () => ({ all: async () => ({ results: [] }) }) };
    },
  };
  const response = await onRequestPost({ request: makeRequest(), env: { ADMIN_TOKEN: "secret", DB: db } });
  const payload = await response.json();
  assert.equal(response.status, 200);
  assert.equal(payload.evaluated, 0);
  assert.equal(payload.published, 0);
  assert.match(sql, /p\.active = 1/);
});

test("reevaluation never overwrites a manually approved offer", async () => {
  const { readFile } = await import("node:fs/promises");
  const source = await readFile(new URL("../functions/api/admin/evaluate-offers.js", import.meta.url), "utf8");
  assert.match(source, /WHERE offers\.status IN \('candidate', 'pending_affiliate'\)/);
  assert.doesNotMatch(source, /WHERE offers\.status IN \('candidate', 'pending_affiliate', 'approved'\)/);
});
