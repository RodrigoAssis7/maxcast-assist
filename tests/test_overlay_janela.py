"""Overlay Linux: janela gerenciada sobre a aba, sem reparent."""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import unittest

from app.client.janela_remota import (
    GerenciadorJanelaRemota,
    JanelaRemota,
)
from app.data.configuracoes import Configuracoes


class LibOverlayFake:
    def __init__(self):
        self.chamadas = []
        self.geometria = (480, 200, 912, 713)
        self.mapeada = True

    def XDefaultRootWindow(self, display):
        return 999

    def XInternAtom(self, display, nome, so_existente):
        # Atomos estaveis por nome, para decodificar eventos.
        if not hasattr(self, "_atomos"):
            self._atomos = {}
        if nome not in self._atomos:
            self._atomos[nome] = 1000 + len(self._atomos)
        return self._atomos[nome]

    def XChangeProperty(self, *args):
        self.chamadas.append("propriedade")
        return 1

    def XDeleteProperty(self, *args):
        self.chamadas.append("apagar_propriedade")
        return 1

    def XGetWindowProperty(self, *args):
        return 1  # nao-Success: lista vazia

    def XSetWindowBorderWidth(self, *args):
        return 1

    def XShapeCombineRectangles(self, display, janela, kind,
                                x, y, retangulos, n, op,
                                ordering):
        self.chamadas.append(("shape", n))
        return 1

    def XMoveResizeWindow(self, display, janela, x, y, w, h):
        self.chamadas.append(("moveresize", x, y, w, h))
        self.geometria = (x, y, w, h)

    def XMapWindow(self, display, janela):
        self.chamadas.append("map")
        self.mapeada = True

    def XUnmapWindow(self, display, janela):
        self.chamadas.append("unmap")
        self.mapeada = False

    def XIconifyWindow(self, display, janela, tela):
        self.chamadas.append("iconify")
        self.mapeada = False
        return 1

    def XMoveWindow(self, display, janela, x, y):
        self.chamadas.append(("mover", x, y))
        _x, _y, w, h = self.geometria
        self.geometria = (x, y, w, h)

    def XLowerWindow(self, display, janela):
        self.chamadas.append("lower")

    def XDefaultScreen(self, display):
        return 0

    def XRaiseWindow(self, display, janela):
        self.chamadas.append("raise")

    def XSync(self, display, descartar):
        pass

    def XFlush(self, display):
        pass

    def XCloseDisplay(self, display):
        pass

    def XSendEvent(self, display, destino, propagar, mascara,
                   evento):
        import ctypes

        longs = ctypes.cast(evento, ctypes.POINTER(ctypes.c_ulong))
        # (tipo da mensagem, acao/valor, atomo1, atomo2)
        self.chamadas.append((
            "send_event", int(longs[5]), int(longs[7]),
            int(longs[8]), int(longs[9])))
        return 1

    def XSetInputFocus(self, *args):
        self.chamadas.append("focus")

    def XGetInputFocus(self, display, foco, reversao):
        foco._obj.value = 555
        return 1

    def XGetWindowAttributes(self, display, janela, buffer):
        import ctypes

        inteiros = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_int))
        x, y, w, h = self.geometria
        inteiros[0], inteiros[1] = x, y
        inteiros[2], inteiros[3] = w, h
        # map_state no deslocamento usado por _atributos_x11.
        inteiros[23] = 2 if self.mapeada else 0
        return 1

    def XReparentWindow(self, *args):
        self.chamadas.append("reparent")

    def XSetTransientForHint(self, *args):
        self.chamadas.append("transient")

    def XQueryPointer(self, display, janela, raiz, filha, rx, ry,
                      jx, jy, mascara):
        jx._obj.value = 100
        jy._obj.value = 50
        mascara._obj.value = 1 << 8  # Button1 apertado
        return 1


