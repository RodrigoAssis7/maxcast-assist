"""Localização e encaixe da janela remota do RustDesk.

Linux (padrao desde 02/01): modo SOBREPOSTO. A janela do RustDesk
continua uma janela normal, gerenciada pelo WM exatamente como no
modo janela separada (que funciona perfeitamente no teste real),
posicionada sobre a area da sessao dentro da aba. O reparent X11
(rota A antiga) fica atras da configuracao
``modo_encaixe_linux=reparent``: em varias rodadas reais ele
congelou a pintura do Flutter (app aberto no remoto nao aparecia)
e matou o mouse, porque a janela deixa de ser gerenciada.

Windows: janela filha via SetParent, com fallback. Se qualquer
passo falhar, quem chama mantem a conexao na janela separada.

Rota definitiva (B), preparada pelo protocolo IPC: o RustDesk
modificado roda um processo por sessao, desenha direto na area
filha que o Maxcast entregar e recebe comandos (encerrar,
qualidade, foco) pelo IPC. Ver docs/INTEGRACAO_RUSTDESK.md.
"""

import os
import platform
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass

from app.client.log_diagnostico import registrar as _log


class ErroEncaixe(RuntimeError):
    """O encaixe não foi possível; a sessão segue separada."""


@dataclass(frozen=True)
class JanelaRemota:
    window_id: int
    pid: int | None = None
    titulo: str = ""
    processo: str = ""
    largura: int = 0
    altura: int = 0
    classe: str = ""
    tipo: str = ""
    x: int = 0
    y: int = 0
    # X11: 0=unmapped, 1=unviewable, 2=viewable. None = não sei
    # (Windows/dublês antigos), não bloqueia sozinho.
    map_state: int | None = None
    override_redirect: bool = False
    pai_id: int | None = None
    ppid: int | None = None

    @property
    def area(self):
        return max(self.largura, 0) * max(self.altura, 0)


def ambiente_grafico(env=None, sistema=None):
    """'windows', 'x11', 'wayland' ou 'outro'."""
    env = os.environ if env is None else env
    sistema = platform.system() if sistema is None else sistema
    if sistema == "Windows":
        return "windows"
    if sistema != "Linux":
        return "outro"
    sessao = str(env.get("XDG_SESSION_TYPE", "")).lower()
    if sessao == "wayland" or env.get("WAYLAND_DISPLAY"):
        return "wayland"
    if sessao == "x11" or env.get("DISPLAY"):
        return "x11"
    return "outro"


def _normalizar(texto):
    return re.sub(r"[^a-z0-9]+", " ", str(texto or "").lower()).strip()


def _pontuacao(janela, peer_id="", peer_name=""):
    """Pontos de confiança; -1 = não é candidata segura.

    Nunca encaixa janela de outro programa: o processo precisa ser
    o RustDesk (quando conhecido) e o título precisa bater com o
    código/nome do cliente, ou ser claramente uma janela de sessão
    do RustDesk quando não há dados do cliente.
    """
    processo = _normalizar(janela.processo)
    titulo = _normalizar(janela.titulo)
    if processo and "rustdesk" not in processo:
        return -1
    if not processo and "rustdesk" not in titulo:
        return -1

    pontos = 1 if "rustdesk" in titulo else 0
    codigo = re.sub(r"\D", "", str(peer_id or ""))
    if codigo:
        digitos_titulo = re.sub(r"\D", "", janela.titulo or "")
        if codigo in digitos_titulo:
            pontos += 3
    nome = _normalizar(peer_name)
    if nome and nome in titulo:
        pontos += 2

    if codigo or nome:
        # Com dados do cliente, exige bater com código ou nome.
        return pontos if pontos >= 3 else -1
    # Sem dados do cliente, a janela principal ("RustDesk" seco)
    # não serve; precisa parecer janela de sessão.
    if titulo in ("", "rustdesk"):
        return -1
    return pontos


def escolher_janela(janelas, peer_id="", peer_name="",
                    excluir_ids=(), pid_esperado=None,
                    titulo_esperado=""):
    """Escolhe a única candidata segura, ou None se ambíguo.

    Com ``pid_esperado`` + ``titulo_esperado`` (modo de teste), só
    serve a janela daquele processo exato e com aquele título
    exato — é a janela que o próprio Maxcast abriu, então a
    validação continua estrita sem exigir processo RustDesk.
    """
    excluir = {int(i) for i in excluir_ids if i}
    candidatas = []
    for janela in janelas:
        if janela.window_id in excluir:
            continue
        if pid_esperado or titulo_esperado:
            if (
                janela.pid is not None
                and int(janela.pid) == int(pid_esperado or 0)
                and janela.titulo == titulo_esperado
            ):
                candidatas.append((10, janela))
            continue
        pontos = _pontuacao(janela, peer_id, peer_name)
        if pontos >= 0:
            candidatas.append((pontos, janela))
    if not candidatas:
        return None
    candidatas.sort(key=lambda item: item[0], reverse=True)
    if len(candidatas) > 1 and candidatas[0][0] == candidatas[1][0]:
        # Empate: na dúvida, não encaixa a janela errada.
        return None
    return candidatas[0][1]


def eh_janela_rustdesk(janela, processo_esperado=""):
    """Processo/classe/título indicam janela do RustDesk (ou do
    executável configurado, que pode ter outro nome no fork)."""
    processo = _normalizar(janela.processo)
    titulo = _normalizar(janela.titulo)
    classe = _normalizar(getattr(janela, "classe", ""))
    esperado = _normalizar(processo_esperado)
    if (
        "rustdesk" in processo or "rustdesk" in titulo
        or "rustdesk" in classe
    ):
        return True
    return bool(esperado) and (
        esperado in processo or esperado in classe
    )


def titulo_generico(janela, peer_id=""):
    titulo = _normalizar(janela.titulo)
    codigo = re.sub(r"\D", "", str(peer_id or ""))
    tem_codigo = bool(codigo) and codigo in re.sub(
        r"\D", "", janela.titulo or ""
    )
    return titulo in ("", "rustdesk", "maxcast assist") \
        and not tem_codigo


def _relacionada_rustdesk(janela, pids_rustdesk, processo_esperado=""):
    """Pid igual/filho de um processo RustDesk conhecido."""
    if eh_janela_rustdesk(janela, processo_esperado):
        return True
    if janela.pid and int(janela.pid) in pids_rustdesk:
        return True
    ppid = getattr(janela, "ppid", None)
    return bool(ppid and int(ppid) in pids_rustdesk)


def avaliar_janelas_sessao(janelas, peer_id="", excluir_ids=(),
                           ids_antes=(), processo_esperado="",
                           ids_conhecidas=(),
                           snapshot_realizado=False,
                           conectado=False, pid_proprio=None):
    """Avalia janelas top-level e explica cada descarte relevante.

    Devolve ``(candidatas, avaliacoes)``. A avaliação NÃO filtra
    só por processo/classe "rustdesk": no log real de 25/12/2026
    só apareciam a principal 912x713 e uma auxiliar 10x10, mas a
    screenshot mostrava também a janela da sessão — ela pertence
    a outro processo/classe (filho Flutter) ou tem título só com
    o código, e era descartada antes de ser vista. Por isso toda
    janela grande entra na avaliação/log, e uma janela normal
    grande que surge depois do clique pode ser a sessão, com
    salvaguardas: nunca a do próprio Maxcast, nunca diálogo,
    nunca janela já conhecida de antes do clique, e janela sem
    nenhuma relação com o RustDesk só vira candidata depois que
    o IPC confirmou ``connected`` (e, se houver duas assim,
    ``selecionar_candidata`` trata como ambíguo e não encaixa).
    """
    excluir = {int(i) for i in excluir_ids if i}
    conhecidas = {int(i) for i in ids_antes if i} | {
        int(i) for i in ids_conhecidas if i
    }
    snapshot = bool(snapshot_realizado or ids_antes)
    codigo = re.sub(r"\D", "", str(peer_id or ""))
    pids_rustdesk = {
        int(j.pid) for j in janelas
        if j.pid and eh_janela_rustdesk(j, processo_esperado)
    }
    pontuadas = []
    avaliacoes = []
    grandes_rustdesk = []
    for janela in janelas:
        rustdesk = eh_janela_rustdesk(janela, processo_esperado)
        grande = janela.largura >= 400 and janela.altura >= 300
        if not rustdesk and not grande:
            continue
        digitos_titulo = re.sub(r"\D", "", janela.titulo or "")
        tem_codigo = bool(codigo) and codigo in digitos_titulo
        nova = snapshot and janela.window_id not in conhecidas
        tipo = _normalizar(getattr(janela, "tipo", ""))
        relacionada = _relacionada_rustdesk(
            janela, pids_rustdesk, processo_esperado
        )
        if rustdesk and grande:
            grandes_rustdesk.append(janela)
        if janela.window_id in excluir:
            avaliacoes.append((
                janela, False, "já é a janela de outra sessão",
            ))
            continue
        if (
            pid_proprio and janela.pid
            and int(janela.pid) == int(pid_proprio)
        ) or (
            not rustdesk
            and _normalizar(janela.titulo) == "maxcast assist"
        ):
            avaliacoes.append((
                janela, False, "janela do próprio Maxcast",
            ))
            continue
        if any(
            marca in tipo
            for marca in ("dialog", "utility", "splash", "dock")
        ):
            avaliacoes.append((
                janela, False,
                f"diálogo/utilitário (tipo {janela.tipo!r})",
            ))
            continue
        map_state = getattr(janela, "map_state", None)
        if map_state is not None and int(map_state) != 2:
            avaliacoes.append((
                janela, False,
                f"não mapeada/visível (map_state={map_state})",
            ))
            continue
        if (
            getattr(janela, "override_redirect", False)
            and not rustdesk and not tem_codigo
        ):
            avaliacoes.append((
                janela, False,
                "override-redirect sem relação com o RustDesk",
            ))
            continue
        if not grande or (
            rustdesk and titulo_generico(janela, peer_id)
            and janela.area < 500 * 350
        ):
            avaliacoes.append((
                janela, False,
                "pequena demais para ser a tela remota "
                "(auxiliar/diálogo)",
            ))
            continue
        if snapshot and not nova:
            # Conhecida de antes do clique (snapshot) ou marcada
            # principal quando uma segunda genérica posterior
            # confirmou. Reutilização da mesma janela pela sessão
            # só é aceita com evidência forte (código no título +
            # connected): sem isso, a conhecida é a principal e
            # encaixar seria roubar a janela errada. A genérica
            # única que surge DEPOIS do clique não entra aqui:
            # no fluxo --connect ela é a própria sessão (a
            # "principal" das screenshots era o RustDesk dentro
            # da área de trabalho remota, não uma janela local).
            if tem_codigo and conectado:
                pontuadas.append((12, janela))
                avaliacoes.append((
                    janela, True,
                    "candidata conhecida com código no título "
                    "após connected (reutilização da janela)",
                ))
            elif rustdesk and titulo_generico(janela, peer_id):
                avaliacoes.append((
                    janela, False,
                    "título genérico já conhecida desde o clique/"
                    "primeiras varreduras: principal provável, "
                    "não encaixar",
                ))
            else:
                avaliacoes.append((
                    janela, False,
                    "já existia antes do clique (conhecida)",
                ))
            continue
        if not snapshot and not tem_codigo and (
            titulo_generico(janela, peer_id) or not relacionada
        ):
            avaliacoes.append((
                janela, False,
                "sem snapshot de antes do clique: não dá para "
                "saber se surgiu com a sessão",
            ))
            continue
        if not relacionada and not tem_codigo and not conectado:
            avaliacoes.append((
                janela, False,
                "janela grande nova sem relação com o RustDesk; "
                "aguardando IPC connected para considerar",
            ))
            continue
        pontos = 2
        if tem_codigo:
            pontos += 8
        if rustdesk:
            pontos += 6
        elif relacionada:
            pontos += 5
        if janela.area >= 800 * 500:
            pontos += 3
        elif grande:
            pontos += 1
        if "normal" in tipo:
            pontos += 1
        pontuadas.append((pontos, janela))
        avaliacoes.append((
            janela, True,
            "candidata nova desde o clique"
            + (" com código no título" if tem_codigo else "")
            + (" do RustDesk" if rustdesk else
               " de processo filho/relacionado" if relacionada
               else " de outro processo após connected")
            + f" ({pontos} pontos)",
        ))
    pontuadas.sort(key=lambda item: item[0], reverse=True)
    return [j for _p, j in pontuadas], avaliacoes


def candidatas_sessao(janelas, peer_id="", excluir_ids=(),
                      ids_antes=(), processo_esperado="",
                      ids_conhecidas=(), snapshot_realizado=False,
                      conectado=False, pid_proprio=None):
    """Janelas que podem ser a sessão, da mais provável para a menos."""
    candidatas, _avaliacoes = avaliar_janelas_sessao(
        janelas, peer_id, excluir_ids, ids_antes,
        processo_esperado, ids_conhecidas, snapshot_realizado,
        conectado=conectado, pid_proprio=pid_proprio,
    )
    return candidatas


def selecionar_candidata(candidatas, peer_id="",
                         snapshot_realizado=False):
    """Escolhe entre candidatas já avaliadas, ou None se ambíguo.

    Ambiguidade real não encaixa: duas genéricas do RustDesk
    juntas (principal + sessão) ou duas grandes novas sem
    relação com o RustDesk. Uma candidata forte (código no
    título ou processo/classe RustDesk) vence uma fraca.
    """
    if not candidatas:
        return None
    codigo = re.sub(r"\D", "", str(peer_id or ""))

    def tem_codigo(janela):
        return bool(codigo) and codigo in re.sub(
            r"\D", "", janela.titulo or ""
        )

    if tem_codigo(candidatas[0]) and (
        len(candidatas) == 1 or not tem_codigo(candidatas[1])
    ):
        return candidatas[0]
    if len(candidatas) > 1:
        primeira, segunda = candidatas[:2]
        if titulo_generico(primeira, peer_id) and titulo_generico(
            segunda, peer_id
        ):
            return None
        forte1 = eh_janela_rustdesk(primeira) or tem_codigo(primeira)
        forte2 = eh_janela_rustdesk(segunda) or tem_codigo(segunda)
        if forte1 and not forte2:
            return primeira
        if not forte1 and not forte2:
            # Duas grandes novas de outro processo: ambíguo.
            return None
        if forte1 and forte2 and not snapshot_realizado:
            return None
    if snapshot_realizado or len(candidatas) == 1:
        return candidatas[0]
    return None


def escolher_candidata_sessao(janelas, peer_id="", excluir_ids=(),
                              ids_antes=(), processo_esperado="",
                              ids_conhecidas=(),
                              snapshot_realizado=False,
                              conectado=False, pid_proprio=None):
    """Melhor candidata, ou None se nada seguro."""
    candidatas = candidatas_sessao(
        janelas, peer_id, excluir_ids, ids_antes,
        processo_esperado, ids_conhecidas, snapshot_realizado,
        conectado=conectado, pid_proprio=pid_proprio,
    )
    return selecionar_candidata(
        candidatas, peer_id,
        snapshot_realizado=bool(snapshot_realizado or ids_antes),
    )


