"""Pesquisa feeds RSS públicos e extrai dados estruturados de páginas autorizadas."""
from __future__ import annotations
import hashlib, http.client, ipaddress, json, os, re, socket, time, unicodedata, urllib.error, urllib.parse, urllib.request, urllib.robotparser
import xml.etree.ElementTree as ET
from product_identity import identify_product
from datetime import datetime, timezone
from html import unescape
from urllib.parse import urlsplit

USER_AGENT = "CompraDeBoa-Garimpeiro/1.0 (+https://compradeboa.com)"
# Pelando documents public RSS feeds, but the GitHub Actions runner currently
# receives HTTP 403. Do not bypass that restriction; add feeds only if access is
# explicitly available in the execution environment.
# Feed RSS oferecido explicitamente pelo Derrubou na página da loja Mercado Livre.
# O coletor lê somente o feed; não abre páginas de oferta desse domínio.
DEFAULT_FEEDS = ["https://derrubou.com.br/feed/loja/mercado-livre.xml"]
EXCLUDED_SOURCE_TERMS = ("promobit",)
EXCLUDED_SOURCE_DOMAINS = ("promobit.com.br",)
DEFAULT_QUERIES = []  # Fontes diretas são coletadas por conectores próprios; Google News não é fonte de ofertas.
CATEGORY_TERMS = {
    "informatica": ("notebook", "laptop", "pc gamer", "computador", "monitor", "ssd", "memoria ram", "placa de video", "cabo usb", "cabo usb c", "cabo usb-c", "cabo lightning", "carregador", "adaptador usb", "hub usb", "teclado"),
    "celulares": ("celular", "smartphone", "iphone", "galaxy", "motorola", "xiaomi", "tablet"),
    "games": ("playstation", "ps5", "xbox", "nintendo", "controle", "jogo para videogame", "jogo de tabuleiro", "jogo de cartas", "o jogo"),
    "audio_video": ("smart tv", "soundbar", "fone", "fone de ouvido", "headphone", "headset", "microfone", "webcam", "caixa de som", "projetor"),
    "casa": ("blender", "liquidificador portátil", "caixa termica", "caixa térmica", "cooler", "air fryer", "fritadeira", "cafeteira", "aspirador", "liquidificador", "microondas", "geladeira", "fogao", "esponja", "microfibra", "pilha", "pilhas", "bateria recarregavel", "baterias recarregaveis", "xicaras", "xicara", "copo", "prato", "talher", "toalha", "lampada", "luminaria", "garrafa termica", "squeeze", "organizador", "papel toalha"),
    "eletrodomesticos": ("maquina de lavar", "lava e seca", "tv", "televisao", "ar condicionado", "ventilador"),
    "cozinha": ("panela", "jogo de panelas", "cafeteira", "air fryer", "fritadeira", "forno eletrico", "microondas", "liquidificador", "xicaras", "xicara", "copo", "prato", "talher", "maionese", "ketchup", "mostarda", "cafe", "azeite", "tempero", "molho"),
    "ferramentas": ("furadeira", "parafusadeira", "serra eletrica", "lavadora de alta pressao", "lixadeira", "esmerilhadeira", "serra tico tico", "chave de impacto"),
    "beleza": ("secador", "chapinha", "escova secadora", "barbeador", "aparador", "perfume", "skincare", "protetor solar", "serum", "john frieda", "shampoo", "shamp", "soro capilar", "condicionador", "hidratante", "creme facial"),
    "esporte": ("bicicleta", "esteira", "halter", "dumbbell", "tenis de corrida", "bola de futebol", "barbatana", "barbatanas"),
    "brinquedos": ("lego", "boneca", "hot wheels", "brinquedo", "playmobil", "quebra cabeca", "quebra-cabeca", "action figure", "figura de acao", "miniatura", "bluey", "barbie"),
    "pet": ("racao", "ração", "areia para gatos", "brinquedo para cachorro", "bebedouro pet"),
    "livros": ("livro", "livros", "livrinho", "livrinhos", "box de livros", "biblioteca estoica", "colecao de livros", "colecao aprenda com diversao", "minhas primeiras"),
    "papelaria": ("papel a4", "papel sulfite", "papel reciclado", "papel recicle", "papelaria", "lapiseira", "lapis", "caneta", "grafite hb", "caderno", "resma"),
    "infantil": ("babador", "bebe", "bebê", "fralda", "mamadeira", "chupeta", "cadeirinha infantil"),
    "moda": ("tenis", "tênis", "sapato", "mochila", "relogio", "relógio", "oculos", "óculos", "jaqueta", "camisa", "camiseta", "polo", "calca", "bermuda", "vestido", "roupa", "uniforme"),
}
DEAL_TERMS = ("oferta", "promocao", "promoção", "desconto", "cupom", "menor preco", "menor preço", "black friday", "oferta relampago", "oferta relâmpago", "imperdivel", "imperdível", "baixou", "por apenas")
EDITORIAL_TERMS = ("analise", "análise", "review", "unboxing", "vale a pena", "noticia", "notícia", "lancamento", "lançamento", "comparativo")
EDITORIAL_FORMAT_PATTERNS = (
    r"\bconfira\s+\d+\s+(?:ofertas?|produtos?|opcoes|opções|modelos?)\b",
    r"\b\d+\s+(?:ofertas?|produtos?)\s+(?:para|de|do|da)\b",
    r"\b(?:pontos?|dicas?)\s+para\s+(?:conferir|considerar|saber|escolher)\b",
    r"\bcomo\s+(?:escolher|comprar|saber|funciona)\b",
    r"\bguia\s+de\s+compra\b",
    r"\bantes\s+de\s+comprar\b",
    r"\bmelhores\s+(?:cartoes|cartões|produtos|ofertas|notebooks|celulares)\b",
    r"\btop\s+\d+\b",
)
SEARCH_RSS = "https://news.google.com/rss/search?q={query}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
MARKETPLACE_HOSTS = {
    "amazon": ("amazon.com.br", "www.amazon.com.br"),
    "mercado-livre": ("mercadolivre.com.br", "www.mercadolivre.com.br", "produto.mercadolivre.com.br"),
    "shopee": ("shopee.com.br", "www.shopee.com.br"),
}
PRICE_RE = re.compile(r"(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d{1,3}(?:\.\d{3})*,\d{2}|\d+\.\d{1,2}|\d+)")
CURRENCY_PRICE_RE = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+(?:[.,]\d{2})?|\d+)", re.I)
FALLBACK_PRICE_RE = re.compile(r"(?<![\w])(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+[.,]\d{2})(?![\w])")

