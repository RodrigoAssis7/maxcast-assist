"""Página de Configurações do Maxcast Assist.

Layout fiel à prévia aprovada: cards de seção em duas colunas.
Tudo salva ao alterar (sem botão Salvar) e tem efeito real —
a janela principal aplica os efeitos via sinais desta página.
"""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.client.rustdesk import RustDesk
from app.data.configuracoes import RETENCOES_HISTORICO
from app.ui.consulta_id import ConsultaIDThread
from app.ui.icones_modulo import IconeModulo

# PONTO DE EXTENSÃO: quando existir um servidor de atualizações,
# informe a URL aqui e implemente a verificação em
# verificar_atualizacoes(). Enquanto for None, o botão avisa
# honestamente que ainda não há servidor configurado.
URL_ATUALIZACOES = None


class Interruptor(QAbstractButton):
    """Toggle liga/desliga no padrão visual do app."""

    def __init__(self, cores, parent=None):
        super().__init__(parent)
        self._cores = cores
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(48, 27)

    def atualizar_tema(self, cores):
        self._cores = cores
        self.update()

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        ligado = self.isChecked()
        fundo = QColor(
            self._cores["orange"] if ligado
            else self._cores.get("toggle_off", self._cores["surface_alt"])
        )
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(fundo)
        pintor.drawRoundedRect(self.rect(), 13, 13)
        diametro = 21
        x = self.width() - diametro - 3 if ligado else 3
        pintor.setBrush(QColor("#FFFFFF"))
        pintor.drawEllipse(x, 3, diametro, diametro)