class AreaFake:
    def __init__(self, x=300, y=150, largura=1600, altura=700,
                 razao=1.0):
        self._x, self._y = x, y
        self._largura, self._altura = largura, altura
        self._razao = razao

    def width(self):
        return self._largura

    def height(self):
        return self._altura

    def devicePixelRatioF(self):
        return self._razao

    def winId(self):
        return 777

    def mapToGlobal(self, ponto):
        class Ponto:
            def __init__(self, x, y):
                self._x, self._y = x, y

            def x(self):
                return self._x

            def y(self):
                return self._y

        return Ponto(self._x, self._y)


def gerenciador_com_fake(modo="sobreposto"):
    gerenciador = GerenciadorJanelaRemota(
        env={"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"},
        sistema="Linux", modo_linux=modo)
    lib = LibOverlayFake()
    gerenciador._abrir_display = lambda: (lib, 1)
    return gerenciador, lib


class TestOverlay(unittest.TestCase):
    def test_padrao_e_sobreposto_e_config_valida(self):
        gerenciador = GerenciadorJanelaRemota(env={})
        self.assertEqual(gerenciador.modo_linux, "sobreposto")
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as pasta:
            config = Configuracoes(Path(pasta) / "c.json")
            self.assertEqual(
                config.modo_encaixe_linux, "sobreposto")
            config.atualizar(modo_encaixe_linux="reparent")
            self.assertEqual(
                config.modo_encaixe_linux, "reparent")
            with self.assertRaises(ValueError):
                config.atualizar(modo_encaixe_linux="outro")

    def test_retangulo_global_com_escala(self):
        area = AreaFake(x=100, y=50, largura=800, altura=400,
                        razao=2.0)
        self.assertEqual(
            GerenciadorJanelaRemota._retangulo_global_area(area),
            (200, 100, 1600, 800))

    def test_retangulo_overlay_sem_cortar_inferior(self):
        # Foto 02/01 ("agora voce quebrou"): encaixar pela
        # proporcao detectada encolheu e centrou a janela.
        # Grande de novo: largura inteira da aba, topo
        # ancorado, so a reserva inferior de 48px sai da
        # altura para a barra de tarefas remota aparecer.
        area = AreaFake(x=10, y=20, largura=1900, altura=880)
        self.assertEqual(
            GerenciadorJanelaRemota._retangulo_overlay_area(area),
            (10, 20, 1900, 832))
        for proporcao in (16 / 10, 4 / 3, 16 / 9, 32 / 9):
            self.assertEqual(
                GerenciadorJanelaRemota._retangulo_overlay_area(
                    area, proporcao),
                (10, 20, 1900, 832))

    def test_preenchimento_qualquer_resolucao_cliente(self):
        # Foto 02/01: cliente 1024x768 (4:3) com margens
        # cinzas laterais. Ele nao tem como saber a resolucao
        # de todos os clientes: para TODA proporcao o overlay
        # e a area inteira (sem margem do lado do Maxcast) e
        # o esticamento esperado fica registrado para o fork
        # preencher sem cortar.
        area = AreaFake(x=10, y=20, largura=1900, altura=880)
        retangulo = (
            GerenciadorJanelaRemota._retangulo_overlay_area(area))
        for largura_remota, altura_remota in (
                (1024, 768), (1440, 900), (1920, 1080),
                (2560, 1080), (3440, 1440), (1280, 1024)):
            proporcao = (
                GerenciadorJanelaRemota._proporcao_da_janela(
                    largura_remota + 12, altura_remota + 40))
            self.assertIsNotNone(proporcao)
            ret = GerenciadorJanelaRemota._retangulo_overlay_area(
                area, proporcao)
            # Grande, quase ponta a ponta, qualquer cliente:
            # largura inteira e so a reserva inferior fora.
            self.assertEqual(ret, (10, 20, 1900, 832))
            preenchimento = (
                GerenciadorJanelaRemota._preenchimento_area(
                    retangulo, proporcao))
            self.assertAlmostEqual(
                preenchimento["esticamento"],
                (1900 / 832) / proporcao)
        # 1024x768 detectado como 4:3, nao assumido 16:9.
        self.assertEqual(
            GerenciadorJanelaRemota._proporcao_da_janela(
                1024 + 12, 768 + 40), 4 / 3)

    def test_sobrepor_sem_reparent_na_geometria_da_area(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador.preparar_encaixe(janela, AreaFake())
        self.assertNotIn("reparent", lib.chamadas)
        # Janela inteira na area da aba (300,150,1600x700),
        # deslocada para cima pela listra branca interna do
        # RustDesk (36px), recortada pela mascara XShape: a
        # tela do PC cai exatamente na area, sem listra.
        self.assertIn(
            ("moveresize", 300, 114, 1600, 688), lib.chamadas)
        self.assertTrue(gerenciador.em_overlay(janela))
        saudavel, _motivo = gerenciador.saude_encaixe_detalhada(
            janela, AreaFake())
        self.assertTrue(saudavel)

    def test_esconder_mostrar_por_aba_sem_desconectar(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake()
        gerenciador.preparar_encaixe(janela, area)
        self.assertTrue(
            gerenciador.mostrar_overlay(janela, area, False))
        # Esconder = mover para fora da tela: unmap E
        # iconify fecharam a sessao no teste real (02/01).
        self.assertNotIn("iconify", lib.chamadas)
        self.assertNotIn("unmap", lib.chamadas)
        self.assertTrue(any(
            isinstance(c, tuple) and c[0] == "mover" and c[1] < 0
            for c in lib.chamadas))
        self.assertTrue(lib.mapeada)  # continua viva/mapeada
        saudavel, _ = gerenciador.saude_encaixe_detalhada(
            janela, area)
        self.assertIsNone(saudavel)  # escondido nao e falha
        self.assertTrue(
            gerenciador.mostrar_overlay(janela, area, True))
        self.assertTrue(lib.mapeada)

    def test_seguir_resize_e_liberar_deslocada(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador.preparar_encaixe(janela, AreaFake())
        gerenciador.redimensionar(
            janela, AreaFake(x=320, y=160, largura=1500,
                             altura=650))
        # Segue o resize ocupando a area nova inteira,
        # largura total, so a reserva inferior fora.
        self.assertIn(
            ("moveresize", 320, 124, 1500, 638), lib.chamadas)
        gerenciador.liberar(janela)
        self.assertFalse(gerenciador.em_overlay(janela))
        self.assertNotIn("reparent", lib.chamadas)
        # Deslocada da area, tamanho normal de janela.
        ultimo = [c for c in lib.chamadas
                  if isinstance(c, tuple)
                  and c[0] == "moveresize"][-1]
        self.assertEqual(ultimo, ("moveresize", 360, 200, 1200, 602))
        self.assertTrue(lib.mapeada)


if __name__ == "__main__":
    unittest.main()


class TestSemPiscada(unittest.TestCase):
    def test_tick_mesma_geometria_nao_chama_x(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake()
        gerenciador.preparar_encaixe(janela, area)
        lib.chamadas.clear()
        for _ in range(8):  # ticks de 250ms sem mudanca
            self.assertTrue(
                gerenciador.mostrar_overlay(janela, area, True))
        self.assertEqual(lib.chamadas, [])

    def test_sobrepor_sem_transient_nem_acima_de_tudo(self):
        # Relato 02/01: ABOVE+transient impedia usar outro app.
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador.preparar_encaixe(janela, AreaFake())
        self.assertNotIn("transient", lib.chamadas)

    def test_tick_geometria_divergente_nao_levanta(self):
        # RustDesk encolheu sozinho: tick reposiciona sem
        # raise/map, senao briga com o outro app do tecnico.
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake()
        gerenciador.preparar_encaixe(janela, area)
        lib.geometria = (300, 114, 912, 713)  # encolheu
        lib.chamadas.clear()
        gerenciador.redimensionar(janela, area)
        self.assertIn(
            ("moveresize", 300, 114, 1600, 688), lib.chamadas)
        self.assertNotIn("raise", lib.chamadas)
        self.assertNotIn("map", lib.chamadas)

    def test_sondagem_nao_foca_overlay_escondido(self):
        # Clicar no chat (mesma area) com overlay escondido nao
        # pode mapear/ativar a filha e puxar pro Maxcast.
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake()
        gerenciador.preparar_encaixe(janela, area)
        gerenciador.mostrar_overlay(janela, area, False)
        lib.chamadas.clear()
        self.assertFalse(
            gerenciador.focar_se_clique_na_filha(janela, area))
        self.assertEqual(lib.chamadas, [])

    def test_sondagem_nao_foca_com_outro_app_ativo(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake()
        gerenciador.preparar_encaixe(janela, area)
        gerenciador.janela_ativa_x11 = lambda: 4242  # chat
        lib.chamadas.clear()
        self.assertFalse(
            gerenciador.focar_se_clique_na_filha(janela, area))
        self.assertEqual(lib.chamadas, [])
        # Voltou ao Maxcast (ativa = janela do app, 777 via
        # area fake sem window(): so a filha conta) e clicou
        # dentro: foca normalmente.
        gerenciador.janela_ativa_x11 = lambda: 555
        focos = iter([999, 555])
        gerenciador._foco_atual_x11 = lambda *_a: next(focos)
        self.assertTrue(
            gerenciador.focar_se_clique_na_filha(janela, area))

    def test_geometria_exata_nao_da_raise(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake()
        gerenciador.preparar_encaixe(janela, area)
        lib.chamadas.clear()
        gerenciador.redimensionar(janela, area)
        self.assertNotIn("raise", lib.chamadas)
        self.assertNotIn("map", lib.chamadas)


class TestProporcoesRemotas(unittest.TestCase):
    """Cada cliente tem uma tela: caber sem mudar resolucao."""

    def _retangulo(self, largura_remota, altura_remota):
        proporcao = GerenciadorJanelaRemota._proporcao_da_janela(
            largura_remota + 12, altura_remota + 40)
        area = AreaFake(x=0, y=0, largura=1900, altura=880)
        return proporcao, (
            GerenciadorJanelaRemota._retangulo_overlay_area(
                area, proporcao))

    def test_qualquer_resolucao_cabe_inteira_sem_corte(self):
        # 1440x900, 1280x720, 4:3, ultrawide e retrato: a
        # janela fica grande na aba inteira (foto 02/01,
        # encolher pela proporcao quebrou), so com a reserva
        # inferior para a barra de tarefas remota.
        for remota in [(1440, 900), (1280, 720), (1024, 768),
                       (1920, 1080), (2560, 1080), (800, 1280)]:
            proporcao, retangulo = self._retangulo(*remota)
            self.assertIsNotNone(proporcao)
            self.assertEqual(retangulo, (0, 0, 1900, 832),
                             remota)

    def test_cabe_em_qualquer_area(self):
        for remota in [(1440, 900), (1280, 720), (1024, 768)]:
            proporcao, _ = self._retangulo(*remota)
            for area in [AreaFake(0, 0, 1900, 880),
                         AreaFake(5, 7, 1200, 900),
                         AreaFake(0, 0, 800, 600)]:
                x, y, larg, alt = (
                    GerenciadorJanelaRemota
                    ._retangulo_overlay_area(area, proporcao))
                self.assertGreaterEqual(x, area._x)
                self.assertGreaterEqual(y, area._y)
                self.assertLessEqual(
                    x + larg, area._x + area.width())
                self.assertLessEqual(
                    y + alt, area._y + area.height())

    def test_janela_pequena_nao_detecta(self):
        self.assertIsNone(
            GerenciadorJanelaRemota._proporcao_da_janela(10, 10))

    def test_sobrepor_detecta_proporcao_da_janela_real(self):
        gerenciador, lib = gerenciador_com_fake()
        # Janela conectada de um cliente 1440x900 (16:10),
        # escalada pelo RustDesk + barra.
        lib.geometria = (100, 100, 1452, 940)
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador.preparar_encaixe(janela, AreaFake())
        # Grande na aba inteira, sem encolher pela
        # proporcao detectada (foto 02/01).
        self.assertEqual(lib.geometria, (300, 114, 1600, 688))

class TestMaximizadoNaAba(unittest.TestCase):
    """Escala so pega maximizado (diagnostico 02/01)."""

    def _pedidos_estado(self, lib):
        atomo_estado = lib.XInternAtom(1, b"_NET_WM_STATE", False)
        vert = lib.XInternAtom(
            1, b"_NET_WM_STATE_MAXIMIZED_VERT", False)
        horz = lib.XInternAtom(
            1, b"_NET_WM_STATE_MAXIMIZED_HORZ", False)
        return [
            c for c in lib.chamadas
            if isinstance(c, tuple) and c[0] == "send_event"
            and c[1] == atomo_estado and c[3] == vert
            and c[4] == horz
        ]

    def test_encaixar_maximizado_sem_pedir_expansao_ao_wm(self):
        # Video 02/01: pedir MAXIMIZED ao WM expandia para a
        # tela inteira (fullscreen solto). Estado vai na
        # propriedade; nenhum ClientMessage de adicionar.
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador.preparar_encaixe(janela, AreaFake())
        pedidos = self._pedidos_estado(lib)
        self.assertFalse(any(c[2] == 1 for c in pedidos))
        self.assertIn("propriedade", lib.chamadas)
        # Geometria final e a area inteira da aba, ponta a
        # ponta, nao a tela inteira: abas/barra do Maxcast
        # seguem visiveis.
        self.assertEqual(lib.geometria, (300, 114, 1600, 688))
        # Nunca fullscreen (cobriria o Maxcast).
        fullscreen = lib.XInternAtom(
            1, b"_NET_WM_STATE_FULLSCREEN", False)
        self.assertFalse(any(
            isinstance(c, tuple) and c[0] == "send_event"
            and fullscreen in (c[3], c[4])
            for c in lib.chamadas))

    def test_esconder_tira_maximizado_e_voltar_recoloca(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake()
        gerenciador.preparar_encaixe(janela, area)
        geometria_aba = lib.geometria
        lib.chamadas.clear()
        gerenciador.mostrar_overlay(janela, area, False)
        self.assertTrue(any(
            c[2] == 0 for c in self._pedidos_estado(lib)))
        self.assertNotIn("unmap", lib.chamadas)
        self.assertNotIn("iconify", lib.chamadas)
        self.assertTrue(lib.mapeada)
        lib.chamadas.clear()
        gerenciador.mostrar_overlay(janela, area, True)
        self.assertFalse(any(
            c[2] == 1 for c in self._pedidos_estado(lib)))
        self.assertEqual(lib.geometria, geometria_aba)

    def test_tick_contem_janela_que_escapou_da_aba(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake()
        gerenciador.preparar_encaixe(janela, area)
        # WM expandiu para a tela inteira (video 02/01).
        lib.geometria = (0, 0, 1920, 1080)
        lib.chamadas.clear()
        gerenciador.redimensionar(janela, area)
        self.assertEqual(lib.geometria, (300, 114, 1600, 688))
        # Contencao tira maximizado/fullscreen do WM, nunca
        # repede maximizado.
        self.assertFalse(any(
            c[2] == 1 for c in self._pedidos_estado(lib)))

    def test_contencao_que_nao_pega_para_de_brigar(self):
        # Log real 02/01 10:28: pedido 1908x868+6+120,
        # obtido 2032x1193+-56+-50 a cada tick, sem parar.
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake(x=6, y=156, largura=1908, altura=880)
        gerenciador.preparar_encaixe(janela, area)
        # Janela maior que a tela, ignorando MoveResize.
        lib.geometria = (-56, -50, 2032, 1193)
        lib.XMoveResizeWindow = (
            lambda display, janela_id, x, y, w, h:
            lib.chamadas.append(("moveresize", x, y, w, h)))
        lib.chamadas.clear()
        for _ in range(10):
            gerenciador.redimensionar(janela, area)
        # Uma tentativa com escalada, depois silencio:
        # nada de reaplicar o mesmo pedido a cada tick.
        tentativas = [
            c for c in lib.chamadas
            if isinstance(c, tuple) and c[0] == "moveresize"]
        self.assertEqual(len(tentativas), 1)
        # Escalada tirou maximizado/fullscreen do WM.
        self.assertTrue(any(
            c[2] == 0 for c in self._pedidos_estado(lib)))
        # Geometria mudou: pode tentar de novo.
        lib.geometria = (0, 0, 1920, 1080)
        lib.chamadas.clear()
        gerenciador.redimensionar(janela, area)
        self.assertTrue(any(
            isinstance(c, tuple) and c[0] == "moveresize"
            for c in lib.chamadas))

    def test_liberar_tira_maximizado_janela_normal(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador.preparar_encaixe(janela, AreaFake())
        lib.chamadas.clear()
        gerenciador.liberar(janela)
        self.assertTrue(any(
            c[2] == 0 for c in self._pedidos_estado(lib)))
        self.assertFalse(gerenciador.em_overlay(janela))
        self.assertTrue(lib.mapeada)

    def test_tick_exato_nao_repede_maximizado(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake()
        gerenciador.preparar_encaixe(janela, area)
        lib.chamadas.clear()
        for _ in range(8):
            gerenciador.redimensionar(janela, area)
        self.assertEqual(self._pedidos_estado(lib), [])



class TestListraBranca(unittest.TestCase):
    """Listra branca interna do RustDesk recortada (02/01)."""

    def test_retangulo_janela_deslocado_pela_listra(self):
        self.assertEqual(
            GerenciadorJanelaRemota._retangulo_janela_overlay(
                (300, 150, 1600, 700)),
            (300, 114, 1600, 736))

    def test_encaixar_recorta_e_liberar_limpa_mascara(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador.preparar_encaixe(janela, AreaFake())
        self.assertIn(("shape", 1), lib.chamadas)
        lib.chamadas.clear()
        gerenciador.liberar(janela)
        # Janela separada volta inteira, com a barra dela.
        self.assertIn(("shape", 0), lib.chamadas)


class TestLarguraProporcional(unittest.TestCase):
    """Log real 02/01: pedido 1908x868+6+120 obtido igual,
    depois o RustDesk encolheu para 1109x868+68+120. Brigar
    reaplicando 1908 cortava a parte inferior."""

    def test_numeros_do_log_real(self):
        aceito = (
            GerenciadorJanelaRemota
            ._largura_proporcional_aceita(
                (6, 120, 1908, 868), (68, 120, 1109, 868)))
        # Altura cheia mantida, largura do RustDesk,
        # centralizada na area: (1908-1109)//2 + 6 = 405.
        self.assertEqual(aceito, (405, 120, 1109, 868))

    def test_altura_diferente_nao_aceita(self):
        self.assertIsNone(
            GerenciadorJanelaRemota
            ._largura_proporcional_aceita(
                (6, 120, 1908, 868), (68, 120, 1109, 713)))

    def test_tick_nao_briga_com_largura_do_rustdesk(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        area = AreaFake(x=6, y=156, largura=1908, altura=880)
        gerenciador.preparar_encaixe(janela, area)
        # RustDesk encolheu a largura sozinho, altura igual.
        lib.geometria = (68, 120, 1109, 868)
        lib.chamadas.clear()
        gerenciador.redimensionar(janela, area)
        # Nada de reaplicar 1908: so centraliza (mover).
        self.assertNotIn(
            ("moveresize", 6, 120, 1908, 868), lib.chamadas)
        self.assertIn(("mover", 405, 120), lib.chamadas)
        self.assertEqual(lib.geometria, (405, 120, 1109, 868))