class DiscoveryResult:
    def __init__(self):
        self.leads, self.observations, self.errors = [], [], []
        self.feeds_read = self.entries_seen = self.pages_fetched = self.pages_skipped = 0
        self.google_resolutions_attempted = self.google_resolutions_succeeded = 0


def normalize_text(value):
    value = unescape(str(value or "")).lower()
    value = unicodedata.normalize("NFKD", value)
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


def classify_category(value):
    normalized = normalize_text(value)
    for category, terms in CATEGORY_TERMS.items():
        for term in terms:
            normalized_term = normalize_text(term)
            # Termos curtos como "tv" precisam respeitar limites de palavra;
            # evita classificar códigos como CUPOM5000TVSSG como eletrodoméstico.
            if (re.search(r"\\b" + re.escape(normalized_term) + r"\\b", normalized)
                    if len(normalized_term) <= 2 else normalized_term in normalized):
                return category
    return "outros"


def score_lead(title, source="", detected_price=None, published_at=None):
    normalized = normalize_text(title)
    signals = []
    score = 0
    if any(normalize_text(term) in normalized for term in DEAL_TERMS):
        score += 35
        signals.append("termo_promocional")
    if any(normalize_text(term) in normalized for term in EDITORIAL_TERMS):
        score -= 20
        signals.append("conteudo_editorial")
    category = classify_category(normalized)
    if category != "outros":
        score += 15
        signals.append("produto_categorizavel")
    if has_specific_product_identity(title):
        score += 15
        signals.append("identidade_produto_especifica")
    if detected_price is not None:
        score += 15
        signals.append("preco_identificado_no_titulo")
    source_text = normalize_text(source)
    if any(domain in source_text for domain in ("gatry", "derrubou")):
        # A origem é uma listagem dedicada a promoções, não uma menção editorial.
        score += 30
        signals.append("fonte_direta_de_ofertas")
    elif any(domain in source_text for domain in ("pelando", "hardmob")):
        score += 15
        signals.append("fonte_comunidade_de_ofertas")
    age_hours = None
    if published_at:
        try:
            published = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
            age_hours = max(0.0, (datetime.now(timezone.utc) - published.astimezone(timezone.utc)).total_seconds() / 3600)
            if age_hours <= 24:
                score += 10
                signals.append("publicado_nas_ultimas_24h")
            elif age_hours > 168:
                score -= 15
                signals.append("resultado_antigo")
        except (ValueError, TypeError):
            pass
    return {"score": max(0, min(100, score)), "category": category, "signals": signals, "age_hours": round(age_hours, 1) if age_hours is not None else None}


def is_editorial_content(title, description=""):
    """Identifica matérias, guias e listas; não exige sinal promocional."""
    title_text = normalize_text(title)
    description_text = normalize_text(description)
    combined_text = title_text + " " + description_text
    return any(
        normalize_text(term) in title_text or normalize_text(term) in description_text
        for term in EDITORIAL_TERMS
    ) or any(re.search(pattern, combined_text) for pattern in EDITORIAL_FORMAT_PATTERNS)


