
import re
import subprocess


class RustDesk:

    EXECUTAVEL = "rustdesk"
    TIMEOUT = 10
    TIMEOUT_ENCERRAMENTO = 5

    _processo_conexao = None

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
        """Inicia e registra o processo RustDesk."""

        if not isinstance(identificador, str):
            raise ValueError("O identificador deve ser um texto.")

        identificador = identificador.strip()

        if not RustDesk.validar_id(identificador):
            raise ValueError("Identificador RustDesk inválido.")

        if RustDesk.conexao_em_execucao():
            raise RuntimeError(
                "Já existe um processo de conexão em execução."
            )

        try:
            processo = subprocess.Popen(
                [RustDesk.EXECUTAVEL, "--connect", identificador],
                start_new_session=True
            )

            RustDesk._processo_conexao = processo

            return processo.pid

        except FileNotFoundError:
            raise RuntimeError(
                "RustDesk não está instalado ou não foi encontrado."
            )

        except PermissionError:
            raise RuntimeError("Sem permissão para executar o RustDesk.")

        except OSError as erro:
            raise RuntimeError(f"Erro ao iniciar conexão: {erro}")

    @staticmethod
    def conexao_em_execucao():
        """Verifica se o processo iniciado continua em execução."""

        processo = RustDesk._processo_conexao

        if processo is None:
            return False

        if processo.poll() is None:
            return True

        RustDesk._processo_conexao = None

        return False

    @staticmethod
    def encerrar():
        """Encerra o processo iniciado pelo Maxcast Assist."""

        processo = RustDesk._processo_conexao

        if processo is None:
            return False

        if processo.poll() is not None:
            RustDesk._processo_conexao = None
            return False

        try:
            processo.terminate()

            try:
                processo.wait(
                    timeout=RustDesk.TIMEOUT_ENCERRAMENTO
                )

            except subprocess.TimeoutExpired:
                processo.kill()
                processo.wait(
                    timeout=RustDesk.TIMEOUT_ENCERRAMENTO
                )

            return True

        except OSError as erro:
            raise RuntimeError(
                f"Não foi possível encerrar o processo RustDesk: {erro}"
            )

        finally:
            RustDesk._processo_conexao = None
