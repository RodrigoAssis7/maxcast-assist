import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import Configuracoes
from app.ui.cliente import JanelaCliente
from app.ui.icones_modulo import IconeModulo
from app.ui.main import THEMES, MainWindow


def tipos_icones(widget):
    return {
        icone.tipo for icone in widget.findChildren(IconeModulo)
    }


class TestPacoteVisual(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        pasta = Path(self.tempdir.name)
        self.banco = BancoAtendimentos(pasta / "teste.db")
        self.config = Configuracoes(pasta / "configuracoes.json")
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow(
                banco_atendimentos=self.banco,
                configuracoes=self.config,
            )

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.tempdir.cleanup()

    def test_boas_vindas_sem_nome_e_generico(self):
        self.assertEqual(
            self.window.welcome_title.text(),
            "Bem-vindo ao Maxcast Assist",
        )

    def test_boas_vindas_com_nome_do_tecnico(self):
        self.config.atualizar(tecnico="Rodrigo")
        self.window.atualizar_boas_vindas()
        self.assertEqual(
            self.window.welcome_title.text(), "Bem-vindo, Rodrigo"
        )

    def test_boas_vindas_atualiza_ao_salvar_nas_configuracoes(self):
        pagina = self.window.configuracoes_page
        pagina.campo_tecnico.setText("Maria")
        pagina._salvar_tecnico()
        self.assertEqual(
            self.window.welcome_title.text(), "Bem-vindo, Maria"
        )
        pagina.campo_tecnico.setText("")
        pagina._salvar_tecnico()
        self.assertEqual(
            self.window.welcome_title.text(),
            "Bem-vindo ao Maxcast Assist",
        )

    def test_icones_nos_modulos_do_dashboard_e_conexao(self):
        tipos = tipos_icones(self.window)
        for esperado in (
            "radio", "monitores", "calendario", "pulso", "conexao",
            "relogio", "raio", "dispositivo",
        ):
            self.assertIn(esperado, tipos)

    def test_icones_nas_outras_telas(self):
        self.assertIn(
            "lista", tipos_icones(self.window.atendimentos_page)
        )
        self.assertIn(
            "relogio", tipos_icones(self.window.historico_page)
        )
        tipos_cfg = tipos_icones(self.window.configuracoes_page)
        for esperado in (
            "aparencia", "conexao", "lista", "sino", "escudo", "info",
        ):
            self.assertIn(esperado, tipos_cfg)
        tipos_sobre = tipos_icones(self.window.sobre_page)
        for esperado in ("radio", "pulso", "escudo", "ajuda"):
            self.assertIn(esperado, tipos_sobre)

    def test_temas_carregam_e_logo_legivel_no_claro(self):
        self.window.definir_preferencia_tema("claro")
        self.assertEqual(self.window.current_theme, "light")
        # CAST na cor do texto (azul-marinho), não branco no branco.
        self.assertIn(THEMES["light"]["text"], self.window.brand_label.text())
        self.assertNotIn("#FFFFFF", self.window.brand_label.text())
        self.assertIn("CAST", self.window.brand_label.text())
        # Módulos acinzentados e cards internos brancos no claro.
        self.assertEqual(THEMES["light"]["surface"], "#E8EDF3")
        self.assertEqual(THEMES["light"]["border"], "#C3D0DE")
        self.assertEqual(THEMES["light"]["activity_card"], "#FFFFFF")
        self.assertEqual(THEMES["light"]["sidebar"], "#EDF1F6")
        for indice in range(6):
            self.window.show_page(indice)
        self.window.definir_preferencia_tema("escuro")
        self.assertEqual(self.window.current_theme, "dark")
        self.assertIn(THEMES["dark"]["text"], self.window.brand_label.text())
        for indice in range(6):
            self.window.show_page(indice)

    def test_logo_cliente_legivel_no_claro(self):
        # Configurações temporárias: não lê nem grava as reais.
        janela = JanelaCliente(
            consultar_ao_abrir=False,
            configuracoes=Path(self.tempdir.name) / "cliente.json",
        )
        try:
            janela.toggle_theme()
            self.assertEqual(janela.current_theme, "light")
            self.assertIn(THEMES["light"]["text"], janela.brand_label.text())
            self.assertNotIn("#FFFFFF", janela.brand_label.text())
        finally:
            janela.close()
            janela.deleteLater()


if __name__ == "__main__":
    unittest.main()
