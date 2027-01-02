"""Recuperacao garantida do encaixe (prazo teste real 02/01/2027).

Encaixe forcado sem connected que nao confirma libera sozinho
para janela separada sem perder aba/atendimento/cronometro;
botao Janela separada faz o mesmo manualmente; saude ruim
repetida tambem libera e nao re-encaixa sozinho.
"""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

from app.client.ipc import EventoIPC
from app.client.janela_remota import JanelaRemota
from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import Configuracoes
from app.ui.main import MainWindow


class GerenciadorFake:
    def __init__(self):
        self.janelas = []
        self._janela_sessao = JanelaRemota(
            10, 19783, "rustdesk", "rustdesk", 912, 713,
            classe="Rustdesk rustdesk",
            tipo="_NET_WM_WINDOW_TYPE_NORMAL",
            ppid=os.getpid(),
        )
        self.liberadas = []
        self.saudavel = True
        self.motivo_saude = "ok"
        self.redimensionamentos = 0

    def ambiente(self):
        return "x11"

    def listar_janelas(self):
        return list(self.janelas)

    def localizar(self, **_kwargs):
        return self.janelas[0] if self.janelas else None

    def preparar_encaixe(self, janela, area):
        return QLabel("Tela remota encaixada")

    def liberar(self, janela):
        self.liberadas.append(janela.window_id)

    def redimensionar(self, janela, area):
        self.redimensionamentos += 1

    def focar(self, janela, area=None):
        return True

    def trazer_para_frente(self, janela):
        return True

    def fechar(self, janela):
        return True

    def existe(self, janela):
        return True

    def saude_encaixe(self, janela, area):
        return self.saudavel

    def saude_encaixe_detalhada(self, janela, area):
        return self.saudavel, self.motivo_saude


class TestRecuperacaoEncaixe(unittest.TestCase):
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

    def conectar_ui(self):
        with patch("app.ui.main.RustDesk.conectar"):
            self.window.dashboard_codigo_input.setText("987654321")
            self.assertTrue(self.window.conectar_pelo_dashboard())
        self.gerenciador.janelas = [self.gerenciador._janela_sessao]
        return [
            cid for cid, sessao in self.window.sessoes_ativas.items()
            if sessao["peer_id"] == "987654321"
        ][0]

    def encaixar_forcado(self):
        connection_id = self.conectar_ui()
        self.window._detectar_janelas_sessoes()
        sessao = self.window.sessoes_ativas[connection_id]
        self.assertFalse(sessao["encaixada"])
        sessao["pagina"].botao_tentar_encaixar.click()
        self.assertTrue(sessao["encaixada"])
        return connection_id, sessao

    def test_manual_sem_connected_nunca_libera_por_prazo(self):
        # Log real 01/01 23:43: manual liberava apos 15s sem IPC
        # = "desencaixa sozinho". Manual so sai pelo botao dele.
        connection_id, sessao = self.encaixar_forcado()
        inicio = sessao["inicio"]
        self.assertTrue(sessao["encaixe_manual"])
        sessao["encaixada_em"] = (
            datetime.now() - timedelta(minutes=10))
        for _ in range(5):
            self.window._vigiar_sessoes_encaixadas()
        self.assertTrue(sessao["encaixada"])
        self.assertEqual(self.gerenciador.liberadas, [])
        self.assertIn(connection_id, self.window.sessoes_ativas)
        self.assertEqual(sessao["inicio"], inicio)

    def test_janela_estavel_confirma_sem_ipc_e_encaixa(self):
        connection_id = self.conectar_ui()
        self.window._detectar_janelas_sessoes()
        sessao = self.window.sessoes_ativas[connection_id]
        self.assertEqual(sessao["estado_conexao"], "aguardando")
        # Primeira leitura registra a assinatura; estavel por
        # mais que o prazo confirma sem nenhum IPC.
        self.window._detectar_janelas_sessoes()
        sessao["janela_estavel_desde"] = (
            datetime.now() - timedelta(seconds=30))
        self.window._detectar_janelas_sessoes()
        self.assertEqual(sessao["estado_conexao"], "conectada")
        self.assertIsNotNone(sessao["confirmada_sem_ipc_em"])
        self.assertIsNone(sessao["ipc_connected_em"])
        self.assertEqual(len(self.banco.listar_em_andamento()), 1)
        # Apos estabilizacao curta, automatico encaixa sozinho.
        sessao["confirmada_sem_ipc_em"] = (
            datetime.now() - timedelta(seconds=10))
        self.window._detectar_janelas_sessoes()
        self.assertTrue(sessao["encaixada"])

    def test_botao_janela_separada_libera_sem_encerrar(self):
        connection_id = self.conectar_ui()
        self.window._detectar_janelas_sessoes()
        self.window.processar_evento_ipc(EventoIPC(
            "connected", 4242, "987654321", "NOTEBOOK-01",
            "Windows 11"))
        sessao = self.window.sessoes_ativas[connection_id]
        sessao["ipc_connected_em"] = (
            datetime.now() - timedelta(seconds=10))
        self.window._detectar_janelas_sessoes()
        self.assertTrue(sessao["encaixada"])
        pagina = sessao["pagina"]
        self.assertTrue(pagina.botao_liberar.isVisibleTo(pagina))
        pagina.botao_liberar.click()
        self.assertFalse(sessao["encaixada"])
        self.assertEqual(self.gerenciador.liberadas, [10])
        self.assertEqual(pagina.estado, "separada")
        # Atendimento continua em andamento, aba continua.
        self.assertEqual(len(self.banco.listar_em_andamento()), 1)
        self.assertIn(connection_id, self.window.sessoes_ativas)

    def test_saude_ruim_repetida_libera(self):
        _cid, sessao = self.encaixar_forcado()
        sessao["encaixe_forcado_sem_connected"] = False
        self.gerenciador.saudavel = False
        self.gerenciador.motivo_saude = "pai diferente (pai=1 area=2)"
        for _ in range(9):
            self.window._vigiar_sessoes_encaixadas()
        # Encaixe vivo pedido pelo usuario nao cai por poucas
        # falhas: carencia longa antes de liberar.
        self.assertTrue(sessao["encaixada"])
        self.window._vigiar_sessoes_encaixadas()
        self.assertFalse(sessao["encaixada"])
        self.assertEqual(self.gerenciador.liberadas, [10])


