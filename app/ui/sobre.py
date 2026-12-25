"""Página Sobre do Maxcast Assist para a equipe técnica.

Layout fiel à prévia aprovada pelos funcionários: cabeçalho da
marca com resumo da Maxcast, Este aplicativo, Diagnóstico rápido
real, Boas práticas e Canais da Maxcast. Os botões abrem os links
de verdade; clicar num telefone copia o número; o diagnóstico pode
ser copiado para colar num chamado interno (sem código de cliente
nem segredos).
"""

import platform
from pathlib import Path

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
    def __init__(self, cores, servico_ativo=None, pasta_dados=None,
                 rustdesk_status=None, servico_detalhe=None):
        super().__init__()
        self._cores = cores
        self._servico_ativo = servico_ativo or (lambda: False)
        self._pasta_dados = (
            Path(pasta_dados) if pasta_dados else None
        )
        # Callable devolvendo (ok, mensagem), como
        # RustDesk.validar_executavel; sem ele, status desconhecido.
        self._rustdesk_status = rustdesk_status
        # Detalhe técnico do monitoramento (só para o texto
        # copiado de suporte, nunca para as telas do dia a dia).
        self._servico_detalhe = servico_detalhe
        self._icones_cards = []
        self._montar()
        self.atualizar_diagnostico()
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
        esquerda.addWidget(self._card_aplicativo())
        esquerda.addWidget(self._card_boas_praticas())
        esquerda.addStretch()

        direita = QVBoxLayout()
        direita.setSpacing(13)
        direita.addWidget(self._card_diagnostico())
        direita.addWidget(self._card_canais())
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

    def _card(self, titulo=None, descricao=None, icone=None,
              nome="sobreCard"):
        card = QFrame()
        card.setObjectName(nome)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 16, 22, 16)
        layout.setSpacing(9)
        if titulo is not None:
            cabecalho = QHBoxLayout()
            cabecalho.setSpacing(14)
            if icone:
                icone_widget = IconeModulo(icone, self._cores)
                self._icones_cards.append(icone_widget)
                cabecalho.addWidget(
                    icone_widget, 0, Qt.AlignmentFlag.AlignVCenter
                )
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
        card, layout = self._card(nome="sobreCardMarca")
        layout.setSpacing(5)

        linha = QHBoxLayout()
        linha.setSpacing(10)
        self.marca_label = QLabel()
        self.marca_label.setObjectName("sobreMarca")
        linha.addWidget(self.marca_label)
        linha.addStretch()

        for texto in ("Protótipo", f"Versão {VERSAO}"):
            pill = QLabel(texto)
            pill.setObjectName("sobrePill")
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            linha.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(linha)

        linha_baixo = QHBoxLayout()
        linha_baixo.setSpacing(12)
        subtitulo = QLabel(
            "A Maxcast é a plataforma de web rádio com transmissão "
            "ao vivo, Auto DJ, site e aplicativo."
        )
        subtitulo.setObjectName("sobreSubtitulo")
        subtitulo.setWordWrap(True)
        linha_baixo.addWidget(subtitulo, 1)
        uso = QLabel("Uso interno da equipe técnica")
        uso.setObjectName("sobreMuted")
        linha_baixo.addWidget(uso, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(linha_baixo)
        return card

    def _item(self, layout, titulo, descricao, marcador="ponto"):
        linha = QHBoxLayout()
        linha.setSpacing(12)
        if marcador == "check":
            caixa = QLabel("✓")
            caixa.setObjectName("sobreCheck")
            caixa.setFixedSize(28, 28)
            caixa.setAlignment(Qt.AlignmentFlag.AlignCenter)
            linha.addWidget(caixa, 0, Qt.AlignmentFlag.AlignTop)
            textos = QVBoxLayout()
            textos.setSpacing(2)
            item_titulo = QLabel(titulo)
            item_titulo.setObjectName("sobreItemTitulo")
            textos.addWidget(item_titulo)
            item_texto = QLabel(descricao)
            item_texto.setObjectName("sobreMuted")
            item_texto.setWordWrap(True)
            textos.addWidget(item_texto)
            linha.addLayout(textos, 1)
            layout.addLayout(linha)
            return
        textos = QVBoxLayout()
        textos.setSpacing(2)
        item_titulo = QLabel()
        item_titulo.setObjectName("sobreItemTitulo")
        item_titulo.setProperty("titulo_item", titulo)
        textos.addWidget(item_titulo)
        item_texto = QLabel(descricao)
        item_texto.setObjectName("sobreMuted")
        item_texto.setWordWrap(True)
        item_texto.setContentsMargins(16, 0, 0, 2)
        textos.addWidget(item_texto)
        linha.addLayout(textos, 1)
        layout.addLayout(linha)

    def _card_aplicativo(self):
        card, layout = self._card(
            "Este aplicativo", "O que o Maxcast Assist faz pela equipe.",
            icone="radio",
        )
        for titulo, descricao in (
            (
                "Conectar pelo código do cliente",
                "Controle de mouse e teclado após a autorização "
                "do cliente.",
            ),
            (
                "Várias sessões ao mesmo tempo",
                "Abas no topo para alternar sem desconectar as "
                "outras conexões.",
            ),
            (
                "Atendimentos registrados",
                "Histórico com aparelho, sistema, horários e duração.",
            ),
        ):
            self._item(layout, titulo, descricao)
        return card

    def _card_boas_praticas(self):
        card, layout = self._card(
            "Boas práticas", "Cuidados rápidos em todo atendimento.",
            icone="escudo",
        )
        for titulo, descricao in (
            (
                "Confirme a identidade do cliente",
                "Confira nome, rádio e o motivo do suporte antes "
                "de conectar.",
            ),
            (
                "Peça autorização antes de entrar",
                "Explique o que será feito e aguarde o cliente aceitar.",
            ),
            (
                "Não registre senhas",
                "Nunca anote senhas do cliente no histórico ou "
                "em chamados.",
            ),
            (
                "Encerre ao terminar",
                "Feche a sessão e confirme com o cliente que está "
                "tudo certo.",
            ),
        ):
            self._item(layout, titulo, descricao, marcador="check")
        return card

    def _linha_diagnostico(self, layout, rotulo):
        linha = QHBoxLayout()
        linha.setSpacing(12)
        nome = QLabel(rotulo)
        nome.setObjectName("sobreMuted")
        linha.addWidget(nome)
        linha.addStretch()
        valor = QLabel("—")
        valor.setObjectName("sobreDiagnosticoValor")
        valor.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        valor.setWordWrap(True)
        linha.addWidget(valor, 1)
        layout.addLayout(linha)
        divisor = QFrame()
        divisor.setObjectName("sobreDivisor")
        divisor.setFixedHeight(1)
        layout.addWidget(divisor)
        return valor

    def _card_diagnostico(self):
        card, layout = self._card(
            "Diagnóstico rápido",
            "Informações úteis para abrir um chamado interno.",
            icone="pulso",
        )
        self.diagnostico_servico = self._linha_diagnostico(
            layout, "Serviço de sessões"
        )
        self.diagnostico_rustdesk = self._linha_diagnostico(
            layout, "RustDesk"
        )
        self.diagnostico_pasta = self._linha_diagnostico(
            layout, "Pasta de dados"
        )
        self.diagnostico_versao = self._linha_diagnostico(
            layout, "Versão do aplicativo"
        )

        self.botao_copiar_diagnostico = QPushButton(
            "Copiar informações de suporte"
        )
        self.botao_copiar_diagnostico.setObjectName(
            "sobreBotaoPrimario"
        )
        self.botao_copiar_diagnostico.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_copiar_diagnostico.clicked.connect(
            self.copiar_informacoes_suporte
        )
        layout.addWidget(self.botao_copiar_diagnostico)

        self.feedback_diagnostico = QLabel(
            "Copia versão, status e pasta de dados para colar "
            "no chamado."
        )
        self.feedback_diagnostico.setObjectName("sobreMuted")
        self.feedback_diagnostico.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.feedback_diagnostico.setWordWrap(True)
        layout.addWidget(self.feedback_diagnostico)
        return card

    def _card_canais(self):
        card, layout = self._card(
            "Canais da Maxcast",
            "Atendimento oficial, de segunda a sexta, das 8h às 18h.",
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

        linha_site = QHBoxLayout()
        linha_site.setSpacing(6)
        rotulo_site = QLabel("Site:")
        rotulo_site.setObjectName("sobreMuted")
        linha_site.addWidget(rotulo_site)
        self.botao_site = QPushButton("maxcast.com.br")
        self.botao_site.setObjectName("sobreLinkBotao")
        self.botao_site.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_site.clicked.connect(
            lambda: self._abrir_url(URL_SITE)
        )
        linha_site.addWidget(self.botao_site)
        linha_site.addStretch()
        self.feedback_telefone = QLabel(
            "Clique em um telefone para copiar."
        )
        self.feedback_telefone.setObjectName("sobreMuted")
        linha_site.addWidget(self.feedback_telefone)
        layout.addLayout(linha_site)
        return card

    # -- diagnóstico --------------------------------------------------
    def _status_rustdesk(self):
        if self._rustdesk_status is None:
            return False, "Não verificado"
        try:
            ok, mensagem = self._rustdesk_status()
        except (OSError, RuntimeError, TypeError, ValueError) as erro:
            return False, str(erro)
        return bool(ok), str(mensagem or "")

    def atualizar_diagnostico(self):
        """Relê serviço, RustDesk e pasta; chamado ao exibir a tela."""
        try:
            servico_ativo = bool(self._servico_ativo())
        except (OSError, RuntimeError, TypeError, ValueError):
            servico_ativo = False
        rustdesk_ok, rustdesk_msg = self._status_rustdesk()
        self._diag_servico_ativo = servico_ativo
        self._diag_rustdesk_ok = rustdesk_ok
        self._diag_rustdesk_msg = rustdesk_msg

        verde = self._cores["green"]
        laranja = self._cores["orange"]
        self.diagnostico_servico.setText(
            f'<span style="color:{verde}">●</span> Ativo'
            if servico_ativo else
            f'<span style="color:{laranja}">●</span> Indisponível'
        )
        self.diagnostico_rustdesk.setText(
            f'<span style="color:{verde}">●</span> '
            "Encontrado e pronto"
            if rustdesk_ok else
            f'<span style="color:{laranja}">●</span> '
            "Não encontrado ou sem permissão"
        )
        self.diagnostico_rustdesk.setToolTip(rustdesk_msg)
        pasta = (
            str(self._pasta_dados) if self._pasta_dados else "—"
        )
        self.diagnostico_pasta.setText(pasta)
        self.diagnostico_pasta.setToolTip(pasta)
        self.diagnostico_versao.setText(
            f"{VERSAO} — protótipo interno"
        )

    def texto_informacoes_suporte(self):
        self.atualizar_diagnostico()
        sistema = " ".join(
            parte for parte in (
                platform.system(), platform.release()
            ) if parte
        ) or "não identificado"
        linhas = [
            "Maxcast Assist — informações de suporte",
            f"Versão: {VERSAO} (protótipo interno)",
            "Serviço de sessões: "
            + ("ativo" if self._diag_servico_ativo else "indisponível"),
            "RustDesk: "
            + (
                "encontrado e pronto"
                if self._diag_rustdesk_ok
                else "não encontrado ou sem permissão"
            ),
        ]
        if not self._diag_servico_ativo and self._servico_detalhe:
            try:
                detalhe = str(self._servico_detalhe() or "").strip()
            except (OSError, RuntimeError, TypeError, ValueError):
                detalhe = ""
            if detalhe:
                linhas.append(
                    f"Detalhe do serviço de sessões: {detalhe}"
                )
        if self._diag_rustdesk_msg:
            linhas.append(f"Detalhe do RustDesk: {self._diag_rustdesk_msg}")
        linhas.append(
            "Pasta de dados: "
            + (str(self._pasta_dados) if self._pasta_dados else "—")
        )
        linhas.append(f"Sistema operacional: {sistema}")
        return "\n".join(linhas)

    def copiar_informacoes_suporte(self):
        QApplication.clipboard().setText(
            self.texto_informacoes_suporte()
        )
        self.feedback_diagnostico.setText(
            "Informações copiadas. Cole no chamado interno."
        )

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
        for rotulo in self.findChildren(QLabel, "sobreItemTitulo"):
            titulo = rotulo.property("titulo_item")
            if titulo:
                rotulo.setText(
                    f'<span style="color:{c["green"]}">●</span>'
                    f"&nbsp;&nbsp;{titulo}"
                )
        self.setStyleSheet(f"""
            QLabel {{ background: transparent; }}
            #sobreCard, #sobreCardMarca {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 10px;
            }}
            #sobreCardMarca {{
                border-left: 4px solid {c['orange']};
            }}
            #sobreTitulo {{ background: transparent; font-size: 16px;
                            font-weight: 700; }}
            #sobreMarca {{ background: transparent; font-size: 30px;
                           font-weight: 800; letter-spacing: 1px; }}
            #sobreSubtitulo {{ background: transparent;
                               color: {c['muted']}; font-size: 13px; }}
            #sobreMuted {{ background: transparent;
                           color: {c['muted']}; }}
            #sobreItemTitulo {{ background: transparent;
                                font-weight: 650; }}
            #sobreCheck {{
                background-color: {c['input']};
                color: {c['green']};
                border: 1px solid {c['border']};
                border-radius: 7px; font-weight: 800;
            }}
            #sobreDiagnosticoValor {{
                background: transparent; font-weight: 650;
            }}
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
            #sobreLinkBotao {{
                background: transparent; color: {c['blue']};
                border: none; padding: 2px; font-weight: 650;
            }}
            #sobreLinkBotao:hover {{ color: {c['orange']}; }}
        """)
        for icone in getattr(self, "_icones_cards", []):
            icone.atualizar_tema(cores)
        if hasattr(self, "diagnostico_servico"):
            self.atualizar_diagnostico()
