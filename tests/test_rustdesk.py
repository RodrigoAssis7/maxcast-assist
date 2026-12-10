import subprocess
import unittest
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
        mock_popen.assert_called_once_with(
            ["rustdesk", "--connect", "123456789"],
            start_new_session=True
        )

    @patch("app.client.rustdesk.subprocess.Popen")
    def test_conectar_remove_espacos_do_id(self, mock_popen):
        mock_popen.return_value = MagicMock(pid=1234)

        RustDesk.conectar(" 123456789 ")

        mock_popen.assert_called_once_with(
            ["rustdesk", "--connect", "123456789"],
            start_new_session=True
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
                call(
                    ["rustdesk", "--connect", "123456789"],
                    start_new_session=True
                ),
                call(
                    ["rustdesk", "--connect", "987654321"],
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


if __name__ == "__main__":
    unittest.main()