def has_specific_product_identity(title):
    """Exige marca reconhecida, modelo identificável ou família inequívoca."""
    normalized = normalize_text(title)
    specific_families = (
        "ps5", "playstation 5", "xbox series", "nintendo switch",
        "iphone", "ipad", "galaxy", "airpods", "macbook", "thinkpad",
        "ideapad", "vivobook", "zenbook", "surface", "xps",
    )
    if any(normalize_text(item) in normalized for item in specific_families):
        return True

    identity = identify_product(title)
    if identity.get("brand") or identity.get("model_tokens"):
        return True

    # Linhas de processadores e placas de vídeo frequentemente separam
    # família e número do modelo em tokens distintos (ex.: RTX 5070, Core i5).
    model_patterns = (
        r"\b(?:rtx|gtx)\s*\d{3,4}(?:\s*(?:ti|super))?\b",
        r"\brx\s*\d{3,4}(?:\s*xt)?\b",
        r"\bcore\s*i[3579]\b",
        r"\bryzen\s*[3579]\b",
    )
    return any(re.search(pattern, normalized) for pattern in model_patterns)


def is_product_promotion_candidate(title, description="", source_is_deal_feed=False):
    """Exige produto físico identificável; cupons genéricos não viram leads de produto."""
    title_text = normalize_text(title)
    description_text = normalize_text(description)
    combined_text = title_text + " " + description_text
    coupon_only = (
        "cupom mercado livre" in title_text
        and re.search(r"\\boff\\s+em\\s+itens?\\s+selecionados\\b", combined_text)
    ) or re.search(r"\\b(?:voucher|vale presente|cashback)\\b", title_text)
    if coupon_only:
        return False
    category = classify_category(title_text)
    has_deal_signal = source_is_deal_feed or any(normalize_text(term) in title_text for term in DEAL_TERMS)
    has_editorial_signal = is_editorial_content(title, description)
    excluded_non_product_topics = (
        "carro", "carros", "automovel", "automoveis", "veiculo", "veiculos",
        "moto", "motocicleta", "tabela fipe", "mercado financeiro",
        "acao da bolsa", "acoes da bolsa", "criptomoeda", "bitcoin",
    )
    has_excluded_topic = any(
        normalize_text(term) in title_text or normalize_text(term) in description_text
        for term in excluded_non_product_topics
    )
    return category != "outros" and has_deal_signal and has_specific_product_identity(title) and not has_editorial_signal and not has_excluded_topic


def canonical_url(url):
    parsed = urlsplit(url)
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    ignored = ("utm_", "gclid", "fbclid", "ref", "ref_", "tag")
    kept = [(k, v) for k, v in query if not k.lower().startswith(ignored)]
    return urllib.parse.urlunsplit((parsed.scheme.lower(), (parsed.hostname or "").lower(), parsed.path.rstrip("/"), urllib.parse.urlencode(sorted(kept)), ""))

def host_allowed(host, allowed):
    host = (host or "").lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in allowed)

def public_host(host):
    try:
        return ipaddress.ip_address(host.strip("[]")).is_global
    except ValueError:
        try:
            addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            return bool(addresses) and all(ipaddress.ip_address(x[4][0]).is_global for x in addresses)
        except OSError:
            return False

