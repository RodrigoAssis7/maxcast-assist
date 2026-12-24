"""Tela Histórico: atendimentos encerrados em cards, com busca e filtros.

Segue a prévia aprovada pelo Rodrigo e o padrão visual do Maxcast
Assist: fundo azul-marinho, cards arredondados, laranja de destaque,
pills de status e ícones de sistema operacional (Linux/macOS com as
imagens oficiais embutidas em app/ui/icones.py).
"""

import unicodedata
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.ui.icones_modulo import IconeModulo
from app.ui.atividade import (
    IconeSistema,
    detectar_sistema,
    formatar_duracao_curta,
    formatar_tempo_relativo,
    _parse_data,
)


# Renderizar centenas de widgets de uma vez travaria a abertura da
# tela; mostramos os mais recentes e avisamos quando há corte. A
# busca/filtros continuam valendo para todos os registros recebidos
# (o banco já limita a consulta a 500).
LIMITE_CARDS = 200

FILTROS = [
    ("todos", "Todos"),
    ("finalizado", "Finalizados"),
    ("interrompido", "Interrompidos"),
]

PILL_HISTORICO = {
    "finalizado": {
        "texto": "Finalizado",
        "cor": "#22C55E",
        "fundo": "rgba(34, 197, 94, 0.16)",
    },
    "interrompido": {
        "texto": "Interrompido",
        "cor": "#F28C28",
        "fundo": "rgba(242, 140, 40, 0.16)",
    },
}


def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto.lower().strip()


def grupo_periodo(registro, agora):
    """'Hoje', 'Ontem' ou 'Mais antigos', pela data de encerramento."""
    referencia = _parse_data(registro.get("fim")) or _parse_data(
        registro.get("inicio")
    )
    if referencia is None:
        return "Mais antigos"
    dias = (agora.date() - referencia.date()).days
    if dias <= 0:
        return "Hoje"
    if dias == 1:
        return "Ontem"
    return "Mais antigos"


def filtrar_registros(registros, busca="", filtro="todos"):
    termo = _normalizar(busca)
    resultado = []
    for registro in registros or []:
        if filtro != "todos" and registro.get("status") != filtro:
            continue
        if termo:
            campos = " ".join([
                _normalizar(registro.get("peer_name")),
                _normalizar(registro.get("peer_id")),
                _normalizar(registro.get("peer_platform")),
            ])
            if termo not in campos:
                continue
        resultado.append(registro)
    return resultado


def _relativo_curto(registro, agora):
    texto = formatar_tempo_relativo(registro, agora=agora)
    if texto.endswith(" atrás"):
        return "há " + texto[: -len(" atrás")]
    if texto == "agora":
        return "agora"
    if texto == "ontem" or "dias" in texto:
        return texto
    referencia = _parse_data(registro.get("fim")) or _parse_data(
        registro.get("inicio")
    )
    if referencia is not None and referencia.year == agora.year:
        return referencia.strftime("%d/%m")
    return texto


def _periodo_texto(registro):
    inicio = _parse_data(registro.get("inicio"))
    fim = _parse_data(registro.get("fim"))
    if inicio is None:
        return "—"
    if fim is None:
        return inicio.strftime("%d/%m/%Y • %H:%M – —")
    if inicio.date() == fim.date():
        return (
            f"{inicio.strftime('%d/%m/%Y')} • "
            f"{inicio.strftime('%H:%M')} – {fim.strftime('%H:%M')}"
        )
    return (
        f"{inicio.strftime('%d/%m %H:%M')} – "
        f"{fim.strftime('%d/%m/%Y %H:%M')}"
    )


