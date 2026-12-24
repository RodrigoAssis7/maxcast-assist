"""Tela Atendimentos: sessões remotas em andamento, ao vivo.

Segue a prévia aprovada pelo Rodrigo e o padrão visual do Maxcast
Assist. Cada sessão ativa é um card clicável: clicar seleciona a
sessão (destaque visual) e emite ``sessao_selecionada`` para a janela
principal ativar a aba correspondente na faixa "SESSÕES REMOTAS".
Alternar entre sessões nunca desconecta as outras — os cronômetros
continuam contando para todas.

Limitação atual: a janela remota de cada sessão vive no processo do
RustDesk modificado e ainda não existe mecanismo (IPC/comando) para
trazê-la para frente a partir daqui. O clique hoje seleciona a sessão
no Maxcast Assist (card + aba); quando o RustDesk modificado expuser
um comando de foco, ele deve ser ligado em
``MainWindow.selecionar_sessao`` (ponto de extensão documentado lá).
"""

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui.atividade import (
    IconeSistema,
    detectar_sistema,
    formatar_tempo_relativo,
    _parse_data,
)


def formatar_cronometro(segundos):
    segundos = max(0, int(segundos or 0))
    horas, resto = divmod(segundos, 3600)
    minutos, segundos = divmod(resto, 60)
    return f"{horas:02d}:{minutos:02d}:{segundos:02d}"


def texto_contador(quantidade):
    if quantidade <= 0:
        return "●  Nenhuma sessão ativa"
    if quantidade == 1:
        return "●  1 sessão ativa agora"
    return f"●  {quantidade} sessões ativas agora"


def _relativo(registro, agora):
    texto = formatar_tempo_relativo(
        {"inicio": registro.get("inicio"), "fim": None}, agora=agora
    )
    if texto.endswith(" atrás"):
        return "há " + texto[: -len(" atrás")]
    return texto


