import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from app.client.autostart import definir_iniciar_com_sistema
from app.client.ipc import ServidorIPC
from app.client.janela_remota import (
    ErroEncaixe,
    GerenciadorJanelaRemota,
    JanelaRemota,
    avaliar_janelas_sessao,
    eh_janela_rustdesk,
    selecionar_candidata,
    titulo_generico,
)
from app.client.log_diagnostico import registrar as _log_encaixe
from app.client.plataforma import diretorio_dados_padrao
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
from app.ui.sessao_remota import PaginaSessaoRemota
from app.ui.sessao_teste import (
    CODIGO_TESTE,
    CONNECTION_ID_TESTE,
    NOME_TESTE,
    TITULO_JANELA_TESTE,
)
from app.ui.sobre import PaginaSobre
from app.versao import VERSAO

# Quanto tempo a detecção procura a janela da sessão a cada
# segundo antes de desistir sozinha (o botão Tentar encaixar
# sempre força uma varredura nova e reabre esse prazo).
TIMEOUT_DETECCAO_JANELA = timedelta(minutes=15)

# Politica de encaixe (testes reais 25/12/2026 e 01/01/2027):
# encaixar durante senha/autorizacao travava em "Conectando...".
# O automatico so acontece depois de confirmacao + estabilizacao.
# Confirmacao preferencial e o IPC connected; mas no log real de
# 01/01 23:43 o IPC NUNCA chegou (ipc_connected=None sempre),
# mesmo com a janela da sessao viva e o cronometro rodando --
# depender so dele fazia o automatico nunca disparar e o manual
# ser liberado sozinho apos 15s ("desencaixa sozinho", relato
# dele). Por isso: (1) janela da sessao mapeada e estavel por
# alguns segundos tambem confirma a sessao sem IPC; (2) encaixe
# MANUAL pedido pelo usuario NUNCA e liberado por prazo/falta de
# confirmacao -- so pelo botao dele, janela sumindo de verdade
# ou saude afirmada ruim prolongada, sempre com motivo no log.
ESTABILIZACAO_APOS_CONNECTED = timedelta(seconds=1)
# Janela identificada, mapeada e com tamanho estavel por este
# tempo = sessao viva mesmo sem IPC (atendimento + automatico).
CONFIRMACAO_JANELA_ESTAVEL_SEM_IPC = timedelta(seconds=5)
# Compatibilidade: prazo antigo nao libera mais nada.
PRAZO_CONNECTED_APOS_ENCAIXE_FORCADO = None
# Saude: so libera apos muitas falhas seguidas afirmadas (pai
# errado/desmapeada), nunca por ancestral oculto/outra aba.
FALHAS_SAUDE_PARA_LIBERAR = 10
# Compatibilidade com testes/imports antigos: nao e mais espera
# para encaixar aguardando; o encaixe automatico exige connected.
ESPERA_CONNECTED_JANELA_UNICA = ESTABILIZACAO_APOS_CONNECTED