class CartaoHistorico(QFrame):
    """Um atendimento encerrado, em card-linha."""

    def __init__(self, registro, cores, agora=None, parent=None):
        super().__init__(parent)
        self.registro = registro
        self.cores = cores
        self.status = registro.get("status") or "finalizado"
        self.setObjectName("historyCard")
        self.setMinimumHeight(76)

        if agora is None:
            referencia = _parse_data(registro.get("fim")) or _parse_data(
                registro.get("inicio")
            )
            agora = (
                datetime.now(referencia.tzinfo)
                if referencia is not None
                else datetime.now().astimezone()
            )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(16)

        self.icone = IconeSistema(
            detectar_sistema(registro.get("peer_platform")), cores
        )
        layout.addWidget(self.icone, 0, Qt.AlignmentFlag.AlignVCenter)

        textos = QVBoxLayout()
        textos.setSpacing(3)
        nome = str(registro.get("peer_name") or "").strip()
        self.nome_label = QLabel(nome or "Cliente sem nome")
        self.nome_label.setObjectName("historyDeviceName")
        textos.addWidget(self.nome_label)

        plataforma = str(registro.get("peer_platform") or "").strip()
        self.sub_label = QLabel(
            f"ID: {registro.get('peer_id') or '—'}  •  "
            f"{plataforma or 'Sistema não informado'}"
        )
        self.sub_label.setObjectName("historyMuted")
        textos.addWidget(self.sub_label)
        layout.addLayout(textos, 3)

        meio = QVBoxLayout()
        meio.setSpacing(3)
        self.periodo_label = QLabel(f"◷  {_periodo_texto(registro)}")
        self.periodo_label.setObjectName("historyMuted")
        meio.addWidget(self.periodo_label)

        duracao = registro.get("duracao_segundos")
        if duracao is None:
            inicio = _parse_data(registro.get("inicio"))
            fim = _parse_data(registro.get("fim"))
            duracao = (
                (fim - inicio).total_seconds() if inicio and fim else 0
            )
        self.duracao_label = QLabel(
            f"◷  Duração: {formatar_duracao_curta(duracao)}"
        )
        self.duracao_label.setObjectName("historyMuted")
        meio.addWidget(self.duracao_label)
        layout.addLayout(meio, 3)

        direita = QVBoxLayout()
        direita.setSpacing(5)
        info = PILL_HISTORICO.get(
            self.status, PILL_HISTORICO["finalizado"]
        )
        self.pill_label = QLabel(f"●  {info['texto']}")
        self.pill_label.setObjectName("historyPill")
        self.pill_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        direita.addWidget(
            self.pill_label, 0, Qt.AlignmentFlag.AlignRight
        )
        self.relativo_label = QLabel(_relativo_curto(registro, agora))
        self.relativo_label.setObjectName("historyMuted")
        self.relativo_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        direita.addWidget(self.relativo_label)
        layout.addLayout(direita)

        self.atualizar_tema(cores)

    def atualizar_tema(self, cores):
        self.cores = cores
        info = PILL_HISTORICO.get(
            self.status, PILL_HISTORICO["finalizado"]
        )
        self.setStyleSheet(f"""
            #historyCard {{
                background-color: {cores['surface']};
                border: 1px solid {cores['border']};
                border-radius: 12px;
            }}
            #historyDeviceName {{
                background: transparent;
                color: {cores['text']};
                font-size: 15px;
                font-weight: 700;
            }}
            #historyMuted {{
                background: transparent;
                color: {cores['muted']};
                font-size: 12px;
            }}
            #historyPill {{
                background-color: {info['fundo']};
                color: {info['cor']};
                border-radius: 10px;
                padding: 4px 11px;
                font-size: 11px;
                font-weight: 700;
            }}
        """)
        self.icone.atualizar_tema(cores)


