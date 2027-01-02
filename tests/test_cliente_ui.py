import json
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from app.data.configuracoes import Configuracoes
from app.ui.cliente import JanelaCliente
from app.ui.icones_modulo import IconeModulo
from app.versao import VERSAO


class TestClienteUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # Configurações em arquivo temporário e autostart fake:
        # nada toca no sistema nem nas preferências reais.
        self._tmp = tempfile.TemporaryDirectory()
        self.caminho_config = Path(self._tmp.name) / "configuracoes.json"
        self.autostart_aplicado = []
        self.janela = self._nova_janela()

    def tearDown(self):
        self.janela.close()
        self.janela.deleteLater()
        self._tmp.cleanup()

    def _nova_janela(self, aplicar_autostart=None):
        return JanelaCliente(
            consultar_ao_abrir=False,
            configuracoes=self.caminho_config,
            aplicar_autostart=aplicar_autostart
            or (lambda ativo: self.autostart_aplicado.append(ativo)),
        )

    def textos(self, janela=None):
        janela = janela or self.janela
        return [rotulo.text() for rotulo in janela.findChildren(QLabel)]

    def botoes(self, janela=None):
        janela = janela or self.janela
        return [botao.text() for botao in janela.findChildren(QPushButton)]

    # -- tela inicial ------------------------------------------------
    def test_elementos_essenciais(self):
        textos = self.textos()
        self.assertTrue(any("MAX" in texto and "CAST" in texto for texto in textos))
        self.assertIn("ASSIST", textos)
        self.assertIn("ESTE DISPOSITIVO", textos)
        self.assertTrue(
            any("Informe este código ao técnico da Maxcast" in texto
                for texto in textos)
        )
        self.assertEqual(self.janela.copy_button.text(), "Copiar código")
        self.assertEqual(self.janela.refresh_button.text(), "Atualizar código")
        self.assertEqual(self.janela.theme_button.text(), "☀  Tema claro")

    def test_navegacao_entre_as_tres_telas(self):
        rotulos = [b._rotulo.text() for b in self.janela.botoes_navegacao]
        self.assertEqual(
            rotulos, ["Meu código", "Configurações", "Sobre e ajuda"]
        )
        self.assertEqual(self.janela.pagina_atual, 0)
        self.assertTrue(self.janela.botoes_navegacao[0].isChecked())

        self.janela.botoes_navegacao[1].click()
        self.assertEqual(self.janela.pagina_atual, 1)
        self.assertEqual(self.janela.paginas.currentIndex(), 1)
        self.assertTrue(self.janela.botoes_navegacao[1].isChecked())
        self.assertFalse(self.janela.botoes_navegacao[0].isChecked())

        self.janela.botoes_navegacao[2].click()
        self.assertEqual(self.janela.pagina_atual, 2)

        # Botão grande de voltar retorna ao código.
        voltar = [
            b for b in self.janela.findChildren(QPushButton)
            if b.text() == "Voltar ao meu código"
        ]
        self.assertEqual(len(voltar), 2)
        voltar[1].click()
        self.assertEqual(self.janela.pagina_atual, 0)

    def test_sem_recursos_do_administrador(self):
        tudo = " ".join(self.textos() + self.botoes())
        for proibido in (
            "Dashboard", "Atendimentos", "Histórico", "Conexão Remota",
            "Caminho do executável", "Nome do técnico", "Manter histórico",
            "Exportar histórico", "Limpar histórico", "Pasta dos dados",
            "Serviço de sessões", "Verificar atualizações",
            "Conectar a um dispositivo",
        ):
            self.assertNotIn(proibido, tudo)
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

    def test_layout_nao_estica_em_janela_grande(self):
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
        centro_cartao = self.janela.codigo_panel.mapTo(
            self.janela, self.janela.codigo_panel.rect().center()
        ).x()
        self.assertAlmostEqual(
            centro_cartao, self.janela.width() // 2, delta=2
        )

    def test_tamanho_inicial(self):
        self.assertEqual(self.janela.size().width(), 1020)
        self.assertEqual(self.janela.size().height(), 800)

    @patch("app.ui.cliente.ConsultaIDThread")
    def test_consulta_usa_thread_existente(self, thread_cls):
        self.janela.consultar_codigo()
        thread_cls.assert_called_once_with(
            self.janela, preparar_host=True)
        thread = thread_cls.return_value
        thread.sucesso.connect.assert_called_once_with(self.janela.atualizar_codigo)
        thread.falha.connect.assert_called_once_with(self.janela.falha_codigo)
        thread.start.assert_called_once_with()
        self.assertEqual(self.janela.codigo_label.text(), "...")
        self.assertFalse(self.janela.copy_button.isEnabled())

    # -- configurações limitadas -------------------------------------
    def test_configuracoes_so_o_seguro(self):
        self.janela.mostrar_pagina(1)
        textos = self.textos()
        for esperado in (
            "Aparência", "Tamanho do texto", "Iniciar com o computador",
            "Outras configurações são feitas pela equipe da Maxcast.",
        ):
            self.assertIn(esperado, textos)
        botoes = self.botoes()
        for esperado in (
            "Escuro", "Claro", "Sistema", "Normal", "Grande",
            "Voltar ao meu código",
        ):
            self.assertIn(esperado, botoes)
        tipos = {i.tipo for i in self.janela.findChildren(IconeModulo)}
        self.assertTrue(
            {"codigo", "engrenagem", "ajuda", "aparencia", "texto",
             "ligar", "escudo", "radio", "lista"} <= tipos
        )

    def test_tema_persiste_e_sincroniza(self):
        self.assertEqual(self.janela.current_theme, "dark")
        self.assertTrue(self.janela.botoes_tema["escuro"].isChecked())

        # Pelas opções das Configurações.
        self.janela.botoes_tema["claro"].click()
        self.assertEqual(self.janela.current_theme, "light")
        self.assertEqual(self.janela.theme_button.text(), "☾  Tema escuro")
        self.assertEqual(
            Configuracoes(self.caminho_config).tema, "claro"
        )

        # Pelo botão do topo, as opções acompanham.
        self.janela.toggle_theme()
        self.assertEqual(self.janela.current_theme, "dark")
        self.assertTrue(self.janela.botoes_tema["escuro"].isChecked())
        self.assertEqual(
            Configuracoes(self.caminho_config).tema, "escuro"
        )

        # Sistema é aceito e persiste como preferência.
        self.janela.botoes_tema["sistema"].click()
        self.assertEqual(self.janela.preferencia_tema, "sistema")
        self.assertIn(self.janela.current_theme, ("dark", "light"))
        self.assertEqual(
            Configuracoes(self.caminho_config).tema, "sistema"
        )

        # Reabrir mantém a preferência salva.
        outra = self._nova_janela()
        try:
            self.assertEqual(outra.preferencia_tema, "sistema")
            self.assertTrue(outra.botoes_tema["sistema"].isChecked())
        finally:
            outra.close()
            outra.deleteLater()

    def test_tamanho_do_texto_aplica_e_persiste(self):
        folha_normal = self.janela.styleSheet()
        self.assertIn("font-size: 15.0px", folha_normal)

        self.janela.botoes_texto["grande"].click()
        self.assertEqual(self.janela.tamanho_texto, "grande")
        self.assertTrue(self.janela.botoes_texto["grande"].isChecked())
        # Fonte base e do código crescem de verdade.
        self.assertIn("font-size: 19.2px", self.janela.styleSheet())
        self.assertNotEqual(folha_normal, self.janela.styleSheet())
        self.assertEqual(
            Configuracoes(self.caminho_config).cliente_tamanho_texto,
            "grande",
        )

        outra = self._nova_janela()
        try:
            self.assertEqual(outra.tamanho_texto, "grande")
            self.assertTrue(outra.botoes_texto["grande"].isChecked())
        finally:
            outra.close()
            outra.deleteLater()

        self.janela.botoes_texto["normal"].click()
        self.assertEqual(self.janela.tamanho_texto, "normal")
        self.assertEqual(
            Configuracoes(self.caminho_config).cliente_tamanho_texto,
            "normal",
        )

    def test_iniciar_com_computador_aplica_e_persiste(self):
        self.assertFalse(self.janela.toggle_iniciar.isChecked())
        self.janela.toggle_iniciar.click()
        self.assertEqual(self.autostart_aplicado, [True])
        self.assertTrue(self.janela.toggle_iniciar.isChecked())
        self.assertTrue(
            Configuracoes(self.caminho_config).cliente_iniciar_com_sistema
        )
        self.assertFalse(self.janela.feedback_iniciar.isHidden())

        self.janela.toggle_iniciar.click()
        self.assertEqual(self.autostart_aplicado, [True, False])
        self.assertFalse(
            Configuracoes(self.caminho_config).cliente_iniciar_com_sistema
        )

    def test_iniciar_com_computador_reverte_em_erro(self):
        def falhar(_ativo):
            raise RuntimeError("plataforma não suportada")

        janela = self._nova_janela(aplicar_autostart=falhar)
        try:
            janela.toggle_iniciar.click()
            # Nada aplicado: interruptor volta e nada é salvo.
            self.assertFalse(janela.toggle_iniciar.isChecked())
            self.assertFalse(
                Configuracoes(self.caminho_config).cliente_iniciar_com_sistema
            )
            self.assertIn(
                "Não foi possível", janela.feedback_iniciar.text()
            )
        finally:
            janela.close()
            janela.deleteLater()

    def test_status_configuracoes_reflete_codigo(self):
        self.assertEqual(
            self.janela.status_config_titulo.text(),
            "Consultando seu código...",
        )
        self.janela.atualizar_codigo("123456789")
        self.assertEqual(
            self.janela.status_config_titulo.text(),
            "Pronto para receber suporte",
        )
        self.assertEqual(
            self.janela.status_config_descricao.text(),
            "Seu código está na tela inicial.",
        )
        self.janela.falha_codigo("Sem conexão.")
        self.assertEqual(
            self.janela.status_config_titulo.text(),
            "Código indisponível no momento",
        )
        self.assertIn(
            "Atualizar código",
            self.janela.status_config_descricao.text(),
        )

    def test_salvar_cliente_nao_apaga_chaves_do_tecnico(self):
        # Arquivo com preferências do técnico e uma chave desconhecida.
        self.caminho_config.write_text(json.dumps({
            "tema": "escuro",
            "tecnico": "Rodrigo",
            "rustdesk_bin": "/caminho/rustdesk",
            "chave_de_outra_versao": {"x": 1},
        }), encoding="utf-8")
        janela = self._nova_janela()
        try:
            janela.definir_tamanho_texto("grande")
            janela.definir_preferencia_tema("claro")
        finally:
            janela.close()
            janela.deleteLater()
        dados = json.loads(self.caminho_config.read_text(encoding="utf-8"))
        self.assertEqual(dados["tecnico"], "Rodrigo")
        self.assertEqual(dados["rustdesk_bin"], "/caminho/rustdesk")
        self.assertEqual(dados["chave_de_outra_versao"], {"x": 1})
        self.assertEqual(dados["cliente_tamanho_texto"], "grande")
        self.assertEqual(dados["tema"], "claro")

    # -- sobre e ajuda -------------------------------------------------
    def test_sobre_e_ajuda_conteudo(self):
        self.janela.mostrar_pagina(2)
        textos = self.textos()
        self.assertTrue(any(f"Versão {VERSAO}" in t for t in textos))
        self.assertIn("Como funciona o suporte", textos)
        self.assertIn("Cuidado com o seu código", textos)
        self.assertIn("Precisa de ajuda?", textos)
        self.assertTrue(
            any("Nunca passe para desconhecidos" in t for t in textos)
        )
        self.assertTrue(
            any("Segunda a sexta, das 8h às 18h" in t for t in textos)
        )
        botoes = self.botoes()
        self.assertIn("Abrir atendimento online", botoes)
        self.assertIn("Site: maxcast.com.br", botoes)
        self.assertEqual(len(self.janela.botoes_telefone), 6)
        for telefone in (
            "(11) 2626-7317", "(21) 3005-4019", "(31) 2626-4315",
            "(51) 2626-1252", "(61) 2626-1537", "(71) 2626-2789",
        ):
            self.assertIn(telefone, botoes)

    @patch("app.ui.cliente.QDesktopServices.openUrl")
    def test_sobre_abre_urls_oficiais(self, open_url):
        self.janela.botao_atendimento.click()
        self.assertEqual(
            open_url.call_args[0][0].toString(),
            "https://maxcast.com.br/atendimento",
        )
        self.janela.botao_site.click()
        self.assertEqual(
            open_url.call_args[0][0].toString(),
            "https://maxcast.com.br/",
        )

    def test_sobre_copia_telefone_com_feedback(self):
        self.janela.botoes_telefone[2].click()
        self.assertEqual(QApplication.clipboard().text(), "(31) 2626-4315")
        self.assertIn("(31) 2626-4315", self.janela.feedback_telefone.text())
        self.assertFalse(self.janela.feedback_telefone.isHidden())

    def test_temas_carregam_nas_tres_paginas(self):
        self.janela.show()
        for preferencia in ("escuro", "claro"):
            self.janela.definir_preferencia_tema(preferencia)
            for pagina in range(3):
                self.janela.mostrar_pagina(pagina)
                QApplication.processEvents()
                imagem = self.janela.grab()
                self.assertFalse(imagem.isNull())
        # CAST legível no claro (azul-marinho, não branco).
        self.janela.definir_preferencia_tema("claro")
        self.assertNotIn("#FFFFFF", self.janela.brand_label.text())


if __name__ == "__main__":
    unittest.main()
