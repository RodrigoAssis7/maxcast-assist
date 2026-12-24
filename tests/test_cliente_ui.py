import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel, QLineEdit

from app.ui.cliente import JanelaCliente


class TestClienteUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # Sem consultar o RustDesk de verdade: os estados são simulados.
        self.janela = JanelaCliente(consultar_ao_abrir=False)

    def tearDown(self):
        self.janela.close()

    def textos(self):
        return [rotulo.text() for rotulo in self.janela.findChildren(QLabel)]

    def test_elementos_essenciais(self):
        textos = self.textos()
        self.assertTrue(any("MAX" in texto and "CAST" in texto for texto in textos))
        self.assertIn("ASSIST", textos)
        self.assertIn("ESTE DISPOSITIVO", textos)
        self.assertTrue(
            any("Informe este código ao técnico da Maxcast" in texto for texto in textos)
        )
        self.assertEqual(self.janela.copy_button.text(), "Copiar código")
        self.assertEqual(self.janela.refresh_button.text(), "Atualizar código")
        self.assertEqual(self.janela.theme_button.text(), "☀  Tema claro")

    def test_sem_recursos_do_administrador(self):
        textos = " ".join(self.textos())
        for proibido in ("Dashboard", "Atendimentos", "Histórico", "Conexão Remota"):
            self.assertNotIn(proibido, textos)
        # Cliente não digita código de ninguém: nenhum campo de entrada.
        self.assertEqual(self.janela.findChildren(QLineEdit), [])

    def test_codigo_disponivel(self):
        self.janela.atualizar_codigo("123456789")
        self.assertEqual(self.janela.codigo_label.text(), "123456789")
        self.assertTrue(self.janela.copy_button.isEnabled())

    def test_codigo_indisponivel(self):
        self.janela.falha_codigo("RustDesk não está instalado ou não foi encontrado.")
        self.assertEqual(self.janela.codigo_label.text(), "Indisponível")
        self.assertIn("Atualizar código", self.janela.status_label.text())
        self.assertFalse(self.janela.copy_button.isEnabled())
        self.assertTrue(self.janela.refresh_button.isEnabled())

    def test_copiar_codigo(self):
        self.janela.atualizar_codigo("123456789")
        self.janela.copiar_codigo()
        self.assertEqual(QApplication.clipboard().text(), "123456789")
        self.assertEqual(self.janela.copy_button.text(), "Código copiado!")

    def test_copiar_sem_codigo_nao_faz_nada(self):
        QApplication.clipboard().setText("sentinela")
        self.janela.copiar_codigo()
        self.assertEqual(QApplication.clipboard().text(), "sentinela")

    def test_alternancia_de_tema(self):
        self.assertEqual(self.janela.current_theme, "dark")
        self.janela.toggle_theme()
        self.assertEqual(self.janela.current_theme, "light")
        self.assertEqual(self.janela.theme_button.text(), "☾  Tema escuro")
        self.janela.toggle_theme()
        self.assertEqual(self.janela.current_theme, "dark")
        self.assertEqual(self.janela.theme_button.text(), "☀  Tema claro")

    def test_layout_nao_estica_em_janela_grande(self):
        # Maximizada, a coluna central mantém largura máxima e o card
        # fica centralizado, sem ocupar a tela inteira.
        self.janela.resize(1600, 900)
        self.janela.show()
        QApplication.processEvents()

        self.assertLessEqual(
            self.janela.cabecalho_container.width(),
            self.janela.LARGURA_MAXIMA_CONTEUDO,
        )
        self.assertLessEqual(
            self.janela.codigo_panel.width(),
            self.janela.LARGURA_MAXIMA_CARTAO,
        )
        centro_cartao = (
            self.janela.codigo_panel.geometry().center().x()
        )
        self.assertAlmostEqual(
            centro_cartao, self.janela.width() // 2, delta=2
        )

    def test_tamanho_inicial_compacto(self):
        self.assertEqual(self.janela.size().width(), 640)
        self.assertEqual(self.janela.size().height(), 580)

    @patch("app.ui.cliente.ConsultaIDThread")
    def test_consulta_usa_thread_existente(self, thread_cls):
        self.janela.consultar_codigo()
        thread_cls.assert_called_once_with(self.janela)
        thread = thread_cls.return_value
        thread.sucesso.connect.assert_called_once_with(self.janela.atualizar_codigo)
        thread.falha.connect.assert_called_once_with(self.janela.falha_codigo)
        thread.start.assert_called_once_with()
        self.assertEqual(self.janela.codigo_label.text(), "...")
        self.assertFalse(self.janela.copy_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
