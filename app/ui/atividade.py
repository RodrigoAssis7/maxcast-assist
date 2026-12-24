"""Cards da seção "Atividade Recente" do Dashboard.

Mostra os atendimentos mais recentes (dados reais do SQLite) em cards,
seguindo o padrão visual do Maxcast Assist: fundo azul-marinho, cards
arredondados, laranja de destaque e ícones de sistema operacional
desenhados com QPainter (sem imagens externas).
"""

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


STATUS_INFO = {
    "em_andamento": {
        "pill": "Conectado",
        "rodape": "Conexão em andamento",
        "cor": "#22C55E",
        "fundo": "rgba(34, 197, 94, 0.16)",
    },
    "finalizado": {
        "pill": "Finalizado",
        "rodape": "Atendimento concluído",
        "cor": "#22C55E",
        "fundo": "rgba(148, 163, 184, 0.18)",
    },
    "interrompido": {
        "pill": "Interrompido",
        "rodape": "Conexão interrompida",
        "cor": "#F28C28",
        "fundo": "rgba(242, 140, 40, 0.16)",
    },
}

# A pill de "Finalizado" é neutra (cinza), como no mockup aprovado,
# embora o rodapé continue verde ("Atendimento concluído").
PILL_CORES = {
    "em_andamento": "#22C55E",
    "finalizado": "#94A3B8",
    "interrompido": "#F28C28",
}


def detectar_sistema(plataforma):
    """Mapeia o valor bruto de peer_platform para um sistema conhecido."""
    texto = str(plataforma or "").strip().lower()
    # "darwin" contém "win": macOS precisa ser testado antes do Windows.
    if any(chave in texto for chave in ("mac", "darwin", "os x", "osx")):
        return "macos"
    if "windows" in texto or texto.startswith("win"):
        return "windows"
    if any(chave in texto for chave in ("linux", "ubuntu", "debian",
                                        "mint", "fedora", "arch")):
        return "linux"
    return "desconhecido"


def _parse_data(valor):
    if not valor:
        return None
    try:
        data = datetime.fromisoformat(str(valor))
    except (ValueError, TypeError):
        return None
    if data.tzinfo is None:
        data = data.astimezone()
    return data


def formatar_duracao_curta(segundos):
    segundos = max(0, int(segundos or 0))
    horas, resto = divmod(segundos, 3600)
    minutos = resto // 60
    if horas:
        return f"{horas} h {minutos:02d} min"
    if minutos:
        return f"{minutos} min"
    return "menos de 1 min"