def resolve_public_ip(host, port=443):
    """Resolve e valida o destino imediatamente antes da conexão TLS."""
    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise urllib.error.URLError("falha na resolução DNS") from exc
    addresses = list(dict.fromkeys(record[4][0] for record in records))
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise urllib.error.URLError("DNS resolveu para endereço não público")
    return addresses[0]


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Conecta ao IP já validado, mantendo Host e SNI no domínio original."""
    def connect(self):
        if self._tunnel_host:
            raise OSError("HTTPS tunneling não é permitido pelo coletor")
        address = resolve_public_ip(self.host, self.port)
        raw_socket = socket.create_connection((address, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)


class PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(
            PinnedHTTPSConnection, request,
            context=self._context,
        )


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed):
        super().__init__()
        self.allowed = allowed
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urlsplit(newurl)
        if p.scheme != "https" or not p.hostname or p.username or p.password or p.port not in (None, 443) or not host_allowed(p.hostname, self.allowed):
            raise urllib.error.URLError("redirect bloqueado por política de domínio/HTTPS")
        resolve_public_ip(p.hostname, p.port or 443)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def safe_fetch(url, allowed, timeout=12, max_bytes=2_000_000):
    p = urlsplit(url)
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.port not in (None, 443) or not host_allowed(p.hostname, allowed):
        raise ValueError("URL fora da allowlist HTTPS ou host não público")
    resolve_public_ip(p.hostname, p.port or 443)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), SafeRedirect(allowed), PinnedHTTPSHandler()
    )
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/rss+xml,application/xml"})
    with opener.open(req, timeout=timeout) as response:
        final = urlsplit(response.geturl())
        if final.scheme != "https" or not final.hostname or not host_allowed(final.hostname, allowed):
            raise ValueError("destino final fora da allowlist")
        data = response.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("resposta excede limite")
        return data, response.geturl()

def parse_brl_price(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(float(value), 2) if value > 0 else None
    if not isinstance(value, str):
        return None
    text = unescape(value).replace("\xa0", " ")

    # Preço com R$ tem precedência absoluta sobre números de modelo, RAM,
    # capacidade e especificações. Quando há preço antigo e atual, o último
    # valor monetário é o preço anunciado após o "por".
    currency_matches = list(CURRENCY_PRICE_RE.finditer(text))
    valid_currency_matches = []
    for match in currency_matches:
        before = text[max(0, match.start() - 18):match.start()]
        after = text[match.end():match.end() + 55]
        # Parcelas não são preço total do produto.
        if re.search(r"\b\d+\s*x\s*(?:de\s*)?$", before, re.I):
            continue
        # Desconto no frete/cupom não é preço do item.
        if re.match(r"\s*(?:de\s+)?desconto\s+no\s+frete", after, re.I):
            continue
        if re.match(r"\s+na\s+loja\s+e\s+ganhe", after, re.I):
            continue
        if re.search(r"\bcompre\s*$", before, re.I):
            continue
        if re.search(r"\b(?:frete|envio)\b", before[-35:], re.I):
            continue
        valid_currency_matches.append(match)
    if len(valid_currency_matches) > 1:
        last = valid_currency_matches[-1]
        before_last = text[max(0, last.start() - 35):last.start()]
        # Vários valores sem relação explícita "por R$" são ambíguos
        # (Pix, preço cheio, parcelamento ou frete); não escolher um deles.
        if not re.search(r"\bpor\s*$", before_last, re.I):
            return None
    raw = valid_currency_matches[-1].group(1) if valid_currency_matches else None
    if currency_matches and not valid_currency_matches:
        return None

    if raw is None:
        # Fallback conservador: valores decimais ou com separador de milhar.
        # Inteiros soltos (RTX 3050, 16 GB, 144 Hz) não são tratados como preço.
        fallback_matches = list(FALLBACK_PRICE_RE.finditer(text))
        fallback_matches = [
            match for match in fallback_matches
            if not re.search(
                r"\b(?:tela|display|polegadas?|hz|gb|tb|ml|litros?|watts?)\s*$",
                text[max(0, match.start() - 24):match.start()], re.I,
            )
            and not re.match(r"\s*(?:hz|gb|tb|ml|l|w|v)\b", text[match.end():match.end() + 12], re.I)
        ]
        if fallback_matches:
            raw = fallback_matches[-1].group(1)
        else:
            plain_price = re.search(r"\b(?:por|preco|preço|valor)\s+(\d{1,6})(?![\w])", text, re.I)
            if plain_price:
                raw = plain_price.group(1)
            elif re.fullmatch(r"\s*\d{1,6}\s*", text):
                raw = text.strip()
            else:
                return None

    if "," in raw:
        normalized = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
        normalized = raw.replace(".", "")
    else:
        normalized = raw
    try:
        price = float(normalized)
    except ValueError:
        return None
    return round(price, 2) if price > 0 else None
def walk_json(value):
    if isinstance(value, dict):
        yield value
        for child in value.values(): yield from walk_json(child)
    elif isinstance(value, list):
        for child in value: yield from walk_json(child)

def extract_jsonld_products(html):
    blocks = re.findall(r"""<script[^>]+type=["']application/ld\+json["'][^>]*>(.*?)</script>""", html, re.I | re.S)
    products = []
    for block in blocks:
        try: parsed = json.loads(unescape(block).strip())
        except (json.JSONDecodeError, TypeError): continue
        for node in walk_json(parsed):
            kind = node.get("@type", [])
            kinds = [kind] if isinstance(kind, str) else kind
            if any(str(x).lower() == "product" for x in kinds): products.append(node)
    return products

def marketplace_identity(url, product):
    p = urlsplit(url); host = (p.hostname or "").lower()
    market = next((m for m, hosts in MARKETPLACE_HOSTS.items() if any(host == h or host.endswith("." + h) for h in hosts)), None)
    if not market: return None
    path = urllib.parse.unquote(p.path); external_id = None
    if market == "amazon":
        m = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})(?:[/?]|$)", path, re.I)
        external_id = m.group(1).upper() if m else None
    elif market == "mercado-livre":
        # Em URLs de catálogo do Mercado Livre, /p/MLB... identifica o catálogo,
        # enquanto pdp_filters=item_id:MLB... identifica o anúncio/oferta exata.
        query = urllib.parse.parse_qs(p.query)
        filter_text = " ".join(query.get("pdp_filters", []))
        item_match = re.search(r"(?:^|[|,:])item_id\s*:\s*(MLB-?\d{6,})", filter_text, re.I)
        if not item_match:
            item_match = re.search(r"(?:^|[?&])item_id=(MLB-?\d{6,})", p.query, re.I)
        m = item_match or re.search(r"(MLB-?\d{6,})", path, re.I)
        external_id = m.group(1).replace("-", "").upper() if m else None
    else:
        m = re.search(r"-i\.\d+\.(\d+)(?:[/?]|$)", path) or re.search(r"/product/\d+/(\d+)(?:[/?]|$)", path)
        external_id = m.group(1) if m else None
    if not external_id:
        sku = product.get("sku") or product.get("productID")
        if isinstance(sku, (str, int)):
            sku = str(sku).strip()
            patterns = {"amazon": r"[A-Z0-9]{10}", "mercado-livre": r"MLB\d{6,}", "shopee": r"\d{5,}"}
            if re.fullmatch(patterns[market], sku, re.I): external_id = sku.upper() if market != "shopee" else sku
    return (market, external_id) if external_id else None

