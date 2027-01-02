import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

from app.client.ipc import EventoIPC
from app.client.janela_remota import (
    ErroEncaixe,
    JanelaRemota,
    candidatas_sessao,
    escolher_candidata_sessao,
)
from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import Configuracoes
from app.ui.main import MainWindow


class GerenciadorFake:
    """Janelas controladas; detecção usa a lógica real."""

    def __init__(self):
        self.janelas = [
            # Janela principal do RustDesk já aberta antes.
            JanelaRemota(10, 50, "RustDesk", "rustdesk", 1000, 700),
        ]
        self.erro_encaixe = None
        self.fechadas = []
        self.existentes = set()

    def ambiente(self):
        return "x11"

    def listar_janelas(self):
        return list(self.janelas)

    def localizar(self, peer_id="", peer_name="", excluir_ids=(),
                  pid_esperado=None, titulo_esperado=""):
        return None

    def localizar_sessao(self, peer_id="", excluir_ids=(),
                         ids_antes=(), processo_esperado=""):
        return escolher_candidata_sessao(
            self.janelas, peer_id, excluir_ids, ids_antes,
            processo_esperado,
        )

    def preparar_encaixe(self, janela, area):
        if self.erro_encaixe is not None:
            raise self.erro_encaixe
        self.existentes.add(janela.window_id)
        return QLabel("Tela remota encaixada")

    def liberar(self, janela):
        pass

    def redimensionar(self, janela, area):
        pass

    def focar(self, janela, area=None):
        return True

    def trazer_para_frente(self, janela):
        return True

    def fechar(self, janela):
        self.fechadas.append(janela.window_id)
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


