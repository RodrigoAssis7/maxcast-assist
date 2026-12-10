import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import unittest
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from app.ui.main import MainWindow
from app.client.ipc import EventoIPC


class TestSessoesUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow()

    def tearDown(self):
        self.window.close()

    def evento(self, tipo, identificador):
        self.window.processar_evento_ipc(
            EventoIPC(tipo, identificador)
        )

    def test_duas_sessoes_criam_duas_abas(self):
        self.evento("connected", 111)
        self.evento("connected", 222)
        self.assertEqual(self.window.session_tabs.count(), 2)

    def test_evento_duplicado_nao_cria_aba(self):
        self.evento("connected", 111)
        self.evento("connected", 111)
        self.assertEqual(self.window.session_tabs.count(), 1)

    def test_encerrar_uma_sessao_preserva_outra(self):
        self.evento("connected", 111)
        self.evento("connected", 222)
        self.evento("disconnected", 111)
        self.assertEqual(self.window.session_tabs.count(), 1)
        self.assertIn(222, self.window.sessoes_ativas)
        self.assertNotIn(111, self.window.sessoes_ativas)


if __name__ == "__main__":
    unittest.main()
