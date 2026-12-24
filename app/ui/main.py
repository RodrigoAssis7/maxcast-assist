import os
import sys
from app.client.ipc import ServidorIPC
from app.client.rustdesk import RustDesk
from app.data.atendimentos import BancoAtendimentos

from pathlib import Path
from datetime import datetime
from PySide6.QtCore import Qt, Signal, QThread, QLockFile, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QScrollArea,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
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


class ConsultaIDThread(QThread):
    sucesso = Signal(str)
    falha = Signal(str)

    def run(self):
        try:
            self.sucesso.emit(RustDesk.obter_id())
        except RuntimeError as erro:
            self.falha.emit(str(erro))


class MainWindow(QMainWindow):
    evento_ipc_recebido = Signal(object)

    def __init__(self, banco_atendimentos=None):
        super().__init__()

        self.banco_atendimentos = (
            banco_atendimentos
            if banco_atendimentos is not None
            else BancoAtendimentos()
        )

        self.current_theme = "dark"
        self.navigation_buttons = []
        self.sessoes_ativas = {}
        self.servidor_ipc = None
        self.consulta_id_thread = None
        self.id_local_consultado = False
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
            os.environ["MAXCAST_ASSIST_SOCKET"] = servidor.caminho
            self.session_status.setText("Monitoramento de sessões ativo")
        except (OSError, RuntimeError) as erro:
            self.session_status.setText(f"Monitoramento indisponível: {erro}")

    def processar_evento_ipc(self, evento):
        if evento.event == "authorization_pending":
            mensagem = "Aguardando autorização do dispositivo..."
            if hasattr(self, "connection_feedback"):
                self.connection_feedback.setText(mensagem)
            if not self.sessoes_ativas:
                self.session_status.setText(mensagem)
            return

        if evento.event == "connected":
            self.banco_atendimentos.iniciar_atendimento(
                evento.connection_id,
                evento.peer_id,
                evento.peer_name,
                evento.peer_platform,
            )
            self.adicionar_sessao(evento.connection_id)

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

        self.pages.addWidget(self.build_connections_page())
        self.pages.addWidget(self.build_atendimentos_page())
        self.pages.addWidget(self.build_historico_page())
        self.pages.addWidget(self.build_placeholder_page("Configurações"))
        self.pages.addWidget(self.build_placeholder_page("Sobre"))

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

        self.metric_labels = {}
        metrics = QHBoxLayout()
        metrics.setSpacing(14)

        metrics.addWidget(self.create_metric(
            "SESSÕES ATIVAS", "0", "Nenhuma conexão"
        ))
        metrics.addWidget(self.create_metric(
            "ATENDIMENTOS HOJE", "0", "Iniciados hoje"
        ))
        metrics.addWidget(self.create_metric(
            "STATUS DO SERVIÇO", "Ativo", "Monitoramento local"
        ))

        layout.addLayout(metrics)

        section_title = QLabel("ACESSO RÁPIDO")
        section_title.setObjectName("sectionEyebrow")
        layout.addWidget(section_title)

        quick_card = QFrame()
        quick_card.setObjectName("panel")
        quick_layout = QHBoxLayout(quick_card)
        quick_layout.setContentsMargins(20, 18, 20, 18)

        quick_text = QVBoxLayout()
        quick_title = QLabel("Nova conexão remota")
        quick_title.setObjectName("cardTitle")

        quick_description = QLabel(
            "Inicie um atendimento utilizando o ID RustDesk do cliente."
        )
        quick_description.setObjectName("mutedText")
        quick_description.setWordWrap(True)

        quick_text.addWidget(quick_title)
        quick_text.addWidget(quick_description)
        quick_layout.addLayout(quick_text)
        quick_layout.addStretch()

        connection_button = QPushButton("Ir para conexões")
        connection_button.setObjectName("primaryButton")
        connection_button.clicked.connect(lambda: self.show_page(1))
        quick_layout.addWidget(connection_button)

        layout.addWidget(quick_card)

        activity_title = QLabel("ATIVIDADE RECENTE")
        activity_title.setObjectName("sectionEyebrow")
        layout.addWidget(activity_title)

        self.dashboard_scroll = QScrollArea()
        self.dashboard_scroll.setWidgetResizable(True)
        self.dashboard_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.dashboard_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.dashboard_activity = QWidget()
        self.dashboard_activity_layout = QVBoxLayout(
            self.dashboard_activity
        )
        self.dashboard_activity_layout.setContentsMargins(0, 0, 4, 0)
        self.dashboard_activity_layout.setSpacing(10)

        self.dashboard_scroll.setWidget(self.dashboard_activity)
        layout.addWidget(self.dashboard_scroll, 1)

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

        self.metric_labels[title] = {
            "value": value_label,
            "description": description_label,
        }

        return card

    def criar_tabela(self, colunas):
        tabela = QTableWidget(0, len(colunas))
        tabela.setHorizontalHeaderLabels(colunas)
        tabela.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        tabela.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        tabela.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        tabela.setAlternatingRowColors(True)
        tabela.setShowGrid(False)
        tabela.verticalHeader().setVisible(False)
        tabela.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        tabela.setMinimumHeight(220)
        return tabela

    def build_atendimentos_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(14)

        descricao = QLabel(
            "Acompanhamento das conexões remotas em andamento."
        )
        descricao.setObjectName("mutedText")
        layout.addWidget(descricao)

        self.atendimentos_table = self.criar_tabela([
            "Cliente", "ID RustDesk", "Sistema operacional",
            "Conexão", "Início", "Duração", "Status"
        ])
        layout.addWidget(self.atendimentos_table, 1)

        return page

    def build_historico_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(14)

        descricao = QLabel(
            "Registro dos atendimentos finalizados ou interrompidos."
        )
        descricao.setObjectName("mutedText")
        layout.addWidget(descricao)

        self.historico_table = self.criar_tabela([
            "Cliente", "ID RustDesk", "Sistema operacional",
            "Início", "Encerramento", "Duração", "Status"
        ])
        layout.addWidget(self.historico_table, 1)

        return page

    @staticmethod
    def formatar_data(valor):
        if not valor:
            return "—"

        try:
            return datetime.fromisoformat(valor).astimezone().strftime(
                "%d/%m/%Y %H:%M:%S"
            )
        except (ValueError, TypeError):
            return str(valor)

    @staticmethod
    def formatar_duracao(segundos):
        segundos = max(0, int(segundos or 0))
        horas, resto = divmod(segundos, 3600)
        minutos, segundos = divmod(resto, 60)
        return f"{horas:02d}:{minutos:02d}:{segundos:02d}"

    def preencher_tabela(self, tabela, registros, colunas):
        tabela.setRowCount(len(registros))

        for linha, registro in enumerate(registros):
            for coluna, chave in enumerate(colunas):
                valor = registro.get(chave, "")
                item = QTableWidgetItem(str(valor or "—"))

                if chave == "inicio":
                    item.setData(
                        Qt.ItemDataRole.UserRole,
                        registro.get("inicio")
                    )

                tabela.setItem(linha, coluna, item)

    def criar_cartao_atividade(self, registro):
        card = QFrame()
        card.setObjectName("activityCard")
        card.setMinimumHeight(88)

        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(14)

        plataforma = (
            registro.get("peer_platform") or "Não informado"
        ).strip()

        sistema = plataforma.lower()
        if "windows" in sistema:
            sigla = "WIN"
        elif "mac" in sistema or "darwin" in sistema:
            sigla = "MAC"
        elif "linux" in sistema:
            sigla = "LIN"
        else:
            sigla = "PC"

        os_label = QLabel(sigla)
        os_label.setObjectName("activityOS")
        os_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        os_label.setFixedSize(42, 42)
        layout.addWidget(os_label)

        detalhes = QVBoxLayout()
        detalhes.setSpacing(4)

        nome = QLabel(
            registro.get("peer_name") or "Cliente sem nome"
        )
        nome.setObjectName("activityName")

        identificador = QLabel(
            f'ID RustDesk: {registro.get("peer_id") or "—"}'
            f'  •  {plataforma}'
        )
        identificador.setObjectName("activityMeta")

        detalhes.addWidget(nome)
        detalhes.addWidget(identificador)
        layout.addLayout(detalhes, 1)

        informacoes = QVBoxLayout()
        informacoes.setSpacing(4)

        status = registro.get("status", "")
        status_config = {
            "em_andamento": ("Em andamento", "activityBadgeActive"),
            "finalizado": ("Finalizado", "activityBadgeDone"),
            "interrompido": ("Interrompido", "activityBadgeInterrupted"),
        }
        texto_status, estilo_status = status_config.get(
            status, (status or "Desconhecido", "activityBadgeDone")
        )

        badge = QLabel(texto_status)
        badge.setObjectName(estilo_status)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)

        inicio = QLabel(self.formatar_data(registro.get("inicio")))
        inicio.setObjectName("activityMeta")
        inicio.setAlignment(Qt.AlignmentFlag.AlignRight)

        if status == "em_andamento":
            duracao = self.duracao_atendimento(registro.get("inicio"))
        else:
            duracao = self.formatar_duracao(
                registro.get("duracao_segundos")
            )

        tempo = QLabel(f"Duração: {duracao}")
        tempo.setObjectName("activityMeta")
        tempo.setAlignment(Qt.AlignmentFlag.AlignRight)

        informacoes.addWidget(badge, alignment=Qt.AlignmentFlag.AlignRight)
        informacoes.addWidget(inicio)
        informacoes.addWidget(tempo)
        layout.addLayout(informacoes)

        return card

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

        linhas_ativos = []
        for registro in ativos:
            linhas_ativos.append({
                "peer_name": registro["peer_name"] or "Cliente sem nome",
                "peer_id": registro["peer_id"],
                "peer_platform": registro.get("peer_platform") or "Não informado",
                "connection_id": registro["connection_id"],
                "inicio": registro["inicio"],
                "duracao": self.duracao_atendimento(registro["inicio"]),
                "status": "Em andamento",
            })

        self.atendimentos_table.setRowCount(len(linhas_ativos))

        for linha, registro in enumerate(linhas_ativos):
            valores = [
                registro["peer_name"],
                registro["peer_id"],
                registro["peer_platform"],
                registro["connection_id"],
                self.formatar_data(registro["inicio"]),
                registro["duracao"],
                registro["status"],
            ]

            for coluna, valor in enumerate(valores):
                item = QTableWidgetItem(str(valor))
                if coluna == 4:
                    item.setData(
                        Qt.ItemDataRole.UserRole,
                        registro["inicio"]
                    )
                self.atendimentos_table.setItem(linha, coluna, item)

        encerrados = [
            registro for registro in historico
            if registro["status"] != "em_andamento"
        ]

        self.historico_table.setRowCount(len(encerrados))

        for linha, registro in enumerate(encerrados):
            valores = [
                registro["peer_name"] or "Cliente sem nome",
                registro["peer_id"],
                registro.get("peer_platform") or "Não informado",
                self.formatar_data(registro["inicio"]),
                self.formatar_data(registro["fim"]),
                self.formatar_duracao(registro["duracao_segundos"]),
                "Finalizado" if registro["status"] == "finalizado"
                else "Interrompido",
            ]

            for coluna, valor in enumerate(valores):
                self.historico_table.setItem(
                    linha, coluna, QTableWidgetItem(str(valor))
                )

        recentes = historico[:5]

        while self.dashboard_activity_layout.count():
            item = self.dashboard_activity_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if recentes:
            for registro in recentes:
                self.dashboard_activity_layout.addWidget(
                    self.criar_cartao_atividade(registro)
                )
        else:
            vazio = QLabel("Nenhuma atividade registrada ainda.")
            vazio.setObjectName("mutedText")
            self.dashboard_activity_layout.addWidget(vazio)

        self.dashboard_activity_layout.addStretch()

        self.atualizar_duracoes_ativas()

    def duracao_atendimento(self, inicio):
        try:
            data_inicio = datetime.fromisoformat(inicio)
            agora = datetime.now(data_inicio.tzinfo)
            segundos = (agora - data_inicio).total_seconds()
            return self.formatar_duracao(segundos)
        except (ValueError, TypeError):
            return "00:00:00"

    def atualizar_duracoes_ativas(self):
        for linha in range(self.atendimentos_table.rowCount()):
            item_inicio = self.atendimentos_table.item(linha, 3)
            item_duracao = self.atendimentos_table.item(linha, 4)

            if item_inicio is None or item_duracao is None:
                continue

            inicio = item_inicio.data(Qt.ItemDataRole.UserRole)
            if inicio:
                item_duracao.setText(self.duracao_atendimento(inicio))

    def build_connections_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(18)

        local_panel = QFrame()
        local_panel.setObjectName("panel")
        local_layout = QVBoxLayout(local_panel)
        local_layout.setContentsMargins(24, 22, 24, 22)
        local_layout.setSpacing(12)

        local_title = QLabel("ESTE DISPOSITIVO")
        local_title.setObjectName("sectionEyebrow")

        self.local_id_label = QLabel("Aguardando consulta...")
        self.local_id_label.setObjectName("cardTitle")
        self.local_id_label.setStyleSheet("font-size: 28px; font-weight: 800;")

        self.local_status_label = QLabel("ID ainda não consultado")
        self.local_status_label.setObjectName("mutedText")

        local_buttons = QHBoxLayout()

        self.refresh_id_button = QPushButton("Atualizar ID")
        self.refresh_id_button.setObjectName("secondaryButton")
        self.refresh_id_button.clicked.connect(self.consultar_id_local)

        self.copy_id_button = QPushButton("Copiar ID")
        self.copy_id_button.setObjectName("primaryButton")
        self.copy_id_button.clicked.connect(self.copiar_id_local)

        local_buttons.addWidget(self.refresh_id_button)
        local_buttons.addWidget(self.copy_id_button)
        local_buttons.addStretch()

        local_layout.addWidget(local_title)
        local_layout.addWidget(self.local_id_label)
        local_layout.addWidget(self.local_status_label)
        local_layout.addLayout(local_buttons)

        remote_panel = QFrame()
        remote_panel.setObjectName("panel")
        remote_layout = QVBoxLayout(remote_panel)
        remote_layout.setContentsMargins(24, 22, 24, 22)
        remote_layout.setSpacing(14)

        remote_title = QLabel("CONECTAR A UM DISPOSITIVO")
        remote_title.setObjectName("sectionEyebrow")

        remote_description = QLabel(
            "Digite o ID RustDesk do computador que receberá o suporte."
        )
        remote_description.setObjectName("mutedText")

        self.remote_id_input = QLineEdit()
        self.remote_id_input.setPlaceholderText("Digite o ID RustDesk")
        self.remote_id_input.setMaxLength(12)
        self.remote_id_input.setClearButtonEnabled(True)

        self.connect_button = QPushButton("Iniciar conexão")
        self.connect_button.setObjectName("primaryButton")
        self.connect_button.clicked.connect(self.solicitar_conexao)

        self.connection_feedback = QLabel("Aguardando solicitação.")
        self.connection_feedback.setObjectName("mutedText")
        self.connection_feedback.setWordWrap(True)

        remote_layout.addWidget(remote_title)
        remote_layout.addWidget(remote_description)
        remote_layout.addWidget(self.remote_id_input)
        remote_layout.addWidget(self.connect_button)
        remote_layout.addWidget(self.connection_feedback)

        note = QLabel(
            "A sessão remota será aberta na janela do RustDesk. "
            "A visualização integrada por abas ainda está em desenvolvimento."
        )
        note.setObjectName("mutedText")
        note.setWordWrap(True)

        layout.addWidget(local_panel)
        layout.addWidget(remote_panel)
        layout.addWidget(note)
        layout.addStretch()

        return page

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

    def atualizar_id_local(self, identificador):
        self.local_id_label.setText(identificador)
        self.local_status_label.setText("RustDesk disponível")

    def falha_id_local(self, mensagem):
        self.local_id_label.setText("Indisponível")
        self.local_status_label.setText(mensagem)

    def copiar_id_local(self):
        identificador = self.local_id_label.text()

        if RustDesk.validar_id(identificador):
            QApplication.clipboard().setText(identificador)
            self.local_status_label.setText("ID copiado para a área de transferência")

    def solicitar_conexao(self):
        identificador = self.remote_id_input.text().strip()

        if not RustDesk.validar_id(identificador):
            self.connection_feedback.setText(
                "Informe um ID RustDesk válido (9 a 12 dígitos)."
            )
            return

        id_local = self.local_id_label.text().strip()
        if RustDesk.validar_id(id_local) and identificador == id_local:
            self.connection_feedback.setText(
                "Você não pode iniciar uma conexão com seu próprio dispositivo."
            )
            return

        try:
            RustDesk.conectar(identificador)
            self.connection_feedback.setText(
                f"Solicitação enviada para {identificador}. "
                "Aguardando autorização do cliente..."
            )
        except (ValueError, RuntimeError) as erro:
            self.connection_feedback.setText(str(erro))

    def show_page(self, index):
        self.pages.setCurrentIndex(index)
        if index == 1 and not self.id_local_consultado:
            self.consultar_id_local()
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

            #activityCard {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 10px;
            }}

            #activityOS {{
                background-color: {c['surface_alt']};
                color: {c['orange']};
                border: 1px solid {c['border']};
                border-radius: 9px;
                font-size: 11px;
                font-weight: 800;
            }}

            #activityName {{
                background: transparent;
                color: {c['text']};
                font-size: 14px;
                font-weight: 700;
            }}

            #activityMeta {{
                background: transparent;
                color: {c['muted']};
                font-size: 11px;
            }}

            #activityBadgeActive {{
                background-color: #14532D;
                color: #BBF7D0;
                border-radius: 10px;
                padding: 4px 9px;
                font-size: 10px;
                font-weight: 700;
            }}

            #activityBadgeDone {{
                background-color: {c['surface_alt']};
                color: {c['green']};
                border-radius: 10px;
                padding: 4px 9px;
                font-size: 10px;
                font-weight: 700;
            }}

            #activityBadgeInterrupted {{
                background-color: #7F1D1D;
                color: #FECACA;
                border-radius: 10px;
                padding: 4px 9px;
                font-size: 10px;
                font-weight: 700;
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
