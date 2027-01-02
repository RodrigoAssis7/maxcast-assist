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
    # Linux: ~/.local/share/maxcast-assist (como sempre).
    # Windows: %LOCALAPPDATA%\MaxcastAssist.
    from app.client.plataforma import (
        diretorio_dados_padrao as _diretorio,
    )
    return _diretorio()


def caminho_rustdesk_padrao():
    """Executável inicial do RustDesk modificado.

    Linux: caminho histórico do fork. Windows: ``rustdesk.exe``
    do fork local ou da instalação, o primeiro que existir.
    ``MAXCAST_RUSTDESK_BIN`` sempre vence; a tela de
    Configurações pode trocar manualmente nos dois sistemas.
    """
    from app.client.plataforma import (
        caminho_rustdesk_padrao as _caminho,
    )
    return _caminho()


TEMAS_VALIDOS = ("escuro", "claro", "sistema")

# Opções fechadas da retenção do histórico (valor salvo, rótulo).
# "diariamente" mantém só os atendimentos do dia atual;
# "nunca" desliga qualquer limpeza automática/manual pela retenção.
RETENCOES_HISTORICO = (
    ("diariamente", "Limpar diariamente"),
    (10, "10 dias"),
    (20, "20 dias"),
    (30, "30 dias"),
    (90, "90 dias"),
    ("nunca", "Nunca limpar"),
)
RETENCAO_HISTORICO_PADRAO = 90


def normalizar_retencao_historico(valor):
    """Converte valores antigos/inválidos para a opção mais próxima.

    A versão anterior salvava qualquer número de dias em
    ``retencao_dias``. Valores fora da lista atual caem para a
    opção numericamente mais próxima (1 dia = limpar diariamente);
    valores inválidos voltam ao padrão de 90 dias.
    """
    validos = [opcao for opcao, _rotulo in RETENCOES_HISTORICO]
    if type(valor) in (str, int) and valor in validos:
        return valor
    if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 1:
        numericas = [(1, "diariamente"), (10, 10), (20, 20),
                     (30, 30), (90, 90)]
        return min(numericas, key=lambda item: abs(item[0] - valor))[1]
    return RETENCAO_HISTORICO_PADRAO

TAMANHOS_TEXTO_CLIENTE = ("normal", "grande")

PADROES = {
    "tema": "escuro",
    "rustdesk_bin": None,  # preenchido com caminho_rustdesk_padrao()
    "tecnico": "",
    "retencao_historico": RETENCAO_HISTORICO_PADRAO,
    "avisar_conexao": True,
    # Conexão dentro do app (experimental, com fallback seguro
    # para a janela separada do RustDesk quando o encaixe não é
    # possível). Desligar volta ao comportamento anterior.
    "conexoes_dentro_app": True,
    # Linux: "sobreposto" (janela gerenciada sobre a aba, padrao)
    # ou "reparent" (encaixe antigo, desligado por padrao porque
    # congelava pintura/mouse no teste real).
    "modo_encaixe_linux": "sobreposto",
    "iniciar_com_sistema": False,
    "minimizar_para_bandeja": True,
    # Preferências do aplicativo do cliente (telas limitadas). O tema
    # é compartilhado com o app do técnico; o restante é só do cliente
    # e não interfere nas configurações da equipe.
    "cliente_tamanho_texto": "normal",
    "cliente_iniciar_com_sistema": False,
}


class Configuracoes:
    """Preferências do técnico, salvas ao alterar."""

    def __init__(self, caminho=None):
        if caminho is None:
            caminho = diretorio_dados_padrao() / "configuracoes.json"
        self.caminho = Path(caminho)
        self._valores = self._padroes()
        # Chaves desconhecidas do arquivo (ex.: de outra versão do
        # app, técnico ou cliente) são preservadas ao salvar, para
        # um aplicativo não apagar as preferências do outro.
        self._extras = {}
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

    @property
    def retencao_dias(self):
        """Compatibilidade: dias da retenção (None = nunca limpar)."""
        valor = self._valores["retencao_historico"]
        if valor == "diariamente":
            return 1
        if valor == "nunca":
            return None
        return valor

    # -- persistência ----------------------------------------------
    def carregar(self):
        try:
            dados = json.loads(self.caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(dados, dict):
            return
        for chave, valor in dados.items():
            if chave == "retencao_historico":
                self._valores[chave] = normalizar_retencao_historico(valor)
            elif chave in self._valores and self._valido(chave, valor):
                self._valores[chave] = self._normalizar(chave, valor)
            elif chave not in self._valores and chave != "retencao_dias":
                # Chave de outra versão/app: guarda para regravar igual.
                self._extras[chave] = valor
        # Download único: com o RustDesk embutido ao lado do
        # app, ele vence caminho antigo salvo (fork/instalação),
        # nos dois PCs, sem RustDesk separado.
        try:
            from app.client.plataforma import (
                caminho_rustdesk_embutido)
            embutido = caminho_rustdesk_embutido()
        except Exception:
            embutido = None
        if embutido:
            self._valores["rustdesk_bin"] = embutido
        # Migração da chave antiga, só se a nova ainda não existir.
        if "retencao_historico" not in dados and "retencao_dias" in dados:
            self._valores["retencao_historico"] = (
                normalizar_retencao_historico(dados["retencao_dias"])
            )

    def salvar(self):
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.caminho.with_suffix(".json.tmp")
        dados = dict(self._extras)
        dados.update(self._valores)
        temporario.write_text(
            json.dumps(dados, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporario.replace(self.caminho)

    def atualizar(self, **mudancas):
        """Valida, aplica e salva. Retorna as chaves alteradas."""
        # Compatibilidade com a chave antiga de dias livres.
        if "retencao_dias" in mudancas:
            dias = mudancas.pop("retencao_dias")
            mudancas.setdefault(
                "retencao_historico",
                normalizar_retencao_historico(dias),
            )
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
        if chave == "cliente_tamanho_texto":
            return valor in TAMANHOS_TEXTO_CLIENTE
        if chave == "modo_encaixe_linux":
            return valor in ("sobreposto", "reparent")
        if chave in ("rustdesk_bin", "tecnico"):
            return isinstance(valor, str)
        if chave == "retencao_historico":
            return (
                not isinstance(valor, bool)
                and valor in [opcao for opcao, _ in RETENCOES_HISTORICO]
            )
        return isinstance(valor, bool)

    @staticmethod
    def _normalizar(chave, valor):
        if chave in ("rustdesk_bin", "tecnico"):
            return valor.strip()
        return valor
