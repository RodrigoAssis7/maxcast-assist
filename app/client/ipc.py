import json
from dataclasses import dataclass


EVENTOS_PERMITIDOS = {
    "authorization_pending",
    "connected",
    "disconnected",
}

TAMANHO_MAXIMO = 4096


@dataclass(frozen=True)
class EventoIPC:
    event: str
    connection_id: int
    peer_id: str = ""
    peer_name: str = ""
    peer_platform: str = ""


def interpretar_evento(mensagem):
    """Valida e interpreta uma mensagem JSON recebida via IPC."""

    if not isinstance(mensagem, str):
        raise ValueError("A mensagem deve ser um texto.")

    if len(mensagem.encode("utf-8")) > TAMANHO_MAXIMO:
        raise ValueError("Mensagem IPC excede o tamanho permitido.")

    try:
        dados = json.loads(mensagem)
    except json.JSONDecodeError:
        raise ValueError("Mensagem IPC contém JSON inválido.")

    if not isinstance(dados, dict):
        raise ValueError("O evento IPC deve ser um objeto JSON.")

    evento = dados.get("event")
    identificador = dados.get("connection_id")

    if not isinstance(evento, str):
        raise ValueError("Tipo de evento IPC inválido.")

    if evento not in EVENTOS_PERMITIDOS:
        raise ValueError("Tipo de evento IPC não permitido.")

    if (
        not isinstance(identificador, int)
        or isinstance(identificador, bool)
        or identificador <= 0
    ):
        raise ValueError("Identificador de conexão inválido.")

    peer_id = dados.get("peer_id", "")
    peer_name = dados.get("peer_name", "")
    peer_platform = dados.get("peer_platform", "")

    if not all(
        isinstance(valor, str)
        for valor in (peer_id, peer_name, peer_platform)
    ):
        raise ValueError("Dados do dispositivo remoto inválidos.")

    return EventoIPC(
        event=evento,
        connection_id=identificador,
        peer_id=peer_id,
        peer_name=peer_name,
        peer_platform=peer_platform,
    )

class ServidorIPC:

    def __init__(self, callback, caminho=None):
        import os

        self.callback = callback

        if caminho is None:
            diretorio_runtime = os.environ.get("XDG_RUNTIME_DIR")

            if not diretorio_runtime:
                raise RuntimeError(
                    "A variável XDG_RUNTIME_DIR não está definida."
                )

            caminho = os.path.join(
                diretorio_runtime,
                "maxcast-assist.sock"
            )

        self.caminho = caminho
        self._socket = None
        self._thread = None
        self._executando = False

    def iniciar(self):
        import os
        import socket
        import threading

        if self._executando:
            raise RuntimeError("Servidor IPC já está em execução.")

        if os.path.exists(self.caminho):
            raise RuntimeError(
                "O socket já existe. Verifique se há outro servidor ativo."
            )

        servidor = socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        )

        try:
            servidor.bind(self.caminho)
            os.chmod(self.caminho, 0o600)
            servidor.listen(5)
            servidor.settimeout(1)

            self._socket = servidor
            self._executando = True

            self._thread = threading.Thread(
                target=self._executar,
                daemon=True
            )
            self._thread.start()

        except OSError:
            servidor.close()
            raise

    def _executar(self):
        import logging
        import socket

        while self._executando:
            try:
                conexao, _ = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            with conexao:
                conexao.settimeout(2)
                buffer = b""

                while self._executando:
                    try:
                        dados = conexao.recv(1024)
                    except socket.timeout:
                        break
                    except OSError:
                        break

                    if not dados:
                        break

                    buffer += dados
                    partes = buffer.split(b"\n")
                    buffer = partes.pop()

                    for linha in partes:
                        if not linha:
                            continue

                        if len(linha) > TAMANHO_MAXIMO:
                            continue

                        try:
                            evento = interpretar_evento(
                                linha.decode("utf-8")
                            )
                        except (ValueError, UnicodeDecodeError):
                            continue

                        try:
                            self.callback(evento)
                        except Exception:
                            logging.exception(
                                "Erro ao processar evento IPC."
                            )

                    if len(buffer) > TAMANHO_MAXIMO:
                        break

    @property
    def ativo(self):
        return self._executando and self._socket is not None

    def encerrar(self):
        import os

        self._executando = False

        if self._socket is not None:
            self._socket.close()
            self._socket = None

        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

        if os.path.exists(self.caminho):
            os.unlink(self.caminho)

