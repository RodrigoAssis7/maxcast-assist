import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel, QLineEdit

from app.client.janela_remota import JanelaRemota, escolher_janela
from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import Configuracoes
from app.ui.main import MainWindow, modo_teste_sessao_ativo
from app.ui.sessao_teste import (
    CODIGO_TESTE,
    CONNECTION_ID_TESTE,
    NOME_TESTE,
    TITULO_JANELA_TESTE,
    criar_janela_teste,
)


class ProcessoFake:
    def __init__(self, pid=777):
        self.pid = pid
        self.encerrado = False
        self.morto = False

    def poll(self):
        return 0 if self.encerrado else None

    def terminate(self):
        self.encerrado = True

    def kill(self):
        self.morto = True
        self.encerrado = True

    def wait(self, timeout=None):
        return 0


class GerenciadorFake:
    def __init__(self):
        self.localizacoes = []
        self.fechadas = []
        self.liberadas = []
        self.existentes = set()
        self.janela_teste = JanelaRemota(
            2001, pid=777, titulo=TITULO_JANELA_TESTE,
            processo="python3",
        )

    def ambiente(self):
        return "x11"

    def localizar(self, peer_id="", peer_name="", excluir_ids=(),
                  pid_esperado=None, titulo_esperado=""):
        self.localizacoes.append(
            (peer_id, peer_name, pid_esperado, titulo_esperado)
        )
        if (
            pid_esperado == 777
            and titulo_esperado == TITULO_JANELA_TESTE
        ):
            return self.janela_teste
        return None

    def preparar_encaixe(self, janela, area):
        self.existentes.add(janela.window_id)
        return QLabel("Tela de teste encaixada")

    def liberar(self, janela):
        self.liberadas.append(janela.window_id)

    def redimensionar(self, janela, area):
        pass

    def focar(self, janela, area=None):
        return True

    def trazer_para_frente(self, janela):
        return True

    def fechar(self, janela):
        self.fechadas.append(janela.window_id)
        return True

    def existe(self, janela):
        return janela.window_id in self.existentes


