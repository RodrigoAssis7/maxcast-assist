"""Localização e encaixe da janela remota do RustDesk.

Rota atual (A): o RustDesk continua abrindo a janela dele e o
Maxcast Assist tenta encaixar essa janela dentro da aba da sessão
(X11 no Linux, janela filha no Windows). Se qualquer passo falhar,
quem chama deve manter a conexão na janela separada — o encaixe
nunca pode quebrar nem roubar a janela errada.

Rota definitiva (B), preparada pelo protocolo IPC: o RustDesk
modificado roda um processo por sessão, desenha direto na área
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

    def __init__(self, env=None, sistema=None):
        self._env = env
        self._sistema = sistema
        self._erro_handler = None
        self._vigias_clique = set()
        self._vigias_parar = set()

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
        if ambiente == "x11":
            # Encaixe direto via XReparentWindow para dentro da
            # área da sessão. O caminho anterior
            # (QWindow.fromWinId + createWindowContainer) não
            # encaixou a janela real do RustDesk nos testes do
            # Rodrigo e, pior, o código marcava "encaixada" sem
            # conferir se a janela tinha realmente mudado de pai.
            # Aqui o encaixe só é dado como feito depois de
            # verificar no X11 que o pai da janela é a área.
            area_id = int(area.winId())
            largura = max(int(area.width()), 320)
            altura = max(int(area.height()), 240)
            lib, display = self._abrir_display()
            try:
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
            self._vigiar_cliques_x11(int(janela.window_id))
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
            self._vigias_parar.add(int(janela.window_id))
        try:
            if self.ambiente() == "x11":
                self._liberar_x11(janela)
            elif self.ambiente() == "windows":
                self._liberar_windows(janela)
        except Exception:
            pass

    def redimensionar(self, janela, area):
        if janela is None:
            return
        try:
            if self.ambiente() == "x11":
                lib, display = self._abrir_display()
                try:
                    self._ajustar_geometria_x11(
                        lib, display, int(janela.window_id),
                        max(int(area.width()), 1),
                        max(int(area.height()), 1),
                    )
                finally:
                    lib.XCloseDisplay(display)
            elif self.ambiente() == "windows":
                import ctypes

                ctypes.windll.user32.MoveWindow(
                    int(janela.window_id), 0, 0,
                    max(area.width(), 1),
                    max(area.height(), 1), True,
                )
        except Exception:
            pass

    def focar(self, janela):
        if janela is None:
            return False
        try:
            if self.ambiente() == "x11":
                self._focar_x11(janela)
                return True
            if self.ambiente() == "windows":
                import ctypes

                user32 = ctypes.windll.user32
                user32.SetForegroundWindow(int(janela.window_id))
                user32.SetFocus(int(janela.window_id))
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
                import ctypes

                user32 = ctypes.windll.user32
                user32.ShowWindow(int(janela.window_id), 9)  # restore
                user32.SetForegroundWindow(int(janela.window_id))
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
                import ctypes

                WM_CLOSE = 0x0010
                return bool(ctypes.windll.user32.PostMessageW(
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
                import ctypes

                return bool(ctypes.windll.user32.IsWindow(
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
        lib.XMoveResizeWindow.argtypes = [
            void_p, ulong, ctypes.c_int, ctypes.c_int,
            ctypes.c_uint, ctypes.c_uint,
        ]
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
        lib.XGrabButton.argtypes = [
            void_p, ctypes.c_uint, ctypes.c_uint, ulong,
            ctypes.c_int, ctypes.c_uint, ctypes.c_int,
            ctypes.c_int, ulong, ulong,
        ]
        lib.XAllowEvents.argtypes = [void_p, ctypes.c_int, ulong]
        lib.XTranslateCoordinates.argtypes = [
            void_p, ulong, ulong, ctypes.c_int, ctypes.c_int,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ulong),
        ]
        # Erros X (ex.: janela que sumiu) não podem derrubar o app.
        if self._erro_handler is None:
            tipo = ctypes.CFUNCTYPE(
                ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p
            )
            self._erro_handler = tipo(lambda _d, _e: 0)
            lib.XSetErrorHandler.argtypes = [tipo]
            lib.XSetErrorHandler(self._erro_handler)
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

        try:
            lib.XInternAtom.restype = ctypes.c_ulong
        except AttributeError:
            pass  # lib de teste (método Python, sem restype)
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

    def _focar_x11(self, janela, mapear=False):
        lib, display = self._abrir_display()
        try:
            self._ativar_janela_x11(
                lib, display, int(janela.window_id),
                mapear=mapear,
            )
        finally:
            lib.XCloseDisplay(display)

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
        try:
            if mapear:
                lib.XMapWindow(display, janela_id)
        except Exception:
            pass
        try:
            lib.XRaiseWindow(display, janela_id)
        except Exception:
            pass
        self._limpar_estado_oculto_x11(lib, display, janela_id)
        try:
            # RevertToParent = 2, CurrentTime = 0.
            lib.XSetInputFocus(display, janela_id, 2, 0)
        except Exception:
            pass
        try:
            self._enviar_take_focus_x11(lib, display, janela_id)
        except Exception:
            pass
        try:
            self._enviar_xembed_x11(
                lib, display, janela_id, area_id
            )
        except Exception:
            pass
        try:
            lib.XFlush(display)
        except Exception:
            pass
        # Confere o foco real: se outra janela ficou com ele,
        # o log mostra (diagnóstico do clique/teclado morto).
        try:
            import ctypes

            foco = ctypes.c_ulong()
            reversao = ctypes.c_int()
            lib.XGetInputFocus(
                display, ctypes.byref(foco),
                ctypes.byref(reversao),
            )
            if int(foco.value) != janela_id:
                _log(
                    f"foco X11: janela {janela_id} pediu foco, "
                    f"mas o foco ficou em {int(foco.value)}"
                )
        except Exception:
            pass

    def _limpar_estado_oculto_x11(self, lib, display, janela_id):
        """Estado de janela ativa: sem hidden, com focused.

        Diagnóstico 25/12 (terceiro estado): reparent sem
        desmapear após o connected conectava, mas a imagem
        congelava e o mouse não acompanhava. Fora do
        gerenciador, ninguém marca a filha como focada: o
        _NET_WM_STATE dela fica sem _NET_WM_STATE_FOCUSED (e
        pode manter _NET_WM_STATE_HIDDEN do reparent), e o
        GTK/Flutter trata a janela como inativa/oculta —
        frame clock parado, pintura congelada. Quem faz esse
        papel num encaixe de verdade é o embedder, então aqui:
        remove HIDDEN e garante FOCUSED, preservando os
        demais estados.
        """
        import ctypes

        try:
            oculto = int(lib.XInternAtom(
                display, b"_NET_WM_STATE_HIDDEN", False
            ))
            focado = int(lib.XInternAtom(
                display, b"_NET_WM_STATE_FOCUSED", False
            ))
            estados = [
                int(estado)
                for estado in self._propriedade_lista_x11(
                    lib, display, janela_id, "_NET_WM_STATE"
                )
                if int(estado) not in (oculto, focado)
            ]
            estados.append(focado)
            atomo_estado = lib.XInternAtom(
                display, b"_NET_WM_STATE", False
            )
            valores = (ctypes.c_ulong * len(estados))(*estados)
            lib.XChangeProperty(
                display, janela_id, atomo_estado, 4, 32, 0,
                valores, len(estados),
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

    def _nome_atomo_x11(self, lib, display, atomo):
        import ctypes

        try:
            ponteiro = lib.XGetAtomName(display, int(atomo))
            if not ponteiro:
                return str(int(atomo))
            nome = ctypes.cast(
                ponteiro, ctypes.c_char_p
            ).value
            lib.XFree(ponteiro)
            return nome.decode("utf-8", "replace") if nome \
                else str(int(atomo))
        except Exception:
            return str(atomo)

    def _log_estado_janela_x11(self, lib, display, janela_id,
                               rotulo):
        """Estado completo da filha no log (diagnóstico real).

        Geometria, map_state, pai, foco X e _NET_WM_STATE:
        é o que separa "janela menor que a área" de "janela
        exata mas inativa/congelada" sem adivinhar pela foto.
        """
        try:
            atributos = self._atributos_x11(
                lib, display, janela_id
            ) or {}
            estados = [
                self._nome_atomo_x11(lib, display, estado)
                for estado in self._propriedade_lista_x11(
                    lib, display, janela_id, "_NET_WM_STATE"
                )
            ]
            foco = None
            try:
                import ctypes

                foco_atual = ctypes.c_ulong()
                reversao = ctypes.c_int()
                lib.XGetInputFocus(
                    display, ctypes.byref(foco_atual),
                    ctypes.byref(reversao),
                )
                foco = int(foco_atual.value)
            except Exception:
                pass
            _log(
                f"estado janela {janela_id} ({rotulo}): "
                f"geometria {atributos.get('largura')}x"
                f"{atributos.get('altura')}"
                f"+{atributos.get('x')}+{atributos.get('y')} "
                f"map_state={atributos.get('map_state')} "
                f"override={atributos.get('override_redirect')} "
                f"pai={self._pai_x11(lib, display, janela_id)} "
                f"foco_x={foco} "
                f"_NET_WM_STATE={estados}"
            )
        except Exception:
            pass

    def _enviar_configure_x11(self, lib, display, janela_id,
                              largura, altura):
        """ConfigureNotify sintético com o tamanho novo.

        O XMoveResizeWindow já gera ConfigureNotify, mas numa
        janela reparentada para fora do gerenciador o
        GTK/Flutter pode descartar o evento (posição relativa
        ao novo pai, sem moldura) e manter o viewport GL
        antigo (912x713) dentro da janela redimensionada —
        fantasma deslocado e conteúdo menor que a área. O
        evento sintético, como um gerenciador mandaria, traz
        coordenadas absolutas e o tamanho exato da área.
        """
        import ctypes

        x_abs, y_abs = 0, 0
        try:
            raiz = int(lib.XDefaultRootWindow(display))
            destino_x = ctypes.c_int()
            destino_y = ctypes.c_int()
            filho = ctypes.c_ulong()
            if lib.XTranslateCoordinates(
                display, int(janela_id), raiz, 0, 0,
                ctypes.byref(destino_x),
                ctypes.byref(destino_y),
                ctypes.byref(filho),
            ):
                x_abs = int(destino_x.value)
                y_abs = int(destino_y.value)
        except Exception:
            pass
        evento = ctypes.create_string_buffer(192)
        inteiros = ctypes.cast(
            evento, ctypes.POINTER(ctypes.c_int)
        )
        longs = ctypes.cast(
            evento, ctypes.POINTER(ctypes.c_ulong)
        )
        # XConfigureEvent: type, serial, send_event, display,
        # event (32), window (40), x/y/width/height/
        # border_width (48..67), above (72), override (80).
        inteiros[0] = 22  # ConfigureNotify
        longs[4] = int(janela_id)   # event
        longs[5] = int(janela_id)   # window
        inteiros[12] = x_abs        # x
        inteiros[13] = y_abs        # y
        inteiros[14] = int(largura)  # width
        inteiros[15] = int(altura)   # height
        inteiros[16] = 0            # border_width
        longs[9] = 0                # above
        inteiros[20] = 0            # override_redirect
        lib.XSendEvent(
            display, int(janela_id), False, 1 << 17, evento
        )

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
            longs[9] = 0                # data.l[2] detalhe
            longs[10] = int(area_id or 0)  # data.l[3] embedder
            longs[11] = 0               # data.l[4] versão
            lib.XSendEvent(
                display, int(janela_id), False, 0, evento
            )

    def _vigiar_cliques_x11(self, janela_id):
        """Devolve o foco à filha a cada clique nela.

        Clique na janela filha não passa pelo Qt (é janela de
        outro programa), então o Maxcast não fica sabendo para
        focar — e o gerenciador só foca a janela principal do
        Maxcast. ButtonPressMask é exclusivo no X11 (o
        RustDesk já selecionou na janela dele; selecionar de
        novo dá BadAccess), então, como um GtkSocket, usamos
        um grab passivo de botão na filha: o clique chega
        aqui, damos foco real e devolvemos o clique para ela
        com ReplayPointer, como se o grab não existisse.
        Sem isso, digitar a senha dentro da aba não funciona.
        """
        janela_id = int(janela_id)
        if janela_id in self._vigias_clique:
            return
        self._vigias_clique.add(janela_id)
        self._vigias_parar.discard(janela_id)

        def vigiar():
            import ctypes

            try:
                lib, display = self._abrir_display()
            except Exception:
                self._vigias_clique.discard(janela_id)
                return
            try:
                # StructureNotifyMask (só para saber se a
                # janela morreu) + grab passivo de qualquer
                # botão/modificador, síncrono para dar tempo
                # de focar antes de devolver o clique.
                lib.XSelectInput(display, janela_id, 1 << 17)
                lib.XGrabButton(
                    display, 0, 1 << 15, janela_id, False,
                    1 << 2, 0, 1, 0, 0,
                )
                lib.XFlush(display)
                evento = ctypes.create_string_buffer(192)
                while janela_id not in self._vigias_parar:
                    lib.XNextEvent(display, evento)
                    tipo = ctypes.cast(
                        evento, ctypes.POINTER(ctypes.c_int)
                    )[0]
                    if tipo == 17:  # DestroyNotify
                        break
                    if tipo == 4:  # ButtonPress
                        try:
                            if janela_id not in self._vigias_parar:
                                self._ativar_janela_x11(
                                    lib, display, janela_id
                                )
                        except Exception:
                            pass
                        finally:
                            # Devolve o clique para a janela
                            # filha (ReplayPointer = 2): o
                            # OK/Cancelar precisa receber.
                            try:
                                lib.XAllowEvents(display, 2, 0)
                                lib.XFlush(display)
                            except Exception:
                                pass
            except Exception:
                pass
            finally:
                self._vigias_clique.discard(janela_id)
                try:
                    lib.XCloseDisplay(display)
                except Exception:
                    pass

        threading.Thread(
            target=vigiar, daemon=True,
            name=f"maxcast-vigia-clique-{janela_id}",
        ).start()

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


    def _sem_decoracoes_x11(self, lib, display, janela_id):
        """Tira decorações e limites de tamanho da janela filha.

        _MOTIF_WM_HINTS com decorations=0 esconde barra de título
        e botões do gerenciador. Apagar WM_NORMAL_HINTS remove
        min/max/aspecto que o RustDesk/Flutter possa ter fixado —
        sem isso o XMoveResizeWindow é ignorado e a janela fica
        menor que a área, com margens e fantasma (foto real).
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
            lib.XDeleteProperty(
                display, janela_id,
                lib.XInternAtom(
                    display, b"WM_NORMAL_HINTS", False
                ),
            )
        except Exception:
            pass

    def _ajustar_geometria_x11(self, lib, display, janela_id,
                               largura, altura):
        """Força a janela filha a ocupar exatamente a área.

        Move/redimensiona para 0,0,largura,altura, mapeia, sobe
        e confere a geometria real; se divergir, tenta de novo.
        Devolve (largura_real, altura_real).

        Sem XClearArea/expose forçado: na pintura GL do
        Flutter isso gerava dano de tela cheia a cada ajuste
        e contribuía para fantasma e imagem congelada
        (relatos reais 25/12). Quem avisa o novo tamanho é o
        ConfigureNotify sintético.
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
        self._sem_decoracoes_x11(lib, display, janela_id)
        real = (0, 0)
        for _tentativa in range(3):
            lib.XMoveResizeWindow(
                display, janela_id, 0, 0, largura, altura
            )
            lib.XMapWindow(display, janela_id)
            lib.XRaiseWindow(display, janela_id)
            try:
                self._enviar_configure_x11(
                    lib, display, janela_id, largura, altura
                )
            except Exception:
                pass
            try:
                lib.XSync(display, False)
            except Exception:
                lib.XFlush(display)
            real = self._tamanho_x11(lib, display, janela_id)
            if real == (largura, altura):
                break
        if real != (largura, altura):
            _log(
                f"geometria X11 divergente: área "
                f"{largura}x{altura}, janela {janela_id} "
                f"ficou {real[0]}x{real[1]}"
            )
        return real

    def _reparent_x11(self, lib, display, janela_id, pai_id,
                      largura, altura):
        """Reparenta a janela para dentro da área e verifica.

        Tira as decorações via _MOTIF_WM_HINTS e reparenta
        direto, sem desmapear (desmapear marcava a janela como
        oculta/inativa para o GTK/Flutter), redimensiona para a
        área e mapeia/levanta. Só devolve True se o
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
        # Sem decorações e sem limites de tamanho. Reparent
        # DIRETO, sem desmapear antes: o XUnmapWindow fazia o
        # gerenciador marcar a janela como withdrawn/hidden e
        # o GTK/Flutter se considerar oculto/inativo — clique
        # morto, imagem congelada e, encaixando cedo, conexão
        # presa em "Conectando..." (relatos reais 25/12). A
        # janela entra mapeada e ativa na área.
        self._sem_decoracoes_x11(lib, display, janela_id)
        lib.XReparentWindow(display, janela_id, pai_id, 0, 0)
        lib.XFlush(display)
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
            self._log_estado_janela_x11(
                lib, display, janela_id, "logo após encaixar"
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

    def _liberar_x11(self, janela):
        lib, display = self._abrir_display()
        try:
            lib.XDefaultRootWindow.restype = __import__("ctypes").c_ulong
            raiz = lib.XDefaultRootWindow(display)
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
    def _janelas_windows(self):
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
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
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

            class Retangulo(ctypes.Structure):
                _fields_ = [
                    ("left", wintypes.LONG),
                    ("top", wintypes.LONG),
                    ("right", wintypes.LONG),
                    ("bottom", wintypes.LONG),
                ]

            retangulo = Retangulo()
            user32.GetWindowRect(hwnd, ctypes.byref(retangulo))
            janelas.append(JanelaRemota(
                window_id=int(hwnd),
                pid=int(pid.value) or None,
                titulo=titulo,
                processo=self._processo_windows(int(pid.value)),
                largura=max(retangulo.right - retangulo.left, 0),
                altura=max(retangulo.bottom - retangulo.top, 0),
                x=int(retangulo.left), y=int(retangulo.top),
                map_state=2,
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

    def _encaixar_windows(self, janela, area):
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = int(janela.window_id)
        pai = int(area.winId())
        GWL_STYLE = -16
        WS_CHILD = 0x40000000
        WS_CAPTION = 0x00C00000
        WS_THICKFRAME = 0x00040000
        WS_MINIMIZEBOX = 0x00020000
        WS_MAXIMIZEBOX = 0x00010000
        WS_SYSMENU = 0x00080000
        estilo = user32.GetWindowLongW(hwnd, GWL_STYLE)
        estilo = (
            (estilo | WS_CHILD)
            & ~WS_CAPTION & ~WS_THICKFRAME
            & ~WS_MINIMIZEBOX & ~WS_MAXIMIZEBOX & ~WS_SYSMENU
        )
        user32.SetWindowLongW(hwnd, GWL_STYLE, estilo)
        if not user32.SetParent(hwnd, pai):
            raise ErroEncaixe(
                "Não foi possível encaixar a janela da sessão."
            )
        user32.MoveWindow(
            hwnd, 0, 0, max(area.width(), 1),
            max(area.height(), 1), True,
        )
        user32.ShowWindow(hwnd, 5)  # SW_SHOW

    def _liberar_windows(self, janela):
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = int(janela.window_id)
        GWL_STYLE = -16
        WS_CHILD = 0x40000000
        WS_OVERLAPPEDWINDOW = 0x00CF0000
        user32.SetParent(hwnd, None)
        estilo = user32.GetWindowLongW(hwnd, GWL_STYLE)
        user32.SetWindowLongW(
            hwnd, GWL_STYLE,
            (estilo & ~WS_CHILD) | WS_OVERLAPPEDWINDOW,
        )
        user32.ShowWindow(hwnd, 5)
