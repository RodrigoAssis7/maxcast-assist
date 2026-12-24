import os
import re
import sys
from app.client.autostart import definir_iniciar_com_sistema
from app.client.ipc import ServidorIPC
from app.client.rustdesk import RustDesk
from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import Configuracoes
from app.ui.atividade import SecaoAtividadeRecente
from app.ui.atendimentos import PaginaAtendimentos
from app.ui.barra_sessoes import BarraSessoes
from app.ui.configuracoes import PaginaConfiguracoes
from app.ui.consulta_id import ConsultaIDThread  # noqa: F401  (reexportado)
from app.ui.historico import PaginaHistorico
from app.ui.icones_modulo import IconeModulo
from app.ui.sobre import PaginaSobre
from app.versao import VERSAO

from pathlib import Path
from PySide6.QtCore import Qt, Signal, QLockFile, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QScrollArea,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)


THEMES = {
    "dark": {
        "window": "#101827",
        "sidebar": "#111D30",
        "surface": "#19263A",
        "surface_alt": "#202F46",
        "border": "#2B3B52",
        "text": "#F1F5F9",
        "muted": "#94A3B8",
        "blue": "#2878D0",
        "orange": "#F28C28",
        "green": "#22C55E",
        "input": "#101827",
        "activity_card": "#141F33",
        "icon_bg": "#22314A",
        "icon_border": "#2B3B52",
        "toggle_off": "#2B3B52",
    },
    "light": {
        # Módulos acinzentados sobre fundo quase branco, para cada
        # módulo se distinguir (sugestão do Rodrigo); cards internos
        # brancos (activity_card) e campos brancos (input).
        "window": "#F4F7FB",
        "sidebar": "#EDF1F6",
        "surface": "#E8EDF3",
        "surface_alt": "#DCE5EF",
        "border": "#C3D0DE",
        "text": "#172338",
        "muted": "#5B6B80",
        "blue": "#1769AA",
        "orange": "#E87920",
        "green": "#16A34A",
        "input": "#FFFFFF",
        "activity_card": "#FFFFFF",
        "icon_bg": "#FDEBD7",
        "icon_border": "#F5D9B8",
        "toggle_off": "#AFC3D8",
    },
}


