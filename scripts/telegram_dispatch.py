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
    """Fetch virtually any common product-image format and normalize to JPEG."""
    import io
    from PIL import Image, ImageOps
    from urllib.parse import urlsplit

    if not image_url:
        raise ValueError("Produto sem URL de imagem")
    _public_image_url(image_url)
    request = urllib.request.Request(str(image_url), headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
        "Referer": "https://www.google.com/",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        final_url = response.geturl()
        final = urlsplit(final_url)
        if final.scheme != "https" or not final.hostname:
            raise ValueError("Redirecionamento de imagem inseguro")
        _public_image_url(final_url)
        content_type = response.headers.get_content_type().lower()
        data = response.read(25 * 1024 * 1024 + 1)
    if not data or len(data) > 25 * 1024 * 1024:
        raise ValueError("Imagem vazia ou acima de 25 MB")

    # SVG precisa ser rasterizado antes de abrir com Pillow.
    if "svg" in content_type or data.lstrip().startswith(b"<svg") or b"<svg" in data[:2048]:
        import cairosvg
        data = cairosvg.svg2png(bytestring=data, output_width=1600, output_height=1600)

    # Formatos adicionais que o Pillow não habilita por padrão.
    try:
        import pillow_avif  # noqa: F401
    except ImportError:
        pass
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass

    try:
        with Image.open(io.BytesIO(data)) as source:
            source.seek(0)  # primeira imagem de GIF/WEBP/TIFF animado
            image = ImageOps.exif_transpose(source.copy())
            image.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
            if "A" in image.getbands():
                rgba = image.convert("RGBA")
                background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                background.alpha_composite(rgba)
                image = background.convert("RGB")
            else:
                image = image.convert("RGB")

            # Telegram photo limit: create a compact JPEG while preserving detail.
            for quality in (92, 88, 84, 80, 75, 70):
                output = io.BytesIO()
                image.save(output, format="JPEG", quality=quality, optimize=True, progressive=True)
                jpeg = output.getvalue()
                if len(jpeg) <= 9 * 1024 * 1024:
                    return jpeg, "image/jpeg"
            raise ValueError("Imagem excede o limite do Telegram mesmo após compressão")
    except Exception as exc:
        raise ValueError(f"Formato/conteúdo da imagem não pôde ser convertido ({content_type}): {exc}") from exc


def telegram_send(bot_token, chat_id, text, image_url=None):
    if not image_url:
        raise RuntimeError("Envio bloqueado: a oferta não possui imagem de produto")
    base = f"https://api.telegram.org/bot{bot_token}/"

    def send_photo(fields, file_data=None):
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
            chunks.append(
                b"--" + boundary.encode("ascii") + separator
                + b'Content-Disposition: form-data; name="photo"; filename="produto.jpg"'
                + separator + b"Content-Type: image/jpeg" + separator + separator
                + file_data + separator
            )
        chunks.append(b"--" + boundary.encode("ascii") + b"--" + separator)
        req = urllib.request.Request(
            base + "sendPhoto", data=b"".join(chunks), method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                detail = json.loads(raw).get("description", raw)
            except Exception:
                detail = raw or str(exc)
            raise RuntimeError(f"Telegram HTTP {exc.code}: {detail}") from exc
        try:
            result = json.loads(raw)
        except Exception as exc:
            raise RuntimeError(f"Resposta inválida do Telegram: {raw[:300]}") from exc
        if not result.get("ok"):
            raise RuntimeError("Telegram recusou a foto: " + str(result.get("description", "erro desconhecido")))
        return str(result["result"]["message_id"])

    # Strategy 1: download, decode/convert any supported image format, upload as JPEG.
    conversion_error = None
    try:
        image_data, _ = download_product_image(image_url)
        return send_photo({
            "chat_id": chat_id, "caption": text[:1024], "parse_mode": "HTML"
        }, image_data)
    except Exception as exc:
        conversion_error = exc
        print(f"Conversão/upload da imagem falhou; tentando URL diretamente no Telegram: {exc}", file=sys.stderr)

    # Strategy 2: let Telegram fetch the original URL, preserving the photo.
    # Never downgrade to a text-only message.
    try:
        return send_photo({
            "chat_id": chat_id, "photo": image_url,
            "caption": text[:1024], "parse_mode": "HTML"
        })
    except Exception as direct_error:
        raise RuntimeError(
            f"Não foi possível entregar a foto por upload nem por URL. "
            f"Conversão: {conversion_error}; URL: {direct_error}"
        ) from direct_error


def main():
    api = os.environ["GARIMPEIRO_API_URL"].rstrip("/")
    admin_token = os.environ["GARIMPEIRO_ADMIN_TOKEN"]
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    if not api.startswith("https://") or not (api.endswith(".compra-deboa.pages.dev") or api == "https://compradeboa.com"):
        raise RuntimeError("GARIMPEIRO_API_URL precisa ser HTTPS no domínio Compra de Boa")
    offer_id = os.environ.get("GARIMPEIRO_OFFER_ID", "").strip()
    queue_url = api + "/api/admin/telegram-queue?limit=20"
    if offer_id:
        queue_url += "&" + urllib.parse.urlencode({"offer_id": offer_id})
    queue = request_json(queue_url, admin_token)
    deliveries = queue.get("deliveries", [])
    sent = 0
    failed = 0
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
            failed += 1
            error = str(exc)[:1000]
            print(f"Falha ao enviar {item.get('offer_id')}: {error}", file=sys.stderr)
            try:
                request_json(api + "/api/admin/telegram-queue", admin_token, "POST", {
                    "offer_id": item["offer_id"], "error": error,
                })
            except Exception as record_error:
                print(
                    f"Não foi possível registrar a falha de {item.get('offer_id')}: {record_error}",
                    file=sys.stderr,
                )
            # Uma oferta problemática não pode interromper as próximas da fila.
            continue
    print(
        f"Telegram: {sent} enviada(s), {failed} com falha; "
        f"{len(deliveries)} oferta(s) consultada(s)."
    )
    if offer_id and sent != 1:
        raise RuntimeError(f"Reenvio direcionado não foi confirmado: oferta={offer_id}, enviadas={sent}, falhas={failed}, encontradas={len(deliveries)}")


if __name__ == "__main__":
    main()
