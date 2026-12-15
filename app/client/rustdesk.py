import os
import re
import subprocess
from pathlib import Path


class RustDesk:

    EXECUTAVEL = os.environ.get(
        "MAXCAST_RUSTDESK_BIN",
        str(
            Path.home()
            / "Documentos/rustdesk-source/rustdesk/target/release/rustdesk"
        )
    )

    TIMEOUT = 10

    @classmethod
    def ambiente(cls):
        """Prepara o ambiente necessário para executar o RustDesk."""

        ambiente = os.environ.copy()
        diretorio = str(Path(cls.EXECUTAVEL).expanduser().resolve().parent)

        bibliotecas = ambiente.get("LD_LIBRARY_PATH", "")
        caminhos = [diretorio]

        if bibliotecas:
            caminhos.append(bibliotecas)

        ambiente["LD_LIBRARY_PATH"] = os.pathsep.join(caminhos)

        return ambiente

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
                cwd=str(Path(cls.EXECUTAVEL).expanduser().resolve().parents[2]),
                start_new_session=True
            )

        except PermissionError:
            raise RuntimeError("Sem permissão para iniciar o RustDesk.")

        except OSError as erro:
            raise RuntimeError(f"Erro ao iniciar RustDesk: {erro}")

    @classmethod
    def conectar(cls, identificador):
        """Solicita uma conexão ao RustDesk."""

        if not isinstance(identificador, str):
            raise ValueError("O identificador deve ser um texto.")

        identificador = identificador.strip()

        if not cls.validar_id(identificador):
            raise ValueError("Identificador RustDesk inválido.")

        try:
            processo = subprocess.Popen(
                [cls.EXECUTAVEL, "--connect", identificador],
                env=cls.ambiente(),
                cwd=str(Path(cls.EXECUTAVEL).expanduser().resolve().parents[2]),
                start_new_session=True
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
