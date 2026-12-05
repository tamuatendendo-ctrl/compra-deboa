import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import telegram_dispatch


class TelegramDispatchTests(unittest.TestCase):
    def test_money_brl_format(self):
        self.assertEqual(telegram_dispatch.money(1194.99), "R$ 1.194,99")

    def test_money_invalid(self):
        self.assertEqual(telegram_dispatch.money(None), "Preço sob consulta")

    def test_send_photo_uploads_file_as_multipart(self):
        fake_response = MagicMock()
        fake_response.read.return_value = b'{"ok":true,"result":{"message_id":123}}'
        fake_response.__enter__.return_value = fake_response
        with patch.object(telegram_dispatch, "download_product_image", return_value=(b"\xff\xd8\xfffake", "image/jpeg")):
            with patch.object(telegram_dispatch.urllib.request, "urlopen", return_value=fake_response) as mocked:
                message_id = telegram_dispatch.telegram_send("token", "chat", "<b>Oferta</b>", "https://images.example.com/item.jpg")
        self.assertEqual(message_id, "123")
        request = mocked.call_args.args[0]
        self.assertIn("multipart/form-data", request.headers["Content-type"])
        self.assertIn(b'name="photo"; filename="produto.jpg"', request.data)
        self.assertIn(b"fake", request.data)

    def test_upload_falls_back_to_telegram_url_and_still_sends_photo(self):
        first = MagicMock()
        first.__enter__.return_value = first
        first.read.return_value = b'{"ok":false,"description":"bad upload"}'
        second = MagicMock()
        second.__enter__.return_value = second
        second.read.return_value = b'{"ok":true,"result":{"message_id":789}}'
        with patch.object(telegram_dispatch, "download_product_image", side_effect=ValueError("unsupported format")):
            with patch.object(telegram_dispatch.urllib.request, "urlopen", side_effect=[RuntimeError("upload failed"), second]) as mocked:
                message_id = telegram_dispatch.telegram_send("token", "chat", "Oferta", "https://images.example.com/item.webp")
        self.assertEqual(message_id, "789")
        self.assertEqual(mocked.call_count, 1)
        self.assertIn(b'name="photo"', mocked.call_args.args[0].data)
        self.assertIn(b"https://images.example.com/item.webp", mocked.call_args.args[0].data)

    def test_missing_image_never_sends_text(self):
        with patch.object(telegram_dispatch.urllib.request, "urlopen") as mocked:
            with self.assertRaisesRegex(RuntimeError, "não possui imagem"):
                telegram_dispatch.telegram_send("token", "chat", "Oferta", None)
        mocked.assert_not_called()



if __name__ == "__main__":
    unittest.main()
