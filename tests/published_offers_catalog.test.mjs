import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const root = new URL("../", import.meta.url);
const html = readFileSync(new URL("index.html", root), "utf8");
const loader = readFileSync(new URL("published-offers.js", root), "utf8");

test("homepage loads published offers before catalog enhancement scripts", () => {
  const loaderAt = html.indexOf('src="published-offers.js?');
  const searchAt = html.indexOf('src="search.js?');
  const shareAt = html.indexOf('src="share-products.js?');
  const trackingAt = html.indexOf('src="affiliate-tracking.js?');
  assert.ok(loaderAt >= 0, "published offers loader is included");
  assert.ok(loaderAt < searchAt && searchAt < shareAt && shareAt < trackingAt);
});

test("published offer loader reads public API and builds affiliate catalog cards", () => {
  assert.match(loader, /fetch\("\/api\/offers"/);
  assert.match(loader, /offer\.affiliate_url/);
  assert.match(loader, /offer\.offer_id/);
  assert.match(loader, /offer\.image_url/);
  assert.match(loader, /offer\.current_price/);
  assert.match(loader, /className = "offer-card catalog-product"/);
  assert.match(loader, /className = "button button-yellow offer-button"/);
  assert.match(loader, /rel = "noopener noreferrer sponsored"/);
  assert.match(loader, /existing\.has\(id\)/);
});

test("catalog keeps its static products when the public offers API fails", () => {
  assert.match(loader, /O catálogo estático continua disponível/);
  assert.match(loader, /console\.warn/);
});
