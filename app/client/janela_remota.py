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


def avaliar_janelas_sessao(janelas, peer_id="", excluir_ids=(),
                           ids_antes=(), processo_esperado="",
                           ids_conhecidas=(),
                           snapshot_realizado=False):
    """Avalia as janelas do RustDesk e explica cada descarte.

    Devolve ``(candidatas, avaliacoes)``: candidatas da mais
    provável para a menos e, para cada janela do RustDesk vista,
    ``(janela, eh_candidata, motivo)`` — é o que vai para o log
    de diagnóstico de cada varredura.

    ``snapshot_realizado`` distingue "fotografei antes do clique
    e não havia janela nenhuma" (snapshot vazio, caso real do
    Rodrigo: o RustDesk só abriu depois do clique) de "não sei o
    que havia antes". Sem isso, snapshot vazio fazia nenhuma
    janela genérica ser considerada nova e a sessão nunca era
    candidata. ``ids_conhecidas`` são as janelas já vistas nas
    varreduras anteriores desta sessão (a principal provável):
    candidata genérica é a que aparece DEPOIS delas.
    """
    excluir = {int(i) for i in excluir_ids if i}
    conhecidas = {int(i) for i in ids_antes if i} | {
        int(i) for i in ids_conhecidas if i
    }
    snapshot = bool(snapshot_realizado or ids_antes)
    codigo = re.sub(r"\D", "", str(peer_id or ""))
    pontuadas = []
    avaliacoes = []
    for janela in janelas:
        if not eh_janela_rustdesk(janela, processo_esperado):
            continue
        digitos_titulo = re.sub(r"\D", "", janela.titulo or "")
        tem_codigo = bool(codigo) and codigo in digitos_titulo
        nova = snapshot and janela.window_id not in conhecidas
        tipo = _normalizar(getattr(janela, "tipo", ""))
        if janela.window_id in excluir:
            avaliacoes.append((
                janela, False, "já é a janela de outra sessão",
            ))
            continue
        # Diálogos/utilitários do RustDesk (autenticação, avisos)
        # nunca são a tela da sessão.
        if any(
            marca in tipo
            for marca in ("dialog", "utility", "splash", "dock")
        ):
            avaliacoes.append((
                janela, False,
                f"diálogo/utilitário (tipo {janela.tipo!r})",
            ))
            continue
        # Título genérico ("rustdesk" seco ou vazio) é o caso real
        # da janela de sessão E da janela principal: mesmo título,
        # mesma classe, mesmo pid. O que distingue é a ordem: a
        # principal já existia no snapshot ou foi a primeira
        # vista nas varreduras; a da sessão aparece depois,
        # normalmente após a autorização do cliente.
        if titulo_generico(janela, peer_id):
            if janela.area < 500 * 350:
                avaliacoes.append((
                    janela, False,
                    "título genérico e pequena demais para ser "
                    "a tela remota (auxiliar/diálogo)",
                ))
                continue
            if not snapshot:
                avaliacoes.append((
                    janela, False,
                    "título genérico sem snapshot de antes do "
                    "clique: pode ser a janela principal",
                ))
                continue
            if not nova:
                avaliacoes.append((
                    janela, False,
                    "título genérico já conhecida desde o clique/"
                    "primeiras varreduras: principal provável, "
                    "não encaixar",
                ))
                continue
        pontos = 2
        if tem_codigo:
            pontos += 5
        if nova:
            pontos += 4
        if janela.area >= 800 * 500:
            pontos += 3
        elif janela.area >= 400 * 300:
            pontos += 1
        pontuadas.append((pontos, janela))
        avaliacoes.append((
            janela, True,
            "candidata"
            + (" com código no título" if tem_codigo else "")
            + (" nova desde o clique" if nova else "")
            + f" ({pontos} pontos)",
        ))
    pontuadas.sort(key=lambda item: item[0], reverse=True)
    return [j for _p, j in pontuadas], avaliacoes


def candidatas_sessao(janelas, peer_id="", excluir_ids=(),
                      ids_antes=(), processo_esperado="",
                      ids_conhecidas=(), snapshot_realizado=False):
    """Janelas que podem ser a sessão, da mais provável para a menos."""
    candidatas, _avaliacoes = avaliar_janelas_sessao(
        janelas, peer_id, excluir_ids, ids_antes,
        processo_esperado, ids_conhecidas, snapshot_realizado,
    )
    return candidatas


def selecionar_candidata(candidatas, peer_id="",
                         snapshot_realizado=False):
    """Escolhe entre candidatas já avaliadas, ou None se ambíguo.

    Duas janelas genéricas grandes novas na mesma varredura são
    ambíguas (principal + sessão surgiram juntas): não encaixa
    nenhuma; quem chama registra a primeira vista como principal
    provável e a próxima varredura enxerga só a outra como nova.
    """
    if not candidatas:
        return None
    codigo = re.sub(r"\D", "", str(peer_id or ""))
    if codigo and codigo in re.sub(
        r"\D", "", candidatas[0].titulo or ""
    ):
        return candidatas[0]
    if len(candidatas) > 1 and all(
        titulo_generico(j, peer_id) for j in candidatas[:2]
    ):
        return None
    if snapshot_realizado:
        return candidatas[0]
    if len(candidatas) == 1:
        return candidatas[0]
    return None