class TestDeteccaoSemIPC(unittest.TestCase):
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
        (connection_id,) = list(self.window.sessoes_ativas)
        return connection_id

    def abrir_janela_sessao(self, titulo="NOTEBOOK-01"):
        janela = JanelaRemota(
            20, 50, titulo, "rustdesk", 1400, 900
        )
        self.gerenciador.janelas.append(janela)
        self.gerenciador.existentes.add(20)
        return janela

    def test_conectar_cria_aba_aguardando_sem_atendimento(self):
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        self.assertEqual(sessao["estado_conexao"], "aguardando")
        self.assertEqual(self.window.barra_sessoes.quantidade(), 1)
        self.assertIn(
            "1 sessão ativa", self.window.session_status.text()
        )
        pagina = sessao["pagina"]
        self.assertEqual(pagina.estado, "aguardando")
        self.assertIn(
            "Aguardando a janela da sessão",
            pagina.fallback_titulo.text(),
        )
        # Sem confirmação, nenhum atendimento falso.
        self.assertEqual(self.banco.listar_atendimentos(), [])
        # Continua no Dashboard até a tela abrir.
        self.assertEqual(self.window.pages.currentIndex(), 0)

    def test_deteccao_sem_ipc_separada_e_registra_atendimento(self):
        connection_id = self.conectar_ui()
        # Título real pode ser o nome do computador, sem o código.
        self.abrir_janela_sessao()
        self.window._detectar_janelas_sessoes()
        sessao = self.window.sessoes_ativas[connection_id]
        # Sem IPC connected: identifica, mantem separada
        # utilizavel e nao encaixa automatico.
        self.assertEqual(sessao["estado_conexao"], "aguardando")
        self.assertFalse(sessao["encaixada"])
        self.assertEqual(sessao["pagina"].estado, "separada")
        # Sem IPC por muito tempo: confirma atendimento sem
        # encaixar, para nao perder o registro.
        sessao["janela_identificada_em"] = (
            datetime.now() - timedelta(seconds=60))
        self.window._detectar_janelas_sessoes()
        self.assertEqual(sessao["estado_conexao"], "conectada")
        self.assertFalse(sessao["encaixada"])
        self.assertEqual(sessao["pagina"].estado, "separada")
        em_andamento = self.banco.listar_em_andamento()
        self.assertEqual(len(em_andamento), 1)
        self.assertEqual(em_andamento[0]["peer_id"], "987654321")

    def test_ipc_tardio_reconcilia_sem_duplicar(self):
        connection_id = self.conectar_ui()
        self.abrir_janela_sessao()
        self.window._detectar_janelas_sessoes()

        # IPC chega depois, com outro connection_id e os dados.
        self.window.processar_evento_ipc(EventoIPC(
            "connected", 555, "987654321", "NOTEBOOK-01",
            "Windows 11",
        ))
        self.assertEqual(len(self.window.sessoes_ativas), 1)
        self.assertEqual(self.window.barra_sessoes.quantidade(), 1)
        em_andamento = self.banco.listar_em_andamento()
        self.assertEqual(len(em_andamento), 1)
        self.assertEqual(em_andamento[0]["peer_name"], "NOTEBOOK-01")
        self.assertEqual(
            em_andamento[0]["peer_platform"], "Windows 11"
        )
        sessao = self.window.sessoes_ativas[connection_id]
        self.assertEqual(sessao["nome"], "NOTEBOOK-01")
        self.assertEqual(sessao["ipc_connection_id"], 555)

        # Desconectar pelo IPC finaliza uma vez e remove a aba.
        self.window.processar_evento_ipc(
            EventoIPC("disconnected", 555)
        )
        self.assertEqual(self.window.sessoes_ativas, {})
        historico = self.banco.listar_atendimentos()
        self.assertEqual(len(historico), 1)
        self.assertEqual(historico[0]["status"], "finalizado")

    def test_fechar_janela_finaliza_sem_ipc(self):
        connection_id = self.conectar_ui()
        self.abrir_janela_sessao()
        self.window._detectar_janelas_sessoes()
        sessao = self.window.sessoes_ativas[connection_id]
        sessao["janela_identificada_em"] = (
            datetime.now() - timedelta(seconds=60))
        self.window._detectar_janelas_sessoes()
        # Cliente/usuário fecha a janela da sessão.
        self.gerenciador.janelas = [
            j for j in self.gerenciador.janelas
            if j.window_id != 20
        ]
        # Sumico confirmado em 3 ticks (minimizada/outro app
        # nao encerra a sessao, relato 02/01).
        for _ in range(3):
            self.window._verificar_janelas_sessoes()
        self.assertNotIn(connection_id, self.window.sessoes_ativas)
        self.assertEqual(self.window.barra_sessoes.quantidade(), 0)
        historico = self.banco.listar_atendimentos()
        self.assertEqual(len(historico), 1)
        self.assertEqual(historico[0]["status"], "finalizado")
        # IPC disconnected tardio não duplica nem quebra.
        self.window.processar_evento_ipc(
            EventoIPC("disconnected", 999, "987654321")
        )
        self.assertEqual(len(self.banco.listar_atendimentos()), 1)

    def test_encaixe_falhando_mantem_aba_e_atendimento(self):
        self.gerenciador.erro_encaixe = ErroEncaixe(
            "Não foi possível encaixar."
        )
        connection_id = self.conectar_ui()
        self.abrir_janela_sessao()
        self.window._detectar_janelas_sessoes()
        sessao0 = self.window.sessoes_ativas[connection_id]
        sessao0["janela_identificada_em"] = (
            datetime.now() - timedelta(seconds=60))
        self.window._detectar_janelas_sessoes()
        # Tentativa manual de encaixe falha sem quebrar nada.
        sessao0["pagina"].botao_tentar_encaixar.click()

        sessao = self.window.sessoes_ativas[connection_id]
        self.assertEqual(sessao["estado_conexao"], "conectada")
        self.assertEqual(sessao["pagina"].estado, "separada")
        self.assertTrue(
            sessao["pagina"].botao_encerrar.isEnabled()
        )
        self.assertEqual(len(self.banco.listar_em_andamento()), 1)
        self.assertIn(
            "1 sessão ativa", self.window.session_status.text()
        )

    def test_aguardando_sem_janela_avisa_e_pode_cancelar(self):
        connection_id = self.conectar_ui()
        sessao = self.window.sessoes_ativas[connection_id]
        sessao["inicio"] = datetime.now() - timedelta(seconds=30)
        self.window._detectar_janelas_sessoes()
        pagina = sessao["pagina"]
        self.assertIn(
            "Ainda não localizei a janela",
            pagina.fallback_mensagem.text(),
        )
        self.assertTrue(pagina.botao_encerrar.isEnabled())
        pagina.botao_encerrar.click()
        self.assertNotIn(connection_id, self.window.sessoes_ativas)
        self.assertEqual(self.banco.listar_atendimentos(), [])

    def test_candidatas_robustas(self):
        janelas = [
            JanelaRemota(1, 10, "RustDesk", "rustdesk", 1000, 700),
            JanelaRemota(2, 10, "NOTEBOOK-01", "rustdesk", 1400, 900),
            JanelaRemota(3, 11, "NOTEBOOK-01", "code", 1400, 900),
            JanelaRemota(4, 10, "Diálogo", "rustdesk", 400, 300),
        ]
        # Com snapshot: janela nova grande do RustDesk vence.
        escolhida = escolher_candidata_sessao(
            janelas, "987654321", ids_antes=[1]
        )
        self.assertEqual(escolhida.window_id, 2)
        # Sem snapshot e sem código no título, ambíguo não rouba.
        self.assertIsNone(
            escolher_candidata_sessao(janelas, "987654321")
        )
        # Código no título identifica mesmo sem snapshot.
        com_codigo = JanelaRemota(
            5, 10, "987654321", "rustdesk", 1400, 900
        )
        self.assertEqual(
            escolher_candidata_sessao(
                [*janelas, com_codigo], "987654321"
            ).window_id,
            5,
        )
        # Janela principal nunca é candidata.
        self.assertNotIn(
            1,
            [j.window_id for j in candidatas_sessao(janelas)],
        )


if __name__ == "__main__":
    unittest.main()
