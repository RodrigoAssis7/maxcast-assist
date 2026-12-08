
import subprocess
import re


class RustDesk:

    EXECUTAVEL = "rustdesk"

    @staticmethod
    def obter_id():
        """Obtém o ID local do RustDesk."""

        try:
            resultado = subprocess.run(
                [RustDesk.EXECUTAVEL, "--get-id"],
                capture_output=True,
                text=True,
                timeout=10
            )

            if resultado.returncode != 0:
                raise RuntimeError("Não foi possível obter o ID.")

            identificador = resultado.stdout.strip()

            if not identificador:
                raise RuntimeError("O RustDesk retornou um ID vazio.")

            return identificador

        except FileNotFoundError:
            raise RuntimeError("RustDesk não encontrado.")

    @staticmethod
    def validar_id(identificador):
        """Valida o formato numérico do ID."""

        return bool(re.fullmatch(r"\d{9,12}", identificador))

    @staticmethod
    def conectar(identificador):
        """Inicia uma conexão remota sem bloquear a aplicação."""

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
            raise RuntimeError("RustDesk não encontrado.")