def product_observation(product, page_url, source):
    """Cria observação somente com evidência estruturada e explícita de uma oferta ativa."""
    raw_offers = product.get("offers", [])
    offers = raw_offers if isinstance(raw_offers, list) else [raw_offers] if isinstance(raw_offers, dict) else []
    verified_offers = []
    for candidate_offer in offers:
        if not isinstance(candidate_offer, dict):
            continue
        currency = str(candidate_offer.get("priceCurrency") or "").upper()
        availability_raw = str(candidate_offer.get("availability") or "").strip().lower()
        availability_token = re.split(r"[/#]", availability_raw)[-1]
        price = parse_brl_price(candidate_offer.get("price") or candidate_offer.get("lowPrice"))
        if currency == "BRL" and availability_token == "instock" and price:
            verified_offers.append((candidate_offer, price))
    # Preço no título, descrição ou no próprio Product não comprova uma oferta.
    # Sem Offer explícita em BRL e estoque confirmado, o item continua apenas como lead.
    if not verified_offers:
        return None
    offer, price = verified_offers[0]

    identity = None
    product_url = None
    for candidate in (offer.get("url"), product.get("url"), page_url):
        if isinstance(candidate, dict):
            candidate = candidate.get("@id") or candidate.get("url")
        if not isinstance(candidate, str) or not candidate.startswith("https://"):
            continue
        candidate_identity = marketplace_identity(candidate, product)
        if candidate_identity:
            product_url, identity = candidate, candidate_identity
            break
    if not identity:
        return None
    market, external_id = identity
    title = str(product.get("name") or "").strip()
    if not title:
        return None
    availability = "in_stock"
    image = product.get("image")
    if isinstance(image, list): image = next((x for x in image if isinstance(x, str)), None)
    if isinstance(image, dict): image = image.get("url")
    if not isinstance(image, str) or not image.startswith("https://"): image = None
    aggregate = product.get("aggregateRating") if isinstance(product.get("aggregateRating"), dict) else {}
    try:
        rating = float(aggregate.get("ratingValue")) if aggregate.get("ratingValue") is not None else None
        if rating is not None and not 0 <= rating <= 5: rating = None
    except (TypeError, ValueError):
        rating = None
    category = str(product.get("category") or classify_category(title))[:100] or None
    return {
        "marketplace": market, "external_id": external_id, "title": title[:500],
        "price": price, "reference_price": None, "shipping_price": None, "coupon_discount": 0,
        "availability": availability, "source": source[:80],
        "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "image_url": image, "category": category,
        "category_label": None, "product_rating": rating, "product_url": product_url,
    }

def clean_feed_text(value):
    value = unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def feed_entries(xml_data):
    """Lê RSS/Atom; se o documento estiver malformado, recupera entradas válidas isoladamente."""
    raw = xml_data.decode("utf-8", errors="replace") if isinstance(xml_data, bytes) else str(xml_data)
    root = None
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        # Um único item truncado/malformado não deve descartar todos os demais.
        # Os fragmentos são analisados isoladamente, sem buscar URLs nem executar conteúdo.
        pass

    rss_items = root.findall(".//item") if root is not None else []
    atom_ns = {"a": "http://www.w3.org/2005/Atom"}
    atom_items = root.findall(".//a:entry", atom_ns) if root is not None else []
    if root is None:
        namespace_declarations = " ".join(re.findall(r'xmlns(?::[\w.-]+)?=["\'][^"\']+["\']', raw[:raw.find(">") + 1]))
        wrapper = "<rss " + namespace_declarations + ">"
        closing = "</rss>"
        fragments = re.findall(r"<item\b[^>]*>.*?</item\s*>", raw, flags=re.I | re.S)
        for fragment in fragments:
            try:
                node = ET.fromstring(wrapper + fragment + closing)
                rss_items.extend(node.findall(".//item"))
            except ET.ParseError:
                continue
        atom_fragments = re.findall(r"<(?:[\w.-]+:)?entry\b[^>]*>.*?</(?:[\w.-]+:)?entry\s*>", raw, flags=re.I | re.S)
        for fragment in atom_fragments:
            try:
                node = ET.fromstring(wrapper + fragment + closing)
                atom_items.extend(node.findall(".//a:entry", atom_ns))
            except ET.ParseError:
                continue

    entries = []
    for item in rss_items:
        title, link = item.findtext("title") or "", item.findtext("link") or ""
        description = item.findtext("description") or item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or ""
        src = item.find("source")
        if title and link:
            published = item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date")
            published_at = None
            if published:
                try:
                    from email.utils import parsedate_to_datetime
                    published_at = parsedate_to_datetime(published).astimezone(timezone.utc).isoformat()
                except (TypeError, ValueError, OverflowError):
                    published_at = None
            entries.append({
                "title": clean_feed_text(title)[:500],
                "description": clean_feed_text(description)[:2000],
                "url": link.strip(),
                "source": clean_feed_text(src.text if src is not None and src.text else "rss")[:120],
                "published_at": published_at,
            })
    for entry in atom_items:
        title = entry.findtext("a:title", default="", namespaces=atom_ns)
        node = entry.find("a:link", atom_ns)
        link = node.get("href", "") if node is not None else ""
        description = entry.findtext("a:summary", default="", namespaces=atom_ns) or entry.findtext("a:content", default="", namespaces=atom_ns)
        if title and link:
            published = entry.findtext("a:published", default="", namespaces=atom_ns) or entry.findtext("a:updated", default="", namespaces=atom_ns)
            entries.append({
                "title": clean_feed_text(title)[:500],
                "description": clean_feed_text(description)[:2000],
                "url": link.strip(),
                "source": "atom",
                "published_at": published or None,
            })
    return entries
