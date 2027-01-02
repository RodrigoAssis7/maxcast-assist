"""Compatibilidade Windows, testável no Linux.

O IPC TCP/token, os caminhos por sistema, o subprocess e o
encaixe de janela são exercitados de verdade ou com dublê do
user32. O que estes testes NÃO provam: rodar no Windows real
(PySide6, rustdesk.exe modificado, SetParent numa sessão de
verdade) — isso só o teste em máquina Windows prova.
"""

import json
import os
import socket
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.client.ipc import ServidorIPC
from app.client.janela_remota import (
    ErroEncaixe,
    GerenciadorJanelaRemota,
    JanelaRemota,
)
from app.client.plataforma import (
    ambiente_rustdesk,
    caminho_rustdesk_padrao,
    diretorio_dados_padrao,
    diretorio_trabalho_rustdesk,
    opcoes_processo_desanexado,
)
from app.client.rustdesk import RustDesk


def _esperar(condicao, limite=3.0):
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        if condicao():
            return True
        time.sleep(0.01)
    return condicao()


class TestIpcWindowsTcp(unittest.TestCase):
    def setUp(self):
        self.eventos = []
        self.servidor = ServidorIPC(
            callback=self.eventos.append, sistema="win32"
        )
        self.servidor.iniciar()
        variaveis = self.servidor.variaveis_ambiente()
        self.endereco = variaveis["MAXCAST_ASSIST_IPC_ADDR"]
        self.token = variaveis["MAXCAST_ASSIST_IPC_TOKEN"]
        host, porta = self.endereco.rsplit(":", 1)
        self.host, self.porta = host, int(porta)

    def tearDown(self):
        self.servidor.encerrar()

    def _conectar(self):
        cliente = socket.create_connection(
            (self.host, self.porta), timeout=3
        )
        cliente.settimeout(3)
        return cliente

    def _enviar(self, cliente, *mensagens):
        dados = b"".join(
            (json.dumps(m) + "\n").encode("utf-8") for m in mensagens
        )
        cliente.sendall(dados)

    def test_somente_loopback_e_porta_dinamica(self):
        self.assertEqual(self.host, "127.0.0.1")
        self.assertGreater(self.porta, 0)
        self.assertEqual(self.servidor.modo, "tcp")
        self.assertTrue(self.servidor.ativo)
        # Token forte, gerado com secrets (nunca vazio/curto).
        self.assertGreaterEqual(len(self.token), 32)

    def test_evento_autenticado_e_multiplos_eventos(self):
        with self._conectar() as cliente:
            self._enviar(
                cliente,
                {"auth": self.token},
                {"event": "connected", "connection_id": 7,
                 "peer_id": "123456789", "peer_name": "PC-01",
                 "hwnd": 999, "pid": 4321},
                {"event": "disconnected", "connection_id": 7},
            )
            self.assertTrue(_esperar(lambda: len(self.eventos) == 2))
        self.assertEqual(self.eventos[0].event, "connected")
        self.assertEqual(self.eventos[0].window_id, 999)
        self.assertEqual(self.eventos[0].process_id, 4321)
        self.assertEqual(self.eventos[1].event, "disconnected")

    def test_sem_autenticacao_nao_processa_evento(self):
        with self._conectar() as cliente:
            self._enviar(
                cliente,
                {"event": "connected", "connection_id": 7},
            )
        time.sleep(0.3)
        self.assertEqual(self.eventos, [])

    def test_token_errado_fecha_sem_processar(self):
        with self._conectar() as cliente:
            self._enviar(
                cliente,
                {"auth": "token-errado"},
                {"event": "connected", "connection_id": 7},
            )
        time.sleep(0.3)
        self.assertEqual(self.eventos, [])
        # Servidor continua vivo para a próxima conexão válida.
        with self._conectar() as cliente:
            self._enviar(
                cliente,
                {"auth": self.token},
                {"event": "connected", "connection_id": 8},
            )
            self.assertTrue(_esperar(lambda: len(self.eventos) == 1))
        self.assertEqual(self.eventos[0].connection_id, 8)

    def test_eventos_invalidos_ignorados_sem_derrubar(self):
        with self._conectar() as cliente:
            cliente.sendall(
                (json.dumps({"auth": self.token}) + "\n").encode()
            )
            cliente.sendall(b"isso nao e json\n")
            self._enviar(
                cliente,
                {"event": "evento_invalido", "connection_id": 1},
                {"event": "connected", "connection_id": -1},
                {"event": "connected", "connection_id": 9},
            )
            self.assertTrue(_esperar(lambda: len(self.eventos) == 1))
        self.assertEqual(self.eventos[0].connection_id, 9)

    def test_conexao_inativa_nao_bloqueia_outra(self):
        inativo = self._conectar()
        try:
            with self._conectar() as cliente:
                self._enviar(
                    cliente,
                    {"auth": self.token},
                    {"event": "connected", "connection_id": 10},
                )
                self.assertTrue(
                    _esperar(lambda: len(self.eventos) == 1)
                )
        finally:
            inativo.close()

    def test_encerrar_para_de_aceitar(self):
        self.servidor.encerrar()
        self.assertFalse(self.servidor.ativo)
        with self.assertRaises(OSError):
            socket.create_connection(
                (self.host, self.porta), timeout=1
            )
        # Encerrar de novo não levanta.
        self.servidor.encerrar()

    def test_token_nao_aparece_em_repr_nem_no_caminho(self):
        self.assertNotIn(self.token, self.servidor.caminho)
        self.assertNotIn(self.token, repr(self.servidor.__dict__.get(
            "caminho")))


