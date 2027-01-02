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


class TestRecuperacaoSocket(unittest.TestCase):
    """Arquivo morto recupera; servidor vivo nunca é roubado."""

    def setUp(self):
        self.diretorio = tempfile.TemporaryDirectory()
        self.caminho = os.path.join(
            self.diretorio.name, "maxcast-assist.sock"
        )
        self.servidores = []

    def tearDown(self):
        for servidor in self.servidores:
            servidor.encerrar()
        self.diretorio.cleanup()

    def _servidor(self):
        servidor = ServidorIPC(
            callback=lambda evento: None, caminho=self.caminho
        )
        self.servidores.append(servidor)
        return servidor

    def test_caminho_livre_sobe_e_limpa_ao_fechar(self):
        servidor = self._servidor()
        servidor.iniciar()
        self.assertTrue(servidor.ativo)
        self.assertTrue(os.path.exists(self.caminho))
        servidor.encerrar()
        self.assertFalse(os.path.exists(self.caminho))

    def test_arquivo_morto_recupera_sozinho(self):
        # Simula execução anterior que caiu sem limpar: socket
        # criado e fechado sem unlink.
        morto = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        morto.bind(self.caminho)
        morto.close()
        self.assertTrue(os.path.exists(self.caminho))

        servidor = self._servidor()
        servidor.iniciar()
        self.assertTrue(servidor.ativo)
        permissoes = os.stat(self.caminho).st_mode & 0o777
        self.assertEqual(permissoes, 0o600)

    def test_servidor_vivo_nao_e_roubado(self):
        primeiro = self._servidor()
        primeiro.iniciar()
        inode = os.lstat(self.caminho).st_ino

        segundo = self._servidor()
        with self.assertRaisesRegex(RuntimeError, "Outra instância"):
            segundo.iniciar()
        self.assertFalse(segundo.ativo)
        # Arquivo e servidor original intactos.
        self.assertEqual(os.lstat(self.caminho).st_ino, inode)
        self.assertTrue(primeiro.ativo)
        # Encerrar o que nunca subiu não apaga o arquivo do outro.
        segundo.encerrar()
        self.assertTrue(os.path.exists(self.caminho))

    def test_arquivo_comum_nao_e_apagado(self):
        with open(self.caminho, "w", encoding="utf-8") as arquivo:
            arquivo.write("não apague")
        servidor = self._servidor()
        with self.assertRaises(RuntimeError):
            servidor.iniciar()
        with open(self.caminho, encoding="utf-8") as arquivo:
            self.assertEqual(arquivo.read(), "não apague")


class TestIPCSemQuebraDeLinha(TestServidorIPC):
    def test_evento_sem_newline_e_fechando_chega(self):
        # Fork pode escrever o JSON e fechar sem "\n": o resto
        # nao pode ser descartado em silencio.
        mensagem = json.dumps({
            "event": "connected", "connection_id": 777,
        })
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.connect(self.caminho)
            c.sendall(mensagem.encode("utf-8"))
        self.assertTrue(self.evento_recebido.wait(timeout=2))
        self.assertEqual(self.eventos[0].connection_id, 777)