class CartaoAtendimento(QFrame):
    """Uma sessão em andamento, clicável para navegar até ela."""

    clicado = Signal(object)  # connection_id

    def __init__(self, registro, cores, agora=None, parent=None):
        super().__init__(parent)
        self.registro = registro
        self.cores = cores
        self.connection_id = registro.get("connection_id")
        self.selecionado = False
        self.setObjectName("activeCard")
        self.setMinimumHeight(92)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Clique para navegar para esta conexão")

        self.inicio = _parse_data(registro.get("inicio"))
        if agora is None:
            agora = (
                datetime.now(self.inicio.tzinfo)
                if self.inicio is not None
                else datetime.now().astimezone()
            )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(16)

        caixa_icone = QFrame()
        caixa_icone.setObjectName("activeIconBox")
        caixa_icone.setFixedSize(58, 58)
        caixa_layout = QHBoxLayout(caixa_icone)
        caixa_layout.setContentsMargins(6, 6, 6, 6)
        self.icone = IconeSistema(
            detectar_sistema(registro.get("peer_platform")), cores
        )
        caixa_layout.addWidget(
            self.icone, 0, Qt.AlignmentFlag.AlignCenter
        )
        layout.addWidget(
            caixa_icone, 0, Qt.AlignmentFlag.AlignVCenter
        )

        textos = QVBoxLayout()
        textos.setSpacing(3)
        nome = str(registro.get("peer_name") or "").strip()
        self.nome_label = QLabel(nome or "Cliente sem nome")
        self.nome_label.setObjectName("activeDeviceName")
        textos.addWidget(self.nome_label)

        plataforma = str(registro.get("peer_platform") or "").strip()
        self.sub_label = QLabel(
            f"ID: {registro.get('peer_id') or '—'}  •  "
            f"{plataforma or 'Sistema não informado'}"
        )
        self.sub_label.setObjectName("activeMuted")
        textos.addWidget(self.sub_label)
        layout.addLayout(textos, 3)

        meio = QVBoxLayout()
        meio.setSpacing(2)
        if self.inicio is None:
            inicio_texto = "Início —"
        elif self.inicio.date() == agora.date():
            inicio_texto = f"Início às {self.inicio.strftime('%H:%M')}"
        else:
            inicio_texto = (
                f"Início em {self.inicio.strftime('%d/%m às %H:%M')}"
            )
        self.inicio_label = QLabel(inicio_texto)
        self.inicio_label.setObjectName("activeMuted")
        meio.addWidget(self.inicio_label)

        cronometro_linha = QHBoxLayout()
        cronometro_linha.setSpacing(8)
        self.cronometro_label = QLabel("00:00:00")
        self.cronometro_label.setObjectName("activeTimer")
        cronometro_linha.addWidget(self.cronometro_label)
        andamento = QLabel("em andamento")
        andamento.setObjectName("activeMuted")
        cronometro_linha.addWidget(
            andamento, 0, Qt.AlignmentFlag.AlignBottom
        )
        cronometro_linha.addStretch()
        meio.addLayout(cronometro_linha)
        layout.addLayout(meio, 3)

        direita = QVBoxLayout()
        direita.setSpacing(5)
        self.pill_label = QLabel("●  Conectado")
        self.pill_label.setObjectName("activePill")
        self.pill_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        direita.addWidget(
            self.pill_label, 0, Qt.AlignmentFlag.AlignRight
        )
        self.relativo_label = QLabel("")
        self.relativo_label.setObjectName("activeMuted")
        self.relativo_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        direita.addWidget(self.relativo_label)
        layout.addLayout(direita)

        self.atualizar_cronometro(agora)
        self.atualizar_tema(cores)

    # -- navegação entre conexões ----------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicado.emit(self.connection_id)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (
            Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space
        ):
            self.clicado.emit(self.connection_id)
            event.accept()
            return
        super().keyPressEvent(event)

    def definir_selecionado(self, selecionado):
        self.selecionado = bool(selecionado)
        self.atualizar_tema(self.cores)

    # -- cronômetro --------------------------------------------------
    def atualizar_cronometro(self, agora=None):
        if agora is None:
            agora = (
                datetime.now(self.inicio.tzinfo)
                if self.inicio is not None
                else datetime.now().astimezone()
            )
        if self.inicio is None:
            segundos = 0
        else:
            segundos = (agora - self.inicio).total_seconds()
        self.cronometro_label.setText(formatar_cronometro(segundos))
        self.relativo_label.setText(_relativo(self.registro, agora))

    # -- tema --------------------------------------------------------
    def atualizar_tema(self, cores):
        self.cores = cores
        verde = cores.get("green", "#22C55E")
        if self.selecionado:
            borda = verde
            fundo = cores.get("surface_alt", cores["surface"])
        else:
            borda = cores["border"]
            fundo = cores.get("activity_card", cores["surface"])
        self.setStyleSheet(f"""
            #activeCard {{
                background-color: {fundo};
                border: 1px solid {borda};
                border-left: 4px solid {verde};
                border-radius: 12px;
            }}
            #activeCard:hover {{
                border-color: {verde};
            }}
            #activeCard:focus {{
                border-color: {cores['orange']};
            }}
            #activeIconBox {{
                background-color: {cores.get('surface_alt', cores['surface'])};
                border-radius: 10px;
            }}
            #activeDeviceName {{
                background: transparent;
                color: {cores['text']};
                font-size: 15px;
                font-weight: 700;
            }}
            #activeMuted {{
                background: transparent;
                color: {cores['muted']};
                font-size: 12px;
            }}
            #activeTimer {{
                background: transparent;
                color: {verde};
                font-family: "DejaVu Sans Mono", "Consolas", monospace;
                font-size: 26px;
                font-weight: 700;
            }}
            #activePill {{
                background-color: rgba(34, 197, 94, 0.16);
                color: {verde};
                border-radius: 10px;
                padding: 4px 11px;
                font-size: 11px;
                font-weight: 700;
            }}
        """)
        self.icone.atualizar_tema(cores)


