#!/usr/bin/env python3
"""Envia ao Telegram as ofertas publicadas no site e ainda não distribuídas."""
import html
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def request_json(url, token, method="GET", payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "CompraDeBoa-TelegramDispatcher/1.0",
    })
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


def money(value):
    try:
        return "R$ " + f"{float(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return "Preço sob consulta"


def _public_image_url(image_url):
    """Accept only public HTTPS image URLs; reject local/private targets."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit

    parsed = urlsplit(str(image_url or ""))
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("URL da imagem precisa ser HTTPS pública")
    host = parsed.hostname
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except OSError as exc:
        raise ValueError(f"Não foi possível resolver o host da imagem: {exc}") from exc
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError("Host da imagem não é público")
    return parsed


def download_product_image(image_url):
    """Download and normalize supported web image formats to Telegram-ready JPEG."""
    import io
    from PIL import Image
    from urllib.parse import urlsplit

    _public_image_url(image_url)
    request = urllib.request.Request(str(image_url), headers={
        "User-Agent": "Mozilla/5.0 (compatible; CompraDeBoa/1.0)",
        "Accept": "image/avif,image/webp,image/jpeg,image/png,*/*;q=0.8",
    })
    with urllib.request.urlopen(request, timeout=20) as response:
        final = urlsplit(response.geturl())
        if final.scheme != "https" or not final.hostname:
            raise ValueError("Redirecionamento de imagem inseguro")
        _public_image_url(response.geturl())
        content_type = response.headers.get_content_type().lower()
        if not content_type.startswith("image/"):
            raise ValueError(f"URL não retornou uma imagem: {content_type}")
        data = response.read(10 * 1024 * 1024 + 1)
    if not data or len(data) > 10 * 1024 * 1024:
        raise ValueError("Imagem vazia ou maior que 10 MB")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            if image.width < 1 or image.height < 1:
                raise ValueError("Dimensões de imagem inválidas")
            if image.mode not in ("RGB", "L"):
                if "A" in image.getbands():
                    background = Image.new("RGB", image.size, "white")
                    background.paste(image, mask=image.getchannel("A"))
                    image = background
                else:
                    image = image.convert("RGB")
            elif image.mode == "L":
                image = image.convert("RGB")
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=90, optimize=True)
            jpeg = output.getvalue()
    except Exception as exc:
        raise ValueError(f"Não foi possível converter a imagem ({content_type}): {exc}") from exc
    if len(jpeg) > 10 * 1024 * 1024:
        raise ValueError("Imagem convertida excede 10 MB")
    return jpeg, "image/jpeg"


def telegram_send(bot_token, chat_id, text, image_url=None):
    base = f"https://api.telegram.org/bot{bot_token}/"

    def send_form(endpoint, fields, file_data=None, content_type=None):
        boundary = "----CompraDeBoaTelegramBoundary7MA4YWxk"
        separator = b"\r\n"
        chunks = []
        for key, value in fields.items():
            chunks.append(
                b"--" + boundary.encode("ascii") + separator
                + f'Content-Disposition: form-data; name="{key}"'.encode("utf-8")
                + separator + separator + str(value).encode("utf-8") + separator
            )
        if file_data is not None:
            filename = "produto.jpg" if content_type == "image/jpeg" else "produto.png"
            chunks.append(
                b"--" + boundary.encode("ascii") + separator
                + f'Content-Disposition: form-data; name="photo"; filename="{filename}"'.encode("utf-8")
                + separator + f"Content-Type: {content_type}".encode("ascii")
                + separator + separator
            )
            chunks.append(file_data + separator)
        chunks.append(b"--" + boundary.encode("ascii") + b"--" + separator)
        body = b"".join(chunks)
        req = urllib.request.Request(
            base + endpoint, data=body, method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
        )
        with urllib.request.urlopen(req, timeout=35) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not result.get("ok"):
            raise RuntimeError("Telegram API não confirmou o envio")
        return str(result["result"]["message_id"])
    if image_url:
        try:
            image_data, image_type = download_product_image(image_url)
            return send_form("sendPhoto", {
                "chat_id": chat_id, "caption": text[:1024], "parse_mode": "HTML"
            }, image_data, image_type)
        except Exception as exc:
            raise RuntimeError(f"Envio com imagem obrigatório falhou: {exc}") from exc

    return send_form("sendMessage", {
        "chat_id": chat_id, "text": text[:4096],
        "parse_mode": "HTML", "link_preview_options": json.dumps({"is_disabled": True})
    })


def main():
    api = os.environ["GARIMPEIRO_API_URL"].rstrip("/")
    admin_token = os.environ["GARIMPEIRO_ADMIN_TOKEN"]
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    if not api.startswith("https://") or not (api.endswith(".compra-deboa.pages.dev") or api == "https://compradeboa.com"):
        raise RuntimeError("GARIMPEIRO_API_URL precisa ser HTTPS no domínio Compra de Boa")
    queue = request_json(api + "/api/admin/telegram-queue?limit=20", admin_token)
    deliveries = queue.get("deliveries", [])
    sent = 0
    for item in deliveries:
        title = html.escape(str(item.get("title") or "Oferta Compra de Boa"))
        marketplace = html.escape(str(item.get("marketplace") or "").replace("-", " ").title())
        current = money(item.get("current_price"))
        reference = money(item.get("reference_price"))
        discount = item.get("discount_percent")
        discount_line = f"\n🔥 <b>{float(discount):.0f}% OFF</b>" if discount is not None else ""
        product_url = str(item.get("product_url") or "https://compradeboa.com/")
        affiliate_url = str(item.get("affiliate_url") or "")
        message = (
            f"🛍️ <b>{title}</b>\n\n"
            f"💰 <b>{current}</b>"
            + (f"  <s>{reference}</s>" if item.get("reference_price") else "")
            + discount_line
            + f"\n🏪 {marketplace}\n\n"
            + f'👉 <a href="{html.escape(affiliate_url, quote=True)}">Ver oferta</a>'
            + f'  |  <a href="https://compradeboa.com/#catalogo">Ver no Compra de Boa</a>'
        )
        try:
            message_id = telegram_send(bot_token, chat_id, message, item.get("image_url"))
            request_json(api + "/api/admin/telegram-queue", admin_token, "POST", {
                "offer_id": item["offer_id"], "telegram_message_id": message_id,
            })
            sent += 1
        except Exception as exc:
            print(f"Falha ao enviar {item.get('offer_id')}: {exc}", file=sys.stderr)
            raise
    print(f"Telegram: {sent} oferta(s) enviada(s); {len(deliveries)} na fila consultada.")


if __name__ == "__main__":
    main()