class GerenciadorJanelaRemota:
    """Operações de janela por sistema, sempre com fallback."""

    _xlib_threads_pronto = False
    _erro_handler_global = None

    def __init__(self, env=None, sistema=None, modo_linux=None):
        self._env = env
        self._sistema = sistema
        # Linux: "sobreposto" (padrao) ou "reparent" (antigo).
        # MAXCAST_MODO_ENCAIXE vence, para teste rapido no terminal.
        ambiente_env = env if env is not None else os.environ
        modo = (
            modo_linux
            or ambiente_env.get("MAXCAST_MODO_ENCAIXE")
            or "sobreposto"
        )
        self.modo_linux = (
            modo if modo in ("sobreposto", "reparent")
            else "sobreposto"
        )
        # window_id -> {"retangulo": (x,y,w,h), "visivel": bool}
        self._overlays = {}
        self._erro_handler = None
        # janela_id -> {"parar": Event, "thread": Thread}; o
        # ciclo de vida importa: depois de liberar e re-encaixar,
        # um vigia antigo ainda bloqueado nao pode impedir o novo
        # (era uma causa provavel do mouse morto no re-encaixe).
        self._vigias_clique = {}
        # Windows: estado original de cada janela encaixada
        # (estilo, estilo estendido, pai, retângulo), para
        # liberar devolvendo a janela como ela era.
        self._estado_original_windows = {}
        # Injetável nos testes (dublê do user32); no Windows real
        # fica None e usa ctypes.windll.user32.
        self._user32_injetado = None

    def ambiente(self):
        return ambiente_grafico(self._env, self._sistema)

    # -- localização -------------------------------------------------
    def localizar(self, peer_id="", peer_name="", excluir_ids=(),
                  pid_esperado=None, titulo_esperado=""):
        ambiente = self.ambiente()
        if ambiente == "wayland":
            raise ErroEncaixe(
                "Neste Linux (Wayland) não dá para encaixar a "
                "janela de outro programa dentro do Maxcast."
            )
        if ambiente == "x11":
            janelas = self._janelas_x11()
        elif ambiente == "windows":
            janelas = self._janelas_windows()
        else:
            raise ErroEncaixe(
                "Encaixe de janela não suportado neste ambiente."
            )
        return escolher_janela(
            janelas, peer_id, peer_name, excluir_ids,
            pid_esperado=pid_esperado,
            titulo_esperado=titulo_esperado,
        )

    def listar_janelas(self):
        """Todas as janelas visíveis/conhecidas do ambiente."""
        ambiente = self.ambiente()
        if ambiente == "wayland":
            raise ErroEncaixe(
                "Neste Linux (Wayland) não dá para encaixar a "
                "janela de outro programa dentro do Maxcast."
            )
        if ambiente == "x11":
            return self._janelas_x11()
        if ambiente == "windows":
            return self._janelas_windows()
        raise ErroEncaixe(
            "Encaixe de janela não suportado neste ambiente."
        )

    def localizar_sessao(self, peer_id="", excluir_ids=(),
                         ids_antes=(), processo_esperado="",
                         ids_conhecidas=(),
                         snapshot_realizado=False,
                         forcar_log=False, conectado=False,
                         pid_proprio=None):
        """Uma varredura da detecção ativa da janela da sessão.

        Loga TODA varredura (janelas vistas + motivo de cada
        descarte): no teste real do Rodrigo a varredura só
        aconteceu no clique, antes de a janela da sessão existir,
        e as seguintes foram suprimidas pelo log — sem rastro,
        não dava para saber onde a cadeia quebrava.
        """
        janelas = self.listar_janelas()
        candidatas, avaliacoes = avaliar_janelas_sessao(
            janelas, peer_id, excluir_ids, ids_antes,
            processo_esperado, ids_conhecidas, snapshot_realizado,
            conectado=conectado,
            pid_proprio=pid_proprio if pid_proprio is not None
            else os.getpid(),
        )
        escolhida = selecionar_candidata(
            candidatas, peer_id,
            snapshot_realizado=bool(
                snapshot_realizado or ids_antes
            ),
        )
        conhecidas = {int(i) for i in ids_antes if i} | {
            int(i) for i in ids_conhecidas if i
        }
        # Sem spam: varredura idêntica à anterior não repete as
        # linhas; só mudança, força ou resumo a cada 30s.
        import time as _time

        assinatura = (
            tuple(
                (j.window_id, j.largura, j.altura, c, m)
                for j, c, m in avaliacoes
            ),
            escolhida.window_id if escolhida else None,
            bool(conectado),
        )
        agora = _time.monotonic()
        ultima = getattr(self, "_ultima_varredura_log", None)
        if (
            not forcar_log and ultima is not None
            and ultima[0] == assinatura
            and agora - ultima[1] < 30
        ):
            return escolhida
        self._ultima_varredura_log = (assinatura, agora)
        _log(
            "varredura"
            + (" (forçada)" if forcar_log else "")
            + f": {len(avaliacoes)} janela(s) grande(s)/RustDesk, "
            f"{len(candidatas)} candidata(s), escolhida="
            f"{escolhida.window_id if escolhida else None}, "
            f"snapshot_realizado={bool(snapshot_realizado)}, "
            f"conhecidas={sorted(conhecidas)}"
        )
        for janela, eh_candidata, motivo in avaliacoes:
            _log(
                f"  janela {janela.window_id} pid={janela.pid} "
                f"ppid={getattr(janela, 'ppid', None)} "
                f"titulo={janela.titulo!r} "
                f"processo={janela.processo!r} "
                f"classe={getattr(janela, 'classe', '')!r} "
                f"tipo={getattr(janela, 'tipo', '')!r} "
                f"{janela.largura}x{janela.altura}"
                f"+{getattr(janela, 'x', 0)}+{getattr(janela, 'y', 0)} "
                f"map_state={getattr(janela, 'map_state', None)} "
                f"override={getattr(janela, 'override_redirect', False)} "
                f"pai={getattr(janela, 'pai_id', None)} "
                f"nova={janela.window_id not in conhecidas} "
                f"candidata={eh_candidata}: {motivo}"
            )
        return escolhida

    def obter(self, window_id):
        """Valida uma janela informada pelo IPC (window_id)."""
        try:
            window_id = int(window_id)
        except (TypeError, ValueError):
            return None
        if window_id <= 0:
            return None
        ambiente = self.ambiente()
        if ambiente == "wayland":
            raise ErroEncaixe(
                "Neste Linux (Wayland) não dá para encaixar a "
                "janela de outro programa dentro do Maxcast."
            )
        if ambiente not in ("x11", "windows"):
            raise ErroEncaixe(
                "Encaixe de janela não suportado neste ambiente."
            )
        janela = JanelaRemota(window_id)
        if not self.existe(janela):
            return None
        # Enriquece com título/processo quando der; processo de
        # outro programa invalida mesmo vindo do IPC.
        try:
            janelas = (
                self._janelas_x11() if ambiente == "x11"
                else self._janelas_windows()
            )
        except ErroEncaixe:
            janelas = []
        for candidata in janelas:
            if candidata.window_id == window_id:
                processo = _normalizar(candidata.processo)
                if processo and "rustdesk" not in processo:
                    return None
                return candidata
        return janela

    @staticmethod
    def _tamanho_fisico_area(area):
        """Tamanho da area em pixels fisicos da janela nativa.

        QWidget.width()/height() sao logicos; X11/Win32 enxergam
        pixels fisicos. Com escala != 100%, usar o logico deixa
        a filha menor que a area (margens/corte na foto real).
        """
        razao = 1.0
        try:
            razao = float(area.devicePixelRatioF())
        except Exception:
            try:
                razao = float(area.devicePixelRatio())
            except Exception:
                razao = 1.0
        if not razao or razao <= 0:
            razao = 1.0
        return (
            max(int(round(int(area.width()) * razao)), 1),
            max(int(round(int(area.height()) * razao)), 1),
        )

    @staticmethod
    def _retangulo_global_area(area):
        """(x, y, largura, altura) da area em pixels fisicos.

        E a geometria que a janela sobreposta tem que ocupar na
        tela. mapToGlobal devolve logico; multiplica pela razao
        de escala igual ao tamanho.
        """
        largura, altura = (
            GerenciadorJanelaRemota._tamanho_fisico_area(area))
        razao = 1.0
        try:
            razao = float(area.devicePixelRatioF())
        except Exception:
            try:
                razao = float(area.devicePixelRatio())
            except Exception:
                razao = 1.0
        if not razao or razao <= 0:
            razao = 1.0
        x = y = 0
        try:
            from PySide6.QtCore import QPoint

            ponto = area.mapToGlobal(QPoint(0, 0))
            x = int(round(int(ponto.x()) * razao))
            y = int(round(int(ponto.y()) * razao))
        except Exception:
            pass
        return (x, y, max(largura, 320), max(altura, 240))

    # Pedido do Rodrigo (02/01, foto do teste): a janela do
    # RustDesk tem que abrir INTEIRA dentro da tela do Maxcast,
    # preenchendo a area da aba de ponta a ponta, sem sobra
    # vazia em volta. Dimensionar centrado na proporcao remota
    # deixava faixa azul-marinho vazia e a tela do outro PC
    # cortada. Entao o overlay ocupa exatamente o retangulo
    # inteiro da area (largura e altura totais), maximizado
    # contido nele, e a escala adaptativa do RustDesk cabe a
    # imagem completinha nesse retangulo (ver
    # patches/rustdesk-escala-padrao.md para o compromisso de
    # esticar levemente no fork se a proporcao remota diferir
    # da area: preencher sem cortar > nao deformar).
    #
    # Margens internas do canvas desktop do RustDesk no Linux
    # (CanvasModel.getSize): tab bar de 28px + borda de 1px +
    # area de arrastar/redimensionar de 5px em cada lado =
    # 12px horizontais e 40px verticais fora do canvas. Elas
    # seguem usadas so para detectar a proporcao remota a
    # partir da janela real (log/diagnostico), nao para
    # encolher o overlay.
    PROPORCAO_REMOTA = 16 / 9
    MARGENS_CANVAS_RUSTDESK = (12, 40)
    # Proporcoes reais de tela: a deteccao pela janela inicial
    # erra alguns pixels (decoracao, arredondamento, tamanho
    # salvo); perto de uma proporcao conhecida, usa ela.
    PROPORCOES_CONHECIDAS = (
        4 / 3, 5 / 4, 3 / 2, 16 / 10, 16 / 9, 64 / 27,
        43 / 18, 32 / 9, 9 / 16, 10 / 16, 3 / 4,
    )

    @classmethod
    def _proporcao_da_janela(cls, largura, altura):
        """Proporcao do canvas remoto a partir da janela real.

        A janela conectada do RustDesk nasce no formato da tela
        remota mais as margens internas do canvas. Devolve None
        se o tamanho nao e confiavel (janela auxiliar/pequena).
        """
        margem_x, margem_y = cls.MARGENS_CANVAS_RUSTDESK
        try:
            largura_canvas = int(largura or 0) - margem_x
            altura_canvas = int(altura or 0) - margem_y
        except (TypeError, ValueError):
            return None
        if largura_canvas < 320 or altura_canvas < 200:
            return None
        proporcao = largura_canvas / altura_canvas
        if not 0.5 <= proporcao <= 3.6:
            return None
        conhecida = min(
            cls.PROPORCOES_CONHECIDAS,
            key=lambda p: abs(p - proporcao) / proporcao)
        if abs(conhecida - proporcao) / proporcao <= 0.025:
            return conhecida
        return proporcao

    # Reserva inferior minima (foto 02/01): a barra de
    # tarefas do outro PC ficava cortada encostada no fundo
    # da aba. So isso de altura sai; nada de encolher a
    # janela inteira.
    RESERVA_INFERIOR_OVERLAY = 48

    @classmethod
    def _retangulo_overlay_area(cls, area, proporcao=None):
        """Retangulo da tela remota: grande, quase ponta a ponta.

        Foto 02/01 ("agora voce quebrou"): encaixar pela
        proporcao detectada encolheu a janela e centrou no
        meio da aba com sobra azul-marinho enorme -- a
        proporcao vinha do tamanho salvo da janela inicial
        do RustDesk, nao da tela do cliente. Desfeito: a
        janela volta a ocupar a largura inteira da area,
        ancorada no topo, como na foto aprovada, e so a
        altura perde a reserva inferior minima para a barra
        de tarefas remota caber visivel sem corte. A
        proporcao segue detectada so para log/diagnostico,
        nunca para dimensionar.
        """
        x, y, largura, altura = cls._retangulo_global_area(area)
        altura = max(
            altura - cls.RESERVA_INFERIOR_OVERLAY, 240)
        return (x, y, largura, altura)

    @classmethod
    def _preenchimento_area(cls, retangulo, proporcao):
        """Como a tela remota preenche a area, qualquer cliente.

        Foto 02/01: cliente 1024x768 (4:3) na aba larga, com
        margens cinzas laterais -- adaptive mantem a
        proporcao, entao proporcao diferente da aba sempre
        sobra faixa, e nao da para saber a resolucao de todos
        os clientes nem pedir para mudarem. Preencher ponta a
        ponta sem cortar, em qualquer proporcao, e esticar
        X/Y independentes no fork
        (MAXCAST_ASSIST_PREENCHER=esticar, ver
        patches/rustdesk-preencher-esticar.patch). Do lado do
        Maxcast o overlay ja e o retangulo inteiro da area
        para toda proporcao; aqui so se registra a razao de
        esticamento esperada, para o log provar a deteccao.
        """
        _x, _y, largura, altura = (int(v) for v in retangulo)
        proporcao_area = largura / altura if altura else 0
        if not proporcao:
            return {"proporcao_remota": None,
                    "proporcao_area": proporcao_area,
                    "esticamento": None}
        return {"proporcao_remota": proporcao,
                "proporcao_area": proporcao_area,
                "esticamento": proporcao_area / proporcao}

    def em_overlay(self, janela):
        return (
            janela is not None
            and int(janela.window_id) in self._overlays
        )

    def overlay_visivel(self, janela):
        """Overlay mapeado sobre a aba (False = escondido)."""
        if not self.em_overlay(janela):
            return False
        registro = self._overlays[int(janela.window_id)]
        return bool(registro.get("visivel"))

    # -- encaixe -----------------------------------------------------
    def preparar_encaixe(self, janela, area):
        """Encaixa `janela` em `area`.

        Devolve o widget container para inserir na área (Linux) ou
        None quando a própria área vira a janela-mãe (Windows).
        Levanta ErroEncaixe sem tocar na sessão se não der.
        """
        ambiente = self.ambiente()
        if ambiente == "wayland":
            raise ErroEncaixe(
                "Neste Linux (Wayland) não dá para encaixar a "
                "janela de outro programa dentro do Maxcast."
            )
        if ambiente == "x11" and self.modo_linux == "sobreposto":
            self._sobrepor_x11(janela, area)
            return None
        if ambiente == "x11":
            # Reparent antigo, so com modo_encaixe_linux=reparent.
            # área da sessão. O caminho anterior
            # (QWindow.fromWinId + createWindowContainer) não
            # encaixou a janela real do RustDesk nos testes do
            # Rodrigo e, pior, o código marcava "encaixada" sem
            # conferir se a janela tinha realmente mudado de pai.
            # Aqui o encaixe só é dado como feito depois de
            # verificar no X11 que o pai da janela é a área.
            area_id = int(area.winId())
            largura_fisica, altura_fisica = (
                self._tamanho_fisico_area(area))
            largura = max(largura_fisica, 320)
            altura = max(altura_fisica, 240)
            lib, display = self._abrir_display()
            try:
                # Valida antes de qualquer chamada nativa: janela
                # que sumiu entre identificar e encaixar vira
                # ErroEncaixe (fallback), nunca crash.
                if self._atributos_x11(
                        lib, display, int(janela.window_id)) is None:
                    raise ErroEncaixe(
                        "A janela da sessão sumiu antes do "
                        "encaixe."
                    )
                ok = self._reparent_x11(
                    lib, display, int(janela.window_id),
                    area_id, largura, altura,
                )
            finally:
                lib.XCloseDisplay(display)
            if not ok:
                _log(
                    "encaixe X11 recusado: janela "
                    f"{janela.window_id} não mudou para dentro "
                    f"da área {area_id}; sessão segue separada"
                )
                raise ErroEncaixe(
                    "O gerenciador de janelas não deixou encaixar "
                    "a tela da sessão aqui dentro."
                )
            _log(
                f"encaixe X11 ok: janela {janela.window_id} "
                f"dentro da área {area_id} ({largura}x{altura})"
            )
            try:
                self._registrar_sem_grab_x11(int(janela.window_id))
            except Exception:
                # Vigia e acessorio (foco no clique): falhar aqui
                # nao pode derrubar app nem desfazer o encaixe.
                import traceback

                _log(
                    "registro sem grab nao iniciou:\n"
                    + traceback.format_exc()
                )
            return None
        if ambiente == "windows":
            self._encaixar_windows(janela, area)
            return None
        raise ErroEncaixe(
            "Encaixe de janela não suportado neste ambiente."
        )

    def liberar(self, janela):
        """Devolve a janela para a área de trabalho (desencaixa)."""
        if janela is not None:
            self._limpar_registro_clique_x11(int(janela.window_id))
        try:
            if self.ambiente() == "x11" and self.em_overlay(janela):
                self._liberar_overlay_x11(janela)
            elif self.ambiente() == "x11":
                self._liberar_x11(janela)
            elif self.ambiente() == "windows":
                self._liberar_windows(janela)
        except Exception:
            pass

    def saude_encaixe_detalhada(self, janela, area):
        """(saudavel|None, motivo) sem liberar por duvida.

        map_state=1 (IsUnviewable) so diz que um ancestral esta
        oculto (outra aba, minimizado): nao e falha do encaixe.
        So map_state=0, pai diferente ou tamanho zero afirmam
        problema. O motivo vai para o log de cada liberacao.
        """
        if janela is None or area is None:
            return None, "sem janela/area para conferir"
        try:
            if self.ambiente() == "x11" and self.em_overlay(janela):
                registro = self._overlays[int(janela.window_id)]
                if not registro.get("visivel"):
                    return None, "overlay escondido (outra aba)"
                lib, display = self._abrir_display()
                try:
                    atributos = self._atributos_x11(
                        lib, display, int(janela.window_id))
                finally:
                    lib.XCloseDisplay(display)
                if atributos is None:
                    return None, "X11 nao respondeu atributos"
                detalhe = (
                    f"overlay map_state="
                    f"{atributos.get('map_state')} "
                    f"janela={atributos.get('largura')}x"
                    f"{atributos.get('altura')}"
                    f"+{atributos.get('x')}+{atributos.get('y')} "
                    f"pedido={registro.get('retangulo')}")
                if atributos.get("map_state") != 2:
                    # Minimizada/escondida (outro app, outra
                    # aba) nao e falha nem fechamento: a
                    # sessao segue viva e volta ao restaurar.
                    return None, f"minimizada/oculta ({detalhe})"
                if (atributos.get("largura", 0) <= 0
                        or atributos.get("altura", 0) <= 0):
                    return False, f"tamanho zero ({detalhe})"
                # Posicao/tamanho divergente nao e falha: o tick
                # de 250ms reposiciona sobre a area.
                return True, detalhe
            if self.ambiente() == "x11":
                lib, display = self._abrir_display()
                try:
                    pai = self._pai_x11(
                        lib, display, int(janela.window_id))
                    atributos = self._atributos_x11(
                        lib, display, int(janela.window_id))
                finally:
                    lib.XCloseDisplay(display)
                if pai is None or atributos is None:
                    return None, "X11 nao respondeu pai/atributos"
                area_id = int(area.winId())
                largura, altura = self._tamanho_fisico_area(area)
                detalhe = (
                    f"pai={pai} area={area_id} "
                    f"map_state={atributos.get('map_state')} "
                    f"filha={atributos.get('largura')}x"
                    f"{atributos.get('altura')}"
                    f"+{atributos.get('x')}+{atributos.get('y')} "
                    f"area_tamanho={largura}x{altura}")
                if pai != area_id:
                    return False, f"pai diferente ({detalhe})"
                if atributos.get("map_state") == 1:
                    return None, f"ancestral oculto ({detalhe})"
                if atributos.get("map_state") != 2:
                    return False, f"desmapeada ({detalhe})"
                if (atributos.get("largura", 0) <= 0
                        or atributos.get("altura", 0) <= 0):
                    return False, f"tamanho zero ({detalhe})"
                return True, detalhe
            if self.ambiente() == "windows":
                user32 = self._user32()
                hwnd = int(janela.window_id)
                if not user32.IsWindow(hwnd):
                    return False, "hwnd nao existe mais"
                pai = user32.GetParent(hwnd)
                detalhe = f"pai={pai} area={int(area.winId())}"
                if pai != int(area.winId()):
                    return False, f"pai diferente ({detalhe})"
                if not user32.IsWindowVisible(hwnd):
                    return None, f"nao visivel ({detalhe})"
                return True, detalhe
        except Exception as erro:
            return None, f"erro ao conferir: {erro!r}"
        return None, "ambiente sem conferencia de saude"

    def saude_encaixe(self, janela, area):
        return self.saude_encaixe_detalhada(janela, area)[0]

    def redimensionar(self, janela, area):
        if janela is None:
            return
        try:
            if self.ambiente() == "x11" and self.em_overlay(janela):
                registro = self._overlays[int(janela.window_id)]
                if registro.get("visivel"):
                    retangulo = self._retangulo_overlay_area(
                        area, registro.get("proporcao"))
                    registro["retangulo"] = retangulo
                    lib, display = self._abrir_display()
                    try:
                        antes = self._atributos_x11(
                            lib, display, int(janela.window_id))
                        # Escapou da aba (video 02/01: tela
                        # remota cobrindo o Maxcast inteiro)?
                        # Tira fullscreen/maximizado do WM e
                        # contem ja neste tick, sem repedir
                        # maximizado -- era o pedido repetido
                        # que fazia o WM expandir de novo.
                        esperado = self._retangulo_janela_overlay(
                            retangulo)
                        atual = None if antes is None else (
                            antes.get("x"), antes.get("y"),
                            antes.get("largura"),
                            antes.get("altura"))
                        escapou = (
                            atual is not None
                            and (atual[0] < esperado[0]
                                 or atual[1] < esperado[1]
                                 or atual[0] + atual[2]
                                 > esperado[0] + esperado[2]
                                 or atual[1] + atual[3]
                                 > esperado[1] + esperado[3]))
                        assinatura = (atual, esperado)
                        if escapou and registro.get(
                                "contencao_falhou") == assinatura:
                            # Log real 02/01 10:28: pedido
                            # 1908x868+6+120, obtido
                            # 2032x1193+-56+-50 a cada tick,
                            # sem parar. Contencao ja tentada
                            # com escalada e nao pegou nesta
                            # geometria: nao reaplicar o mesmo
                            # pedido nem repetir o log. So
                            # tenta de novo se a janela ou a
                            # area mudarem (assinatura nova).
                            return
                        if escapou:
                            if registro.get(
                                    "contencao_log") != assinatura:
                                registro["contencao_log"] = (
                                    assinatura)
                                _log(
                                    "overlay escapou da aba: "
                                    "janela "
                                    f"{int(janela.window_id)} "
                                    f"estava {atual}, contendo "
                                    f"em {esperado}")
                            # Escalada, nao repeticao: tira
                            # maximizado/fullscreen de verdade
                            # (ClientMessage + propriedade) e
                            # trava min=max no tamanho da aba
                            # via WM_NORMAL_HINTS, para o WM
                            # nao deixar a janela maior que a
                            # area. Hints saem ao liberar/
                            # esconder (_decoracoes_overlay).
                            self._desmaximizar_overlay_x11(
                                lib, display,
                                int(janela.window_id))
                            self._hints_tamanho_overlay_x11(
                                lib, display,
                                int(janela.window_id),
                                esperado[2], esperado[3])
                            registro["hints_contencao"] = (
                                esperado[2], esperado[3])
                        elif registro.pop(
                                "hints_contencao", None):
                            # Voltou para dentro: solta a
                            # trava, senao ela impede o
                            # RustDesk de encolher proporcional
                            # e de acompanhar outra area.
                            registro.pop("contencao_falhou", None)
                            registro.pop("contencao_log", None)
                            try:
                                lib.XDeleteProperty(
                                    display,
                                    int(janela.window_id),
                                    lib.XInternAtom(
                                        display,
                                        b"WM_NORMAL_HINTS",
                                        False))
                            except Exception:
                                pass
                        proporcional = (
                            self._largura_proporcional_aceita(
                                esperado, atual))
                        if proporcional is not None:
                            # RustDesk encolheu a largura para
                            # a proporcao remota (log 02/01:
                            # 1908 -> 1109, altura igual).
                            # Nao brigar reaplicando a largura
                            # da aba: era a briga que cortava
                            # a parte inferior. So centraliza
                            # e reaplica a mascara da listra
                            # na largura real.
                            if atual[0] != proporcional[0]:
                                lib.XMoveWindow(
                                    display,
                                    int(janela.window_id),
                                    proporcional[0],
                                    proporcional[1])
                                lib.XFlush(display)
                            self._recortar_listra_x11(
                                lib, display,
                                int(janela.window_id),
                                proporcional[2],
                                int(retangulo[3]))
                            if registro.get(
                                    "proporcional") != proporcional:
                                registro["proporcional"] = (
                                    proporcional)
                                _log(
                                    "overlay proporcional aceito: "
                                    f"janela "
                                    f"{int(janela.window_id)} "
                                    f"{proporcional[2]}x"
                                    f"{proporcional[3]}+"
                                    f"{proporcional[0]}+"
                                    f"{proporcional[1]} (largura "
                                    "do RustDesk, altura cheia; "
                                    "sem brigar com a aba)")
                        else:
                            registro.pop("proporcional", None)
                            self._posicionar_overlay_x11(
                                lib, display,
                                int(janela.window_id),
                                retangulo,
                                preservar_hints=escapou)
                            if escapou:
                                depois = self._atributos_x11(
                                    lib, display,
                                    int(janela.window_id))
                                obtido = (
                                    None if depois is None else (
                                        depois.get("x"),
                                        depois.get("y"),
                                        depois.get("largura"),
                                        depois.get("altura")))
                                ainda_fora = (
                                    obtido is not None
                                    and None not in obtido
                                    and (
                                        obtido[0] < esperado[0]
                                        or obtido[1] < esperado[1]
                                        or obtido[0] + obtido[2]
                                        > esperado[0]
                                        + esperado[2]
                                        or obtido[1] + obtido[3]
                                        > esperado[1]
                                        + esperado[3]))
                                if ainda_fora:
                                    # Nao pegou nem com
                                    # escalada: registra e
                                    # para a briga nesta
                                    # geometria (ver topo).
                                    registro[
                                        "contencao_falhou"] = (
                                        assinatura)
                                    _log(
                                        "overlay contencao nao "
                                        "pegou: janela "
                                        f"{int(janela.window_id)}"
                                        f" segue {obtido} fora "
                                        f"de {esperado}; parando "
                                        "de reaplicar ate a "
                                        "geometria mudar")
                                else:
                                    registro.pop(
                                        "contencao_falhou", None)
                    finally:
                        lib.XCloseDisplay(display)
            elif self.ambiente() == "x11":
                lib, display = self._abrir_display()
                try:
                    largura, altura = self._tamanho_fisico_area(area)
                    self._ajustar_geometria_x11(
                        lib, display, int(janela.window_id),
                        largura, altura,
                    )
                finally:
                    lib.XCloseDisplay(display)
            elif self.ambiente() == "windows":
                self._redimensionar_windows(janela, area)
        except Exception:
            pass

    def focar(self, janela, area=None):
        if janela is None:
            return False
        try:
            if self.ambiente() == "x11" and self.em_overlay(janela):
                lib, display = self._abrir_display()
                try:
                    return self._focar_overlay_x11(
                        lib, display, int(janela.window_id))
                finally:
                    lib.XCloseDisplay(display)
            if self.ambiente() == "x11":
                area_id = int(area.winId()) if area is not None else None
                return self._focar_x11(janela, area_id=area_id)
            if self.ambiente() == "windows":
                user32 = self._user32()
                hwnd = int(janela.window_id)
                # Janela filha: foco nela; janela separada: traz
                # para frente também.
                user32.SetForegroundWindow(hwnd)
                user32.SetFocus(hwnd)
                return True
        except Exception:
            return False
        return False

    def trazer_para_frente(self, janela):
        if janela is None:
            return False
        try:
            if self.ambiente() == "x11":
                self._focar_x11(janela, mapear=True)
                return True
            if self.ambiente() == "windows":
                user32 = self._user32()
                hwnd = int(janela.window_id)
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                user32.SetForegroundWindow(hwnd)
                user32.SetFocus(hwnd)
                return True
        except Exception:
            return False
        return False

    def fechar(self, janela):
        """Pede o fechamento educado da janela da sessão."""
        if janela is None:
            return False
        try:
            if self.ambiente() == "x11":
                return self._fechar_x11(janela)
            if self.ambiente() == "windows":
                WM_CLOSE = 0x0010
                return bool(self._user32().PostMessageW(
                    int(janela.window_id), WM_CLOSE, 0, 0
                ))
        except Exception:
            return False
        return False

    def existe(self, janela):
        if janela is None:
            return False
        try:
            if self.ambiente() == "x11":
                return self._existe_x11(janela)
            if self.ambiente() == "windows":
                return bool(self._user32().IsWindow(
                    int(janela.window_id)
                ))
        except Exception:
            return False
        return False

    # -- X11 ---------------------------------------------------------
    def _lib_x11(self):
        import ctypes

        try:
            lib = ctypes.CDLL("libX11.so.6")
        except OSError as erro:
            raise ErroEncaixe(
                "Biblioteca gráfica X11 não encontrada."
            ) from erro
        # Assinaturas explícitas: sem isso o ctypes corta ponteiros
        # de 64 bits para int e o processo pode cair.
        void_p = ctypes.c_void_p
        ulong = ctypes.c_ulong
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XOpenDisplay.restype = void_p
        lib.XCloseDisplay.argtypes = [void_p]
        lib.XDefaultRootWindow.argtypes = [void_p]
        lib.XDefaultRootWindow.restype = ulong
        lib.XQueryTree.argtypes = [
            void_p, ulong, ctypes.POINTER(ulong),
            ctypes.POINTER(ulong),
            ctypes.POINTER(ctypes.POINTER(ulong)),
            ctypes.POINTER(ctypes.c_uint),
        ]
        lib.XFree.argtypes = [void_p]
        lib.XInternAtom.argtypes = [void_p, ctypes.c_char_p, ctypes.c_int]
        lib.XInternAtom.restype = ulong
        lib.XGetWindowProperty.argtypes = [
            void_p, ulong, ulong, ctypes.c_long, ctypes.c_long,
            ctypes.c_int, ulong, ctypes.POINTER(ulong),
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ulong),
            ctypes.POINTER(ulong), ctypes.POINTER(void_p),
        ]
        lib.XFetchName.argtypes = [
            void_p, ulong, ctypes.POINTER(ctypes.c_char_p)
        ]
        lib.XGetClassHint.argtypes = [void_p, ulong, void_p]
        lib.XGetWindowAttributes.argtypes = [void_p, ulong, void_p]
        lib.XMapWindow.argtypes = [void_p, ulong]
        lib.XUnmapWindow.argtypes = [void_p, ulong]
        lib.XIconifyWindow.argtypes = [
            void_p, ulong, ctypes.c_int]
        lib.XIconifyWindow.restype = ctypes.c_int
        lib.XDefaultScreen.argtypes = [void_p]
        lib.XDefaultScreen.restype = ctypes.c_int
        lib.XMoveResizeWindow.argtypes = [
            void_p, ulong, ctypes.c_int, ctypes.c_int,
            ctypes.c_uint, ctypes.c_uint,
        ]
        lib.XMoveWindow.argtypes = [
            void_p, ulong, ctypes.c_int, ctypes.c_int,
        ]
        lib.XMoveWindow.restype = ctypes.c_int
        lib.XLowerWindow.argtypes = [void_p, ulong]
        lib.XLowerWindow.restype = ctypes.c_int
        lib.XChangeProperty.argtypes = [
            void_p, ulong, ulong, ulong, ctypes.c_int,
            ctypes.c_int, void_p, ctypes.c_int,
        ]
        lib.XGetAtomName.argtypes = [void_p, ulong]
        lib.XGetAtomName.restype = void_p
        lib.XRaiseWindow.argtypes = [void_p, ulong]
        lib.XSetInputFocus.argtypes = [
            void_p, ulong, ctypes.c_int, ulong
        ]
        lib.XReparentWindow.argtypes = [
            void_p, ulong, ulong, ctypes.c_int, ctypes.c_int
        ]
        lib.XSendEvent.argtypes = [
            void_p, ulong, ctypes.c_int, ctypes.c_long, void_p
        ]
        lib.XFlush.argtypes = [void_p]
        lib.XDeleteProperty.argtypes = [void_p, ulong, ulong]
        lib.XClearArea.argtypes = [
            void_p, ulong, ctypes.c_int, ctypes.c_int,
            ctypes.c_uint, ctypes.c_uint, ctypes.c_int,
        ]
        lib.XSync.argtypes = [void_p, ctypes.c_int]
        lib.XSelectInput.argtypes = [void_p, ulong, ctypes.c_long]
        lib.XNextEvent.argtypes = [void_p, void_p]
        lib.XGetInputFocus.argtypes = [
            void_p, ctypes.POINTER(ulong),
            ctypes.POINTER(ctypes.c_int),
        ]
        lib.XQueryPointer.argtypes = [
            void_p, ulong, ctypes.POINTER(ulong),
            ctypes.POINTER(ulong), ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_uint),
        ]
        lib.XQueryPointer.restype = ctypes.c_int
        # TODA funcao chamada precisa de assinatura: sem argtypes
        # o ctypes passa o Display* (int Python) como c_int de 32
        # bits, truncando o ponteiro de 64 bits e derrubando o
        # processo (relato real 01/01 23:37).
        lib.XPending.argtypes = [void_p]
        lib.XPending.restype = ctypes.c_int
        lib.XSetWindowBorderWidth.argtypes = [
            void_p, ulong, ctypes.c_uint,
        ]
        lib.XSetWindowBorderWidth.restype = ctypes.c_int
        lib.XSetTransientForHint.argtypes = [void_p, ulong, ulong]
        lib.XSetTransientForHint.restype = ctypes.c_int
        # Restypes explicitos: retorno int por padrao esta certo
        # para estas, mas explicito nao deixa duvida nem regressao.
        for nome in (
            "XCloseDisplay", "XQueryTree", "XGetWindowProperty",
            "XFetchName", "XGetClassHint", "XGetWindowAttributes",
            "XMapWindow", "XUnmapWindow", "XMoveResizeWindow",
            "XChangeProperty", "XRaiseWindow", "XSetInputFocus",
            "XReparentWindow", "XSendEvent", "XFlush",
            "XDeleteProperty", "XClearArea", "XSync",
            "XSelectInput", "XNextEvent", "XGetInputFocus",
        ):
            getattr(lib, nome).restype = ctypes.c_int
        lib.XFree.restype = ctypes.c_int
        # Varias threads usam Xlib (sondagem + interface,
        # displays separados): sem XInitThreads antes do primeiro
        # uso, o Xlib nao e seguro entre threads e pode cair.
        if not GerenciadorJanelaRemota._xlib_threads_pronto:
            lib.XInitThreads.argtypes = []
            lib.XInitThreads.restype = ctypes.c_int
            lib.XInitThreads()
            GerenciadorJanelaRemota._xlib_threads_pronto = True
        # Erros X (ex.: janela que sumiu) não podem derrubar o app.
        # Handler em referencia de classe: nunca coletado pelo GC
        # enquanto o Xlib guarda o ponteiro da funcao.
        if GerenciadorJanelaRemota._erro_handler_global is None:
            tipo = ctypes.CFUNCTYPE(
                ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p
            )
            GerenciadorJanelaRemota._erro_handler_global = tipo(
                lambda _d, _e: 0
            )
            lib.XSetErrorHandler.argtypes = [tipo]
            lib.XSetErrorHandler(
                GerenciadorJanelaRemota._erro_handler_global
            )
        self._erro_handler = (
            GerenciadorJanelaRemota._erro_handler_global
        )
        return lib

    def _abrir_display(self):
        import ctypes

        lib = self._lib_x11()
        lib.XOpenDisplay.restype = ctypes.c_void_p
        display = lib.XOpenDisplay(None)
        if not display:
            raise ErroEncaixe(
                "Não foi possível falar com o servidor gráfico X11."
            )
        return lib, display

    def _janelas_x11(self):
        try:
            return self._janelas_x11_ctypes()
        except ErroEncaixe:
            if shutil.which("xdotool"):
                return self._janelas_xdotool()
            raise

    def _janelas_x11_ctypes(self):
        """Todas as janelas top-level do X11, sem filtrar processo.

        Une ``_NET_CLIENT_LIST`` (janelas gerenciadas pelo WM),
        filhos diretos da raiz e filhos desses (a janela cliente
        dentro da moldura do WM), deduplicando. A enumeração
        anterior só enxergava, na prática, a principal e uma
        auxiliar do RustDesk; a janela da sessão (outro processo/
        classe) sumia do diagnóstico.
        """
        import ctypes

        lib, display = self._abrir_display()
        try:
            lib.XDefaultRootWindow.restype = ctypes.c_ulong
            raiz = int(lib.XDefaultRootWindow(display))
            ids = []
            vistos = set()

            def adicionar(window_id):
                window_id = int(window_id or 0)
                if window_id and window_id != raiz \
                        and window_id not in vistos:
                    vistos.add(window_id)
                    ids.append(window_id)

            for window_id in self._propriedade_lista_x11(
                lib, display, raiz, "_NET_CLIENT_LIST"
            ):
                adicionar(window_id)
            filhos_raiz = self._filhos_x11(lib, display, raiz)
            for window_id in filhos_raiz:
                adicionar(window_id)
            # Cliente dentro da moldura: filhos dos filhos da raiz
            # e dos itens do _NET_CLIENT_LIST.
            for window_id in list(ids):
                for filho in self._filhos_x11(
                    lib, display, window_id
                ):
                    adicionar(filho)
            janelas = []
            for atual in ids:
                atributos = self._atributos_x11(
                    lib, display, atual
                )
                if atributos is None:
                    continue
                titulo = self._titulo_x11(lib, display, atual)
                classe = self._classe_x11(lib, display, atual)
                pid = self._pid_x11(lib, display, atual)
                janelas.append(JanelaRemota(
                    window_id=int(atual),
                    pid=pid,
                    titulo=titulo,
                    processo=self._processo_linux(pid),
                    largura=atributos["largura"],
                    altura=atributos["altura"],
                    classe=classe,
                    tipo=self._tipo_x11(lib, display, atual),
                    x=atributos["x"],
                    y=atributos["y"],
                    map_state=atributos["map_state"],
                    override_redirect=atributos["override_redirect"],
                    pai_id=self._pai_x11(lib, display, atual),
                    ppid=self._ppid_linux(pid),
                ))
            return janelas
        finally:
            lib.XCloseDisplay(display)

    def _propriedade_lista_x11(self, lib, display, janela, nome):
        import ctypes

        lib.XInternAtom.restype = ctypes.c_ulong
        atomo = lib.XInternAtom(display, nome.encode(), True)
        if not atomo:
            return []
        tipo = ctypes.c_ulong()
        formato = ctypes.c_int()
        itens = ctypes.c_ulong()
        restantes = ctypes.c_ulong()
        dados = ctypes.c_void_p()
        ok = lib.XGetWindowProperty(
            display, int(janela), atomo, 0, 4096, False, 0,
            ctypes.byref(tipo), ctypes.byref(formato),
            ctypes.byref(itens), ctypes.byref(restantes),
            ctypes.byref(dados),
        )
        if ok != 0 or not dados.value or formato.value != 32:
            if dados.value:
                lib.XFree(dados)
            return []
        try:
            valores = ctypes.cast(
                dados, ctypes.POINTER(ctypes.c_ulong)
            )
            return [int(valores[i]) for i in range(itens.value)]
        finally:
            lib.XFree(dados)

    def _atributos_x11(self, lib, display, janela):
        import ctypes

        buffer = ctypes.create_string_buffer(256)
        if not lib.XGetWindowAttributes(
            display, int(janela), buffer
        ):
            return None
        inteiros = ctypes.cast(
            buffer, ctypes.POINTER(ctypes.c_int)
        )
        # XWindowAttributes (64 bits): x,y,width,height,
        # border_width,depth, visual*, root, class, gravities,
        # backing_store, backing_planes/pixel (ulong), save_under,
        # map_installed, map_state, máscaras (long), override.
        return {
            "x": int(inteiros[0]),
            "y": int(inteiros[1]),
            "largura": max(int(inteiros[2]), 0),
            "altura": max(int(inteiros[3]), 0),
            "map_state": int(inteiros[23]),
            "override_redirect": bool(inteiros[30]),
        }

    @staticmethod
    def _ppid_linux(pid):
        if not pid:
            return None
        try:
            with open(
                f"/proc/{int(pid)}/stat", encoding="utf-8"
            ) as arq:
                conteudo = arq.read()
            # comm pode ter espaços/parênteses: ppid é o 2º campo
            # depois do último ')'.
            resto = conteudo.rsplit(")", 1)[1].split()
            return int(resto[1])
        except (OSError, IndexError, ValueError):
            return None

    def _filhos_x11(self, lib, display, janela):
        import ctypes

        raiz = ctypes.c_ulong()
        pai = ctypes.c_ulong()
        filhos = ctypes.POINTER(ctypes.c_ulong)()
        quantidade = ctypes.c_uint()
        ok = lib.XQueryTree(
            display, janela, ctypes.byref(raiz), ctypes.byref(pai),
            ctypes.byref(filhos), ctypes.byref(quantidade),
        )
        if not ok or not filhos:
            return []
        try:
            return [int(filhos[i]) for i in range(quantidade.value)]
        finally:
            lib.XFree(filhos)

    def _propriedade_x11(self, lib, display, janela, nome):
        import ctypes

        lib.XInternAtom.restype = ctypes.c_ulong
        atomo = lib.XInternAtom(display, nome.encode(), True)
        if not atomo:
            return None
        tipo = ctypes.c_ulong()
        formato = ctypes.c_int()
        itens = ctypes.c_ulong()
        restantes = ctypes.c_ulong()
        dados = ctypes.c_void_p()
        ok = lib.XGetWindowProperty(
            display, janela, atomo, 0, 1024, False, 0,
            ctypes.byref(tipo), ctypes.byref(formato),
            ctypes.byref(itens), ctypes.byref(restantes),
            ctypes.byref(dados),
        )
        if ok != 0 or not dados.value:
            return None
        try:
            if formato.value == 8:
                bruto = ctypes.string_at(dados.value, itens.value)
                return bruto.decode("utf-8", "replace")
            if formato.value == 32 and itens.value:
                return ctypes.cast(
                    dados, ctypes.POINTER(ctypes.c_ulong)
                )[0]
            return None
        finally:
            lib.XFree(dados)

    def _titulo_x11(self, lib, display, janela):
        titulo = self._propriedade_x11(
            lib, display, janela, "_NET_WM_NAME"
        )
        if isinstance(titulo, str) and titulo.strip():
            return titulo.strip()
        import ctypes

        nome = ctypes.c_char_p()
        if lib.XFetchName(display, janela, ctypes.byref(nome)) and nome.value:
            try:
                return nome.value.decode("utf-8", "replace").strip()
            finally:
                lib.XFree(nome)
        return ""

    def _classe_x11(self, lib, display, janela):
        import ctypes

        class Dica(ctypes.Structure):
            _fields_ = [
                ("res_name", ctypes.c_void_p),
                ("res_class", ctypes.c_void_p),
            ]

        dica = Dica()
        if not lib.XGetClassHint(display, janela, ctypes.byref(dica)):
            return ""
        partes = []
        for ponteiro in (dica.res_class, dica.res_name):
            if ponteiro:
                partes.append(
                    ctypes.string_at(ponteiro).decode(
                        "utf-8", "replace"
                    )
                )
                lib.XFree(ponteiro)
        return " ".join(partes)

    def _tipo_x11(self, lib, display, janela):
        atomo = self._propriedade_x11(
            lib, display, janela, "_NET_WM_WINDOW_TYPE"
        )
        if not isinstance(atomo, int) or not atomo:
            return ""
        try:
            nome = lib.XGetAtomName(display, atomo)
        except Exception:
            return ""
        if not nome:
            return ""
        import ctypes

        try:
            return ctypes.string_at(nome).decode(
                "utf-8", "replace"
            )
        finally:
            lib.XFree(nome)

    def _pid_x11(self, lib, display, janela):
        pid = self._propriedade_x11(lib, display, janela, "_NET_WM_PID")
        return int(pid) if isinstance(pid, int) and pid > 0 else None

    @staticmethod
    def _processo_linux(pid):
        if not pid:
            return ""
        try:
            with open(f"/proc/{int(pid)}/comm", encoding="utf-8") as arq:
                return arq.read().strip()
        except OSError:
            return ""

    def _janelas_xdotool(self):
        try:
            ids = []
            for busca in (
                ["search", "--onlyvisible", "--name", "."],
                ["search", "--onlyvisible", "--class", ".*"],
            ):
                saida = subprocess.run(
                    ["xdotool", *busca],
                    capture_output=True, text=True, timeout=5,
                    check=False,
                )
                for linha in saida.stdout.splitlines():
                    if linha.strip() not in ids:
                        ids.append(linha.strip())
        except (OSError, subprocess.TimeoutExpired) as erro:
            raise ErroEncaixe(
                "Não foi possível listar as janelas do sistema."
            ) from erro
        janelas = []
        for linha in ids:
            try:
                window_id = int(linha.strip())
            except ValueError:
                continue
            titulo = self._xdotool(["getwindowname", str(window_id)])
            pid_texto = self._xdotool(["getwindowpid", str(window_id)])
            pid = int(pid_texto) if pid_texto.isdigit() else None
            geometria = self._xdotool(
                ["getwindowgeometry", str(window_id)]
            )
            largura = altura = x = y = 0
            casamento = re.search(
                r"Position: (-?\d+),(-?\d+).*?Geometry: (\d+)x(\d+)",
                geometria, re.S,
            )
            if casamento:
                x, y, largura, altura = (
                    int(v) for v in casamento.groups()
                )
            janelas.append(JanelaRemota(
                window_id=window_id, pid=pid, titulo=titulo,
                processo=self._processo_linux(pid),
                largura=largura, altura=altura,
                classe=self._xdotool(
                    ["getwindowclassname", str(window_id)]
                ),
                x=x, y=y, map_state=2,
                ppid=self._ppid_linux(pid),
            ))
        return janelas

    @staticmethod
    def _xdotool(argumentos):
        try:
            saida = subprocess.run(
                ["xdotool", *argumentos],
                capture_output=True, text=True, timeout=5, check=False,
            )
            return saida.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def _tamanho_x11(self, lib, display, janela):
        atributos = self._atributos_x11(lib, display, janela)
        if atributos is None:
            return 0, 0
        return atributos["largura"], atributos["altura"]

    def _existe_x11(self, janela):
        import ctypes

        lib, display = self._abrir_display()
        try:
            atributos = ctypes.create_string_buffer(256)
            return bool(lib.XGetWindowAttributes(
                display, int(janela.window_id), atributos
            ))
        finally:
            lib.XCloseDisplay(display)

    def _focar_x11(self, janela, mapear=False, area_id=None):
        lib, display = self._abrir_display()
        try:
            return self._ativar_janela_x11(
                lib, display, int(janela.window_id),
                area_id=area_id, mapear=mapear,
            )
        finally:
            lib.XCloseDisplay(display)

    def _ancestrais_x11(self, lib, display, janela_id):
        """[pai, avo, ..., topo] ate a raiz (sem a raiz)."""
        raiz = int(lib.XDefaultRootWindow(display))
        ancestrais = []
        atual = int(janela_id)
        for _ in range(12):
            pai = self._pai_x11(lib, display, atual)
            if not pai or int(pai) == raiz:
                break
            ancestrais.append(int(pai))
            atual = int(pai)
        return ancestrais

    def _ativar_topo_x11(self, lib, display, topo_id):
        """Pede ao WM para ativar a janela de topo (Maxcast).

        Sem isto, o XSetInputFocus direto na filha era desfeito
        pelo WM/Qt e o foco ficava na area/ancestral (log real:
        "pediu foco, mas o foco ficou em" outra janela, sempre).
        _NET_ACTIVE_WINDOW na raiz e o pedido padrao EWMH.
        """
        import ctypes

        raiz = int(lib.XDefaultRootWindow(display))
        atomo = lib.XInternAtom(
            display, b"_NET_ACTIVE_WINDOW", False)
        evento = ctypes.create_string_buffer(192)
        inteiros = ctypes.cast(evento, ctypes.POINTER(ctypes.c_int))
        longs = ctypes.cast(evento, ctypes.POINTER(ctypes.c_ulong))
        inteiros[0] = 33  # ClientMessage
        longs[4] = int(topo_id)
        longs[5] = int(atomo)
        inteiros[12] = 32
        longs[7] = 1  # source: aplicacao
        longs[8] = 0  # CurrentTime
        longs[9] = 0
        # SubstructureRedirect|SubstructureNotify na raiz.
        lib.XSendEvent(
            display, raiz, False, (1 << 20) | (1 << 19), evento)
        lib.XRaiseWindow(display, int(topo_id))

    def _ativar_janela_x11(self, lib, display, janela_id,
                           area_id=None, mapear=False):
        """Levanta, ativa e foca a janela filha de verdade.

        Relato real 25/12: encaixou rápido, mas clique nenhum
        respondia dentro da aba (nem OK nem Cancelar do diálogo
        do RustDesk) e a imagem congelava. Ao desmapear para
        reparentar, o gerenciador marca a janela como
        withdrawn/hidden; depois do reparent ela não é mais
        gerenciada e ninguém limpa esse estado — o GTK/Flutter
        pode se considerar oculto/inativo e não processar
        entrada nem pintura. E o foco de teclado ficava na
        janela-mãe do Qt, não na filha.

        Aqui: mapeia (se pedido), sobe na pilha da área, limpa
        o estado hidden/withdrawn, dá foco X real, manda
        WM_TAKE_FOCUS e os avisos XEmbed de janela ativa/com
        foco (o que um GtkSocket faria). Sem XClearArea: focar
        não pode forçar expose de tela cheia na pintura GL —
        isso congelava a visualização em tempo real.
        """
        janela_id = int(janela_id)
        ancestrais = self._ancestrais_x11(lib, display, janela_id)
        topo_id = ancestrais[-1] if ancestrais else janela_id
        if area_id is None and ancestrais:
            area_id = ancestrais[0]
        try:
            if mapear:
                lib.XMapWindow(display, janela_id)
        except Exception:
            pass
        # 1) Ativa o topo no WM; 2) sobe/limpa a filha;
        # 3) WM_TAKE_FOCUS + XEmbed; 4) foco X na filha.
        # So o passo 4 (como era) perdia para o WM/Qt.
        try:
            self._ativar_topo_x11(lib, display, topo_id)
        except Exception:
            pass
        try:
            lib.XRaiseWindow(display, janela_id)
        except Exception:
            pass
        self._limpar_estado_oculto_x11(lib, display, janela_id)
        for _tentativa in range(2):
            try:
                self._enviar_take_focus_x11(
                    lib, display, janela_id)
            except Exception:
                pass
            try:
                self._enviar_xembed_x11(
                    lib, display, janela_id, area_id)
            except Exception:
                pass
            try:
                # RevertToParent=2: se a filha sumir, foco volta
                # ao pai (area), nunca fica orfao.
                lib.XSetInputFocus(display, janela_id, 2, 0)
                lib.XSync(display, False)
            except Exception:
                pass
            foco = self._foco_atual_x11(lib, display)
            if foco == janela_id:
                _log(f"foco X11 ok: janela {janela_id} com foco")
                return True
        _log(
            f"foco X11: janela {janela_id} pediu foco, mas o "
            f"foco ficou em {self._foco_atual_x11(lib, display)} "
            f"(topo={topo_id} area={area_id})"
        )
        return False

    def _foco_atual_x11(self, lib, display):
        import ctypes

        foco = ctypes.c_ulong()
        reversao = ctypes.c_int()
        try:
            lib.XGetInputFocus(
                display, ctypes.byref(foco),
                ctypes.byref(reversao))
            return int(foco.value)
        except Exception:
            return None

    def _limpar_estado_oculto_x11(self, lib, display, janela_id):
        """Remove hidden/withdrawn deixados pelo gerenciador."""
        import ctypes

        try:
            oculto = lib.XInternAtom(
                display, b"_NET_WM_STATE_HIDDEN", False
            )
            focado = lib.XInternAtom(
                display, b"_NET_WM_STATE_FOCUSED", False
            )
            estados = [
                estado
                for estado in self._propriedade_lista_x11(
                    lib, display, janela_id, "_NET_WM_STATE"
                )
                if int(estado) != int(oculto)
            ]
            # Filha reparentada nao e mais gerenciada pelo WM:
            # ninguem marca focada por ela, e o GTK/Flutter pode
            # se considerar inativo e ignorar mouse/teclado.
            if focado and int(focado) not in (
                    int(e) for e in estados):
                estados.append(int(focado))
            atomo_estado = lib.XInternAtom(
                display, b"_NET_WM_STATE", False
            )
            if estados:
                valores = (ctypes.c_ulong * len(estados))(
                    *estados
                )
                lib.XChangeProperty(
                    display, janela_id, atomo_estado, 4, 32, 0,
                    valores, len(estados),
                )
            else:
                lib.XDeleteProperty(
                    display, janela_id, atomo_estado
                )
        except Exception:
            pass
        try:
            # WM_STATE = NormalState (1), sem janela de ícone.
            atomo = lib.XInternAtom(display, b"WM_STATE", False)
            valores = (ctypes.c_ulong * 2)(1, 0)
            lib.XChangeProperty(
                display, janela_id, atomo, atomo, 32, 0,
                valores, 2,
            )
        except Exception:
            pass

    def _enviar_xembed_x11(self, lib, display, janela_id,
                           area_id=None):
        """Avisos XEmbed: embutida, ativa e com foco."""
        import ctypes

        atomo = lib.XInternAtom(display, b"_XEMBED", False)
        # _XEMBED_EMBEDDED_NOTIFY=0, WINDOW_ACTIVATE=1,
        # FOCUS_IN=4 (detalhe 0 = foco normal).
        mensagens = [1, 4]
        if area_id:
            mensagens.insert(0, 0)
        for mensagem in mensagens:
            evento = ctypes.create_string_buffer(192)
            inteiros = ctypes.cast(
                evento, ctypes.POINTER(ctypes.c_int)
            )
            longs = ctypes.cast(
                evento, ctypes.POINTER(ctypes.c_ulong)
            )
            inteiros[0] = 33  # ClientMessage
            longs[4] = int(janela_id)   # window
            longs[5] = int(atomo)       # message_type
            inteiros[12] = 32           # format
            longs[7] = 0                # data.l[0] timestamp
            longs[8] = int(mensagem)    # data.l[1] mensagem
            # XEmbed: data.l[2]=detalhe (embedder no
            # EMBEDDED_NOTIFY), data.l[3]=versao do protocolo.
            longs[9] = int(area_id or 0) if mensagem == 0 else 0
            longs[10] = 0               # versao
            longs[11] = 0
            lib.XSendEvent(
                display, int(janela_id), False, 0, evento
            )

    def _limpar_registro_clique_x11(self, janela_id):
        # Sem grab desde 02/01 (ver _registrar_sem_grab_x11):
        # so limpa registro antigo, se existir.
        registro = self._vigias_clique.pop(int(janela_id), None)
        if registro is not None:
            try:
                registro["parar"].set()
            except Exception:
                pass

    def _registrar_sem_grab_x11(self, janela_id):
        """NAO instala grab nenhum na janela filha.

        Video real 01/01 a noite: encaixe automatico apos
        alguns segundos funcionou, mas o mouse ficou morto
        dentro do encaixe. Suspeito principal: o grab passivo
        de botao do vigia anterior. Ao apertar, o grab passivo
        vira grab ativo do ponteiro com mascara so de
        ButtonPress: movimento e o soltar do botao nao sao
        entregues normalmente a filha, o clique nunca completa
        no RustDesk/Flutter e o mouse parece morto, mesmo com
        owner_events=True e GrabModeAsync.

        Mouse nao precisa de foco X para chegar a filha: sem
        grab, press/motion/release vao direto para ela. O foco
        de teclado e devolvido por sondagem sem interceptar
        evento nenhum (focar_se_clique_na_filha, chamada no
        tick de 250ms da interface) e nos momentos ja
        existentes (encaixar, trocar de aba, alt-tab, clique
        na margem da area).
        """
        _log(
            f"sem grab de clique na janela {int(janela_id)}: "
            "mouse vai direto para a filha; foco por sondagem"
        )
        return None

    def focar_se_clique_na_filha(self, janela, area=None):
        """Clique dentro da filha devolve o foco de teclado."""
        return self._focar_por_sondagem(
            janela, area=area, exigir_botao=True)

    def focar_se_ponteiro_dentro(self, janela, area=None):
        """Ponteiro dentro da filha devolve o foco de teclado."""
        return self._focar_por_sondagem(
            janela, area=area, exigir_botao=False)

    def _focar_por_sondagem(self, janela, area=None,
                            exigir_botao=True):
        """Sondagem XQueryPointer, sem grab nem interceptacao.

        So observa posicao/botoes. Com o ponteiro sobre a filha
        (e botao apertado, quando exigido) e o foco preso no
        Maxcast, devolve o foco X a filha. Foco de outro
        aplicativo nunca e roubado. True quando focou agora.
        """
        if janela is None or self.ambiente() != "x11":
            return False
        janela_id = int(janela.window_id)
        # Overlay escondido (usuario em outro app/aba): NUNCA
        # focar. Relato 02/01: ao abrir o chat com a conexao
        # ativa, o Maxcast puxava de volta -- a sondagem via o
        # clique no outro app (mesma area da tela onde o
        # overlay estava) e mapeava/ativava a filha escondida.
        if janela_id in self._overlays and not self._overlays[
                janela_id].get("visivel"):
            return False
        # Janela ativa de outro app: o usuario saiu por conta
        # propria; nao roubar foco nem levantar nada.
        ativa = self.janela_ativa_x11()
        if ativa:
            proprios = {janela_id}
            try:
                topo = area.window() if area is not None else None
                if topo is not None:
                    proprios.add(int(topo.winId()))
            except Exception:
                pass
            if int(ativa) not in proprios:
                return False
        import ctypes

        try:
            lib, display = self._abrir_display()
        except Exception:
            return False
        try:
            raiz_ret = ctypes.c_ulong()
            filha_ret = ctypes.c_ulong()
            raiz_x = ctypes.c_int()
            raiz_y = ctypes.c_int()
            janela_x = ctypes.c_int()
            janela_y = ctypes.c_int()
            mascara = ctypes.c_uint()
            ok = lib.XQueryPointer(
                display, janela_id, ctypes.byref(raiz_ret),
                ctypes.byref(filha_ret), ctypes.byref(raiz_x),
                ctypes.byref(raiz_y), ctypes.byref(janela_x),
                ctypes.byref(janela_y), ctypes.byref(mascara),
            )
            if not ok:
                return False
            # Button1..5Mask = bits 8..12.
            botoes = int(mascara.value) & 0x1F00
            if exigir_botao and not botoes:
                return False
            atributos = self._atributos_x11(
                lib, display, janela_id)
            if atributos is None:
                return False
            if atributos.get("map_state") != 2:
                # Escondida/minimizada: clique e de outro app.
                return False
            dentro = (
                0 <= janela_x.value < atributos.get("largura", 0)
                and 0 <= janela_y.value
                < atributos.get("altura", 0)
            )
            if not dentro:
                return False
            foco_atual = self._foco_atual_x11(lib, display)
            if foco_atual == janela_id:
                return False
            area_id = (
                int(area.winId()) if area is not None else None)
            # So devolve foco que ja esta no Maxcast (area, topo
            # do app ou ancestral da filha). Foco em outro app:
            # o usuario saiu por conta propria, nao roubar.
            permitidos = {janela_id, area_id}
            try:
                topo = area.window() if area is not None else None
                if topo is not None:
                    permitidos.add(int(topo.winId()))
            except Exception:
                pass
            try:
                permitidos.update(
                    self._ancestrais_x11(lib, display, janela_id))
            except Exception:
                pass
            try:
                # Raiz = nenhuma janela focada, nao outro app.
                permitidos.add(
                    int(lib.XDefaultRootWindow(display)))
            except Exception:
                pass
            if foco_atual and int(foco_atual) not in permitidos:
                return False
            if janela_id in self._overlays:
                focou = self._focar_overlay_x11(
                    lib, display, janela_id)
            else:
                focou = self._ativar_janela_x11(
                    lib, display, janela_id, area_id=area_id)
            _log(
                "ponteiro dentro da filha detectado sem grab "
                f"(botoes={botoes:#x} pos={janela_x.value},"
                f"{janela_y.value}); foco devolvido: {focou}"
            )
            return bool(focou)
        except Exception:
            return False
        finally:
            try:
                lib.XCloseDisplay(display)
            except Exception:
                pass

    def _enviar_take_focus_x11(self, lib, display, janela_id):
        """Envia WM_PROTOCOLS/WM_TAKE_FOCUS para a janela filha."""
        import ctypes

        protocolos = lib.XInternAtom(
            display, b"WM_PROTOCOLS", False
        )
        take_focus = lib.XInternAtom(
            display, b"WM_TAKE_FOCUS", False
        )
        evento = ctypes.create_string_buffer(192)
        inteiros = ctypes.cast(
            evento, ctypes.POINTER(ctypes.c_int)
        )
        longs = ctypes.cast(
            evento, ctypes.POINTER(ctypes.c_ulong)
        )
        inteiros[0] = 33  # ClientMessage
        longs[4] = int(janela_id)       # window
        longs[5] = int(protocolos)      # message_type
        inteiros[12] = 32               # format
        longs[7] = int(take_focus)      # data.l[0]
        longs[8] = 0                    # data.l[1] = CurrentTime
        lib.XSendEvent(
            display, int(janela_id), False, 0, evento
        )

    def _pai_x11(self, lib, display, janela_id):
        import ctypes

        raiz = ctypes.c_ulong()
        pai = ctypes.c_ulong()
        filhos = ctypes.POINTER(ctypes.c_ulong)()
        quantidade = ctypes.c_uint()
        ok = lib.XQueryTree(
            display, int(janela_id), ctypes.byref(raiz),
            ctypes.byref(pai), ctypes.byref(filhos),
            ctypes.byref(quantidade),
        )
        if filhos:
            lib.XFree(filhos)
        return int(pai.value) if ok else None


    def _sem_decoracoes_x11(self, lib, display, janela_id,
                            largura=None, altura=None):
        """Tira decorações e fixa o tamanho na área da sessão.

        _MOTIF_WM_HINTS com decorations=0 esconde barra de título
        e botões do gerenciador. WM_NORMAL_HINTS e REESCRITO com
        min=max=tamanho da area e gravidade NorthWest: apagar os
        hints nao bastou no teste real (01/01, foto e relato
        "abre cortado, tem que abrir a tela inteira") -- o
        RustDesk/Flutter impoe o tamanho proprio (proporcao da
        tela remota) e encolhe a janela dentro da area. Com
        min=max na area, o pedido de encolher do proprio app e
        limitado pelo X/GTK ao tamanho cheio. Ao liberar, os
        hints sao apagados de novo (ver _liberar_x11).
        """
        import ctypes

        try:
            hints = (ctypes.c_ulong * 5)(2, 0, 0, 0, 0)
            lib.XChangeProperty(
                display, janela_id,
                lib.XInternAtom(display, b"_MOTIF_WM_HINTS", False),
                lib.XInternAtom(display, b"_MOTIF_WM_HINTS", False),
                32, 0, hints, 5,
            )
        except Exception:
            pass
        try:
            if largura and altura:
                # XSizeHints (64 bits, 18 longs): flags, x, y,
                # width, height, min_w, min_h, max_w, max_h,
                # w_inc, h_inc, min_aspect(num,den),
                # max_aspect(num,den), base_w, base_h, gravity.
                # Flags: PPosition|PSize|PMinSize|PMaxSize|
                # PWinGravity = 4|8|16|32|512.
                valores = (ctypes.c_long * 18)(
                    4 | 8 | 16 | 32 | 512,
                    0, 0, int(largura), int(altura),
                    int(largura), int(altura),
                    int(largura), int(altura),
                    1, 1, 0, 0, 0, 0,
                    int(largura), int(altura), 1,  # NorthWest
                )
                lib.XChangeProperty(
                    display, janela_id,
                    lib.XInternAtom(
                        display, b"WM_NORMAL_HINTS", False),
                    lib.XInternAtom(
                        display, b"WM_SIZE_HINTS", False),
                    32, 0, valores, 18,
                )
            else:
                lib.XDeleteProperty(
                    display, janela_id,
                    lib.XInternAtom(
                        display, b"WM_NORMAL_HINTS", False
                    ),
                )
        except Exception:
            pass
        try:
            lib.XSetWindowBorderWidth(display, janela_id, 0)
        except Exception:
            pass

    def _ajustar_geometria_x11(self, lib, display, janela_id,
                               largura, altura):
        """Força a janela filha a ocupar exatamente a área.

        Move/redimensiona para 0,0,largura,altura, mapeia, sobe,
        limpa a área (expose) para matar fantasma/duplicação e
        confere a geometria real; se divergir, tenta de novo.
        Devolve (largura_real, altura_real).
        """
        largura = max(int(largura), 1)
        altura = max(int(altura), 1)
        # No-op quando já está exato: reaplicar geometria,
        # apagar hints e forçar expose (XClearArea) a cada
        # resize/show/timer fazia o Flutter relayoutar e
        # repintar sem necessidade, travando a visualização
        # em tempo real do mouse/janelas remotas. Só mexe em
        # mudança real de geometria.
        atributos = self._atributos_x11(lib, display, janela_id)
        if (
            atributos is not None
            and atributos["x"] == 0
            and atributos["y"] == 0
            and atributos["largura"] == largura
            and atributos["altura"] == altura
            and atributos["map_state"] == 2
        ):
            return (largura, altura)
        self._sem_decoracoes_x11(
            lib, display, janela_id, largura, altura)
        real = (0, 0)
        for _tentativa in range(3):
            lib.XMoveResizeWindow(
                display, janela_id, 0, 0, largura, altura
            )
            lib.XMapWindow(display, janela_id)
            lib.XRaiseWindow(display, janela_id)
            # Sem XClearArea/expose forcado: o ConfigureNotify do
            # resize ja manda repintar; expose de tela cheia
            # congelava a pintura GL e gerava fantasma.
            try:
                lib.XSync(display, False)
            except Exception:
                lib.XFlush(display)
            real = self._tamanho_x11(lib, display, janela_id)
            if real == (largura, altura):
                break
            # O app pode ter reescrito os hints entre tentativas:
            # reafirma min=max=area antes de pedir de novo.
            self._sem_decoracoes_x11(
                lib, display, janela_id, largura, altura)
        # Pedido x obtido a cada reaplicacao que mexeu (ajuste
        # exato e no-op silencioso): e a evidencia para saber se
        # o RustDesk esta encolhendo sozinho entre reaplicacoes.
        atributos = self._atributos_x11(
            lib, display, janela_id) or {}
        _log(
            f"geometria X11: pedido {largura}x{altura}+0+0, "
            f"janela {janela_id} obtido {real[0]}x{real[1]}"
            f"+{atributos.get('x')}+{atributos.get('y')} "
            f"map_state={atributos.get('map_state')}"
            + ("" if real == (largura, altura)
               else " DIVERGENTE (app encolhendo a janela?)")
        )
        return real

    def _reparent_x11(self, lib, display, janela_id, pai_id,
                      largura, altura):
        """Reparenta a janela para dentro da área e verifica.

        Desmapeia antes (o gerenciador de janelas solta a janela),
        tira as decorações via _MOTIF_WM_HINTS, reparenta,
        redimensiona para a área e remapeia. Só devolve True se o
        pai confirmado no X11 for a área; se o gerenciador
        recusar/devolver, restaura a janela na área de trabalho.
        """
        import ctypes

        janela_id = int(janela_id)
        pai_id = int(pai_id)
        raiz = int(lib.XDefaultRootWindow(display))
        pai_antes = self._pai_x11(lib, display, janela_id)
        _log(
            f"reparent X11: janela {janela_id} pai atual "
            f"{pai_antes} -> área {pai_id}"
        )
        if pai_antes == pai_id:
            self._ajustar_geometria_x11(
                lib, display, janela_id, largura, altura
            )
            self._ativar_janela_x11(
                lib, display, janela_id, area_id=pai_id
            )
            return True
        # Sem decorações e sem limites de tamanho, antes de
        # desmapear/reparentar.
        self._sem_decoracoes_x11(
            lib, display, janela_id, largura, altura)
        lib.XUnmapWindow(display, janela_id)
        lib.XFlush(display)
        lib.XReparentWindow(display, janela_id, pai_id, 0, 0)
        real = self._ajustar_geometria_x11(
            lib, display, janela_id, largura, altura
        )
        _log(
            f"encaixe X11 geometria: área {int(largura)}x"
            f"{int(altura)}, janela {janela_id} "
            f"{real[0]}x{real[1]}"
        )
        pai_depois = self._pai_x11(lib, display, janela_id)
        _log(
            f"reparent X11: janela {janela_id} pai depois "
            f"{pai_depois} (esperado {pai_id})"
        )
        if pai_depois == pai_id:
            # Ativa/foca já no encaixe: sem isso a filha fica
            # visível mas morta para clique e teclado.
            self._ativar_janela_x11(
                lib, display, janela_id, area_id=pai_id
            )
            return True
        # Recusado: devolve a janela visível na área de trabalho,
        # nunca deixa a sessão escondida/quebrada.
        try:
            lib.XReparentWindow(display, janela_id, raiz, 0, 0)
            lib.XMapWindow(display, janela_id)
            lib.XFlush(display)
        except Exception:
            pass
        return False

    # -- overlay Linux (janela gerenciada sobre a area) ----------
    def _estado_net_wm_x11(self, lib, display, janela_id,
                           adicionar=(), remover=()):
        """Ajusta _NET_WM_STATE sem apagar o resto."""
        import ctypes

        try:
            atuais = [
                int(e) for e in self._propriedade_lista_x11(
                    lib, display, janela_id, "_NET_WM_STATE")
            ]
            for nome in remover:
                atomo = int(lib.XInternAtom(
                    display, nome.encode(), False))
                atuais = [e for e in atuais if e != atomo]
            for nome in adicionar:
                atomo = int(lib.XInternAtom(
                    display, nome.encode(), False))
                if atomo and atomo not in atuais:
                    atuais.append(atomo)
            atomo_estado = lib.XInternAtom(
                display, b"_NET_WM_STATE", False)
            if atuais:
                valores = (ctypes.c_ulong * len(atuais))(*atuais)
                lib.XChangeProperty(
                    display, janela_id, atomo_estado, 4, 32, 0,
                    valores, len(atuais))
            else:
                lib.XDeleteProperty(
                    display, janela_id, atomo_estado)
        except Exception:
            pass

    # Diagnostico do Rodrigo (02/01, madrugada): a escala so
    # pega quando a janela do RustDesk esta maximizada/tela
    # cheia pela barra branca dele; em modo janela a tela fica
    # cortada. Entao o overlay pede o estado maximizado ao WM
    # (o mesmo sinal do botao maximizar) e contem a geometria
    # na area da aba, para as abas/barra do Maxcast seguirem
    # visiveis. Nada de _NET_WM_STATE_FULLSCREEN: esse cobre a
    # tela inteira e esconde o Maxcast.
    _ESTADOS_MAXIMIZADO = (
        "_NET_WM_STATE_MAXIMIZED_VERT",
        "_NET_WM_STATE_MAXIMIZED_HORZ",
    )

    # Listra branca (relato/foto 02/01): e a barra de abas
    # INTERNA do RustDesk Flutter (logo, codigo da sessao,
    # minimizar/maximizar/fechar), 28px logicos, que so some
    # no fullscreen dele -- nao e decoracao do Mint, entao
    # _MOTIF_WM_HINTS nao tira. Recorte: a janela sobe essa
    # altura e ganha ela a mais, e uma mascara XShape deixa
    # visivel so o retangulo da aba. A tela do outro PC cai
    # exatamente na area, ponta a ponta, sem listra e sem
    # cortar embaixo. Janela separada limpa a mascara.
    _ALTURA_LISTRA_RUSTDESK = 36

    @classmethod
    def _retangulo_janela_overlay(cls, retangulo_area):
        x, y, largura, altura = (int(v) for v in retangulo_area)
        listra = cls._ALTURA_LISTRA_RUSTDESK
        return (x, y - listra, largura, altura + listra)

    @classmethod
    def _largura_proporcional_aceita(cls, esperado, atual):
        """Largura que o proprio RustDesk escolheu, se valida.

        Log real 02/01: pedido 1908x868+6+120, obtido igual;
        depois obtido 1109x868+68+120. Ou seja, a geometria
        pedida E entregue -- quem muda e o RustDesk, que
        encolhe a largura para a proporcao da tela remota na
        altura cheia (1109x868 ~ canvas 4:3). O tick
        reaplicava 1908 a cada 250ms e os dois brigavam: a
        escala adaptativa era calculada para um tamanho e
        pintada em outro, e a parte inferior (barra de
        tarefas remota) ficava cortada mesmo com a geometria
        "exata" no log. Parar a briga: altura e topo iguais
        aos pedidos e largura menor = tamanho proporcional
        do RustDesk; aceitar, centralizar na area e nao
        redimensionar. A imagem cabe inteira na altura, com
        a barra de tarefas visivel; preencher a largura
        toda sem deformar nao existe (so esticando no fork).
        """
        if not atual or any(v is None for v in atual):
            return None
        ex, ey, elargura, ealtura = (int(v) for v in esperado)
        _ax, ay, alargura, aaltura = (int(v) for v in atual)
        if ay != ey or aaltura != ealtura:
            return None
        if not 600 <= alargura < elargura:
            return None
        x = ex + (elargura - alargura) // 2
        return (x, ey, alargura, ealtura)

    def _recortar_listra_x11(self, lib, display, janela_id,
                             largura, altura_area, aplicar=True):
        """Mascara XShape: some a listra, fica a tela do PC."""
        import ctypes

        try:
            funcao = getattr(lib, "XShapeCombineRectangles", None)
            if funcao is None:
                if not isinstance(lib, ctypes.CDLL):
                    return False
                xext = ctypes.CDLL("libXext.so.6")
                funcao = xext.XShapeCombineRectangles
                funcao.argtypes = [
                    ctypes.c_void_p, ctypes.c_ulong,
                    ctypes.c_int, ctypes.c_int, ctypes.c_int,
                    ctypes.c_void_p, ctypes.c_int,
                    ctypes.c_int, ctypes.c_int]
                funcao.restype = ctypes.c_int
            if aplicar:
                class Retangulo(ctypes.Structure):
                    _fields_ = [("x", ctypes.c_short),
                                ("y", ctypes.c_short),
                                ("width", ctypes.c_ushort),
                                ("height", ctypes.c_ushort)]

                ret = Retangulo(
                    0, self._ALTURA_LISTRA_RUSTDESK,
                    int(largura), int(altura_area))
                # ShapeBounding=0, ShapeSet=0, YXBanded=0.
                funcao(display, int(janela_id), 0, 0, 0,
                       ctypes.byref(ret), 1, 0, 0)
            else:
                # Sem retangulos: volta a janela inteira.
                funcao(display, int(janela_id), 0, 0, 0,
                       None, 0, 0, 0)
            lib.XFlush(display)
            return True
        except Exception:
            return False

    def _pedir_estado_wm_x11(self, lib, display, janela_id,
                             adicionar, nomes):
        """ClientMessage _NET_WM_STATE para a raiz (EWMH).

        Janela gerenciada: quem muda _NET_WM_STATE e o WM, nao
        XChangeProperty direto. acao 1=adicionar, 0=remover.
        """
        import ctypes

        raiz = int(lib.XDefaultRootWindow(display))
        atomo_estado = lib.XInternAtom(
            display, b"_NET_WM_STATE", False)
        atomos = [
            int(lib.XInternAtom(display, nome.encode(), False))
            for nome in nomes
        ]
        evento = ctypes.create_string_buffer(192)
        inteiros = ctypes.cast(evento, ctypes.POINTER(ctypes.c_int))
        longs = ctypes.cast(evento, ctypes.POINTER(ctypes.c_ulong))
        inteiros[0] = 33  # ClientMessage
        longs[4] = int(janela_id)
        longs[5] = int(atomo_estado)
        inteiros[12] = 32
        longs[7] = 1 if adicionar else 0
        longs[8] = atomos[0] if atomos else 0
        longs[9] = atomos[1] if len(atomos) > 1 else 0
        longs[10] = 1  # source: aplicacao
        lib.XSendEvent(
            display, raiz, False, (1 << 20) | (1 << 19), evento)
        lib.XSync(display, False)

    def _estados_wm_x11(self, lib, display, janela_id):
        """Nomes dos _NET_WM_STATE atuais (para o log)."""
        nomes = []
        try:
            atuais = self._propriedade_lista_x11(
                lib, display, janela_id, "_NET_WM_STATE")
        except Exception:
            return nomes
        for atomo in atuais:
            for nome in (
                    self._ESTADOS_MAXIMIZADO
                    + ("_NET_WM_STATE_FULLSCREEN",
                       "_NET_WM_STATE_HIDDEN",
                       "_NET_WM_STATE_ABOVE")):
                if int(atomo) == int(lib.XInternAtom(
                        display, nome.encode(), False)):
                    nomes.append(nome.replace("_NET_WM_STATE_", ""))
        return nomes

    def _maximizar_overlay_x11(self, lib, display, janela_id,
                               retangulo):
        """Maximizado contido na area da aba, sem escapar.

        Video 02/01: pedir MAXIMIZED ao WM por ClientMessage
        fez o Muffin expandir a janela para a area de
        trabalho inteira (fullscreen solto cobrindo o
        Maxcast, sem abas) e janela maximizada ignora o
        MoveResize de contencao. Entao o estado maximizado
        vai direto na propriedade _NET_WM_STATE da janela --
        e esse estado que o RustDesk le para a escala pegar
        -- sem pedir expansao ao WM, removendo FULLSCREEN, e
        a geometria fica contida no retangulo da aba.
        """
        x, y, largura, altura = self._retangulo_janela_overlay(
            retangulo)
        self._estado_net_wm_x11(
            lib, display, janela_id,
            adicionar=self._ESTADOS_MAXIMIZADO,
            remover=("_NET_WM_STATE_FULLSCREEN",))
        atributos = self._atributos_x11(lib, display, janela_id) or {}
        if (atributos.get("x") != x or atributos.get("y") != y
                or atributos.get("largura") != largura
                or atributos.get("altura") != altura):
            lib.XMoveResizeWindow(
                display, janela_id, x, y, largura, altura)
            lib.XSync(display, False)
            atributos = (
                self._atributos_x11(lib, display, janela_id)
                or atributos)
        self._recortar_listra_x11(
            lib, display, janela_id, largura, int(retangulo[3]))
        estados = self._estados_wm_x11(lib, display, janela_id)
        _log(
            f"overlay maximizado X11: janela {janela_id} pedido "
            f"MAXIMIZED_VERT+HORZ contido em "
            f"{largura}x{altura}+{x}+{y}, obtido estados="
            f"{estados or 'nenhum'} geometria "
            f"{atributos.get('largura')}x{atributos.get('altura')}"
            f"+{atributos.get('x')}+{atributos.get('y')} "
            f"map_state={atributos.get('map_state')}")
        return atributos

    def _desmaximizar_overlay_x11(self, lib, display, janela_id):
        """Tira o maximizado (esconder/liberar sem brigar).

        Janela maximizada o WM nao deixa mover para fora da
        tela nem deslocar: sem tirar, esconder ao trocar de
        app falharia e ela ficaria sobre o outro app. E acao
        normal de WM (como clicar restaurar), diferente de
        desmapear/minimizar, que fechavam a sessao.
        """
        try:
            self._pedir_estado_wm_x11(
                lib, display, janela_id, False,
                self._ESTADOS_MAXIMIZADO
                + ("_NET_WM_STATE_FULLSCREEN",))
        except Exception:
            pass
        self._estado_net_wm_x11(
            lib, display, janela_id,
            remover=self._ESTADOS_MAXIMIZADO
            + ("_NET_WM_STATE_FULLSCREEN",))

    def _decoracoes_overlay_x11(self, lib, display, janela_id,
                                sem_decoracoes=True):
        """Motif hints: sem decoracoes no overlay, normal fora.

        So decoracao: nada de min=max nem hints de tamanho, que
        eram parte do caminho reparent. Se o Muffin ignorar e
        manter a barra, a janela continua gerenciada e pintando
        (funcionando > bonito); a geometria pedida e a do
        cliente, entao o conteudo cai sobre a area mesmo com
        moldura em volta.
        """
        import ctypes

        try:
            atomo = lib.XInternAtom(
                display, b"_MOTIF_WM_HINTS", False)
            if sem_decoracoes:
                hints = (ctypes.c_ulong * 5)(2, 0, 0, 0, 0)
                lib.XChangeProperty(
                    display, janela_id, atomo, atomo, 32, 0,
                    hints, 5)
            else:
                lib.XDeleteProperty(display, janela_id, atomo)
        except Exception:
            pass
        try:
            # Solta qualquer min=max deixado pelo reparent antigo.
            lib.XDeleteProperty(
                display, janela_id,
                lib.XInternAtom(
                    display, b"WM_NORMAL_HINTS", False))
        except Exception:
            pass
        try:
            lib.XSetWindowBorderWidth(display, janela_id, 0)
        except Exception:
            pass

    def _hints_tamanho_overlay_x11(self, lib, display,
                                   janela_id, largura, altura):
        """WM_NORMAL_HINTS min=max=tamanho da aba.

        Escalada da contencao (log 02/01 10:28: janela
        2032x1193 ignorando MoveResize para 1908x868 a cada
        tick). Com min=max o WM nao deixa a janela maior
        que a area. So na contencao: no uso normal a trava
        impediria o encolhimento proporcional do RustDesk.
        Sai ao voltar para dentro, esconder ou liberar.
        """
        import ctypes

        try:
            # XSizeHints: flags, x, y, width, height,
            # min_width, min_height, max_width, max_height,
            # ... (18 longs). PMinSize=1<<4, PMaxSize=1<<5.
            hints = (ctypes.c_long * 18)()
            hints[0] = (1 << 4) | (1 << 5)
            hints[5] = hints[7] = int(largura)
            hints[6] = hints[8] = int(altura)
            lib.XChangeProperty(
                display, janela_id,
                lib.XInternAtom(
                    display, b"WM_NORMAL_HINTS", False),
                lib.XInternAtom(
                    display, b"WM_SIZE_HINTS", False),
                32, 0, hints, 18)
            lib.XFlush(display)
        except Exception:
            pass

    def _posicionar_overlay_x11(self, lib, display, janela_id,
                                retangulo, focar=False,
                                levantar=False,
                                preservar_hints=False):
        # retangulo e a AREA da aba; a janela vai deslocada
        # para cima pela listra branca interna do RustDesk,
        # recortada pela mascara (ver _ALTURA_LISTRA_RUSTDESK).
        x, y, largura, altura = self._retangulo_janela_overlay(
            retangulo)
        atributos = self._atributos_x11(lib, display, janela_id)
        exato = (
            atributos is not None
            and atributos.get("x") == x
            and atributos.get("y") == y
            and atributos.get("largura") == largura
            and atributos.get("altura") == altura
            and atributos.get("map_state") == 2
        )
        if not exato:
            lib.XMoveResizeWindow(
                display, janela_id, x, y, largura, altura)
            # Tick de geometria NAO levanta nem remapeia: raise
            # a cada 250ms (RustDesk encolhe sozinho, geometria
            # quase sempre divergente) brigava com o outro app
            # que o tecnico tentava usar (relato 02/01). Levantar
            # so ao mostrar/encaixar/focar por acao do usuario.
            if levantar or focar:
                lib.XMapWindow(display, janela_id)
                lib.XRaiseWindow(display, janela_id)
            try:
                lib.XSync(display, False)
            except Exception:
                lib.XFlush(display)
            atributos = self._atributos_x11(
                lib, display, janela_id) or {}
            if (not preservar_hints
                    and (atributos.get("largura") != largura
                         or atributos.get("altura") != altura)):
                # Foto real 02/01: janela menor que a area e
                # cortada embaixo. O Flutter/RustDesk impoe
                # hints de tamanho/proporcao e o WM obedece.
                # Solta os hints e pede de novo uma vez. Na
                # contencao nao: os hints min=max sao a
                # propria trava que acabou de ser posta.
                try:
                    lib.XDeleteProperty(
                        display, janela_id,
                        lib.XInternAtom(
                            display, b"WM_NORMAL_HINTS", False))
                    lib.XMoveResizeWindow(
                        display, janela_id, x, y,
                        largura, altura)
                    lib.XSync(display, False)
                    atributos = self._atributos_x11(
                        lib, display, janela_id) or atributos
                except Exception:
                    pass
            self._recortar_listra_x11(
                lib, display, janela_id, largura,
                int(retangulo[3]))
            _log(
                f"overlay X11: pedido {largura}x{altura}+{x}+{y}, "
                f"janela {janela_id} obtido "
                f"{atributos.get('largura')}x"
                f"{atributos.get('altura')}"
                f"+{atributos.get('x')}+{atributos.get('y')} "
                f"map_state={atributos.get('map_state')}")
        else:
            # Ja exata: nao mexer na geometria (raise a cada
            # tick piscava a aba). So reaplica a mascara da
            # listra: foto 02/01, listra branca visivel com a
            # geometria exata -- o Flutter/WM limpa o shape
            # no resize e ninguem reaplicava. Mesmo retangulo,
            # sem mudanca visual quando ja estava aplicada.
            self._recortar_listra_x11(
                lib, display, janela_id, largura,
                int(retangulo[3]))
        if focar:
            self._focar_overlay_x11(lib, display, janela_id)
        return atributos

    def _focar_overlay_x11(self, lib, display, janela_id):
        """Foco como janela normal: ativar no WM + take focus.

        Sem XEmbed e sem marcar focada na mao: quem gerencia e
        o WM, igual ao modo janela que funciona.
        """
        janela_id = int(janela_id)
        try:
            lib.XMapWindow(display, janela_id)
            lib.XRaiseWindow(display, janela_id)
            self._ativar_topo_x11(lib, display, janela_id)
            self._enviar_take_focus_x11(lib, display, janela_id)
            lib.XSetInputFocus(display, janela_id, 0, 0)
            lib.XSync(display, False)
        except Exception:
            pass
        foco = self._foco_atual_x11(lib, display)
        _log(
            f"overlay foco X11: janela {janela_id} "
            + ("com foco" if foco == janela_id
               else f"foco ficou em {foco}"))
        return foco == janela_id

    def _sobrepor_x11(self, janela, area):
        """Posiciona a janela gerenciada sobre a area da aba."""
        janela_id = int(janela.window_id)
        lib, display = self._abrir_display()
        try:
            atributos_iniciais = self._atributos_x11(
                lib, display, janela_id)
            if atributos_iniciais is None:
                raise ErroEncaixe(
                    "A janela da sessão sumiu antes do encaixe.")
            # Proporcao real da tela do cliente, detectada da
            # janela ja conectada (atributos atuais; reserva:
            # tamanho da identificacao). Sem assumir 16:9.
            proporcao = self._proporcao_da_janela(
                atributos_iniciais.get("largura"),
                atributos_iniciais.get("altura")) or (
                self._proporcao_da_janela(
                    getattr(janela, "largura", 0),
                    getattr(janela, "altura", 0)))
            retangulo = self._retangulo_overlay_area(
                area, proporcao)
            preenchimento = self._preenchimento_area(
                retangulo, proporcao)
            _log(
                f"overlay X11: janela {janela_id} tamanho "
                f"inicial {atributos_iniciais.get('largura')}x"
                f"{atributos_iniciais.get('altura')}, proporcao "
                f"remota detectada="
                f"{proporcao if proporcao else 'padrao 16:9'}, "
                f"area {retangulo[2]}x{retangulo[3]} "
                f"proporcao={preenchimento['proporcao_area']:.3f} "
                f"esticamento="
                f"{preenchimento['esticamento'] or 'n/d'} "
                "(preencher ponta a ponta sem margem nem corte; "
                "fork estica via MAXCAST_ASSIST_PREENCHER)")
            self._decoracoes_overlay_x11(
                lib, display, janela_id, sem_decoracoes=True)
            # SEM _NET_WM_STATE_ABOVE e SEM transient-for:
            # relato 02/01, com ABOVE+transient o overlay ficava
            # acima de qualquer app e o tecnico nao conseguia
            # usar o chat com a conexao ativa -- era puxado de
            # volta pro Maxcast. Janela normal: outro app cobre
            # o overlay naturalmente; minimizar/trocar de app e
            # tratado escondendo no tick (mostrar_overlay).
            try:
                lib.XDeleteProperty(
                    display, janela_id,
                    lib.XInternAtom(
                        display, b"WM_TRANSIENT_FOR", False))
            except Exception:
                pass
            # Um app so na barra de tarefas (foto 02/01: dois
            # icones, Maxcast + RustDesk): encaixada, a janela
            # do RustDesk pula taskbar/pager e quem aparece e
            # o Maxcast. Janela separada devolve os icones.
            self._estado_net_wm_x11(
                lib, display, janela_id,
                adicionar=("_NET_WM_STATE_SKIP_TASKBAR",
                           "_NET_WM_STATE_SKIP_PAGER"),
                remover=("_NET_WM_STATE_ABOVE",
                         "_NET_WM_STATE_HIDDEN",
                         "_NET_WM_STATE_FOCUSED"))
            atributos = self._posicionar_overlay_x11(
                lib, display, janela_id, retangulo, focar=True)
            # Maximizado dentro da aba: e nesse estado que a
            # escala do RustDesk pega (diagnostico do Rodrigo,
            # 02/01); em modo janela a tela fica cortada.
            atributos = self._maximizar_overlay_x11(
                lib, display, janela_id, retangulo) or atributos
            if (not atributos
                    or atributos.get("map_state") != 2
                    or atributos.get("largura", 0) <= 0):
                raise ErroEncaixe(
                    "A janela da sessão não ficou visível sobre "
                    "a aba.")
        finally:
            lib.XCloseDisplay(display)
        import time

        self._overlays[janela_id] = {
            "retangulo": retangulo, "visivel": True,
            "maximizado_em": time.monotonic(),
            "proporcao": proporcao}
        _log(
            f"overlay X11 ok: janela {janela_id} gerenciada "
            f"sobre a area {retangulo[2]}x{retangulo[3]}"
            f"+{retangulo[0]}+{retangulo[1]} (sem reparent)")

    def janela_ativa_x11(self):
        """Janela ativa do WM (_NET_ACTIVE_WINDOW) ou None."""
        if self.ambiente() != "x11":
            return None
        try:
            lib, display = self._abrir_display()
            try:
                raiz = int(lib.XDefaultRootWindow(display))
                valores = self._propriedade_lista_x11(
                    lib, display, raiz, "_NET_ACTIVE_WINDOW")
                return int(valores[0]) if valores else None
            finally:
                lib.XCloseDisplay(display)
        except Exception:
            return None

    def mostrar_overlay(self, janela, area, visivel, focar=False):
        """Esconde/mostra o overlay conforme a aba na tela.

        Esconder e MOVER PARA FORA DA TELA, sem mudar estado
        nenhum no WM: relato 02/01, XUnmapWindow fechava a
        sessao e minimizar (XIconifyWindow) TAMBEM continuou
        fechando ao clicar fora/abrir outro app -- janela
        Flutter do fork trata desmapear/minimizar por fora
        como encerramento. Fora da tela ela continua mapeada,
        pintando e viva, igual ao modo janela; ao voltar,
        reposiciona sobre a area. Devolve False se nao esta
        em overlay.
        """
        if janela is None or self.ambiente() != "x11":
            return False
        janela_id = int(janela.window_id)
        registro = self._overlays.get(janela_id)
        if registro is None:
            return False
        if bool(registro.get("visivel")) == bool(visivel):
            if not visivel or area is None:
                return True
            # Tick de 250ms com a aba ja na tela e a mesma
            # geometria: nao chamar X nenhum. Reaplicar
            # raise/map/geometria sem mudanca piscava a aba
            # preta no teste real (02/01). Quem confere se o
            # RustDesk encolheu sozinho e o redimensionar().
            if (not focar and tuple(registro.get("retangulo") or ())
                    == tuple(self._retangulo_overlay_area(
                        area, registro.get("proporcao")))):
                return True
        try:
            lib, display = self._abrir_display()
            try:
                if visivel:
                    retangulo = (
                        self._retangulo_overlay_area(
                            area, registro.get("proporcao"))
                        if area is not None
                        else registro["retangulo"])
                    registro["retangulo"] = retangulo
                    # Voltou para a aba por acao do tecnico:
                    # contencao pode tentar de novo, mesmo
                    # que ja tenha falhado nesta geometria.
                    registro.pop("contencao_falhou", None)
                    registro.pop("contencao_log", None)
                    self._posicionar_overlay_x11(
                        lib, display, janela_id, retangulo,
                        focar=focar, levantar=True)
                    # Voltou para a aba: maximizado de novo,
                    # senao a escala volta a cortar.
                    self._maximizar_overlay_x11(
                        lib, display, janela_id, retangulo)
                else:
                    # NUNCA XUnmapWindow nem XIconifyWindow:
                    # os dois fecharam a sessao no teste real
                    # (02/01). Mover para fora da tela + baixar
                    # nao muda estado no WM: continua mapeada
                    # e viva. Se o WM prender a janela na tela,
                    # o baixar deixa ela atras dos outros apps.
                    _x, y, largura, _a = registro.get(
                        "retangulo", (0, 0, 1100, 700))
                    # Maximizada o WM nao deixa mover para
                    # fora: tira o estado antes (restaurar e
                    # acao normal, nao fecha a sessao).
                    self._desmaximizar_overlay_x11(
                        lib, display, janela_id)
                    # Solta a trava min=max da contencao:
                    # fora da aba ela so atrapalha.
                    registro.pop("hints_contencao", None)
                    try:
                        lib.XDeleteProperty(
                            display, janela_id,
                            lib.XInternAtom(
                                display, b"WM_NORMAL_HINTS",
                                False))
                    except Exception:
                        pass
                    lib.XMoveWindow(
                        display, janela_id,
                        -int(largura) - 200, int(y))
                    try:
                        lib.XLowerWindow(display, janela_id)
                    except Exception:
                        pass
                    lib.XFlush(display)
                    _log(
                        f"overlay X11: janela {janela_id} "
                        "movida para fora da tela (outra "
                        "aba/app; sessao continua viva, sem "
                        "minimizar nem desmapear)")
            finally:
                lib.XCloseDisplay(display)
        except Exception:
            return False
        registro["visivel"] = bool(visivel)
        return True

    def _liberar_overlay_x11(self, janela):
        """Volta a janela normal deslocada, com decoracoes."""
        janela_id = int(janela.window_id)
        registro = self._overlays.pop(janela_id, {})
        x, y, largura, altura = registro.get(
            "retangulo", (80, 80, 1100, 700))
        lib, display = self._abrir_display()
        try:
            # Janela separada volta normal: sem maximizado
            # preso, senao nao desloca nem redimensiona.
            self._desmaximizar_overlay_x11(
                lib, display, janela_id)
            self._estado_net_wm_x11(
                lib, display, janela_id,
                remover=("_NET_WM_STATE_ABOVE",
                         "_NET_WM_STATE_HIDDEN",
                         "_NET_WM_STATE_SKIP_TASKBAR",
                         "_NET_WM_STATE_SKIP_PAGER"))
            self._decoracoes_overlay_x11(
                lib, display, janela_id, sem_decoracoes=False)
            # Janela separada volta inteira, com a barra dela.
            self._recortar_listra_x11(
                lib, display, janela_id, 0, 0, aplicar=False)
            try:
                lib.XDeleteProperty(
                    display, janela_id,
                    lib.XInternAtom(
                        display, b"WM_TRANSIENT_FOR", False))
            except Exception:
                pass
            lib.XMoveResizeWindow(
                display, janela_id,
                max(int(x) + 40, 0), max(int(y) + 40, 0),
                min(int(largura), 1200), min(int(altura), 800))
            lib.XMapWindow(display, janela_id)
            lib.XRaiseWindow(display, janela_id)
            lib.XFlush(display)
            self._focar_overlay_x11(lib, display, janela_id)
            _log(
                f"overlay X11: janela {janela_id} liberada "
                "para janela normal deslocada")
        finally:
            lib.XCloseDisplay(display)

    def _liberar_x11(self, janela):
        lib, display = self._abrir_display()
        try:
            raiz = lib.XDefaultRootWindow(display)
            # Solta os hints min=max=area do encaixe, senao a
            # janela separada fica presa no tamanho da aba.
            self._sem_decoracoes_x11(
                lib, display, int(janela.window_id))
            lib.XReparentWindow(
                display, int(janela.window_id), raiz, 0, 0
            )
            lib.XMapWindow(display, int(janela.window_id))
            lib.XFlush(display)
        finally:
            lib.XCloseDisplay(display)

    def _fechar_x11(self, janela):
        import ctypes

        lib, display = self._abrir_display()
        try:
            lib.XInternAtom.restype = ctypes.c_ulong
            protocolos = lib.XInternAtom(
                display, b"WM_PROTOCOLS", False
            )
            apagar = lib.XInternAtom(
                display, b"WM_DELETE_WINDOW", False
            )
            evento = ctypes.create_string_buffer(192)
            # XClientMessageEvent: type, window, message_type,
            # format, data.l[0..1] (offsets x86_64/aarch64 usuais).
            ctypes.cast(evento, ctypes.POINTER(ctypes.c_int))[0] = 33
            ctypes.cast(
                ctypes.byref(evento, 32), ctypes.POINTER(ctypes.c_ulong)
            )[0] = int(janela.window_id)
            ctypes.cast(
                ctypes.byref(evento, 40), ctypes.POINTER(ctypes.c_ulong)
            )[0] = protocolos
            ctypes.cast(
                ctypes.byref(evento, 48), ctypes.POINTER(ctypes.c_int)
            )[0] = 32
            ctypes.cast(
                ctypes.byref(evento, 56), ctypes.POINTER(ctypes.c_ulong)
            )[0] = apagar
            ctypes.cast(
                ctypes.byref(evento, 64), ctypes.POINTER(ctypes.c_ulong)
            )[0] = 0
            enviado = lib.XSendEvent(
                display, int(janela.window_id), False, 0, evento
            )
            lib.XFlush(display)
            return bool(enviado)
        finally:
            lib.XCloseDisplay(display)

    # -- Windows -----------------------------------------------------
    def _user32(self):
        if self._user32_injetado is not None:
            return self._user32_injetado
        import ctypes

        return ctypes.windll.user32

    @staticmethod
    def _retangulo_windows(user32, hwnd):
        import ctypes
        from ctypes import wintypes

        class Retangulo(ctypes.Structure):
            _fields_ = [
                ("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG),
            ]

        retangulo = Retangulo()
        if not user32.GetWindowRect(hwnd, ctypes.byref(retangulo)):
            return None
        return (
            int(retangulo.left), int(retangulo.top),
            int(retangulo.right), int(retangulo.bottom),
        )

    def _janelas_windows(self):
        """Janelas top-level visíveis (EnumWindows).

        Cada janela traz título, classe (GetClassName), pid do
        dono (GetWindowThreadProcessId), nome do processo e
        retângulo — é com isso que a avaliação decide se é a
        janela da sessão do RustDesk, sem capturar janela de
        outro aplicativo.
        """
        import ctypes
        from ctypes import wintypes

        user32 = self._user32()
        janelas = []
        tipo_callback = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
        )

        def visitar(hwnd, _extra):
            if not user32.IsWindowVisible(hwnd):
                return True
            tamanho = user32.GetWindowTextLengthW(hwnd)
            titulo = ""
            if tamanho:
                buffer = ctypes.create_unicode_buffer(tamanho + 1)
                user32.GetWindowTextW(hwnd, buffer, tamanho + 1)
                titulo = buffer.value.strip()
            classe = ""
            buffer_classe = ctypes.create_unicode_buffer(256)
            if user32.GetClassNameW(hwnd, buffer_classe, 256):
                classe = buffer_classe.value.strip()
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            retangulo = self._retangulo_windows(user32, hwnd)
            esquerda, topo, direita, baixo = retangulo or (0, 0, 0, 0)
            pai = user32.GetParent(hwnd)
            janelas.append(JanelaRemota(
                window_id=int(hwnd),
                pid=int(pid.value) or None,
                titulo=titulo,
                processo=self._processo_windows(int(pid.value)),
                classe=classe,
                largura=max(direita - esquerda, 0),
                altura=max(baixo - topo, 0),
                x=esquerda, y=topo,
                map_state=2,
                pai_id=int(pai) or None,
            ))
            return True

        user32.EnumWindows(tipo_callback(visitar), 0)
        return janelas

    @staticmethod
    def _processo_windows(pid):
        if not pid:
            return ""
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid
        )
        if not handle:
            return ""
        try:
            tamanho = wintypes.DWORD(1024)
            buffer = ctypes.create_unicode_buffer(tamanho.value)
            if kernel32.QueryFullProcessImageNameW(
                handle, 0, buffer, ctypes.byref(tamanho)
            ):
                return os.path.basename(buffer.value)
            return ""
        finally:
            kernel32.CloseHandle(handle)

    # Constantes Win32 usadas no encaixe/liberação.
    _GWL_STYLE = -16
    _GWL_EXSTYLE = -20
    _WS_CHILD = 0x40000000
    _WS_POPUP = 0x80000000
    _WS_CAPTION = 0x00C00000
    _WS_THICKFRAME = 0x00040000
    _WS_MINIMIZEBOX = 0x00020000
    _WS_MAXIMIZEBOX = 0x00010000
    _WS_SYSMENU = 0x00080000
    _WS_EX_APPWINDOW = 0x00040000
    _SWP_NOZORDER = 0x0004
    _SWP_NOACTIVATE = 0x0010
    _SWP_FRAMECHANGED = 0x0020
    _SW_SHOW = 5

    def _estilo_windows(self, user32, hwnd, indice):
        # SetWindowLongPtr/GetWindowLongPtr são os nomes certos
        # em 64 bits; em 32 bits o ctypes expõe só os sem Ptr.
        obter = getattr(
            user32, "GetWindowLongPtrW",
            getattr(user32, "GetWindowLongW", None),
        )
        return int(obter(hwnd, indice))

    def _definir_estilo_windows(self, user32, hwnd, indice, valor):
        definir = getattr(
            user32, "SetWindowLongPtrW",
            getattr(user32, "SetWindowLongW", None),
        )
        definir(hwnd, indice, valor)

    def _tamanho_area_windows(self, user32, area):
        """Tamanho físico da área, considerando o DPI.

        O Qt trabalha em pixels lógicos; SetWindowPos espera
        pixels físicos da janela filha. Com escala (125%, 150%)
        sem essa conversão a tela remota fica menor/maior que a
        aba. ``devicePixelRatio`` do widget já reflete o DPI do
        monitor onde a janela do Maxcast está.
        """
        razao = 1.0
        try:
            razao = float(area.devicePixelRatio())
        except Exception:
            razao = 1.0
        if not razao or razao <= 0:
            razao = 1.0
        return (
            max(int(round(area.width() * razao)), 1),
            max(int(round(area.height() * razao)), 1),
        )

    def _encaixar_windows(self, janela, area):
        """Encaixa a janela do RustDesk na área da aba.

        Preserva estilo/estilo estendido/pai/retângulo originais
        para ``_liberar_windows`` devolver a janela como era.
        Só dá o encaixe como feito depois de conferir que o pai
        virou a área; se qualquer passo falhar, restaura o que
        mexeu e levanta ErroEncaixe — quem chama mantém a sessão
        na janela separada (fallback explícito), sem simular
        integração.
        """
        user32 = self._user32()
        hwnd = int(janela.window_id)
        pai = int(area.winId())
        if not user32.IsWindow(hwnd):
            raise ErroEncaixe(
                "A janela da sessão não existe mais; a conexão "
                "segue em janela separada."
            )
        # Nunca encaixar janela do próprio Maxcast.
        pid = self._pid_windows(user32, hwnd)
        if pid and pid == os.getpid():
            raise ErroEncaixe(
                "Essa janela é do próprio Maxcast Assist."
            )

        estado = {
            "estilo": self._estilo_windows(
                user32, hwnd, self._GWL_STYLE),
            "estilo_ex": self._estilo_windows(
                user32, hwnd, self._GWL_EXSTYLE),
            "pai": int(user32.GetParent(hwnd) or 0) or None,
            "retangulo": self._retangulo_windows(user32, hwnd),
        }
        largura, altura = self._tamanho_area_windows(user32, area)
        try:
            estilo = (
                (estado["estilo"] | self._WS_CHILD)
                & ~self._WS_POPUP & ~self._WS_CAPTION
                & ~self._WS_THICKFRAME & ~self._WS_MINIMIZEBOX
                & ~self._WS_MAXIMIZEBOX & ~self._WS_SYSMENU
            )
            self._definir_estilo_windows(
                user32, hwnd, self._GWL_STYLE, estilo)
            estilo_ex = estado["estilo_ex"] & ~self._WS_EX_APPWINDOW
            self._definir_estilo_windows(
                user32, hwnd, self._GWL_EXSTYLE, estilo_ex)
            if not user32.SetParent(hwnd, pai):
                raise ErroEncaixe(
                    "O Windows não deixou encaixar a janela da "
                    "sessão aqui dentro; ela segue separada."
                )
            if int(user32.GetParent(hwnd) or 0) != pai:
                raise ErroEncaixe(
                    "A janela da sessão não entrou na aba; ela "
                    "segue separada."
                )
            user32.SetWindowPos(
                hwnd, 0, 0, 0, largura, altura,
                self._SWP_NOZORDER | self._SWP_NOACTIVATE
                | self._SWP_FRAMECHANGED,
            )
            user32.ShowWindow(hwnd, self._SW_SHOW)
        except Exception:
            # Desfaz o que mexeu: a sessão continua utilizável na
            # janela separada, do jeito que estava.
            self._estado_original_windows[hwnd] = estado
            self._liberar_windows(janela)
            raise
        self._estado_original_windows[hwnd] = estado
        _log(
            f"encaixe Windows ok: janela {hwnd} dentro da área "
            f"{pai} ({largura}x{altura})"
        )

    @staticmethod
    def _pid_windows(user32, hwnd):
        import ctypes
        from ctypes import wintypes

        pid = wintypes.DWORD()
        try:
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        except Exception:
            return None
        return int(pid.value) or None

    def _redimensionar_windows(self, janela, area):
        user32 = self._user32()
        hwnd = int(janela.window_id)
        largura, altura = self._tamanho_area_windows(user32, area)
        user32.SetWindowPos(
            hwnd, 0, 0, 0, largura, altura,
            self._SWP_NOZORDER | self._SWP_NOACTIVATE,
        )

    def _liberar_windows(self, janela):
        """Devolve a janela para a área de trabalho.

        Restaura pai, estilo, estilo estendido e retângulo
        originais guardados no encaixe. Sem estado guardado
        (ex.: janela nunca encaixada por aqui), só tira o
        WS_CHILD e desanexa, sem inventar estilo novo.
        """
        if janela is None:
            return
        user32 = self._user32()
        hwnd = int(janela.window_id)
        estado = self._estado_original_windows.pop(hwnd, None)
        if not user32.IsWindow(hwnd):
            return
        pai_original = estado["pai"] if estado else None
        user32.SetParent(hwnd, pai_original or 0)
        if estado:
            self._definir_estilo_windows(
                user32, hwnd, self._GWL_STYLE, estado["estilo"])
            self._definir_estilo_windows(
                user32, hwnd, self._GWL_EXSTYLE,
                estado["estilo_ex"])
            retangulo = estado.get("retangulo")
            if retangulo:
                esquerda, topo, direita, baixo = retangulo
                user32.SetWindowPos(
                    hwnd, 0, esquerda, topo,
                    max(direita - esquerda, 1),
                    max(baixo - topo, 1),
                    self._SWP_NOZORDER | self._SWP_NOACTIVATE
                    | self._SWP_FRAMECHANGED,
                )
        else:
            estilo = self._estilo_windows(
                user32, hwnd, self._GWL_STYLE)
            self._definir_estilo_windows(
                user32, hwnd, self._GWL_STYLE,
                estilo & ~self._WS_CHILD)
        user32.ShowWindow(hwnd, self._SW_SHOW)
