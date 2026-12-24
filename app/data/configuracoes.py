"""Persistência das configurações do Maxcast Assist.

As preferências ficam em um JSON na pasta de dados do aplicativo
(ao lado do banco de atendimentos), para funcionar igual em qualquer
máquina e ser fácil de inspecionar. Valores inválidos no arquivo são
ignorados e substituídos pelos padrões, sem travar a abertura do app.
"""

import json
import os
from pathlib import Path


def diretorio_dados_padrao():
    return Path.home() / ".local" / "share" / "maxcast-assist"


def caminho_rustdesk_padrao():
    """Caminho histórico do RustDesk modificado (padrão inicial)."""
    return os.environ.get(
        "MAXCAST_RUSTDESK_BIN",
        str(
            Path.home()
            / "Documentos/rustdesk-source/rustdesk/target/release/rustdesk"
        ),
    )


TEMAS_VALIDOS = ("escuro", "claro", "sistema")

PADROES = {
    "tema": "escuro",
    "rustdesk_bin": None,  # preenchido com caminho_rustdesk_padrao()
    "tecnico": "",
    "retencao_dias": 90,
    "avisar_conexao": True,
    "iniciar_com_sistema": False,
    "minimizar_para_bandeja": True,
}


class Configuracoes:
    """Preferências do técnico, salvas ao alterar."""

    def __init__(self, caminho=None):
        if caminho is None:
            caminho = diretorio_dados_padrao() / "configuracoes.json"
        self.caminho = Path(caminho)
        self._valores = self._padroes()
        self.carregar()

    @staticmethod
    def _padroes():
        valores = dict(PADROES)
        valores["rustdesk_bin"] = caminho_rustdesk_padrao()
        return valores

    # -- acesso -----------------------------------------------------
    def obter(self, chave):
        return self._valores[chave]

    def __getattr__(self, nome):
        valores = self.__dict__.get("_valores", {})
        if nome in valores:
            return valores[nome]
        raise AttributeError(nome)

    def como_dict(self):
        return dict(self._valores)

    # -- persistência ----------------------------------------------
    def carregar(self):
        try:
            dados = json.loads(self.caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(dados, dict):
            return
        for chave, valor in dados.items():
            if chave in self._valores and self._valido(chave, valor):
                self._valores[chave] = self._normalizar(chave, valor)

    def salvar(self):
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.caminho.with_suffix(".json.tmp")
        temporario.write_text(
            json.dumps(self._valores, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporario.replace(self.caminho)

    def atualizar(self, **mudancas):
        """Valida, aplica e salva. Retorna as chaves alteradas."""
        alteradas = []
        for chave, valor in mudancas.items():
            if chave not in self._valores:
                raise KeyError(f"Configuração desconhecida: {chave}")
            if not self._valido(chave, valor):
                raise ValueError(f"Valor inválido para {chave}: {valor!r}")
            valor = self._normalizar(chave, valor)
            if self._valores[chave] != valor:
                self._valores[chave] = valor
                alteradas.append(chave)
        if alteradas:
            self.salvar()
        return alteradas

    # -- validação --------------------------------------------------
    @staticmethod
    def _valido(chave, valor):
        if chave == "tema":
            return valor in TEMAS_VALIDOS
        if chave in ("rustdesk_bin", "tecnico"):
            return isinstance(valor, str)
        if chave == "retencao_dias":
            return (
                isinstance(valor, int)
                and not isinstance(valor, bool)
                and 1 <= valor <= 3650
            )
        return isinstance(valor, bool)

    @staticmethod
    def _normalizar(chave, valor):
        if chave in ("rustdesk_bin", "tecnico"):
            return valor.strip()
        return valor