class TestModoTesteSessao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        pasta = Path(self.tempdir.name)
        self.banco = BancoAtendimentos(pasta / "teste.db")
        self.config = Configuracoes(pasta / "configuracoes.json")
        self.gerenciador = GerenciadorFake()
        self.processo = ProcessoFake()
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow(
                banco_atendimentos=self.banco,
                configuracoes=self.config,
                gerenciador_janela=self.gerenciador,
                modo_teste=True,
            )

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.tempdir.cleanup()

    def iniciar(self):
        with patch(
            "app.ui.main.subprocess.Popen",
            return_value=self.processo,
        ) as popen:
            self.assertTrue(self.window.iniciar_sessao_teste())
        return popen

    def test_ativacao_so_por_variavel_de_ambiente(self):
        self.assertTrue(
            modo_teste_sessao_ativo({"MAXCAST_TESTE_SESSAO": "1"})
        )
        self.assertTrue(
            modo_teste_sessao_ativo({"MAXCAST_TESTE_SESSAO": "sim"})
        )
        self.assertFalse(modo_teste_sessao_ativo({}))
        self.assertFalse(
            modo_teste_sessao_ativo({"MAXCAST_TESTE_SESSAO": "0"})
        )
        self.assertFalse(
            modo_teste_sessao_ativo({"MAXCAST_TESTE_SESSAO": ""})
        )

    def test_sem_modo_teste_nada_acontece(self):
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            janela = MainWindow(
                banco_atendimentos=BancoAtendimentos(
                    Path(self.tempdir.name) / "normal.db"
                ),
                configuracoes=self.config,
                gerenciador_janela=GerenciadorFake(),
                modo_teste=False,
            )
        try:
            QApplication.processEvents()
            self.assertEqual(janela.sessoes_ativas, {})
            self.assertIsNone(janela._processo_teste)
        finally:
            janela.close()
            janela.deleteLater()

    def test_sessao_teste_encaixa_sem_gravar_no_banco(self):
        popen = self.iniciar()
        # Processo filho de verdade seria a janela de teste, sem
        # herdar a variável que ligaria o modo de novo.
        comando = popen.call_args.args[0]
        self.assertEqual(comando[1:], ["-m", "app.ui.sessao_teste"])
        self.assertNotIn(
            "MAXCAST_TESTE_SESSAO", popen.call_args.kwargs["env"]
        )

        sessao = self.window.sessoes_ativas[CONNECTION_ID_TESTE]
        self.assertTrue(sessao["teste"])
        self.assertEqual(sessao["nome"], NOME_TESTE)
        self.assertEqual(sessao["peer_id"], CODIGO_TESTE)
        # Mesmo caminho de localização, com PID/título exatos.
        self.assertEqual(
            self.gerenciador.localizacoes[-1],
            (CODIGO_TESTE, NOME_TESTE, 777, TITULO_JANELA_TESTE),
        )
        pagina = sessao["pagina"]
        self.assertEqual(pagina.estado, "encaixada")
        self.assertIs(self.window.pages.currentWidget(), pagina)
        self.assertTrue(pagina.botao_encerrar.isEnabled())
        # Nenhum atendimento falso no banco.
        self.assertEqual(self.banco.listar_em_andamento(), [])
        self.assertEqual(self.banco.listar_atendimentos(), [])

        # Alternar para o Dashboard e voltar não encerra nada.
        self.window.barra_sessoes.botao_home.click()
        self.assertEqual(self.window.pages.currentIndex(), 0)
        self.window.barra_sessoes.abas[
            CONNECTION_ID_TESTE
        ].clicada.emit(CONNECTION_ID_TESTE)
        self.assertIs(self.window.pages.currentWidget(), pagina)
        self.assertFalse(self.processo.encerrado)

    def test_encerrar_fecha_janela_processo_e_aba(self):
        self.iniciar()
        pagina = self.window.sessoes_ativas[
            CONNECTION_ID_TESTE
        ]["pagina"]
        pagina.botao_encerrar.click()
        self.assertEqual(self.gerenciador.fechadas, [2001])
        self.assertTrue(self.processo.encerrado)
        self.assertNotIn(
            CONNECTION_ID_TESTE, self.window.sessoes_ativas
        )
        self.assertEqual(self.window.barra_sessoes.quantidade(), 0)
        self.assertIsNone(self.window._processo_teste)
        self.assertEqual(self.banco.listar_atendimentos(), [])

    def test_fechar_maxcast_nao_deixa_processo_orfao(self):
        self.iniciar()
        self.window.close()
        self.assertTrue(self.processo.encerrado)
        # A janela fictícia não é "devolvida" para a área de
        # trabalho como uma sessão real seria.
        self.assertEqual(self.gerenciador.liberadas, [])

    def test_janela_teste_fechada_remove_aba_sem_banco(self):
        self.iniciar()
        self.processo.encerrado = True
        self.window._verificar_janelas_sessoes()
        self.assertNotIn(
            CONNECTION_ID_TESTE, self.window.sessoes_ativas
        )
        self.assertEqual(self.banco.listar_atendimentos(), [])

    def test_validacao_exata_da_janela_de_teste(self):
        certa = JanelaRemota(
            1, 777, TITULO_JANELA_TESTE, "python3"
        )
        pid_errado = JanelaRemota(
            2, 778, TITULO_JANELA_TESTE, "python3"
        )
        titulo_errado = JanelaRemota(3, 777, "Outra", "python3")
        self.assertIs(
            escolher_janela(
                [pid_errado, titulo_errado, certa],
                CODIGO_TESTE, NOME_TESTE,
                pid_esperado=777,
                titulo_esperado=TITULO_JANELA_TESTE,
            ),
            certa,
        )
        self.assertIsNone(
            escolher_janela(
                [pid_errado, titulo_errado],
                CODIGO_TESTE, NOME_TESTE,
                pid_esperado=777,
                titulo_esperado=TITULO_JANELA_TESTE,
            )
        )
        # Sem os parâmetros de teste, janela que não é do
        # RustDesk continua rejeitada como antes.
        self.assertIsNone(
            escolher_janela([certa], CODIGO_TESTE, NOME_TESTE)
        )

    def test_janela_de_teste_limpa_com_campo_de_teclado(self):
        janela = criar_janela_teste()
        try:
            self.assertEqual(
                janela.windowTitle(), TITULO_JANELA_TESTE
            )
            textos = {
                rotulo.text()
                for rotulo in janela.findChildren(QLabel)
            }
            self.assertIn("Tela de teste", textos)
            self.assertTrue(
                any("tela do cliente" in t for t in textos)
            )
            campo = janela.findChild(QLineEdit, "campoTesteTeclado")
            self.assertIsNotNone(campo)
        finally:
            janela.close()
            janela.deleteLater()


if __name__ == "__main__":
    unittest.main()
