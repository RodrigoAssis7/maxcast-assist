"""Tela do cliente do Maxcast Assist.

Versão simples do aplicativo, feita para o computador do cliente: mostra
somente o código deste dispositivo, para o cliente informar ao técnico da
Maxcast, que conecta e faz as configurações remotamente.

Não tem menu lateral, dashboard, atendimentos nem campo para conectar a
outro dispositivo — isso é exclusivo do aplicativo dos administradores
(app/ui/main.py), que não é alterado por este módulo.

O padrão visual é o mesmo do aplicativo principal: as cores vêm de
``THEMES`` e a consulta do código reutiliza ``ConsultaIDThread``, ambos
importados de ``app.ui.main``.

Como rodar, a partir da raiz do repositório, com a venv ativada:

    python -m app.ui.cliente
"""

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.client.rustdesk import RustDesk
from app.ui.main import THEMES, ConsultaIDThread


class JanelaCliente(QMainWindow):
    """Janela única do cliente, exibindo apenas o código do dispositivo."""

    # Larguras máximas do conteúdo: mesmo com a janela maximizada, o
    # cabeçalho e o card ficam centralizados e proporcionais, sem esticar
    # pela tela inteira.
    LARGURA_MAXIMA_CONTEUDO = 680
    LARGURA_MAXIMA_CARTAO = 600

    def __init__(self, consultar_ao_abrir=True):
        super().__init__()

        self.current_theme = "dark"
        self.consulta_id_thread = None
        self.codigo_atual = None
        self.status_estado = "consultando"

        self.setWindowTitle("Maxcast Assist")
        self.setMinimumSize(500, 520)
        self.resize(640, 580)

        self.build_interface()
        self.apply_theme()

        if consultar_ao_abrir:
            self.consultar_codigo()

    def build_interface(self):
        root = QWidget()
        self.setCentralWidget(root)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(0)

        # Cabeçalho, card e rodapé formam uma coluna central com largura
        # máxima: em janela maximizada o conjunto fica no meio da tela,
        # sem esticar nem deixar o conteúdo perdido nos cantos.
        layout.addLayout(self._linha_centralizada(self.build_header()))
        layout.addStretch(1)
        layout.addLayout(
            self._linha_centralizada(self.build_codigo_panel())
        )
        layout.addStretch(1)

        rodape = QLabel("MAXCAST ASSIST  •  SUPORTE REMOTO")
        rodape.setObjectName("sidebarFooter")
        rodape.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(rodape)

    @staticmethod
    def _linha_centralizada(widget):
        # O widget recebe quase todo o espaço extra até a sua largura
        # máxima; o que sobrar vai para as laterais, centralizando-o.
        linha = QHBoxLayout()
        linha.setContentsMargins(0, 0, 0, 0)
        linha.setSpacing(0)
        linha.addStretch(1)
        linha.addWidget(widget, 100)
        linha.addStretch(1)
        return linha

    def build_header(self):
        self.cabecalho_container = QWidget()
        self.cabecalho_container.setMaximumWidth(self.LARGURA_MAXIMA_CONTEUDO)
        self.cabecalho_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )

        header = QHBoxLayout(self.cabecalho_container)
        header.setContentsMargins(0, 0, 0, 0)

        marca = QVBoxLayout()
        marca.setSpacing(2)

        self.brand_label = QLabel()
        self.brand_label.setObjectName("brand")
        marca.addWidget(self.brand_label)

        subtitle = QLabel("ASSIST")
        subtitle.setObjectName("brandSubtitle")
        marca.addWidget(subtitle)

        header.addLayout(marca)
        header.addStretch()

        self.theme_button = QPushButton("☀  Tema claro")
        self.theme_button.setObjectName("secondaryButton")
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.clicked.connect(self.toggle_theme)
        header.addWidget(self.theme_button, alignment=Qt.AlignmentFlag.AlignTop)

        return self.cabecalho_container

    def build_codigo_panel(self):
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setMaximumWidth(self.LARGURA_MAXIMA_CARTAO)
        panel.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.codigo_panel = panel

        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(36, 32, 36, 32)
        panel_layout.setSpacing(14)

        titulo = QLabel("ESTE DISPOSITIVO")
        titulo.setObjectName("sectionEyebrow")
        titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        panel_layout.addWidget(titulo)

        self.codigo_label = QLabel("...")
        self.codigo_label.setObjectName("codigoCliente")
        self.codigo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.codigo_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        panel_layout.addWidget(self.codigo_label)

        # Status com ponto discreto: laranja consultando, verde pronto,
        # apagado quando o código está indisponível.
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(7)
        status_row.addStretch()

        self.status_dot = QLabel("●")
        self.status_dot.setObjectName("statusDot")
        status_row.addWidget(self.status_dot)

        self.status_label = QLabel("Consultando o código deste computador...")
        self.status_label.setObjectName("mutedText")
        self.status_label.setWordWrap(True)
        status_row.addWidget(self.status_label)
        status_row.addStretch()
        panel_layout.addLayout(status_row)

        orientacao = QLabel(
            "Informe este código ao técnico da Maxcast para iniciar o suporte."
        )
        orientacao.setObjectName("mutedText")
        orientacao.setAlignment(Qt.AlignmentFlag.AlignCenter)
        orientacao.setWordWrap(True)
        panel_layout.addWidget(orientacao)

        divisor = QFrame()
        divisor.setObjectName("divider")
        divisor.setFrameShape(QFrame.Shape.HLine)
        panel_layout.addSpacing(4)
        panel_layout.addWidget(divisor)
        panel_layout.addSpacing(4)

        botoes = QHBoxLayout()
        botoes.setSpacing(10)

        self.refresh_button = QPushButton("Atualizar código")
        self.refresh_button.setObjectName("secondaryButton")
        self.refresh_button.setMinimumHeight(46)
        self.refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_button.clicked.connect(self.consultar_codigo)
        botoes.addWidget(self.refresh_button, 1)

        self.copy_button = QPushButton("Copiar código")
        self.copy_button.setObjectName("primaryButton")
        self.copy_button.setMinimumHeight(46)
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(self.copiar_codigo)
        botoes.addWidget(self.copy_button, 1)

        panel_layout.addLayout(botoes)

        return panel

    def consultar_codigo(self):
        if (
            self.consulta_id_thread is not None
            and self.consulta_id_thread.isRunning()
        ):
            return

        self.codigo_atual = None
        self.codigo_label.setText("...")
        self.status_estado = "consultando"
        self.status_label.setText("Consultando o código deste computador...")
        self.atualizar_status_dot()
        self.copy_button.setEnabled(False)
        self.refresh_button.setEnabled(False)

        self.consulta_id_thread = ConsultaIDThread(self)
        self.consulta_id_thread.sucesso.connect(self.atualizar_codigo)
        self.consulta_id_thread.falha.connect(self.falha_codigo)
        self.consulta_id_thread.finished.connect(
            lambda: self.refresh_button.setEnabled(True)
        )
        self.consulta_id_thread.start()

    def atualizar_codigo(self, identificador):
        self.codigo_atual = identificador
        self.codigo_label.setText(identificador)
        self.status_estado = "pronto"
        self.status_label.setText("Pronto para o suporte.")
        self.atualizar_status_dot()
        self.copy_button.setEnabled(True)
        self.refresh_button.setEnabled(True)

    def falha_codigo(self, mensagem):
        self.codigo_atual = None
        self.codigo_label.setText("Indisponível")
        self.status_estado = "indisponivel"
        self.atualizar_status_dot()
        self.status_label.setText(
            f"{mensagem} Toque em “Atualizar código” para tentar novamente."
        )
        self.copy_button.setEnabled(False)
        self.refresh_button.setEnabled(True)

    def copiar_codigo(self):
        if not self.codigo_atual or not RustDesk.validar_id(self.codigo_atual):
            return

        QApplication.clipboard().setText(self.codigo_atual)
        self.status_label.setText("Código copiado. Informe-o ao técnico da Maxcast.")
        self.copy_button.setText("Código copiado!")
        QTimer.singleShot(2000, lambda: self.copy_button.setText("Copiar código"))

    def atualizar_status_dot(self):
        c = THEMES[self.current_theme]
        cores = {
            "consultando": c["orange"],
            "pronto": c["green"],
            "indisponivel": c["muted"],
        }
        cor = cores.get(self.status_estado, c["muted"])
        self.status_dot.setStyleSheet(
            f"background: transparent; color: {cor}; font-size: 10px;"
        )

    def toggle_theme(self):
        self.current_theme = "light" if self.current_theme == "dark" else "dark"
        self.apply_theme()

    def apply_theme(self):
        c = THEMES[self.current_theme]

        # Mesmo wordmark do aplicativo principal; "CAST" acompanha a cor do
        # texto para continuar legível no tema claro.
        self.brand_label.setText(
            f'<span style="color:{c["orange"]}">MAX</span>'
            f'<span style="color:{c["text"]}">CAST</span>'
        )

        self.setStyleSheet(f"""
            QMainWindow, QWidget {{
                background-color: {c['window']};
                color: {c['text']};
                font-family: "Inter", "Segoe UI", sans-serif;
                font-size: 13px;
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

            #panel {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 10px;
            }}

            #codigoCliente {{
                background: transparent;
                font-size: 56px;
                font-weight: 800;
                letter-spacing: 3px;
            }}

            #mutedText {{
                background: transparent;
                color: {c['muted']};
            }}

            #divider {{
                background-color: {c['border']};
                border: none;
                max-height: 1px;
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

            #primaryButton:disabled {{
                background-color: {c['surface_alt']};
                color: {c['muted']};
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

            #secondaryButton:disabled {{
                color: {c['muted']};
            }}
        """)

        self.theme_button.setText(
            "☀  Tema claro" if self.current_theme == "dark" else "☾  Tema escuro"
        )
        self.atualizar_status_dot()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Maxcast Assist")

    janela = JanelaCliente()
    janela.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