def escolher_candidata_sessao(janelas, peer_id="", excluir_ids=(),
                              ids_antes=(), processo_esperado="",
                              ids_conhecidas=(),
                              snapshot_realizado=False):
    """Melhor candidata, ou None se nada seguro."""
    candidatas = candidatas_sessao(
        janelas, peer_id, excluir_ids, ids_antes,
        processo_esperado, ids_conhecidas, snapshot_realizado,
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
                         forcar_log=False):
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
        _log(
            "varredura"
            + (" (forçada)" if forcar_log else "")
            + f": {len(avaliacoes)} janela(s) do RustDesk, "
            f"{len(candidatas)} candidata(s), escolhida="
            f"{escolhida.window_id if escolhida else None}, "
            f"snapshot_realizado={bool(snapshot_realizado)}, "
            f"conhecidas={sorted(conhecidas)}"
        )
        for janela, eh_candidata, motivo in avaliacoes:
            _log(
                f"  janela {janela.window_id} pid={janela.pid} "
                f"titulo={janela.titulo!r} "
                f"processo={janela.processo!r} "
                f"classe={getattr(janela, 'classe', '')!r} "
                f"tipo={getattr(janela, 'tipo', '')!r} "
                f"{janela.largura}x{janela.altura} "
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
            return None
        if ambiente == "windows":
            self._encaixar_windows(janela, area)
            return None
        raise ErroEncaixe(
            "Encaixe de janela não suportado neste ambiente."
        )

    def liberar(self, janela):
        """Devolve a janela para a área de trabalho (desencaixa)."""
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
                    lib.XMoveResizeWindow(
                        display, int(janela.window_id), 0, 0,
                        max(int(area.width()), 1),
                        max(int(area.height()), 1),
                    )
                    lib.XFlush(display)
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
        import ctypes

        lib, display = self._abrir_display()
        try:
            lib.XDefaultRootWindow.restype = ctypes.c_ulong
            raiz = lib.XDefaultRootWindow(display)
            janelas = []
            pilha = [raiz]
            vistos = set()
            while pilha:
                atual = pilha.pop()
                if atual in vistos:
                    continue
                vistos.add(atual)
                filhos = self._filhos_x11(lib, display, atual)
                pilha.extend(filhos)
                if atual == raiz:
                    continue
                titulo = self._titulo_x11(lib, display, atual)
                classe = self._classe_x11(lib, display, atual)
                pid = self._pid_x11(lib, display, atual)
                if titulo or classe or pid:
                    largura, altura = self._tamanho_x11(
                        lib, display, atual
                    )
                    janelas.append(JanelaRemota(
                        window_id=int(atual),
                        pid=pid,
                        titulo=titulo,
                        processo=self._processo_linux(pid),
                        largura=largura,
                        altura=altura,
                        classe=classe,
                        tipo=self._tipo_x11(lib, display, atual),
                    ))
            return janelas
        finally:
            lib.XCloseDisplay(display)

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
            saida = subprocess.run(
                ["xdotool", "search", "--onlyvisible", "--name", "."],
                capture_output=True, text=True, timeout=5, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as erro:
            raise ErroEncaixe(
                "Não foi possível listar as janelas do sistema."
            ) from erro
        janelas = []
        for linha in saida.stdout.splitlines():
            try:
                window_id = int(linha.strip())
            except ValueError:
                continue
            titulo = self._xdotool(["getwindowname", str(window_id)])
            pid_texto = self._xdotool(["getwindowpid", str(window_id)])
            pid = int(pid_texto) if pid_texto.isdigit() else None
            janelas.append(JanelaRemota(
                window_id=window_id, pid=pid, titulo=titulo,
                processo=self._processo_linux(pid),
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
        import ctypes

        atributos = ctypes.create_string_buffer(256)
        if not lib.XGetWindowAttributes(
            display, int(janela), atributos
        ):
            return 0, 0
        # XWindowAttributes começa com x, y, width, height (int).
        valores = ctypes.cast(
            atributos, ctypes.POINTER(ctypes.c_int * 4)
        ).contents
        return max(int(valores[2]), 0), max(int(valores[3]), 0)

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
            if mapear:
                lib.XMapWindow(display, int(janela.window_id))
            lib.XRaiseWindow(display, int(janela.window_id))
            # RevertToParent = 2, CurrentTime = 0.
            lib.XSetInputFocus(
                display, int(janela.window_id), 2, 0
            )
            lib.XFlush(display)
        finally:
            lib.XCloseDisplay(display)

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
            lib.XMoveResizeWindow(
                display, janela_id, 0, 0,
                max(int(largura), 1), max(int(altura), 1),
            )
            lib.XMapWindow(display, janela_id)
            lib.XFlush(display)
            return True
        # Sem decorações dentro da aba.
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
        lib.XUnmapWindow(display, janela_id)
        lib.XFlush(display)
        lib.XReparentWindow(display, janela_id, pai_id, 0, 0)
        lib.XMoveResizeWindow(
            display, janela_id, 0, 0,
            max(int(largura), 1), max(int(altura), 1),
        )
        lib.XMapWindow(display, janela_id)
        lib.XFlush(display)
        pai_depois = self._pai_x11(lib, display, janela_id)
        _log(
            f"reparent X11: janela {janela_id} pai depois "
            f"{pai_depois} (esperado {pai_id})"
        )
        if pai_depois == pai_id:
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