def unwrap_google(url):
    p = urlsplit(url)
    if p.hostname and p.hostname.endswith("news.google.com"):
        target = urllib.parse.parse_qs(p.query).get("url", [None])[0]
        if target and target.startswith("https://"): return target
    return url

def parse_google_batch_response(raw):
    """Extrai a URL de publisher da resposta batchexecute sem avaliar JavaScript."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    start = text.find("[")
    if start < 0:
        return None
    try:
        rows = json.loads(text[start:])
    except (json.JSONDecodeError, TypeError):
        return None
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, list) or len(row) < 3 or row[0] != "wrb.fr":
            continue
        try:
            payload = json.loads(row[2]) if isinstance(row[2], str) else row[2]
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(payload, list) and len(payload) >= 2 and payload[0] == "garturlres":
            target = payload[1]
            parsed = urlsplit(target) if isinstance(target, str) else None
            if parsed and parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password:
                return target
    return None


def resolve_google_news_url(url, timeout=15):
    """Resolve o publisher via RPC público não documentado do Google News.

    Não acessa o conteúdo do publisher. Usa somente a página do artigo para
    obter assinatura/timestamp e o endpoint batchexecute para resolver a URL.
    Resolução é limitada pelo chamador e falhas/rate limits deixam o lead intacto.
    """
    parsed = urlsplit(url)
    if not parsed.hostname or not parsed.hostname.endswith("news.google.com"):
        return url
    match = re.search(r"/(?:rss/)?articles/([^/?#]+)", parsed.path)
    if not match:
        return None
    article_id = match.group(1)
    try:
        page, _ = safe_fetch(url, {"news.google.com"}, timeout=timeout, max_bytes=1_500_000)
    except Exception:
        return None
    html = page.decode("utf-8", errors="replace")
    signature = re.search(r'data-n-a-sg="([^"]+)"', html)
    timestamp = re.search(r'data-n-a-ts="(\d+)"', html)
    if not signature or not timestamp:
        return None
    inner = [
        "garturlreq",
        [["X", "X", ["X", "X"], None, None, 1, 1, "BR:pt-419", None, 1,
          None, None, None, None, None, 0, 1], "X", "X", 1, [1, 1, 1],
         1, 1, None, 0, 0, None, 0],
        article_id, int(timestamp.group(1)), signature.group(1),
    ]
    form = urllib.parse.urlencode({
        "f.req": json.dumps([[["Fbv4je", json.dumps(inner, separators=(",", ":")), None, "generic"]]], separators=(",", ":"))
    }).encode("utf-8")
    endpoint = "https://news.google.com/_/DotsSplashUi/data/batchexecute"
    request = urllib.request.Request(
        endpoint, data=form, method="POST",
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
            "Accept": "*/*",
            "Origin": "https://news.google.com",
            "Referer": url,
        },
    )
    try:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), SafeRedirect({"news.google.com"}), PinnedHTTPSHandler()
        )
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(512_000)
        return parse_google_batch_response(raw)
    except Exception:
        return None

_ROBOTS_CACHE = {}

def robots_allowed(url, allowed, timeout=12):
    """Consulta robots.txt antes de buscar a página de produto; falha fechada em erro."""
    host = (urlsplit(url).hostname or "").lower()
    if not host_allowed(host, allowed):
        return False
    robots_url = "https://" + host + "/robots.txt"
    if robots_url not in _ROBOTS_CACHE:
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(robots_url)
        try:
            raw, _ = safe_fetch(robots_url, {host}, timeout=timeout, max_bytes=256_000)
            parser.parse(raw.decode("utf-8", errors="replace").splitlines())
            _ROBOTS_CACHE[robots_url] = parser
        except urllib.error.HTTPError as exc:
            _ROBOTS_CACHE[robots_url] = True if exc.code == 404 else False
        except Exception:
            _ROBOTS_CACHE[robots_url] = False
    policy = _ROBOTS_CACHE[robots_url]
    if policy is True:
        return True
    if policy is False:
        return False
    return policy.can_fetch(USER_AGENT, url)

def fetch_feed_data(feed, feed_allowed, timeout=12):
    """Retry único e limitado para 429/5xx, respeitando Retry-After quando disponível."""
    for attempt in range(2):
        try:
            return safe_fetch(feed, feed_allowed, timeout)
        except urllib.error.HTTPError as exc:
            if attempt or (exc.code != 429 and exc.code not in (500, 502, 503, 504)):
                raise
            retry_after = None
            try:
                retry_after = float(exc.headers.get("Retry-After", ""))
            except (TypeError, ValueError, AttributeError):
                retry_after = None
            time.sleep(min(3.0, max(1.0, retry_after if retry_after is not None else 1.5)))
    raise urllib.error.URLError("feed indisponível após retry limitado")


def feed_marketplace_hint(feed_url):
    """Extrai a loja somente de um feed por loja explicitamente identificado."""
    path = urlsplit(str(feed_url or "")).path.lower()
    match = re.fullmatch(r"/feed/loja/([a-z0-9-]+)\.xml", path)
    if not match:
        return None
    return {
        "amazon": "amazon",
        "mercado-livre": "mercado-livre",
        "shopee": "shopee",
    }.get(match.group(1))


def search_feed_url(query):
    query = str(query or "").strip()
    if not re.search(r"\bwhen:\d+[hdw]?", query, re.I):
        query += " when:7d"
    return SEARCH_RSS.format(query=urllib.parse.quote_plus(query))


def discover(queries=None, extra_feeds=None, allowed_domains=None, max_entries=40, timeout=12, max_google_resolutions=8, rotation_seed=0):
    if isinstance(max_entries, bool) or not isinstance(max_entries, int) or not 1 <= max_entries <= 200:
        raise ValueError("max_entries precisa estar entre 1 e 200")
    if isinstance(max_google_resolutions, bool) or not isinstance(max_google_resolutions, int) or not 0 <= max_google_resolutions <= max_entries:
        raise ValueError("max_google_resolutions precisa estar entre 0 e max_entries")
    result = DiscoveryResult()
    allowed = {d.lower().strip().lstrip(".") for d in (allowed_domains or set()) if d.strip()}
    feeds = [search_feed_url(q) for q in (queries or DEFAULT_QUERIES)] + DEFAULT_FEEDS + (extra_feeds or [])
    feed_batches = []

    # Lê todas as fontes antes de selecionar leads para evitar que a primeira
    # consulta monopolize o limite e esconda categorias das consultas seguintes.
    for feed in feeds:
        try:
            parsed_feed = urlsplit(feed)
            feed_host = (parsed_feed.hostname or "").lower()
            if parsed_feed.scheme != "https" or not feed_host:
                raise ValueError("feed precisa usar HTTPS")
            feed_allowed = {"news.google.com", "www.google.com", "google.com"} if feed_host.endswith("google.com") else {feed_host}
            data, _ = fetch_feed_data(feed, feed_allowed, timeout)
            marketplace_hint = feed_marketplace_hint(feed)
            is_dedicated_deal_feed = feed_host == "derrubou.com.br" and marketplace_hint is not None
            entries = [
                entry for entry in feed_entries(data)
                if not any(term in normalize_text(entry.get("source", "")) for term in EXCLUDED_SOURCE_TERMS)
                and is_product_promotion_candidate(
                    entry.get("title", ""),
                    entry.get("description", ""),
                    source_is_deal_feed=is_dedicated_deal_feed,
                )
            ]
            if is_dedicated_deal_feed:
                for entry in entries:
                    entry["source"] = "Derrubou"
                    entry["marketplace_hint"] = marketplace_hint
            result.feeds_read += 1
            entries.sort(
                key=lambda item: (
                    score_lead(item["title"] + " " + item.get("description", ""), item.get("source", ""), parse_brl_price(item["title"]) or parse_brl_price(item.get("description", "")), item.get("published_at"))["score"],
                    item.get("published_at") or "",
                ),
                reverse=True,
            )
            feed_batches.append(entries[:max_entries])
        except Exception as exc:
            result.errors.append(f"feed: {type(exc).__name__}: {str(exc)[:160]}")

    # Round-robin: uma oportunidade por feed antes de consumir a segunda da mesma fonte.
    ordered_entries = []
    for position in range(max_entries):
        for batch in feed_batches:
            if position < len(batch):
                ordered_entries.append(batch[position])
                if len(ordered_entries) >= max_entries:
                    break
        if len(ordered_entries) >= max_entries:
            break

    google_indexes = [
        index for index, entry in enumerate(ordered_entries)
        if (urlsplit(unwrap_google(entry["url"])).hostname or "").endswith("news.google.com")
    ]
    if isinstance(rotation_seed, bool) or not isinstance(rotation_seed, int) or rotation_seed < 0:
        raise ValueError("rotation_seed precisa ser inteiro não negativo")
    selected_google_indexes = set()
    if google_indexes and max_google_resolutions:
        offset = (rotation_seed * max_google_resolutions) % len(google_indexes)
        selected_google_indexes = {
            google_indexes[(offset + position) % len(google_indexes)]
            for position in range(min(max_google_resolutions, len(google_indexes)))
        }

    seen, product_keys = set(), set()
    resolutions_attempted = resolutions_succeeded = 0
    for entry_index, entry in enumerate(ordered_entries):
        target = unwrap_google(entry["url"])
        if entry_index in selected_google_indexes:
            if resolutions_attempted:
                time.sleep(0.5)
            resolutions_attempted += 1
            resolved = resolve_google_news_url(target, timeout)
            if resolved:
                target = resolved
                resolutions_succeeded += 1
        dedupe_key = canonical_url(target)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        result.entries_seen += 1
        p = urlsplit(target)
        if p.hostname and any(p.hostname == domain or p.hostname.endswith("." + domain) for domain in EXCLUDED_SOURCE_DOMAINS):
            result.pages_skipped += 1
            continue
        combined_text = entry["title"] + " " + entry.get("description", "")
        detected_price = parse_brl_price(entry["title"]) or parse_brl_price(entry.get("description", ""))
        ranking = score_lead(combined_text, entry.get("source", ""), detected_price, entry.get("published_at"))
        lead = {
            "lead_id": hashlib.sha256(dedupe_key.encode("utf-8")).hexdigest(),
            "title": entry["title"][:500], "description": entry.get("description", "")[:2000], "url": target,
            "source": entry["source"][:120], "domain": (p.hostname or "").lower(),
            "detected_price": detected_price, "published_at": entry.get("published_at"),
            "category": ranking["category"], "discovery_score": ranking["score"],
            "signals": ranking["signals"], "age_hours": ranking["age_hours"],
            "marketplace_hint": entry.get("marketplace_hint"),
            "status": "lead_only",
        }
        if p.hostname and p.hostname.endswith("news.google.com"):
            result.pages_skipped += 1
            lead["status"] = "google_news_link_unresolved"
            result.leads.append(lead)
            continue
        if not allowed or not host_allowed(p.hostname or "", allowed):
            result.pages_skipped += 1
            result.leads.append(lead)
            continue
        if not robots_allowed(target, allowed, timeout):
            result.pages_skipped += 1
            lead["status"] = "blocked_by_robots"
            result.leads.append(lead)
            continue
        try:
            raw, final_url = safe_fetch(target, allowed, timeout)
            final_host = (urlsplit(final_url).hostname or "").lower()
            if not host_allowed(final_host, allowed):
                raise ValueError("página de destino não pertence à allowlist configurada")
            result.pages_fetched += 1
            html = raw.decode("utf-8", errors="replace")
            for product in extract_jsonld_products(html):
                obs = product_observation(product, final_url, "rss:" + (urlsplit(final_url).hostname or "source"))
                if obs:
                    key = (obs["marketplace"], obs["external_id"])
                    if key not in product_keys:
                        product_keys.add(key)
                        result.observations.append(obs)
                    identity = identify_product(obs["title"], obs["marketplace"], obs["external_id"])
                    lead["status"] = "structured_product_found"
                    lead["product"] = {
                        **{k: obs[k] for k in ("marketplace", "external_id", "title", "price", "product_url")},
                        "brand": identity["brand"],
                        "model_tokens": identity["model_tokens"],
                        "variant_tokens": identity["variant_tokens"],
                        "identity_key": identity["identity_key"],
                        "model_variant_key": identity["model_variant_key"],
                        "identity_basis": identity["identity_basis"],
                        "auto_merge_safe": identity["auto_merge_safe"],
                    }
                    break
            else:
                lead["status"] = "page_without_supported_product_data"
        except Exception as exc:
            result.errors.append(f"page {p.hostname}: {type(exc).__name__}: {str(exc)[:120]}")
            lead["status"] = "fetch_failed_or_blocked"
        result.leads.append(lead)

    result.google_resolutions_attempted = resolutions_attempted
    result.google_resolutions_succeeded = resolutions_succeeded
    result.leads.sort(key=lambda item: (item.get("discovery_score", 0), item.get("published_at") or ""), reverse=True)
    return result

def env_config():
    queries = [x.strip() for x in os.getenv("GARIMPEIRO_SEARCH_QUERIES", "").splitlines() if x.strip()]
    feeds = [x.strip() for x in os.getenv("GARIMPEIRO_EXTRA_FEEDS", "").splitlines() if x.strip()]
    domains = {x.strip().lower() for x in os.getenv("GARIMPEIRO_ALLOWED_DOMAINS", "").split(",") if x.strip()}
    return queries or DEFAULT_QUERIES, feeds, domains
