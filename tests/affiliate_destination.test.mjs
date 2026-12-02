import test from "node:test";
import assert from "node:assert/strict";
import { destinationId } from "../functions/api/admin/verify-affiliate.js";

test("extracts exact Amazon ASIN from supported product paths", () => {
  assert.equal(destinationId("amazon", "https://www.amazon.com.br/dp/B0ABC12345"), "B0ABC12345");
  assert.equal(destinationId("amazon", "https://amazon.com.br/gp/product/B0ABC12345"), "B0ABC12345");
});

test("extracts Mercado Livre item ID", () => {
  assert.equal(destinationId("mercado-livre", "https://produto.mercadolivre.com.br/MLB-1234567890-titulo"), "MLB1234567890");
});

test("extracts Shopee item ID from supported paths", () => {
  assert.equal(destinationId("shopee", "https://shopee.com.br/product/12345/67890"), "67890");
  assert.equal(destinationId("shopee", "https://shopee.com.br/produto-i.12345.67890"), "67890");
});

test("rejects unsupported hosts, HTTP and malformed encoded paths", () => {
  assert.equal(destinationId("amazon", "https://evil.example/dp/B0ABC12345"), null);
  assert.equal(destinationId("amazon", "http://amazon.com.br/dp/B0ABC12345"), null);
  assert.equal(destinationId("shopee", "https://shopee.com.br/%E0%A4%A"), null);
});

test("rejects unsupported marketplace", () => {
  assert.equal(destinationId("magalu", "https://magalu.com.br/123"), null);
});
