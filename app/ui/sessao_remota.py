"""Página de uma sessão remota dentro do Maxcast Assist.

Mostra a barra fina da sessão (nome, código, cronômetro, Encerrar)
e a área onde a tela do cliente aparece encaixada. Quando o
encaixe não é possível (Wayland, janela não encontrada, erro), a
mesma página mostra o estado honesto de janela separada, com
"Tentar encaixar" e "Trazer para frente" — a conexão em si nunca
depende do encaixe.
"""

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui.atividade import IconeSistema, detectar_sistema
from app.ui.icones_modulo import IconeModulo


def _agrupar_codigo(codigo):
    digitos = "".join(c for c in str(codigo or "") if c.isdigit())
    if len(digitos) <= 3:
        return digitos
    partes = []
    while digitos:
        partes.append(digitos[-3:])
        digitos = digitos[:-3]
    return " ".join(reversed(partes))


class AreaRemota(QWidget):
    """Área que recebe a janela encaixada e acompanha o tamanho.

    Janela nativa própria (WA_NativeWindow) para ser a mãe X11 da
    janela filha, pintura opaca preta recortada na própria área
    para não deixar fantasma da janela reparentada fora dela.
    """

    def __init__(self, ao_redimensionar=None, parent=None):
        super().__init__(parent)
        self.ao_redimensionar = ao_redimensionar
        self.ao_clicar = None
        # Fundo azul-marinho do padrao, nunca preto: a sobra
        # de proporcao ao redor da janela do PC tem que sumir
        # dentro da aba (relato 02/01, bordas pretas).
        self.cor_fundo = QColor("#101827")
        self.setObjectName("remoteArea")
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setAttribute(
            Qt.WidgetAttribute.WA_OpaquePaintEvent, True
        )
        self.setAutoFillBackground(True)
        # Sem foco próprio: quem recebe clique e teclado é a
        # janela filha do RustDesk. Se a área (janela-mãe do Qt)
        # ficar com o foco, digitar a senha dentro da aba não
        # chega ao RustDesk (relato real 25/12).
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, evento):
        pintor = QPainter(self)
        pintor.fillRect(self.rect(), self.cor_fundo)
        pintor.end()

    def definir_fundo(self, cor):
        self.cor_fundo = QColor(cor)
        self.update()

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        if self.ao_redimensionar is not None:
            self.ao_redimensionar()

    def showEvent(self, evento):
        super().showEvent(evento)
        if self.ao_redimensionar is not None:
            self.ao_redimensionar()

    def mousePressEvent(self, evento):
        # Clique na margem da área (fora da janela filha):
        # pede foco para a filha, nunca para a área do Qt.
        super().mousePressEvent(evento)
        if self.ao_clicar is not None:
            self.ao_clicar()


