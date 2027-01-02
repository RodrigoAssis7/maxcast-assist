"""Tela do cliente do Maxcast Assist.

Versão simples do aplicativo, feita para o computador do cliente:
mostra o código deste dispositivo para o cliente informar ao técnico
da Maxcast, que conecta e faz as configurações remotamente.

Além do código, tem somente duas telas bem limitadas, pensadas para
clientes mais velhos não estragarem nada:

- Configurações: aparência, tamanho do texto e iniciar com o
  computador. Nada de caminho de executável, histórico, pasta de
  dados ou serviço — isso é exclusivo do aplicativo dos
  administradores (app/ui/main.py).
- Sobre e ajuda: como funciona o suporte, aviso de segurança do
  código e os canais oficiais da Maxcast.

O padrão visual é o mesmo do aplicativo principal: as cores vêm de
``THEMES``, a consulta do código reutiliza ``ConsultaIDThread`` e os
ícones de módulo são os de ``app.ui.icones_modulo``.

Como rodar, a partir da raiz do repositório, com a venv ativada:

    python -m app.ui.cliente
"""

import sys

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.client.autostart import (
    ARQUIVO_DESKTOP_CLIENTE,
    NOME_CLIENTE,
    comando_padrao,
    definir_iniciar_com_sistema,
)
from app.client.rustdesk import RustDesk
from app.data.configuracoes import Configuracoes
from app.ui.icones_modulo import IconeModulo
from app.ui.main import THEMES, ConsultaIDThread
from app.ui.sobre import TELEFONES_SUPORTE, URL_ATENDIMENTO, URL_SITE
from app.versao import VERSAO


class InterruptorCliente(QAbstractButton):
    """Toggle grande liga/desliga, fácil de acertar com o mouse."""

    def __init__(self, cores, parent=None):
        super().__init__(parent)
        self._cores = cores
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(78, 44)
        self.setAccessibleName("iniciar-com-computador")

    def atualizar_tema(self, cores):
        self._cores = cores
        self.update()

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        fundo = QColor(
            self._cores["orange"] if self.isChecked()
            else self._cores.get("toggle_off", self._cores["surface_alt"])
        )
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(fundo)
        pintor.drawRoundedRect(self.rect(), 22, 22)
        diametro = 36
        x = self.width() - diametro - 4 if self.isChecked() else 4
        pintor.setBrush(QColor("#FFFFFF"))
        pintor.drawEllipse(x, 4, diametro, diametro)


