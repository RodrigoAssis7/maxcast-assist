import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock, call

from app.client.rustdesk import RustDesk


class TestRustDesk(unittest.TestCase):

    def setUp(self):
        # conectar() grava a escala adaptativa no peer; nos testes
        # de subprocess isso e dublê (nunca toca na config real).
        patcher = patch.object(
            RustDesk, "preparar_escala_adaptativa",
            return_value=True)
        self.mock_escala = patcher.start()
        self.addCleanup(patcher.stop)

    @patch("app.client.rustdesk.subprocess.run")
    def test_obter_id(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="123456789",
            stderr=""
        )

        resultado = RustDesk.obter_id()

        self.assertEqual(resultado, "123456789")

    @patch("app.client.rustdesk.subprocess.run")
    def test_obter_id_com_retorno_vazio(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="",
            stderr=""
        )

        with self.assertRaises(RuntimeError):
            RustDesk.obter_id()

    @patch("app.client.rustdesk.subprocess.run")
    def test_obter_id_com_erro(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="Erro de execução"
        )

        with self.assertRaisesRegex(RuntimeError, "Erro de execução"):
            RustDesk.obter_id()

    @patch("app.client.rustdesk.subprocess.run")
    def test_obter_id_com_timeout(self, mock_run):
        mock_run.side_effect = subprocess.TimeoutExpired(
            cmd="rustdesk",
            timeout=10
        )

        with self.assertRaisesRegex(RuntimeError, "Tempo limite"):
            RustDesk.obter_id()

    @patch("app.client.rustdesk.subprocess.run")
    def test_obter_id_sem_rustdesk(self, mock_run):
        mock_run.side_effect = FileNotFoundError

        with self.assertRaisesRegex(RuntimeError, "não está instalado"):
            RustDesk.obter_id()

    @patch("app.client.rustdesk.subprocess.run")
    def test_obter_id_sem_permissao(self, mock_run):
        mock_run.side_effect = PermissionError

        with self.assertRaisesRegex(RuntimeError, "Sem permissão"):
            RustDesk.obter_id()

    def test_validar_id_valido(self):
        self.assertTrue(RustDesk.validar_id("132522024"))

    def test_validar_id_invalido(self):
        self.assertFalse(RustDesk.validar_id("abc123"))
        self.assertFalse(RustDesk.validar_id("123"))
        self.assertFalse(RustDesk.validar_id(None))

    @patch("app.client.rustdesk.subprocess.Popen")
    def test_conectar(self, mock_popen):
        mock_popen.return_value = MagicMock(pid=1234)

        resultado = RustDesk.conectar("123456789")

        self.assertEqual(resultado, 1234)
        chamada = mock_popen.call_args
        self.assertEqual(
            chamada.args[0],
            [RustDesk.EXECUTAVEL, "--connect", "123456789"]
        )
        self.assertTrue(chamada.kwargs["start_new_session"])
        self.assertIn(
            str(Path(RustDesk.EXECUTAVEL).resolve().parent),
            chamada.kwargs["env"]["LD_LIBRARY_PATH"]
        )

    @patch("app.client.rustdesk.subprocess.Popen")
    def test_conectar_remove_espacos_do_id(self, mock_popen):
        mock_popen.return_value = MagicMock(pid=1234)

        RustDesk.conectar(" 123456789 ")

        chamada = mock_popen.call_args
        self.assertEqual(
            chamada.args[0],
            [RustDesk.EXECUTAVEL, "--connect", "123456789"]
        )
        self.assertTrue(chamada.kwargs["start_new_session"])
        self.assertIn(
            str(Path(RustDesk.EXECUTAVEL).resolve().parent),
            chamada.kwargs["env"]["LD_LIBRARY_PATH"]
        )

    @patch("app.client.rustdesk.subprocess.Popen")
    def test_conectar_multiplas_sessoes(self, mock_popen):
        mock_popen.side_effect = [
            MagicMock(pid=1234),
            MagicMock(pid=5678)
        ]

        primeira = RustDesk.conectar("123456789")
        segunda = RustDesk.conectar("987654321")

        self.assertEqual(primeira, 1234)
        self.assertEqual(segunda, 5678)

        self.assertEqual(mock_popen.call_count, 2)
        self.assertEqual(
            mock_popen.call_args_list,
            [
                unittest.mock.call(
                    [RustDesk.EXECUTAVEL, "--connect", "123456789"],
                    env=RustDesk.ambiente(),
                    cwd=str(Path(RustDesk.EXECUTAVEL).resolve().parents[2]),
                    start_new_session=True
                ),
                unittest.mock.call(
                    [RustDesk.EXECUTAVEL, "--connect", "987654321"],
                    env=RustDesk.ambiente(),
                    cwd=str(Path(RustDesk.EXECUTAVEL).resolve().parents[2]),
                    start_new_session=True
                )
            ]
        )

    def test_conectar_com_id_invalido(self):
        with self.assertRaises(ValueError):
            RustDesk.conectar("abc123")

    def test_conectar_com_tipo_invalido(self):
        with self.assertRaises(ValueError):
            RustDesk.conectar(None)

    @patch("app.client.rustdesk.subprocess.Popen")
    def test_conectar_sem_rustdesk(self, mock_popen):
        mock_popen.side_effect = FileNotFoundError

        with self.assertRaisesRegex(RuntimeError, "não está instalado"):
            RustDesk.conectar("123456789")

    @patch("app.client.rustdesk.subprocess.Popen")
    def test_conectar_sem_permissao(self, mock_popen):
        mock_popen.side_effect = PermissionError

        with self.assertRaisesRegex(RuntimeError, "Sem permissão"):
            RustDesk.conectar("123456789")


    @patch("app.client.rustdesk.subprocess.Popen")
    @patch("app.client.rustdesk.os.access", return_value=True)
    @patch("app.client.rustdesk.os.path.isfile", return_value=True)
    def test_iniciar(self, mock_isfile, mock_access, mock_popen):
        mock_popen.return_value = MagicMock(pid=4321)
        processo = RustDesk.iniciar()
        self.assertEqual(processo.pid, 4321)
        chamada = mock_popen.call_args
        self.assertEqual(chamada.args[0], [RustDesk.EXECUTAVEL])
        self.assertTrue(chamada.kwargs["start_new_session"])
        self.assertIn(str(Path(RustDesk.EXECUTAVEL).resolve().parent), chamada.kwargs["env"]["LD_LIBRARY_PATH"])

    @patch("app.client.rustdesk.os.path.isfile", return_value=False)
    def test_iniciar_sem_rustdesk(self, mock_isfile):
        with self.assertRaisesRegex(RuntimeError, "não encontrado"):
            RustDesk.iniciar()

    @patch("app.client.rustdesk.os.access", return_value=False)
    @patch("app.client.rustdesk.os.path.isfile", return_value=True)
    def test_iniciar_sem_permissao(self, mock_isfile, mock_access):
        with self.assertRaisesRegex(RuntimeError, "não tem permissão"):
            RustDesk.iniciar()


