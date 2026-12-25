"""Barra de abas de sessões no topo da área de conteúdo.

Inspirada na organização do AnyDesk (logo/home + nova sessão + uma
aba por conexão), a pedido do Rodrigo — inspiração, não cópia: a
identidade é a do Maxcast Assist (azul-marinho/laranja).

Estrutura: [MAXCAST (home)] [+ Nova conexão] [aba por conexão ativa]
e, à direita, o status discreto do monitoramento. Clicar numa aba
seleciona aquela sessão sem desconectar as outras. Não há botão de
fechar na aba: encerrar a sessão remota não está sob controle do
Maxcast nesta etapa, então a aba some sozinha quando a sessão
termina.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.ui.atividade import IconeSistema, detectar_sistema


def _truncar(nome, limite=18):
    nome = str(nome or "").strip() or "Cliente sem nome"
    if len(nome) <= limite:
        return nome
    return nome[: limite - 1].rstrip() + "…"


class AbaSessao(QFrame):
    """Aba de uma conexão ativa, clicável para navegar até ela."""

    clicada = Signal(object)  # connection_id

    def __init__(self, connection_id, nome, plataforma, cores,
                 parent=None):
        super().__init__(parent)
        self.connection_id = connection_id
        self.nome = str(nome or "").strip() or "Cliente sem nome"
        self.cores = cores
        self.selecionada = False
        self.aguardando = False
        self.setObjectName("sessionTab")
        self.setFixedHeight(38)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(f"Navegar para a conexão com {self.nome}")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 12, 4)
        layout.setSpacing(7)

        self.icone = IconeSistema(
            detectar_sistema(plataforma), cores, tamanho=24
        )
        layout.addWidget(self.icone, 0, Qt.AlignmentFlag.AlignVCenter)

        self.nome_label = QLabel(_truncar(self.nome))
        self.nome_label.setObjectName("sessionTabName")
        layout.addWidget(self.nome_label)

        self.ponto_label = QLabel("●")
        self.ponto_label.setObjectName("sessionTabDot")
        layout.addWidget(self.ponto_label)

        self.atualizar_tema(cores)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicada.emit(self.connection_id)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (
            Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space
        ):
            self.clicada.emit(self.connection_id)
            event.accept()
            return
        super().keyPressEvent(event)

    def atualizar_dados(self, nome="", plataforma="",
                        aguardando=False):
        if str(nome or "").strip():
            self.nome = str(nome).strip()
            self.nome_label.setText(_truncar(self.nome))
            self.setToolTip(
                f"Navegar para a conexão com {self.nome}"
            )
        self.aguardando = bool(aguardando)
        self.atualizar_tema(self.cores)

    def definir_selecionada(self, selecionada):
        self.selecionada = bool(selecionada)
        self.atualizar_tema(self.cores)

    def atualizar_tema(self, cores):
        self.cores = cores
        verde = (
            cores.get("orange", "#F28C28")
            if getattr(self, "aguardando", False)
            else cores.get("green", "#22C55E")
        )
        if self.selecionada:
            fundo = cores.get("surface_alt", cores["surface"])
            borda = cores["orange"]
            cor_nome = cores["text"]
        else:
            fundo = "transparent"
            borda = cores["border"]
            cor_nome = cores["muted"]
        self.setStyleSheet(f"""
            #sessionTab {{
                background-color: {fundo};
                border: 1px solid {borda};
                border-bottom: 3px solid {cores['orange'] if self.selecionada else borda};
                border-radius: 8px;
            }}
            #sessionTab:hover {{
                background-color: {cores.get('surface_alt', cores['surface'])};
            }}
            #sessionTab:focus {{
                border-color: {cores['orange']};
            }}
            #sessionTabName {{
                background: transparent;
                color: {cor_nome};
                font-size: 12px;
                font-weight: 700;
            }}
            #sessionTabDot {{
                background: transparent;
                color: {verde};
                font-size: 9px;
            }}
        """)
        self.icone.atualizar_tema(cores)


class BarraSessoes(QFrame):
    """Home + nova conexão + abas das conexões ativas + status."""

    home_solicitada = Signal()
    nova_conexao_solicitada = Signal()
    sessao_selecionada = Signal(object)  # connection_id

    def __init__(self, cores, parent=None):
        super().__init__(parent)
        self.cores = cores
        self.abas = {}  # connection_id -> AbaSessao
        self.selecionada_id = None
        self.setObjectName("sessionBar")
        self.setFixedHeight(54)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 7, 14, 7)
        layout.setSpacing(8)

        self.botao_home = QPushButton("MAXCAST")
        self.botao_home.setObjectName("sessionHome")
        self.botao_home.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_home.setToolTip("Voltar ao Dashboard")
        self.botao_home.clicked.connect(self.home_solicitada.emit)
        layout.addWidget(self.botao_home)

        self.botao_nova_conexao = QPushButton("+ Nova conexão")
        self.botao_nova_conexao.setObjectName("sessionNew")
        self.botao_nova_conexao.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_nova_conexao.setToolTip(
            "Iniciar uma nova conexão remota"
        )
        self.botao_nova_conexao.clicked.connect(
            self.nova_conexao_solicitada.emit
        )
        layout.addWidget(self.botao_nova_conexao)

        # Abas com rolagem horizontal: muitas sessões não quebram
        # o layout nem empurram o status para fora.
        self.scroll_abas = QScrollArea()
        self.scroll_abas.setObjectName("sessionTabsScroll")
        self.scroll_abas.setWidgetResizable(True)
        self.scroll_abas.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_abas.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll_abas.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        conteudo = QWidget()
        conteudo.setObjectName("sessionTabsContent")
        self.abas_layout = QHBoxLayout(conteudo)
        self.abas_layout.setContentsMargins(0, 0, 0, 0)
        self.abas_layout.setSpacing(8)
        self.abas_layout.addStretch()
        self.scroll_abas.setWidget(conteudo)
        layout.addWidget(self.scroll_abas, 1)

        self.status_label = QLabel("Nenhuma sessão ativa")
        self.status_label.setObjectName("sessionBarStatus")
        layout.addWidget(self.status_label)

        self.atualizar_tema(cores)

    # -- abas --------------------------------------------------------
    def adicionar_aba(self, connection_id, nome="", plataforma=""):
        if connection_id in self.abas:
            return self.abas[connection_id]
        aba = AbaSessao(connection_id, nome, plataforma, self.cores)
        aba.clicada.connect(self._ao_clicar_aba)
        self.abas[connection_id] = aba
        # Antes do stretch final.
        self.abas_layout.insertWidget(self.abas_layout.count() - 1, aba)
        return aba

    def atualizar_aba(self, connection_id, nome="",
                      plataforma="", aguardando=False):
        aba = self.abas.get(connection_id)
        if aba is not None:
            aba.atualizar_dados(nome, plataforma, aguardando)
        return aba

    def remover_aba(self, connection_id):
        aba = self.abas.pop(connection_id, None)
        if aba is None:
            return None
        self.abas_layout.removeWidget(aba)
        aba.setParent(None)
        aba.deleteLater()
        if self.selecionada_id == connection_id:
            self.selecionada_id = None
            if self.abas:
                # Seleciona outra sessão restante, sem desconectar.
                proxima = next(iter(self.abas))
                self.selecionar(proxima)
                return proxima
        return self.selecionada_id

    def selecionar(self, connection_id):
        self.selecionada_id = (
            connection_id if connection_id in self.abas else None
        )
        for cid, aba in self.abas.items():
            aba.definir_selecionada(cid == self.selecionada_id)

    def _ao_clicar_aba(self, connection_id):
        self.selecionar(connection_id)
        self.sessao_selecionada.emit(connection_id)

    def quantidade(self):
        return len(self.abas)

    # -- tema --------------------------------------------------------
    def atualizar_tema(self, cores):
        self.cores = cores
        self.setStyleSheet(f"""
            #sessionBar {{
                background-color: {cores['surface']};
                border: 1px solid {cores['border']};
                border-radius: 9px;
            }}
            #sessionHome {{
                background: transparent;
                color: {cores['orange']};
                border: none;
                border-radius: 7px;
                padding: 8px 10px;
                font-size: 14px;
                font-weight: 800;
                letter-spacing: 1px;
            }}
            #sessionHome:hover {{
                background-color: {cores.get('surface_alt', cores['surface'])};
            }}
            #sessionNew {{
                background: transparent;
                color: {cores['muted']};
                border: 1px dashed {cores['border']};
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 12px;
                font-weight: 700;
            }}
            #sessionNew:hover {{
                background-color: {cores.get('surface_alt', cores['surface'])};
                color: {cores['text']};
                border-color: {cores['orange']};
            }}
            #sessionTabsScroll, #sessionTabsContent {{
                background: transparent;
                border: none;
            }}
            #sessionBarStatus {{
                background: transparent;
                color: {cores['muted']};
                font-size: 12px;
            }}
            QScrollBar:horizontal {{
                background: transparent;
                height: 5px;
                margin: 0;
            }}
            QScrollBar::handle:horizontal {{
                background-color: {cores['border']};
                border-radius: 2px;
                min-width: 30px;
            }}
            QScrollBar::add-line:horizontal,
            QScrollBar::sub-line:horizontal {{
                width: 0;
            }}
        """)
        for aba in self.abas.values():
            aba.atualizar_tema(cores)
