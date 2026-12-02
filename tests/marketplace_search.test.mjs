import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet } from "../functions/api/admin/marketplace-search.js";

const url = "https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/marketplace-search";
const headers = { authorization: "Bearer secret" };
const env = { ADMIN_TOKEN: "secret" };

test("marketplace search is restricted to authenticated Preview", async () => {
  let response = await onRequestGet({
    request: new Request("https://compradeboa.com/api/admin/marketplace-search?q=notebook", { headers }),
    env,
  });
  assert.equal(response.status, 403);
  response = await onRequestGet({ request: new Request(url + "?q=notebook"), env });
  assert.equal(response.status, 401);
});

test("marketplace search validates query and limit before calling provider", async () => {
  const originalFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => { calls++; throw new Error("unexpected"); };
  try {
    let response = await onRequestGet({ request: new Request(url + "?q=ab", { headers }), env });
    assert.equal(response.status, 400);
    assert.equal((await response.json()).error, "invalid_query");
    response = await onRequestGet({ request: new Request(url + "?q=notebook&limit=50", { headers }), env });
    assert.equal(response.status, 400);
    assert.equal((await response.json()).error, "invalid_limit");
    assert.equal(calls, 0);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("marketplace search normalizes valid Mercado Livre candidates", async () => {
  const originalFetch = globalThis.fetch;
  let requested = "";
  globalThis.fetch = async (input, options) => {
    requested = String(input);
    assert.equal(options.headers.accept, "application/json");
    return new Response(JSON.stringify({
      paging: { total: 2, limit: 10 },
      results: [
        {
          id: "MLB1234567890", title: "Notebook Modelo X", price: 2499.9, original_price: 2999.9,
          currency_id: "BRL", permalink: "https://www.mercadolivre.com.br/notebook/p/MLB1234567890",
          thumbnail: "https://http2.mlstatic.com/D_NQ_NP_123.webp",
          seller: { id: 123, nickname: "loja_teste" }, condition: "new",
          available_quantity: 5, shipping: { free_shipping: true }, official_store_name: "Loja Oficial",
        },
        {
          id: "MLB1234567891", title: "Notebook Modelo Y", price: null, original_price: null,
          permalink: "https://www.mercadolivre.com.br/notebook/p/MLB1234567891",
          seller: {}, available_quantity: null,
        },
        { id: "invalid", title: "Ignorar", price: 1, permalink: "https://evil.example/item" },
      ],
    }), { status: 200, headers: { "content-type": "application/json" } });
  };
  try {
    const response = await onRequestGet({
      request: new Request(url + "?q=notebook%20modelo&limit=10", { headers }),
      env,
    });
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.match(requested, /^https:\/\/api\.mercadolibre\.com\/sites\/MLB\/search\?/);
    assert.equal(new URL(requested).searchParams.get("q"), "notebook modelo");
    assert.equal(body.count, 2);
    assert.equal(body.items[0].id, "MLB1234567890");
    assert.equal(body.items[0].seller_name, "loja_teste");
    assert.equal(body.items[0].free_shipping, true);
    assert.equal(body.items[1].price, null);
    assert.equal(body.items[1].original_price, null);
    assert.equal(body.items[1].available_quantity, null);
    assert.equal(body.affiliate_link_required, true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("marketplace search reports provider failures without exposing response body", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response("private provider detail", { status: 403 });
  try {
    const response = await onRequestGet({
      request: new Request(url + "?q=notebook", { headers }),
      env,
    });
    const body = await response.json();
    assert.equal(response.status, 502);
    assert.equal(body.error, "mercado_livre_search_unavailable");
    assert.equal(body.provider_status, 403);
    assert.equal(body.detail, undefined);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
