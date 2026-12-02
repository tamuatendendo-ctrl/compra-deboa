"""Coleta conservadora de ofertas públicas do Gatry; não acessa marketplaces."""
from __future__ import annotations
import hashlib
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from discovery_engine import USER_AGENT, parse_brl_price, robots_allowed, safe_fetch, normalize_text, score_lead, classify_category, is_editorial_content, has_specific_product_identity

BASE = "https://gatry.com"
LISTING = BASE + "/promocoes"
ALLOWED = {"gatry.com"}

class _AnchorParser(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.anchors = []
        self.current = None
        self.line_offsets = [0]
        self.line_offsets.extend(match.end() for match in re.finditer("\\n", source))

    def _offset(self):
        line, column = self.getpos()
        return self.line_offsets[line - 1] + column

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        href = attrs.get("href", "")
        if tag.lower() == "a" and href.startswith("/promocoes/"):
            self.current = {"href": href, "text": "", "start": self._offset()}

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += " " + data

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self.current is not None:
            self.current["end"] = self._offset() + 4
            self.anchors.append(self.current)
            self.current = None

def _plain(html):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()

def collect_gatry(timeout=15):
    """Retorna leads sem abrir links externos. Falha fechada se robots ou fetch falharem."""
    if not robots_allowed(LISTING, ALLOWED, timeout):
        return [], ["gatry: robots.txt não autorizou ou não pôde ser verificado"]
    try:
        raw, final_url = safe_fetch(LISTING, ALLOWED, timeout=timeout, max_bytes=3_000_000)
    except Exception as exc:
        return [], [f"gatry: {type(exc).__name__}: {str(exc)[:140]}"]
    html = raw.decode("utf-8", errors="replace")
    parser = _AnchorParser(html)
    parser.feed(html)
    leads, seen = [], set()
    for anchor_index, anchor in enumerate(parser.anchors):
        href = urljoin(final_url, anchor["href"])
        parsed = urlsplit(href)
        if parsed.hostname != "gatry.com" or not parsed.path.startswith("/promocoes/"):
            continue
        if href in seen:
            continue
        seen.add(href)
        # Captura somente o trecho após o título e antes do próximo anúncio.
        # Usar uma janela anterior mistura preços/lojas de cards vizinhos.
        pos = html.find(anchor["href"])
        anchor_end = html.find("</a>", pos) if pos >= 0 else -1
        next_pos = html.find('href="/promocoes/', anchor_end + 4) if anchor_end >= 0 else -1
        if anchor_end < 0:
            continue
        context_html = html[anchor_end + 4:next_pos if next_pos >= 0 else min(len(html), anchor_end + 1800)]
        context = _plain(context_html)
        title = _plain(anchor["text"])[:500]
        if len(title) < 8:
            continue
        currency_match = re.search(r"R\$\s*([0-9.]+(?:,[0-9]{2})?)", context, re.I)
        price = parse_brl_price(currency_match.group(0)) if currency_match else None
        if (price is None or is_editorial_content(title, context)
                or classify_category(title) == "outros"
                or not has_specific_product_identity(title)):
            continue
        normalized = normalize_text(context)
        marketplace = next((m for m, terms in (
            ("amazon", ("amazon",)), ("shopee", ("shopee",)),
            ("mercado-livre", ("mercado livre", "mercadolivre")),
        ) if any(t in normalized for t in terms)), None)
        ranking = score_lead(title, "gatry.com", price)
        lead_id = hashlib.sha256(href.encode("utf-8")).hexdigest()
        leads.append({
            "lead_id": lead_id, "title": title, "description": "",
            "url": href, "source": "gatry.com", "domain": "gatry.com",
            "detected_price": price, "published_at": None,
            "category": classify_category(title), "discovery_score": ranking["score"],
            "signals": ranking["signals"], "age_hours": None,
            "status": "lead_only",
            "auxiliary_source": True,
            "marketplace_hint": marketplace,
            "note": "Oferta identificada no Gatry; localizar e validar anúncio exato no marketplace antes de monetizar.",
        })
    return leads, []
