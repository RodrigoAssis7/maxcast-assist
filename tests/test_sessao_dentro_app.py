import json
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from app.client.ipc import EventoIPC, interpretar_evento
from app.client.janela_remota import (
    ErroEncaixe,
    JanelaRemota,
    ambiente_grafico,
    escolher_janela,
)
from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import Configuracoes
from app.ui.main import THEMES, MainWindow


class GerenciadorFake:
    """Dublê do encaixe: nenhuma janela real nos testes."""

    def __init__(self):
        self.janelas_por_codigo = {}
        self.erro = None
        self.localizacoes = []
        self.obtidas = []
        self.focadas = []
        self.trazidas = []
        self.fechadas = []
        self.liberadas = []
        self.existentes = set()
        self.ativa = None
        self.overlays_mostrados = []
        self.overlay_esta_visivel = True

    def janela_ativa_x11(self):
        return self.ativa

    def mostrar_overlay(self, janela, area, visivel, focar=False):
        self.overlays_mostrados.append((janela.window_id, visivel))
        self.overlay_esta_visivel = bool(visivel)
        return True

    def overlay_visivel(self, janela):
        return self.overlay_esta_visivel

    def ambiente(self):
        return "x11"

    def localizar(self, peer_id="", peer_name="", excluir_ids=()):
        self.localizacoes.append((peer_id, peer_name, tuple(excluir_ids)))
        if self.erro is not None:
            raise self.erro
        janela = self.janelas_por_codigo.get(peer_id)
        if janela is not None and janela.window_id in excluir_ids:
            return None
        return janela

    def obter(self, window_id):
        self.obtidas.append(window_id)
        if self.erro is not None:
            raise self.erro
        janela = JanelaRemota(
            int(window_id), pid=4321,
            titulo="123456789 - RustDesk", processo="rustdesk",
        )
        self.existentes.add(janela.window_id)
        return janela

    def preparar_encaixe(self, janela, area):
        if self.erro is not None:
            raise self.erro
        self.existentes.add(janela.window_id)
        rotulo = QLabel(f"Tela remota simulada {janela.window_id}")
        rotulo.setObjectName("telaRemotaSimulada")
        return rotulo

    def liberar(self, janela):
        self.liberadas.append(janela.window_id)

    def redimensionar(self, janela, area):
        pass

    def focar(self, janela, area=None):
        self.focadas.append(janela.window_id)
        return True

    def trazer_para_frente(self, janela):
        self.trazidas.append(janela.window_id)
        return True

    def fechar(self, janela):
        self.fechadas.append(janela.window_id)
        return True

    def existe(self, janela):
        return janela.window_id in self.existentes


class TestSessaoDentroApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        pasta = Path(self.tempdir.name)
        self.config = Configuracoes(pasta / "configuracoes.json")
        self.gerenciador = GerenciadorFake()
        self.gerenciador.janelas_por_codigo["123456789"] = JanelaRemota(
            1001, pid=111, titulo="123456789 - RustDesk",
            processo="rustdesk",
        )
        self.gerenciador.janelas_por_codigo["987654321"] = JanelaRemota(
            1002, pid=222, titulo="987654321 - RustDesk",
            processo="rustdesk",
        )
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow(
                banco_atendimentos=BancoAtendimentos(pasta / "teste.db"),
                configuracoes=self.config,
                gerenciador_janela=self.gerenciador,
            )

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.tempdir.cleanup()

    def conectar(self, connection_id=111, peer_id="123456789",
                 nome="NOTEBOOK-01", plataforma="Windows 11", **extra):
        self.window.processar_evento_ipc(EventoIPC(
            "connected", connection_id, peer_id, nome, plataforma,
            **extra,
        ))
        # Politica nova: encaixe automatico so apos connected +
        # estabilizacao curta. Simula o tempo passar e o tick.
        from datetime import datetime, timedelta
        sessao = self.window.sessoes_ativas.get(connection_id)
        if sessao is not None and sessao.get("ipc_connected_em"):
            sessao["ipc_connected_em"] = (
                datetime.now() - timedelta(seconds=10))
            self.window._detectar_janelas_sessoes()

    def pagina(self, connection_id=111):
        return self.window.sessoes_ativas[connection_id]["pagina"]

    def test_conectar_abre_aba_e_tela_dentro_do_app(self):
        self.conectar()
        pagina = self.pagina()
        self.assertIsNotNone(pagina)
        self.assertIs(self.window.pages.currentWidget(), pagina)
        self.assertEqual(pagina.estado, "encaixada")
        self.assertEqual(pagina.nome_label.text(), "NOTEBOOK-01")
        self.assertIn("123 456 789", pagina.codigo_label.text())
        self.assertRegex(
            pagina.cronometro_label.text(), r"00:00:0\d"
        )
        self.assertTrue(pagina.botao_encerrar.isEnabled())
        self.assertEqual(self.window.barra_sessoes.quantidade(), 1)
        self.assertEqual(
            self.window.barra_sessoes.selecionada_id, 111
        )

    def test_pagina_sessao_sem_botoes_simulados(self):
        self.conectar()
        pagina = self.pagina()
        self.window.show()
        QApplication.processEvents()
        botoes = pagina.findChildren(QPushButton)
        self.assertEqual(
            {botao.text() for botao in botoes},
            {"Encerrar", "Tentar encaixar", "Trazer para frente",
             "Janela separada"},
        )
        # Encaixada, aparecem Encerrar e o escape Janela
        # separada; os do fallback ficam escondidos e nenhuma
        # grade inventada ocupa a tela.
        visiveis = [b.text() for b in botoes if b.isVisible()]
        self.assertEqual(
            set(visiveis), {"Encerrar", "Janela separada"})
        textos = {
            rotulo.text()
            for rotulo in pagina.findChildren(QLabel)
        }
        for inventado in (
            "Navegador", "Documentos", "Configurações", "Rádio",
            "Arquivos", "Lixeira",
        ):
            self.assertNotIn(inventado, textos)

    def test_alternar_abas_e_home_sem_desconectar(self):
        self.conectar()
        self.conectar(222, "987654321", "Linux Mint", "Linux Mint 22")
        self.assertIs(
            self.window.pages.currentWidget(), self.pagina(222)
        )
        self.window.barra_sessoes.abas[111].clicada.emit(111)
        self.assertIs(
            self.window.pages.currentWidget(), self.pagina(111)
        )
        self.assertEqual(len(self.window.sessoes_ativas), 2)
        # MAXCAST volta ao Dashboard; + Nova conexão funciona com
        # as duas sessões abertas.
        self.window.barra_sessoes.botao_home.click()
        self.assertEqual(self.window.pages.currentIndex(), 0)
        self.window.barra_sessoes.botao_nova_conexao.click()
        self.assertEqual(self.window.pages.currentIndex(), 1)
        self.assertEqual(len(self.window.sessoes_ativas), 2)

    def test_fallback_janela_nao_localizada_e_tentar_de_novo(self):
        self.gerenciador.janelas_por_codigo.clear()
        self.conectar()
        pagina = self.pagina()
        self.assertEqual(pagina.estado, "separada")
        self.assertIn(
            "janela separada", pagina.fallback_titulo.text()
        )
        self.assertFalse(pagina.botao_trazer_frente.isEnabled())
        self.assertFalse(pagina.botao_encerrar.isEnabled())
        self.assertIn(
            "localizada com segurança",
            pagina.botao_encerrar.toolTip(),
        )
        # A janela aparece depois: Tentar encaixar resolve.
        self.gerenciador.janelas_por_codigo["123456789"] = JanelaRemota(
            1001, pid=111, titulo="123456789 - RustDesk",
            processo="rustdesk",
        )
        pagina.botao_tentar_encaixar.click()
        self.assertEqual(pagina.estado, "encaixada")
        self.assertTrue(pagina.botao_encerrar.isEnabled())

    def test_fallback_wayland_mantem_conexao(self):
        self.gerenciador.erro = ErroEncaixe(
            "Neste Linux (Wayland) não dá para encaixar a janela "
            "de outro programa dentro do Maxcast."
        )
        self.conectar()
        pagina = self.pagina()
        self.assertEqual(pagina.estado, "separada")
        self.assertIn("Wayland", pagina.fallback_mensagem.text())
        self.assertIn(111, self.window.sessoes_ativas)
        self.assertEqual(
            len(self.window.banco_atendimentos.listar_em_andamento()),
            1,
        )

    def test_window_id_do_ipc_dispensa_localizar(self):
        self.conectar(window_id=5555, process_id=4321)
        self.assertEqual(self.gerenciador.obtidas, [5555])
        self.assertEqual(self.gerenciador.localizacoes, [])
        self.assertEqual(self.pagina().estado, "encaixada")
        self.assertEqual(
            self.window.sessoes_ativas[111]["janela"].window_id, 5555
        )

    def test_encerrar_pede_fechamento_e_desconectar_remove(self):
        self.conectar()
        self.conectar(222, "987654321", "Linux Mint", "Linux Mint 22")
        pagina = self.pagina(222)
        pagina.botao_encerrar.click()
        self.assertEqual(self.gerenciador.fechadas, [1002])
        self.assertEqual(pagina.botao_encerrar.text(), "Encerrando…")
        # Só some quando o IPC confirma o fim; a outra é selecionada.
        self.assertIn(222, self.window.sessoes_ativas)
        self.window.processar_evento_ipc(
            EventoIPC("disconnected", 222)
        )
        self.assertNotIn(222, self.window.sessoes_ativas)
        self.assertIs(
            self.window.pages.currentWidget(), self.pagina(111)
        )
        self.assertEqual(self.window.barra_sessoes.quantidade(), 1)

    def test_janela_que_some_remove_sessao(self):
        self.conectar()
        from datetime import datetime, timedelta
        sessao = self.window.sessoes_ativas[111]
        sessao["janela_identificada_em"] = (
            datetime.now() - timedelta(seconds=30))
        self.gerenciador.existentes.discard(1001)
        for _ in range(3):
            self.window._verificar_janelas_sessoes()
        self.assertNotIn(111, self.window.sessoes_ativas)
        self.assertEqual(self.window.barra_sessoes.quantidade(), 0)
        self.assertEqual(
            len(self.window.banco_atendimentos.listar_em_andamento()),
            0,
        )

    def test_clique_dentro_do_maxcast_nunca_esconde_nem_fecha(self):
        # Relato 02/01: clicar em qualquer lugar do Maxcast
        # fora da janela remota fechava a janela da conexao.
        self.conectar()
        self.window.show()
        self.window.activateWindow()
        QApplication.processEvents()
        # Ativa desconhecida (moldura/auxiliar) e ativa nula
        # na transicao do clique: overlay continua na aba.
        for ativa in (999999, None, 0):
            self.gerenciador.ativa = ativa
            self.gerenciador.overlays_mostrados.clear()
            self.window._sincronizar_overlays()
            self.assertFalse(self.window._usuario_em_outro_app)
            self.assertIn(
                (1001, True), self.gerenciador.overlays_mostrados)
            self.assertIn(111, self.window.sessoes_ativas)

    def test_outro_app_esconde_mas_nao_encerra_e_volta(self):
        self.conectar()
        self.window.show()
        QApplication.processEvents()
        # Outro app de verdade: Maxcast inativo + ativa alheia.
        with patch.object(
                MainWindow, "isActiveWindow", return_value=False), \
                patch.object(
                    QApplication, "activeWindow",
                    return_value=None):
            self.gerenciador.ativa = 424242
            self.window._sincronizar_overlays()
            self.assertTrue(self.window._usuario_em_outro_app)
            self.assertIn(
                (1001, False), self.gerenciador.overlays_mostrados)
            # Janela nao respondendo escondida nao encerra.
            self.gerenciador.existentes.discard(1001)
            for _ in range(5):
                self.window._verificar_janelas_sessoes()
            self.assertIn(111, self.window.sessoes_ativas)
        # Voltou ao Maxcast: overlay reaparece, sessao viva.
        self.gerenciador.existentes.add(1001)
        self.gerenciador.ativa = int(self.window.winId())
        self.window._sincronizar_overlays()
        self.assertFalse(self.window._usuario_em_outro_app)
        self.assertIn(
            (1001, True), self.gerenciador.overlays_mostrados)
        self.assertIn(111, self.window.sessoes_ativas)

    def test_configuracao_desligada_volta_ao_comportamento_antigo(self):
        self.assertTrue(self.config.conexoes_dentro_app)
        self.window.configuracoes_page.toggle_dentro_app.setChecked(
            False
        )
        self.assertFalse(self.config.conexoes_dentro_app)
        # Persistiu no arquivo.
        recarregada = Configuracoes(self.config.caminho)
        self.assertFalse(recarregada.conexoes_dentro_app)

        self.window.show_page(0)
        self.conectar()
        self.assertIsNone(
            self.window.sessoes_ativas[111]["pagina"]
        )
        self.assertEqual(self.window.pages.currentIndex(), 0)

        # Ligar de novo cria a página da sessão já ativa.
        self.window.configuracoes_page.toggle_dentro_app.setChecked(
            True
        )
        self.assertIsNotNone(
            self.window.sessoes_ativas[111]["pagina"]
        )
        self.assertEqual(self.pagina().estado, "encaixada")

        # Desligar devolve a janela e remove a página.
        self.window.configuracoes_page.toggle_dentro_app.setChecked(
            False
        )
        self.assertEqual(self.gerenciador.liberadas, [1001])
        self.assertIsNone(
            self.window.sessoes_ativas[111]["pagina"]
        )

    def test_temas_na_pagina_da_sessao(self):
        self.conectar()
        pagina = self.pagina()
        self.window.definir_preferencia_tema("claro")
        self.assertIn(
            THEMES["light"]["surface"], pagina.styleSheet()
        )
        self.window.definir_preferencia_tema("escuro")
        self.assertIn(
            THEMES["dark"]["surface"], pagina.styleSheet()
        )