def formatar_tempo_relativo(registro, agora=None):
    """Tempo desde o fim do atendimento (ou do início, se em andamento)."""
    referencia = _parse_data(registro.get("fim")) or _parse_data(
        registro.get("inicio")
    )
    if referencia is None:
        return ""
    if agora is None:
        agora = datetime.now(referencia.tzinfo)
    elif agora.tzinfo is None:
        agora = agora.astimezone()

    delta = agora - referencia
    segundos = delta.total_seconds()
    if segundos < 60:
        return "agora"
    if segundos < 3600:
        minutos = int(segundos // 60)
        return f"{minutos} min atrás"
    if referencia.date() == agora.date():
        horas = int(segundos // 3600)
        return f"{horas} h atrás"
    dias = (agora.date() - referencia.date()).days
    if dias == 1:
        return "ontem"
    if dias < 7:
        return f"{dias} dias atrás"
    return referencia.strftime("%d/%m/%Y")


def _formatar_horario(data, agora):
    if data is None:
        return "—"
    if data.date() == agora.date():
        return data.strftime("%H:%M")
    return data.strftime("%d/%m %H:%M")


class IconeSistema(QWidget):
    """Ícone do sistema operacional desenhado com QPainter."""

    def __init__(self, sistema, cores, parent=None):
        super().__init__(parent)
        self.sistema = sistema
        self.cores = cores
        self.setFixedSize(46, 46)
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )

    def atualizar_tema(self, cores):
        self.cores = cores
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(2, 2)
        desenho = {
            "windows": self._desenhar_windows,
            "linux": self._desenhar_linux,
            "macos": self._desenhar_macos,
        }.get(self.sistema, self._desenhar_generico)
        desenho(painter)
        painter.end()

    def _desenhar_windows(self, painter):
        # Quatro quadrados azuis com leve perspectiva, como o logo.
        cores = ["#38BDF8", "#0EA5E9", "#0284C7", "#0369A1"]
        posicoes = [(6, 8), (22, 6), (6, 24), (22, 22)]
        painter.setPen(Qt.PenStyle.NoPen)
        for (x, y), cor in zip(posicoes, cores):
            painter.setBrush(QColor(cor))
            painter.drawRoundedRect(x, y, 14, 14, 2, 2)

    def _desenhar_linux(self, painter):
        # Pinguim simples: corpo preto, barriga branca, bico e pés laranja.
        painter.setPen(Qt.PenStyle.NoPen)
        # Pés
        painter.setBrush(QColor("#F28C28"))
        painter.drawEllipse(9, 36, 10, 5)
        painter.drawEllipse(23, 36, 10, 5)
        # Corpo
        painter.setBrush(QColor("#1F2937"))
        painter.drawEllipse(8, 3, 26, 36)
        # Barriga/rosto
        painter.setBrush(QColor("#F8FAFC"))
        painter.drawEllipse(13, 13, 16, 24)
        # Olhos
        painter.setBrush(QColor("#111827"))
        painter.drawEllipse(16, 10, 3, 4)
        painter.drawEllipse(23, 10, 3, 4)
        # Bico
        painter.setBrush(QColor("#F28C28"))
        bico = QPainterPath()
        bico.moveTo(18, 15)
        bico.lineTo(24, 15)
        bico.lineTo(21, 19)
        bico.closeSubpath()
        painter.drawPath(bico)

    def _desenhar_macos(self, painter):
        cor = QColor(self.cores.get("text", "#F1F5F9"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(cor)
        # Maçã estilizada: dois círculos sobrepostos + folha.
        painter.drawEllipse(7, 13, 17, 22)
        painter.drawEllipse(18, 13, 17, 22)
        folha = QPainterPath()
        folha.moveTo(21, 12)
        folha.cubicTo(21, 5, 27, 2, 32, 3)
        folha.cubicTo(32, 9, 27, 13, 21, 12)
        painter.drawPath(folha)
        # Mordida na cor do card.
        painter.setBrush(QColor(self.cores.get("surface", "#19263A")))
        painter.drawEllipse(30, 18, 11, 11)

    def _desenhar_generico(self, painter):
        cor = QColor(self.cores.get("muted", "#94A3B8"))
        caneta = QPen(cor, 2.4)
        caneta.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(caneta)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(5, 8, 32, 23, 3, 3)
        painter.drawLine(21, 31, 21, 37)
        painter.drawLine(13, 38, 29, 38)
        # Pontinho laranja discreto, no padrão da marca.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F28C28"))
        painter.drawEllipse(18, 17, 6, 6)


class CartaoAtividade(QFrame):
    """Um card de atendimento recente."""

    def __init__(self, registro, cores, agora=None, parent=None):
        super().__init__(parent)
        self.registro = registro
        self.cores = cores
        self.setObjectName("activityCard")
        self.setMinimumHeight(192)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )

        status = registro.get("status") or "finalizado"
        info = STATUS_INFO.get(status, STATUS_INFO["finalizado"])
        self.status = status

        inicio = _parse_data(registro.get("inicio"))
        fim = _parse_data(registro.get("fim"))
        if agora is None:
            referencia = fim or inicio
            agora = (
                datetime.now(referencia.tzinfo)
                if referencia is not None
                else datetime.now().astimezone()
            )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # Topo: pill de status + tempo relativo.
        topo = QHBoxLayout()
        topo.setSpacing(8)
        self.pill_label = QLabel(f"●  {info['pill']}")
        self.pill_label.setObjectName("activityPill")
        topo.addWidget(self.pill_label)
        topo.addStretch()
        self.relativo_label = QLabel(
            formatar_tempo_relativo(registro, agora=agora)
        )
        self.relativo_label.setObjectName("activityRelative")
        topo.addWidget(self.relativo_label)
        layout.addLayout(topo)

        # Ícone do sistema + nome/ID do aparelho.
        meio = QHBoxLayout()
        meio.setSpacing(14)
        self.icone = IconeSistema(
            detectar_sistema(registro.get("peer_platform")), cores
        )
        meio.addWidget(self.icone, 0, Qt.AlignmentFlag.AlignTop)

        textos = QVBoxLayout()
        textos.setSpacing(3)
        nome = str(registro.get("peer_name") or "").strip()
        self.nome_label = QLabel(nome or "Cliente sem nome")
        self.nome_label.setObjectName("activityDeviceName")
        self.nome_label.setWordWrap(True)
        textos.addWidget(self.nome_label)

        self.id_label = QLabel(f"ID: {registro.get('peer_id') or '—'}")
        self.id_label.setObjectName("activityMuted")
        textos.addWidget(self.id_label)
        meio.addLayout(textos, 1)
        layout.addLayout(meio)

        # Horário e duração.
        if status == "em_andamento":
            horario = f"{_formatar_horario(inicio, agora)} – agora"
            duracao_segundos = (
                (agora - inicio).total_seconds() if inicio else 0
            )
        else:
            horario = (
                f"{_formatar_horario(inicio, agora)} – "
                f"{_formatar_horario(fim, agora)}"
            )
            duracao_segundos = registro.get("duracao_segundos")
            if duracao_segundos is None and inicio and fim:
                duracao_segundos = (fim - inicio).total_seconds()

        detalhes = QHBoxLayout()
        detalhes.setSpacing(14)
        self.horario_label = QLabel(f"◷  {horario}")
        self.horario_label.setObjectName("activityMuted")
        detalhes.addWidget(self.horario_label)
        self.duracao_label = QLabel(
            f"⏱  {formatar_duracao_curta(duracao_segundos)}"
        )
        self.duracao_label.setObjectName("activityMuted")
        detalhes.addWidget(self.duracao_label)
        detalhes.addStretch()
        layout.addLayout(detalhes)

        layout.addStretch()

        # Rodapé com o status por extenso.
        separador = QFrame()
        separador.setObjectName("activitySeparator")
        separador.setFixedHeight(1)
        layout.addWidget(separador)

        simbolo = "●" if status == "em_andamento" else (
            "✓" if status == "finalizado" else "⚠"
        )
        self.rodape_label = QLabel(f"{simbolo}  {info['rodape']}")
        self.rodape_label.setObjectName("activityFooter")
        layout.addWidget(self.rodape_label)

        self.atualizar_tema(cores)

    def atualizar_tema(self, cores):
        self.cores = cores
        info = STATUS_INFO.get(self.status, STATUS_INFO["finalizado"])
        cor_pill = PILL_CORES.get(self.status, "#94A3B8")
        self.setStyleSheet(f"""
            #activityCard {{
                background-color: {cores.get('activity_card', cores['surface'])};
                border: 1px solid {cores['border']};
                border-radius: 12px;
            }}
            #activityPill {{
                background-color: {info['fundo']};
                color: {cor_pill};
                border-radius: 10px;
                padding: 4px 11px;
                font-size: 11px;
                font-weight: 700;
            }}
            #activityRelative, #activityMuted {{
                background: transparent;
                color: {cores['muted']};
                font-size: 12px;
            }}
            #activityDeviceName {{
                background: transparent;
                color: {cores['text']};
                font-size: 16px;
                font-weight: 700;
            }}
            #activitySeparator {{
                background-color: {cores['border']};
                border: none;
            }}
            #activityFooter {{
                background: transparent;
                color: {info['cor']};
                font-size: 12px;
                font-weight: 700;
            }}
        """)
        self.icone.atualizar_tema(cores)


class SecaoAtividadeRecente(QWidget):
    """Seção do Dashboard com até 4 cards de atendimentos recentes."""

    historico_solicitado = Signal()
    LIMITE_CARDS = 4

    def __init__(self, cores, parent=None):
        super().__init__(parent)
        self.cores = cores
        self.cartoes = []
        self._colunas = 4

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        cabecalho = QHBoxLayout()
        cabecalho.setSpacing(10)
        icone_titulo = QLabel("◷")
        icone_titulo.setObjectName("activitySectionIcon")
        cabecalho.addWidget(icone_titulo)
        titulo = QLabel("Atividade Recente")
        titulo.setObjectName("activitySectionTitle")
        cabecalho.addWidget(titulo)
        cabecalho.addStretch()

        self.historico_button = QPushButton("Ver histórico completo  →")
        self.historico_button.setObjectName("activityHistoryButton")
        self.historico_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.historico_button.clicked.connect(
            self.historico_solicitado.emit
        )
        cabecalho.addWidget(self.historico_button)
        layout.addLayout(cabecalho)

        self.grade = QGridLayout()
        self.grade.setContentsMargins(0, 0, 0, 0)
        self.grade.setSpacing(16)
        layout.addLayout(self.grade)

        self.vazio_label = QLabel(
            "Nenhum atendimento registrado ainda. "
            "Quando um cliente conectar, ele aparece aqui."
        )
        self.vazio_label.setObjectName("activityEmpty")
        self.vazio_label.setWordWrap(True)
        self.vazio_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vazio_label.hide()
        layout.addWidget(self.vazio_label)

        self.atualizar_tema(cores)

    def atualizar(self, registros, cores=None, agora=None):
        if cores is not None:
            self.cores = cores
        recentes = list(registros or [])[: self.LIMITE_CARDS]

        for cartao in self.cartoes:
            self.grade.removeWidget(cartao)
            cartao.setParent(None)
            cartao.deleteLater()
        self.cartoes = [
            CartaoAtividade(registro, self.cores, agora=agora)
            for registro in recentes
        ]
        self.vazio_label.setVisible(not self.cartoes)
        self._reorganizar()

    def atualizar_tema(self, cores):
        self.cores = cores
        self.setStyleSheet(f"""
            #activitySectionIcon {{
                background: transparent;
                color: {cores['orange']};
                font-size: 20px;
                font-weight: 800;
            }}
            #activitySectionTitle {{
                background: transparent;
                color: {cores['text']};
                font-size: 17px;
                font-weight: 750;
            }}
            #activityHistoryButton {{
                background-color: {cores['surface']};
                color: {cores['text']};
                border: 1px solid {cores['border']};
                border-radius: 7px;
                padding: 7px 12px;
                font-size: 12px;
                font-weight: 600;
            }}
            #activityHistoryButton:hover {{
                background-color: {cores['surface_alt']};
            }}
            #activityEmpty {{
                background-color: {cores.get('activity_card', cores['surface'])};
                color: {cores['muted']};
                border: 1px solid {cores['border']};
                border-radius: 12px;
                padding: 32px 18px;
            }}
        """)
        for cartao in self.cartoes:
            cartao.atualizar_tema(cores)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        largura = event.size().width()
        colunas = 4 if largura >= 960 else (2 if largura >= 540 else 1)
        if colunas != self._colunas:
            self._colunas = colunas
            self._reorganizar()

    def _reorganizar(self):
        for cartao in self.cartoes:
            self.grade.removeWidget(cartao)
        for indice, cartao in enumerate(self.cartoes):
            linha, coluna = divmod(indice, self._colunas)
            self.grade.addWidget(cartao, linha, coluna)
        for coluna in range(4):
            self.grade.setColumnStretch(
                coluna, 1 if coluna < self._colunas else 0
            )
