/* Carrega no catálogo as ofertas publicadas pelo Garimpeiro. */
(() => {
  "use strict";
  const grid = document.querySelector(".catalog-grid");
  if (!grid) return;

  const money = (value) => new Intl.NumberFormat("pt-BR", {
    style: "currency", currency: "BRL"
  }).format(Number(value) || 0);

  const marketplaceNames = {
    amazon: "Amazon",
    shopee: "Shopee",
    "mercado-livre": "Mercado Livre"
  };

  function categoryValue(offer) {
    const raw = String(offer.category || offer.category_label || "").trim();
    return raw || "dia-a-dia";
  }

  function safeHttps(value) {
    try {
      const url = new URL(String(value || ""));
      return url.protocol === "https:" && !url.username && !url.password ? url.href : "";
    } catch {
      return "";
    }
  }

  function makeCard(offer) {
    const affiliateUrl = safeHttps(offer.affiliate_url);
    if (!affiliateUrl || !offer.offer_id || !offer.title) return null;

    const card = document.createElement("article");
    card.className = "offer-card catalog-product";
    card.dataset.offerId = String(offer.offer_id);
    card.dataset.categories = categoryValue(offer);
    card.dataset.store = String(offer.marketplace || "");

    const visual = document.createElement("div");
    visual.className = "product-image-area";
    visual.setAttribute("aria-label", "Foto de " + offer.title);
    const image = document.createElement("img");
    image.className = "real-product-image";
    image.src = safeHttps(offer.image_url) || "/images/logo-compra-de-boa.svg";
    image.alt = "Foto de " + offer.title;
    image.loading = "lazy";
    image.referrerPolicy = "no-referrer";
    visual.appendChild(image);

    const discount = Number(offer.discount_percent);
    if (Number.isFinite(discount) && discount > 0) {
      const badge = document.createElement("span");
      badge.className = "offer-discount";
      badge.textContent = Math.round(discount) + "% OFF";
      visual.appendChild(badge);
    }

    const info = document.createElement("div");
    info.className = "offer-info";
    const title = document.createElement("h3");
    title.textContent = offer.title;
    info.appendChild(title);

    if (Number(offer.rating) > 0) {
      const rating = document.createElement("div");
      rating.className = "offer-rating";
      rating.textContent = "★ " + Number(offer.rating).toLocaleString("pt-BR", {
        minimumFractionDigits: 1, maximumFractionDigits: 1
      }) + "/5";
      info.appendChild(rating);
    }

    const price = document.createElement("div");
    price.className = "offer-price";
    if (Number(offer.reference_price) > Number(offer.current_price)) {
      const reference = document.createElement("del");
      reference.textContent = money(offer.reference_price);
      price.appendChild(reference);
    }
    const current = document.createElement("strong");
    current.textContent = money(offer.current_price);
    price.appendChild(current);
    info.appendChild(price);

    const disclaimer = document.createElement("p");
    disclaimer.className = "offer-disclaimer";
    const marketplace = marketplaceNames[offer.marketplace] || "loja parceira";
    disclaimer.textContent = "Preço e disponibilidade podem mudar. Confira as condições no " + marketplace + ".";
    info.appendChild(disclaimer);

    const button = document.createElement("a");
    button.className = "button button-yellow offer-button";
    button.href = affiliateUrl;
    button.target = "_blank";
    button.rel = "noopener noreferrer sponsored";
    button.textContent = "Ver oferta na " + marketplace + " ↗";
    info.appendChild(button);

    card.append(visual, info);
    return card;
  }

  async function loadPublishedOffers() {
    try {
      const response = await fetch("/api/offers", {
        method: "GET",
        headers: { "Accept": "application/json" },
        cache: "no-store"
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const payload = await response.json();
      const offers = Array.isArray(payload.offers) ? payload.offers : [];
      const existing = new Set(
        [...grid.querySelectorAll("[data-offer-id]")].map(card => card.dataset.offerId)
      );
      const fragment = document.createDocumentFragment();
      let added = 0;
      for (const offer of offers) {
        const id = String(offer.offer_id || "");
        if (!id || existing.has(id)) continue;
        const card = makeCard(offer);
        if (!card) continue;
        fragment.appendChild(card);
        existing.add(id);
        added++;
      }
      if (added) grid.appendChild(fragment);
    } catch (error) {
      // O catálogo estático continua disponível se a API estiver temporariamente fora.
      console.warn("Não foi possível carregar as ofertas publicadas:", error);
    }
  }

  loadPublishedOffers();
})();
