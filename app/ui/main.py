import os
import sys

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


from app.client.ipc import ServidorIPC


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
    },
    "light": {
        "window": "#F3F6FA",
        "sidebar": "#FFFFFF",
        "surface": "#FFFFFF",
        "surface_alt": "#EDF2F8",
        "border": "#DCE4EE",
        "text": "#172338",
        "muted": "#64748B",
        "blue": "#1769AA",
        "orange": "#E87920",
        "green": "#16A34A",
        "input": "#F8FAFC",
    },
}


class MainWindow(QMainWindow):
    evento_ipc_recebido = Signal(object)
    def __init__(self):
        super().__init__()

        self.current_theme = "dark"
        self.navigation_buttons = []
        self.sessoes_ativas = {}
        self.servidor_ipc = None
        self._socket_env_anterior = os.environ.get(
            'MAXCAST_ASSIST_SOCKET'
        )

        self.setWindowTitle("Maxcast Assist")
        self.setMinimumSize(1050, 680)
        self.resize(1380, 850)

        self.build_interface()
        self.evento_ipc_recebido.connect(self.processar_evento_ipc)
        self.iniciar_servidor_ipc()
        self.apply_theme()
        self.show_page(0)

    def iniciar_servidor_ipc(self):
        try:
            servidor = ServidorIPC(
                callback=self.evento_ipc_recebido.emit
            )
            servidor.iniciar()
            self.servidor_ipc = servidor
            os.environ["MAXCAST_ASSIST_SOCKET"] = servidor.caminho
            self.session_status.setText("Monitoramento de sessões ativo")
        except (OSError, RuntimeError) as erro:
            self.session_status.setText(f"Monitoramento indisponível: {erro}")

    def processar_evento_ipc(self, evento):
        if evento.event == "authorization_pending":
            if not self.sessoes_ativas:
                self.session_status.setText(
                    f"Aguardando autorização • {evento.connection_id}"
                )
            return

        if evento.event == "connected":
            self.adicionar_sessao(evento.connection_id)
        elif evento.event == "disconnected":
            self.remover_sessao(evento.connection_id)

    def adicionar_sessao(self, connection_id):
        if connection_id in self.sessoes_ativas:
            return

        pagina = QWidget()
        layout = QVBoxLayout(pagina)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        titulo = QLabel(f"Sessão remota {connection_id}")
        titulo.setObjectName("cardTitle")

        descricao = QLabel(
            "Conexão estabelecida. A visualização remota "
            "permanece na janela do RustDesk."
        )
        descricao.setObjectName("mutedText")
        descricao.setWordWrap(True)

        layout.addWidget(titulo)
        layout.addWidget(descricao)
        layout.addStretch()

        self.sessoes_ativas[connection_id] = pagina
        self.session_tabs.addTab(pagina, f"Sessão {connection_id}")
        self.session_tabs.setCurrentWidget(pagina)
        self.atualizar_status_sessoes()

    def remover_sessao(self, connection_id):
        pagina = self.sessoes_ativas.pop(connection_id, None)
        if pagina is None:
            return

        indice = self.session_tabs.indexOf(pagina)
        if indice >= 0:
            self.session_tabs.removeTab(indice)

        pagina.deleteLater()
        self.atualizar_status_sessoes()

    def atualizar_status_sessoes(self):
        quantidade = len(self.sessoes_ativas)
        self.session_tabs.setVisible(quantidade > 0)

        if quantidade == 0:
            self.session_status.setText("Nenhuma sessão ativa")
        elif quantidade == 1:
            self.session_status.setText("1 sessão ativa")
        else:
            self.session_status.setText(
                f"{quantidade} sessões ativas"
            )

    def closeEvent(self, event):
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

        self.session_tabs = QTabWidget()
        self.session_tabs.setObjectName("sessionTabs")
        self.session_tabs.setTabsClosable(False)
        self.session_tabs.setMovable(True)
        self.session_tabs.setDocumentMode(True)
        self.session_tabs.hide()
        content_layout.addWidget(self.session_tabs)

        self.session_placeholder = QFrame()
        self.session_placeholder.setObjectName("sessionPlaceholder")
        self.session_placeholder.setFixedHeight(42)

        session_layout = QHBoxLayout(self.session_placeholder)
        session_layout.setContentsMargins(14, 0, 14, 0)

        session_label = QLabel("SESSÕES REMOTAS")
        session_label.setObjectName("sectionEyebrow")

        self.session_status = QLabel("Nenhuma sessão ativa")
        self.session_status.setObjectName("mutedText")

        session_layout.addWidget(session_label)
        session_layout.addStretch()
        session_layout.addWidget(self.session_status)

        content_layout.addWidget(self.session_placeholder)

        self.pages = QStackedWidget()
        self.pages.addWidget(self.build_dashboard())

        for page_name in (
            "Conexão Remota",
            "Atendimentos",
            "Histórico",
            "Configurações",
            "Sobre",
        ):
            self.pages.addWidget(self.build_placeholder_page(page_name))

        content_layout.addWidget(self.pages, 1)
        root_layout.addWidget(content, 1)

    def build_sidebar(self):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(238)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 24, 18, 20)
        layout.setSpacing(8)

        brand = QLabel(
            '<span style="color:#F28C28">MAX</span>'
            '<span style="color:#FFFFFF">CAST</span>'
        )
        brand.setObjectName("brand")
        layout.addWidget(brand)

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
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(18)

        welcome = QFrame()
        welcome.setObjectName("welcomePanel")
        welcome_layout = QVBoxLayout(welcome)
        welcome_layout.setContentsMargins(24, 20, 24, 20)
        welcome_layout.setSpacing(7)

        welcome_title = QLabel("Bem-vindo ao Maxcast Assist")
        welcome_title.setObjectName("welcomeTitle")

        welcome_text = QLabel(
            "Gerencie conexões remotas e acompanhe seus atendimentos "
            "em um único lugar."
        )
        welcome_text.setObjectName("mutedText")
        welcome_text.setWordWrap(True)

        welcome_layout.addWidget(welcome_title)
        welcome_layout.addWidget(welcome_text)
        layout.addWidget(welcome)

        metrics = QHBoxLayout()
        metrics.setSpacing(14)

        metrics.addWidget(self.create_metric("SESSÕES ATIVAS", "0", "Nenhuma conexão"))
        metrics.addWidget(self.create_metric("ATENDIMENTOS HOJE", "—", "Aguardando integração"))
        metrics.addWidget(self.create_metric("STATUS DO SERVIÇO", "Local", "Interface em desenvolvimento"))

        layout.addLayout(metrics)

        section_title = QLabel("ACESSO RÁPIDO")
        section_title.setObjectName("sectionEyebrow")
        layout.addWidget(section_title)

        quick_card = QFrame()
        quick_card.setObjectName("panel")
        quick_layout = QHBoxLayout(quick_card)
        quick_layout.setContentsMargins(20, 18, 20, 18)
        quick_layout.setSpacing(16)

        quick_text = QVBoxLayout()
        quick_title = QLabel("Nova conexão remota")
        quick_title.setObjectName("cardTitle")

        quick_description = QLabel(
            "A área de conexão será integrada ao mecanismo RustDesk."
        )
        quick_description.setObjectName("mutedText")
        quick_description.setWordWrap(True)

        quick_text.addWidget(quick_title)
        quick_text.addWidget(quick_description)

        quick_layout.addLayout(quick_text)
        quick_layout.addStretch()

        connection_button = QPushButton("Ir para conexões")
        connection_button.setObjectName("primaryButton")
        connection_button.setCursor(Qt.CursorShape.PointingHandCursor)
        connection_button.clicked.connect(lambda: self.show_page(1))
        quick_layout.addWidget(connection_button)

        layout.addWidget(quick_card)

        activity_title = QLabel("ATIVIDADE RECENTE")
        activity_title.setObjectName("sectionEyebrow")
        layout.addWidget(activity_title)

        activity = QFrame()
        activity.setObjectName("panel")
        activity_layout = QVBoxLayout(activity)
        activity_layout.setContentsMargins(20, 22, 20, 22)

        empty = QLabel("Nenhum atendimento registrado ainda.")
        empty.setObjectName("mutedText")
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)

        activity_layout.addWidget(empty)
        layout.addWidget(activity, 1)

        return page

    def create_metric(self, title, value, description):
        card = QFrame()
        card.setObjectName("panel")
        card.setMinimumHeight(116)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.setSpacing(5)

        title_label = QLabel(title)
        title_label.setObjectName("sectionEyebrow")

        value_label = QLabel(value)
        value_label.setObjectName("metricValue")

        description_label = QLabel(description)
        description_label.setObjectName("mutedText")

        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addWidget(description_label)

        return card

    def build_placeholder_page(self, name):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)

        panel = QFrame()
        panel.setObjectName("panel")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(24, 24, 24, 24)

        title = QLabel(name)
        title.setObjectName("cardTitle")

        description = QLabel("Esta seção será implementada nas próximas etapas.")
        description.setObjectName("mutedText")

        panel_layout.addWidget(title)
        panel_layout.addWidget(description)
        panel_layout.addStretch()

        layout.addWidget(panel, 1)
        return page

    def show_page(self, index):
        self.pages.setCurrentIndex(index)
        self.page_title.setText(
            ("Dashboard", "Conexão Remota", "Atendimentos",
             "Histórico", "Configurações", "Sobre")[index]
        )

        for button_index, button in enumerate(self.navigation_buttons):
            button.setChecked(button_index == index)

    def toggle_theme(self):
        self.current_theme = "light" if self.current_theme == "dark" else "dark"
        self.apply_theme()

    def apply_theme(self):
        c = THEMES[self.current_theme]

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

            #mutedText {{
                background: transparent;
                color: {c['muted']};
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

            #secondaryButton {{
                background-color: {c['surface']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 7px;
                padding: 9px 13px;
            }}

            #secondaryButton:hover {{
                background-color: {c['surface_alt']};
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


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Maxcast Assist")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
