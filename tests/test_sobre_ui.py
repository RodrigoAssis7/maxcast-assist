import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

from app.data.atendimentos import BancoAtendimentos
from app.ui.main import THEMES, MainWindow
from app.ui.sobre import (
    TELEFONES_SUPORTE,
    URL_ATENDIMENTO,
    URL_PERGUNTAS_FREQUENTES,
    URL_SITE,
    PaginaSobre,
)
from app.versao import VERSAO


class TestPaginaSobre(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.pagina = PaginaSobre(THEMES["dark"])

    def tearDown(self):
        self.pagina.close()
        self.pagina.deleteLater()

    def _textos(self):
        return [rotulo.text() for rotulo in self.pagina.findChildren(QLabel)]

    def test_carrega_nos_dois_temas(self):
        self.pagina.atualizar_tema(THEMES["light"])
        self.pagina.atualizar_tema(THEMES["dark"])
        textos = " ".join(self._textos())
        self.assertIn("Sobre a Maxcast", textos)
        self.assertIn("Precisa de ajuda?", textos)
        self.assertIn("Este aplicativo", textos)
        self.assertIn("Uso interno da equipe técnica", textos)

    def test_versao_vem_da_constante_unica(self):
        textos = self._textos()
        self.assertIn(f"Versão {VERSAO} — protótipo interno", textos)
        self.assertIn("Protótipo", textos)

    def test_telefones_oficiais_presentes(self):
        botoes = [b.text() for b in self.pagina.botoes_telefone]
        self.assertEqual(botoes, list(TELEFONES_SUPORTE))
        self.assertEqual(len(botoes), 6)

    def test_botoes_abrem_urls_certas(self):
        with patch("app.ui.sobre.QDesktopServices.openUrl") as abrir:
            self.pagina.botao_atendimento.click()
            self.pagina.botao_perguntas.click()
            self.pagina.botao_site.click()
        urls = [chamada.args[0].toString()
                for chamada in abrir.call_args_list]
        self.assertEqual(
            urls,
            [URL_ATENDIMENTO, URL_PERGUNTAS_FREQUENTES, URL_SITE],
        )

    def test_link_atendimento_abre_url(self):
        with patch("app.ui.sobre.QDesktopServices.openUrl") as abrir:
            self.pagina.link_atendimento.linkActivated.emit(
                URL_ATENDIMENTO
            )
        abrir.assert_called_once()
        self.assertEqual(
            abrir.call_args.args[0].toString(), URL_ATENDIMENTO
        )

    def test_clicar_telefone_copia_com_feedback(self):
        telefone = TELEFONES_SUPORTE[2]
        botao = self.pagina.botoes_telefone[2]
        self.assertIn("copiar", botao.toolTip().lower())
        botao.click()
        self.assertEqual(QApplication.clipboard().text(), telefone)
        self.assertIn(telefone, self.pagina.feedback_telefone.text())
        self.assertIn("copiado", self.pagina.feedback_telefone.text())


class TestSobreNaJanelaPrincipal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_pagina_sobre_integrada_e_tema(self):
        with tempfile.TemporaryDirectory() as pasta:
            banco = BancoAtendimentos(Path(pasta) / "atendimentos.db")
            janela = MainWindow(banco_atendimentos=banco)
            try:
                janela.show_page(5)
                self.assertIs(
                    janela.pages.currentWidget(), janela.sobre_page
                )
                self.assertEqual(janela.page_title.text(), "Sobre")
                self.assertEqual(
                    janela.page_description.text(),
                    "O aplicativo, a Maxcast e onde pedir ajuda.",
                )
                janela.toggle_theme()
                janela.toggle_theme()
            finally:
                janela.close()
                janela.deleteLater()


if __name__ == "__main__":
    unittest.main()
