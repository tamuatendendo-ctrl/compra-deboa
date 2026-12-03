import test from "node:test";
import assert from "node:assert/strict";
import { adminTokenAuthorized, normalizedAdminToken } from "../lib/admin_auth.js";

test("admin token comparison tolerates surrounding whitespace in the configured secret", () => {
  const request = new Request("https://preview.compra-deboa.pages.dev/api/admin/offers", {
    headers: { authorization: "Bearer secret-value" },
  });
  assert.equal(adminTokenAuthorized(request, { ADMIN_TOKEN: "  secret-value\n" }), true);
});

test("admin token comparison rejects a different token", () => {
  const request = new Request("https://preview.compra-deboa.pages.dev/api/admin/offers", {
    headers: { authorization: "Bearer wrong-value" },
  });
  assert.equal(adminTokenAuthorized(request, { ADMIN_TOKEN: "secret-value" }), false);
});

test("admin token comparison fails closed when the secret is missing or blank", () => {
  const request = new Request("https://preview.compra-deboa.pages.dev/api/admin/offers", {
    headers: { authorization: "Bearer secret-value" },
  });
  assert.equal(adminTokenAuthorized(request, {}), false);
  assert.equal(adminTokenAuthorized(request, { ADMIN_TOKEN: "   " }), false);
  assert.equal(normalizedAdminToken({ ADMIN_TOKEN: "  secret-value  " }), "secret-value");
});
