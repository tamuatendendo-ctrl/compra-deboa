import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import telegram_dispatch


class TelegramDispatchTests(unittest.TestCase):
    def test_money_brl_format(self):
        self.assertEqual(telegram_dispatch.money(1194.99), "R$ 1.194,99")

    def test_money_invalid(self):
        self.assertEqual(telegram_dispatch.money(None), "Preço sob consulta")


    def test_send_photo_uploads_file_as_multipart(self):
        from unittest.mock import patch, MagicMock
        fake_response = MagicMock()
        fake_response.read.return_value = b'{"ok":true,"result":{"message_id":123}}'
        fake_response.__enter__.return_value = fake_response
        with patch.object(telegram_dispatch, "download_product_image", return_value=(b"\\xff\\xd8\\xfffake", "image/jpeg")), \\
             patch.object(telegram_dispatch.urllib.request, "urlopen", return_value=fake_response) as mocked:
            message_id = telegram_dispatch.telegram_send("token", "chat", "<b>Oferta</b>", "https://images.example.com/item.jpg")
        self.assertEqual(message_id, "123")
        request = mocked.call_args.args[0]
        self.assertIn("multipart/form-data", request.headers["Content-type"])
        self.assertIn(b'name="photo"; filename="produto.jpg"', request.data)
        self.assertIn(b"fake", request.data)

    def test_send_text_without_link_preview_when_image_fails(self):
        from unittest.mock import patch, MagicMock
        fake_response = MagicMock()
        fake_response.read.return_value = b'{"ok":true,"result":{"message_id":456}}'
        fake_response.__enter__.return_value = fake_response
        with patch.object(telegram_dispatch, "download_product_image", side_effect=ValueError("bad image")), \\
             patch.object(telegram_dispatch.urllib.request, "urlopen", return_value=fake_response) as mocked:
            message_id = telegram_dispatch.telegram_send("token", "chat", "Oferta", "https://images.example.com/item.jpg")
        self.assertEqual(message_id, "456")
        request = mocked.call_args.args[0]
        self.assertIn(b'"is_disabled": true', request.data)
        self.assertIn(b'name="text"', request.data)


if __name__ == "__main__":
    unittest.main()
