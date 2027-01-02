import json
import secrets

from app.client.log_diagnostico import registrar as _log_ipc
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
    """Servidor de eventos do RustDesk modificado.

    Linux: socket Unix em ``$XDG_RUNTIME_DIR/maxcast-assist.sock``
    (permissão 0600), como sempre foi — o caminho vai ao RustDesk
    em ``MAXCAST_ASSIST_SOCKET``.

    Windows: não há socket Unix utilizável, então o servidor é
    TCP escutando SOMENTE em ``127.0.0.1``, numa porta dinâmica
    (o sistema escolhe uma livre), com autenticação por token
    aleatório (``secrets``). Endereço e token vão ao RustDesk em
    ``MAXCAST_ASSIST_IPC_ADDR`` / ``MAXCAST_ASSIST_IPC_TOKEN``.
    Cada conexão precisa mandar, como primeira linha, um JSON
    ``{"auth": "<token>"}``; sem token válido a conexão é
    fechada sem processar evento nenhum. O token nunca é
    registrado em log. Depois da autenticação, o protocolo é o
    mesmo JSON por linha do Linux.

    ``caminho`` explícito força o modo Unix (testes e Linux);
    ``sistema`` permite simular o Windows nos testes.
    """

    def __init__(self, callback, caminho=None, sistema=None,
                 token=None):
        import os
        import sys

        self.callback = callback
        sistema = sys.platform if sistema is None else sistema
        self._windows = str(sistema).lower().startswith("win")

        if caminho is not None:
            self.modo = "unix"
            self.caminho = caminho
        elif self._windows:
            self.modo = "tcp"
            # Preenchido ao iniciar: "127.0.0.1:<porta>".
            self.caminho = None
        else:
            self.modo = "unix"
            diretorio_runtime = os.environ.get("XDG_RUNTIME_DIR")
            if not diretorio_runtime:
                raise RuntimeError(
                    "A variável XDG_RUNTIME_DIR não está definida."
                )
            self.caminho = os.path.join(
                diretorio_runtime,
                "maxcast-assist.sock"
            )

        # Token só existe no modo TCP; gerado com secrets e
        # comparado com compare_digest. Nunca vai para log.
        self._token = None
        if self.modo == "tcp":
            self._token = token or secrets.token_urlsafe(32)
        self.endereco = None  # (host, porta) no modo TCP
        self._socket = None
        self._thread = None
        self._executando = False
        # Identidade (inode) do arquivo que ESTA instância criou,
        # para nunca apagar o arquivo de outra instância ao fechar.
        self._inode_criado = None

    def variaveis_ambiente(self):
        """Variáveis que o processo RustDesk precisa herdar."""
        if self.modo == "tcp":
            if not self.endereco:
                raise RuntimeError(
                    "Servidor IPC ainda não foi iniciado."
                )
            host, porta = self.endereco
            return {
                "MAXCAST_ASSIST_IPC_ADDR": f"{host}:{porta}",
                "MAXCAST_ASSIST_IPC_TOKEN": self._token,
            }
        return {"MAXCAST_ASSIST_SOCKET": self.caminho}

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
        import threading

        if self._executando:
            raise RuntimeError("Servidor IPC já está em execução.")

        if self.modo == "tcp":
            servidor = self._abrir_tcp()
        else:
            servidor = self._abrir_unix()

        self._socket = servidor
        self._executando = True
        self._thread = threading.Thread(
            target=self._executar,
            daemon=True
        )
        self._thread.start()

    def _abrir_tcp(self):
        import socket

        # Somente loopback, porta 0 = dinâmica (o sistema escolhe
        # uma livre; nada fica exposto para a rede).
        servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            servidor.bind(("127.0.0.1", 0))
            servidor.listen(5)
            servidor.settimeout(1)
        except OSError:
            servidor.close()
            raise
        self.endereco = servidor.getsockname()[:2]
        self.caminho = f"{self.endereco[0]}:{self.endereco[1]}"
        return servidor

    def _abrir_unix(self):
        import os
        import socket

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
            return servidor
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
        import socket
        import threading

        while self._executando:
            try:
                conexao, _ = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                if not self._executando:
                    break
                # Erro transitório de accept não derruba o
                # servidor; a próxima volta tenta de novo.
                continue
            # Uma thread por conexão: uma conexão lenta/inativa
            # não bloqueia os eventos das outras sessões.
            threading.Thread(
                target=self._atender,
                args=(conexao,),
                daemon=True,
            ).start()

    def _autenticar(self, linha):
        """Primeira linha do modo TCP: {"auth": "<token>"}."""
        try:
            dados = json.loads(linha.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        if not isinstance(dados, dict):
            return False
        recebido = dados.get("auth")
        if not isinstance(recebido, str) or not self._token:
            return False
        return secrets.compare_digest(recebido, self._token)

    def _processar_linha_ipc(self, linha, autenticado):
        """Uma linha -> (autenticado, continuar). Loga descarte."""
        if not linha:
            return autenticado, True
        if len(linha) > TAMANHO_MAXIMO:
            _log_ipc("IPC linha descartada: tamanho acima do limite")
            return autenticado, True
        if not autenticado:
            if not self._autenticar(linha):
                _log_ipc(
                    "IPC conexao TCP recusada: autenticacao invalida")
                return False, False
            return True, True
        try:
            evento = interpretar_evento(linha.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as erro:
            # Evento que chega e e descartado precisa aparecer:
            # sem isto, "nenhum IPC" e indistinguivel de fork
            # mudo. Nao loga o conteudo (pode ter codigo).
            _log_ipc(f"IPC evento descartado na validacao: {erro}")
            return autenticado, True
        _log_ipc(f"IPC evento recebido: {evento.event}")
        try:
            self.callback(evento)
        except Exception:
            import logging
            logging.exception("Erro ao processar evento IPC.")
            _log_ipc(f"IPC erro ao entregar evento {evento.event}")
        return autenticado, True

    def _atender(self, conexao):
        import socket

        autenticado = self.modo != "tcp"
        _log_ipc(f"IPC conexao aceita (modo={self.modo})")
        with conexao:
            # 2s era curto: fork pode abrir a conexao na
            # autorizacao e so escrever o connected depois que o
            # cliente aceita. Ociosidade longa nao bloqueia
            # ninguem (thread por conexao).
            conexao.settimeout(60)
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
                    autenticado, continuar = (
                        self._processar_linha_ipc(
                            linha, autenticado))
                    if not continuar:
                        return
                if len(buffer) > TAMANHO_MAXIMO:
                    _log_ipc(
                        "IPC conexao encerrada: linha sem fim "
                        "acima do limite")
                    return
            # EOF/timeout com resto sem quebra de linha: o fork
            # pode escrever o JSON e fechar sem "\n". Antes esse
            # resto era descartado em silencio.
            if buffer.strip():
                self._processar_linha_ipc(buffer.strip(), autenticado)

    @property
    def ativo(self):
        return self._executando and self._socket is not None

    def encerrar(self):
        import os

        self._executando = False

        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None

        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

        # Só limpa o arquivo que esta instância criou; se outra
        # instância assumiu o caminho, o arquivo dela fica intacto.
        if self.modo == "unix" and self._inode_criado is not None:
            try:
                if os.lstat(self.caminho).st_ino == (
                    self._inode_criado
                ):
                    os.unlink(self.caminho)
            except OSError:
                pass
            self._inode_criado = None
