import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet } from "../functions/api/admin/session/status.js";

const encoder = new TextEncoder();
async function hash(value) {
  const bytes = await crypto.subtle.digest("SHA-256", encoder.encode(value));
  return [...new Uint8Array(bytes)].map(byte => byte.toString(16).padStart(2, "0")).join("");
}
function request(cookie) {
  return new Request("https://preview.compra-deboa.pages.dev/api/admin/session/status", {
    headers: cookie ? { cookie: "garimpeiro_session=" + cookie } : {},
  });
}
test("session status rejects requests without the session cookie", async () => {
  const response = await onRequestGet({ request: request(""), env: { ADMIN_TOKEN: "secret", DB: {} } });
  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { authenticated: false });
});
test("session status accepts a valid, unexpired HttpOnly session cookie", async () => {
  const session = "a".repeat(64);
  const expectedHash = await hash(session);
  let queriedSql = "";
  const DB = {
    prepare(sql) {
      queriedSql = sql;
      return { bind(value) { assert.equal(value, expectedHash); return { first: async () => ({ session_hash: expectedHash }) }; } };
    },
  };
  const response = await onRequestGet({ request: request(session), env: { ADMIN_TOKEN: "secret", DB } });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { authenticated: true });
  assert.match(queriedSql, /expires_at > datetime\('now'\)/);
});
test("session status rejects expired or unknown sessions", async () => {
  const DB = { prepare() { return { bind() { return { first: async () => null }; } }; } };
  const response = await onRequestGet({ request: request("b".repeat(64)), env: { ADMIN_TOKEN: "secret", DB } });
  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { authenticated: false });
});