class TestCaminhosPorSistema(unittest.TestCase):
    def test_dados_windows_localappdata(self):
        pasta = diretorio_dados_padrao(
            env={"LOCALAPPDATA": r"C:\Users\rodrigo\AppData\Local"},
            sistema="win32",
            home=Path(r"C:\Users\rodrigo"),
        )
        self.assertEqual(
            str(pasta).replace("/", "\\"),
            r"C:\Users\rodrigo\AppData\Local\MaxcastAssist",
        )

    def test_dados_linux_preservado(self):
        pasta = diretorio_dados_padrao(
            env={}, sistema="linux", home=Path("/home/rodrigo")
        )
        self.assertEqual(
            pasta,
            Path("/home/rodrigo/.local/share/maxcast-assist"),
        )

    def test_rustdesk_windows_prefere_existente(self):
        env = {
            "LOCALAPPDATA": r"C:\Users\rodrigo\AppData\Local",
            "ProgramFiles": r"C:\Program Files",
        }
        caminho = caminho_rustdesk_padrao(
            env=env, sistema="win32",
            home=Path(r"C:\Users\rodrigo"),
            existe=lambda p: str(p).endswith(
                r"Programs\RustDesk\rustdesk.exe".replace("\\", "/")
            ) or "Programs" in str(p),
        )
        self.assertIn("rustdesk.exe", caminho)
        self.assertIn("Programs", caminho)

    def test_rustdesk_windows_sem_nenhum_aponta_embutido(self):
        # Download unico: sem nenhum RustDesk, o caminho esperado
        # e o embutido no pacote (rustdesk/rustdesk.exe ao lado
        # do app), nao mais o fork de desenvolvimento.
        caminho = caminho_rustdesk_padrao(
            env={}, sistema="win32",
            home=Path(r"C:\Users\rodrigo"),
            existe=lambda p: False,
            pasta_app=Path(r"C:\MaxcastAssist"),
        )
        self.assertTrue(caminho.endswith("rustdesk.exe"))
        self.assertIn("rustdesk", caminho)

    def test_rustdesk_env_forcado_vence(self):
        caminho = caminho_rustdesk_padrao(
            env={"MAXCAST_RUSTDESK_BIN": r"D:\ferramentas\rd.exe"},
            sistema="win32", home=Path(r"C:\Users\rodrigo"),
        )
        self.assertEqual(caminho, r"D:\ferramentas\rd.exe")

    def test_rustdesk_linux_fork_quando_existe(self):
        caminho = caminho_rustdesk_padrao(
            env={}, sistema="linux", home=Path("/home/rodrigo"),
            existe=lambda p: "rustdesk-source" in str(p),
            pasta_app=Path("/opt/maxcast-assist"),
        )
        self.assertEqual(
            caminho,
            "/home/rodrigo/Documentos/rustdesk-source/rustdesk"
            "/target/release/rustdesk",
        )


