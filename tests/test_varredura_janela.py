"""Varredura repetida da janela da sessão (logs reais 25/12/2026).

Fluxo real decisivo: snapshot sem RustDesk no clique e UMA
única janela genérica 'rustdesk' 912x713 surge depois, filha do
Maxcast — é a janela da sessão do --connect, não uma principal
local (a "principal" das screenshots era o RustDesk dentro da
área de trabalho remota). Ela encaixa após o IPC connected ou
após espera curta. Principal de verdade só é a que já existia
antes do clique; duas genéricas posteriores se separam pela
ordem de surgimento.
"""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

from app.client.janela_remota import (
    JanelaRemota,
    avaliar_janelas_sessao,
    escolher_candidata_sessao,
)
from app.client.ipc import EventoIPC
from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import Configuracoes
from app.ui.main import MainWindow


def janela_generica(window_id, largura=912, altura=713):
    return JanelaRemota(
        window_id, 19783, "rustdesk", "rustdesk",
        largura, altura,
        classe="Rustdesk rustdesk",
        tipo="_NET_WM_WINDOW_TYPE_NORMAL",
        ppid=os.getpid(),
    )


class GerenciadorFake:
    def __init__(self, janelas=()):
        self.janelas = list(janelas)
        self.listagens = 0
        self.existentes = set()

    def ambiente(self):
        return "x11"

    def listar_janelas(self):
        self.listagens += 1
        return list(self.janelas)

    def localizar(self, **_kwargs):
        return None

    def preparar_encaixe(self, janela, area):
        self.existentes.add(janela.window_id)
        return QLabel("Tela remota encaixada")

    def liberar(self, janela):
        pass

    def redimensionar(self, janela, area):
        pass

    def focar(self, janela):
        return True

    def trazer_para_frente(self, janela):
        return True

    def fechar(self, janela):
        self.janelas = [
            j for j in self.janelas
            if j.window_id != janela.window_id
        ]
        self.existentes.discard(janela.window_id)
        return True

    def existe(self, janela):
        return any(
            j.window_id == janela.window_id for j in self.janelas
        )


class TestAvaliarJanelas(unittest.TestCase):
    def test_snapshot_vazio_realizado_e_principal_conhecida(self):
        principal = janela_generica(10)
        sessao = janela_generica(20, 1400, 900)
        # Snapshot vazio realizado: principal ainda não conhecida
        # é candidata na avaliação, mas a sessão posterior, com a
        # principal já conhecida, é a escolhida.
        escolhida = escolher_candidata_sessao(
            [principal, sessao], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
        )
        self.assertEqual(escolhida.window_id, 20)
        candidatas, avaliacoes = avaliar_janelas_sessao(
            [principal, sessao], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
        )
        self.assertEqual(
            [j.window_id for j in candidatas], [20]
        )
        motivos = {j.window_id: m for j, _c, m in avaliacoes}
        self.assertIn("principal provável", motivos[10])
        self.assertIn("nova desde o clique", motivos[20])

    def test_duas_genericas_juntas_sao_ambiguas(self):
        principal = janela_generica(10)
        sessao = janela_generica(20, 1400, 900)
        self.assertIsNone(escolher_candidata_sessao(
            [principal, sessao], "987654321",
            snapshot_realizado=True,
        ))