if __name__ == "__main__":
    unittest.main()


class TestVariavelIPCNoFilho(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(
            RustDesk, "preparar_escala_adaptativa",
            return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_socket_ipc_chega_ao_processo_filho_linux(self):
        # Prova real: ambiente do conectar carrega
        # MAXCAST_ASSIST_SOCKET e um filho de verdade o recebe.
        import os
        import subprocess
        import sys
        from unittest.mock import patch, MagicMock

        caminho = "/run/user/1000/maxcast-assist.sock"
        with patch.dict(os.environ, {"MAXCAST_ASSIST_SOCKET": caminho}):
            ambiente = RustDesk.ambiente()
            self.assertEqual(
                ambiente.get("MAXCAST_ASSIST_SOCKET"), caminho)
            with patch(
                    "app.client.rustdesk.subprocess.Popen") as popen:
                popen.return_value = MagicMock(pid=1)
                RustDesk.conectar("123456789")
                env_filho = popen.call_args.kwargs["env"]
            self.assertEqual(
                env_filho.get("MAXCAST_ASSIST_SOCKET"), caminho)
            saida = subprocess.run(
                [sys.executable, "-c",
                 "import os;print(os.environ.get("
                 "'MAXCAST_ASSIST_SOCKET',''))"],
                env=ambiente, capture_output=True, text=True,
                timeout=10)
            self.assertEqual(saida.stdout.strip(), caminho)


class TestEscalaAdaptativa(unittest.TestCase):
    """Tela remota cortada dentro da aba (video 01/01).

    O padrao do RustDesk e view_style=original (imagem na
    resolucao remota, cortada numa area menor). Antes de
    conectar, o Maxcast grava adaptive no peers/<id>.toml.
    """

    def test_cria_peer_novo_adaptive(self):
        import tempfile
        with tempfile.TemporaryDirectory() as pasta:
            self.assertTrue(RustDesk.preparar_escala_adaptativa(
                "123456789", diretorio_config=pasta))
            arquivo = Path(pasta) / "peers" / "123456789.toml"
            self.assertEqual(
                arquivo.read_text(encoding="utf-8"),
                'view_style = "adaptive"\n')

    def test_troca_original_preservando_resto(self):
        import tempfile
        with tempfile.TemporaryDirectory() as pasta:
            peers = Path(pasta) / "peers"
            peers.mkdir(parents=True)
            arquivo = peers / "123456789.toml"
            arquivo.write_text(
                'password = [1, 2, 3]\n'
                'view_style = "original"\n'
                'size = [0, 0, 1920, 1080]\n'
                '\n[options]\n'
                'view_style = "original"\n',
                encoding="utf-8")
            self.assertTrue(RustDesk.preparar_escala_adaptativa(
                "123456789", diretorio_config=pasta))
            conteudo = arquivo.read_text(encoding="utf-8")
            self.assertIn('password = [1, 2, 3]', conteudo)
            self.assertIn('size = [0, 0, 1920, 1080]', conteudo)
            topo = conteudo.split("[options]")[0]
            self.assertIn('view_style = "adaptive"', topo)
            self.assertNotIn('"original"', topo)
            # A chave dentro de [options] nao e a de topo: intacta.
            self.assertIn(
                '[options]\nview_style = "original"', conteudo)

    def test_insere_antes_da_primeira_tabela(self):
        import tempfile
        with tempfile.TemporaryDirectory() as pasta:
            peers = Path(pasta) / "peers"
            peers.mkdir(parents=True)
            arquivo = peers / "123456789.toml"
            arquivo.write_text(
                '[info]\nplatform = "Windows"\n',
                encoding="utf-8")
            self.assertTrue(RustDesk.preparar_escala_adaptativa(
                "123456789", diretorio_config=pasta))
            linhas = arquivo.read_text(
                encoding="utf-8").splitlines()
            self.assertEqual(
                linhas[0], 'view_style = "adaptive"')
            self.assertIn('[info]', linhas)

    def test_conectar_prepara_escala_antes_do_connect(self):
        ordem = []
        with patch.object(
                RustDesk, "preparar_escala_adaptativa",
                side_effect=lambda _id: ordem.append("escala")), \
                patch("app.client.rustdesk.subprocess.Popen",
                      side_effect=lambda *a, **k: (
                          ordem.append("connect"),
                          MagicMock(pid=1))[1]):
            RustDesk.conectar("123456789")
        self.assertEqual(ordem, ["escala", "connect"])
