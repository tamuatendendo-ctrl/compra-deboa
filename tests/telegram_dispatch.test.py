"""Smoke tests do formatador/transportador são executados pelo unittest."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import telegram_dispatch


class TelegramDispatchTests(unittest.TestCase):
    def test_money_brl_format(self):
        self.assertEqual(telegram_dispatch.money(1194.99), "R$ 1.194,99")

    def test_money_invalid(self):
        self.assertEqual(telegram_dispatch.money(None), "Preço sob consulta")


if __name__ == "__main__":
    unittest.main()