def amostra_pintando(imagem):
    """True se a amostra tem conteudo, False se e so branco.

    Foto 02/01: sessao toda branca dentro da aba, cronometro
    contando, e no PC do cliente nada para aceitar. Aquilo era
    a pagina de espera do RustDesk (host nao aceitou), mas a
    janela mapeada/estavel confirmava a sessao como conectada.
    Janela de espera e branca uniforme; tela remota de verdade
    tem conteudo. Amostra vazia/invalida devolve None (nao
    bloqueia: sem prova, vale o comportamento antigo).
    """
    try:
        largura = imagem.width()
        altura = imagem.height()
    except Exception:
        return None
    if largura < 50 or altura < 50:
        return None
    total = 0
    conteudo = 0
    # Exclui a listra/barra superior do RustDesk: pagina de
    # espera branca COM listra e icones passava no limiar
    # antigo (2%) e confirmava sessao branca com cronometro
    # (reteste 02/01). Tela remota de verdade tem conteudo
    # espalhado (area de trabalho, barra de tarefas, janelas).
    for y in range(altura // 8, altura, max(1, altura // 20)):
        for x in range(largura // 20, largura,
                       max(1, largura // 20)):
            cor = imagem.pixelColor(x, y)
            total += 1
            if cor.red() < 240 or cor.green() < 240 \
                    or cor.blue() < 240:
                conteudo += 1
    if not total:
        return None
    return conteudo / total > 0.10


def janela_sessao_pintando(janela):
    """Amostra os pixels da janela da sessao (X11/Windows)."""
    try:
        tela = QGuiApplication.primaryScreen()
        if tela is None:
            return None
        foto = tela.grabWindow(int(janela.window_id))
        if foto.isNull():
            return None
        return amostra_pintando(foto.toImage())
    except Exception:
        return None


from pathlib import Path
from PySide6.QtCore import QEvent, Qt, Signal, QLockFile, QTimer
from PySide6.QtGui import (
    QAction, QColor, QGuiApplication, QIcon, QPainter, QPixmap,
)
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
    QSizePolicy,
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


def modo_teste_sessao_ativo(env=None):
    """Modo escondido de teste: só pela variável de ambiente.

    ``MAXCAST_TESTE_SESSAO=1 python -m app.ui.main`` abre uma
    sessão fictícia com janela de verdade para validar o encaixe
    na própria máquina, sem outro computador. Fora disso, nada
    muda na interface nem no comportamento.
    """
    env = os.environ if env is None else env
    return str(env.get("MAXCAST_TESTE_SESSAO", "")).strip().lower() in (
        "1", "true", "sim", "yes",
    )


class MainWindow(QMainWindow):
    evento_ipc_recebido = Signal(object)

    def __init__(self, banco_atendimentos=None, configuracoes=None,
                 gerenciador_janela=None, modo_teste=None):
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
        # True quando o tecnico trocou para outro app com
        # sessao ativa: nada de roubar foco/levantar overlay.
        self._usuario_em_outro_app = False
        self.modo_teste = (
            modo_teste_sessao_ativo()
            if modo_teste is None else bool(modo_teste)
        )
        self._processo_teste = None
        self._sessoes_pendentes = {}
        # Encaixe da janela remota dentro do app (rota A); nos
        # testes entra um dublê, sem depender de janela real.
        self.gerenciador_janela = (
            gerenciador_janela or GerenciadorJanelaRemota()
        )
        # Modo do encaixe Linux vem da configuracao (sobreposto
        # por padrao; reparent so se ele trocar no JSON/env).
        try:
            self.gerenciador_janela.modo_linux = getattr(
                self.config, "modo_encaixe_linux", "sobreposto")
        except Exception:
            pass
        self.servidor_ipc = None
        self.consulta_id_thread = None
        self.id_local_consultado = False
        self.id_local_valor = ""
        self.erro_ipc = ""
        self._ipc_eventos_recebidos = 0
        self._ipc_ultimo_evento = ""
        self._ipc_env_anterior = {
            nome: os.environ.get(nome)
            for nome in (
                "MAXCAST_ASSIST_SOCKET",
                "MAXCAST_ASSIST_IPC_ADDR",
                "MAXCAST_ASSIST_IPC_TOKEN",
            )
        }

        self.setWindowTitle("Maxcast Assist")
        self.setMinimumSize(1050, 680)
        self.resize(1380, 850)
        # Sempre abre ocupando a tela inteira (maximizado, com os
        # controles da janela visiveis para sair/restaurar facil).
        self.setWindowState(Qt.WindowState.WindowMaximized)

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
        # Geometria da tela encaixada: reaplicacao rapida para a
        # janela do RustDesk nao ficar cortada/menor que a area.
        self.timer_geometria = QTimer(self)
        self.timer_geometria.setInterval(250)
        self.timer_geometria.timeout.connect(
            self._reaplicar_geometrias_encaixadas
        )
        self.timer_geometria.start()

        if self.modo_teste:
            # Abre já com a sessão fictícia, depois que a janela
            # principal estiver na tela.
            QTimer.singleShot(300, self.iniciar_sessao_teste)

    def iniciar_servidor_ipc(self):
        try:
            servidor = ServidorIPC(
                callback=self.evento_ipc_recebido.emit
            )
            servidor.iniciar()
            self.servidor_ipc = servidor
            self.erro_ipc = ""
            # Publica o endereço do IPC para o RustDesk herdar:
            # socket Unix no Linux; 127.0.0.1:porta + token no
            # Windows. O token nunca é exibido nem registrado.
            for nome, valor in servidor.variaveis_ambiente().items():
                os.environ[nome] = valor
            _log_encaixe(self._linha_diagnostico_ipc())
        except (OSError, RuntimeError) as erro:
            self.servidor_ipc = None
            _log_encaixe(
                f"IPC NAO subiu: {erro!r}; sem eventos do "
                "RustDesk, a sessao sera confirmada pela janela"
            )
            # Detalhe técnico fica só para diagnóstico/copiar
            # informações; nada de aviso repetido na barra de abas.
            self.erro_ipc = str(erro)
        # A barra de abas mostra só a contagem de sessões; o estado
        # do monitoramento aparece no card Status do serviço do
        # Dashboard e no diagnóstico do Sobre/Configurações.
        self.atualizar_status_sessoes()

    # -- sessões: IPC + detecção ativa da janela ---------------------
    # O evento IPC pode não chegar (ex.: RustDesk já estava rodando
    # e o --connect encaminhou para a instância existente, que não
    # herdou MAXCAST_ASSIST_SOCKET). Por isso a conexão iniciada
    # pela interface cria a aba "aguardando" na hora e o Maxcast
    # procura ativamente a janela da sessão; quando ela aparece, a
    # sessão é confirmada e o atendimento registrado. Se o IPC
    # chegar depois, ele só completa os dados — sem duplicar aba
    # nem atendimento.
    def _linha_diagnostico_ipc(self):
        """Uma linha clara do estado do IPC para o log/diagnostico.

        Log real 01/01: nenhum evento chegou. Causas possiveis:
        servidor nao escutando, variavel nao herdada (instancia
        antiga do RustDesk), binario configurado nao e o fork
        modificado, ou patch do fork nao aplicado/compilado.
        Esta linha mostra o que o Maxcast sabe, sem culpar
        ninguem e sem expor token.
        """
        servidor = getattr(self, "servidor_ipc", None)
        ativo = bool(servidor is not None and servidor.ativo)
        modo = getattr(servidor, "modo", None) or "?"
        socket_env = bool(os.environ.get("MAXCAST_ASSIST_SOCKET"))
        addr_env = bool(os.environ.get("MAXCAST_ASSIST_IPC_ADDR"))
        binario = str(getattr(self.config, "rustdesk_bin", "") or "")
        existe = bool(binario and Path(binario).expanduser().is_file())
        executavel = bool(
            existe and os.access(
                Path(binario).expanduser(), os.X_OK))
        return (
            f"IPC diagnostico: servidor_ativo={ativo} modo={modo} "
            f"socket_env_presente={socket_env} "
            f"addr_env_presente={addr_env} "
            f"eventos_recebidos="
            f"{getattr(self, '_ipc_eventos_recebidos', 0)} "
            f"ultimo_evento="
            f"{getattr(self, '_ipc_ultimo_evento', '') or '-'} "
            f"rustdesk_bin={binario or '-'} existe={existe} "
            f"executavel={executavel} erro_ipc="
            f"{getattr(self, 'erro_ipc', '') or '-'}"
        )

    def _processo_rustdesk_esperado(self):
        return Path(
            str(getattr(self.config, "rustdesk_bin", "") or "")
        ).stem

    def _snapshot_janelas_rustdesk(self):
        """Fotografa TODAS as janelas grandes antes do clique.

        A janela da sessão pode pertencer a outro processo/classe
        (filho Flutter) e não parecer RustDesk; se o snapshot só
        guardasse janelas RustDesk, uma janela grande qualquer já
        aberta (navegador etc.) poderia ser confundida com a
        sessão que surge depois. Conhecida = já existia.
        """
        listar = getattr(self.gerenciador_janela, "listar_janelas", None)
        if listar is None:
            return set()
        try:
            return {
                janela.window_id
                for janela in listar()
                if (
                    janela.largura >= 400
                    and janela.altura >= 300
                ) or eh_janela_rustdesk(
                    janela, self._processo_rustdesk_esperado()
                )
            }
        except Exception:
            return set()

    def _encontrar_sessao(self, ipc_connection_id=None, peer_id=""):
        if ipc_connection_id is not None:
            if ipc_connection_id in self.sessoes_ativas:
                return ipc_connection_id
            for cid, sessao in self.sessoes_ativas.items():
                if sessao.get("ipc_connection_id") == ipc_connection_id:
                    return cid
        codigo = re.sub(r"\D", "", str(peer_id or ""))
        if codigo:
            for cid, sessao in self.sessoes_ativas.items():
                if sessao.get("teste"):
                    continue
                # Só reconcilia por código quem ainda não tem IPC:
                # duas sessões IPC distintas são sessões distintas.
                if sessao.get("ipc_connection_id") is not None:
                    continue
                if re.sub(
                    r"\D", "", str(sessao.get("peer_id") or "")
                ) == codigo:
                    return cid
        return None

    def _nome_sessao_padrao(self, peer_id):
        codigo = self._agrupar_codigo(peer_id)
        return f"Cliente {codigo}" if codigo else "Cliente sem nome"

    def _registrar_atendimento_sessao(self, connection_id):
        sessao = self.sessoes_ativas.get(connection_id)
        if (
            sessao is None or sessao.get("teste")
            or sessao.get("atendimento_iniciado")
        ):
            return
        self.banco_atendimentos.iniciar_atendimento(
            connection_id,
            sessao["peer_id"],
            sessao["nome"],
            sessao["plataforma"],
            tecnico=self.config.tecnico,
        )
        sessao["atendimento_iniciado"] = True

    def _atualizar_dados_sessao(self, connection_id, nome="",
                                plataforma="", peer_id=""):
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None:
            return
        if str(nome or "").strip():
            sessao["nome"] = str(nome).strip()
        if str(plataforma or "").strip():
            sessao["plataforma"] = str(plataforma).strip()
        if str(peer_id or "").strip():
            sessao["peer_id"] = str(peer_id).strip()
        aguardando = sessao.get("estado_conexao") == "aguardando"
        self.barra_sessoes.atualizar_aba(
            connection_id, sessao["nome"], sessao["plataforma"],
            aguardando=aguardando,
        )
        pagina = sessao.get("pagina")
        if pagina is not None:
            pagina.atualizar_dados(
                sessao["nome"], sessao["peer_id"],
                sessao["plataforma"],
            )
        if sessao.get("atendimento_iniciado"):
            self.banco_atendimentos.atualizar_atendimento(
                connection_id, sessao["nome"], sessao["plataforma"]
            )

    def _outra_sessao_na_tela(self, connection_id):
        """True se o técnico está olhando outra aba de sessão."""
        if not hasattr(self, "pages"):
            return False
        atual = self.pages.currentWidget()
        return any(
            cid != connection_id
            and sessao.get("pagina") is not None
            and sessao["pagina"] is atual
            for cid, sessao in self.sessoes_ativas.items()
        )

    def _confirmar_sessao(self, connection_id, janela=None,
                          selecionar=True, via_ipc=False,
                          via_janela_estavel=False):
        """Sessão aguardando vira conectada (janela ou IPC)."""
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None:
            return False
        ja_conectada = sessao.get("estado_conexao") == "conectada"
        sessao["estado_conexao"] = "conectada"
        if via_ipc and sessao.get("ipc_connected_em") is None:
            sessao["ipc_connected_em"] = datetime.now()
            sessao["encaixe_forcado_sem_connected"] = False
        if (via_janela_estavel
                and sessao.get("confirmada_sem_ipc_em") is None):
            sessao["confirmada_sem_ipc_em"] = datetime.now()
            sessao["encaixe_forcado_sem_connected"] = False
            _log_encaixe(
                f"sessao {connection_id} confirmada SEM IPC pela "
                "janela mapeada/estavel; atendimento registrado e "
                "encaixe automatico liberado apos estabilizacao. "
                + self._linha_diagnostico_ipc()
            )
        if not ja_conectada:
            # Conectou: reabre o prazo para achar/encaixar a
            # janela, mesmo que a autorização tenha demorado.
            sessao["deteccao_deadline"] = (
                datetime.now() + TIMEOUT_DETECCAO_JANELA
            )
            sessao["deteccao_encerrada"] = False
        if janela is not None:
            sessao["janela"] = janela
            pagina = sessao.get("pagina")
            if pagina is not None:
                pagina.janela = janela
        self._registrar_atendimento_sessao(connection_id)
        self._atualizar_dados_sessao(connection_id)
        if selecionar and not ja_conectada:
            # Mostra a página da sessão ANTES de encaixar: a área
            # precisa estar visível e com tamanho real para a
            # janela remota entrar nela. Quem chama pela detecção
            # passa selecionar=False se outra aba está na tela,
            # para não roubar o foco do técnico.
            self.selecionar_sessao(connection_id)
        if self._conexoes_dentro_app():
            self._criar_pagina_sessao(connection_id)
            if not self.tentar_encaixar_sessao(connection_id):
                # Connected recem-chegado: agenda o encaixe para
                # depois da estabilizacao; o tick de 1s tambem
                # tenta, entao nao depende so deste timer.
                QTimer.singleShot(
                    int(ESTABILIZACAO_APOS_CONNECTED.total_seconds()
                        * 1000) + 100,
                    lambda cid=connection_id:
                        self._tentar_encaixar_se_preciso(cid),
                )
        self.atualizar_status_sessoes()
        self.atualizar_dados_interface()
        return True

    def _pode_encaixar_automatico(self, sessao, agora=None):
        """Automatico apos confirmacao + estabilizacao.

        Confirmacao = IPC connected OU janela estavel sem IPC
        (log real: IPC nunca chegou; sem a segunda via o
        automatico nunca disparava).
        """
        if sessao.get("teste"):
            return True
        if sessao.get("nao_encaixar_automatico"):
            return False
        if sessao.get("estado_conexao") != "conectada":
            return False
        confirmado_em = (
            sessao.get("ipc_connected_em")
            or sessao.get("confirmada_sem_ipc_em")
        )
        if confirmado_em is None:
            return False
        agora = agora or datetime.now()
        return agora - confirmado_em >= ESTABILIZACAO_APOS_CONNECTED

    def liberar_sessao_para_separada(self, connection_id,
                                     motivo="", automatica=False):
        """Desencaixa sem perder aba/atendimento/cronometro.

        E a recuperacao garantida: a sessao continua viva na
        janela separada do RustDesk (comprovadamente funciona),
        a aba continua, o atendimento nao e finalizado e o
        cronometro nao reinicia. Depois de liberar, o encaixe
        automatico nao tenta de novo sozinho; so o botao
        Tentar encaixar reabre a tentativa.
        """
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None:
            return False
        janela = sessao.get("janela")
        if sessao.get("encaixada") and janela is not None:
            try:
                self.gerenciador_janela.liberar(janela)
            except Exception:
                pass
            try:
                self.gerenciador_janela.trazer_para_frente(janela)
            except Exception:
                pass
        sessao["encaixada"] = False
        sessao["encaixada_em"] = None
        sessao["encaixe_forcado_sem_connected"] = False
        sessao["encaixe_manual"] = False
        sessao["falhas_saude_encaixe"] = 0
        sessao["nao_encaixar_automatico"] = True
        pagina = sessao.get("pagina")
        if pagina is not None:
            pagina.mostrar_separada(
                motivo or (
                    "A tela foi aberta em janela separada. "
                    "A conexao continua funcionando nela; a aba, "
                    "o atendimento e o cronometro continuam aqui."
                ),
                pode_trazer=janela is not None,
            )
            pagina.definir_pode_encerrar(
                janela is not None or bool(sessao.get("teste"))
            )
        self._atualizar_subtitulo_sessao(connection_id)
        _log_encaixe(
            f"sessao {connection_id} liberada para janela "
            f"separada ({'automatica' if automatica else 'manual'}): "
            f"{motivo}"
        )
        return True

    def _vigiar_sessoes_encaixadas(self):
        """Vigia a cada tick de 1s, sem derrubar encaixe vivo.

        Encaixe MANUAL nunca e liberado por prazo nem por falta
        de IPC/confirmacao (log 01/01: liberava apos 15s e para
        o usuario era "desencaixa sozinho"). So libera por saude
        afirmada ruim prolongada, com motivo exato no log.
        Geometria da aba na tela e reaplicada a cada tick.
        """
        agora = datetime.now()
        for connection_id, sessao in list(
            self.sessoes_ativas.items()
        ):
            if not sessao.get("encaixada"):
                continue
            pagina = sessao.get("pagina")
            janela = sessao.get("janela")
            na_tela = bool(
                pagina is not None
                and (not hasattr(self, "pages")
                     or self.pages.currentWidget() is pagina)
            )
            if na_tela and janela is not None:
                # Filha que encolhe/desloca sozinha volta ao
                # tamanho exato da area sem esperar resize da aba.
                self._redimensionar_sessao(connection_id)
            detalhada = getattr(
                self.gerenciador_janela,
                "saude_encaixe_detalhada", None)
            if janela is None or pagina is None:
                continue
            try:
                if detalhada is not None:
                    saudavel, motivo = detalhada(
                        janela, pagina.area_encaixe)
                else:
                    saudavel = self.gerenciador_janela.saude_encaixe(
                        janela, pagina.area_encaixe)
                    motivo = f"saude={saudavel}"
            except Exception as erro:
                saudavel, motivo = None, f"erro: {erro!r}"
            if saudavel is False:
                sessao["falhas_saude_encaixe"] = (
                    sessao.get("falhas_saude_encaixe", 0) + 1
                )
                _log_encaixe(
                    f"sessao {connection_id} saude do encaixe "
                    f"falha {sessao['falhas_saude_encaixe']}/"
                    f"{FALHAS_SAUDE_PARA_LIBERAR}: {motivo}"
                )
                if (sessao["falhas_saude_encaixe"]
                        >= FALHAS_SAUDE_PARA_LIBERAR):
                    _log_encaixe(
                        f"sessao {connection_id} liberacao "
                        f"automatica por saude: {motivo}"
                    )
                    self.liberar_sessao_para_separada(
                        connection_id,
                        "A tela encaixada saiu do lugar e foi "
                        "aberta em janela separada. A conexao "
                        "continua nela; aba, atendimento e "
                        "cronometro continuam aqui.",
                        automatica=True,
                    )
            elif saudavel is True:
                sessao["falhas_saude_encaixe"] = 0
            # None = nao da para afirmar (ancestral oculto etc.):
            # nao conta falha nem libera encaixe vivo do usuario.

    def _varrer_sessao(self, connection_id, forcar=False):
        """Uma varredura completa atrás da janela desta sessão.

        Roda a cada segundo (tick) enquanto a sessão aguarda a
        janela e na hora quando o técnico clica em Tentar
        encaixar. Cada varredura vai para o log com as janelas
        vistas e o motivo de cada descarte. Devolve a janela
        escolhida ou None.
        """
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None or sessao.get("encaixada"):
            return sessao.get("janela") if sessao else None
        if sessao.get("janela") is not None:
            if forcar:
                _log_encaixe(
                    f"sessao {connection_id} varredura forcada: "
                    f"janela {sessao['janela'].window_id} ja "
                    "identificada")
            return sessao["janela"]
        agora = datetime.now()
        deadline = sessao.get("deteccao_deadline")
        if forcar:
            # Botão Tentar encaixar: varredura nova completa já,
            # mesmo depois do timeout, e prazo reaberto.
            sessao["deteccao_deadline"] = (
                agora + TIMEOUT_DETECCAO_JANELA
            )
            sessao["deteccao_encerrada"] = False
        elif deadline is not None and agora > deadline:
            if not sessao.get("deteccao_encerrada"):
                sessao["deteccao_encerrada"] = True
                _log_encaixe(
                    f"sessão {connection_id}: detecção automática "
                    "encerrada por timeout; Tentar encaixar "
                    "força nova varredura"
                )
            return None
        if sessao.get("teste"):
            try:
                return self._localizar_janela_sessao(sessao)
            except Exception:
                return None
        excluir = [
            outra["janela"].window_id
            for outra in self.sessoes_ativas.values()
            if outra.get("janela") is not None
        ] + [
            outra["janela_sessao_provavel_id"]
            for outra in self.sessoes_ativas.values()
            if outra is not sessao
            and outra.get("janela_sessao_provavel_id")
        ]
        conhecidas = sessao.setdefault(
            "janelas_conhecidas",
            set(sessao.get("janelas_antes") or ()),
        )
        snapshot = bool(
            sessao.get("snapshot_janelas_realizado")
            or sessao.get("janelas_antes")
        )
        listar = getattr(self.gerenciador_janela, "listar_janelas", None)
        if listar is None:
            # Gerenciador sem listagem (dublês antigos): caminho
            # de localização anterior, sem aprendizagem.
            localizar = getattr(
                self.gerenciador_janela, "localizar_sessao", None
            )
            if localizar is not None:
                return localizar(
                    peer_id=sessao["peer_id"],
                    excluir_ids=excluir,
                    ids_antes=sessao.get("janelas_antes") or (),
                    processo_esperado=(
                        self._processo_rustdesk_esperado()
                    ),
                )
            return self._localizar_janela_sessao(sessao)
        try:
            janelas = listar()
        except Exception as erro:
            _log_encaixe(
                f"sessão {connection_id}: varredura falhou ao "
                f"listar janelas: {erro}"
            )
            return None
        candidatas, avaliacoes = avaliar_janelas_sessao(
            janelas,
            peer_id=sessao["peer_id"],
            excluir_ids=excluir,
            ids_antes=sessao.get("janelas_antes") or (),
            processo_esperado=self._processo_rustdesk_esperado(),
            ids_conhecidas=conhecidas,
            snapshot_realizado=snapshot,
            conectado=(
                sessao.get("estado_conexao") == "conectada"
            ),
            pid_proprio=os.getpid(),
        )
        escolhida = selecionar_candidata(
            candidatas, sessao["peer_id"],
            snapshot_realizado=snapshot,
        )
        # Sem spam: varredura idêntica à anterior (mesmas
        # janelas/motivos/escolhida) não repete as linhas a cada
        # segundo; loga mudança, força ou resumo a cada 30s.
        assinatura = (
            tuple(
                (j.window_id, j.largura, j.altura, c, m)
                for j, c, m in avaliacoes
            ),
            escolhida.window_id if escolhida else None,
            sessao.get("estado_conexao"),
            sessao.get("principal_provavel_id"),
        )
        agora_log = datetime.now()
        ultimo_log = sessao.get("ultimo_log_varredura")
        repetir_log = bool(
            forcar
            or sessao.get("assinatura_varredura") != assinatura
            or ultimo_log is None
            or (agora_log - ultimo_log).total_seconds() >= 30
        )
        if repetir_log:
            sessao["assinatura_varredura"] = assinatura
            sessao["ultimo_log_varredura"] = agora_log
            _log_encaixe(
                f"sessão {connection_id} varredura"
                + (" forçada" if forcar else "")
                + f": {len(avaliacoes)} janela(s) grande(s)/"
                f"RustDesk, {len(candidatas)} candidata(s), "
                f"escolhida="
                f"{escolhida.window_id if escolhida else None}, "
                f"estado={sessao.get('estado_conexao')}, "
                f"snapshot_realizado={snapshot}, "
                f"conhecidas={sorted(conhecidas)}, "
                f"principal_provavel="
                f"{sessao.get('principal_provavel_id')}"
            )
            for janela, eh_candidata, motivo in avaliacoes:
                _log_encaixe(
                    f"  janela {janela.window_id} "
                    f"pid={janela.pid} "
                    f"ppid={getattr(janela, 'ppid', None)} "
                    f"titulo={janela.titulo!r} "
                    f"processo={janela.processo!r} "
                    f"classe={getattr(janela, 'classe', '')!r} "
                    f"tipo={getattr(janela, 'tipo', '')!r} "
                    f"{janela.largura}x{janela.altura}"
                    f"+{getattr(janela, 'x', 0)}"
                    f"+{getattr(janela, 'y', 0)} "
                    f"map_state="
                    f"{getattr(janela, 'map_state', None)} "
                    f"override="
                    f"{getattr(janela, 'override_redirect', False)} "
                    f"pai={getattr(janela, 'pai_id', None)} "
                    f"nova={janela.window_id not in conhecidas} "
                    f"candidata={eh_candidata}: {motivo}"
                )
        # Registra quando cada janela grande do RustDesk foi
        # vista pela primeira vez: a ordem de surgimento é o que
        # separa principal de sessão quando as duas existem.
        vistas_em = sessao.setdefault("janelas_vistas_em", {})
        for janela, _c, _m in avaliacoes:
            if (
                janela.area >= 500 * 350
                and eh_janela_rustdesk(
                    janela, self._processo_rustdesk_esperado()
                )
            ):
                vistas_em.setdefault(janela.window_id, agora_log)
        # Principal provável só é a janela que JÁ EXISTIA antes
        # do clique (snapshot). A primeira genérica que surge
        # DEPOIS do clique não é principal: no fluxo --connect
        # ela é a própria janela da sessão (log real 25/12).
        if sessao.get("principal_provavel_id") is None:
            for janela, _c, _m in avaliacoes:
                if (
                    janela.window_id
                    in (sessao.get("janelas_antes") or ())
                    and janela.area >= 500 * 350
                    and eh_janela_rustdesk(
                        janela,
                        self._processo_rustdesk_esperado(),
                    )
                ):
                    sessao["principal_provavel_id"] = (
                        janela.window_id
                    )
                    break
        if escolhida is None and len(candidatas) > 1:
            # Duas genéricas grandes depois do clique: a que
            # surgiu primeiro é a principal, a posterior é a
            # sessão. Surgiram na mesma varredura = ambíguo.
            genericas = [
                j for j in candidatas
                if titulo_generico(j, sessao["peer_id"])
                and eh_janela_rustdesk(
                    j, self._processo_rustdesk_esperado()
                )
            ]
            if len(genericas) == len(candidatas):
                ordenadas = sorted(
                    genericas,
                    key=lambda j: vistas_em.get(
                        j.window_id, agora_log
                    ),
                )
                if (
                    vistas_em.get(ordenadas[0].window_id)
                    < vistas_em.get(ordenadas[-1].window_id)
                ):
                    sessao["principal_provavel_id"] = (
                        ordenadas[0].window_id
                    )
                    conhecidas.add(ordenadas[0].window_id)
                    escolhida = ordenadas[-1]
                    _log_encaixe(
                        f"sessão {connection_id}: duas janelas "
                        "genéricas após o clique; a primeira "
                        f"({ordenadas[0].window_id}) é a "
                        "principal, a posterior "
                        f"({escolhida.window_id}) é a sessão"
                    )
        if escolhida is not None:
            # Identificar nao e encaixar: enquanto nao houver IPC
            # connected, a janela fica separada e utilizavel
            # (senha/autorizacao nela). Quem decide o momento do
            # encaixe e _pode_encaixar_automatico / botao manual.
            if sessao.get("janela_sessao_provavel_id") != escolhida.window_id:
                sessao["janela_sessao_provavel_id"] = escolhida.window_id
                sessao["janela_provavel_desde"] = vistas_em.get(
                    escolhida.window_id, agora_log)
                _log_encaixe(
                    f"sessao {connection_id}: janela "
                    f"{escolhida.window_id} identificada como a da "
                    f"sessao (estado={sessao.get('estado_conexao')}); "
                    "encaixe automatico apos confirmacao "
                    "(IPC ou janela estavel) + estabilizacao")
            return escolhida
        return None

    def _janela_atualizada(self, sessao):
        """Relê a janela identificada na listagem atual, se houver."""
        janela = sessao.get("janela")
        listar = getattr(self.gerenciador_janela, "listar_janelas", None)
        if janela is None or listar is None:
            return janela
        try:
            for atual in listar():
                if int(atual.window_id) == int(janela.window_id):
                    sessao["janela"] = atual
                    pagina = sessao.get("pagina")
                    if pagina is not None:
                        pagina.janela = atual
                    return atual
        except Exception:
            pass
        return janela

    def _confirmar_por_janela_estavel(self, connection_id):
        """Confirma sem IPC: janela mapeada/estável por alguns s.

        Evidência real (log 01/01): janela 912x713 mapeada,
        processo RustDesk filho do Maxcast, viva por dezenas de
        segundos e nenhum IPC. Esperar 45s e ainda não encaixar
        automático era o que obrigava o botão manual. Aqui, após
        CONFIRMACAO_JANELA_ESTAVEL_SEM_IPC com mesmo tamanho e
        map_state viewável, confirma atendimento e libera o
        automático (que ainda espera a estabilização curta).
        Mudança de tamanho/estado reinicia a contagem.
        """
        sessao = self.sessoes_ativas.get(connection_id)
        if (
            sessao is None or sessao.get("teste")
            or sessao.get("estado_conexao") != "aguardando"
            or sessao.get("janela") is None
        ):
            return False
        deadline = sessao.get("deteccao_deadline")
        if deadline is not None and datetime.now() > deadline:
            return False
        janela = self._janela_atualizada(sessao)
        agora = datetime.now()
        map_state = getattr(janela, "map_state", None)
        mapeada = map_state is None or int(map_state) == 2
        grande = janela.largura >= 400 and janela.altura >= 300
        assinatura = (janela.window_id, janela.largura,
                      janela.altura, map_state)
        if not (mapeada and grande):
            sessao["janela_estavel_desde"] = None
            sessao["assinatura_janela_estavel"] = None
            return False
        if sessao.get("assinatura_janela_estavel") != assinatura:
            sessao["assinatura_janela_estavel"] = assinatura
            # Identificada ha muito tempo e ainda a mesma janela
            # mapeada: o tempo desde a identificacao conta.
            identificada = sessao.get("janela_identificada_em")
            sessao["janela_estavel_desde"] = (
                identificada if identificada is not None
                and identificada < agora else agora)
            if agora - sessao["janela_estavel_desde"] < (
                    CONFIRMACAO_JANELA_ESTAVEL_SEM_IPC):
                return False
        desde = sessao.get("janela_estavel_desde")
        if desde is None:
            sessao["janela_estavel_desde"] = agora
            return False
        if agora - desde < CONFIRMACAO_JANELA_ESTAVEL_SEM_IPC:
            return False
        # Janela estavel mas toda branca = pagina de espera do
        # RustDesk, host ainda nao aceitou (foto 02/01). Nao
        # confirma, nao encaixa o retangulo branco e nao registra
        # atendimento: segue aguardando o aceite pintar a tela.
        if janela_sessao_pintando(janela) is False:
            if not sessao.get("avisou_janela_branca"):
                sessao["avisou_janela_branca"] = True
                _log_encaixe(
                    f"sessao {connection_id} janela toda branca "
                    "(pagina de espera do RustDesk): nao confirmo "
                    "nem encaixo; aguardando aceite no PC do "
                    "cliente pintar a tela")
            self._avisar_aguardando(connection_id, forcar=True)
            return False
        self._confirmar_sessao(
            connection_id, janela, selecionar=False,
            via_janela_estavel=True,
        )
        return True

    def _detectar_janelas_sessoes(self, forcar=False,
                                  connection_id_alvo=None):
        """Procura a janela das sessões aguardando/sem encaixe.

        Chamado a cada segundo pelo tick de cronômetros enquanto
        houver sessão sem janela encaixada — a janela da sessão
        só existe depois da autorização, então uma varredura só
        no clique (evidência do log real) nunca a encontra.
        """
        for connection_id, sessao in list(self.sessoes_ativas.items()):
            if (
                connection_id_alvo is not None
                and connection_id != connection_id_alvo
            ):
                continue
            if sessao.get("encaixada"):
                continue
            if not self._conexoes_dentro_app():
                continue
            aguardando = sessao.get("estado_conexao") == "aguardando"
            if sessao.get("janela") is not None:
                # Sem IPC: janela mapeada/estavel confirma a
                # sessao (atendimento + automatico apos
                # estabilizacao), sem esperar 45s nem exigir
                # botao manual.
                if aguardando:
                    self._confirmar_por_janela_estavel(connection_id)
                # Janela ja identificada: so encaixa quando a
                # politica permite (connected + estabilizacao).
                if self._pode_encaixar_automatico(sessao):
                    self.tentar_encaixar_sessao(connection_id)
                continue
            if sessao.get("window_id"):
                # IPC informou a janela: nao localizar por
                # varredura; encaixa nela apos estabilizar.
                if self._pode_encaixar_automatico(sessao):
                    self.tentar_encaixar_sessao(connection_id)
                continue
            try:
                janela = self._varrer_sessao(
                    connection_id, forcar=forcar
                )
            except Exception:
                janela = None
            if janela is not None:
                sessao["janela"] = janela
                sessao["janela_identificada_em"] = datetime.now()
                pagina = self._criar_pagina_sessao(connection_id)
                if pagina is not None:
                    pagina.janela = janela
                if sessao.get("teste"):
                    self._confirmar_sessao(connection_id, janela)
                elif aguardando:
                    # Nao confirma atendimento nem encaixa antes
                    # do connected: a janela separada e onde a
                    # senha/autorizacao acontece, utilizavel.
                    if pagina is not None and not sessao.get(
                        "avisou_janela_separada"
                    ):
                        sessao["avisou_janela_separada"] = True
                        pagina.mostrar_separada(
                            "A tela do cliente abriu em janela "
                            "separada. Autorize/digite a senha nela; "
                            "quando a conexao confirmar, ela entra "
                            "aqui dentro do Maxcast sozinha. Se ja "
                            "conectou, use Tentar encaixar.",
                            pode_trazer=True,
                        )
                        pagina.definir_pode_encerrar(True)
                    _log_encaixe(
                        f"sessao {connection_id}: janela "
                        f"{janela.window_id} identificada "
                        "aguardando connected; mantida separada")
                elif self._pode_encaixar_automatico(sessao):
                    self.tentar_encaixar_sessao(connection_id)
            elif aguardando:
                self._avisar_aguardando(connection_id)
            elif self._pode_encaixar_automatico(sessao):
                # Conectada e estabilizada, mas janela nao
                # localizada: tentar mostra o fallback honesto.
                self.tentar_encaixar_sessao(connection_id)

    def _avisar_aguardando(self, connection_id, forcar=False):
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None or sessao.get("avisou_aguardando"):
            return
        decorridos = (
            datetime.now() - sessao["inicio"]
        ).total_seconds()
        # Janela branca provada (forcar): avisa na hora dentro
        # da aba, sem deixar retangulo branco sem explicacao
        # por 20s. Sem janela ainda, espera os 20s de sempre.
        if decorridos < 20 and not forcar:
            return
        sessao["avisou_aguardando"] = True
        pagina = sessao.get("pagina")
        if pagina is not None:
            pagina.mostrar_aguardando(
                "Aguardando o cliente aceitar no PC dele — a "
                "tela ainda não conectou. Se não chegou nenhum "
                "pedido para aceitar lá, feche e abra o "
                "Maxcast Assist (Cliente) de novo no PC dele e "
                "confira o código. Assim que ele aceitar, a "
                "tela entra aqui dentro do Maxcast."
            )
            pagina.definir_pode_encerrar(True)

    def processar_evento_ipc(self, evento):
        self._ipc_eventos_recebidos = (
            getattr(self, "_ipc_eventos_recebidos", 0) + 1)
        self._ipc_ultimo_evento = str(evento.event)
        if evento.event == "authorization_pending":
            self._sessoes_pendentes[evento.connection_id] = evento
            existente = self._encontrar_sessao(
                evento.connection_id, evento.peer_id
            )
            if existente is None:
                # Conexão que não nasceu nesta interface: a aba
                # aguardando aparece mesmo assim.
                existente = self.adicionar_sessao(
                    evento.connection_id,
                    evento.peer_name or self._nome_sessao_padrao(
                        evento.peer_id
                    ),
                    evento.peer_platform,
                    peer_id=evento.peer_id,
                    window_id=evento.window_id,
                    process_id=evento.process_id,
                    window_title=evento.window_title,
                    estado_conexao="aguardando",
                    selecionar=False,
                )
            sessao = self.sessoes_ativas.get(existente)
            if sessao is not None:
                sessao["ipc_connection_id"] = evento.connection_id
                sessao["ipc_autorizacao_pendente"] = True
                self._atualizar_dados_sessao(
                    existente, evento.peer_name,
                    evento.peer_platform, evento.peer_id,
                )
                # authorization_pending NAO encaixa: foi encaixar
                # nessa fase que travou em "Conectando..." no
                # teste real. So identifica a janela; ela fica
                # separada e utilizavel ate o connected.
                _log_encaixe(
                    "evento IPC authorization_pending recebido "
                    f"(conexao {evento.connection_id}); "
                    "identificando a janela, sem encaixar ainda"
                )
                self._detectar_janelas_sessoes(
                    connection_id_alvo=existente
                )
            mensagem = "Aguardando autorização do dispositivo..."
            if hasattr(self, "connection_feedback"):
                self.connection_feedback.setText(mensagem)
            if hasattr(self, "dashboard_feedback"):
                self.dashboard_feedback.setText(mensagem)
            return

        if evento.event == "connected":
            pendente = self._sessoes_pendentes.pop(
                evento.connection_id, None
            )
            peer_id = evento.peer_id or (
                pendente.peer_id if pendente else ""
            )
            existente = self._encontrar_sessao(
                evento.connection_id, peer_id
            )
            if existente is None:
                existente = self.adicionar_sessao(
                    evento.connection_id,
                    evento.peer_name or (
                        pendente.peer_name if pendente else ""
                    ) or self._nome_sessao_padrao(peer_id),
                    evento.peer_platform or (
                        pendente.peer_platform if pendente else ""
                    ),
                    peer_id=peer_id,
                    window_id=evento.window_id or (
                        pendente.window_id if pendente else None
                    ),
                    process_id=evento.process_id or (
                        pendente.process_id if pendente else None
                    ),
                    window_title=evento.window_title or (
                        pendente.window_title if pendente else ""
                    ),
                    estado_conexao="aguardando",
                    selecionar=False,
                )
            sessao = self.sessoes_ativas[existente]
            sessao["ipc_connection_id"] = evento.connection_id
            if evento.window_id and not sessao.get("janela"):
                sessao["window_id"] = evento.window_id
                sessao["process_id"] = evento.process_id
                sessao["window_title"] = evento.window_title
            self._atualizar_dados_sessao(
                existente,
                evento.peer_name or (
                    pendente.peer_name if pendente else ""
                ),
                evento.peer_platform or (
                    pendente.peer_platform if pendente else ""
                ),
                peer_id,
            )
            _log_encaixe(
                "evento IPC connected recebido "
                f"(conexão {evento.connection_id}, "
                f"window_id={evento.window_id}, "
                f"pid={evento.process_id})"
            )
            self._notificar_conexao(evento)
            self._confirmar_sessao(existente, via_ipc=True)
            if sessao.get("encaixada"):
                # Connected chegou com a janela já encaixada:
                # reforça geometria/redesenho para o conteúdo
                # sair do "Conectando..." para a tela remota.
                for atraso in (0, 600, 2000):
                    QTimer.singleShot(
                        atraso,
                        lambda cid=existente:
                            self._redimensionar_sessao(cid),
                    )

            if hasattr(self, "connection_feedback"):
                self.connection_feedback.setText(
                    "Conexão estabelecida. Atendimento em andamento."
                )

        elif evento.event == "disconnected":
            _log_encaixe(
                f"sessao {evento.connection_id} encerrada: "
                "motivo=IPC disconnected (desconexao real do "
                "outro lado)")
            self._sessoes_pendentes.pop(evento.connection_id, None)
            existente = self._encontrar_sessao(
                evento.connection_id, evento.peer_id
            )
            if existente is not None:
                sessao = self.sessoes_ativas[existente]
                if sessao.get("atendimento_iniciado"):
                    self.banco_atendimentos.finalizar_atendimento(
                        existente
                    )
                self.remover_sessao(
                    existente, motivo="IPC disconnected")
            else:
                self.banco_atendimentos.finalizar_atendimento(
                    evento.connection_id
                )
                self.remover_sessao(
                    evento.connection_id,
                    motivo="IPC disconnected")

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

    def adicionar_sessao(self, connection_id, nome="", plataforma="",
                         peer_id="", window_id=None, process_id=None,
                         window_title="", teste=False,
                         estado_conexao="conectada", selecionar=True,
                         janelas_antes=None,
                         snapshot_janelas_realizado=False):
        if connection_id in self.sessoes_ativas:
            # Evento repetido pode trazer a janela que faltava.
            sessao = self.sessoes_ativas[connection_id]
            if window_id and not sessao.get("janela"):
                sessao["window_id"] = window_id
                sessao["process_id"] = process_id
                sessao["window_title"] = window_title
                self.tentar_encaixar_sessao(connection_id)
            return connection_id
        self.sessoes_ativas[connection_id] = {
            "nome": nome or "",
            "plataforma": plataforma or "",
            "peer_id": peer_id or "",
            "window_id": window_id,
            "process_id": process_id,
            "window_title": window_title or "",
            "inicio": datetime.now(),
            "pagina": None,
            "janela": None,
            "encaixada": False,
            # Sessão fictícia do modo de teste: nunca grava
            # atendimento no banco.
            "teste": bool(teste),
            "estado_conexao": estado_conexao,
            "ipc_connection_id": None,
            "atendimento_iniciado": False,
            "janelas_antes": set(janelas_antes or ()),
            # Snapshot vazio também é snapshot: distingue de
            # "não sei o que havia antes do clique".
            "snapshot_janelas_realizado": bool(
                snapshot_janelas_realizado or janelas_antes
            ),
            # Janelas conhecidas de antes do clique; a principal
            # provável só pode ser uma delas. A genérica única
            # que surge depois do clique é sessão provável.
            "janelas_conhecidas": set(janelas_antes or ()),
            "principal_provavel_id": None,
            "janela_sessao_provavel_id": None,
            "janela_provavel_desde": None,
            "janelas_vistas_em": {},
            "deteccao_deadline": (
                datetime.now() + TIMEOUT_DETECCAO_JANELA
            ),
            "deteccao_encerrada": False,
            "avisou_aguardando": False,
            "ipc_autorizacao_pendente": False,
            "ipc_connected_em": None,
            "encaixada_em": None,
            "encaixe_forcado_sem_connected": False,
            "nao_encaixar_automatico": False,
            "falhas_saude_encaixe": 0,
            "avisou_janela_separada": False,
            "janela_identificada_em": None,
            "encaixe_manual": False,
            "confirmada_sem_ipc_em": None,
            "janela_estavel_desde": None,
            "assinatura_janela_estavel": None,
        }
        self.barra_sessoes.adicionar_aba(
            connection_id, nome, plataforma
        )
        self.barra_sessoes.atualizar_aba(
            connection_id, nome, plataforma,
            aguardando=estado_conexao == "aguardando",
        )
        if estado_conexao == "conectada":
            self._registrar_atendimento_sessao(connection_id)
        if self._conexoes_dentro_app():
            pagina = self._criar_pagina_sessao(connection_id)
            if estado_conexao == "aguardando":
                if pagina is not None:
                    pagina.mostrar_aguardando()
                    # Encerrar aqui só cancela a espera nesta aba
                    # (ex.: cliente recusou); não finge encerrar
                    # uma sessão que ainda nem abriu.
                    pagina.definir_pode_encerrar(True)
                    pagina.botao_encerrar.setToolTip(
                        "Cancelar a espera e fechar esta aba"
                    )
            else:
                self.tentar_encaixar_sessao(connection_id)
                # A janela do RustDesk pode demorar um instante
                # para aparecer; tenta de novo sem travar.
                for atraso in (600, 1800, 3500):
                    QTimer.singleShot(
                        atraso,
                        lambda cid=connection_id:
                            self._tentar_encaixar_se_preciso(cid),
                    )
        if selecionar:
            self.selecionar_sessao(connection_id)
        self.atualizar_status_sessoes()
        return connection_id

    # -- modo escondido de teste -------------------------------------
    def iniciar_sessao_teste(self):
        """Abre a janela fictícia e a sessão de teste já encaixável.

        A janela é um processo filho de verdade e entra pelo mesmo
        caminho de localização/validação/container de uma sessão
        real; a única diferença é a validação conferir o PID e o
        título exatos do processo que nós mesmos abrimos. Nada é
        gravado no banco de atendimentos.
        """
        if CONNECTION_ID_TESTE in self.sessoes_ativas:
            return False
        # Mesmo caminho de uma conexão real sem IPC: fotografa as
        # janelas de antes, cria a aba "aguardando" e deixa a
        # detecção ativa encontrar a janela e confirmar a sessão.
        janelas_antes = self._snapshot_janelas_rustdesk()
        processo = None
        try:
            ambiente = dict(os.environ)
            ambiente.pop("MAXCAST_TESTE_SESSAO", None)
            processo = subprocess.Popen(
                [sys.executable, "-m", "app.ui.sessao_teste"],
                cwd=str(Path(__file__).resolve().parents[2]),
                env=ambiente,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            processo = None
        self._processo_teste = processo
        self.adicionar_sessao(
            CONNECTION_ID_TESTE,
            NOME_TESTE,
            "Teste local",
            peer_id=CODIGO_TESTE,
            process_id=processo.pid if processo is not None else None,
            window_title=TITULO_JANELA_TESTE,
            teste=True,
            estado_conexao="aguardando",
            selecionar=False,
            janelas_antes=janelas_antes,
            snapshot_janelas_realizado=True,
        )
        for atraso in (150, 500, 1200):
            QTimer.singleShot(atraso, self._detectar_janelas_sessoes)
        self._detectar_janelas_sessoes()
        if processo is None:
            pagina = self.sessoes_ativas[CONNECTION_ID_TESTE].get(
                "pagina"
            )
            if pagina is not None:
                pagina.mostrar_separada(
                    "Não foi possível abrir a janela de teste.",
                    pode_trazer=False,
                )
                pagina.definir_pode_encerrar(True)
        return True

    def _encerrar_processo_teste(self):
        processo = self._processo_teste
        self._processo_teste = None
        if processo is None:
            return
        try:
            if processo.poll() is None:
                processo.terminate()
                try:
                    processo.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    processo.kill()
        except OSError:
            pass

    def remover_sessao(self, connection_id, motivo=None):
        sessao = self.sessoes_ativas.pop(connection_id, None)
        if sessao is None:
            return
        # Todo encerramento vai para o log com o motivo:
        # clicar dentro do Maxcast nunca e um deles.
        _log_encaixe(
            f"sessao {connection_id} removida: "
            f"motivo={motivo or 'nao informado'}")
        pagina = sessao.get("pagina")
        era_atual = (
            pagina is not None
            and hasattr(self, "pages")
            and self.pages.currentWidget() is pagina
        )
        if pagina is not None and hasattr(self, "pages"):
            self.pages.removeWidget(pagina)
            pagina.setParent(None)
            pagina.deleteLater()
        # A aba some; se era a selecionada, a barra seleciona outra
        # sessão restante (sem desconectar nenhuma).
        selecionada = self.barra_sessoes.remover_aba(connection_id)
        if hasattr(self, "atendimentos_page"):
            self.atendimentos_page.selecionar_sessao(selecionada)
        if era_atual:
            if selecionada is not None and self._conexoes_dentro_app():
                self.selecionar_sessao(selecionada)
            else:
                self.show_page(2)
        self.atualizar_status_sessoes()

    # -- conexão dentro do app ---------------------------------------
    def _conexoes_dentro_app(self):
        # No modo de teste o encaixe é justamente o que se quer
        # validar, mesmo se a configuração estiver desligada (sem
        # alterar a configuração salva).
        if getattr(self, "modo_teste", False):
            return True
        return bool(getattr(self.config, "conexoes_dentro_app", True))

    def _criar_pagina_sessao(self, connection_id):
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None or sessao.get("pagina") is not None:
            return sessao.get("pagina") if sessao else None
        pagina = PaginaSessaoRemota(
            connection_id,
            nome=sessao["nome"],
            peer_id=sessao["peer_id"],
            plataforma=sessao["plataforma"],
            cores=THEMES[self.current_theme],
            inicio=sessao["inicio"],
        )
        pagina.tentar_encaixar_solicitado.connect(
            lambda cid: self.tentar_encaixar_sessao(
                cid, forcar_varredura=True
            )
        )
        pagina.trazer_frente_solicitado.connect(
            self.trazer_sessao_para_frente
        )
        if hasattr(pagina, "liberar_solicitado"):
            pagina.liberar_solicitado.connect(
                lambda cid: self.liberar_sessao_para_separada(cid)
            )
        pagina.encerrar_solicitado.connect(self.encerrar_sessao)
        pagina.ao_redimensionar_area = self._redimensionar_sessao
        pagina.ao_clicar_area = self._focar_sessao_encaixada
        sessao["pagina"] = pagina
        self.pages.addWidget(pagina)
        return pagina

    def _tentar_encaixar_se_preciso(self, connection_id):
        sessao = self.sessoes_ativas.get(connection_id)
        if (
            sessao is not None
            and self._conexoes_dentro_app()
            and not sessao.get("encaixada")
        ):
            self.tentar_encaixar_sessao(connection_id)

    def _localizar_janela_sessao(self, sessao):
        excluir = [
            outra["janela"].window_id
            for outra in self.sessoes_ativas.values()
            if outra.get("janela") is not None
        ]
        extras = {}
        if sessao.get("teste"):
            # Validação estrita da janela que nós mesmos abrimos.
            extras = {
                "pid_esperado": sessao.get("process_id"),
                "titulo_esperado": sessao.get("window_title", ""),
            }
        return self.gerenciador_janela.localizar(
            peer_id=sessao["peer_id"],
            peer_name=sessao["nome"],
            excluir_ids=excluir,
            **extras,
        )

    def _preparar_area_encaixe(self, pagina):
        """Garante o tamanho REAL da área antes do reparent.

        Log real: encaixe feito numa área de 640x480 (padrão de
        widget nunca mostrado), com a janela do Maxcast em
        1380x850 — margem preta, janela menor e fantasma. Se a
        página ainda não é a atual, dimensiona ela pelo tamanho
        da pilha de páginas e ativa o layout antes de encaixar.
        """
        pagina.mostrar_encaixe(None)
        if hasattr(self, "pages") and self.pages.width() > 0:
            if self.pages.currentWidget() is not pagina:
                pagina.resize(self.pages.size())
        if pagina.layout() is not None:
            pagina.layout().activate()
        pagina.area_encaixe.updateGeometry()
        area = pagina.area_encaixe
        if (
            hasattr(self, "pages")
            and self.pages.width() > 700
            and area.width() <= 640
        ):
            # Layout ainda não assentou: estima pela pilha
            # (barra fina + rodapé ocupam ~80px verticais).
            area.resize(
                self.pages.width(),
                max(self.pages.height() - 80, 240),
            )
        _log_encaixe(
            f"área de encaixe preparada: {area.width()}x"
            f"{area.height()} (página atual: "
            f"{hasattr(self, 'pages') and self.pages.currentWidget() is pagina})"
        )

    def tentar_encaixar_sessao(self, connection_id,
                               forcar_varredura=False):
        """Botao/automatico: NENHUM erro de encaixe fecha o app.

        Relato real 01/01 23:37: clicar Tentar encaixar fechou o
        sistema inteiro. Qualquer excecao aqui vira log com
        traceback, aviso na aba e janela separada, mantendo
        sessao/aba/atendimento/cronometro.
        """
        try:
            return self._tentar_encaixar_sessao(
                connection_id, forcar_varredura=forcar_varredura)
        except Exception:
            import traceback

            _log_encaixe(
                f"ERRO inesperado ao tentar encaixar sessao "
                f"{connection_id} (app segue aberto):\n"
                + traceback.format_exc()
            )
            sessao = self.sessoes_ativas.get(connection_id)
            if sessao is not None:
                sessao["encaixada"] = False
                pagina = sessao.get("pagina")
                if pagina is not None:
                    try:
                        pagina.mostrar_separada(
                            "Nao foi possivel encaixar a tela "
                            "aqui. A conexao continua na janela "
                            "separada do RustDesk.",
                            pode_trazer=(
                                sessao.get("janela") is not None),
                        )
                        pagina.definir_pode_encerrar(
                            sessao.get("janela") is not None
                            or bool(sessao.get("teste")))
                    except Exception:
                        pass
            return False

    def _tentar_encaixar_sessao(self, connection_id,
                                forcar_varredura=False):
        """Tenta encaixar a janela da sessão; fallback sem quebrar.

        ``forcar_varredura`` é o botão Tentar encaixar: procura a
        janela de novo, completa, na hora — antes ele só logava
        a tentativa sem varrer (evidência do log real).
        """
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None or not self._conexoes_dentro_app():
            return False
        pagina = self._criar_pagina_sessao(connection_id)
        if sessao.get("encaixada"):
            return True
        if forcar_varredura:
            # Botao manual reabre a tentativa mesmo apos uma
            # liberacao/recuperacao anterior.
            sessao["nao_encaixar_automatico"] = False
        elif not self._pode_encaixar_automatico(sessao):
            # Automatico cedo demais = travamento conhecido.
            # Mantem separada e utilizavel, sem esconder o motivo.
            if pagina is not None and sessao.get("janela") is not None:
                pagina.mostrar_separada(
                    "A tela do cliente esta em janela separada. "
                    "Quando a conexao confirmar, ela entra aqui "
                    "dentro do Maxcast sozinha. Se ja conectou, "
                    "use Tentar encaixar.",
                    pode_trazer=True,
                )
                pagina.definir_pode_encerrar(True)
            return False
        if (
            pagina is not None
            and hasattr(self, "pages")
            and self.pages.currentWidget() is not pagina
            and sessao.get("estado_conexao") == "conectada"
            and not self._outra_sessao_na_tela(connection_id)
        ):
            # Mostra a página antes de encaixar, mas nunca rouba
            # a tela de outra aba de sessão que o técnico está
            # usando; nesse caso encaixa em segundo plano.
            self.selecionar_sessao(connection_id)
        _log_encaixe(
            f"tentando encaixar sessão {connection_id} "
            f"(janela conhecida: "
            f"{getattr(sessao.get('janela'), 'window_id', None)}, "
            f"window_id IPC: {sessao.get('window_id')})"
        )
        try:
            janela = sessao.get("janela")
            if janela is None and sessao.get("window_id"):
                janela = self.gerenciador_janela.obter(
                    sessao["window_id"]
                )
                if janela is not None and sessao.get("process_id"):
                    janela = JanelaRemota(
                        window_id=janela.window_id,
                        pid=janela.pid or sessao["process_id"],
                        titulo=janela.titulo or sessao["window_title"],
                        processo=janela.processo,
                    )
            if janela is None and sessao.get("teste"):
                janela = self._localizar_janela_sessao(sessao)
            if janela is None and not sessao.get("teste"):
                # Varredura completa (com log de motivos e
                # aprendizagem da principal), igual à periódica.
                janela = self._varrer_sessao(
                    connection_id, forcar=forcar_varredura
                )
            if janela is None:
                pagina.mostrar_separada(
                    "A janela de teste está aberta separada. "
                    "Ainda não a localizei com segurança para "
                    "encaixar aqui — tente de novo em instantes."
                    if sessao.get("teste") else
                    "A conexão está funcionando na janela do "
                    "RustDesk. Ainda não localizei essa janela com "
                    "segurança para encaixar aqui.",
                    pode_trazer=False,
                )
                # Na sessão de teste conhecemos o processo filho,
                # então o Encerrar funciona mesmo sem encaixar.
                pagina.definir_pode_encerrar(
                    bool(sessao.get("teste"))
                )
                return False
            sessao["janela"] = janela
            if sessao.get("janela_identificada_em") is None:
                sessao["janela_identificada_em"] = datetime.now()
            pagina.janela = janela
            # Mostra a área ANTES de encaixar: ela precisa estar
            # visível e com o tamanho final do layout, senão a
            # janela filha entra com tamanho velho/menor e sobra
            # margem preta com fantasma (foto real do Rodrigo).
            self._preparar_area_encaixe(pagina)
            container = self.gerenciador_janela.preparar_encaixe(
                janela, pagina.area_encaixe
            )
        except ErroEncaixe as erro:
            _log_encaixe(
                f"encaixe da sessão {connection_id} falhou: {erro}"
            )
            janela = sessao.get("janela")
            pagina.mostrar_separada(
                f"{erro} A conexão continua na janela separada "
                "do RustDesk.",
                pode_trazer=janela is not None,
            )
            pagina.definir_pode_encerrar(
                janela is not None or bool(sessao.get("teste"))
            )
            return False
        except Exception:
            # Encaixe é experimental: qualquer erro mantém a
            # conexão viva na janela separada.
            import traceback

            _log_encaixe(
                f"encaixe da sessao {connection_id} erro "
                "inesperado (app segue aberto):\n"
                + traceback.format_exc()
            )
            janela = sessao.get("janela")
            pagina.mostrar_separada(
                "Não foi possível encaixar a tela aqui. A conexão "
                "continua na janela separada do RustDesk.",
                pode_trazer=janela is not None,
            )
            pagina.definir_pode_encerrar(
                janela is not None or bool(sessao.get("teste"))
            )
            return False
        sessao["encaixada"] = True
        sessao["encaixada_em"] = datetime.now()
        sessao["falhas_saude_encaixe"] = 0
        # Manual = usuario pediu: nunca liberar por prazo.
        sessao["encaixe_manual"] = bool(forcar_varredura)
        sessao["encaixe_forcado_sem_connected"] = bool(
            not forcar_varredura
            and not sessao.get("teste")
            and sessao.get("ipc_connected_em") is None
            and sessao.get("confirmada_sem_ipc_em") is None
        )
        _log_encaixe(
            f"sessão {connection_id} encaixada na aba "
            f"(janela {getattr(janela, 'window_id', None)})"
        )
        pagina.mostrar_encaixe(container)
        # Overlay encaixado em segundo plano nao aparece sobre
        # outra aba: sincroniza visibilidade ja.
        self._sincronizar_overlays()
        self._atualizar_subtitulo_sessao(connection_id)
        pagina.definir_pode_encerrar(True)
        self.gerenciador_janela.redimensionar(
            janela, pagina.area_encaixe
        )
        # O layout e a janela filha (Flutter/GL) assentam em
        # tempos diferentes: reforça geometria+redesenho alguns
        # instantes depois, inclusive quando o conteúdo sai do
        # "Conectando..." para a tela remota de verdade.
        for atraso in (0, 600):
            QTimer.singleShot(
                atraso,
                lambda cid=connection_id:
                    self._redimensionar_sessao(cid),
            )
        if self.pages.currentWidget() is pagina:
            pagina.focar()
            self.gerenciador_janela.focar(
                janela, pagina.area_encaixe)
        return True

    def trazer_sessao_para_frente(self, connection_id):
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None:
            return False
        if sessao.get("janela") is None:
            # Localiza sem encaixar, só para trazer para frente.
            try:
                sessao["janela"] = self._localizar_janela_sessao(
                    sessao
                )
            except ErroEncaixe:
                sessao["janela"] = None
        janela = sessao.get("janela")
        pagina = sessao.get("pagina")
        if janela is None:
            if pagina is not None:
                pagina.mostrar_separada(
                    "Ainda não localizei a janela desta sessão "
                    "com segurança.",
                    pode_trazer=False,
                )
            return False
        if pagina is not None:
            pagina.janela = janela
            pagina.definir_pode_encerrar(True)
        return self.gerenciador_janela.trazer_para_frente(janela)

    def encerrar_sessao(self, connection_id):
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None:
            return False
        _log_encaixe(
            f"sessao {connection_id} encerrada: "
            "motivo=botao Encerrar do tecnico")
        if (
            sessao.get("estado_conexao") == "aguardando"
            and not sessao.get("teste")
        ):
            # Ainda não há janela nem atendimento: encerrar aqui
            # só cancela a espera e fecha a aba (ex.: o cliente
            # recusou a autorização).
            self.remover_sessao(
                connection_id,
                motivo="botao Encerrar aguardando autorizacao")
            self.atualizar_dados_interface()
            return True
        if sessao.get("teste"):
            # Fecha a janela de teste, encerra o processo filho e
            # remove a aba. Nenhum atendimento é gravado.
            janela_teste = sessao.get("janela")
            if janela_teste is not None:
                try:
                    self.gerenciador_janela.fechar(janela_teste)
                except Exception:
                    pass
            self._encerrar_processo_teste()
            self.remover_sessao(
                connection_id, motivo="botao Encerrar (teste)")
            self.atualizar_dados_interface()
            return True
        janela = sessao.get("janela")
        pagina = sessao.get("pagina")
        if janela is None:
            # Sem janela identificada com segurança, não finge
            # encerrar: o botão já fica desabilitado com tooltip.
            if pagina is not None:
                pagina.definir_pode_encerrar(False)
            return False
        if self.gerenciador_janela.fechar(janela):
            if pagina is not None:
                pagina.marcar_encerrando()
            return True
        if pagina is not None:
            pagina.mostrar_separada(
                "Não foi possível pedir o encerramento desta "
                "sessão. Feche pela janela do RustDesk ou peça "
                "ao cliente para encerrar.",
                pode_trazer=True,
            )
            pagina.definir_pode_encerrar(True)
        return False

    def changeEvent(self, evento):
        super().changeEvent(evento)
        if evento.type() in (
                QEvent.Type.WindowStateChange,
                QEvent.Type.WindowDeactivate,
                QEvent.Type.WindowActivate):
            # Minimizar/restaurar/trocar de app: overlay
            # acompanha na hora (tick de 250ms tambem confere).
            self._sincronizar_overlays()
        # Voltar para a janela do Maxcast (alt-tab, clique na
        # barra de título) devolve o foco à tela remota da aba
        # atual, senão o teclado fica preso no Maxcast e a
        # senha não digita dentro da aba.
        if evento.type() == QEvent.Type.WindowActivate and not (
                getattr(self, "_usuario_em_outro_app", False)):
            pagina = (
                self.pages.currentWidget()
                if hasattr(self, "pages") else None
            )
            for connection_id, sessao in list(
                getattr(self, "sessoes_ativas", {}).items()
            ):
                if sessao.get("pagina") is pagina:
                    self._focar_sessao_encaixada(connection_id)
                    break

    def _focar_sessao_encaixada(self, connection_id):
        sessao = self.sessoes_ativas.get(connection_id)
        if (
            sessao is not None
            and sessao.get("encaixada")
            and sessao.get("janela") is not None
        ):
            try:
                pagina = sessao.get("pagina")
                self.gerenciador_janela.focar(
                    sessao["janela"],
                    pagina.area_encaixe if pagina else None,
                )
            except Exception:
                import traceback

                _log_encaixe(
                    "erro ao focar sessao encaixada "
                    f"{connection_id}:\n" + traceback.format_exc()
                )

    def _redimensionar_sessao(self, connection_id):
        sessao = self.sessoes_ativas.get(connection_id)
        if (
            sessao is not None
            and sessao.get("encaixada")
            and sessao.get("janela") is not None
            and sessao.get("pagina") is not None
            # Página fora da tela pode estar com tamanho padrão
            # (640x480): não encolhe a janela filha; ao voltar
            # para a aba, selecionar_sessao redimensiona.
            and (
                not hasattr(self, "pages")
                or self.pages.currentWidget()
                is sessao["pagina"]
            )
        ):
            try:
                self.gerenciador_janela.redimensionar(
                    sessao["janela"], sessao["pagina"].area_encaixe
                )
            except Exception:
                import traceback

                _log_encaixe(
                    "erro ao redimensionar sessao encaixada "
                    f"{connection_id}:\n" + traceback.format_exc()
                )

    def _sincronizar_overlays(self):
        """Overlay so aparece sobre a aba da sessao na tela.

        Trocar de aba/tela, minimizar ou esconder na bandeja
        esconde a janela sobreposta (sem desconectar); voltar
        mostra de novo sobre a area, ja reposicionada. O tick de
        250ms chama isto, entao mover/redimensionar/maximizar o
        Maxcast e acompanhado sem evento dedicado.
        """
        mostrar = getattr(
            self.gerenciador_janela, "mostrar_overlay", None)
        if mostrar is None:
            return
        janela_visivel = (
            self.isVisible() and not self.isMinimized())
        # Minimizar/trocar de app: overlay some junto (relato
        # 02/01: ficou sobre a conversa). Clicar na propria
        # sessao ativa a janela overlay, nao esconde.
        ativa = None
        try:
            ativa = self.gerenciador_janela.janela_ativa_x11()
        except Exception:
            ativa = None
        # Regra de foco (relato 02/01): trocou para outro app,
        # o Maxcast NAO volta sozinho, NAO rouba foco e NAO
        # levanta overlay. So reaparece quando o tecnico volta
        # ao Maxcast por conta propria (janela ativa = Maxcast).
        estava_fora = bool(
            getattr(self, "_usuario_em_outro_app", False))
        # Clique em qualquer lugar DENTRO do Maxcast (abas,
        # barra da sessao, area em volta da janela remota)
        # NUNCA fecha nem esconde a conexao (relato 02/01:
        # clicar fora da janela RustDesk, dentro do Maxcast,
        # fechava a janela da conexao). Quem prova clique
        # interno e o proprio Qt: Maxcast e a janela ativa.
        # O _NET_ACTIVE_WINDOW sozinho nao prova saida: na
        # transicao do clique ele vem nulo ou aponta para
        # janela auxiliar/moldura fora da lista conhecida, e
        # esconder o overlay nessa hora (desmaximizar + mover
        # para fora) matava a sessao Flutter. So e "outro
        # app" com janela ativa alheia E Maxcast inativo.
        try:
            maxcast_ativo = bool(
                self.isActiveWindow()
                or QApplication.activeWindow() is self)
        except Exception:
            maxcast_ativo = False
        ids_proprios = {int(self.winId())}
        for sessao in list(
                getattr(self, "sessoes_ativas", {}).values()):
            janela_s = sessao.get("janela")
            if janela_s is not None:
                ids_proprios.add(int(janela_s.window_id))
        try:
            for topo in QApplication.topLevelWidgets():
                ids_proprios.add(int(topo.winId()))
        except Exception:
            pass
        if maxcast_ativo or (
                ativa and int(ativa) == int(self.winId())) or (
                ativa and int(ativa) in ids_proprios
                and not estava_fora):
            self._usuario_em_outro_app = False
        elif ativa and int(ativa) not in ids_proprios:
            # Outro app de verdade na frente: esconde o
            # overlay (fora da tela, sem encerrar).
            self._usuario_em_outro_app = True
            janela_visivel = False
        elif estava_fora:
            # Overlay ativo mas tecnico tinha saido, ou ativa
            # nula/transitoria com ele fora: nao e volta
            # legitima, nao mostrar nem focar.
            janela_visivel = False
        # ativa nula/transitoria com tecnico dentro: mantem
        # o estado anterior, overlay continua na aba. Nunca
        # esconder (nem encerrar) por falta de janela ativa.
        for sessao in list(
                getattr(self, "sessoes_ativas", {}).values()):
            if not sessao.get("encaixada"):
                continue
            pagina = sessao.get("pagina")
            janela = sessao.get("janela")
            if pagina is None or janela is None:
                continue
            na_tela = bool(
                janela_visivel
                and (not hasattr(self, "pages")
                     or self.pages.currentWidget() is pagina))
            try:
                mostrar(
                    janela, pagina.area_encaixe, na_tela)
            except Exception:
                pass
        # Voltou ao Maxcast por conta propria: devolve o foco
        # a sessao da aba atual uma unica vez (teclado pronto).
        if estava_fora and not getattr(
                self, "_usuario_em_outro_app", False):
            pagina = (
                self.pages.currentWidget()
                if hasattr(self, "pages") else None
            )
            for connection_id, sessao in list(
                getattr(self, "sessoes_ativas", {}).items()
            ):
                if sessao.get("pagina") is pagina:
                    self._focar_sessao_encaixada(connection_id)
                    break

    def _reaplicar_geometrias_encaixadas(self):
        """Timer rapido (250ms): tela encaixada = area inteira.

        O RustDesk/Flutter encolhe a propria janela para a
        proporcao da tela remota (relato: "abre cortado, tem
        que abrir a tela inteira"); reaplicar so a cada 1s
        deixava a tela cortada a maior parte do tempo. Ajuste
        exato e no-op silencioso, entao 250ms nao gera expose
        nem relayout quando ja esta no tamanho cheio.
        """
        self._sincronizar_overlays()
        if getattr(self, "_usuario_em_outro_app", False):
            # Tecnico em outro app: tick nao reposiciona, nao
            # sonda clique e nao foca nada (relato 02/01).
            return
        for connection_id, sessao in list(
            getattr(self, "sessoes_ativas", {}).items()
        ):
            if sessao.get("encaixada"):
                self._redimensionar_sessao(connection_id)
                # Foco por sondagem, sem grab: se o tecnico esta
                # clicando dentro da tela encaixada da aba atual,
                # devolve o foco X a filha. Nenhum evento de
                # mouse e interceptado (grab matava o mouse).
                pagina = sessao.get("pagina")
                if (
                    pagina is not None
                    and sessao.get("janela") is not None
                    and (
                        not hasattr(self, "pages")
                        or self.pages.currentWidget() is pagina
                    )
                ):
                    try:
                        focar = getattr(
                            self.gerenciador_janela,
                            "focar_se_clique_na_filha", None)
                        if focar is not None:
                            focar(
                                sessao["janela"],
                                pagina.area_encaixe,
                            )
                    except Exception:
                        pass

    def _verificar_janelas_sessoes(self):
        # Janela conhecida que sumiu = sessão encerrada do outro
        # lado; remove aba/página e finaliza o atendimento.
        for connection_id, sessao in list(
            self.sessoes_ativas.items()
        ):
            if sessao.get("teste"):
                # Janela/processo de teste sumiu (ex.: fechou a
                # janela separada): remove a aba, sem banco.
                processo = self._processo_teste
                janela_teste = sessao.get("janela")
                sumiu = (
                    processo is not None
                    and processo.poll() is not None
                )
                if not sumiu and janela_teste is not None:
                    try:
                        sumiu = not self.gerenciador_janela.existe(
                            janela_teste
                        )
                    except Exception:
                        sumiu = False
                if sumiu:
                    self._encerrar_processo_teste()
                    self.remover_sessao(
                        connection_id,
                        motivo="janela de teste sumiu")
                    self.atualizar_dados_interface()
                continue
            janela = sessao.get("janela")
            if janela is None:
                continue
            # Carencia apos identificar: janela recem-identificada
            # e ainda nao encaixada (estabilizacao pos-connected)
            # nao pode ser dada como sumida num tick transitorio.
            identificada_em = sessao.get("janela_identificada_em")
            if (
                not sessao.get("encaixada")
                and identificada_em is not None
                and datetime.now() - identificada_em
                < timedelta(seconds=5)
            ):
                continue
            try:
                existe = self.gerenciador_janela.existe(janela)
            except Exception:
                continue
            if existe:
                sessao["janela_sumida_ticks"] = 0
            elif (
                getattr(self, "_usuario_em_outro_app", False)
                or (
                    sessao.get("encaixada")
                    and not getattr(
                        self.gerenciador_janela,
                        "overlay_visivel", lambda _j: True)(janela)
                    # Escondido de proposito fora da aba
                    # (outra tela/cliente): nao conta. Na aba
                    # atual, janela que sumiu de verdade conta
                    # apos 3 ticks, com motivo no log.
                    and not (
                        hasattr(self, "pages")
                        and sessao.get("pagina") is not None
                        and self.pages.currentWidget()
                        is sessao["pagina"])
                )
            ):
                # Clicar fora/trocar de app NUNCA encerra: com o
                # overlay escondido de proposito ou o tecnico
                # em outro app, janela nao respondendo nao conta
                # como sumida (relato 02/01).
                if sessao.get("janela_sumida_ticks"):
                    _log_encaixe(
                        f"sessao {connection_id} janela nao "
                        "respondendo com overlay escondido/"
                        "outro app: ignorado, sessao mantida")
                sessao["janela_sumida_ticks"] = 0
                continue
            else:
                # Relato 02/01: abrir outro app/clicar fora
                # fechava a janela do RustDesk. Minimizada ou
                # escondida a sessao continua viva; so encerra
                # com sumico confirmado em ticks seguidos, e
                # nunca enquanto o tecnico esta em outro app
                # (overlay minimizado de proposito).
                sessao["janela_sumida_ticks"] = (
                    sessao.get("janela_sumida_ticks", 0) + 1)
                _log_encaixe(
                    f"sessao {connection_id} janela nao "
                    f"respondendo tick "
                    f"{sessao['janela_sumida_ticks']}/3 "
                    f"(outro_app="
                    f"{bool(getattr(self, '_usuario_em_outro_app', False))})")
                if sessao["janela_sumida_ticks"] < 3:
                    continue
                _log_encaixe(
                    f"sessao {connection_id} encerrada: "
                    "motivo=janela sumiu de vez (confirmado "
                    "em 3 ticks com a aba na tela)")
                if sessao.get("atendimento_iniciado"):
                    self.banco_atendimentos.finalizar_atendimento(
                        connection_id
                    )
                self.remover_sessao(
                    connection_id,
                    motivo="janela sumiu de vez (3 ticks)")
                self.atualizar_dados_interface()

    def _sincronizar_paginas_sessoes(self):
        """Liga/desliga o modo dentro do app nas sessões ativas."""
        if self._conexoes_dentro_app():
            for connection_id in list(self.sessoes_ativas):
                self._criar_pagina_sessao(connection_id)
                self._tentar_encaixar_se_preciso(connection_id)
            return
        # Desligado: devolve janelas encaixadas e volta ao
        # comportamento anterior (janela separada do RustDesk).
        estava_em_sessao = False
        for sessao in self.sessoes_ativas.values():
            pagina = sessao.get("pagina")
            if pagina is None:
                continue
            if self.pages.currentWidget() is pagina:
                estava_em_sessao = True
            if sessao.get("encaixada") and sessao.get("janela"):
                self.gerenciador_janela.liberar(sessao["janela"])
            sessao["encaixada"] = False
            self.pages.removeWidget(pagina)
            pagina.setParent(None)
            pagina.deleteLater()
            sessao["pagina"] = None
        if estava_em_sessao:
            self.show_page(2)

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
            self._sincronizar_overlays()
            if not self._avisou_bandeja:
                self._avisou_bandeja = True
                self.icone_bandeja.showMessage(
                    "Maxcast Assist",
                    "Continuo rodando na bandeja, com as sessões ativas.",
                )
            return

        # A janela fictícia do modo de teste morre junto: fechar o
        # Maxcast não deixa processo de teste órfão.
        self._encerrar_processo_teste()

        # Devolve janelas encaixadas para a área de trabalho;
        # fechar o Maxcast não derruba a sessão do cliente.
        for sessao in self.sessoes_ativas.values():
            if sessao.get("teste"):
                continue
            if sessao.get("encaixada") and sessao.get("janela"):
                self.gerenciador_janela.liberar(sessao["janela"])
                sessao["encaixada"] = False

        if self.servidor_ipc is not None:
            self.servidor_ipc.encerrar()
            self.servidor_ipc = None

        # Restaura o ambiente como estava antes do IPC subir
        # (inclusive removendo o token do Windows).
        for nome, anterior in self._ipc_env_anterior.items():
            if anterior is None:
                os.environ.pop(nome, None)
            else:
                os.environ[nome] = anterior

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
        self._content_layout = content_layout

        header = self.build_header()
        self._header = header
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
        # Arranjo da prévia: bloco à esquerda, campo ocupando o
        # meio e Conectar pequeno à direita, centrado na vertical
        # com o campo. Nada de centralizar o grupo inteiro.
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

        # Conjunto campo + Conectar com largura contida: em
        # janela maximizada ele não estica até a borda direita
        # do card. Só o "Abrir tela de conexão" vai para o canto
        # inferior direito do card, fora deste conjunto.
        self.dashboard_codigo_conjunto = QWidget()
        self.dashboard_codigo_conjunto.setMaximumWidth(808)
        self.dashboard_codigo_conjunto.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        self.dashboard_codigo_conjunto.setObjectName(
            "dashboardCodigoConjunto"
        )
        self.dashboard_codigo_conjunto.setStyleSheet(
            "#dashboardCodigoConjunto { background: transparent; }"
        )
        conjunto_coluna = QVBoxLayout(
            self.dashboard_codigo_conjunto
        )
        conjunto_coluna.setContentsMargins(0, 0, 0, 0)
        conjunto_coluna.setSpacing(8)

        conjunto_linha = QHBoxLayout()
        conjunto_linha.setSpacing(16)

        self.dashboard_codigo_input = QLineEdit()
        self.dashboard_codigo_input.setPlaceholderText(
            "Digite o código do cliente"
        )
        self.dashboard_codigo_input.setMaxLength(17)
        self.dashboard_codigo_input.setClearButtonEnabled(True)
        self.dashboard_codigo_input.setFixedHeight(42)
        self.dashboard_codigo_input.setMinimumWidth(240)
        self.dashboard_codigo_input.setMaximumWidth(700)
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
        conjunto_linha.addWidget(self.dashboard_codigo_input, 1)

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
        conjunto_linha.addWidget(
            self.dashboard_conectar_button, 0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        conjunto_coluna.addLayout(conjunto_linha)

        # Feedback continua embaixo do campo.
        self.dashboard_feedback = QLabel(
            "Enter também inicia. O cliente ainda precisa autorizar."
        )
        self.dashboard_feedback.setObjectName("mutedText")
        self.dashboard_feedback.setWordWrap(True)
        conjunto_coluna.addWidget(self.dashboard_feedback)
        quick_layout.addWidget(
            self.dashboard_codigo_conjunto, 10,
            Qt.AlignmentFlag.AlignVCenter,
        )
        quick_layout.addStretch(1)
        quick_coluna.addLayout(quick_layout)

        # "Abrir tela de conexão" no canto inferior direito do
        # card, encostado na margem direita mesmo maximizado —
        # não embaixo do Conectar/conjunto.
        quick_rodape = QHBoxLayout()
        quick_rodape.setContentsMargins(0, 0, 0, 0)
        quick_rodape.setSpacing(0)
        quick_rodape.addStretch(1)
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
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignVCenter,
        )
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

    def _atualizar_subtitulo_sessao(self, connection_id):
        """Subtítulo da página reflete o estado real da sessão.

        Foto real: tela já encaixada, rodapé "tela dentro do
        app", mas subtítulo ainda "janela separada" — ele só
        era atualizado ao selecionar a aba.
        """
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None or not hasattr(self, "page_description"):
            return
        pagina = sessao.get("pagina")
        if (
            hasattr(self, "pages")
            and pagina is not None
            and self.pages.currentWidget() is not pagina
        ):
            return
        self.page_description.setText(
            "Aguardando a janela da sessão…"
            if sessao.get("estado_conexao") == "aguardando"
            and not sessao.get("encaixada")
            else "Sessão remota dentro do Maxcast Assist"
            if sessao.get("encaixada")
            else "Sessão de teste em janela separada"
            if sessao.get("teste")
            else "Sessão remota em janela separada do RustDesk"
        )

    def _ajustar_chrome_sessao(self, ampliar):
        """Area maxima para a tela remota na pagina da sessao.

        A area antiga (~1626x710) tinha formato bem mais largo
        que a tela remota: mesmo com escala adaptativa sobrava
        margem/corte. Na sessao, sidebar e cabecalho somem e
        as margens encolhem (abas continuam: trocar de cliente
        e voltar segue um clique); fora da sessao, tudo volta
        ao padrao aprovado.
        """
        if not hasattr(self, "sidebar"):
            return
        self.sidebar.setVisible(not ampliar)
        if hasattr(self, "_header"):
            self._header.setVisible(not ampliar)
        if hasattr(self, "_content_layout"):
            if ampliar:
                # Relato 02/01: fundo preto saiu, mas a tela
                # ainda nao preenchia a aba. Cada pixel de
                # chrome vira largura da tela remota (16:9):
                # margens/espacos minimos na sessao.
                self._content_layout.setContentsMargins(
                    6, 4, 6, 4)
                self._content_layout.setSpacing(4)
            else:
                self._content_layout.setContentsMargins(
                    28, 22, 28, 24)
                self._content_layout.setSpacing(18)
        if hasattr(self, "barra_sessoes"):
            # Abas continuam (trocar de cliente = um clique),
            # so mais baixas na sessao para a tela crescer.
            self.barra_sessoes.setFixedHeight(
                46 if ampliar else 54)

    def selecionar_sessao(self, connection_id):
        """Navega para a sessão clicada, sem desconectar as outras.

        Sincroniza aba e card e, com o modo dentro do app ligado,
        mostra a página daquela sessão (tela encaixada ou estado
        de janela separada), com foco na tela remota.
        """
        if hasattr(self, "barra_sessoes"):
            self.barra_sessoes.selecionar(connection_id)
        if hasattr(self, "atendimentos_page"):
            self.atendimentos_page.selecionar_sessao(connection_id)
        sessao = self.sessoes_ativas.get(connection_id)
        if sessao is None or not self._conexoes_dentro_app():
            return
        pagina = self._criar_pagina_sessao(connection_id)
        if pagina is None:
            return
        self.pages.setCurrentWidget(pagina)
        self._ajustar_chrome_sessao(True)
        self._sincronizar_overlays()
        nome = sessao["nome"] or "Cliente sem nome"
        self.page_title.setText(nome)
        self._atualizar_subtitulo_sessao(connection_id)
        for indice, button in enumerate(self.navigation_buttons):
            button.setChecked(indice == 2)
        pagina.focar()
        if sessao.get("janela") is not None:
            self.gerenciador_janela.focar(sessao["janela"])
        if sessao.get("encaixada"):
            # Voltar para a aba: geometria e redesenho de novo,
            # depois que o layout assentar.
            QTimer.singleShot(
                0,
                lambda cid=connection_id:
                    self._redimensionar_sessao(cid),
            )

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
        if hasattr(self, "configuracoes_page"):
            self.configuracoes_page.atualizar_status_servico()
        if hasattr(self, "sobre_page"):
            self.sobre_page.atualizar_diagnostico()

        self.atualizar_duracoes_ativas()

    def atualizar_duracoes_ativas(self):
        # Tick de 1s: cronômetros dos cards e das páginas de
        # sessão, e detecção de janela remota que sumiu.
        if hasattr(self, "atendimentos_page"):
            self.atendimentos_page.atualizar_cronometros()
        for sessao in self.sessoes_ativas.values():
            pagina = sessao.get("pagina")
            if pagina is not None:
                pagina.atualizar_cronometro()
        # Nenhum erro de encaixe/deteccao pode fechar o app.
        for passo in (
            self._vigiar_sessoes_encaixadas,
            self._detectar_janelas_sessoes,
            self._verificar_janelas_sessoes,
        ):
            try:
                passo()
            except Exception:
                import traceback

                _log_encaixe(
                    f"erro no tick {passo.__name__} "
                    "(app segue aberto):\n"
                    + traceback.format_exc()
                )

    def build_connections_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 4, 0)
        layout.setSpacing(16)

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
        self._sincronizar_paginas_sessoes()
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
        self.showMaximized()
        self.raise_()
        self.activateWindow()
        self._sincronizar_overlays()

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

        # Fotografa as janelas do RustDesk que já existem: a
        # janela nova que aparecer depois é a desta sessão, mesmo
        # se o evento IPC nunca chegar (RustDesk já rodando sem o
        # ambiente do socket, por exemplo).
        janelas_antes = self._snapshot_janelas_rustdesk()
        _log_encaixe(
            "conectando; janelas do RustDesk já existentes: "
            f"{sorted(janelas_antes)}"
        )
        # Republica as variaveis do IPC no ambiente bem antes de
        # lancar: garante que o filho herda o socket DESTA
        # instancia, mesmo se algo limpou o ambiente no caminho.
        if self.servidor_ipc is not None:
            try:
                for nome, valor in (
                        self.servidor_ipc.variaveis_ambiente().items()):
                    os.environ[nome] = valor
            except RuntimeError:
                pass
        _log_encaixe(self._linha_diagnostico_ipc())
        try:
            RustDesk.conectar(identificador)
        except (ValueError, RuntimeError) as erro:
            avisar(str(erro), erro=True)
            return False

        existente = self._encontrar_sessao(peer_id=identificador)
        if existente is None:
            # Aba "aguardando" na hora: nunca fica "Nenhuma sessão
            # ativa" com uma conexão aberta. O atendimento só é
            # registrado quando a janela ou o IPC confirmarem.
            self.adicionar_sessao(
                int(datetime.now().timestamp() * 1000),
                self._nome_sessao_padrao(identificador),
                "",
                peer_id=identificador,
                estado_conexao="aguardando",
                selecionar=False,
                janelas_antes=janelas_antes,
                snapshot_janelas_realizado=True,
            )
        else:
            sessao = self.sessoes_ativas[existente]
            if sessao.get("estado_conexao") == "aguardando":
                sessao["janelas_antes"] = janelas_antes
                sessao["snapshot_janelas_realizado"] = True
                sessao["janelas_conhecidas"] = set(janelas_antes)
                sessao["principal_provavel_id"] = None
                sessao["deteccao_deadline"] = (
                    datetime.now() + TIMEOUT_DETECCAO_JANELA
                )
                sessao["deteccao_encerrada"] = False
                sessao["inicio"] = datetime.now()
                sessao["avisou_aguardando"] = False
        # Procura a janela já nos primeiros instantes, sem esperar
        # o próximo tick de 1 segundo.
        for atraso in (150, 500, 1200):
            QTimer.singleShot(atraso, self._detectar_janelas_sessoes)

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
        self._ajustar_chrome_sessao(False)
        self._sincronizar_overlays()
        if hasattr(self, "barra_sessoes"):
            # Tela principal: nenhuma aba de sessão destacada.
            # As sessões continuam ativas nas abas.
            self.barra_sessoes.selecionar(None)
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
            "icone_conectar",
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

        for sessao in getattr(self, "sessoes_ativas", {}).values():
            pagina = sessao.get("pagina")
            if pagina is not None:
                pagina.atualizar_tema(c)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Maxcast Assist")
    app.setApplicationVersion(VERSAO)

    diretorio_dados = diretorio_dados_padrao()
    diretorio_dados.mkdir(parents=True, exist_ok=True)

    bloqueio = QLockFile(str(diretorio_dados / "maxcast-assist.lock"))

    if not bloqueio.tryLock(100):
        print("O Maxcast Assist já está em execução ou não foi possível obter o bloqueio.")
        return 1

    try:
        window = MainWindow()
        window.showMaximized()
        return app.exec()
    finally:
        bloqueio.unlock()


if __name__ == "__main__":
    sys.exit(main())
