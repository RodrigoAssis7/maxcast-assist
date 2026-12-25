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
    # Opcionais, para a conexão dentro do app: o RustDesk
    # modificado pode informar a janela da sessão (window_id no
    # X11, handle/HWND no Windows) e o processo dono dela. Sem
    # esses campos, o Maxcast tenta localizar a janela no sistema
    # e, se não conseguir com segurança, mantém a janela separada.
    window_id: int | None = None
    process_id: int | None = None
    window_title: str = ""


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

    # Campos opcionais da janela da sessão. Aceita os nomes que o
    # fork pode usar em cada sistema; valor presente precisa ser
    # inteiro positivo (bool não vale).
    def _inteiro_opcional(*nomes):
        for nome in nomes:
            if nome in dados and dados[nome] is not None:
                valor = dados[nome]
                if (
                    not isinstance(valor, int)
                    or isinstance(valor, bool)
                    or valor <= 0
                ):
                    raise ValueError(
                        "Identificador de janela/processo inválido."
                    )
                return valor
        return None

    window_id = _inteiro_opcional(
        "window_id", "window_handle", "hwnd"
    )
    process_id = _inteiro_opcional("process_id", "pid")
    window_title = dados.get("window_title", "")
    if not isinstance(window_title, str):
        raise ValueError("Título de janela inválido.")

    return EventoIPC(
        event=evento,
        connection_id=identificador,
        peer_id=peer_id,
        peer_name=peer_name,
        peer_platform=peer_platform,
        window_id=window_id,
        process_id=process_id,
        window_title=window_title,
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
        # Identidade (inode) do arquivo que ESTA instância criou,
        # para nunca apagar o arquivo de outra instância ao fechar.
        self._inode_criado = None

    def _remover_arquivo_morto(self):
        """Remove sobra de execução anterior, sem roubar de ninguém.

        Se o arquivo existe, testa se há um servidor vivo do outro
        lado conectando nele: se responde, é outra instância e o
        arquivo fica intacto. Se ninguém responde (arquivo morto de
        uma execução que caiu/fechou sem limpar), remove para o
        monitoramento voltar sozinho. Arquivo que não é socket
        (regular, link, pasta) nunca é apagado.
        """
        import os
        import socket
        import stat

        try:
            info = os.lstat(self.caminho)
        except FileNotFoundError:
            return
        if not stat.S_ISSOCK(info.st_mode):
            raise RuntimeError(
                "Já existe um arquivo no caminho de comunicação "
                f"local ({self.caminho}); ele não foi removido."
            )

        sonda = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sonda.settimeout(0.5)
        try:
            sonda.connect(self.caminho)
        except ConnectionRefusedError:
            pass  # Ninguém escutando: arquivo morto.
        except FileNotFoundError:
            return  # Sumiu nesse meio-tempo; caminho livre.
        except OSError as erro:
            # Timeout, permissão etc.: na dúvida, não rouba.
            raise RuntimeError(
                "Outra instância do Maxcast Assist já está com o "
                f"monitoramento ativo (socket {self.caminho}: {erro})."
            ) from erro
        else:
            raise RuntimeError(
                "Outra instância do Maxcast Assist já está com o "
                f"monitoramento ativo (socket {self.caminho})."
            )
        finally:
            sonda.close()

        # Confirma que continua sendo o mesmo arquivo morto de
        # antes da sonda; se trocou, outra instância assumiu.
        try:
            atual = os.lstat(self.caminho)
        except FileNotFoundError:
            return
        if (atual.st_ino, atual.st_mtime_ns) != (
            info.st_ino, info.st_mtime_ns
        ) or not stat.S_ISSOCK(atual.st_mode):
            raise RuntimeError(
                "Outra instância do Maxcast Assist já está com o "
                f"monitoramento ativo (socket {self.caminho})."
            )
        os.unlink(self.caminho)

    def iniciar(self):
        import os
        import socket
        import threading

        if self._executando:
            raise RuntimeError("Servidor IPC já está em execução.")

        if not hasattr(socket, "AF_UNIX"):
            raise RuntimeError(
                "Comunicação local não suportada nesta plataforma."
            )

        self._remover_arquivo_morto()

        servidor = socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        )

        criou_arquivo = False
        try:
            servidor.bind(self.caminho)
            criou_arquivo = True
            self._inode_criado = os.lstat(self.caminho).st_ino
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
            if criou_arquivo:
                try:
                    if os.lstat(self.caminho).st_ino == (
                        self._inode_criado
                    ):
                        os.unlink(self.caminho)
                except OSError:
                    pass
                self._inode_criado = None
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

        # Só limpa o arquivo que esta instância criou; se outra
        # instância assumiu o caminho, o arquivo dela fica intacto.
        if self._inode_criado is not None:
            try:
                if os.lstat(self.caminho).st_ino == (
                    self._inode_criado
                ):
                    os.unlink(self.caminho)
            except OSError:
                pass
            self._inode_criado = None