class TestVarreduraRepetida(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        pasta = Path(self.tempdir.name)
        self.banco = BancoAtendimentos(pasta / "teste.db")
        self.config = Configuracoes(pasta / "configuracoes.json")
        self.gerenciador = GerenciadorFake()
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow(
                banco_atendimentos=self.banco,
                configuracoes=self.config,
                gerenciador_janela=self.gerenciador,
            )

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.tempdir.cleanup()

    def conectar_ui(self, codigo="987654321"):
        with patch("app.ui.main.RustDesk.conectar"):
            self.window.dashboard_codigo_input.setText(codigo)
            self.assertTrue(self.window.conectar_pelo_dashboard())
        return [
            cid for cid, sessao in self.window.sessoes_ativas.items()
            if sessao["peer_id"] == codigo
        ][0]

    def test_fluxo_real_janela_unica_encaixa_apos_connected(self):
        # Snapshot sem RustDesk: --connect abre direto a sessão.
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        self.assertEqual(sessao["janelas_antes"], set())
        self.assertTrue(sessao["snapshot_janelas_realizado"])

        # Única janela genérica grande + auxiliar 10x10, como no
        # log real. Não é principal: é sessão provável aguardando
        # o connected por um instante.
        self.gerenciador.janelas = [
            janela_generica(10),
            JanelaRemota(11, 19783, "rustdesk", "rustdesk", 10, 10,
                         classe="Rustdesk rustdesk"),
        ]
        self.window._detectar_janelas_sessoes()
        self.assertEqual(sessao["estado_conexao"], "aguardando")
        self.assertFalse(sessao["encaixada"])
        self.assertIsNone(sessao["principal_provavel_id"])
        self.assertEqual(sessao["janela_sessao_provavel_id"], 10)

        # IPC connected confirma: encaixa a mesma janela única.
        self.window._confirmar_sessao(connection_id)
        self.assertEqual(sessao["estado_conexao"], "conectada")
        self.assertTrue(sessao["encaixada"])
        self.assertEqual(sessao["janela"].window_id, 10)
        self.assertEqual(len(self.banco.listar_em_andamento()), 1)

    def test_janela_unica_encaixa_apos_espera_sem_connected(self):
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        self.gerenciador.janelas = [janela_generica(10)]
        self.window._detectar_janelas_sessoes()
        self.assertFalse(sessao["encaixada"])
        # Passou a espera curta pelo connected e continua sendo
        # a única janela, filha do Maxcast: encaixa.
        sessao["janela_provavel_desde"] = (
            datetime.now() - timedelta(seconds=30)
        )
        sessao["janelas_vistas_em"][10] = (
            sessao["janela_provavel_desde"]
        )
        self.window._detectar_janelas_sessoes()
        self.assertTrue(sessao["encaixada"])
        self.assertEqual(sessao["janela"].window_id, 10)

    def test_authorization_pending_nao_encaixa_connected_encaixa(self):
        # Relato real: encaixar durante a autorização/senha
        # travou a conexão em "Conectando..." por 1m35 mesmo
        # aceitando no outro PC. Pending não encaixa; a janela
        # fica separada para a senha e encaixa no connected.
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        self.gerenciador.janelas = [janela_generica(10)]
        self.window._detectar_janelas_sessoes()
        self.assertFalse(sessao["encaixada"])
        self.window.processar_evento_ipc(EventoIPC(
            event="authorization_pending",
            connection_id=4242,
            peer_id="987654321",
        ))
        self.assertFalse(sessao["encaixada"])
        self.assertEqual(sessao["estado_conexao"], "aguardando")
        # Varreduras durante a autorização também não encaixam.
        self.window._detectar_janelas_sessoes()
        self.assertFalse(sessao["encaixada"])
        # Connected confirma a autenticação: encaixa na hora.
        self.window.processar_evento_ipc(EventoIPC(
            event="connected",
            connection_id=4242,
            peer_id="987654321",
        ))
        self.assertTrue(sessao["encaixada"])
        self.assertEqual(sessao["janela"].window_id, 10)
        self.assertIn(
            "dentro do Maxcast Assist",
            self.window.page_description.text(),
        )

    def test_reserva_sem_connected_e_30s(self):
        # Reserva só se o connected não chegar: 30s foi o
        # encaixe tardio que completou a conexão no teste real;
        # 3s travou em "Conectando...".
        from app.ui.main import ESPERA_CONNECTED_JANELA_UNICA
        self.assertEqual(
            ESPERA_CONNECTED_JANELA_UNICA.total_seconds(), 30
        )
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        self.gerenciador.janelas = [janela_generica(10)]
        self.window._detectar_janelas_sessoes()
        sessao["janela_provavel_desde"] = (
            datetime.now() - timedelta(seconds=10)
        )
        self.window._detectar_janelas_sessoes()
        self.assertFalse(sessao["encaixada"])
        sessao["janela_provavel_desde"] = (
            datetime.now() - timedelta(seconds=31)
        )
        self.window._detectar_janelas_sessoes()
        self.assertTrue(sessao["encaixada"])

    def test_janela_provavel_sumiu_encerra_sessao(self):
        # Desconectou pelo outro PC ainda em "Conectando...":
        # sem IPC disconnected (só vem autenticado), a janela
        # provável que some encerra aba e para o cronômetro.
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        self.gerenciador.janelas = [janela_generica(10)]
        self.window._detectar_janelas_sessoes()
        self.assertEqual(sessao["janela_sessao_provavel_id"], 10)
        self.gerenciador.janelas = []
        self.window._verificar_janelas_sessoes()
        self.assertNotIn(
            connection_id, self.window.sessoes_ativas
        )
        self.assertEqual(
            self.window.barra_sessoes.quantidade(), 0
        )

    def test_duas_genericas_mesma_varredura_nao_encaixa(self):
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        self.gerenciador.janelas = [
            janela_generica(10),
            janela_generica(20, 1400, 900),
        ]
        self.window._detectar_janelas_sessoes()
        self.assertFalse(sessao["encaixada"])
        self.window._detectar_janelas_sessoes()
        self.assertFalse(sessao["encaixada"])

    def test_segunda_sessao_nao_rouba_janela_da_primeira(self):
        primeira = self.conectar_ui("987654321")
        self.gerenciador.janelas = [janela_generica(10)]
        self.window._detectar_janelas_sessoes()
        self.window._confirmar_sessao(primeira)
        sessao_primeira = self.window.sessoes_ativas[primeira]
        self.assertEqual(sessao_primeira["janela"].window_id, 10)

        segunda = self.conectar_ui("123456789")
        self.gerenciador.janelas.append(
            janela_generica(30, 1300, 850)
        )
        self.window._confirmar_sessao(segunda)
        sessao_segunda = self.window.sessoes_ativas[segunda]
        self.assertTrue(sessao_segunda["encaixada"])
        self.assertEqual(sessao_segunda["janela"].window_id, 30)
        self.assertEqual(sessao_primeira["janela"].window_id, 10)

    def test_principal_ja_aberta_antes_do_clique(self):
        self.gerenciador.janelas = [janela_generica(10)]
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        self.assertEqual(sessao["janelas_antes"], {10})
        self.gerenciador.janelas.append(
            janela_generica(20, 1400, 900)
        )
        self.window._detectar_janelas_sessoes()
        # Autorizando: não encaixa ainda.
        self.assertFalse(sessao["encaixada"])
        self.window._confirmar_sessao(connection_id)
        self.assertTrue(sessao["encaixada"])
        self.assertEqual(sessao["janela"].window_id, 20)
        self.assertEqual(sessao["principal_provavel_id"], 10)

    def test_tentar_encaixar_forca_varredura_apos_timeout(self):
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        self.gerenciador.janelas = [janela_generica(10)]
        self.window._detectar_janelas_sessoes()
        self.assertEqual(sessao["janela_sessao_provavel_id"], 10)
        self.assertIsNone(sessao["principal_provavel_id"])

        # Timeout da detecção automática: varredura periódica para.
        sessao["deteccao_deadline"] = (
            datetime.now() - timedelta(seconds=1)
        )
        self.gerenciador.janelas.append(
            janela_generica(20, 1400, 900)
        )
        listagens = self.gerenciador.listagens
        self.window._detectar_janelas_sessoes()
        self.assertEqual(self.gerenciador.listagens, listagens)
        self.assertFalse(sessao["encaixada"])

        # Botão força varredura nova completa e encaixa.
        sessao["pagina"].botao_tentar_encaixar.click()
        self.assertGreater(self.gerenciador.listagens, listagens)
        self.assertTrue(sessao["encaixada"])
        self.assertEqual(sessao["janela"].window_id, 20)

    def test_encerrar_aguardando_para_varredura(self):
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        sessao["pagina"].botao_encerrar.click()
        self.assertNotIn(connection_id, self.window.sessoes_ativas)
        listagens = self.gerenciador.listagens
        self.window._detectar_janelas_sessoes()
        self.assertEqual(self.gerenciador.listagens, listagens)

    def test_encaixa_sem_roubar_outra_aba(self):
        self.gerenciador.janelas = [janela_generica(10)]
        primeira = self.conectar_ui("987654321")
        self.gerenciador.janelas.append(
            janela_generica(20, 1400, 900)
        )
        self.window._detectar_janelas_sessoes()
        sessao_primeira = self.window.sessoes_ativas[primeira]
        sessao_primeira["janela_provavel_desde"] = (
            datetime.now() - timedelta(seconds=31)
        )
        self.window._detectar_janelas_sessoes()
        pagina_primeira = (
            self.window.sessoes_ativas[primeira]["pagina"]
        )
        self.assertIs(
            self.window.pages.currentWidget(), pagina_primeira
        )

        segunda = self.conectar_ui("123456789")
        self.gerenciador.janelas.append(
            janela_generica(30, 1300, 850)
        )
        self.window._detectar_janelas_sessoes()
        sessao_segunda = self.window.sessoes_ativas[segunda]
        sessao_segunda["janela_provavel_desde"] = (
            datetime.now() - timedelta(seconds=31)
        )
        # Técnico voltou para a aba da primeira sessão.
        self.window.selecionar_sessao(primeira)
        self.window._detectar_janelas_sessoes()
        self.assertTrue(sessao_segunda["encaixada"])
        self.assertEqual(sessao_segunda["janela"].window_id, 30)
        # Técnico continua na aba que estava usando.
        self.assertIs(
            self.window.pages.currentWidget(), pagina_primeira
        )


if __name__ == "__main__":
    unittest.main()
