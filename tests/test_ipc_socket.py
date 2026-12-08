import json
import os
import socket
import tempfile
import threading
import time
import unittest

from app.client.ipc import ServidorIPC, EventoIPC


class TestServidorIPC(unittest.TestCase):

    def setUp(self):
        self.diretorio = tempfile.TemporaryDirectory()
        self.caminho = os.path.join(
            self.diretorio.name,
            "maxcast-assist.sock"
        )
        self.evento_recebido = threading.Event()
        self.eventos = []

        def callback(evento):
            self.eventos.append(evento)
            self.evento_recebido.set()

        self.servidor = ServidorIPC(
            callback=callback,
            caminho=self.caminho
        )
        self.servidor.iniciar()

    def tearDown(self):
        self.servidor.encerrar()
        self.diretorio.cleanup()

    def test_receber_evento_connected(self):
        mensagem = json.dumps({
            "event": "connected",
            "connection_id": 123
        }) + "\n"

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cliente:
            cliente.connect(self.caminho)
            cliente.sendall(mensagem.encode("utf-8"))

        self.assertTrue(
            self.evento_recebido.wait(timeout=2),
            "O servidor não recebeu o evento."
        )

        self.assertEqual(
            self.eventos[0],
            EventoIPC(
                event="connected",
                connection_id=123
            )
        )

    def test_ignorar_evento_invalido(self):
        mensagem = json.dumps({
            "event": "evento_invalido",
            "connection_id": 123
        }) + "\n"

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cliente:
            cliente.connect(self.caminho)
            cliente.sendall(mensagem.encode("utf-8"))

        time.sleep(0.2)

        self.assertEqual(self.eventos, [])

    def test_permissao_restrita_do_socket(self):
        permissoes = os.stat(self.caminho).st_mode & 0o777
        self.assertEqual(permissoes, 0o600)



    def test_receber_multiplos_eventos(self):
        mensagens = [
            {"event": "connected", "connection_id": 123},
            {"event": "disconnected", "connection_id": 123},
        ]

        dados = b"".join(
            (json.dumps(mensagem) + "\n").encode("utf-8")
            for mensagem in mensagens
        )

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cliente:
            cliente.connect(self.caminho)
            cliente.sendall(dados)

        limite = time.monotonic() + 2

        while len(self.eventos) < 2 and time.monotonic() < limite:
            time.sleep(0.01)

        self.assertEqual(len(self.eventos), 2)
        self.assertEqual(self.eventos[0].event, "connected")
        self.assertEqual(self.eventos[1].event, "disconnected")

    def test_callback_com_erro_nao_interrompe_servidor(self):
        callback_executado = threading.Event()

        def callback_com_erro(evento):
            callback_executado.set()
            raise RuntimeError("Erro proposital")

        self.servidor.encerrar()
        self.servidor = ServidorIPC(
            callback=callback_com_erro,
            caminho=self.caminho
        )
        self.servidor.iniciar()

        mensagem = json.dumps({
            "event": "connected",
            "connection_id": 123
        }) + "\n"

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cliente:
            cliente.connect(self.caminho)
            cliente.sendall(mensagem.encode("utf-8"))

        self.assertTrue(
            callback_executado.wait(timeout=2),
            "O callback não foi executado."
        )
        self.assertTrue(self.servidor._thread.is_alive())

    def test_xdg_runtime_dir_ausente(self):
        from unittest.mock import patch

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(
                RuntimeError,
                "XDG_RUNTIME_DIR"
            ):
                ServidorIPC(callback=lambda evento: None)

    def test_conexao_inativa_nao_bloqueia_proximo_cliente(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as inativo:
            inativo.connect(self.caminho)

            time.sleep(2.5)

            mensagem = json.dumps({
                "event": "connected",
                "connection_id": 456
            }) + "\n"

            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cliente:
                cliente.settimeout(3)
                cliente.connect(self.caminho)
                cliente.sendall(mensagem.encode("utf-8"))

                self.assertTrue(
                    self.evento_recebido.wait(timeout=3),
                    "O servidor não recebeu o evento após a conexão inativa."
                )

        self.assertEqual(self.eventos[0].connection_id, 456)
if __name__ == "__main__":
    unittest.main()