class _IconeMonitorVazio(QWidget):
    """Monitor laranja dentro de círculo, do estado vazio aprovado."""

    def __init__(self, cores, parent=None):
        super().__init__(parent)
        self.cores = cores
        self.setFixedSize(84, 84)
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )

    def atualizar_tema(self, cores):
        self.cores = cores
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        laranja = QColor(self.cores.get("orange", "#F28C28"))
        painter.setPen(QPen(QColor(self.cores["border"]), 1.4))
        painter.setBrush(QColor(
            self.cores.get("surface_alt", self.cores["surface"])
        ))
        painter.drawEllipse(4, 4, 76, 76)
        caneta = QPen(laranja, 3)
        caneta.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        caneta.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(caneta)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(22, 26, 40, 28, 4, 4)
        painter.drawLine(42, 54, 42, 62)
        painter.drawLine(31, 63, 53, 63)
        painter.end()


class PaginaAtendimentos(QWidget):
    """Sessões em andamento: cards ao vivo e navegação entre elas."""

    nova_conexao_solicitada = Signal()
    sessao_selecionada = Signal(object)  # connection_id

    def __init__(self, cores, parent=None):
        super().__init__(parent)
        self.cores = cores
        self.registros = []
        self.cartoes = []
        self.sessao_selecionada_id = None
        self.estado_vazio = None
        self.botao_iniciar_conexao = None
        self._agora = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(14)

        descricao = QLabel(
            "Acompanhamento das conexões remotas em andamento."
        )
        descricao.setObjectName("mutedText")
        layout.addWidget(descricao)

        topo = QHBoxLayout()
        topo.setSpacing(10)
        self.contador_label = QLabel(texto_contador(0))
        self.contador_label.setObjectName("activeCounter")
        topo.addWidget(self.contador_label)
        topo.addStretch()
        self.botao_nova_conexao = QPushButton("+ Nova conexão")
        self.botao_nova_conexao.setObjectName("primaryButton")
        self.botao_nova_conexao.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_nova_conexao.clicked.connect(
            self.nova_conexao_solicitada.emit
        )
        topo.addWidget(self.botao_nova_conexao)
        layout.addLayout(topo)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.conteudo = QWidget()
        self.conteudo.setObjectName("activeContent")
        self.lista_layout = QVBoxLayout(self.conteudo)
        self.lista_layout.setContentsMargins(0, 0, 6, 0)
        self.lista_layout.setSpacing(12)
        self.scroll.setWidget(self.conteudo)
        layout.addWidget(self.scroll, 1)

        self.atualizar_tema(cores)
        self._reconstruir()

    # -- dados -------------------------------------------------------
    def atualizar(self, registros, cores=None, agora=None):
        if cores is not None:
            self.cores = cores
        self.registros = [
            registro for registro in (registros or [])
            if registro.get("status") in (None, "em_andamento")
        ]
        # Mais antiga primeiro: quem está conectado há mais tempo
        # aparece no topo, como na prévia aprovada.
        self.registros.sort(key=lambda r: str(r.get("inicio") or ""))
        self._agora = agora
        ids = {r.get("connection_id") for r in self.registros}
        if self.sessao_selecionada_id not in ids:
            self.sessao_selecionada_id = None
        self._reconstruir()

    def atualizar_cronometros(self, agora=None):
        """Tick de 1s: atualiza os cronômetros sem reconstruir cards."""
        for cartao in self.cartoes:
            cartao.atualizar_cronometro(agora)

    def selecionar_sessao(self, connection_id):
        """Destaca o card da sessão (sem desconectar nenhuma outra)."""
        self.sessao_selecionada_id = connection_id
        for cartao in self.cartoes:
            cartao.definir_selecionado(
                cartao.connection_id == connection_id
            )

    def _ao_clicar_cartao(self, connection_id):
        self.selecionar_sessao(connection_id)
        self.sessao_selecionada.emit(connection_id)

    def _limpar_lista(self):
        while self.lista_layout.count():
            item = self.lista_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            elif item.layout() is not None:
                self._limpar_layout(item.layout())
        self.cartoes = []
        self.estado_vazio = None
        self.botao_iniciar_conexao = None

    def _limpar_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            elif item.layout() is not None:
                self._limpar_layout(item.layout())

    def _reconstruir(self):
        self._limpar_lista()
        agora = self._agora or datetime.now().astimezone()
        self.contador_label.setText(texto_contador(len(self.registros)))

        if not self.registros:
            self.lista_layout.addStretch()
            linha = QHBoxLayout()
            linha.addStretch()
            linha.addWidget(self._criar_estado_vazio())
            linha.addStretch()
            self.lista_layout.addLayout(linha)
            self.lista_layout.addStretch()
            self.atualizar_tema(self.cores)
            return

        for registro in self.registros:
            cartao = CartaoAtendimento(
                registro, self.cores, agora=agora
            )
            cartao.clicado.connect(self._ao_clicar_cartao)
            if cartao.connection_id == self.sessao_selecionada_id:
                cartao.definir_selecionado(True)
            self.cartoes.append(cartao)
            self.lista_layout.addWidget(cartao)

        nota = QLabel(
            "As sessões aparecem e saem daqui em tempo real, "
            "conforme os clientes conectam e desconectam. "
            "Clique em um card para navegar para aquela conexão, "
            "sem encerrar as outras."
        )
        nota.setObjectName("activeNote")
        nota.setWordWrap(True)
        self.lista_layout.addWidget(nota)
        self.lista_layout.addStretch()
        self.atualizar_tema(self.cores)

    def _criar_estado_vazio(self):
        card = QFrame()
        card.setObjectName("activeEmpty")
        card.setFixedWidth(680)
        card.setMinimumHeight(320)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(32, 36, 32, 36)
        layout.setSpacing(10)

        self.icone_vazio = _IconeMonitorVazio(self.cores)
        layout.addWidget(
            self.icone_vazio, 0, Qt.AlignmentFlag.AlignHCenter
        )

        titulo = QLabel("Nenhum atendimento em andamento")
        titulo.setObjectName("activeEmptyTitle")
        titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(titulo)

        frase = QLabel(
            "Quando uma conexão remota começar, ela aparece aqui\n"
            "em tempo real, com o cronômetro da sessão."
        )
        frase.setObjectName("activeMuted")
        frase.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(frase)

        layout.addSpacing(8)
        self.botao_iniciar_conexao = QPushButton(
            "Iniciar nova conexão"
        )
        self.botao_iniciar_conexao.setObjectName("primaryButton")
        self.botao_iniciar_conexao.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_iniciar_conexao.clicked.connect(
            self.nova_conexao_solicitada.emit
        )
        layout.addWidget(
            self.botao_iniciar_conexao,
            0,
            Qt.AlignmentFlag.AlignHCenter,
        )

        self.estado_vazio = card
        return card

    # -- tema --------------------------------------------------------
    def atualizar_tema(self, cores):
        self.cores = cores
        verde = cores.get("green", "#22C55E")
        if self.registros:
            contador_estilo = f"""
                background-color: rgba(34, 197, 94, 0.14);
                color: {verde};
                border: 1px solid rgba(34, 197, 94, 0.45);
            """
        else:
            contador_estilo = f"""
                background-color: {cores['surface']};
                color: {cores['muted']};
                border: 1px solid {cores['border']};
            """
        self.setStyleSheet(f"""
            #activeContent {{
                background: transparent;
            }}
            #activeCounter {{
                {contador_estilo}
                border-radius: 17px;
                padding: 8px 16px;
                font-size: 12px;
                font-weight: 700;
            }}
            #activeNote {{
                background: transparent;
                color: {cores['muted']};
                font-size: 12px;
                padding-top: 2px;
            }}
            #activeEmpty {{
                background-color: {cores.get('activity_card', cores['surface'])};
                border: 1px solid {cores['border']};
                border-radius: 14px;
            }}
            #activeEmptyTitle {{
                background: transparent;
                color: {cores['text']};
                font-size: 17px;
                font-weight: 700;
            }}
            #activeMuted {{
                background: transparent;
                color: {cores['muted']};
                font-size: 12px;
            }}
        """)
        for cartao in self.cartoes:
            cartao.atualizar_tema(cores)
        if getattr(self, "icone_vazio", None) is not None:
            try:
                self.icone_vazio.atualizar_tema(cores)
            except RuntimeError:
                self.icone_vazio = None
