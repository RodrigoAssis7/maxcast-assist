import os
import re
import subprocess
import time
from pathlib import Path

from app.client.plataforma import (
    ambiente_rustdesk,
    caminho_rustdesk_padrao,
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

    # -- lado cliente: receber conexão ------------------------------
    @classmethod
    def _host_rodando(cls):
        """True se algum processo RustDesk já está de pé.

        Serviço instalado, ``--server`` ou a janela principal:
        qualquer um deles registra este computador e aceita a
        conexão do técnico. Melhor esforço: se a consulta falhar,
        devolve False e quem chama tenta subir o host.
        """
        try:
            if eh_windows():
                resultado = subprocess.run(
                    ["tasklist", "/FI",
                     "IMAGENAME eq rustdesk.exe", "/NH"],
                    capture_output=True, text=True, timeout=5,
                    check=False,
                )
                return "rustdesk.exe" in resultado.stdout.lower()
            resultado = subprocess.run(
                ["pgrep", "-a", "-f", "rustdesk"],
                capture_output=True, text=True, timeout=5,
                check=False,
            )
            nome = Path(cls.EXECUTAVEL).name.lower()
            for linha in resultado.stdout.splitlines():
                partes = linha.split(None, 1)
                comando = partes[1].lower() if len(partes) > 1 else ""
                # Ignora a própria consulta e comandos que só
                # citam a palavra (editor, grep, etc.).
                if "pgrep" in comando:
                    continue
                if nome in comando and (
                    "--server" in comando
                    or "--service" in comando
                    or comando.rstrip().endswith(nome)
                    or f"{nome} " in comando
                ):
                    return True
            return False
        except (OSError, subprocess.TimeoutExpired):
            return False

    @classmethod
    def garantir_aceite_por_clique(cls):
        """Cliente aceita a sessão clicando, sem senha para passar.

        Só grava ``approve-mode = 'click'`` se a opção ainda não
        existir na configuração do RustDesk: uma escolha já feita
        (ex.: só senha) é respeitada. Falha aqui não bloqueia;
        devolve True se gravou, False se já existia ou falhou.
        """
        try:
            arquivo = cls._pasta_config_rustdesk() / "RustDesk2.toml"
            try:
                texto = arquivo.read_text(
                    encoding="utf-8", errors="replace")
            except OSError:
                texto = ""
            if re.search(r"^\s*approve-mode\s*=", texto, re.M):
                return False
            return cls._definir_opcao_toml(
                arquivo, "approve-mode", "click", secao="options")
        except Exception:
            return False

    @classmethod
    def garantir_host(cls, espera=1.5):
        """Deixa este computador pronto para receber o técnico.

        Mostrar o código não basta: sem um processo RustDesk de
        pé, o computador não se registra e a conexão do técnico
        não chega. Se já houver host rodando, não mexe. Senão
        sobe ``rustdesk --server`` (sem janela); se ele sair na
        hora e nada ficar de pé, abre o RustDesk normal como
        reserva honesta. Devolve como ficou: ``ja-rodando``,
        ``server`` ou ``janela``. Levanta RuntimeError se o
        executável não existir ou nada subir.
        """
        if not os.path.isfile(cls.EXECUTAVEL):
            raise RuntimeError(
                "RustDesk não está instalado ou não foi encontrado "
                f"neste computador ({cls.EXECUTAVEL})."
            )
        if not os.access(cls.EXECUTAVEL, os.X_OK):
            raise RuntimeError(
                "O RustDesk deste computador não tem permissão "
                "de execução."
            )

        cls.garantir_aceite_por_clique()

        if cls._host_rodando():
            return "ja-rodando"

        try:
            processo = subprocess.Popen(
                [cls.EXECUTAVEL, "--server"],
                env=cls.ambiente(),
                cwd=cls._diretorio_trabalho(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **opcoes_processo_desanexado()
            )
        except (PermissionError, OSError) as erro:
            raise RuntimeError(
                f"Não foi possível preparar a conexão: {erro}")

        if espera:
            time.sleep(espera)
        if processo.poll() is None or cls._host_rodando():
            return "server"

        # --server saiu e nada ficou de pé (ex.: instalação que
        # exige a janela principal): abre o RustDesk normal.
        try:
            cls.iniciar()
        except RuntimeError:
            raise RuntimeError(
                "Não foi possível deixar este computador pronto "
                "para receber o suporte."
            )
        if espera:
            time.sleep(espera)
        if cls._host_rodando():
            return "janela"
        raise RuntimeError(
            "Não foi possível deixar este computador pronto "
            "para receber o suporte."
        )

    @staticmethod
    def _pasta_config_rustdesk():
        if eh_windows():
            base = os.environ.get("APPDATA") or str(
                Path.home() / "AppData" / "Roaming")
            return Path(base) / "RustDesk" / "config"
        return Path.home() / ".config" / "rustdesk"

    @staticmethod
    def _definir_opcao_toml(caminho, chave, valor, secao=None):
        """Define chave='valor' preservando o resto do arquivo."""
        try:
            linhas = caminho.read_text(
                encoding="utf-8", errors="replace").splitlines()
        except OSError:
            linhas = []
        nova = f"{chave} = '{valor}'"
        padrao = re.compile(
            rf"^\s*{re.escape(chave)}\s*=")
        secao_atual = None
        for i, linha in enumerate(linhas):
            cab = re.match(r"^\s*\[([^\]]+)\]\s*$", linha)
            if cab:
                secao_atual = cab.group(1).strip()
                continue
            if secao_atual == secao and padrao.match(linha):
                if linha.strip() == nova:
                    return False
                linhas[i] = nova
                break
        else:
            if secao is None:
                # Topo do arquivo, antes de qualquer secao.
                linhas.insert(0, nova)
            else:
                for i, linha in enumerate(linhas):
                    if re.match(
                            rf"^\s*\[{re.escape(secao)}\]\s*$",
                            linha):
                        linhas.insert(i + 1, nova)
                        break
                else:
                    linhas += [f"[{secao}]", nova]
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(
            "\n".join(linhas).rstrip() + "\n", encoding="utf-8")
        return True

    @classmethod
    def garantir_escala_adaptativa(cls, identificador):
        """Forca Scale adaptive antes de conectar.

        Sem isso a imagem remota fica pequena/cortada no meio
        da aba mesmo com a janela ocupando a area inteira
        (teste real 02/01). Grava o padrao global
        (view-style em RustDesk2.toml [options]) e o da
        sessao (view_style no peers/<id>.toml), preservando
        todo o resto. Falha aqui nunca impede a conexao.
        """
        try:
            pasta = cls._pasta_config_rustdesk()
            cls._definir_opcao_toml(
                pasta / "RustDesk2.toml", "view-style",
                "adaptive", secao="options")
            cls._definir_opcao_toml(
                pasta / "peers" / f"{identificador}.toml",
                "view_style", "adaptive")
            # A sessao Flutter le a opcao da sessao pelo mapa
            # [options] do peer (chave com hifen); o campo
            # view_style sozinho e o legado. Gravar os dois.
            cls._definir_opcao_toml(
                pasta / "peers" / f"{identificador}.toml",
                "view-style", "adaptive", secao="options")
            # Barra da sessao recolhida: menos altura roubada
            # da imagem e menos faixa de proporcao.
            cls._definir_opcao_toml(
                pasta / "RustDesk2.toml", "collapse-toolbar",
                "Y", secao="options")
            cls._definir_opcao_toml(
                pasta / "peers" / f"{identificador}.toml",
                "collapse-toolbar", "Y", secao="options")
            try:
                from app.client.log_diagnostico import registrar

                registrar(
                    "escala: view-style=adaptive gravado em "
                    f"{pasta}/RustDesk2.toml [options] e no "
                    "peer (view_style + [options] view-style) "
                    "antes de conectar")
            except Exception:
                pass
            return True
        except Exception:
            return False

    @classmethod
    def conectar(cls, identificador):
        """Solicita uma conexão ao RustDesk."""

        if not isinstance(identificador, str):
            raise ValueError("O identificador deve ser um texto.")

        identificador = identificador.strip()

        if not cls.validar_id(identificador):
            raise ValueError("Identificador RustDesk inválido.")

        cls.garantir_escala_adaptativa(identificador)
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
