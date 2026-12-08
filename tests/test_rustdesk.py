
import subprocess
import unittest
from unittest.mock import patch, MagicMock

from app.client.rustdesk import RustDesk


class TestRustDesk(unittest.TestCase):

    def setUp(self):
        RustDesk._processo_conexao = None

    def test_validar_id_valido(self):
        self.assertTrue(RustDesk.validar_id("132522024"))

    def test_validar_id_invalido(self):
        self.assertFalse(RustDesk.validar_id("abc123"))
        self.assertFalse(RustDesk.validar_id("123"))
        self.assertFalse(RustDesk.validar_id(None))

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

    @patch("app.client.rustdesk.subprocess.Popen")
    def test_conectar(self, mock_popen):
        mock_popen.return_value = MagicMock(pid=1234)

        resultado = RustDesk.conectar("123456789")

        self.assertEqual(resultado, 1234)
        mock_popen.assert_called_once_with(
            ["rustdesk", "--connect", "123456789"],
            start_new_session=True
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

    def test_conexao_em_execucao_sem_processo(self):
        self.assertFalse(RustDesk.conexao_em_execucao())

    def test_conexao_em_execucao_processo_ativo(self):
        processo = MagicMock()
        processo.poll.return_value = None

        RustDesk._processo_conexao = processo

        self.assertTrue(RustDesk.conexao_em_execucao())

    def test_conexao_em_execucao_processo_encerrado(self):
        processo = MagicMock()
        processo.poll.return_value = 0

        RustDesk._processo_conexao = processo

        self.assertFalse(RustDesk.conexao_em_execucao())
        self.assertIsNone(RustDesk._processo_conexao)

    def test_encerrar_sem_processo(self):
        self.assertFalse(RustDesk.encerrar())

    def test_encerrar_processo(self):
        processo = MagicMock()
        processo.poll.return_value = None

        RustDesk._processo_conexao = processo

        resultado = RustDesk.encerrar()

        self.assertTrue(resultado)
        processo.terminate.assert_called_once()
        processo.wait.assert_called_once_with(timeout=5)
        self.assertIsNone(RustDesk._processo_conexao)

    def test_encerrar_processo_forcado(self):
        processo = MagicMock()
        processo.poll.return_value = None
        processo.wait.side_effect = [
            subprocess.TimeoutExpired("rustdesk", 5),
            0
        ]

        RustDesk._processo_conexao = processo

        resultado = RustDesk.encerrar()

        self.assertTrue(resultado)
        processo.terminate.assert_called_once()
        processo.kill.assert_called_once()
        self.assertEqual(processo.wait.call_count, 2)
        self.assertIsNone(RustDesk._processo_conexao)


if __name__ == "__main__":
    unittest.main()