class TestJanelaRemotaLogica(unittest.TestCase):
    def test_ambiente_grafico(self):
        self.assertEqual(
            ambiente_grafico({"WAYLAND_DISPLAY": "wayland-1"}, "Linux"),
            "wayland",
        )
        self.assertEqual(
            ambiente_grafico({"DISPLAY": ":0"}, "Linux"), "x11"
        )
        self.assertEqual(ambiente_grafico({}, "Windows"), "windows")
        self.assertEqual(ambiente_grafico({}, "Linux"), "outro")

    def test_escolher_janela_segura(self):
        certa = JanelaRemota(
            1, 10, "123456789 - RustDesk", "rustdesk"
        )
        principal = JanelaRemota(2, 10, "RustDesk", "rustdesk")
        outro_app = JanelaRemota(
            3, 11, "123456789 - Editor", "editor"
        )
        self.assertIs(
            escolher_janela(
                [principal, outro_app, certa], "123456789", ""
            ),
            certa,
        )
        # Janela principal sozinha não é sessão.
        self.assertIsNone(escolher_janela([principal], "", ""))
        # Empate entre duas iguais: não encaixa a errada.
        gemea = JanelaRemota(
            4, 12, "123456789 - RustDesk", "rustdesk"
        )
        self.assertIsNone(
            escolher_janela([certa, gemea], "123456789", "")
        )
        # Já usada por outra sessão: excluída.
        self.assertIsNone(
            escolher_janela([certa], "123456789", "", excluir_ids=[1])
        )

    def test_ipc_com_e_sem_window_id(self):
        sem = interpretar_evento(json.dumps({
            "event": "connected", "connection_id": 7,
        }))
        self.assertIsNone(sem.window_id)
        com = interpretar_evento(json.dumps({
            "event": "connected", "connection_id": 7,
            "window_handle": 999, "pid": 42,
            "window_title": "123456789 - RustDesk",
        }))
        self.assertEqual(com.window_id, 999)
        self.assertEqual(com.process_id, 42)
        self.assertEqual(com.window_title, "123456789 - RustDesk")
        with self.assertRaises(ValueError):
            interpretar_evento(json.dumps({
                "event": "connected", "connection_id": 7,
                "window_id": -1,
            }))
        with self.assertRaises(ValueError):
            interpretar_evento(json.dumps({
                "event": "connected", "connection_id": 7,
                "window_id": True,
            }))


if __name__ == "__main__":
    unittest.main()


class TestChromeSessao(unittest.TestCase):
    def test_sessao_amplia_area_e_voltar_restaura(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as pasta:
            config = Configuracoes(Path(pasta) / "c.json")
            banco = BancoAtendimentos(Path(pasta) / "a.db")
            with patch.object(
                    MainWindow, "iniciar_servidor_ipc"):
                janela = MainWindow(
                    banco_atendimentos=banco, configuracoes=config,
                    gerenciador_janela=GerenciadorFake())
            janela._ajustar_chrome_sessao(True)
            self.assertTrue(janela.sidebar.isHidden())
            self.assertTrue(janela._header.isHidden())
            janela._ajustar_chrome_sessao(False)
            self.assertFalse(janela.sidebar.isHidden())
            self.assertFalse(janela._header.isHidden())
            janela.close()