if __name__ == "__main__":
    unittest.main()


class TestFoto0101EncaixeManual(unittest.TestCase):
    """Foto 01/01: manual encaixa, corta, mouse morto, desencaixa."""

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

    def test_conectada_sem_ipc_nao_desencaixa_sozinha(self):
        # Cronometro rodando e sessao conectada, mas sem
        # ipc_connected_em registrado: nao liberar aos 15s.
        with patch("app.ui.main.RustDesk.conectar"):
            self.window.dashboard_codigo_input.setText("987654321")
            self.assertTrue(self.window.conectar_pelo_dashboard())
        self.gerenciador.janelas = [self.gerenciador._janela_sessao]
        cid = next(iter(self.window.sessoes_ativas))
        self.window._detectar_janelas_sessoes()
        sessao = self.window.sessoes_ativas[cid]
        sessao["estado_conexao"] = "conectada"
        sessao["atendimento_iniciado"] = True
        sessao["ipc_connected_em"] = None
        sessao["pagina"].botao_tentar_encaixar.click()
        self.assertTrue(sessao["encaixada"])
        sessao["encaixada_em"] = datetime.now() - timedelta(minutes=5)
        antes = self.gerenciador.redimensionamentos
        self.window._vigiar_sessoes_encaixadas()
        self.assertTrue(sessao["encaixada"])
        self.assertEqual(self.gerenciador.liberadas, [])
        # Vigia reaplica geometria da aba na tela a cada tick.
        self.assertGreater(self.gerenciador.redimensionamentos, antes)

    def test_saude_incerta_nao_conta_falha(self):
        with patch("app.ui.main.RustDesk.conectar"):
            self.window.dashboard_codigo_input.setText("987654321")
            self.assertTrue(self.window.conectar_pelo_dashboard())
        self.gerenciador.janelas = [self.gerenciador._janela_sessao]
        cid = next(iter(self.window.sessoes_ativas))
        self.window._detectar_janelas_sessoes()
        sessao = self.window.sessoes_ativas[cid]
        sessao["pagina"].botao_tentar_encaixar.click()
        sessao["encaixe_forcado_sem_connected"] = False
        self.gerenciador.saudavel = None
        self.gerenciador.motivo_saude = "ancestral oculto"
        for _ in range(15):
            self.window._vigiar_sessoes_encaixadas()
        self.assertTrue(sessao["encaixada"])
        self.assertEqual(sessao["falhas_saude_encaixe"], 0)

class TestCrashTentarEncaixarBlindagem(TestRecuperacaoEncaixe):
    def test_erro_inesperado_no_botao_nao_fecha_app(self):
        # Relato real 01/01 23:37: apertar Tentar encaixar
        # fechou o sistema. Erro inesperado no caminho do botao
        # vira janela separada + aviso, sessao/aba intactas.
        connection_id = self.conectar_ui()
        self.window._detectar_janelas_sessoes()
        sessao = self.window.sessoes_ativas[connection_id]

        def explode(janela, area):
            raise RuntimeError("falha nativa simulada")

        self.gerenciador.preparar_encaixe = explode
        sessao["pagina"].botao_tentar_encaixar.click()
        self.assertFalse(sessao["encaixada"])
        self.assertEqual(sessao["pagina"].estado, "separada")
        self.assertIn(connection_id, self.window.sessoes_ativas)
        # E da para tentar de novo depois do erro.
        self.gerenciador.preparar_encaixe = (
            lambda janela, area: QLabel("ok"))
        sessao["pagina"].botao_tentar_encaixar.click()
        self.assertTrue(sessao["encaixada"])

    def test_timer_geometria_reaplica(self):
        cid, sessao = self.encaixar_forcado()
        self.window.selecionar_sessao(cid)
        antes = self.gerenciador.redimensionamentos
        self.window._reaplicar_geometrias_encaixadas()
        self.assertGreater(
            self.gerenciador.redimensionamentos, antes)
        self.assertTrue(sessao["encaixada"])


class TestJanelaBrancaNaoConfirma(unittest.TestCase):
    """Foto 02/01: retangulo branco nao e sessao conectada."""

    def test_amostra_branca_e_conteudo(self):
        from PySide6.QtGui import QColor, QImage
        from app.ui.main import amostra_pintando
        branca = QImage(400, 300, QImage.Format_RGB32)
        branca.fill(QColor(255, 255, 255))
        self.assertFalse(amostra_pintando(branca))
        # Pagina de espera branca COM listra superior escura
        # e texto no meio: nao pode contar como pintura.
        espera = QImage(800, 600, QImage.Format_RGB32)
        espera.fill(QColor(255, 255, 255))
        for y in range(0, 40):
            for x in range(800):
                espera.setPixelColor(x, y, QColor(20, 20, 20))
        for y in range(280, 320):
            for x in range(350, 450):
                espera.setPixelColor(x, y, QColor(80, 80, 80))
        self.assertFalse(amostra_pintando(espera))
        tela = QImage(400, 300, QImage.Format_RGB32)
        tela.fill(QColor(30, 60, 90))
        self.assertTrue(amostra_pintando(tela))
        self.assertIsNone(amostra_pintando(QImage()))
