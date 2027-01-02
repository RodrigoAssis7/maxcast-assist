import os
import re
import subprocess
from pathlib import Path

from app.client.log_diagnostico import registrar as _log
from app.client.plataforma import (
    ambiente_rustdesk,
    caminho_rustdesk_padrao,
    diretorio_config_rustdesk,
    diretorio_trabalho_rustdesk,
    eh_windows,
    opcoes_processo_desanexado,
)


class RustDesk:

    # Padrão inicial; a tela de Configurações pode trocar o caminho
    # em tempo de execução com definir_executavel().
    # Linux: fork compilado em ~/Documentos/.../rustdesk.
    # Windows: rustdesk.exe do fork local ou da instalação.
    EXECUTAVEL_PADRAO = caminho_rustdesk_padrao()
    EXECUTAVEL = EXECUTAVEL_PADRAO

    @classmethod
    def definir_executavel(cls, caminho):
        caminho = str(caminho or "").strip()
        cls.EXECUTAVEL = caminho or cls.EXECUTAVEL_PADRAO
        return cls.EXECUTAVEL

    @staticmethod
    def validar_executavel(caminho):
        """(ok, mensagem) para o status da tela de Configurações."""
        caminho = str(caminho or "").strip()
        if not caminho:
            return False, "Informe o caminho do executável do RustDesk."
        arquivo = Path(caminho).expanduser()
        if not arquivo.is_file():
            return False, "Executável não encontrado neste caminho."
        if eh_windows() and arquivo.suffix.lower() != ".exe":
            return False, (
                "No Windows o executável do RustDesk é um arquivo "
                ".exe (ex.: rustdesk.exe)."
            )
        if not os.access(arquivo, os.X_OK):
            return False, "O arquivo existe, mas não tem permissão de execução."
        return True, "Executável encontrado e pronto para conectar."

    @classmethod
    def _diretorio_trabalho(cls):
        return diretorio_trabalho_rustdesk(cls.EXECUTAVEL)

    TIMEOUT = 10

    @classmethod
    def ambiente(cls):
        """Ambiente do RustDesk.

        Inclui as variáveis do IPC já presentes em ``os.environ``
        (``MAXCAST_ASSIST_SOCKET`` no Linux;
        ``MAXCAST_ASSIST_IPC_ADDR``/``MAXCAST_ASSIST_IPC_TOKEN``
        no Windows), porque o servidor IPC as publica ali ao
        subir. Linux ganha ``LD_LIBRARY_PATH``; Windows ganha a
        pasta do .exe no ``PATH`` e nunca ``LD_LIBRARY_PATH``.
        """
        return ambiente_rustdesk(cls.EXECUTAVEL)

    @classmethod
    def obter_id(cls):
        """Obtém o identificador local do RustDesk."""

        try:
            resultado = subprocess.run(
                [cls.EXECUTAVEL, "--get-id"],
                capture_output=True,
                text=True,
                timeout=cls.TIMEOUT,
                check=False,
                env=cls.ambiente()
            )

            if resultado.returncode != 0:
                detalhe = resultado.stderr.strip()
                raise RuntimeError(
                    detalhe or "Falha ao consultar o ID do RustDesk."
                )

            identificador = resultado.stdout.strip()

            if not cls.validar_id(identificador):
                raise RuntimeError(
                    "O RustDesk retornou um identificador inválido."
                )

            return identificador

        except FileNotFoundError:
            raise RuntimeError(
                "RustDesk não está instalado ou não foi encontrado."
            )

        except subprocess.TimeoutExpired:
            raise RuntimeError("Tempo limite ao consultar o RustDesk.")

        except PermissionError:
            raise RuntimeError("Sem permissão para executar o RustDesk.")

        except OSError as erro:
            raise RuntimeError(f"Erro ao executar RustDesk: {erro}")

    @staticmethod
    def validar_id(identificador):
        """Verifica o formato numérico do identificador."""

        if not isinstance(identificador, str):
            return False

        identificador = identificador.strip()

        return bool(re.fullmatch(r"\d{6,12}", identificador))

    @classmethod
    def iniciar(cls):
        """Inicia o RustDesk com o ambiente de integração configurado."""

        if not os.path.isfile(cls.EXECUTAVEL):
            raise RuntimeError(
                f"Executável RustDesk não encontrado: {cls.EXECUTAVEL}"
            )

        if not os.access(cls.EXECUTAVEL, os.X_OK):
            raise RuntimeError("O executável RustDesk não tem permissão.")

        try:
            return subprocess.Popen(
                [cls.EXECUTAVEL],
                env=cls.ambiente(),
                cwd=cls._diretorio_trabalho(),
                **opcoes_processo_desanexado()
            )

        except PermissionError:
            raise RuntimeError("Sem permissão para iniciar o RustDesk.")

        except OSError as erro:
            raise RuntimeError(f"Erro ao iniciar RustDesk: {erro}")

    @classmethod
    def preparar_escala_adaptativa(cls, identificador,
                                   diretorio_config=None):
        """Força ``view_style = "adaptive"`` no peer, antes de conectar.

        O padrão do RustDesk é ``original``: a imagem remota entra
        na resolução dela (ex.: 1920x1080) e, dentro da aba menor
        do Maxcast, fica cortada na direita/embaixo por mais que a
        janela filha ocupe a área exata (vídeo do Rodrigo,
        01/01). ``adaptive`` escala a tela remota para caber na
        janela. O valor fica salvo por peer em
        ``peers/<id>.toml`` e um peer já conhecido mantém o
        ``original`` salvo, então não basta mudar o padrão global:
        é preciso ajustar o arquivo do peer antes do --connect.

        Preserva todo o resto do arquivo (senha, tamanho, opções):
        só substitui/insere a chave de topo ``view_style`` antes
        da primeira tabela TOML. Falha aqui nunca bloqueia a
        conexão — devolve False e registra no log de diagnóstico.
        """
        identificador = str(identificador or "").strip()
        if not cls.validar_id(identificador):
            return False
        try:
            base = (
                Path(diretorio_config).expanduser()
                if diretorio_config
                else diretorio_config_rustdesk()
            )
            arquivo = base / "peers" / f"{identificador}.toml"
            try:
                conteudo = arquivo.read_text(encoding="utf-8")
            except FileNotFoundError:
                conteudo = ""
            linhas = conteudo.splitlines()
            # view_style é chave escalar de topo: só vale antes da
            # primeira tabela ([options], [info] etc.).
            fim_topo = next(
                (i for i, linha in enumerate(linhas)
                 if linha.lstrip().startswith("[")),
                len(linhas),
            )
            padrao = re.compile(r"^\s*view_style\s*=")
            for i in range(fim_topo):
                if padrao.match(linhas[i]):
                    if linhas[i].strip() == 'view_style = "adaptive"':
                        return True
                    linhas[i] = 'view_style = "adaptive"'
                    break
            else:
                linhas.insert(fim_topo, 'view_style = "adaptive"')
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            temporario = arquivo.with_suffix(".toml.maxcast.tmp")
            temporario.write_text(
                "\n".join(linhas).rstrip("\n") + "\n",
                encoding="utf-8",
            )
            temporario.replace(arquivo)
            _log(
                "escala adaptativa gravada no peer "
                f"{identificador} ({arquivo})"
            )
            return True
        except OSError as erro:
            _log(
                "nao consegui gravar view_style adaptive do peer "
                f"{identificador}: {erro!r} (conexao segue; a tela "
                "pode abrir cortada no modo original)"
            )
            return False

    @classmethod
    def conectar(cls, identificador):
        """Solicita uma conexão ao RustDesk."""

        if not isinstance(identificador, str):
            raise ValueError("O identificador deve ser um texto.")

        identificador = identificador.strip()

        if not cls.validar_id(identificador):
            raise ValueError("Identificador RustDesk inválido.")

        # Antes do --connect: o RustDesk lê o PeerConfig ao abrir
        # a sessão; depois de aberta, mudar o arquivo não escala
        # a tela já cortada.
        cls.preparar_escala_adaptativa(identificador)

        try:
            processo = subprocess.Popen(
                [cls.EXECUTAVEL, "--connect", identificador],
                env=cls.ambiente(),
                cwd=cls._diretorio_trabalho(),
                **opcoes_processo_desanexado()
            )

            return processo.pid

        except FileNotFoundError:
            raise RuntimeError(
                "RustDesk não está instalado ou não foi encontrado."
            )

        except PermissionError:
            raise RuntimeError("Sem permissão para executar o RustDesk.")

        except OSError as erro:
            raise RuntimeError(f"Erro ao iniciar conexão: {erro}")