class MainWindow(QMainWindow):
    evento_ipc_recebido = Signal(object)

    def __init__(self, banco_atendimentos=None, configuracoes=None):
        super().__init__()

        self.banco_atendimentos = (
            banco_atendimentos
            if banco_atendimentos is not None
            else BancoAtendimentos()
        )
        # Configurações ao lado do banco: em produção é a pasta de
        # dados do app; em testes, a pasta temporária do banco.
        if configuracoes is None:
            pasta = Path(self.banco_atendimentos.caminho).parent
            configuracoes = Configuracoes(pasta / "configuracoes.json")
        elif not isinstance(configuracoes, Configuracoes):
            configuracoes = Configuracoes(configuracoes)
        self.config = configuracoes
        RustDesk.definir_executavel(self.config.rustdesk_bin)
        # Retenção do histórico aplicada na abertura (nunca apaga
        # sessões ativas).
        try:
            self.banco_atendimentos.apagar_antigos(
                self.config.retencao_historico
            )
        except (OSError, ValueError):
            pass

        self.preferencia_tema = self.config.tema
        self.current_theme = self._resolver_tema(self.preferencia_tema)
        self.icone_bandeja = None
        self._saindo = False
        self._avisou_bandeja = False
        self.navigation_buttons = []
        self.sessoes_ativas = {}
        self.servidor_ipc = None
        self.consulta_id_thread = None
        self.id_local_consultado = False
        self.id_local_valor = ""
        self.erro_ipc = ""
        self._socket_env_anterior = os.environ.get(
            'MAXCAST_ASSIST_SOCKET'
        )

        self.setWindowTitle("Maxcast Assist")
        self.setMinimumSize(1050, 680)
        self.resize(1380, 850)

        self.build_interface()
        self._configurar_bandeja()
        self.evento_ipc_recebido.connect(self.processar_evento_ipc)
        self.iniciar_servidor_ipc()
        self.apply_theme()
        self.show_page(0)
        self.atualizar_dados_interface()

        self.timer_duracao = QTimer(self)
        self.timer_duracao.setInterval(1000)
        self.timer_duracao.timeout.connect(
            self.atualizar_duracoes_ativas
        )
        self.timer_duracao.start()

    def iniciar_servidor_ipc(self):
        try:
            servidor = ServidorIPC(
                callback=self.evento_ipc_recebido.emit
            )
            servidor.iniciar()
            self.servidor_ipc = servidor
            self.erro_ipc = ""
            os.environ["MAXCAST_ASSIST_SOCKET"] = servidor.caminho
        except (OSError, RuntimeError) as erro:
            self.servidor_ipc = None
            # Detalhe técnico fica só para diagnóstico/copiar
            # informações; nada de aviso repetido na barra de abas.
            self.erro_ipc = str(erro)
        # A barra de abas mostra só a contagem de sessões; o estado
        # do monitoramento aparece no Dashboard, no banner da
        # Conexão e no diagnóstico do Sobre/Configurações.
        self.atualizar_status_sessoes()
        self.atualizar_banner_monitoramento()

    def processar_evento_ipc(self, evento):
        if evento.event == "authorization_pending":
            mensagem = "Aguardando autorização do dispositivo..."
            if hasattr(self, "connection_feedback"):
                self.connection_feedback.setText(mensagem)
            if hasattr(self, "dashboard_feedback"):
                self.dashboard_feedback.setText(mensagem)
            return

        if evento.event == "connected":
            self.banco_atendimentos.iniciar_atendimento(
                evento.connection_id,
                evento.peer_id,
                evento.peer_name,
                evento.peer_platform,
                tecnico=self.config.tecnico,
            )
            self._notificar_conexao(evento)
            self.adicionar_sessao(
                evento.connection_id,
                evento.peer_name,
                evento.peer_platform,
            )

            if hasattr(self, "connection_feedback"):
                self.connection_feedback.setText(
                    "Conexão estabelecida. Atendimento em andamento."
                )

            self.atualizar_dados_interface()

        elif evento.event == "disconnected":
            self.banco_atendimentos.finalizar_atendimento(
                evento.connection_id
            )
            self.remover_sessao(evento.connection_id)

            if hasattr(self, "connection_feedback"):
                quantidade = len(self.sessoes_ativas)

                if quantidade == 0:
                    mensagem = "Sessão encerrada."
                else:
                    mensagem = (
                        f"Sessão encerrada. {quantidade} "
                        "sessão(ões) ainda ativa(s)."
                    )

                self.connection_feedback.setText(mensagem)

            self.atualizar_dados_interface()

    def adicionar_sessao(self, connection_id, nome="", plataforma=""):
        if connection_id in self.sessoes_ativas:
            return
        self.sessoes_ativas[connection_id] = {
            "nome": nome or "",
            "plataforma": plataforma or "",
        }
        self.barra_sessoes.adicionar_aba(
            connection_id, nome, plataforma
        )
        self.selecionar_sessao(connection_id)
        self.atualizar_status_sessoes()

    def remover_sessao(self, connection_id):
        if self.sessoes_ativas.pop(connection_id, None) is None:
            return
        # A aba some; se era a selecionada, a barra seleciona outra
        # sessão restante (sem desconectar nenhuma).
        selecionada = self.barra_sessoes.remover_aba(connection_id)
        if hasattr(self, "atendimentos_page"):
            self.atendimentos_page.selecionar_sessao(selecionada)
        self.atualizar_status_sessoes()

    def atualizar_status_sessoes(self):
        quantidade = len(self.sessoes_ativas)
        if quantidade == 0:
            self.session_status.setText("Nenhuma sessão ativa")
        elif quantidade == 1:
            self.session_status.setText("1 sessão ativa")
        else:
            self.session_status.setText(
                f"{quantidade} sessões ativas"
            )

    def closeEvent(self, event):
        if (
            not self._saindo
            and self.config.minimizar_para_bandeja
            and self.icone_bandeja is not None
            and self.icone_bandeja.isVisible()
        ):
            event.ignore()
            self.hide()
            if not self._avisou_bandeja:
                self._avisou_bandeja = True
                self.icone_bandeja.showMessage(
                    "Maxcast Assist",
                    "Continuo rodando na bandeja, com as sessões ativas.",
                )
            return

        if self.servidor_ipc is not None:
            self.servidor_ipc.encerrar()
            self.servidor_ipc = None

        if self._socket_env_anterior is None:
            os.environ.pop("MAXCAST_ASSIST_SOCKET", None)
        else:
            os.environ["MAXCAST_ASSIST_SOCKET"] = (
                self._socket_env_anterior
            )

        super().closeEvent(event)

    def build_interface(self):
        root = QWidget()
        self.setCentralWidget(root)

        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.sidebar = self.build_sidebar()
        root_layout.addWidget(self.sidebar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(28, 22, 28, 24)
        content_layout.setSpacing(18)

        header = self.build_header()
        content_layout.addWidget(header)

        # Barra de abas de sessões: home + nova conexão + uma aba
        # por conexão ativa, visível em todas as telas principais.
        self.barra_sessoes = BarraSessoes(THEMES[self.current_theme])
        self.barra_sessoes.home_solicitada.connect(
            lambda: self.show_page(0)
        )
        self.barra_sessoes.nova_conexao_solicitada.connect(
            lambda: self.show_page(1)
        )
        self.barra_sessoes.sessao_selecionada.connect(
            self.selecionar_sessao
        )
        self.session_status = self.barra_sessoes.status_label
        content_layout.addWidget(self.barra_sessoes)

        self.pages = QStackedWidget()
        self.pages.addWidget(self.build_dashboard())

        self.pages.addWidget(self.build_connections_page())
        self.pages.addWidget(self.build_atendimentos_page())
        self.pages.addWidget(self.build_historico_page())
        self.pages.addWidget(self.build_configuracoes_page())
        self.pages.addWidget(self.build_sobre_page())

        content_layout.addWidget(self.pages, 1)
        root_layout.addWidget(content, 1)

    def build_sidebar(self):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(238)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 24, 18, 20)
        layout.setSpacing(8)

        # Texto montado em apply_theme: "CAST" acompanha a cor do
        # texto para não sumir no tema claro (branco sobre branco).
        self.brand_label = QLabel()
        self.brand_label.setObjectName("brand")
        layout.addWidget(self.brand_label)

        subtitle = QLabel("ASSIST")
        subtitle.setObjectName("brandSubtitle")
        layout.addWidget(subtitle)

        layout.addSpacing(34)

        nav_items = [
            ("Dashboard", 0, "▦"),
            ("Conexão Remota", 1, "⌁"),
            ("Atendimentos", 2, "▤"),
            ("Histórico", 3, "◷"),
        ]

        for label, index, symbol in nav_items:
            self.add_navigation_button(layout, label, index, symbol)

        layout.addSpacing(20)

        settings_label = QLabel("PREFERÊNCIAS")
        settings_label.setObjectName("sectionEyebrow")
        layout.addWidget(settings_label)

        self.add_navigation_button(layout, "Configurações", 4, "⚙")
        self.add_navigation_button(layout, "Sobre", 5, "ⓘ")

        layout.addStretch()

        version = QLabel("MAXCAST ASSIST  •  PROTÓTIPO")
        version.setObjectName("sidebarFooter")
        layout.addWidget(version)

        return sidebar

    def add_navigation_button(self, layout, label, index, symbol):
        button = QPushButton(f"  {symbol}     {label}")
        button.setObjectName("navButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setCheckable(True)
        button.clicked.connect(lambda checked=False, i=index: self.show_page(i))

        layout.addWidget(button)
        self.navigation_buttons.append(button)

    def build_header(self):
        header = QWidget()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(0, 0, 0, 0)

        title_area = QVBoxLayout()
        title_area.setSpacing(3)

        self.page_title = QLabel("Dashboard")
        self.page_title.setObjectName("pageTitle")

        description = QLabel("Central de operações e suporte remoto")
        description.setObjectName("mutedText")
        self.page_description = description

        title_area.addWidget(self.page_title)
        title_area.addWidget(description)

        layout.addLayout(title_area)
        layout.addStretch()

        self.theme_button = QPushButton("☀  Tema claro")
        self.theme_button.setObjectName("secondaryButton")
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.clicked.connect(self.toggle_theme)

        layout.addWidget(self.theme_button)
        return header

    def build_dashboard(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 4, 0)
        layout.setSpacing(18)

        welcome = QFrame()
        welcome.setObjectName("welcomePanel")
        welcome_layout = QHBoxLayout(welcome)
        welcome_layout.setContentsMargins(24, 20, 24, 20)
        welcome_layout.setSpacing(16)

        self.icone_boas_vindas = IconeModulo(
            "radio", THEMES[self.current_theme]
        )
        welcome_layout.addWidget(
            self.icone_boas_vindas, 0, Qt.AlignmentFlag.AlignVCenter
        )

        welcome_textos = QVBoxLayout()
        welcome_textos.setSpacing(4)
        self.welcome_title = QLabel("Bem-vindo ao Maxcast Assist")
        self.welcome_title.setObjectName("welcomeTitle")
        welcome_text = QLabel(
            "Gerencie conexões remotas e acompanhe seus atendimentos "
            "em um único lugar."
        )
        welcome_text.setObjectName("mutedText")
        welcome_text.setWordWrap(True)
        welcome_textos.addWidget(self.welcome_title)
        welcome_textos.addWidget(welcome_text)
        welcome_layout.addLayout(welcome_textos, 1)
        layout.addWidget(welcome)
        self.atualizar_boas_vindas()

        self.metric_labels = {}
        metrics = QHBoxLayout()
        metrics.setSpacing(14)

        metrics.addWidget(self.create_metric(
            "SESSÕES ATIVAS", "0", "Nenhuma conexão", "monitores"
        ))
        metrics.addWidget(self.create_metric(
            "ATENDIMENTOS HOJE", "0", "Iniciados hoje", "calendario"
        ))
        metrics.addWidget(self.create_metric(
            "STATUS DO SERVIÇO", "Ativo", "Monitoramento local",
            "pulso", pill="Ativo",
        ))

        layout.addLayout(metrics)

        acesso_linha = QHBoxLayout()
        acesso_linha.setSpacing(7)
        self.icone_acesso_rapido = IconeModulo(
            "raio", THEMES[self.current_theme],
            tamanho=16, quadradinho=False,
        )
        acesso_linha.addWidget(self.icone_acesso_rapido)
        section_title = QLabel("ACESSO RÁPIDO")
        section_title.setObjectName("sectionEyebrow")
        acesso_linha.addWidget(section_title)
        acesso_linha.addStretch()
        layout.addLayout(acesso_linha)

        # Acesso rápido aprovado: conectar pelo código sem sair do
        # Dashboard, com botão laranja pequeno e atalho para a tela
        # de conexão completa.
        quick_card = QFrame()
        quick_card.setObjectName("panel")
        quick_coluna = QVBoxLayout(quick_card)
        quick_coluna.setContentsMargins(20, 16, 20, 14)
        quick_coluna.setSpacing(8)

        quick_layout = QHBoxLayout()
        quick_layout.setSpacing(16)
        # Grupo centrado no card, como na prévia, mesmo maximizado.
        quick_layout.addStretch()
        self.icone_nova_conexao = IconeModulo(
            "conexao", THEMES[self.current_theme]
        )
        quick_layout.addWidget(
            self.icone_nova_conexao, 0, Qt.AlignmentFlag.AlignVCenter
        )

        # Largura fixa dos textos para o campo e os botões ficarem
        # alinhados como na prévia aprovada, mesmo maximizado.
        quick_textos_widget = QWidget()
        quick_textos_widget.setFixedWidth(180)
        quick_textos_widget.setStyleSheet(
            "background: transparent;"
        )
        quick_text = QVBoxLayout(quick_textos_widget)
        quick_text.setContentsMargins(0, 0, 0, 0)
        quick_text.setSpacing(3)
        quick_title = QLabel("Conectar a um cliente")
        quick_title.setObjectName("cardTitle")
        quick_description = QLabel("Sem sair do Dashboard.")
        quick_description.setObjectName("mutedText")
        quick_text.addWidget(quick_title)
        quick_text.addWidget(quick_description)
        quick_layout.addWidget(
            quick_textos_widget, 0, Qt.AlignmentFlag.AlignVCenter
        )

        self.dashboard_codigo_input = QLineEdit()
        self.dashboard_codigo_input.setPlaceholderText(
            "Digite o código do cliente"
        )
        self.dashboard_codigo_input.setMaxLength(17)
        self.dashboard_codigo_input.setClearButtonEnabled(True)
        self.dashboard_codigo_input.setFixedHeight(42)
        # Sem teto, maximizado o campo estica até a borda e empurra
        # o Conectar para o canto, longe da prévia aprovada.
        self.dashboard_codigo_input.setMinimumWidth(240)
        self.dashboard_codigo_input.setMaximumWidth(620)
        self.dashboard_codigo_input.returnPressed.connect(
            self.conectar_pelo_dashboard
        )
        self.dashboard_codigo_input.textChanged.connect(
            lambda _texto: self._validar_campo_codigo(
                self.dashboard_codigo_input,
                self.dashboard_feedback,
                padrao="Enter também inicia. O cliente ainda "
                       "precisa autorizar.",
            )
        )
        quick_layout.addWidget(self.dashboard_codigo_input, 1)

        self.dashboard_conectar_button = QPushButton("Conectar")
        self.dashboard_conectar_button.setObjectName(
            "primaryButtonSmall"
        )
        self.dashboard_conectar_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.dashboard_conectar_button.setFixedHeight(42)
        self.dashboard_conectar_button.clicked.connect(
            self.conectar_pelo_dashboard
        )
        quick_layout.addWidget(
            self.dashboard_conectar_button, 0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        quick_layout.addStretch()
        quick_coluna.addLayout(quick_layout)

        quick_rodape = QHBoxLayout()
        quick_rodape.setSpacing(12)
        quick_rodape.addStretch()
        # Alinha o feedback com o campo: ícone + textos + respiros.
        quick_rodape.addSpacing(256)
        self.dashboard_feedback = QLabel(
            "Enter também inicia. O cliente ainda precisa autorizar."
        )
        self.dashboard_feedback.setObjectName("mutedText")
        self.dashboard_feedback.setWordWrap(True)
        self.dashboard_feedback.setMaximumWidth(620)
        quick_rodape.addWidget(self.dashboard_feedback, 1)

        self.dashboard_abrir_conexao_button = QPushButton(
            "Abrir tela de conexão"
        )
        self.dashboard_abrir_conexao_button.setObjectName(
            "primaryButtonSmall"
        )
        self.dashboard_abrir_conexao_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.dashboard_abrir_conexao_button.setFixedHeight(36)
        self.dashboard_abrir_conexao_button.clicked.connect(
            lambda: self.show_page(1)
        )
        quick_rodape.addWidget(
            self.dashboard_abrir_conexao_button, 0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        quick_rodape.addStretch()
        quick_coluna.addLayout(quick_rodape)

        layout.addWidget(quick_card)

        activity_panel = QFrame()
        activity_panel.setObjectName("panel")
        activity_layout = QVBoxLayout(activity_panel)
        activity_layout.setContentsMargins(20, 18, 20, 20)
        activity_layout.setSpacing(0)

        self.activity_section = SecaoAtividadeRecente(
            THEMES[self.current_theme]
        )
        self.activity_section.historico_solicitado.connect(
            lambda: self.show_page(3)
        )
        activity_layout.addWidget(self.activity_section)
        layout.addWidget(activity_panel)
        layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        scroll.setWidget(page)
        return scroll

    def create_metric(self, title, value, description, icone=None,
                      pill=None):
        card = QFrame()
        card.setObjectName("panel")
        card.setMinimumHeight(116)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.setSpacing(8)

        topo = QHBoxLayout()
        topo.setSpacing(14)
        icone_widget = None
        if icone:
            icone_widget = IconeModulo(
                icone, THEMES[self.current_theme]
            )
            topo.addWidget(
                icone_widget, 0, Qt.AlignmentFlag.AlignVCenter
            )

        textos = QVBoxLayout()
        textos.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("sectionEyebrow")
        value_label = QLabel(value)
        value_label.setObjectName("metricValue")
        textos.addWidget(title_label)
        textos.addWidget(value_label)
        topo.addLayout(textos)
        topo.addStretch()

        pill_label = None
        if pill:
            pill_label = QLabel(f"●  {pill}")
            pill_label.setObjectName("metricPill")
            topo.addWidget(
                pill_label, 0, Qt.AlignmentFlag.AlignTop
            )
        layout.addLayout(topo)

        description_label = QLabel(description)
        description_label.setObjectName("mutedText")
        layout.addWidget(description_label)

        self.metric_labels[title] = {
            "value": value_label,
            "description": description_label,
            "pill": pill_label,
            "icone": icone_widget,
        }

        return card

    def atualizar_boas_vindas(self):
        """Saudação com o nome do técnico salvo nas Configurações."""
        if not hasattr(self, "welcome_title"):
            return
        nome = (getattr(self.config, "tecnico", "") or "").strip()
        if nome:
            self.welcome_title.setText(f"Bem-vindo, {nome}")
        else:
            self.welcome_title.setText("Bem-vindo ao Maxcast Assist")

    def build_atendimentos_page(self):
        self.atendimentos_page = PaginaAtendimentos(
            THEMES[self.current_theme]
        )
        self.atendimentos_page.sessao_selecionada.connect(
            self.selecionar_sessao
        )
        return self.atendimentos_page

    def selecionar_sessao(self, connection_id):
        """Navega para a sessão clicada, sem desconectar as outras.

        Sincroniza a aba na barra de sessões e o card em
        Atendimentos. PONTO DE EXTENSÃO: trazer a janela remota do
        RustDesk daquela sessão para frente ainda não é possível —
        não há comando IPC no RustDesk modificado nem controle de
        janela do SO no código. Quando existir, ligue-o aqui.
        """
        if hasattr(self, "barra_sessoes"):
            self.barra_sessoes.selecionar(connection_id)
        if hasattr(self, "atendimentos_page"):
            self.atendimentos_page.selecionar_sessao(connection_id)

    def build_historico_page(self):
        self.historico_page = PaginaHistorico(
            THEMES[self.current_theme]
        )
        return self.historico_page

    def atualizar_dados_interface(self):
        ativos = self.banco_atendimentos.listar_em_andamento()
        historico = self.banco_atendimentos.listar_atendimentos()

        total_ativos = len(ativos)
        hoje = self.banco_atendimentos.contar_atendimentos_hoje()

        self.metric_labels["SESSÕES ATIVAS"]["value"].setText(
            str(total_ativos)
        )
        self.metric_labels["SESSÕES ATIVAS"]["description"].setText(
            "Nenhuma conexão" if total_ativos == 0
            else f"{total_ativos} conexão(ões) em andamento"
        )

        self.metric_labels["ATENDIMENTOS HOJE"]["value"].setText(
            str(hoje)
        )
        self.metric_labels["ATENDIMENTOS HOJE"]["description"].setText(
            "Iniciados na data de hoje"
        )

        self.atendimentos_page.atualizar(
            ativos, cores=THEMES[self.current_theme]
        )

        self.historico_page.atualizar(
            historico, cores=THEMES[self.current_theme]
        )

        self.activity_section.atualizar(
            historico, cores=THEMES[self.current_theme]
        )

        ativo = bool(
            self.servidor_ipc is not None and self.servidor_ipc.ativo
        )
        self.metric_labels["STATUS DO SERVIÇO"]["value"].setText(
            "Ativo" if ativo else "Inativo"
        )
        self.metric_labels["STATUS DO SERVIÇO"]["description"].setText(
            "Monitoramento local" if ativo
            else "Comunicação com o RustDesk indisponível"
        )
        pill = self.metric_labels["STATUS DO SERVIÇO"].get("pill")
        if pill is not None:
            pill.setText("●  Ativo" if ativo else "●  Inativo")
            cor = THEMES[self.current_theme]["green"] if ativo \
                else THEMES[self.current_theme]["muted"]
            pill.setStyleSheet(
                "background-color: rgba(34, 197, 94, 0.16);"
                f" color: {cor}; border-radius: 10px;"
                " padding: 4px 11px; font-size: 11px;"
                " font-weight: 700;"
            )
        self.atualizar_boas_vindas()
        self.atualizar_banner_monitoramento()
        if hasattr(self, "configuracoes_page"):
            self.configuracoes_page.atualizar_status_servico()
        if hasattr(self, "sobre_page"):
            self.sobre_page.atualizar_diagnostico()

        self.atualizar_duracoes_ativas()

    def atualizar_duracoes_ativas(self):
        # Tick de 1s: cronômetros dos cards de Atendimentos.
        if hasattr(self, "atendimentos_page"):
            self.atendimentos_page.atualizar_cronometros()

    def _banner_monitoramento(self):
        banner = QFrame()
        banner.setObjectName("monitoramentoBanner")
        linha = QHBoxLayout(banner)
        linha.setContentsMargins(18, 13, 18, 13)
        linha.setSpacing(14)
        self.icone_monitoramento = IconeModulo(
            "pulso", THEMES[self.current_theme]
        )
        linha.addWidget(
            self.icone_monitoramento, 0, Qt.AlignmentFlag.AlignVCenter
        )
        textos = QVBoxLayout()
        textos.setSpacing(2)
        self.monitoramento_titulo = QLabel(
            "Monitoramento de sessões ativo"
        )
        self.monitoramento_titulo.setObjectName("cardTitle")
        self.monitoramento_descricao = QLabel(
            "O Maxcast registra início, fim e duração quando o "
            "cliente conecta."
        )
        self.monitoramento_descricao.setObjectName("mutedText")
        self.monitoramento_descricao.setWordWrap(True)
        textos.addWidget(self.monitoramento_titulo)
        textos.addWidget(self.monitoramento_descricao)
        linha.addLayout(textos, 1)

        alerta = QFrame()
        alerta.setObjectName("monitoramentoAlerta")
        alerta_layout = QVBoxLayout(alerta)
        alerta_layout.setContentsMargins(14, 8, 14, 8)
        alerta_layout.setSpacing(2)
        self.monitoramento_alerta_titulo = QLabel(
            "⚠  Se ficar indisponível"
        )
        self.monitoramento_alerta_titulo.setObjectName(
            "monitoramentoAlertaTitulo"
        )
        self.monitoramento_alerta_texto = QLabel(
            "Feche outra instância e reabra o app."
        )
        self.monitoramento_alerta_texto.setObjectName("mutedText")
        alerta_layout.addWidget(self.monitoramento_alerta_titulo)
        alerta_layout.addWidget(self.monitoramento_alerta_texto)
        linha.addWidget(alerta)
        self.monitoramento_banner = banner
        return banner

    def atualizar_banner_monitoramento(self):
        """Banner da Conexão refletindo o estado real do IPC."""
        if not hasattr(self, "monitoramento_banner"):
            return
        ativo = bool(
            self.servidor_ipc is not None and self.servidor_ipc.ativo
        )
        c = THEMES[self.current_theme]
        if ativo:
            self.monitoramento_titulo.setText(
                "Monitoramento de sessões ativo"
            )
            self.monitoramento_descricao.setText(
                "O Maxcast registra início, fim e duração quando "
                "o cliente conecta."
            )
            self.monitoramento_alerta_titulo.setText(
                "⚠  Se ficar indisponível"
            )
            fundo = "rgba(34, 197, 94, 0.10)"
            borda = c["green"]
        else:
            self.monitoramento_titulo.setText(
                "Monitoramento de sessões indisponível"
            )
            # Linguagem simples aqui; o detalhe técnico fica no
            # diagnóstico do Sobre (copiar informações de suporte).
            self.monitoramento_descricao.setText(
                "Os atendimentos podem não ser registrados. "
                "Feche outra cópia do Maxcast Assist, se houver, "
                "e reabra o aplicativo."
            )
            self.monitoramento_alerta_titulo.setText(
                "⚠  O que fazer"
            )
            fundo = "rgba(242, 140, 40, 0.10)"
            borda = c["orange"]
        self.monitoramento_alerta_texto.setText(
            "Feche outra instância e reabra o app."
        )
        self.monitoramento_banner.setStyleSheet(
            "#monitoramentoBanner {"
            f" background-color: {fundo};"
            f" border: 1px solid {borda}; border-radius: 10px; }}"
            "#monitoramentoAlerta {"
            f" background-color: {c['surface']};"
            f" border: 1px solid {c['orange']};"
            " border-radius: 8px; }"
            "#monitoramentoAlertaTitulo {"
            " background: transparent;"
            f" color: {c['orange']}; font-weight: 700; }}"
        )
        self.monitoramento_banner.setProperty(
            "monitoramento_ativo", ativo
        )

    def build_connections_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 4, 0)
        layout.setSpacing(16)

        layout.addWidget(self._banner_monitoramento())

        colunas = QHBoxLayout()
        colunas.setSpacing(16)

        # -- Este dispositivo -------------------------------------
        local_panel = QFrame()
        local_panel.setObjectName("panel")
        local_layout = QVBoxLayout(local_panel)
        local_layout.setContentsMargins(22, 18, 22, 18)
        local_layout.setSpacing(10)

        local_cabecalho = QHBoxLayout()
        local_cabecalho.setSpacing(14)
        self.icone_este_dispositivo = IconeModulo(
            "dispositivo", THEMES[self.current_theme]
        )
        local_cabecalho.addWidget(self.icone_este_dispositivo)
        local_textos = QVBoxLayout()
        local_textos.setSpacing(2)
        local_title = QLabel("Este dispositivo")
        local_title.setObjectName("cardTitle")
        local_sub = QLabel(
            "Código deste computador para receber suporte."
        )
        local_sub.setObjectName("mutedText")
        local_sub.setWordWrap(True)
        local_textos.addWidget(local_title)
        local_textos.addWidget(local_sub)
        local_cabecalho.addLayout(local_textos, 1)
        local_layout.addLayout(local_cabecalho)

        self.local_id_label = QLabel("Aguardando consulta...")
        self.local_id_label.setObjectName("cardTitle")
        self.local_id_label.setStyleSheet(
            "font-size: 34px; font-weight: 800; letter-spacing: 2px;"
        )
        local_layout.addWidget(self.local_id_label)

        self.local_status_label = QLabel("ID ainda não consultado")
        self.local_status_label.setObjectName("mutedText")
        self.local_status_label.setWordWrap(True)
        local_layout.addWidget(self.local_status_label)

        local_buttons = QHBoxLayout()
        local_buttons.setSpacing(10)
        self.refresh_id_button = QPushButton("Consultar novamente")
        self.refresh_id_button.setObjectName("secondaryButton")
        self.refresh_id_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.refresh_id_button.setToolTip(
            "Relê o ID atual no RustDesk, sem trocar o código."
        )
        self.refresh_id_button.clicked.connect(self.consultar_id_local)

        self.copy_id_button = QPushButton("Copiar ID")
        self.copy_id_button.setObjectName("primaryButton")
        self.copy_id_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.copy_id_button.clicked.connect(self.copiar_id_local)

        local_buttons.addWidget(self.refresh_id_button)
        local_buttons.addWidget(self.copy_id_button)
        local_buttons.addStretch()
        local_layout.addLayout(local_buttons)

        nota_consulta = QFrame()
        nota_consulta.setObjectName("notaDiscreta")
        nota_layout = QHBoxLayout(nota_consulta)
        nota_layout.setContentsMargins(14, 10, 14, 10)
        nota_texto = QLabel(
            "ⓘ  \u201cConsultar novamente\u201d só relê o ID atual. "
            "Ele não troca nem embaralha o código."
        )
        nota_texto.setObjectName("mutedText")
        nota_texto.setWordWrap(True)
        nota_layout.addWidget(nota_texto)
        local_layout.addWidget(nota_consulta)
        local_layout.addStretch()
        colunas.addWidget(local_panel, 1)

        # -- Conectar a um dispositivo ----------------------------
        remote_panel = QFrame()
        remote_panel.setObjectName("panel")
        remote_layout = QVBoxLayout(remote_panel)
        remote_layout.setContentsMargins(22, 18, 22, 18)
        remote_layout.setSpacing(10)

        remote_cabecalho = QHBoxLayout()
        remote_cabecalho.setSpacing(14)
        self.icone_conectar = IconeModulo(
            "conexao", THEMES[self.current_theme]
        )
        remote_cabecalho.addWidget(self.icone_conectar)
        remote_textos = QVBoxLayout()
        remote_textos.setSpacing(2)
        remote_title = QLabel("Conectar a um dispositivo")
        remote_title.setObjectName("cardTitle")
        remote_sub = QLabel("Digite o código informado pelo cliente.")
        remote_sub.setObjectName("mutedText")
        remote_sub.setWordWrap(True)
        remote_textos.addWidget(remote_title)
        remote_textos.addWidget(remote_sub)
        remote_cabecalho.addLayout(remote_textos, 1)
        remote_layout.addLayout(remote_cabecalho)

        rotulo_codigo = QLabel("Código do cliente")
        rotulo_codigo.setObjectName("campoRotulo")
        remote_layout.addWidget(rotulo_codigo)

        linha_codigo = QHBoxLayout()
        linha_codigo.setSpacing(10)
        self.remote_id_input = QLineEdit()
        self.remote_id_input.setPlaceholderText(
            "Digite o código do cliente"
        )
        self.remote_id_input.setMaxLength(17)
        self.remote_id_input.setClearButtonEnabled(True)
        self.remote_id_input.setMinimumHeight(46)
        self.remote_id_input.returnPressed.connect(
            self.solicitar_conexao
        )
        self.remote_id_input.textChanged.connect(
            lambda _texto: self._validar_campo_codigo(
                self.remote_id_input, self.connection_feedback,
                padrao="Aguardando solicitação.",
            )
        )
        linha_codigo.addWidget(self.remote_id_input, 1)

        self.paste_button = QPushButton("Colar")
        self.paste_button.setObjectName("secondaryButton")
        self.paste_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.paste_button.setMinimumHeight(46)
        self.paste_button.clicked.connect(self.colar_codigo_cliente)
        linha_codigo.addWidget(self.paste_button)
        remote_layout.addLayout(linha_codigo)

        self.connection_feedback = QLabel("Aguardando solicitação.")
        self.connection_feedback.setObjectName("mutedText")
        self.connection_feedback.setWordWrap(True)
        remote_layout.addWidget(self.connection_feedback)

        self.connect_button = QPushButton("Iniciar conexão")
        self.connect_button.setObjectName("primaryButton")
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_button.setMinimumHeight(46)
        self.connect_button.clicked.connect(self.solicitar_conexao)
        remote_layout.addWidget(self.connect_button)

        remote_nota = QLabel(
            "Depois de iniciar, aguarde o cliente autorizar. "
            "A tela remota abre na janela do RustDesk."
        )
        remote_nota.setObjectName("mutedText")
        remote_nota.setAlignment(Qt.AlignmentFlag.AlignCenter)
        remote_nota.setWordWrap(True)
        remote_layout.addWidget(remote_nota)
        remote_layout.addStretch()
        colunas.addWidget(remote_panel, 1)
        layout.addLayout(colunas)

        # -- Como conectar ----------------------------------------
        como_panel = QFrame()
        como_panel.setObjectName("panel")
        como_layout = QVBoxLayout(como_panel)
        como_layout.setContentsMargins(22, 18, 22, 20)
        como_layout.setSpacing(16)
        como_cabecalho = QHBoxLayout()
        como_cabecalho.setSpacing(14)
        self.icone_como_conectar = IconeModulo(
            "lista", THEMES[self.current_theme]
        )
        como_cabecalho.addWidget(self.icone_como_conectar)
        como_textos = QVBoxLayout()
        como_textos.setSpacing(2)
        como_titulo = QLabel("Como conectar")
        como_titulo.setObjectName("cardTitle")
        como_sub = QLabel("Fluxo rápido para atender o cliente.")
        como_sub.setObjectName("mutedText")
        como_textos.addWidget(como_titulo)
        como_textos.addWidget(como_sub)
        como_cabecalho.addLayout(como_textos, 1)
        como_layout.addLayout(como_cabecalho)

        passos = QHBoxLayout()
        passos.setSpacing(18)
        for numero, titulo, descricao in (
            ("1", "Peça o código",
             "O cliente lê o código grande na tela dele."),
            ("2", "Digite ou cole aqui",
             "Confira se o código ficou válido antes de iniciar."),
            ("3", "Aguarde a autorização",
             "O cliente aceita e a tela remota abre na janela "
             "do RustDesk."),
            ("4", "Alterne pelas abas",
             "Cada conexão ativa ganha uma aba no topo, "
             "sem desconectar."),
        ):
            passo = QVBoxLayout()
            passo.setSpacing(7)
            circulo = QLabel(numero)
            circulo.setObjectName("passoNumero")
            circulo.setFixedSize(30, 30)
            circulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            passo.addWidget(circulo)
            passo_titulo = QLabel(titulo)
            passo_titulo.setObjectName("cardTitle")
            passo.addWidget(passo_titulo)
            passo_texto = QLabel(descricao)
            passo_texto.setObjectName("mutedText")
            passo_texto.setWordWrap(True)
            passo.addWidget(passo_texto)
            passo.addStretch()
            passos.addLayout(passo, 1)
        como_layout.addLayout(passos)
        layout.addWidget(como_panel)
        layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        scroll.setWidget(page)
        self.atualizar_banner_monitoramento()
        return scroll

    def build_configuracoes_page(self):
        self.configuracoes_page = PaginaConfiguracoes(
            THEMES[self.current_theme],
            self.config,
            self.banco_atendimentos,
            servico_ativo=lambda: bool(
                self.servidor_ipc is not None and self.servidor_ipc.ativo
            ),
            pasta_dados=Path(self.banco_atendimentos.caminho).parent,
        )
        self.configuracoes_page.tema_solicitado.connect(
            self.definir_preferencia_tema
        )
        self.configuracoes_page.iniciar_sistema_solicitado.connect(
            self._aplicar_iniciar_sistema
        )
        self.configuracoes_page.historico_alterado.connect(
            self.atualizar_dados_interface
        )
        self.configuracoes_page.configuracao_alterada.connect(
            self._configuracao_alterada
        )
        return self.configuracoes_page

    def _configuracao_alterada(self):
        # Efeitos imediatos das configurações salvas na página.
        RustDesk.definir_executavel(self.config.rustdesk_bin)
        self._configurar_bandeja()
        self.atualizar_boas_vindas()
        if hasattr(self, "sobre_page"):
            self.sobre_page.atualizar_diagnostico()

    def _aplicar_iniciar_sistema(self, ativo):
        try:
            definir_iniciar_com_sistema(bool(ativo))
        except (OSError, RuntimeError) as erro:
            self.configuracoes_page.reverter_iniciar_sistema(
                self.config.iniciar_com_sistema,
                f"Não foi possível alterar o início com o sistema: {erro}",
            )
            return
        self.config.atualizar(iniciar_com_sistema=bool(ativo))

    # -- bandeja do sistema -------------------------------------------
    def _configurar_bandeja(self):
        if self.icone_bandeja is not None:
            return
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.GlobalColor.transparent)
        pintor = QPainter(pixmap)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(QColor("#F28C28"))
        pintor.drawRoundedRect(pixmap.rect(), 14, 14)
        pintor.setPen(QColor("#FFFFFF"))
        fonte = pintor.font()
        fonte.setPixelSize(36)
        fonte.setBold(True)
        pintor.setFont(fonte)
        pintor.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "M")
        pintor.end()

        self.icone_bandeja = QSystemTrayIcon(QIcon(pixmap), self)
        self.icone_bandeja.setToolTip("Maxcast Assist")
        menu = QMenu()
        abrir = QAction("Abrir Maxcast Assist", self)
        abrir.triggered.connect(self._mostrar_da_bandeja)
        sair = QAction("Sair", self)
        sair.triggered.connect(self._sair)
        menu.addAction(abrir)
        menu.addSeparator()
        menu.addAction(sair)
        self.icone_bandeja.setContextMenu(menu)
        self.icone_bandeja.activated.connect(
            lambda motivo: self._mostrar_da_bandeja()
            if motivo == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self.icone_bandeja.show()

    def _mostrar_da_bandeja(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _sair(self):
        self._saindo = True
        if self.icone_bandeja is not None:
            self.icone_bandeja.hide()
        self.close()
        QApplication.quit()

    def _notificar_conexao(self, evento):
        if not self.config.avisar_conexao:
            return
        nome = evento.peer_name or evento.peer_id or "cliente"
        if self.icone_bandeja is not None and self.icone_bandeja.isVisible():
            self.icone_bandeja.showMessage(
                "Cliente conectado",
                f"{nome} iniciou uma sessão remota.",
            )
        # Sem bandeja, o aviso discreto é o feedback da tela de
        # conexão / status de sessões, já atualizado no evento.

    def build_sobre_page(self):
        self.sobre_page = PaginaSobre(
            THEMES[self.current_theme],
            servico_ativo=lambda: bool(
                self.servidor_ipc is not None and self.servidor_ipc.ativo
            ),
            pasta_dados=Path(self.banco_atendimentos.caminho).parent,
            rustdesk_status=lambda: RustDesk.validar_executavel(
                self.config.rustdesk_bin
            ),
            servico_detalhe=lambda: self.erro_ipc,
        )
        return self.sobre_page

    def consultar_id_local(self):
        if (
            self.consulta_id_thread is not None
            and self.consulta_id_thread.isRunning()
        ):
            return

        self.local_status_label.setText("Consultando ID do RustDesk...")
        self.local_id_label.setText("...")

        self.consulta_id_thread = ConsultaIDThread(self)
        self.consulta_id_thread.sucesso.connect(self.atualizar_id_local)
        self.consulta_id_thread.falha.connect(self.falha_id_local)
        self.consulta_id_thread.start()

        self.id_local_consultado = True

    @staticmethod
    def _normalizar_codigo(texto):
        """Aceita código colado com espaços ou hífens de agrupamento."""
        return re.sub(r"[\s\-]", "", str(texto or ""))

    @staticmethod
    def _agrupar_codigo(codigo):
        return " ".join(
            codigo[i:i + 3] for i in range(0, len(codigo), 3)
        )

    def _validar_campo_codigo(self, campo, feedback, padrao):
        """Feedback visual ao digitar: verde válido, neutro digitando."""
        codigo = self._normalizar_codigo(campo.text())
        c = THEMES[self.current_theme]
        if not codigo:
            campo.setStyleSheet("")
            feedback.setText(padrao)
            feedback.setStyleSheet("")
        elif RustDesk.validar_id(codigo):
            campo.setStyleSheet(
                f"border: 1px solid {c['green']};"
            )
            feedback.setText("●  Código válido — pronto para conectar.")
            feedback.setStyleSheet(
                f"color: {c['green']}; background: transparent;"
            )
        else:
            campo.setStyleSheet("")
            feedback.setText(
                "Digite o código do cliente (9 a 12 dígitos)."
            )
            feedback.setStyleSheet("")

    def atualizar_id_local(self, identificador):
        self.id_local_valor = self._normalizar_codigo(identificador)
        self.local_id_label.setText(
            self._agrupar_codigo(self.id_local_valor)
        )
        verde = THEMES[self.current_theme]["green"]
        self.local_status_label.setText(
            f'<span style="color:{verde}">●</span>  RustDesk disponível'
        )

    def falha_id_local(self, mensagem):
        self.id_local_valor = ""
        self.local_id_label.setText("Indisponível")
        self.local_status_label.setText(mensagem)

    def copiar_id_local(self):
        identificador = self.id_local_valor or self._normalizar_codigo(
            self.local_id_label.text()
        )
        if RustDesk.validar_id(identificador):
            QApplication.clipboard().setText(identificador)
            self.local_status_label.setText(
                "ID copiado para a área de transferência"
            )

    def colar_codigo_cliente(self):
        texto = QApplication.clipboard().text()
        codigo = self._normalizar_codigo(texto)
        if not codigo:
            self.connection_feedback.setText(
                "A área de transferência está vazia. "
                "Copie o código do cliente e tente de novo."
            )
            return
        # Mostra agrupado como na prévia; a validação usa os dígitos.
        self.remote_id_input.setText(self._agrupar_codigo(codigo))
        if not RustDesk.validar_id(codigo):
            self.connection_feedback.setText(
                "O texto colado não é um código válido "
                "(9 a 12 dígitos). Confira e tente de novo."
            )
            self.connection_feedback.setStyleSheet(
                f"color: {THEMES[self.current_theme]['orange']};"
                " background: transparent;"
            )

    def _id_local_conhecido(self):
        if RustDesk.validar_id(self.id_local_valor):
            return self.id_local_valor
        rotulo = self._normalizar_codigo(self.local_id_label.text())
        return rotulo if RustDesk.validar_id(rotulo) else ""

    def _conectar_com_codigo(self, texto, feedback):
        """Fluxo único de conexão: Dashboard e tela Conexão.

        Devolve True quando a solicitação foi enviada. O feedback
        vai para a tela de onde o técnico conectou e é espelhado na
        tela de conexão.
        """
        identificador = self._normalizar_codigo(texto)
        laranja = THEMES[self.current_theme]["orange"]

        def avisar(mensagem, erro=False):
            feedback.setText(mensagem)
            feedback.setStyleSheet(
                f"color: {laranja}; background: transparent;"
                if erro else ""
            )
            if feedback is not self.connection_feedback:
                self.connection_feedback.setText(mensagem)
                self.connection_feedback.setStyleSheet(
                    feedback.styleSheet()
                )

        if not RustDesk.validar_id(identificador):
            avisar(
                "Informe um código válido do cliente "
                "(9 a 12 dígitos).",
                erro=True,
            )
            return False

        if identificador == self._id_local_conhecido():
            avisar(
                "Você não pode iniciar uma conexão com seu "
                "próprio dispositivo.",
                erro=True,
            )
            return False

        try:
            RustDesk.conectar(identificador)
        except (ValueError, RuntimeError) as erro:
            avisar(str(erro), erro=True)
            return False

        self.remote_id_input.setText(
            self._agrupar_codigo(identificador)
        )
        avisar(
            f"Solicitação enviada para {identificador}. "
            "Aguardando autorização do cliente..."
        )
        return True

    def solicitar_conexao(self):
        return self._conectar_com_codigo(
            self.remote_id_input.text(), self.connection_feedback
        )

    def conectar_pelo_dashboard(self):
        return self._conectar_com_codigo(
            self.dashboard_codigo_input.text(),
            self.dashboard_feedback,
        )

    def show_page(self, index):
        self.pages.setCurrentIndex(index)
        if index == 1 and not self.id_local_consultado:
            self.consultar_id_local()
        if index == 4 and hasattr(self, "configuracoes_page"):
            self.configuracoes_page.ao_exibir()
        if index == 5 and hasattr(self, "sobre_page"):
            self.sobre_page.atualizar_diagnostico()
        self.page_title.setText(
            ("Dashboard", "Conexão Remota", "Atendimentos",
             "Histórico", "Configurações", "Sobre")[index]
        )
        self.page_description.setText(
            {
                4: "Preferências do Maxcast Assist neste computador.",
                5: "Ferramenta interna da equipe técnica Maxcast.",
            }.get(index, "Central de operações e suporte remoto")
        )

        for button_index, button in enumerate(self.navigation_buttons):
            button.setChecked(button_index == index)

    @staticmethod
    def _tema_do_sistema():
        try:
            esquema = QApplication.styleHints().colorScheme()
        except (AttributeError, RuntimeError):
            return "dark"
        return "light" if esquema == Qt.ColorScheme.Light else "dark"

    def _resolver_tema(self, preferencia):
        if preferencia == "claro":
            return "light"
        if preferencia == "sistema":
            return self._tema_do_sistema()
        return "dark"

    def definir_preferencia_tema(self, preferencia):
        self.preferencia_tema = preferencia
        self.config.atualizar(tema=preferencia)
        self.current_theme = self._resolver_tema(preferencia)
        self.apply_theme()
        if hasattr(self, "configuracoes_page"):
            self.configuracoes_page.sincronizar_tema(preferencia)

    def toggle_theme(self):
        # Botão do topo alterna claro/escuro e salva a preferência.
        self.definir_preferencia_tema(
            "claro" if self.current_theme == "dark" else "escuro"
        )

    def apply_theme(self):
        c = THEMES[self.current_theme]

        if hasattr(self, "brand_label"):
            self.brand_label.setText(
                f'<span style="color:{c["orange"]}">MAX</span>'
                f'<span style="color:{c["text"]}">CAST</span>'
            )
        for atributo in (
            "icone_boas_vindas", "icone_acesso_rapido",
            "icone_nova_conexao", "icone_este_dispositivo",
            "icone_conectar", "icone_monitoramento",
            "icone_como_conectar",
        ):
            icone = getattr(self, atributo, None)
            if icone is not None:
                icone.atualizar_tema(c)
        for metrica in getattr(self, "metric_labels", {}).values():
            if metrica.get("icone") is not None:
                metrica["icone"].atualizar_tema(c)

        self.setStyleSheet(f"""
            QMainWindow, QWidget {{
                background-color: {c['window']};
                color: {c['text']};
                font-family: "Inter", "Segoe UI", sans-serif;
                font-size: 13px;
            }}

            #sidebar {{
                background-color: {c['sidebar']};
                border-right: 1px solid {c['border']};
            }}

            #brand {{
                background: transparent;
                font-size: 25px;
                font-weight: 800;
                letter-spacing: 1px;
            }}

            #brandSubtitle {{
                background: transparent;
                color: {c['muted']};
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 4px;
            }}

            #sidebarFooter, #sectionEyebrow {{
                background: transparent;
                color: {c['muted']};
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 1px;
            }}

            #navButton {{
                background: transparent;
                color: {c['muted']};
                border: none;
                border-radius: 7px;
                text-align: left;
                padding: 12px 10px;
                font-weight: 600;
            }}

            #navButton:hover {{
                background-color: {c['surface_alt']};
                color: {c['text']};
            }}

            #navButton:checked {{
                background-color: {c['surface_alt']};
                color: {c['blue']};
                border-left: 3px solid {c['orange']};
            }}

            #pageTitle {{
                background: transparent;
                font-size: 23px;
                font-weight: 750;
            }}

            #welcomePanel {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-left: 4px solid {c['orange']};
                border-radius: 10px;
            }}

            #welcomeTitle {{
                background: transparent;
                font-size: 19px;
                font-weight: 700;
            }}

            #panel, #sessionPlaceholder {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 9px;
            }}

            #cardTitle {{
                background: transparent;
                font-size: 15px;
                font-weight: 700;
            }}

            #metricValue {{
                background: transparent;
                font-size: 25px;
                font-weight: 750;
            }}

            #metricPill {{
                background-color: rgba(34, 197, 94, 0.16);
                color: {c['green']};
                border-radius: 10px;
                padding: 4px 11px;
                font-size: 11px;
                font-weight: 700;
            }}

            #mutedText {{
                background: transparent;
                color: {c['muted']};
            }}

            QLineEdit {{
                background-color: {c['input']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 7px;
                padding: 11px 12px;
                selection-background-color: {c['blue']};
            }}

            QLineEdit:focus {{
                border: 1px solid {c['blue']};
            }}

            #primaryButton {{
                background-color: {c['orange']};
                color: #FFFFFF;
                border: none;
                border-radius: 7px;
                padding: 11px 16px;
                font-weight: 700;
            }}

            #primaryButton:hover {{
                background-color: #D97720;
            }}

            #primaryButtonSmall {{
                background-color: {c['orange']};
                color: #FFFFFF;
                border: none;
                border-radius: 7px;
                padding: 7px 16px;
                font-weight: 700;
            }}

            #primaryButtonSmall:hover {{
                background-color: #D97720;
            }}

            #notaDiscreta {{
                background-color: {c['input']};
                border: 1px solid {c['border']};
                border-radius: 8px;
            }}

            #campoRotulo {{
                background: transparent;
                font-weight: 650;
            }}

            #passoNumero {{
                background: transparent;
                color: {c['orange']};
                border: 1px solid {c['orange']};
                border-radius: 15px;
                font-weight: 800;
            }}

            #secondaryButton {{
                background-color: {c['input']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 7px;
                padding: 9px 13px;
            }}

            #secondaryButton:hover {{
                background-color: {c['surface_alt']};
            }}

            QScrollArea {{
                background: transparent;
                border: none;
            }}

            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 0;
            }}

            QScrollBar::handle:vertical {{
                background-color: {c['border']};
                border-radius: 4px;
                min-height: 36px;
            }}

            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{
                height: 0;
            }}

            QTabWidget::pane {{
                border: 1px solid {c['border']};
                border-radius: 7px;
                background: {c['surface']};
            }}

            QTabBar::tab {{
                background: {c['surface_alt']};
                color: {c['muted']};
                padding: 9px 16px;
                border: 1px solid {c['border']};
            }}

            QTabBar::tab:selected {{
                background: {c['surface']};
                color: {c['text']};
                border-bottom: 2px solid {c['orange']};
            }}
        """)

        self.theme_button.setText(
            "☀  Tema claro" if self.current_theme == "dark" else "☾  Tema escuro"
        )

        if hasattr(self, "activity_section"):
            self.activity_section.atualizar_tema(c)

        if hasattr(self, "historico_page"):
            self.historico_page.atualizar_tema(c)

        if hasattr(self, "atendimentos_page"):
            self.atendimentos_page.atualizar_tema(c)

        if hasattr(self, "barra_sessoes"):
            self.barra_sessoes.atualizar_tema(c)

        if hasattr(self, "configuracoes_page"):
            self.configuracoes_page.atualizar_tema(c)

        if hasattr(self, "sobre_page"):
            self.sobre_page.atualizar_tema(c)

        self.atualizar_banner_monitoramento()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Maxcast Assist")
    app.setApplicationVersion(VERSAO)

    diretorio_dados = Path.home() / ".local" / "share" / "maxcast-assist"
    diretorio_dados.mkdir(parents=True, exist_ok=True)

    bloqueio = QLockFile(str(diretorio_dados / "maxcast-assist.lock"))

    if not bloqueio.tryLock(100):
        print("O Maxcast Assist já está em execução ou não foi possível obter o bloqueio.")
        return 1

    try:
        window = MainWindow()
        window.show()
        return app.exec()
    finally:
        bloqueio.unlock()


if __name__ == "__main__":
    sys.exit(main())
