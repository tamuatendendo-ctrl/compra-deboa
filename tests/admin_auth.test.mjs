import test from "node:test";
import assert from "node:assert/strict";
import { adminTokenAuthorized, adminTokenMatches, normalizedAdminToken } from "../lib/admin_auth.js";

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

test("admin token accepts the Garimpeiro-specific Cloudflare binding", () => {
  const request = new Request("https://preview.compra-deboa.pages.dev/api/admin/offers", {
    headers: { authorization: "Bearer workflow-secret" },
  });
  const env = { GARIMPEIRO_ADMIN_TOKEN: " workflow-secret " };
  assert.equal(adminTokenAuthorized(request, env), true);
  assert.equal(adminTokenMatches("workflow-secret", env), true);
  assert.equal(normalizedAdminToken(env), "workflow-secret");
});

test("admin token accepts either configured binding without weakening fail-closed behavior", () => {
  const request = new Request("https://preview.compra-deboa.pages.dev/api/admin/offers", {
    headers: { authorization: "Bearer workflow-secret" },
  });
  assert.equal(adminTokenAuthorized(request, {
    ADMIN_TOKEN: "different-secret",
    GARIMPEIRO_ADMIN_TOKEN: "workflow-secret",
  }), true);
  assert.equal(adminTokenAuthorized(request, {
    ADMIN_TOKEN: "different-secret",
    GARIMPEIRO_ADMIN_TOKEN: " ",
  }), false);
});