class TestProcessoPorSistema(unittest.TestCase):
    def test_ambiente_windows_path_sem_ld_library(self):
        ambiente = ambiente_rustdesk(
            r"C:\Program Files\RustDesk\rustdesk.exe",
            env={"PATH": r"C:\Windows", "LD_LIBRARY_PATH": "/x"},
            sistema="win32",
        )
        self.assertNotIn("LD_LIBRARY_PATH", ambiente)
        self.assertIn("RustDesk", ambiente["PATH"].split(";")[0])

    def test_ambiente_linux_preservado(self):
        ambiente = ambiente_rustdesk(
            "/home/rodrigo/Documentos/rustdesk-source/rustdesk"
            "/target/release/rustdesk",
            env={"LD_LIBRARY_PATH": "/outra"},
            sistema="linux",
        )
        self.assertTrue(
            ambiente["LD_LIBRARY_PATH"].endswith(
                os.pathsep + "/outra"
            )
        )

    def test_ambiente_linux_sem_pyinstaller_mei(self):
        # Sessao em branco 02/01: atendente do pacote
        # PyInstaller repassava _MEI ao RustDesk embutido.
        ambiente = ambiente_rustdesk(
            "/opt/maxcast-assist/rustdesk/rustdesk",
            env={
                "LD_LIBRARY_PATH": "/tmp/_MEI12345:/tmp/_MEI12345/PySide6",
                "LD_LIBRARY_PATH_ORIG": "/usr/lib/orig",
                "_MEIPASS": "/tmp/_MEI12345",
                "_PYI_ARCHIVE_FILE": "/opt/app",
            },
            sistema="linux",
        )
        self.assertNotIn("_MEI", ambiente["LD_LIBRARY_PATH"])
        self.assertIn("/usr/lib/orig", ambiente["LD_LIBRARY_PATH"])
        self.assertNotIn("_MEIPASS", ambiente)
        self.assertNotIn("LD_LIBRARY_PATH_ORIG", ambiente)

    def test_ambiente_windows_sem_pyinstaller_mei(self):
        ambiente = ambiente_rustdesk(
            r"C:\MaxcastAssist\rustdesk\rustdesk.exe",
            env={"PATH": r"C:\Users\x\AppData\Local\Temp\_MEI999;C:\Windows"},
            sistema="win32",
        )
        self.assertNotIn("_MEI", ambiente["PATH"])
        self.assertIn(r"C:\Windows", ambiente["PATH"])

    def test_opcoes_windows_sem_posix(self):
        opcoes = opcoes_processo_desanexado(sistema="win32")
        self.assertNotIn("start_new_session", opcoes)
        self.assertIn("creationflags", opcoes)

    def test_opcoes_linux_preservadas(self):
        self.assertEqual(
            opcoes_processo_desanexado(sistema="linux"),
            {"start_new_session": True},
        )

    def test_cwd_windows_pasta_do_exe(self):
        cwd = diretorio_trabalho_rustdesk(
            r"C:\Program Files\RustDesk\rustdesk.exe",
            sistema="win32",
        )
        self.assertIn("RustDesk", cwd)

    @patch("app.client.rustdesk.subprocess.Popen")
    @patch("app.client.rustdesk.opcoes_processo_desanexado",
           return_value={"creationflags": 0x208, "close_fds": True})
    def test_conectar_windows_creationflags(self, _opcoes, mock_popen):
        mock_popen.return_value = MagicMock(pid=777)
        self.assertEqual(RustDesk.conectar("123456789"), 777)
        kwargs = mock_popen.call_args.kwargs
        self.assertNotIn("start_new_session", kwargs)
        self.assertEqual(kwargs["creationflags"], 0x208)


