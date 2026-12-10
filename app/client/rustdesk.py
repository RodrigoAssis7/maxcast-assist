import re
import subprocess


class RustDesk:

    EXECUTAVEL = "rustdesk"
    TIMEOUT = 10

    @staticmethod
    def obter_id():
        """Obtém o identificador local do RustDesk."""

        try:
            resultado = subprocess.run(
                [RustDesk.EXECUTAVEL, "--get-id"],
                capture_output=True,
                text=True,
                timeout=RustDesk.TIMEOUT,
                check=False
            )

            if resultado.returncode != 0:
                detalhe = resultado.stderr.strip()
                raise RuntimeError(
                    detalhe or "Falha ao consultar o ID do RustDesk."
                )

            identificador = resultado.stdout.strip()

            if not RustDesk.validar_id(identificador):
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

        return bool(re.fullmatch(r"\d{9,12}", identificador))

    @staticmethod
    def conectar(identificador):
        """Solicita uma conexão ao RustDesk."""

        if not isinstance(identificador, str):
            raise ValueError("O identificador deve ser um texto.")

        identificador = identificador.strip()

        if not RustDesk.validar_id(identificador):
            raise ValueError("Identificador RustDesk inválido.")

        try:
            processo = subprocess.Popen(
                [RustDesk.EXECUTAVEL, "--connect", identificador],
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
