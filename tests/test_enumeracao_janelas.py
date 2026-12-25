"""Enumeração completa de janelas (log real 25/12/2026).

A varredura só enxergava a principal 'rustdesk' 912x713 e uma
auxiliar 10x10, mas a screenshot mostrava também a janela da
sessão: ela pertence a outro processo/classe e era filtrada
antes de ser vista. A avaliação agora olha toda janela grande
top-level, com salvaguardas para não encaixar a errada.
"""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from app.client.janela_remota import (
    JanelaRemota,
    avaliar_janelas_sessao,
    escolher_candidata_sessao,
)
from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import Configuracoes
from app.ui.main import MainWindow
from tests.test_varredura_janela import GerenciadorFake, janela_generica


def janela_sessao_outro_processo(window_id=20, ppid=None):
    # Como a janela perdida no log: título só com o código,
    # processo/classe sem "rustdesk".
    return JanelaRemota(
        window_id, 21099, "987 654 321", "flutter",
        1400, 900, classe="Flutter flutter",
        tipo="_NET_WM_WINDOW_TYPE_NORMAL",
        x=100, y=50, map_state=2, ppid=ppid,
    )


class TestAvaliacaoCompleta(unittest.TestCase):
    def test_sessao_outro_processo_aparece_e_e_escolhida(self):
        principal = janela_generica(10)
        sessao = janela_sessao_outro_processo()
        candidatas, avaliacoes = avaliar_janelas_sessao(
            [principal, sessao], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
            conectado=True, pid_proprio=999,
        )
        self.assertEqual([j.window_id for j in candidatas], [20])
        # A janela perdida agora aparece no diagnóstico.
        self.assertEqual(
            {j.window_id for j, _c, _m in avaliacoes}, {10, 20}
        )
        escolhida = escolher_candidata_sessao(
            [principal, sessao], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
            conectado=True, pid_proprio=999,
        )
        self.assertEqual(escolhida.window_id, 20)

    def test_outro_processo_sem_codigo_so_apos_connected(self):
        principal = janela_generica(10)
        sessao = JanelaRemota(
            20, 21099, "", "flutter", 1400, 900,
            classe="Flutter flutter",
            tipo="_NET_WM_WINDOW_TYPE_NORMAL", map_state=2,
        )
        # Antes do connected: não arrisca janela sem relação.
        self.assertIsNone(escolher_candidata_sessao(
            [principal, sessao], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
            conectado=False, pid_proprio=999,
        ))
        # Depois do connected e sendo a única grande nova: é ela.
        escolhida = escolher_candidata_sessao(
            [principal, sessao], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
            conectado=True, pid_proprio=999,
        )
        self.assertEqual(escolhida.window_id, 20)

    def test_filho_do_rustdesk_e_candidata_antes_do_connected(self):
        principal = janela_generica(10)
        sessao = janela_sessao_outro_processo(ppid=19783)
        sessao = JanelaRemota(
            sessao.window_id, sessao.pid, "", sessao.processo,
            sessao.largura, sessao.altura, classe=sessao.classe,
            tipo=sessao.tipo, map_state=2, ppid=19783,
        )
        escolhida = escolher_candidata_sessao(
            [principal, sessao], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
            conectado=False, pid_proprio=999,
        )
        self.assertEqual(escolhida.window_id, 20)

    def test_janela_do_proprio_maxcast_excluida(self):
        principal = janela_generica(10)
        propria = JanelaRemota(
            30, 999, "Maxcast Assist", "python3", 1500, 950,
            classe="MaxcastAssist maxcast-assist",
            tipo="_NET_WM_WINDOW_TYPE_NORMAL", map_state=2,
        )
        candidatas, avaliacoes = avaliar_janelas_sessao(
            [principal, propria], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
            conectado=True, pid_proprio=999,
        )
        self.assertEqual(candidatas, [])
        motivos = {j.window_id: m for j, _c, m in avaliacoes}
        self.assertIn("próprio Maxcast", motivos[30])

    def test_duas_grandes_novas_sem_relacao_ambiguo(self):
        principal = janela_generica(10)
        uma = JanelaRemota(
            20, 21099, "", "flutter", 1400, 900,
            tipo="_NET_WM_WINDOW_TYPE_NORMAL", map_state=2,
        )
        outra = JanelaRemota(
            21, 22000, "Navegador", "firefox", 1500, 950,
            classe="Firefox firefox",
            tipo="_NET_WM_WINDOW_TYPE_NORMAL", map_state=2,
        )
        self.assertIsNone(escolher_candidata_sessao(
            [principal, uma, outra], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
            conectado=True, pid_proprio=999,
        ))

    def test_janela_grande_ja_aberta_antes_nao_e_sessao(self):
        navegador = JanelaRemota(
            40, 22000, "Navegador", "firefox", 1500, 950,
            classe="Firefox firefox",
            tipo="_NET_WM_WINDOW_TYPE_NORMAL", map_state=2,
        )
        self.assertIsNone(escolher_candidata_sessao(
            [navegador], "987654321",
            ids_antes=[40], snapshot_realizado=True,
            conectado=True, pid_proprio=999,
        ))

    def test_reutilizacao_so_com_codigo_e_connected(self):
        # Única grande do RustDesk, conhecida, mas com o código
        # no título após connected: sessão reutilizou a janela.
        janela = JanelaRemota(
            10, 19783, "987654321", "rustdesk", 1400, 900,
            classe="Rustdesk rustdesk",
            tipo="_NET_WM_WINDOW_TYPE_NORMAL", map_state=2,
        )
        escolhida = escolher_candidata_sessao(
            [janela], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
            conectado=True, pid_proprio=999,
        )
        self.assertEqual(escolhida.window_id, 10)
        # Sem connected, conhecida nunca é encaixada.
        self.assertIsNone(escolher_candidata_sessao(
            [janela], "987654321",
            ids_conhecidas=[10], snapshot_realizado=True,
            conectado=False, pid_proprio=999,
        ))


class TestLogSemSpam(unittest.TestCase):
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

    def test_varredura_identica_nao_repete_log(self):
        with patch("app.ui.main.RustDesk.conectar"):
            self.window.dashboard_codigo_input.setText("987654321")
            self.assertTrue(self.window.conectar_pelo_dashboard())
        self.gerenciador.janelas = [janela_generica(10)]
        with patch("app.ui.main._log_encaixe") as log:
            self.window._detectar_janelas_sessoes()
            # Segunda varredura reflete a principal aprendida;
            # daí em diante, idêntica não repete.
            self.window._detectar_janelas_sessoes()
            linhas_primeira = log.call_count
            self.assertGreater(linhas_primeira, 0)
            # Mesma varredura de novo: nenhuma linha repetida.
            self.window._detectar_janelas_sessoes()
            self.assertEqual(log.call_count, linhas_primeira)
            # Forçada (Tentar encaixar): loga de novo.
            connection_id = next(
                iter(self.window.sessoes_ativas)
            )
            self.window._varrer_sessao(connection_id, forcar=True)
            self.assertGreater(log.call_count, linhas_primeira)


if __name__ == "__main__":
    unittest.main()