class _User32Falso:
    """Dublê mínimo do user32 para o encaixe Windows."""

    def __init__(self, pai_muda=True):
        self.estilos = {-16: 0x00CF0000, -20: 0x00040100}
        self.pai = 0
        self.pai_muda = pai_muda
        self.chamadas = []
        self.retangulo = (100, 80, 1100, 780)

    def IsWindow(self, hwnd):
        return hwnd == 555

    def IsWindowVisible(self, hwnd):
        return True

    def GetParent(self, hwnd):
        return self.pai

    def SetParent(self, hwnd, pai):
        self.chamadas.append(("SetParent", hwnd, pai))
        if self.pai_muda:
            self.pai = pai or 0
            return pai or 1
        return 0

    def GetWindowLongPtrW(self, hwnd, indice):
        return self.estilos[indice]

    def SetWindowLongPtrW(self, hwnd, indice, valor):
        self.chamadas.append(("SetWindowLongPtrW", indice, valor))
        self.estilos[indice] = valor
        return valor

    def GetWindowRect(self, hwnd, ponteiro):
        # ponteiro é ctypes.byref; nos testes chamamos o método
        # de retângulo do gerenciador com este dublê adaptado.
        return 0

    def SetWindowPos(self, *args):
        self.chamadas.append(("SetWindowPos",) + args)
        return 1

    def ShowWindow(self, hwnd, comando):
        self.chamadas.append(("ShowWindow", hwnd, comando))
        return 1

    def SetForegroundWindow(self, hwnd):
        return 1

    def SetFocus(self, hwnd):
        return hwnd

    def GetWindowThreadProcessId(self, hwnd, ponteiro):
        return 1


class TestJanelaWindows(unittest.TestCase):
    def _gerenciador(self, user32):
        gerenciador = GerenciadorJanelaRemota(sistema="Windows")
        gerenciador._user32_injetado = user32
        # Retângulo via dublê (sem ctypes de verdade).
        gerenciador._retangulo_windows = (
            lambda u, h: user32.retangulo
        )
        gerenciador._pid_windows = staticmethod(lambda u, h: 9999)
        return gerenciador

    def _area(self, largura=800, altura=600, razao=1.5):
        area = MagicMock()
        area.winId.return_value = 4242
        area.width.return_value = largura
        area.height.return_value = altura
        area.devicePixelRatio.return_value = razao
        return area

    def test_encaixar_preserva_e_libera_restaurando(self):
        user32 = _User32Falso()
        gerenciador = self._gerenciador(user32)
        janela = JanelaRemota(window_id=555, pid=9999,
                              titulo="123456789 - RustDesk",
                              processo="rustdesk.exe")
        gerenciador.preparar_encaixe(janela, self._area())
        self.assertEqual(user32.pai, 4242)
        # WS_CHILD ligado, bordas removidas.
        self.assertTrue(user32.estilos[-16] & 0x40000000)
        self.assertFalse(user32.estilos[-16] & 0x00C00000)
        # DPI: 800x600 lógicos a 150% viram 1200x900 físicos.
        posicoes = [c for c in user32.chamadas
                    if c[0] == "SetWindowPos"]
        # (SetWindowPos, hwnd, depois, x, y, largura, altura, flags)
        self.assertEqual(posicoes[0][5:7], (1200, 900))

        gerenciador.liberar(janela)
        self.assertEqual(user32.pai, 0)
        self.assertEqual(user32.estilos[-16], 0x00CF0000)
        self.assertEqual(user32.estilos[-20], 0x00040100)
        # Retângulo original restaurado.
        ultima = [c for c in user32.chamadas
                  if c[0] == "SetWindowPos"][-1]
        self.assertEqual(ultima[3:7], (100, 80, 1000, 700))

    def test_encaixe_recusado_restaura_e_levanta(self):
        user32 = _User32Falso(pai_muda=False)
        gerenciador = self._gerenciador(user32)
        janela = JanelaRemota(window_id=555, pid=9999)
        with self.assertRaises(ErroEncaixe):
            gerenciador.preparar_encaixe(janela, self._area())
        # Estilo devolvido como era: sessão segue separada.
        self.assertEqual(user32.estilos[-16], 0x00CF0000)
        self.assertEqual(user32.pai, 0)

    def test_nao_encaixa_janela_do_proprio_maxcast(self):
        user32 = _User32Falso()
        gerenciador = self._gerenciador(user32)
        gerenciador._pid_windows = staticmethod(
            lambda u, h: os.getpid()
        )
        with self.assertRaises(ErroEncaixe):
            gerenciador.preparar_encaixe(
                JanelaRemota(window_id=555), self._area()
            )


if __name__ == "__main__":
    unittest.main()
