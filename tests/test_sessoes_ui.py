import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
from pathlib import Path
from app.data.atendimentos import BancoAtendimentos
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
        self.tempdir = tempfile.TemporaryDirectory()
        caminho = Path(self.tempdir.name) / "teste.db"
        banco = BancoAtendimentos(caminho)

        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow(banco_atendimentos=banco)

    def tearDown(self):
        self.window.close()
        self.tempdir.cleanup()

    def evento(self, tipo, identificador):
        self.window.processar_evento_ipc(
            EventoIPC(tipo, identificador)
        )

    def test_duas_sessoes_criam_duas_abas(self):
        self.evento("connected", 111)
        self.evento("connected", 222)
        self.assertEqual(self.window.barra_sessoes.quantidade(), 2)

    def test_evento_duplicado_nao_cria_aba(self):
        self.evento("connected", 111)
        self.evento("connected", 111)
        self.assertEqual(self.window.barra_sessoes.quantidade(), 1)

    def test_encerrar_uma_sessao_preserva_outra(self):
        self.evento("connected", 111)
        self.evento("connected", 222)
        self.evento("disconnected", 111)
        self.assertEqual(self.window.barra_sessoes.quantidade(), 1)
        self.assertIn(222, self.window.sessoes_ativas)
        self.assertNotIn(111, self.window.sessoes_ativas)


    @patch("app.ui.main.RustDesk.conectar")
    def test_bloqueia_conexao_com_proprio_id(self, conectar):
        self.window.local_id_label.setText("123456789")
        self.window.remote_id_input.setText("123456789")
        self.window.solicitar_conexao()
        conectar.assert_not_called()
        self.assertIn("próprio dispositivo", self.window.connection_feedback.text())

    @patch("app.ui.main.RustDesk.conectar")
    def test_permite_conexao_com_id_externo(self, conectar):
        self.window.local_id_label.setText("123456789")
        self.window.remote_id_input.setText("987654321")
        self.window.solicitar_conexao()
        conectar.assert_called_once_with("987654321")


    def test_feedback_dos_eventos_ipc(self):
        self.evento("authorization_pending", 333)
        self.assertEqual(
            self.window.connection_feedback.text(),
            "Aguardando autorização do dispositivo..."
        )

        self.evento("connected", 333)
        self.assertEqual(
            self.window.connection_feedback.text(),
            "Conexão estabelecida. Atendimento em andamento."
        )
        self.assertEqual(self.window.barra_sessoes.quantidade(), 1)

        self.evento("disconnected", 333)
        self.assertEqual(
            self.window.connection_feedback.text(),
            "Sessão encerrada."
        )
        self.assertEqual(self.window.barra_sessoes.quantidade(), 0)


    def test_feedback_ao_encerrar_uma_de_duas_sessoes(self):
        self.evento("connected", 111)
        self.evento("connected", 222)
        self.evento("disconnected", 111)

        self.assertEqual(self.window.barra_sessoes.quantidade(), 1)
        self.assertIn(222, self.window.sessoes_ativas)
        self.assertEqual(
            self.window.connection_feedback.text(),
            "Sessão encerrada. 1 sessão(ões) ainda ativa(s)."
        )


if __name__ == "__main__":
    unittest.main()