class PaginaConfiguracoes(QWidget):
    tema_solicitado = Signal(str)          # escuro | claro | sistema
    configuracao_alterada = Signal()       # efeitos aplicados na janela
    iniciar_sistema_solicitado = Signal(bool)
    historico_alterado = Signal()

    def __init__(self, cores, configuracoes, banco,
                 servico_ativo=None, pasta_dados=None):
        super().__init__()
        self._cores = cores
        self.config = configuracoes
        self.banco = banco
        self._servico_ativo = servico_ativo or (lambda: False)
        self.pasta_dados = Path(
            pasta_dados or Path(banco.caminho).parent
        )
        self._icones_secao = []
        self._consulta_thread = None
        self._id_dispositivo = ""
        self._id_consultado = False

        self._timer_tecnico = QTimer(self)
        self._timer_tecnico.setSingleShot(True)
        self._timer_tecnico.setInterval(500)
        self._timer_tecnico.timeout.connect(self._salvar_tecnico)

        self._montar()
        self.atualizar_tema(cores)
        self._sincronizar_controles()

    # -- construção -------------------------------------------------
    def _montar(self):
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QFrame.Shape.NoFrame)
        rolagem.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        conteudo = QWidget()
        colunas = QHBoxLayout(conteudo)
        colunas.setContentsMargins(0, 4, 4, 0)
        colunas.setSpacing(16)

        esquerda = QVBoxLayout()
        esquerda.setSpacing(13)
        esquerda.addWidget(self._card_aparencia())
        esquerda.addWidget(self._card_conexao())
        esquerda.addWidget(self._card_atendimentos())
        esquerda.addStretch()

        direita = QVBoxLayout()
        direita.setSpacing(13)
        direita.addWidget(self._card_notificacoes())
        direita.addWidget(self._card_servico())
        direita.addWidget(self._card_sobre())
        direita.addStretch()

        colunas.addLayout(esquerda, 1)
        colunas.addLayout(direita, 1)
        rolagem.setWidget(conteudo)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(rolagem, 1)
        self.feedback = QLabel("As alterações são salvas automaticamente.")
        self.feedback.setObjectName("cfgMuted")
        layout.addWidget(self.feedback)

    def _card(self, titulo, descricao, icone=None):
        card = QFrame()
        card.setObjectName("cfgCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 15, 22, 15)
        layout.setSpacing(8)
        cabecalho = QHBoxLayout()
        cabecalho.setSpacing(14)
        if icone:
            icone_widget = IconeModulo(icone, self._cores)
            self._icones_secao.append(icone_widget)
            cabecalho.addWidget(
                icone_widget, 0, Qt.AlignmentFlag.AlignVCenter
            )
        else:
            barra = QFrame()
            barra.setObjectName("cfgBarra")
            barra.setFixedWidth(4)
            cabecalho.addWidget(barra)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        rotulo = QLabel(titulo)
        rotulo.setObjectName("cfgTitulo")
        textos.addWidget(rotulo)
        sub = QLabel(descricao)
        sub.setObjectName("cfgMuted")
        sub.setWordWrap(True)
        textos.addWidget(sub)
        cabecalho.addLayout(textos, 1)
        layout.addLayout(cabecalho)
        return card, layout

    def _card_aparencia(self):
        card, layout = self._card(
            "Aparência", "Tema da interface do técnico.",
            icone="aparencia",
        )
        linha = QHBoxLayout()
        linha.setSpacing(10)
        self.grupo_tema = QButtonGroup(self)
        self.botoes_tema = {}
        for valor, rotulo in (("escuro", "Escuro"), ("claro", "Claro"),
                              ("sistema", "Sistema")):
            botao = QPushButton(rotulo)
            botao.setObjectName("cfgTemaBotao")
            botao.setCheckable(True)
            botao.setCursor(Qt.CursorShape.PointingHandCursor)
            botao.clicked.connect(
                lambda _=False, v=valor: self._tema_clicado(v)
            )
            self.grupo_tema.addButton(botao)
            self.botoes_tema[valor] = botao
            linha.addWidget(botao)
        linha.addStretch()
        layout.addLayout(linha)
        return card

    def _card_conexao(self):
        card, layout = self._card(
            "Conexão remota", "Executável do RustDesk usado nas conexões.",
            icone="conexao",
        )
        layout.addWidget(QLabel("Caminho do executável"))
        linha = QHBoxLayout()
        self.campo_rustdesk = QLineEdit()
        self.campo_rustdesk.setPlaceholderText(
            "Caminho do executável do RustDesk"
        )
        self.campo_rustdesk.editingFinished.connect(
            self._salvar_caminho_rustdesk
        )
        procurar = QPushButton("Procurar")
        procurar.setObjectName("cfgBotao")
        procurar.setCursor(Qt.CursorShape.PointingHandCursor)
        procurar.clicked.connect(self._procurar_rustdesk)
        linha.addWidget(self.campo_rustdesk, 1)
        linha.addWidget(procurar)
        layout.addLayout(linha)

        self.status_rustdesk = QLabel()
        self.status_rustdesk.setWordWrap(True)
        layout.addWidget(self.status_rustdesk)

        linha_id = QHBoxLayout()
        linha_id.addWidget(QLabel("ID deste dispositivo"))
        linha_id.addStretch()
        self.id_dispositivo_label = QLabel("—")
        self.id_dispositivo_label.setObjectName("cfgIdDispositivo")
        linha_id.addWidget(self.id_dispositivo_label)
        self.botao_copiar_id = QPushButton("Copiar")
        self.botao_copiar_id.setObjectName("cfgBotao")
        self.botao_copiar_id.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_copiar_id.clicked.connect(self._copiar_id)
        linha_id.addWidget(self.botao_copiar_id)
        layout.addLayout(linha_id)

        self.toggle_dentro_app = self._linha_toggle(
            layout, "Abrir conexões dentro do app",
            "A tela do cliente aparece numa aba do Maxcast. "
            "Experimental: se o encaixe não for possível neste "
            "computador, a conexão abre na janela separada do "
            "RustDesk, como antes.",
        )
        self.toggle_dentro_app.toggled.connect(
            lambda v: self._salvar_toggle("conexoes_dentro_app", v)
        )
        return card

    def _card_atendimentos(self):
        card, layout = self._card(
            "Atendimentos",
            "Identificação do técnico e registros das sessões.",
            icone="lista",
        )
        layout.addWidget(QLabel("Nome do técnico"))
        self.campo_tecnico = QLineEdit()
        self.campo_tecnico.setPlaceholderText("Ex.: Rodrigo")
        self.campo_tecnico.textChanged.connect(
            lambda _t: self._timer_tecnico.start()
        )
        self.campo_tecnico.editingFinished.connect(self._salvar_tecnico)
        layout.addWidget(self.campo_tecnico)
        nota = QLabel("Gravado em cada atendimento iniciado daqui.")
        nota.setObjectName("cfgMuted")
        layout.addWidget(nota)

        linha = QHBoxLayout()
        linha.addWidget(QLabel("Manter histórico por"))
        linha.addStretch()
        self.campo_retencao = QComboBox()
        self.campo_retencao.setObjectName("cfgRetencao")
        self.campo_retencao.setMinimumWidth(190)
        self.campo_retencao.setCursor(Qt.CursorShape.PointingHandCursor)
        for valor, rotulo in RETENCOES_HISTORICO:
            self.campo_retencao.addItem(rotulo, valor)
        self.campo_retencao.currentIndexChanged.connect(
            lambda _i: self._aplicar_retencao()
        )
        linha.addWidget(self.campo_retencao)
        layout.addLayout(linha)
        self.nota_retencao = QLabel()
        self.nota_retencao.setObjectName("cfgMuted")
        self.nota_retencao.setWordWrap(True)
        layout.addWidget(self.nota_retencao)

        botoes = QHBoxLayout()
        exportar = QPushButton("Exportar histórico")
        exportar.setObjectName("cfgBotao")
        exportar.setCursor(Qt.CursorShape.PointingHandCursor)
        exportar.clicked.connect(self._exportar_historico)
        self.botao_limpar_historico = QPushButton(
            "Limpar histórico antigo"
        )
        self.botao_limpar_historico.setObjectName("cfgBotao")
        self.botao_limpar_historico.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.botao_limpar_historico.clicked.connect(
            self._limpar_historico
        )
        botoes.addWidget(exportar)
        botoes.addWidget(self.botao_limpar_historico)
        botoes.addStretch()
        layout.addLayout(botoes)
        return card

    def _linha_toggle(self, layout, titulo, descricao):
        linha = QHBoxLayout()
        textos = QVBoxLayout()
        textos.setSpacing(2)
        rotulo = QLabel(titulo)
        rotulo.setObjectName("cfgItemTitulo")
        textos.addWidget(rotulo)
        sub = QLabel(descricao)
        sub.setObjectName("cfgMuted")
        sub.setWordWrap(True)
        textos.addWidget(sub)
        linha.addLayout(textos, 1)
        interruptor = Interruptor(self._cores)
        linha.addWidget(interruptor)
        layout.addLayout(linha)
        return interruptor

    def _card_notificacoes(self):
        card, layout = self._card(
            "Notificações e comportamento",
            "Como o Maxcast Assist se comporta no dia a dia.",
            icone="sino",
        )
        self.toggle_avisar = self._linha_toggle(
            layout, "Avisar quando um cliente conectar",
            "Notificação ao iniciar uma sessão remota.",
        )
        self.toggle_avisar.toggled.connect(
            lambda v: self._salvar_toggle("avisar_conexao", v)
        )
        self.toggle_iniciar = self._linha_toggle(
            layout, "Iniciar com o sistema",
            "Abre o Maxcast Assist ao ligar o computador.",
        )
        self.toggle_iniciar.toggled.connect(self._iniciar_sistema)
        self.toggle_bandeja = self._linha_toggle(
            layout, "Minimizar para a bandeja",
            "Fechar a janela mantém as sessões ativas.",
        )
        self.toggle_bandeja.toggled.connect(
            lambda v: self._salvar_toggle("minimizar_para_bandeja", v)
        )
        return card

    def _card_servico(self):
        card, layout = self._card(
            "Serviço e dados",
            "Monitoramento local e arquivos do aplicativo.",
            icone="escudo",
        )
        self.status_servico = QLabel()
        self.status_servico.setObjectName("cfgItemTitulo")
        layout.addWidget(self.status_servico)
        self.status_servico_detalhe = QLabel()
        self.status_servico_detalhe.setObjectName("cfgMuted")
        self.status_servico_detalhe.setWordWrap(True)
        layout.addWidget(self.status_servico_detalhe)

        layout.addWidget(QLabel("Pasta dos dados"))
        linha = QHBoxLayout()
        self.campo_pasta = QLineEdit(str(self.pasta_dados))
        self.campo_pasta.setReadOnly(True)
        abrir = QPushButton("Abrir pasta")
        abrir.setObjectName("cfgBotao")
        abrir.setCursor(Qt.CursorShape.PointingHandCursor)
        abrir.clicked.connect(self._abrir_pasta)
        linha.addWidget(self.campo_pasta, 1)
        linha.addWidget(abrir)
        layout.addLayout(linha)
        return card

    def _card_sobre(self):
        card, layout = self._card(
            "Sobre", "Versão instalada neste computador.",
            icone="info",
        )
        linha = QHBoxLayout()
        self.marca_sobre = QLabel()
        self.marca_sobre.setObjectName("cfgMarca")
        linha.addWidget(self.marca_sobre)
        linha.addStretch()
        prototipo = QLabel("Protótipo")
        prototipo.setObjectName("cfgMuted")
        linha.addWidget(prototipo)
        layout.addLayout(linha)
        texto = QLabel(
            "Suporte remoto da Maxcast para a equipe técnica."
        )
        texto.setObjectName("cfgMuted")
        layout.addWidget(texto)
        botoes = QHBoxLayout()
        verificar = QPushButton("Verificar atualizações")
        verificar.setObjectName("cfgBotao")
        verificar.setCursor(Qt.CursorShape.PointingHandCursor)
        verificar.clicked.connect(self.verificar_atualizacoes)
        botoes.addWidget(verificar)
        botoes.addStretch()
        layout.addLayout(botoes)
        return card

    # -- sincronização / tema ---------------------------------------
    def _sincronizar_controles(self):
        self.campo_rustdesk.setText(self.config.rustdesk_bin)
        self.campo_tecnico.setText(self.config.tecnico)
        indice = self.campo_retencao.findData(
            self.config.retencao_historico
        )
        self.campo_retencao.blockSignals(True)
        self.campo_retencao.setCurrentIndex(max(indice, 0))
        self.campo_retencao.blockSignals(False)
        self._atualizar_estado_retencao()
        for toggle, chave in (
            (self.toggle_avisar, "avisar_conexao"),
            (self.toggle_dentro_app, "conexoes_dentro_app"),
            (self.toggle_iniciar, "iniciar_com_sistema"),
            (self.toggle_bandeja, "minimizar_para_bandeja"),
        ):
            toggle.blockSignals(True)
            toggle.setChecked(bool(self.config.obter(chave)))
            toggle.blockSignals(False)
        self.sincronizar_tema(self.config.tema)
        self._atualizar_status_rustdesk()
        self.atualizar_status_servico()

    def sincronizar_tema(self, preferencia):
        botao = self.botoes_tema.get(preferencia)
        if botao is not None and not botao.isChecked():
            botao.setChecked(True)

    def atualizar_tema(self, cores):
        self._cores = cores
        c = cores
        self.setStyleSheet(f"""
            QLabel {{ background: transparent; }}
            #cfgCard {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 10px;
            }}
            #cfgBarra {{ background-color: {c['orange']};
                         border-radius: 2px; }}
            #cfgTitulo {{ background: transparent; font-size: 16px;
                          font-weight: 700; }}
            #cfgItemTitulo {{ background: transparent; font-weight: 650; }}
            #cfgMuted {{ background: transparent; color: {c['muted']}; }}
            #cfgMarca {{ background: transparent; font-size: 16px;
                         font-weight: 800; letter-spacing: 1px; }}
            #cfgIdDispositivo {{ background: transparent; font-size: 16px;
                                 font-weight: 750; letter-spacing: 2px; }}
            #cfgBotao {{
                background-color: {c.get('input', c['surface_alt'])};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 7px; padding: 10px 16px; font-weight: 600;
            }}
            #cfgBotao:hover {{ border-color: {c['orange']}; }}
            #cfgTemaBotao {{
                background-color: {c.get('input', c['surface_alt'])};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 7px; padding: 11px 26px; font-weight: 650;
            }}
            #cfgTemaBotao:checked {{
                background-color: {c['orange']}; color: #FFFFFF;
                border-color: {c['orange']};
            }}
            #cfgRetencao {{
                background-color: {c['input']}; color: {c['text']};
                border: 1px solid {c['border']}; border-radius: 7px;
                padding: 10px 12px; font-weight: 600;
            }}
            #cfgRetencao:hover, #cfgRetencao:focus {{
                border-color: {c['orange']};
            }}
            #cfgRetencao QAbstractItemView {{
                background-color: {c.get('input', c['surface'])};
                color: {c['text']};
                border: 1px solid {c['border']};
                selection-background-color: {c['orange']};
                selection-color: #FFFFFF; outline: none;
            }}
            #cfgBotao:disabled {{
                color: {c['muted']}; border-color: {c['border']};
            }}
        """)
        for toggle in (self.toggle_avisar, self.toggle_dentro_app,
                       self.toggle_iniciar, self.toggle_bandeja):
            toggle.atualizar_tema(cores)
        for icone in getattr(self, "_icones_secao", []):
            icone.atualizar_tema(cores)
        if getattr(self, "marca_sobre", None) is not None:
            self.marca_sobre.setText(
                f'<span style="color:{c["orange"]}">MAX</span>'
                f'<span style="color:{c["text"]}">CAST ASSIST</span>'
            )
        self._atualizar_status_rustdesk()
        self.atualizar_status_servico()

    def _feedback(self, mensagem):
        self.feedback.setText(mensagem)

    # -- aparência ----------------------------------------------------
    def _tema_clicado(self, valor):
        self.config.atualizar(tema=valor)
        self.tema_solicitado.emit(valor)
        self._feedback("Tema salvo.")

    # -- conexão remota ---------------------------------------------
    def _atualizar_status_rustdesk(self):
        if not hasattr(self, "status_rustdesk"):
            return
        ok, mensagem = RustDesk.validar_executavel(
            self.campo_rustdesk.text()
        )
        cor = self._cores["green"] if ok else "#E5534B"
        self.status_rustdesk.setText(f"●  {mensagem}")
        self.status_rustdesk.setStyleSheet(
            f"background: transparent; color: {cor};"
        )

    def _salvar_caminho_rustdesk(self):
        caminho = self.campo_rustdesk.text().strip()
        alteradas = self.config.atualizar(rustdesk_bin=caminho)
        RustDesk.definir_executavel(caminho)
        self._atualizar_status_rustdesk()
        self._id_consultado = False
        if alteradas:
            self._feedback("Caminho do RustDesk salvo.")
            self.configuracao_alterada.emit()
            self.consultar_id()

    def _procurar_rustdesk(self):
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Selecionar executável do RustDesk",
            str(Path(self.campo_rustdesk.text()).expanduser().parent),
        )
        if caminho:
            self.campo_rustdesk.setText(caminho)
            self._salvar_caminho_rustdesk()

    def consultar_id(self):
        if (self._consulta_thread is not None
                and self._consulta_thread.isRunning()):
            return
        self.id_dispositivo_label.setText("Consultando…")
        self._consulta_thread = ConsultaIDThread(self)
        self._consulta_thread.sucesso.connect(self._id_recebido)
        self._consulta_thread.falha.connect(self._id_falhou)
        self._consulta_thread.start()

    def _id_recebido(self, identificador):
        self._id_dispositivo = identificador
        self._id_consultado = True
        agrupado = " ".join(
            identificador[i:i + 3]
            for i in range(0, len(identificador), 3)
        )
        self.id_dispositivo_label.setText(agrupado)

    def _id_falhou(self, mensagem):
        self._id_dispositivo = ""
        self._id_consultado = True
        self.id_dispositivo_label.setText("Indisponível")
        self._feedback(f"ID do dispositivo indisponível: {mensagem}")

    def _copiar_id(self):
        if self._id_dispositivo:
            QApplication.clipboard().setText(self._id_dispositivo)
            self._feedback("ID copiado para a área de transferência.")
        else:
            self._feedback(
                "ID ainda não disponível. Verifique o RustDesk acima."
            )
            self.consultar_id()

    # -- atendimentos -------------------------------------------------
    def _salvar_tecnico(self):
        self._timer_tecnico.stop()
        if self.config.atualizar(tecnico=self.campo_tecnico.text()):
            self._feedback("Nome do técnico salvo.")
            self.configuracao_alterada.emit()

    def _atualizar_estado_retencao(self):
        valor = self.campo_retencao.currentData()
        if valor == "diariamente":
            texto = (
                "Limpar diariamente mantém só os atendimentos de "
                "hoje; os de dias anteriores são apagados. "
                "Sessões ativas nunca são apagadas."
            )
        elif valor == "nunca":
            texto = (
                "Nunca limpar: nenhum atendimento é apagado "
                "automaticamente."
            )
        else:
            texto = (
                f"Atendimentos finalizados ou interrompidos com "
                f"mais de {valor} dias são apagados. "
                "Sessões ativas nunca são apagadas."
            )
        self.nota_retencao.setText(texto)
        nunca = valor == "nunca"
        self.botao_limpar_historico.setEnabled(not nunca)
        self.botao_limpar_historico.setToolTip(
            "Desativado porque a retenção está em \"Nunca limpar\"."
            if nunca else ""
        )

    def _aplicar_retencao(self):
        valor = self.campo_retencao.currentData()
        rotulo = self.campo_retencao.currentText()
        alteradas = self.config.atualizar(retencao_historico=valor)
        self._atualizar_estado_retencao()
        apagados = self.banco.apagar_antigos(valor)
        if alteradas or apagados:
            if valor == "nunca":
                mensagem = (
                    "Retenção salva: nunca limpar o histórico."
                )
            elif valor == "diariamente":
                mensagem = (
                    "Retenção salva: limpar diariamente, "
                    "mantendo só os atendimentos de hoje."
                )
            else:
                mensagem = f"Retenção de {rotulo} salva."
            if apagados:
                mensagem += (
                    f" {apagados} registro(s) antigo(s) apagado(s)."
                )
            self._feedback(mensagem)
            self.configuracao_alterada.emit()
            if apagados:
                self.historico_alterado.emit()

    def _exportar_historico(self):
        caminho, _ = QFileDialog.getSaveFileName(
            self, "Exportar histórico",
            str(self.pasta_dados / "historico-maxcast.csv"),
            "CSV (*.csv)",
        )
        if not caminho:
            return
        try:
            total = self.banco.exportar_csv(caminho)
        except OSError as erro:
            QMessageBox.warning(
                self, "Exportar histórico",
                f"Não foi possível exportar: {erro}",
            )
            return
        self._feedback(
            f"Histórico exportado: {total} atendimento(s) em {caminho}."
        )

    def _limpar_historico(self):
        valor = self.config.retencao_historico
        if valor == "nunca":
            self._feedback(
                "A retenção está em \"Nunca limpar\"; "
                "nenhum registro foi apagado."
            )
            return
        if valor == "diariamente":
            descricao = "de dias anteriores a hoje"
        else:
            descricao = f"com mais de {valor} dias"
        quantidade = self.banco.contar_antigos(valor)
        if quantidade == 0:
            QMessageBox.information(
                self, "Limpar histórico antigo",
                "Nenhum atendimento finalizado ou interrompido "
                f"{descricao}.",
            )
            return
        resposta = QMessageBox.question(
            self, "Limpar histórico antigo",
            f"Apagar {quantidade} atendimento(s) finalizado(s) ou "
            f"interrompido(s) {descricao}?\n\n"
            "Sessões ativas não são apagadas. "
            "Esta ação não pode ser desfeita.",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return
        apagados = self.banco.apagar_antigos(valor)
        self._feedback(f"{apagados} registro(s) antigo(s) apagado(s).")
        self.historico_alterado.emit()

    # -- notificações e comportamento --------------------------------
    def _salvar_toggle(self, chave, valor):
        if self.config.atualizar(**{chave: bool(valor)}):
            self._feedback("Configuração salva.")
            self.configuracao_alterada.emit()

    def _iniciar_sistema(self, valor):
        # A janela principal aplica no SO; se falhar, ela reverte
        # chamando reverter_iniciar_sistema().
        self.iniciar_sistema_solicitado.emit(bool(valor))

    def reverter_iniciar_sistema(self, valor, mensagem):
        self.toggle_iniciar.blockSignals(True)
        self.toggle_iniciar.setChecked(bool(valor))
        self.toggle_iniciar.blockSignals(False)
        self._feedback(mensagem)

    # -- serviço e dados / sobre --------------------------------------
    def atualizar_status_servico(self):
        if not hasattr(self, "status_servico"):
            return
        ativo = bool(self._servico_ativo())
        cor = self._cores["green"] if ativo else "#E5534B"
        texto = ("Serviço de sessões ativo" if ativo
                 else "Serviço de sessões inativo")
        self.status_servico.setText(
            f'<span style="color:{cor}">●</span>  {texto}'
        )
        self.status_servico_detalhe.setText(
            "Comunicação local com o RustDesk funcionando."
            if ativo else
            "A comunicação local com o RustDesk não está ativa; "
            "novas sessões podem não ser registradas."
        )

    def _abrir_pasta(self):
        self.pasta_dados.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.pasta_dados))
        )

    def verificar_atualizacoes(self):
        if URL_ATUALIZACOES is None:
            QMessageBox.information(
                self, "Verificar atualizações",
                "Ainda não há um servidor de atualizações configurado "
                "para o Maxcast Assist, então não é possível verificar "
                "se existe uma versão nova por aqui.",
            )
            self._feedback(
                "Atualizações: nenhum servidor configurado ainda."
            )
            return False
        return True  # pragma: no cover - futuro servidor

    # -- ciclo de vida --------------------------------------------------
    def ao_exibir(self):
        self.atualizar_status_servico()
        self._atualizar_status_rustdesk()
        if not self._id_consultado:
            self.consultar_id()
