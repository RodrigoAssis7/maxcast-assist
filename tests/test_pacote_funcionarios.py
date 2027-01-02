import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import Configuracoes
from app.ui.main import THEMES, MainWindow
from app.ui.sobre import PaginaSobre
from app.versao import VERSAO


class TestSobreFuncionarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _pagina(self, servico=True, rustdesk_ok=True):
        return PaginaSobre(
            THEMES["dark"],
            servico_ativo=lambda: servico,
            pasta_dados=Path("/tmp/maxcast-dados"),
            rustdesk_status=lambda: (
                (True, "Executável encontrado e pronto para conectar.")
                if rustdesk_ok
                else (False, "Executável não encontrado neste caminho.")
            ),
        )

    def test_diagnostico_real_e_copiar_sem_codigo_cliente(self):
        pagina = self._pagina()
        try:
            self.assertIn("Ativo", pagina.diagnostico_servico.text())
            self.assertIn(
                "Encontrado e pronto",
                pagina.diagnostico_rustdesk.text(),
            )
            self.assertEqual(
                pagina.diagnostico_pasta.text(), "/tmp/maxcast-dados"
            )
            self.assertIn(VERSAO, pagina.diagnostico_versao.text())
            pagina.botao_copiar_diagnostico.click()
            texto = QApplication.clipboard().text()
            self.assertIn(f"Versão: {VERSAO}", texto)
            self.assertIn("Serviço de sessões: ativo", texto)
            self.assertIn("RustDesk: encontrado e pronto", texto)
            self.assertIn("/tmp/maxcast-dados", texto)
            self.assertIn("copiadas", pagina.feedback_diagnostico.text())
        finally:
            pagina.close()
            pagina.deleteLater()

    def test_diagnostico_indisponivel_e_temas(self):
        pagina = self._pagina(servico=False, rustdesk_ok=False)
        try:
            self.assertIn(
                "Indisponível", pagina.diagnostico_servico.text()
            )
            self.assertIn(
                "Não encontrado", pagina.diagnostico_rustdesk.text()
            )
            pagina.atualizar_tema(THEMES["light"])
            pagina.atualizar_tema(THEMES["dark"])
            textos = " ".join(
                r.text() for r in pagina.findChildren(QLabel)
            )
            for esperado in (
                "Boas práticas", "Não registre senhas",
                "Canais da Maxcast", "Este aplicativo",
            ):
                self.assertIn(esperado, textos)
        finally:
            pagina.close()
            pagina.deleteLater()


class TestConexaoEDashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        pasta = Path(self.tempdir.name)
        banco = BancoAtendimentos(pasta / "teste.db")
        config = Configuracoes(pasta / "configuracoes.json")
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow(
                banco_atendimentos=banco, configuracoes=config
            )

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.tempdir.cleanup()

    def test_consultar_novamente_renomeado_e_explicado(self):
        self.assertEqual(
            self.window.refresh_id_button.text(), "Consultar novamente"
        )
        textos = " ".join(
            r.text() for r in self.window.findChildren(QLabel)
        )
        # A caixinha explicativa saiu da tela; a explicação fica
        # só no tooltip discreto do botão.
        self.assertNotIn("não troca nem embaralha", textos)
        self.assertIn(
            "sem trocar o código",
            self.window.refresh_id_button.toolTip(),
        )
        self.assertIn("Como conectar", textos)
        self.assertIn("Aguarde a autorização", textos)
        botoes = [b.text() for b in self.window.findChildren(QPushButton)]
        self.assertNotIn("Atualizar ID", botoes)
        self.assertNotIn("Nova conexão remota", botoes)
        self.assertNotIn("Ir para conexões", botoes)

    def test_conexao_sem_banner_de_monitoramento(self):
        # O banner do topo da Conexão saiu de vez, nos dois
        # estados; o estado segue no Dashboard e no diagnóstico.
        textos = " ".join(
            r.text() for r in self.window.findChildren(QLabel)
        )
        self.assertNotIn("Monitoramento de sessões", textos)
        self.assertNotIn("Se ficar indisponível", textos)
        self.assertNotIn("O que fazer", textos)
        self.assertFalse(hasattr(self.window, "monitoramento_banner"))

    def test_colar_codigo_valido_e_invalido(self):
        QApplication.clipboard().setText("987 654 321")
        self.window.paste_button.click()
        self.assertEqual(
            self.window.remote_id_input.text(), "987 654 321"
        )
        self.assertIn(
            "Código válido", self.window.connection_feedback.text()
        )
        QApplication.clipboard().setText("abc")
        self.window.colar_codigo_cliente()
        self.assertIn(
            "não é um código válido",
            self.window.connection_feedback.text(),
        )
        QApplication.clipboard().setText("")
        self.window.colar_codigo_cliente()
        self.assertIn(
            "vazia", self.window.connection_feedback.text()
        )

    @patch("app.ui.main.RustDesk.conectar")
    def test_dashboard_conectar_valido(self, conectar):
        self.window.show_page(0)
        self.window.dashboard_codigo_input.setText("987654321")
        self.window.dashboard_conectar_button.click()
        conectar.assert_called_once_with("987654321")
        self.assertIn(
            "Aguardando autorização",
            self.window.dashboard_feedback.text(),
        )
        self.assertEqual(self.window.pages.currentIndex(), 0)

    @patch("app.ui.main.RustDesk.conectar")
    def test_dashboard_enter_conecta(self, conectar):
        self.window.dashboard_codigo_input.setText("987 654 321")
        self.window.dashboard_codigo_input.returnPressed.emit()
        conectar.assert_called_once_with("987654321")

    @patch("app.ui.main.RustDesk.conectar")
    def test_dashboard_codigo_invalido_fica_no_dashboard(self, conectar):
        self.window.show_page(0)
        self.window.dashboard_codigo_input.setText("123")
        self.window.dashboard_conectar_button.click()
        conectar.assert_not_called()
        self.assertIn(
            "código válido", self.window.dashboard_feedback.text()
        )
        self.assertEqual(self.window.pages.currentIndex(), 0)

    @patch("app.ui.main.RustDesk.conectar")
    def test_dashboard_bloqueia_proprio_codigo(self, conectar):
        self.window.atualizar_id_local("123456789")
        self.assertEqual(
            self.window.local_id_label.text(), "123 456 789"
        )
        self.window.dashboard_codigo_input.setText("123456789")
        self.window.dashboard_conectar_button.click()
        conectar.assert_not_called()
        self.assertIn(
            "próprio dispositivo",
            self.window.dashboard_feedback.text(),
        )

    def test_dashboard_abrir_tela_de_conexao(self):
        with patch.object(self.window, "consultar_id_local"):
            self.window.dashboard_abrir_conexao_button.click()
        self.assertEqual(self.window.pages.currentIndex(), 1)

    def test_botoes_dashboard_pequenos_e_laranja(self):
        for botao in (
            self.window.dashboard_conectar_button,
            self.window.dashboard_abrir_conexao_button,
        ):
            self.assertEqual(botao.objectName(), "primaryButtonSmall")
        self.assertIn(
            "#primaryButtonSmall", self.window.styleSheet()
        )
        self.assertEqual(
            self.window.dashboard_codigo_input.placeholderText(),
            "Digite o código do cliente",
        )

    def test_aviso_monitoramento_fora_da_barra_de_abas(self):
        # Mesmo com o monitoramento indisponível, a barra de abas
        # mostra só a contagem de sessões, sem texto técnico.
        self.window.erro_ipc = "socket de teste indisponível"
        self.window.atualizar_status_sessoes()
        texto_barra = self.window.session_status.text()
        self.assertEqual(texto_barra, "Nenhuma sessão ativa")
        self.assertNotIn("socket", texto_barra.lower())

    def test_acesso_rapido_alinhado_maximizado(self):
        # A janela nasce maximizada; para simular a tela de
        # 1920x1080 no offscreen, sai do maximizado antes do resize.
        self.window.setWindowState(Qt.WindowState.WindowNoState)
        self.window.resize(1920, 1080)
        self.window.show()
        self.window.show_page(0)
        QApplication.processEvents()
        campo = self.window.dashboard_codigo_input
        conectar = self.window.dashboard_conectar_button
        abrir = self.window.dashboard_abrir_conexao_button
        conjunto = self.window.dashboard_codigo_conjunto
        # Bloco à esquerda e conjunto campo + botões com largura
        # contida como na prévia, sem esticar até a borda direita
        # do card maximizado e sem centralizar o grupo inteiro.
        self.assertLess(
            self.window.icone_nova_conexao.geometry().left(), 40
        )
        self.assertGreater(campo.width(), 620)
        self.assertLessEqual(campo.width(), 700)
        self.assertLessEqual(conjunto.width(), 808)
        card = conjunto.parentWidget()
        self.assertGreater(
            card.width() - conjunto.geometry().right(), 250
        )
        # Conectar logo depois do campo, centrado na vertical dele.
        self.assertLess(
            conectar.geometry().left() - campo.geometry().right(), 40
        )
        centro_campo = campo.geometry().center().y()
        centro_botao = conectar.geometry().center().y()
        self.assertLessEqual(abs(centro_campo - centro_botao), 2)
        self.assertEqual(conectar.height(), campo.height())
        # Abrir tela de conexão no canto inferior direito do
        # card, encostado na margem direita — não embaixo do
        # Conectar/conjunto.
        def no_dashboard(widget):
            canto = widget.mapTo(
                self.window, widget.rect().topLeft()
            )
            return canto.x(), canto.y()

        abrir_x, abrir_y = no_dashboard(abrir)
        conectar_x, conectar_y = no_dashboard(conectar)
        card_x, card_y = no_dashboard(card)
        self.assertGreater(abrir_y, conectar_y + conectar.height())
        self.assertLessEqual(
            abs(
                (abrir_x + abrir.width())
                - (card_x + card.width() - 20)
            ),
            2,
        )
        self.assertGreater(
            (abrir_x + abrir.width())
            - (conectar_x + conectar.width()),
            250,
        )
        self.assertLessEqual(
            abs((abrir_y + abrir.height())
                - (card_y + card.height() - 14)),
            2,
        )
        # Janela menor também não quebra.
        self.window.resize(1050, 680)
        QApplication.processEvents()
        self.assertGreater(campo.width(), 200)
        self.assertTrue(conectar.isVisible())


    def test_temas_nas_tres_telas(self):
        for tema in ("claro", "escuro"):
            self.window.definir_preferencia_tema(tema)
            for indice in (0, 1, 5):
                self.window.show_page(indice)


if __name__ == "__main__":
    unittest.main()
