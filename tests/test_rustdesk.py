import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock, call

from app.client.rustdesk import RustDesk


class TestRustDesk(unittest.TestCase):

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

    def test_ambiente_pede_preenchimento_ao_fork(self):
        # Preencher a aba em qualquer resolucao de cliente
        # (1024x768 incluso) sem margem nem corte e sem
        # listra branca: pedido ao fork via ambiente; sem o
        # patch do fork, as variaveis sao ignoradas.
        ambiente = RustDesk.ambiente()
        self.assertEqual(
            ambiente.get("MAXCAST_ASSIST_PREENCHER"), "esticar")
        self.assertEqual(
            ambiente.get("MAXCAST_ASSIST_SEM_LISTRA"), "1")


class TestEscalaAdaptativa(unittest.TestCase):
    def test_grava_adaptive_preservando_resto(self):
        import tempfile
        with tempfile.TemporaryDirectory() as pasta:
            base = Path(pasta)
            (base / "RustDesk2.toml").write_text(
                "[options]\ntheme = 'dark'\n"
                "view-style = 'original'\n", encoding="utf-8")
            (base / "peers").mkdir()
            (base / "peers" / "123456789.toml").write_text(
                "username = 'pc'\nview_style = 'original'\n"
                "[options]\nfoo = 'bar'\n", encoding="utf-8")
            with patch.object(
                    RustDesk, "_pasta_config_rustdesk",
                    return_value=base):
                self.assertTrue(
                    RustDesk.garantir_escala_adaptativa(
                        "123456789"))
            global_ = (base / "RustDesk2.toml").read_text()
            self.assertIn("view-style = 'adaptive'", global_)
            self.assertIn("theme = 'dark'", global_)
            peer = (base / "peers" / "123456789.toml").read_text()
            self.assertIn("view_style = 'adaptive'", peer)
            self.assertIn("view-style = 'adaptive'", peer)
            self.assertIn("username = 'pc'", peer)
            self.assertIn("foo = 'bar'", peer)
            self.assertIn("collapse-toolbar = 'Y'", global_)
            self.assertIn("collapse-toolbar = 'Y'", peer)
            # Forma que o Flutter le (sublinhado).
            self.assertIn("collapse_toolbar = 'Y'", global_)
            self.assertIn("collapse_toolbar = 'Y'", peer)

    def test_cria_arquivos_quando_nao_existem(self):
        import tempfile
        with tempfile.TemporaryDirectory() as pasta:
            base = Path(pasta) / "rustdesk"
            with patch.object(
                    RustDesk, "_pasta_config_rustdesk",
                    return_value=base):
                self.assertTrue(
                    RustDesk.garantir_escala_adaptativa(
                        "123456789"))
            self.assertIn(
                "adaptive",
                (base / "RustDesk2.toml").read_text())
            self.assertIn(
                "adaptive",
                (base / "peers" / "123456789.toml").read_text())