class PaginaHistorico(QWidget):
    """Histórico completo: busca, filtros e cards agrupados."""

    def __init__(self, cores, parent=None):
        super().__init__(parent)
        self.cores = cores
        self.registros = []
        self.filtro = "todos"
        self.cartoes = []
        self._agora = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(14)

        cabecalho = QHBoxLayout()
        cabecalho.setSpacing(14)
        self.icone_cabecalho = IconeModulo("relogio", cores)
        cabecalho.addWidget(self.icone_cabecalho)
        descricao = QLabel(
            "Registro dos atendimentos finalizados ou interrompidos."
        )
        descricao.setObjectName("mutedText")
        descricao.setWordWrap(True)
        cabecalho.addWidget(descricao, 1)
        layout.addLayout(cabecalho)

        ferramentas = QHBoxLayout()
        ferramentas.setSpacing(10)
        self.busca_input = QLineEdit()
        self.busca_input.setObjectName("historySearch")
        self.busca_input.setPlaceholderText("Buscar por cliente ou ID...")
        self.busca_input.setClearButtonEnabled(True)
        self.busca_input.textChanged.connect(self._refiltrar)
        ferramentas.addWidget(self.busca_input, 1)
        ferramentas.addStretch()

        self.filtro_buttons = {}
        for chave, rotulo in FILTROS:
            botao = QPushButton(rotulo)
            botao.setObjectName("historyFilter")
            botao.setCheckable(True)
            botao.setCursor(Qt.CursorShape.PointingHandCursor)
            botao.clicked.connect(
                lambda checked=False, c=chave: self._definir_filtro(c)
            )
            self.filtro_buttons[chave] = botao
            ferramentas.addWidget(botao)
        self.filtro_buttons["todos"].setChecked(True)
        layout.addLayout(ferramentas)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.conteudo = QWidget()
        self.conteudo.setObjectName("historyContent")
        self.lista_layout = QVBoxLayout(self.conteudo)
        self.lista_layout.setContentsMargins(0, 0, 6, 0)
        self.lista_layout.setSpacing(10)
        self.scroll.setWidget(self.conteudo)
        layout.addWidget(self.scroll, 1)

        self.atualizar_tema(cores)

    # -- dados -----------------------------------------------------
    def atualizar(self, registros, cores=None, agora=None):
        if cores is not None:
            self.cores = cores
        self.registros = [
            registro for registro in (registros or [])
            if registro.get("status") != "em_andamento"
        ]
        self._agora = agora
        self._reconstruir()

    def _definir_filtro(self, filtro):
        self.filtro = filtro
        for chave, botao in self.filtro_buttons.items():
            botao.setChecked(chave == filtro)
        self._reconstruir()

    def _refiltrar(self, _texto=""):
        self._reconstruir()

    def _limpar_lista(self):
        while self.lista_layout.count():
            item = self.lista_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.cartoes = []

    def _reconstruir(self):
        self._limpar_lista()
        agora = self._agora or datetime.now().astimezone()
        filtrados = filtrar_registros(
            self.registros, self.busca_input.text(), self.filtro
        )
        visiveis = filtrados[:LIMITE_CARDS]

        if not visiveis:
            if not self.registros:
                mensagem = (
                    "Nenhum atendimento encerrado ainda. "
                    "Quando um suporte terminar, ele aparece aqui."
                )
            else:
                mensagem = (
                    "Nenhum atendimento encontrado para essa busca "
                    "ou filtro."
                )
            vazio = QLabel(mensagem)
            vazio.setObjectName("historyEmpty")
            vazio.setWordWrap(True)
            vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.lista_layout.addWidget(vazio)
            self.lista_layout.addStretch()
            self.atualizar_tema(self.cores)
            return

        grupo_atual = None
        for registro in visiveis:
            grupo = grupo_periodo(registro, agora)
            if grupo != grupo_atual:
                grupo_atual = grupo
                rotulo = QLabel(grupo.upper())
                rotulo.setObjectName("historyGroup")
                self.lista_layout.addWidget(rotulo)
            cartao = CartaoHistorico(registro, self.cores, agora=agora)
            self.cartoes.append(cartao)
            self.lista_layout.addWidget(cartao)

        if len(filtrados) > LIMITE_CARDS:
            aviso = QLabel(
                f"Mostrando os {LIMITE_CARDS} atendimentos mais "
                f"recentes de {len(filtrados)}. Use a busca para "
                "encontrar os mais antigos."
            )
            aviso.setObjectName("historyEmpty")
            aviso.setWordWrap(True)
            aviso.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.lista_layout.addWidget(aviso)

        self.lista_layout.addStretch()
        self.atualizar_tema(self.cores)

    # -- tema ------------------------------------------------------
    def atualizar_tema(self, cores):
        self.cores = cores
        self.setStyleSheet(f"""
            #historyContent {{
                background: transparent;
            }}
            #historySearch {{
                background-color: {cores['input']};
                color: {cores['text']};
                border: 1px solid {cores['border']};
                border-radius: 9px;
                padding: 10px 13px;
                font-size: 13px;
            }}
            #historySearch:focus {{
                border: 1px solid {cores['blue']};
            }}
            #historyFilter {{
                background-color: {cores.get('input', cores['surface'])};
                color: {cores['text']};
                border: 1px solid {cores['border']};
                border-radius: 17px;
                padding: 8px 16px;
                font-size: 12px;
                font-weight: 600;
            }}
            #historyFilter:hover {{
                background-color: {cores['surface_alt']};
            }}
            #historyFilter:checked {{
                background-color: {cores['orange']};
                color: #FFFFFF;
                border: 1px solid {cores['orange']};
            }}
            #historyGroup {{
                background: transparent;
                color: {cores['muted']};
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 1px;
                padding-top: 6px;
            }}
            #historyEmpty {{
                background-color: {cores['surface']};
                color: {cores['muted']};
                border: 1px solid {cores['border']};
                border-radius: 12px;
                padding: 28px 18px;
            }}
        """)
        for cartao in self.cartoes:
            cartao.atualizar_tema(cores)
        if getattr(self, "icone_cabecalho", None) is not None:
            self.icone_cabecalho.atualizar_tema(cores)