class JanelaCliente(QMainWindow):
    """Janela do cliente: meu código, configurações e sobre/ajuda."""

    # Largura máxima do conteúdo: mesmo maximizada, a coluna fica
    # centralizada e proporcional, sem esticar pela tela inteira.
    LARGURA_MAXIMA_CONTEUDO = 1020
    LARGURA_MAXIMA_CARTAO = 980

    PAGINA_CODIGO = 0
    PAGINA_CONFIGURACOES = 1
    PAGINA_SOBRE = 2

    def __init__(self, consultar_ao_abrir=True, configuracoes=None,
                 aplicar_autostart=None):
        super().__init__()

        if configuracoes is None:
            configuracoes = Configuracoes()
        elif not isinstance(configuracoes, Configuracoes):
            configuracoes = Configuracoes(configuracoes)
        self.config = configuracoes
        # Injetável para testes não tocarem no sistema de verdade.
        self._aplicar_autostart = (
            aplicar_autostart or self._aplicar_autostart_padrao
        )

        self.preferencia_tema = self.config.tema
        self.current_theme = self._resolver_tema(self.preferencia_tema)
        self.tamanho_texto = self.config.cliente_tamanho_texto
        self.consulta_id_thread = None
        self.codigo_atual = None
        self.status_estado = "consultando"
        self.pagina_atual = self.PAGINA_CODIGO
        self.icones = []

        self.setWindowTitle("Maxcast Assist")
        self.setMinimumSize(780, 660)
        self.resize(1020, 800)
        # Sempre abre ocupando a tela inteira (maximizado, com os
        # controles da janela visiveis): codigo e letras maiores
        # para o cliente, sem prender ninguem na tela.
        self.setWindowState(Qt.WindowState.WindowMaximized)

        self.build_interface()
        self._sincronizar_controles()
        self.apply_theme()
        self.mostrar_pagina(self.PAGINA_CODIGO)
        self._atualizar_status_configuracoes()

        if consultar_ao_abrir:
            self.consultar_codigo()

    # -- construção -------------------------------------------------
    def build_interface(self):
        root = QWidget()
        self.setCentralWidget(root)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(28, 22, 28, 18)
        layout.setSpacing(14)

        layout.addLayout(self._linha_centralizada(self.build_header()))
        layout.addLayout(self._linha_centralizada(self.build_navegacao()))

        self.paginas = QStackedWidget()
        self.paginas.setObjectName("paginasCliente")
        self.paginas.setMaximumWidth(self.LARGURA_MAXIMA_CONTEUDO)
        self.paginas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.paginas.addWidget(self._pagina_rolavel(self.build_pagina_codigo()))
        self.paginas.addWidget(
            self._pagina_com_voltar(self.build_pagina_configuracoes())
        )
        self.paginas.addWidget(
            self._pagina_com_voltar(self.build_pagina_sobre())
        )
        layout.addLayout(self._linha_centralizada(self.paginas), 1)

        rodape = QLabel("MAXCAST ASSIST  •  SUPORTE REMOTO")
        rodape.setObjectName("sidebarFooter")
        rodape.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(rodape)

    @staticmethod
    def _linha_centralizada(widget):
        linha = QHBoxLayout()
        linha.setContentsMargins(0, 0, 0, 0)
        linha.setSpacing(0)
        linha.addStretch(1)
        linha.addWidget(widget, 100)
        linha.addStretch(1)
        return linha

    @staticmethod
    def _pagina_rolavel(conteudo):
        # Com texto grande a página rola em vez de quebrar o layout.
        rolagem = QScrollArea()
        rolagem.setObjectName("rolagemCliente")
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QFrame.Shape.NoFrame)
        rolagem.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        conteudo.setObjectName("paginaCliente")
        rolagem.setWidget(conteudo)
        rolagem.viewport().setObjectName("viewportCliente")
        return rolagem

    def _pagina_com_voltar(self, conteudo):
        # O botão de voltar fica fixo abaixo da rolagem, sempre
        # visível mesmo com texto grande.
        pagina = QWidget()
        pagina.setObjectName("paginaCliente")
        layout = QVBoxLayout(pagina)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self._pagina_rolavel(conteudo), 1)
        layout.addWidget(self._botao_voltar())
        return pagina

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
        self.theme_button.setMinimumHeight(48)
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.clicked.connect(self.toggle_theme)
        header.addWidget(self.theme_button, alignment=Qt.AlignmentFlag.AlignTop)

        return self.cabecalho_container

    def build_navegacao(self):
        container = QWidget()
        container.setMaximumWidth(self.LARGURA_MAXIMA_CONTEUDO)
        container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        linha = QHBoxLayout(container)
        linha.setContentsMargins(0, 0, 0, 0)
        linha.setSpacing(12)

        self.botoes_navegacao = []
        grupo = QButtonGroup(self)
        grupo.setExclusive(True)
        itens = (
            ("codigo", "Meu código"),
            ("engrenagem", "Configurações"),
            ("ajuda", "Sobre e ajuda"),
        )
        for indice, (icone_tipo, rotulo) in enumerate(itens):
            botao = QPushButton()
            botao.setObjectName("navCliente")
            botao.setCheckable(True)
            botao.setMinimumHeight(62)
            botao.setCursor(Qt.CursorShape.PointingHandCursor)
            botao.setAccessibleName(rotulo)

            conteudo = QHBoxLayout(botao)
            conteudo.setContentsMargins(12, 6, 12, 6)
            conteudo.setSpacing(10)
            conteudo.addStretch()
            icone = IconeModulo(
                icone_tipo, THEMES[self.current_theme],
                tamanho=32, quadradinho=False,
            )
            icone.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
            )
            conteudo.addWidget(icone)
            texto = QLabel(rotulo)
            texto.setObjectName("navRotuloCliente")
            texto.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
            )
            conteudo.addWidget(texto)
            conteudo.addStretch()

            botao._icone = icone
            botao._rotulo = texto
            botao.clicked.connect(
                lambda _marcado=False, i=indice: self.mostrar_pagina(i)
            )
            grupo.addButton(botao, indice)
            self.botoes_navegacao.append(botao)
            linha.addWidget(botao, 1)

        return container

    # -- página: meu código -----------------------------------------
    def build_pagina_codigo(self):
        pagina = QWidget()
        layout = QVBoxLayout(pagina)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(0)
        layout.addStretch(1)
        layout.addLayout(
            self._linha_centralizada(self.build_codigo_panel())
        )
        layout.addStretch(1)
        return pagina

    def build_codigo_panel(self):
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setMaximumWidth(self.LARGURA_MAXIMA_CARTAO)
        panel.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.codigo_panel = panel

        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(40, 34, 40, 34)
        panel_layout.setSpacing(16)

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

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(8)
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
            "Informe este código ao técnico da Maxcast\n"
            "para iniciar o suporte."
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
        botoes.setSpacing(12)

        self.refresh_button = QPushButton("Atualizar código")
        self.refresh_button.setObjectName("secondaryButton")
        self.refresh_button.setMinimumHeight(56)
        self.refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_button.clicked.connect(self.consultar_codigo)
        botoes.addWidget(self.refresh_button, 1)

        self.copy_button = QPushButton("Copiar código")
        self.copy_button.setObjectName("primaryButton")
        self.copy_button.setMinimumHeight(56)
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(self.copiar_codigo)
        botoes.addWidget(self.copy_button, 1)

        panel_layout.addLayout(botoes)
        return panel

    # -- página: configurações limitadas ----------------------------
    def build_pagina_configuracoes(self):
        pagina = QWidget()
        layout = QVBoxLayout(pagina)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(14)

        # Aparência
        card, card_layout = self._card()
        self._cabecalho_card(
            card_layout, "aparencia", "Aparência",
            "Cor da tela do aplicativo.",
        )
        self.botoes_tema = self._opcoes(
            card_layout,
            (("escuro", "Escuro"), ("claro", "Claro"),
             ("sistema", "Sistema")),
            self.definir_preferencia_tema,
        )
        layout.addWidget(card)

        # Tamanho do texto + iniciar com o computador
        linha = QHBoxLayout()
        linha.setSpacing(14)

        card, card_layout = self._card()
        self._cabecalho_card(
            card_layout, "texto", "Tamanho do texto",
            "Letras maiores, mais fáceis de ler.",
        )
        self.botoes_texto = self._opcoes(
            card_layout,
            (("normal", "Normal"), ("grande", "Grande")),
            self.definir_tamanho_texto,
        )
        card_layout.addStretch()
        linha.addWidget(card, 1)

        card, card_layout = self._card()
        self._cabecalho_card(card_layout, "ligar", "Iniciar com o computador")
        linha_iniciar = QHBoxLayout()
        linha_iniciar.setSpacing(14)
        descricao = QLabel(
            "Abre o Maxcast Assist ao ligar o computador."
        )
        descricao.setObjectName("mutedText")
        descricao.setWordWrap(True)
        linha_iniciar.addWidget(descricao, 1)
        self.toggle_iniciar = InterruptorCliente(
            THEMES[self.current_theme]
        )
        self.toggle_iniciar.toggled.connect(self._iniciar_computador)
        linha_iniciar.addWidget(
            self.toggle_iniciar, alignment=Qt.AlignmentFlag.AlignVCenter
        )
        card_layout.addLayout(linha_iniciar)
        self.feedback_iniciar = QLabel("")
        self.feedback_iniciar.setObjectName("feedbackCliente")
        self.feedback_iniciar.setWordWrap(True)
        self.feedback_iniciar.setVisible(False)
        card_layout.addWidget(self.feedback_iniciar)
        card_layout.addStretch()
        linha.addWidget(card, 1)

        layout.addLayout(linha)

        # Status somente leitura
        card, card_layout = self._card()
        cabecalho = QHBoxLayout()
        cabecalho.setSpacing(14)
        icone = IconeModulo(
            "escudo", THEMES[self.current_theme], tamanho=48
        )
        self.icones.append(icone)
        cabecalho.addWidget(icone, alignment=Qt.AlignmentFlag.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(3)
        self.status_config_titulo = QLabel("Consultando seu código...")
        self.status_config_titulo.setObjectName("tituloSecaoCliente")
        textos.addWidget(self.status_config_titulo)
        linha_status = QHBoxLayout()
        linha_status.setSpacing(8)
        self.status_config_dot = QLabel("●")
        self.status_config_dot.setObjectName("statusDot")
        linha_status.addWidget(self.status_config_dot)
        self.status_config_descricao = QLabel("Aguarde um instante.")
        self.status_config_descricao.setObjectName("mutedText")
        self.status_config_descricao.setWordWrap(True)
        linha_status.addWidget(self.status_config_descricao, 1)
        textos.addLayout(linha_status)
        cabecalho.addLayout(textos, 1)
        card_layout.addLayout(cabecalho)
        layout.addWidget(card)

        frase = QLabel(
            "Outras configurações são feitas pela equipe da Maxcast."
        )
        frase.setObjectName("fraseEquipeCliente")
        frase.setAlignment(Qt.AlignmentFlag.AlignCenter)
        frase.setWordWrap(True)
        layout.addWidget(frase)
        layout.addStretch()
        return pagina

    # -- página: sobre e ajuda ---------------------------------------
    def build_pagina_sobre(self):
        pagina = QWidget()
        layout = QVBoxLayout(pagina)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(14)

        colunas = QHBoxLayout()
        colunas.setSpacing(14)

        esquerda = QVBoxLayout()
        esquerda.setSpacing(14)

        card, card_layout = self._card(compacto=True)
        cabecalho = QHBoxLayout()
        cabecalho.setSpacing(14)
        icone = IconeModulo("radio", THEMES[self.current_theme], tamanho=48)
        self.icones.append(icone)
        cabecalho.addWidget(icone, alignment=Qt.AlignmentFlag.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(3)
        self.marca_sobre_label = QLabel()
        self.marca_sobre_label.setObjectName("tituloMarcaCliente")
        textos.addWidget(self.marca_sobre_label)
        versao = QLabel(f"Versão {VERSAO}")
        versao.setObjectName("mutedText")
        textos.addWidget(versao)
        cabecalho.addLayout(textos, 1)
        card_layout.addLayout(cabecalho)
        resumo = QLabel(
            "A Maxcast ajuda você a ter sua web rádio no ar, "
            "com transmissão ao vivo e Auto DJ."
        )
        resumo.setObjectName("textoCliente")
        resumo.setWordWrap(True)
        card_layout.addWidget(resumo)
        esquerda.addWidget(card)

        card, card_layout = self._card(compacto=True)
        self._cabecalho_card(card_layout, "lista", "Como funciona o suporte")
        passos = (
            "1. Informe o código da tela inicial ao técnico da Maxcast.",
            "2. O técnico entra no seu computador somente com a sua permissão.",
            "3. Você acompanha tudo na tela.",
        )
        for passo in passos:
            rotulo = QLabel(passo)
            rotulo.setObjectName("textoCliente")
            rotulo.setWordWrap(True)
            card_layout.addWidget(rotulo)
        esquerda.addWidget(card)

        card, card_layout = self._card(aviso=True, compacto=True)
        self._cabecalho_card(card_layout, "escudo", "Cuidado com o seu código")
        aviso = QLabel(
            "Informe o código somente para a equipe da Maxcast. "
            "Nunca passe para desconhecidos."
        )
        aviso.setObjectName("textoCliente")
        aviso.setWordWrap(True)
        card_layout.addWidget(aviso)
        esquerda.addWidget(card)
        esquerda.addStretch()
        colunas.addLayout(esquerda, 11)

        card, card_layout = self._card(compacto=True)
        self._cabecalho_card(
            card_layout, "ajuda", "Precisa de ajuda?",
            "Fale com a equipe da Maxcast.",
        )
        self.botao_atendimento = QPushButton("Abrir atendimento online")
        self.botao_atendimento.setObjectName("primaryButton")
        self.botao_atendimento.setMinimumHeight(58)
        self.botao_atendimento.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_atendimento.clicked.connect(self.abrir_atendimento)
        card_layout.addWidget(self.botao_atendimento)

        horario = QLabel("Segunda a sexta, das 8h às 18h")
        horario.setObjectName("mutedText")
        horario.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(horario)

        grade = QGridLayout()
        grade.setSpacing(10)
        self.botoes_telefone = []
        for indice, telefone in enumerate(TELEFONES_SUPORTE):
            botao = QPushButton(telefone)
            botao.setObjectName("telefoneCliente")
            botao.setMinimumHeight(50)
            botao.setCursor(Qt.CursorShape.PointingHandCursor)
            botao.setToolTip("Clique para copiar o telefone")
            botao.clicked.connect(
                lambda _marcado=False, t=telefone: self.copiar_telefone(t)
            )
            self.botoes_telefone.append(botao)
            grade.addWidget(botao, indice // 2, indice % 2)
        card_layout.addLayout(grade)

        self.feedback_telefone = QLabel("")
        self.feedback_telefone.setObjectName("feedbackCliente")
        self.feedback_telefone.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.feedback_telefone.setVisible(False)
        card_layout.addWidget(self.feedback_telefone)

        self.botao_site = QPushButton("Site: maxcast.com.br")
        self.botao_site.setObjectName("linkCliente")
        self.botao_site.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_site.clicked.connect(self.abrir_site)
        card_layout.addWidget(self.botao_site)
        card_layout.addStretch()
        colunas.addWidget(card, 10)

        layout.addLayout(colunas)
        layout.addStretch()
        return pagina

    # -- peças reutilizáveis -----------------------------------------
    def _card(self, aviso=False, compacto=False):
        card = QFrame()
        card.setObjectName("panelAviso" if aviso else "panel")
        layout = QVBoxLayout(card)
        if compacto:
            layout.setContentsMargins(20, 14, 20, 14)
            layout.setSpacing(9)
        else:
            layout.setContentsMargins(22, 18, 22, 18)
            layout.setSpacing(12)
        return card, layout

    def _cabecalho_card(self, layout, icone_tipo, titulo, descricao=None):
        linha = QHBoxLayout()
        linha.setSpacing(14)
        icone = IconeModulo(icone_tipo, THEMES[self.current_theme], tamanho=48)
        self.icones.append(icone)
        linha.addWidget(icone, alignment=Qt.AlignmentFlag.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(3)
        rotulo = QLabel(titulo)
        rotulo.setObjectName("tituloSecaoCliente")
        rotulo.setWordWrap(True)
        textos.addWidget(rotulo)
        if descricao:
            desc = QLabel(descricao)
            desc.setObjectName("mutedText")
            desc.setWordWrap(True)
            textos.addWidget(desc)
        linha.addLayout(textos, 1)
        layout.addLayout(linha)
        return rotulo

    def _opcoes(self, layout, valores_rotulos, ao_escolher):
        linha = QHBoxLayout()
        linha.setSpacing(10)
        botoes = {}
        grupo = QButtonGroup(self)
        grupo.setExclusive(True)
        for valor, rotulo in valores_rotulos:
            botao = QPushButton(rotulo)
            botao.setObjectName("opcaoCliente")
            botao.setCheckable(True)
            botao.setMinimumHeight(54)
            botao.setCursor(Qt.CursorShape.PointingHandCursor)
            botao.clicked.connect(
                lambda _marcado=False, v=valor: ao_escolher(v)
            )
            grupo.addButton(botao)
            botoes[valor] = botao
            linha.addWidget(botao, 1)
        layout.addLayout(linha)
        return botoes

    def _botao_voltar(self):
        botao = QPushButton("Voltar ao meu código")
        botao.setObjectName("botaoVoltarCliente")
        botao.setMinimumHeight(62)
        botao.setCursor(Qt.CursorShape.PointingHandCursor)
        botao.clicked.connect(
            lambda: self.mostrar_pagina(self.PAGINA_CODIGO)
        )
        return botao

    # -- navegação ----------------------------------------------------
    def mostrar_pagina(self, indice):
        self.pagina_atual = indice
        self.paginas.setCurrentIndex(indice)
        for i, botao in enumerate(self.botoes_navegacao):
            botao.setChecked(i == indice)
        self._atualizar_navegacao()

    def _atualizar_navegacao(self):
        cores = THEMES[self.current_theme]
        for i, botao in enumerate(self.botoes_navegacao):
            ativa = i == self.pagina_atual
            cores_icone = (
                dict(cores, orange="#FFFFFF", green="#FFFFFF")
                if ativa else cores
            )
            botao._icone.atualizar_tema(cores_icone)
            botao._rotulo.setStyleSheet(
                "background: transparent; color: "
                + ("#FFFFFF" if ativa else cores["text"])
                + ";"
            )

    # -- código -------------------------------------------------------
    def consultar_codigo(self):
        if (
            self.consulta_id_thread is not None
            and self.consulta_id_thread.isRunning()
        ):
            return

        self.codigo_atual = None
        self.codigo_label.setText("...")
        self.status_estado = "consultando"
        self.status_label.setText("Preparando a conexão deste computador...")
        self.atualizar_status_dot()
        self._atualizar_status_configuracoes()
        self.copy_button.setEnabled(False)
        self.refresh_button.setEnabled(False)

        self.consulta_id_thread = ConsultaIDThread(
            self, preparar_host=True)
        self.consulta_id_thread.sucesso.connect(self.atualizar_codigo)
        self.consulta_id_thread.falha.connect(self.falha_codigo)
        self.consulta_id_thread.finished.connect(
            lambda: self.refresh_button.setEnabled(True)
        )
        self.consulta_id_thread.start()
        # Vigia: preparando nunca pode ser infinito. Se a
        # consulta travar (host/servico), erro claro e botao
        # liberado em 30s, mesmo com a thread ainda viva.
        geracao = getattr(self, "_consulta_geracao", 0) + 1
        self._consulta_geracao = geracao
        QTimer.singleShot(
            30000, lambda: self._consulta_expirou(geracao))

    def _consulta_expirou(self, geracao):
        if geracao != getattr(self, "_consulta_geracao", None):
            return
        if self.status_estado != "consultando":
            return
        self.falha_codigo(
            "A preparação demorou demais neste computador. "
            "Feche o RustDesk (ícone perto do relógio), "
            "abra o Maxcast Assist de novo e, se continuar, "
            "rode o instalador uma vez como administrador "
            "(botão direito).")

    def atualizar_codigo(self, identificador):
        self._consulta_geracao = getattr(self, "_consulta_geracao", 0) + 1
        self.codigo_atual = identificador
        self.codigo_label.setText(identificador)
        self.status_estado = "pronto"
        aviso = getattr(RustDesk, "aviso_host", None)
        self.status_label.setText(
            aviso or (
                "Pronto para o suporte: conexão ativa neste "
                "computador, aguardando o técnico."))
        self.atualizar_status_dot()
        self._atualizar_status_configuracoes()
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
        self._atualizar_status_configuracoes()
        self.copy_button.setEnabled(False)
        self.refresh_button.setEnabled(True)

    def copiar_codigo(self):
        if not self.codigo_atual or not RustDesk.validar_id(self.codigo_atual):
            return

        QApplication.clipboard().setText(self.codigo_atual)
        self.status_label.setText("Código copiado. Informe-o ao técnico da Maxcast.")
        self.copy_button.setText("Código copiado!")
        QTimer.singleShot(2000, lambda: self.copy_button.setText("Copiar código"))

    def _atualizar_status_configuracoes(self):
        if not hasattr(self, "status_config_titulo"):
            return
        textos = {
            "pronto": (
                "Pronto para receber suporte",
                "Seu código está na tela inicial.",
            ),
            "consultando": (
                "Consultando seu código...",
                "Aguarde um instante.",
            ),
            "indisponivel": (
                "Código indisponível no momento",
                "Toque em “Meu código” e depois em “Atualizar código” "
                "para tentar novamente. Se continuar assim, fale com a "
                "equipe da Maxcast.",
            ),
        }
        titulo, descricao = textos.get(
            self.status_estado, textos["consultando"]
        )
        self.status_config_titulo.setText(titulo)
        self.status_config_descricao.setText(descricao)
        self.atualizar_status_dot()

    def atualizar_status_dot(self):
        c = THEMES[self.current_theme]
        cores = {
            "consultando": c["orange"],
            "pronto": c["green"],
            "indisponivel": c["muted"],
        }
        cor = cores.get(self.status_estado, c["muted"])
        estilo = f"background: transparent; color: {cor}; font-size: 13px;"
        if hasattr(self, "status_dot"):
            self.status_dot.setStyleSheet(estilo)
        if hasattr(self, "status_config_dot"):
            self.status_config_dot.setStyleSheet(estilo)

    # -- configurações --------------------------------------------------
    def _sincronizar_controles(self):
        for valor, botao in self.botoes_tema.items():
            botao.setChecked(valor == self.preferencia_tema)
        for valor, botao in self.botoes_texto.items():
            botao.setChecked(valor == self.tamanho_texto)
        self.toggle_iniciar.blockSignals(True)
        self.toggle_iniciar.setChecked(
            bool(self.config.cliente_iniciar_com_sistema)
        )
        self.toggle_iniciar.blockSignals(False)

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
        self._sincronizar_controles()
        self.apply_theme()

    def toggle_theme(self):
        self.definir_preferencia_tema(
            "claro" if self.current_theme == "dark" else "escuro"
        )

    def definir_tamanho_texto(self, tamanho):
        self.tamanho_texto = tamanho
        self.config.atualizar(cliente_tamanho_texto=tamanho)
        self._sincronizar_controles()
        self.apply_theme()
        if tamanho == "grande" and not self.isMaximized() \
                and self.height() < 880:
            # Dá mais altura para as letras maiores; o que não couber
            # rola dentro da página.
            self.resize(self.width(), 880)

    def _aplicar_autostart_padrao(self, ativo):
        comando, pasta = comando_padrao("app.ui.cliente")
        return definir_iniciar_com_sistema(
            ativo,
            comando=comando,
            diretorio_trabalho=pasta,
            nome=NOME_CLIENTE,
            arquivo_desktop=ARQUIVO_DESKTOP_CLIENTE,
            comentario="Suporte remoto da Maxcast",
        )

    def _iniciar_computador(self, ativo):
        try:
            self._aplicar_autostart(bool(ativo))
        except (RuntimeError, OSError):
            # Reverte o interruptor: nada foi aplicado de verdade.
            self.toggle_iniciar.blockSignals(True)
            self.toggle_iniciar.setChecked(not ativo)
            self.toggle_iniciar.blockSignals(False)
            self.feedback_iniciar.setText(
                "Não foi possível mudar isso neste computador. "
                "Fale com a equipe da Maxcast."
            )
            self.feedback_iniciar.setVisible(True)
            return
        self.config.atualizar(cliente_iniciar_com_sistema=bool(ativo))
        self.feedback_iniciar.setText(
            "Pronto! O Maxcast Assist vai abrir ao ligar o computador."
            if ativo else
            "Pronto! O Maxcast Assist não vai abrir sozinho."
        )
        self.feedback_iniciar.setVisible(True)

    # -- sobre e ajuda --------------------------------------------------
    def abrir_atendimento(self):
        QDesktopServices.openUrl(QUrl(URL_ATENDIMENTO))

    def abrir_site(self):
        QDesktopServices.openUrl(QUrl(URL_SITE))

    def copiar_telefone(self, telefone):
        QApplication.clipboard().setText(telefone)
        self.feedback_telefone.setText(f"Telefone copiado: {telefone}")
        self.feedback_telefone.setVisible(True)

    # -- tema -------------------------------------------------------------
    def apply_theme(self):
        c = THEMES[self.current_theme]
        escuro = self.current_theme == "dark"
        escala = 1.28 if self.tamanho_texto == "grande" else 1.0

        def px(base):
            return f"{base * escala:.1f}px"

        botao_fundo = c["surface_alt"] if escuro else c["input"]
        aviso_fundo = "#3A2A12" if escuro else "#FFF3E0"
        aviso_borda = "#8A6420" if escuro else "#F0C98A"

        # Mesmo wordmark do aplicativo principal; "CAST" acompanha a
        # cor do texto para continuar legível no tema claro.
        marca = (
            f'<span style="color:{c["orange"]}">MAX</span>'
            f'<span style="color:{c["text"]}">CAST</span>'
        )
        self.brand_label.setText(marca)
        self.marca_sobre_label.setText(
            marca + f'<span style="color:{c["text"]}"> ASSIST</span>'
        )

        for icone in self.icones:
            icone.atualizar_tema(c)
        self.toggle_iniciar.atualizar_tema(c)

        self.setStyleSheet(f"""
            QMainWindow, QWidget {{
                background-color: {c['window']};
                color: {c['text']};
                font-family: "Inter", "Segoe UI", sans-serif;
                font-size: {px(15)};
            }}

            #paginaCliente, #viewportCliente, #rolagemCliente,
            #paginasCliente {{
                background-color: transparent;
            }}

            #brand {{
                background: transparent;
                font-size: 27px;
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
                font-size: {px(11)};
                font-weight: 700;
                letter-spacing: 2px;
            }}

            #panel {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 14px;
            }}

            #panelAviso {{
                background-color: {aviso_fundo};
                border: 1px solid {aviso_borda};
                border-radius: 14px;
            }}

            #codigoCliente {{
                background: transparent;
                font-size: {px(74)};
                font-weight: 800;
                letter-spacing: 3px;
            }}

            #tituloSecaoCliente {{
                background: transparent;
                font-size: {px(22)};
                font-weight: 800;
            }}

            #tituloMarcaCliente {{
                background: transparent;
                font-size: {px(24)};
                font-weight: 800;
                letter-spacing: 1px;
            }}

            #mutedText, #fraseEquipeCliente {{
                background: transparent;
                color: {c['muted']};
                font-size: {px(15)};
            }}

            #textoCliente {{
                background: transparent;
                font-size: {px(15.5)};
            }}

            #feedbackCliente {{
                background: transparent;
                color: {c['green']};
                font-size: {px(14.5)};
                font-weight: 700;
            }}

            #divider {{
                background-color: {c['border']};
                border: none;
                max-height: 1px;
            }}

            #navCliente {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 12px;
                padding: 10px 14px;
            }}

            #navCliente:hover {{
                background-color: {c['surface_alt']};
            }}

            #navCliente:checked {{
                background-color: {c['orange']};
                border: 1px solid {c['orange']};
            }}

            #navCliente:checked:hover {{
                background-color: #D97720;
            }}

            #navRotuloCliente {{
                background: transparent;
                font-size: {px(17)};
                font-weight: 700;
            }}

            #opcaoCliente {{
                background-color: {botao_fundo};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 10px;
                padding: 12px 16px;
                font-size: {px(16)};
                font-weight: 700;
            }}

            #opcaoCliente:hover {{
                background-color: {c['surface_alt']};
            }}

            #opcaoCliente:checked {{
                background-color: {c['orange']};
                border: 1px solid {c['orange']};
                color: #FFFFFF;
            }}

            #opcaoCliente:checked:hover {{
                background-color: #D97720;
            }}

            #primaryButton, #botaoVoltarCliente {{
                background-color: {c['orange']};
                color: #FFFFFF;
                border: none;
                border-radius: 10px;
                padding: 14px 18px;
                font-size: {px(16)};
                font-weight: 700;
            }}

            #botaoVoltarCliente {{
                font-size: {px(18)};
            }}

            #primaryButton:hover, #botaoVoltarCliente:hover {{
                background-color: #D97720;
            }}

            #primaryButton:disabled {{
                background-color: {c['surface_alt']};
                color: {c['muted']};
            }}

            #secondaryButton {{
                background-color: {botao_fundo};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 10px;
                padding: 11px 16px;
                font-size: {px(15)};
                font-weight: 700;
            }}

            #secondaryButton:hover {{
                background-color: {c['surface_alt']};
            }}

            #secondaryButton:disabled {{
                color: {c['muted']};
            }}

            #telefoneCliente {{
                background-color: {c['activity_card'] if not escuro else botao_fundo};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 10px;
                padding: 13px 10px;
                font-size: {px(16)};
                font-weight: 700;
            }}

            #telefoneCliente:hover {{
                background-color: {c['surface_alt']};
            }}

            #linkCliente {{
                background: transparent;
                color: {c['orange']};
                border: none;
                padding: 8px;
                font-size: {px(15.5)};
                font-weight: 700;
            }}

            #linkCliente:hover {{
                text-decoration: underline;
            }}

            QScrollBar:vertical {{
                background: transparent;
                width: 10px;
                margin: 2px;
            }}

            QScrollBar::handle:vertical {{
                background: {c['border']};
                border-radius: 5px;
                min-height: 40px;
            }}

            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{
                height: 0;
            }}
        """)

        self.theme_button.setText(
            "☀  Tema claro" if escuro else "☾  Tema escuro"
        )
        self._atualizar_navegacao()
        self.atualizar_status_dot()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Maxcast Assist")
    app.setApplicationVersion(VERSAO)

    janela = JanelaCliente()
    janela.showMaximized()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
