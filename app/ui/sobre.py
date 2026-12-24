"""Página Sobre do Maxcast Assist.

Layout fiel à prévia aprovada: cabeçalho da marca, cards sobre a
Maxcast e sobre o aplicativo, e os canais oficiais de suporte
(informações do site maxcast.com.br). Os botões abrem os links de
verdade no navegador; clicar num telefone copia o número.
"""

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.ui.icones_modulo import IconeModulo
from app.versao import VERSAO

URL_SITE = "https://maxcast.com.br/"
URL_ATENDIMENTO = "https://maxcast.com.br/atendimento"
URL_PERGUNTAS_FREQUENTES = "https://maxcast.com.br/perguntas-frequentes/"

TELEFONES_SUPORTE = (
    "(11) 2626-7317",
    "(21) 3005-4019",
    "(31) 2626-4315",
    "(51) 2626-1252",
    "(61) 2626-1537",
    "(71) 2626-2789",
)


class PaginaSobre(QWidget):
    def __init__(self, cores):
        super().__init__()
        self._cores = cores
        self._icones_cards = []
        self._montar()
        self.atualizar_tema(cores)

    # -- construção -------------------------------------------------
    def _montar(self):
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QFrame.Shape.NoFrame)
        rolagem.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        conteudo = QWidget()
        coluna = QVBoxLayout(conteudo)
        coluna.setContentsMargins(0, 4, 4, 0)
        coluna.setSpacing(14)

        coluna.addWidget(self._card_marca())

        colunas = QHBoxLayout()
        colunas.setSpacing(16)

        esquerda = QVBoxLayout()
        esquerda.setSpacing(13)
        esquerda.addWidget(self._card_maxcast())
        esquerda.addWidget(self._card_aplicativo())
        esquerda.addStretch()

        direita = QVBoxLayout()
        direita.setSpacing(13)
        direita.addWidget(self._card_ajuda())
        direita.addStretch()

        colunas.addLayout(esquerda, 1)
        colunas.addLayout(direita, 1)
        coluna.addLayout(colunas)

        rodape = QLabel("© 2026 Maxcast  •  Uso interno da equipe técnica")
        rodape.setObjectName("sobreMuted")
        rodape.setAlignment(Qt.AlignmentFlag.AlignCenter)
        coluna.addWidget(rodape)
        coluna.addStretch()

        rolagem.setWidget(conteudo)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(rolagem, 1)

    def _card(self, titulo=None, descricao=None, icone=None):
        card = QFrame()
        card.setObjectName("sobreCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 15, 22, 15)
        layout.setSpacing(8)
        if titulo is not None:
            cabecalho = QHBoxLayout()
            cabecalho.setSpacing(14)
            if icone:
                icone_widget = IconeModulo(icone, self._cores)
                self._icones_cards.append(icone_widget)
                cabecalho.addWidget(
                    icone_widget, 0, Qt.AlignmentFlag.AlignVCenter
                )
            else:
                barra = QFrame()
                barra.setObjectName("sobreBarra")
                barra.setFixedWidth(4)
                cabecalho.addWidget(barra)
            textos = QVBoxLayout()
            textos.setSpacing(2)
            rotulo = QLabel(titulo)
            rotulo.setObjectName("sobreTitulo")
            textos.addWidget(rotulo)
            if descricao:
                sub = QLabel(descricao)
                sub.setObjectName("sobreMuted")
                sub.setWordWrap(True)
                textos.addWidget(sub)
            cabecalho.addLayout(textos, 1)
            layout.addLayout(cabecalho)
        return card, layout

    def _card_marca(self):
        card, layout = self._card()
        layout.setSpacing(4)

        linha = QHBoxLayout()
        linha.setSpacing(10)
        self.marca_label = QLabel()
        self.marca_label.setObjectName("sobreMarca")
        linha.addWidget(self.marca_label)
        linha.addStretch()

        for texto in ("Protótipo", f"Versão {VERSAO} — protótipo interno"):
            pill = QLabel(texto)
            pill.setObjectName("sobrePill")
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            linha.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(linha)

        linha_baixo = QHBoxLayout()
        subtitulo = QLabel(
            "Suporte remoto da Maxcast para a equipe técnica."
        )
        subtitulo.setObjectName("sobreSubtitulo")
        linha_baixo.addWidget(subtitulo)
        linha_baixo.addStretch()
        site = QLabel("maxcast.com.br")
        site.setObjectName("sobreMuted")
        linha_baixo.addWidget(site)
        layout.addLayout(linha_baixo)
        return card

    def _card_maxcast(self):
        card, layout = self._card(
            "Sobre a Maxcast", "A plataforma por trás deste aplicativo.",
            icone="radio",
        )
        texto = QLabel(
            "A Maxcast é uma plataforma para criar sua web rádio: "
            "transmissão ao vivo ou programada com Auto DJ, site "
            "administrável, programetes, vinhetas e aplicativo — a "
            "rádio fica online em poucos minutos, só com um "
            "computador e internet."
        )
        texto.setWordWrap(True)
        layout.addWidget(texto)
        complemento = QLabel(
            "O Maxcast Assist é a ferramenta interna que a equipe usa "
            "para atender e configurar os computadores dos clientes."
        )
        complemento.setWordWrap(True)
        layout.addWidget(complemento)
        return card

    def _card_aplicativo(self):
        card, layout = self._card(
            "Este aplicativo", "O que o Maxcast Assist faz pela equipe.",
            icone="aplicativo",
        )
        itens = (
            (
                "Conectar pelo código do cliente",
                "O cliente informa o código da tela dele e o técnico "
                "entra com controle de mouse e teclado.",
            ),
            (
                "Várias sessões ao mesmo tempo",
                "Abas no topo para alternar entre conexões sem "
                "desconectar nenhuma.",
            ),
            (
                "Atendimentos registrados",
                "Histórico com aparelho, sistema, horários e duração "
                "de cada suporte.",
            ),
        )
        for titulo, descricao in itens:
            item_titulo = QLabel()
            item_titulo.setObjectName("sobreItemTitulo")
            item_titulo.setText(titulo)
            # Pontinho verde desenhado via rich text no tema.
            item_titulo.setProperty("titulo_item", titulo)
            layout.addWidget(item_titulo)
            item_texto = QLabel(descricao)
            item_texto.setObjectName("sobreMuted")
            item_texto.setWordWrap(True)
            item_texto.setContentsMargins(16, 0, 0, 2)
            layout.addWidget(item_texto)
        self._itens_aplicativo = layout

        linha = QHBoxLayout()
        self.botao_site = QPushButton("Visitar maxcast.com.br")
        self.botao_site.setObjectName("sobreBotao")
        self.botao_site.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_site.clicked.connect(
            lambda: self._abrir_url(URL_SITE)
        )
        linha.addWidget(self.botao_site)
        linha.addStretch()
        nota = QLabel("Uso interno da equipe Maxcast")
        nota.setObjectName("sobreMuted")
        linha.addWidget(nota)
        layout.addLayout(linha)
        return card

    def _card_ajuda(self):
        card, layout = self._card(
            "Precisa de ajuda?", "Canais oficiais de suporte da Maxcast.",
            icone="ajuda",
        )

        linha_botoes = QHBoxLayout()
        linha_botoes.setSpacing(10)
        self.botao_atendimento = QPushButton("Abrir atendimento online")
        self.botao_atendimento.setObjectName("sobreBotaoPrimario")
        self.botao_atendimento.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_atendimento.clicked.connect(
            lambda: self._abrir_url(URL_ATENDIMENTO)
        )
        linha_botoes.addWidget(self.botao_atendimento)

        self.botao_perguntas = QPushButton("Perguntas frequentes")
        self.botao_perguntas.setObjectName("sobreBotao")
        self.botao_perguntas.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_perguntas.clicked.connect(
            lambda: self._abrir_url(URL_PERGUNTAS_FREQUENTES)
        )
        linha_botoes.addWidget(self.botao_perguntas)
        linha_botoes.addStretch()
        layout.addLayout(linha_botoes)

        horario = QLabel(
            "Suporte por telefone, chamados (ticket) ou chat, de "
            "segunda a sexta, das 8h às 18h."
        )
        horario.setWordWrap(True)
        layout.addWidget(horario)

        divisor = QFrame()
        divisor.setObjectName("sobreDivisor")
        divisor.setFixedHeight(1)
        layout.addWidget(divisor)

        rotulo_telefones = QLabel("Telefones de suporte")
        rotulo_telefones.setObjectName("sobreMuted")
        layout.addWidget(rotulo_telefones)

        grade = QGridLayout()
        grade.setSpacing(10)
        self.botoes_telefone = []
        for indice, telefone in enumerate(TELEFONES_SUPORTE):
            botao = QPushButton(telefone)
            botao.setObjectName("sobreTelefone")
            botao.setCursor(Qt.CursorShape.PointingHandCursor)
            botao.setToolTip("Clique para copiar o telefone")
            botao.clicked.connect(
                lambda _=False, t=telefone: self._copiar_telefone(t)
            )
            grade.addWidget(botao, indice // 2, indice % 2)
            self.botoes_telefone.append(botao)
        layout.addLayout(grade)

        self.feedback_telefone = QLabel(
            "Clique em um telefone para copiá-lo."
        )
        self.feedback_telefone.setObjectName("sobreMuted")
        layout.addWidget(self.feedback_telefone)

        linha_links = QHBoxLayout()
        coluna_link = QVBoxLayout()
        coluna_link.setSpacing(2)
        rotulo_online = QLabel("Atendimento online")
        rotulo_online.setObjectName("sobreMuted")
        coluna_link.addWidget(rotulo_online)
        self.link_atendimento = QLabel("maxcast.com.br/atendimento")
        self.link_atendimento.setObjectName("sobreLink")
        self.link_atendimento.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.link_atendimento.linkActivated.connect(self._abrir_url)
        coluna_link.addWidget(self.link_atendimento)
        linha_links.addLayout(coluna_link)
        linha_links.addStretch()
        site = QLabel("Site: maxcast.com.br")
        site.setObjectName("sobreMuted")
        linha_links.addWidget(
            site, 0, Qt.AlignmentFlag.AlignBottom
        )
        layout.addLayout(linha_links)
        return card

    # -- ações --------------------------------------------------------
    def _abrir_url(self, url):
        QDesktopServices.openUrl(QUrl(url))

    def _copiar_telefone(self, telefone):
        QApplication.clipboard().setText(telefone)
        self.feedback_telefone.setText(f"Telefone {telefone} copiado.")

    # -- tema -----------------------------------------------------------
    def atualizar_tema(self, cores):
        self._cores = cores
        c = cores
        self.marca_label.setText(
            f'<span style="color:{c["orange"]}">MAX</span>'
            f'<span style="color:{c["text"]}">CAST</span>'
            f'<span style="color:{c["muted"]}; font-size:16px;'
            f' letter-spacing:5px;">  ASSIST</span>'
        )
        self.link_atendimento.setText(
            f'<a href="{URL_ATENDIMENTO}" '
            f'style="color:{c["blue"]}; text-decoration:none;">'
            "maxcast.com.br/atendimento</a>"
        )
        for rotulo in self.findChildren(QLabel, "sobreItemTitulo"):
            titulo = rotulo.property("titulo_item") or rotulo.text()
            rotulo.setText(
                f'<span style="color:{c["green"]}">●</span>&nbsp;&nbsp;'
                f"{titulo}"
            )
        self.setStyleSheet(f"""
            QLabel {{ background: transparent; }}
            #sobreCard {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 10px;
            }}
            #sobreBarra {{ background-color: {c['orange']};
                           border-radius: 2px; }}
            #sobreTitulo {{ background: transparent; font-size: 16px;
                            font-weight: 700; }}
            #sobreMarca {{ background: transparent; font-size: 30px;
                           font-weight: 800; letter-spacing: 1px; }}
            #sobreSubtitulo {{ background: transparent;
                               color: {c['muted']}; font-size: 14px; }}
            #sobreMuted {{ background: transparent;
                           color: {c['muted']}; }}
            #sobreItemTitulo {{ background: transparent;
                                font-weight: 650; }}
            #sobrePill {{
                background: transparent; color: {c['orange']};
                border: 1px solid {c['orange']}; border-radius: 11px;
                padding: 4px 12px; font-size: 11px; font-weight: 650;
            }}
            #sobreDivisor {{ background-color: {c['border']};
                             border: none; }}
            #sobreBotao {{
                background-color: {c.get('input', c['surface_alt'])};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 7px; padding: 10px 16px; font-weight: 600;
            }}
            #sobreBotao:hover {{ border-color: {c['orange']}; }}
            #sobreBotaoPrimario {{
                background-color: {c['orange']}; color: #FFFFFF;
                border: none; border-radius: 7px;
                padding: 10px 16px; font-weight: 700;
            }}
            #sobreBotaoPrimario:hover {{ background-color: #D97720; }}
            #sobreTelefone {{
                background-color: {c['input']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 7px; padding: 10px 12px;
                font-weight: 600; letter-spacing: 1px;
            }}
            #sobreTelefone:hover {{ border-color: {c['orange']}; }}
            #sobreLink {{ background: transparent; }}
            #sobreLink a {{ color: {c['blue']}; text-decoration: none; }}
        """)
        for icone in getattr(self, "_icones_cards", []):
            icone.atualizar_tema(cores)
