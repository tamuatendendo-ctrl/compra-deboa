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


def telegram_send(bot_token, chat_id, text, image_url=None):
    base = f"https://api.telegram.org/bot{bot_token}/"

    def send(endpoint, payload):
        data = urllib.parse.urlencode(payload).encode("utf-8")
        req = urllib.request.Request(base + endpoint, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not result.get("ok"):
            raise RuntimeError("Telegram API não confirmou o envio")
        return str(result["result"]["message_id"])

    # Alguns marketplaces bloqueiam o download da imagem pelo Telegram.
    # A falha do sendPhoto não pode impedir a publicação do texto da oferta.
    if image_url and image_url.startswith("https://"):
        try:
            return send("sendPhoto", {
                "chat_id": chat_id, "photo": image_url,
                "caption": text[:1024], "parse_mode": "HTML"
            })
        except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError) as exc:
            print(f"Imagem indisponível no Telegram; enviando texto: {exc}", file=sys.stderr)

    return send("sendMessage", {
        "chat_id": chat_id, "text": text[:4096],
        "parse_mode": "HTML", "disable_web_page_preview": False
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
