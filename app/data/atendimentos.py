
import sqlite3
from datetime import datetime
from pathlib import Path


class BancoAtendimentos:
    def __init__(self, caminho=None):
        if caminho is None:
            from app.client.plataforma import diretorio_dados_padrao

            diretorio = diretorio_dados_padrao()
            diretorio.mkdir(parents=True, exist_ok=True)
            caminho = diretorio / "atendimentos.db"

        self.caminho = str(caminho)
        Path(self.caminho).parent.mkdir(parents=True, exist_ok=True)

        self._criar_tabelas()
        self.marcar_interrompidos()

    def _conectar(self):
        conexao = sqlite3.connect(self.caminho, timeout=10)
        conexao.row_factory = sqlite3.Row
        return conexao

    @staticmethod
    def _agora():
        return datetime.now().astimezone()

    @staticmethod
    def _calcular_duracao(inicio, fim):
        data_inicio = datetime.fromisoformat(inicio)
        data_fim = datetime.fromisoformat(fim)
        return max(0, int((data_fim - data_inicio).total_seconds()))

    def _criar_tabelas(self):
        with self._conectar() as conexao:
            conexao.execute("""
                CREATE TABLE IF NOT EXISTS atendimentos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connection_id INTEGER NOT NULL,
                    peer_id TEXT NOT NULL,
                    peer_name TEXT NOT NULL DEFAULT '',
                    peer_platform TEXT NOT NULL DEFAULT '',
                    tecnico TEXT NOT NULL DEFAULT '',
                    inicio TEXT NOT NULL,
                    fim TEXT,
                    duracao_segundos INTEGER,
                    status TEXT NOT NULL CHECK (
                        status IN (
                            'em_andamento',
                            'finalizado',
                            'interrompido'
                        )
                    )
                )
            """)

            colunas = {
                coluna["name"]
                for coluna in conexao.execute(
                    "PRAGMA table_info(atendimentos)"
                ).fetchall()
            }

            if "peer_platform" not in colunas:
                conexao.execute("""
                    ALTER TABLE atendimentos
                    ADD COLUMN peer_platform TEXT NOT NULL DEFAULT ''
                """)

            conexao.execute("""
                CREATE INDEX IF NOT EXISTS idx_atendimentos_inicio
                ON atendimentos(inicio)
            """)

            conexao.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_sessao_ativa
                ON atendimentos(connection_id)
                WHERE status = 'em_andamento'
            """)

    def iniciar_atendimento(
        self, connection_id, peer_id, peer_name="",
        peer_platform="", tecnico=""
    ):
        if not isinstance(connection_id, int) or connection_id <= 0:
            raise ValueError("ID de conexão inválido.")

        agora = self._agora().isoformat(timespec="seconds")

        with self._conectar() as conexao:
            existente = conexao.execute("""
                SELECT id FROM atendimentos
                WHERE connection_id = ?
                AND status = 'em_andamento'
            """, (connection_id,)).fetchone()

            if existente:
                return existente["id"]

            cursor = conexao.execute("""
                INSERT INTO atendimentos (
                    connection_id, peer_id, peer_name,
                    peer_platform, tecnico, inicio, status
                )
                VALUES (?, ?, ?, ?, ?, ?, 'em_andamento')
            """, (
                connection_id, str(peer_id), str(peer_name),
                str(peer_platform), str(tecnico), agora
            ))

            return cursor.lastrowid

    def atualizar_atendimento(self, connection_id, peer_name="",
                              peer_platform=""):
        """Completa nome/plataforma quando o IPC chega depois da
        detecção da janela, sem criar outro atendimento."""
        campos = []
        valores = []
        if str(peer_name or "").strip():
            campos.append("peer_name = ?")
            valores.append(str(peer_name))
        if str(peer_platform or "").strip():
            campos.append("peer_platform = ?")
            valores.append(str(peer_platform))
        if not campos:
            return False
        valores.append(connection_id)
        with self._conectar() as conexao:
            cursor = conexao.execute(
                "UPDATE atendimentos SET " + ", ".join(campos)
                + " WHERE connection_id = ?"
                " AND status = 'em_andamento'",
                valores,
            )
            return cursor.rowcount > 0

    def finalizar_atendimento(self, connection_id):
        agora = self._agora().isoformat(timespec="seconds")

        with self._conectar() as conexao:
            registro = conexao.execute("""
                SELECT id, inicio FROM atendimentos
                WHERE connection_id = ?
                AND status = 'em_andamento'
                ORDER BY id DESC LIMIT 1
            """, (connection_id,)).fetchone()

            if registro is None:
                return False

            duracao = self._calcular_duracao(
                registro["inicio"], agora
            )

            conexao.execute("""
                UPDATE atendimentos
                SET fim = ?, duracao_segundos = ?,
                    status = 'finalizado'
                WHERE id = ?
            """, (agora, duracao, registro["id"]))

            return True

    def marcar_interrompidos(self):
        agora = self._agora().isoformat(timespec="seconds")

        with self._conectar() as conexao:
            registros = conexao.execute("""
                SELECT id, inicio FROM atendimentos
                WHERE status = 'em_andamento'
            """).fetchall()

            for registro in registros:
                duracao = self._calcular_duracao(
                    registro["inicio"], agora
                )

                conexao.execute("""
                    UPDATE atendimentos
                    SET fim = ?, duracao_segundos = ?,
                        status = 'interrompido'
                    WHERE id = ?
                """, (agora, duracao, registro["id"]))

            return len(registros)

    def listar_atendimentos(self, limite=500):
        with self._conectar() as conexao:
            registros = conexao.execute("""
                SELECT * FROM atendimentos
                ORDER BY id DESC LIMIT ?
            """, (limite,)).fetchall()

            return [dict(registro) for registro in registros]

    def contar_atendimentos_hoje(self):
        hoje = self._agora().date().isoformat()

        with self._conectar() as conexao:
            resultado = conexao.execute("""
                SELECT COUNT(*) AS total
                FROM atendimentos
                WHERE substr(inicio, 1, 10) = ?
            """, (hoje,)).fetchone()

            return resultado["total"]

    def listar_em_andamento(self):
        with self._conectar() as conexao:
            registros = conexao.execute("""
                SELECT * FROM atendimentos
                WHERE status = 'em_andamento'
                ORDER BY inicio DESC
            """).fetchall()

            return [dict(registro) for registro in registros]

    # -- retenção e exportação (tela de Configurações) ---------------
    def _limite_retencao(self, retencao, agora=None):
        """Limite de início mantido, ou None para "nunca limpar".

        Aceita as opções das Configurações ("diariamente", 10, 20,
        30, 90, "nunca") e, por compatibilidade, qualquer número
        positivo de dias. "diariamente" mantém só o dia atual.
        """
        from datetime import timedelta

        if retencao in ("nunca", None):
            return None
        referencia = agora or self._agora()
        if retencao == "diariamente":
            return referencia.replace(
                hour=0, minute=0, second=0, microsecond=0
            ).isoformat(timespec="seconds")
        if (not isinstance(retencao, int)
                or isinstance(retencao, bool) or retencao < 1):
            raise ValueError("Retenção inválida.")
        return (referencia - timedelta(days=retencao)).isoformat(
            timespec="seconds"
        )

    def contar_antigos(self, retencao, agora=None):
        """Finalizados/interrompidos fora da retenção escolhida."""
        limite = self._limite_retencao(retencao, agora)
        if limite is None:
            return 0
        with self._conectar() as conexao:
            resultado = conexao.execute("""
                SELECT COUNT(*) AS total FROM atendimentos
                WHERE status != 'em_andamento' AND inicio < ?
            """, (limite,)).fetchone()
            return resultado["total"]

    def apagar_antigos(self, retencao, agora=None):
        """Apaga o histórico fora da retenção; nunca sessões ativas."""
        limite = self._limite_retencao(retencao, agora)
        if limite is None:
            return 0
        with self._conectar() as conexao:
            cursor = conexao.execute("""
                DELETE FROM atendimentos
                WHERE status != 'em_andamento' AND inicio < ?
            """, (limite,))
            return cursor.rowcount

    def exportar_csv(self, caminho):
        """Exporta todos os atendimentos em CSV (UTF-8 com BOM)."""
        import csv

        colunas = [
            ("id", "ID do registro"),
            ("connection_id", "ID da conexão"),
            ("peer_id", "ID RustDesk do cliente"),
            ("peer_name", "Cliente"),
            ("peer_platform", "Sistema operacional"),
            ("tecnico", "Técnico"),
            ("inicio", "Início"),
            ("fim", "Encerramento"),
            ("duracao_segundos", "Duração (segundos)"),
            ("status", "Status"),
        ]
        with self._conectar() as conexao:
            registros = conexao.execute("""
                SELECT * FROM atendimentos ORDER BY inicio ASC, id ASC
            """).fetchall()
        with open(caminho, "w", newline="", encoding="utf-8-sig") as arquivo:
            escritor = csv.writer(arquivo, delimiter=";")
            escritor.writerow([titulo for _, titulo in colunas])
            for registro in registros:
                escritor.writerow([
                    "" if registro[chave] is None else registro[chave]
                    for chave, _ in colunas
                ])
        return len(registros)