class PaginaSessaoRemota(QWidget):
    """Uma sessão ativa: barra fina + tela remota ou fallback."""

    tentar_encaixar_solicitado = Signal(object)
    trazer_frente_solicitado = Signal(object)
    liberar_solicitado = Signal(object)
    encerrar_solicitado = Signal(object)

    def __init__(self, connection_id, nome="", peer_id="",
                 plataforma="", cores=None, inicio=None, parent=None):
        super().__init__(parent)
        self.connection_id = connection_id
        self.nome = str(nome or "").strip() or "Cliente sem nome"
        self.peer_id = str(peer_id or "")
        self.plataforma = plataforma or ""
        self.cores = cores or {}
        self.inicio = inicio or datetime.now()
        self.estado = "separada"  # "encaixada" | "separada"
        self.janela = None
        self.container = None
        self._encerrando = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # -- barra fina da sessão -----------------------------------
        barra = QHBoxLayout()
        barra.setSpacing(10)
        self.icone = IconeSistema(
            detectar_sistema(plataforma), self.cores, tamanho=28
        )
        barra.addWidget(self.icone, 0, Qt.AlignmentFlag.AlignVCenter)

        self.nome_label = QLabel(self.nome)
        self.nome_label.setObjectName("sessionPageName")
        barra.addWidget(self.nome_label)

        codigo = _agrupar_codigo(self.peer_id)
        self.codigo_label = QLabel(f"ID {codigo}" if codigo else "")
        self.codigo_label.setObjectName("sessionPageCode")
        barra.addWidget(self.codigo_label)

        self.cronometro_label = QLabel("●  00:00:00")
        self.cronometro_label.setObjectName("sessionPageTimer")
        barra.addWidget(self.cronometro_label)
        barra.addStretch()

        # Escape visivel enquanto encaixada: se a imagem
        # congelar, um clique devolve a tela para a janela
        # separada sem encerrar nada.
        self.botao_liberar = QPushButton("Janela separada")
        self.botao_liberar.setObjectName("sessionPageButton")
        self.botao_liberar.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_liberar.setToolTip(
            "Abrir a tela em janela separada sem encerrar a "
            "conexao (use se a imagem travar/congelar)"
        )
        self.botao_liberar.clicked.connect(
            lambda: self.liberar_solicitado.emit(
                self.connection_id
            )
        )
        self.botao_liberar.setVisible(False)
        barra.addWidget(self.botao_liberar)

        self.botao_encerrar = QPushButton("Encerrar")
        self.botao_encerrar.setObjectName("sessionPageClose")
        self.botao_encerrar.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_encerrar.clicked.connect(
            lambda: self.encerrar_solicitado.emit(self.connection_id)
        )
        barra.addWidget(self.botao_encerrar)
        layout.addLayout(barra)

        # -- área remota / fallback ---------------------------------
        self.pilha = QStackedWidget()
        self.area_encaixe = AreaRemota(
            ao_redimensionar=self._ao_redimensionar_area
        )
        self.area_encaixe.ao_clicar = self._ao_clicar_area
        self._encaixe_layout = QVBoxLayout(self.area_encaixe)
        self._encaixe_layout.setContentsMargins(0, 0, 0, 0)
        self._encaixe_layout.setSpacing(0)
        self.pilha.addWidget(self.area_encaixe)

        self.fallback = QFrame()
        self.fallback.setObjectName("sessionFallback")
        fallback_layout = QVBoxLayout(self.fallback)
        fallback_layout.setContentsMargins(32, 32, 32, 32)
        fallback_layout.setSpacing(10)
        fallback_layout.addStretch()

        self.icone_fallback = IconeModulo(
            "conexao", self.cores, tamanho=54
        )
        fallback_layout.addWidget(
            self.icone_fallback, 0, Qt.AlignmentFlag.AlignHCenter
        )
        self.fallback_titulo = QLabel(
            "Tela aberta em janela separada"
        )
        self.fallback_titulo.setObjectName("sessionFallbackTitle")
        self.fallback_titulo.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        fallback_layout.addWidget(self.fallback_titulo)

        self.fallback_mensagem = QLabel(
            "A conexão está funcionando na janela do RustDesk."
        )
        self.fallback_mensagem.setObjectName("sessionFallbackText")
        self.fallback_mensagem.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.fallback_mensagem.setWordWrap(True)
        fallback_layout.addWidget(self.fallback_mensagem)

        botoes = QHBoxLayout()
        botoes.setSpacing(10)
        botoes.addStretch()
        self.botao_tentar_encaixar = QPushButton("Tentar encaixar")
        self.botao_tentar_encaixar.setObjectName("sessionPageButton")
        self.botao_tentar_encaixar.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_tentar_encaixar.clicked.connect(
            lambda: self.tentar_encaixar_solicitado.emit(
                self.connection_id
            )
        )
        botoes.addWidget(self.botao_tentar_encaixar)

        self.botao_trazer_frente = QPushButton("Trazer para frente")
        self.botao_trazer_frente.setObjectName("sessionPageButton")
        self.botao_trazer_frente.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_trazer_frente.clicked.connect(
            lambda: self.trazer_frente_solicitado.emit(
                self.connection_id
            )
        )
        botoes.addWidget(self.botao_trazer_frente)
        botoes.addStretch()
        fallback_layout.addLayout(botoes)
        fallback_layout.addStretch()
        self.pilha.addWidget(self.fallback)
        self.pilha.setCurrentWidget(self.fallback)
        layout.addWidget(self.pilha, 1)

        self.rodape_label = QLabel(
            "Clique numa aba para trocar de cliente — nenhuma "
            "conexão é encerrada."
        )
        self.rodape_label.setObjectName("sessionPageFooter")
        layout.addWidget(self.rodape_label)

        self.atualizar_cronometro()
        self.definir_pode_encerrar(False)
        self.atualizar_tema(self.cores)

    # -- estado -------------------------------------------------------
    def atualizar_dados(self, nome="", peer_id="", plataforma=""):
        if str(nome or "").strip():
            self.nome = str(nome).strip()
            self.nome_label.setText(self.nome)
        if str(peer_id or "").strip():
            self.peer_id = str(peer_id).strip()
            codigo = _agrupar_codigo(self.peer_id)
            self.codigo_label.setText(
                f"ID {codigo}" if codigo else ""
            )
        if plataforma:
            self.plataforma = plataforma

    def mostrar_aguardando(self, mensagem=""):
        """Conexão iniciada, janela da sessão ainda não localizada."""
        self.estado = "aguardando"
        self.botao_liberar.setVisible(False)
        self.fallback_titulo.setText(
            "Aguardando a janela da sessão…"
        )
        self.fallback_mensagem.setText(
            mensagem
            or "Assim que a tela do cliente abrir, ela aparece "
               "aqui dentro do Maxcast."
        )
        self.botao_trazer_frente.setEnabled(False)
        self.botao_trazer_frente.setToolTip(
            "A janela desta sessão ainda não foi localizada."
        )
        self.pilha.setCurrentWidget(self.fallback)
        self.rodape_label.setVisible(True)
        self.rodape_label.setText(
            "Aguardando autorização do cliente e a abertura da "
            "tela dele."
        )

    def mostrar_encaixe(self, container=None):
        """Mostra a área encaixada (container Linux ou área Windows)."""
        if container is not None and container is not self.container:
            if self.container is not None:
                self._encaixe_layout.removeWidget(self.container)
                self.container.setParent(None)
                self.container.deleteLater()
            self.container = container
            container.setParent(self.area_encaixe)
            self._encaixe_layout.addWidget(container)
        self.estado = "encaixada"
        self.botao_liberar.setVisible(True)
        self.pilha.setCurrentWidget(self.area_encaixe)
        # Tela remota usa o maximo vertical da aba: rodape
        # some enquanto encaixada (cada linha conta contra o
        # corte inferior relatado). A orientacao de escala
        # fica no tooltip do botao Janela separada.
        self.rodape_label.setVisible(False)
        self.botao_liberar.setToolTip(
            "Abrir a tela em janela separada sem encerrar a "
            "conexao (use se a imagem travar/congelar). "
            "Margem preta ou corte dentro do encaixe? Na "
            "barra do RustDesk, troque o modo de exibicao "
            "para ajustar/escalar a tela remota."
        )

    def mostrar_separada(self, mensagem="", pode_trazer=False):
        self.estado = "separada"
        self.botao_liberar.setVisible(False)
        self.fallback_titulo.setText(
            "Tela aberta em janela separada"
        )
        if mensagem:
            self.fallback_mensagem.setText(mensagem)
        self.botao_trazer_frente.setEnabled(bool(pode_trazer))
        self.botao_trazer_frente.setToolTip(
            "" if pode_trazer else
            "A janela desta sessão ainda não foi localizada."
        )
        self.pilha.setCurrentWidget(self.fallback)
        self.rodape_label.setVisible(True)
        self.rodape_label.setText(
            "Clique numa aba para trocar de cliente — nenhuma "
            "conexão é encerrada."
        )

    def definir_pode_encerrar(self, pode):
        pode = bool(pode) and not self._encerrando
        self.botao_encerrar.setEnabled(pode)
        self.botao_encerrar.setToolTip(
            "Encerrar esta sessão remota" if pode else
            "Encerrar fica disponível quando a janela desta "
            "sessão for localizada com segurança."
        )

    def marcar_encerrando(self):
        self._encerrando = True
        self.botao_encerrar.setText("Encerrando…")
        self.definir_pode_encerrar(False)

    def focar(self):
        if self.estado == "encaixada":
            # O foco real é da janela filha do RustDesk (dado
            # pelo gerenciador de janelas logo em seguida).
            # Dar foco Qt à área/container roubava o teclado
            # da tela remota.
            self.area_encaixe.clearFocus()
            if self.container is not None:
                self.container.clearFocus()
        else:
            self.botao_tentar_encaixar.setFocus()

    def _ao_clicar_area(self):
        callback = getattr(self, "ao_clicar_area", None)
        if callback is not None:
            callback(self.connection_id)

    def _ao_redimensionar_area(self):
        callback = getattr(self, "ao_redimensionar_area", None)
        if callback is not None:
            callback(self.connection_id)

    def atualizar_cronometro(self, agora=None):
        agora = agora or datetime.now()
        segundos = max(int((agora - self.inicio).total_seconds()), 0)
        horas, resto = divmod(segundos, 3600)
        minutos, seg = divmod(resto, 60)
        self.cronometro_label.setText(
            f"●  {horas:02d}:{minutos:02d}:{seg:02d}"
        )

    # -- tema ---------------------------------------------------------
    def atualizar_tema(self, cores):
        if cores:
            self.cores = cores
        c = self.cores
        if not c:
            return
        self.setStyleSheet(f"""
            #sessionPageName {{
                background: transparent; color: {c['text']};
                font-size: 15px; font-weight: 750;
            }}
            #sessionPageCode {{
                background: transparent; color: {c['muted']};
                font-size: 12px;
            }}
            #sessionPageTimer {{
                background: transparent; color: {c['green']};
                font-size: 13px; font-weight: 750;
            }}
            #sessionPageButton {{
                background-color: {c.get('surface_alt', c['surface'])};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 8px; padding: 10px 18px;
                font-weight: 650;
            }}
            #sessionPageButton:hover {{ border-color: {c['orange']}; }}
            #sessionPageButton:disabled {{ color: {c['muted']}; }}
            #sessionPageClose {{
                background: transparent; color: #F87171;
                border: 1px solid #7F1D1D;
                border-radius: 8px; padding: 9px 18px;
                font-weight: 700;
            }}
            #sessionPageClose:hover {{ border-color: #F87171; }}
            #sessionPageClose:disabled {{
                color: {c['muted']}; border-color: {c['border']};
            }}
            #remoteArea, #sessionFallback {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 10px;
            }}
            #sessionFallbackTitle {{
                background: transparent; color: {c['text']};
                font-size: 17px; font-weight: 750;
            }}
            #sessionFallbackText {{
                background: transparent; color: {c['muted']};
                font-size: 13px;
            }}
            #sessionPageFooter {{
                background: transparent; color: {c['muted']};
                font-size: 11px;
            }}
        """)
        self.area_encaixe.definir_fundo(c["window"])
        self.icone.atualizar_tema(c)
        self.icone_fallback.atualizar_tema(c)
