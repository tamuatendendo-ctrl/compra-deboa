import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/telegram-resend.js";

const url = "https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/telegram-resend";
function makeDb() {
  const updates = [];
  return {
    updates,
    prepare(sql) {
      return {
        bind(...args) {
          return {
            first: async () => sql.includes("SELECT offer_id,status FROM offers")
              ? { offer_id: "offer-1", status: "published" }
              : { status: "sent", attempts: 1 },
            run: async () => { updates.push({ sql, args }); return { meta: { changes: 1 } }; },
          };
        },
      };
    },
  };
}
function request() {
  return new Request(url, {
    method: "POST",
    headers: { authorization: "Bearer secret", "content-type": "application/json" },
    body: JSON.stringify({ offer_id: "offer-1" }),
  });
}

test("reenvio exige disparo do workflow e envia o ID específico", async () => {
  const db = makeDb();
  const originalFetch = globalThis.fetch;
  let dispatch;
  globalThis.fetch = async (target, options) => {
    dispatch = { target, options, body: JSON.parse(options.body) };
    return new Response(null, { status: 204 });
  };
  try {
    const response = await onRequestPost({
      request: request(),
      env: { ADMIN_TOKEN: "secret", GARIMPEIRO_GITHUB_TOKEN: "github-token", DB: db },
    });
    const data = await response.json();
    assert.equal(response.status, 200);
    assert.equal(data.telegram_triggered, true);
    assert.equal(data.dispatch_scope, "single_offer");
    assert.deepEqual(dispatch.body, { ref: "main", inputs: { offer_id: "offer-1" } });
    assert.match(db.updates[0].sql, /status='pending'/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("reenvio não informa sucesso quando o GitHub rejeita o dispatch", async () => {
  const db = makeDb();
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response("forbidden", { status: 403 });
  try {
    const response = await onRequestPost({
      request: request(),
      env: { ADMIN_TOKEN: "secret", GARIMPEIRO_GITHUB_TOKEN: "github-token", DB: db },
    });
    const data = await response.json();
    assert.equal(response.status, 502);
    assert.equal(data.telegram_queued, true);
    assert.equal(data.telegram_triggered, false);
    assert.equal(data.site_unchanged, true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("sem token GitHub mantém na fila, mas não confirma disparo", async () => {
  const db = makeDb();
  const response = await onRequestPost({
    request: request(),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  const data = await response.json();
  assert.equal(response.status, 503);
  assert.equal(data.telegram_queued, true);
  assert.equal(data.telegram_triggered, false);
});
