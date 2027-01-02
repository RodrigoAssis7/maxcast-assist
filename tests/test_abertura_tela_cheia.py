import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.data.atendimentos import BancoAtendimentos
from app.ui.cliente import JanelaCliente
from app.ui.main import MainWindow


class TestAberturaTelaCheia(unittest.TestCase):
    """O Maxcast Assist sempre abre ocupando a tela inteira.

    Maximizado (com controles da janela), nao fullscreen sem
    bordas: da para restaurar/fechar facil, inclusive no cliente.
    """

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)

    def _assert_abre_maximizada(self, janela):
        self.addCleanup(janela.close)
        estado = janela.windowState()
        self.assertTrue(
            estado & Qt.WindowState.WindowMaximized,
            f"janela deveria nascer maximizada, estado={estado}",
        )
        self.assertFalse(
            estado & Qt.WindowState.WindowFullScreen,
            "maximizado sim, fullscreen sem bordas nao",
        )
        janela.show()
        self.app.processEvents()
        self.assertTrue(janela.isMaximized())

    def test_tecnico_abre_maximizado(self):
        banco = BancoAtendimentos(Path(self.tempdir.name) / "teste.db")
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            janela = MainWindow(banco_atendimentos=banco)
        self._assert_abre_maximizada(janela)

    def test_cliente_abre_maximizado(self):
        janela = JanelaCliente(
            consultar_ao_abrir=False,
            configuracoes=Path(self.tempdir.name) / "configuracoes.json",
            aplicar_autostart=lambda ativo: None,
        )
        self._assert_abre_maximizada(janela)


if __name__ == "__main__":
    unittest.main()
