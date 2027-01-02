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
        return abs(hash(nome)) % 10000 + 100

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

    def XSendEvent(self, *args):
        self.chamadas.append("send_event")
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

    def test_retangulo_overlay_casa_proporcao_sem_borda(self):
        area = AreaFake(x=0, y=0, largura=1900, altura=880)
        x, y, largura, altura = (
            GerenciadorJanelaRemota._retangulo_overlay_area(area))
        # Canvas (sem a barra) em 16:9: imagem preenche a
        # janela, sem letterbox preto e sem corte.
        self.assertAlmostEqual(
            largura / (altura - 36), 16 / 9, places=2)
        self.assertLessEqual(largura, 1900)
        self.assertLessEqual(altura, 880)
        self.assertGreater(x, 0)  # sobra lateral = fundo Maxcast

    def test_sobrepor_sem_reparent_na_geometria_da_area(self):
        gerenciador, lib = gerenciador_com_fake()
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador.preparar_encaixe(janela, AreaFake())
        self.assertNotIn("reparent", lib.chamadas)
        # Janela casada com a proporcao remota 16:9 (+barra),
        # centrada: sem faixa preta dentro dela.
        self.assertIn(
            ("moveresize", 510, 150, 1180, 700), lib.chamadas)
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
        # Esconder = minimizar pelo WM; XUnmapWindow direto
        # fechava a sessao do RustDesk (relato 02/01).
        self.assertIn("iconify", lib.chamadas)
        self.assertNotIn("unmap", lib.chamadas)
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
        # Segue o resize mantendo a proporcao remota.
        self.assertIn(
            ("moveresize", 524, 160, 1091, 650), lib.chamadas)
        gerenciador.liberar(janela)
        self.assertFalse(gerenciador.em_overlay(janela))
        self.assertNotIn("reparent", lib.chamadas)
        # Deslocada da area, tamanho normal de janela.
        ultimo = [c for c in lib.chamadas
                  if isinstance(c, tuple)][-1]
        self.assertEqual(ultimo, ("moveresize", 564, 200, 1091, 650))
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
        lib.geometria = (300, 150, 912, 713)  # encolheu
        lib.chamadas.clear()
        gerenciador.redimensionar(janela, area)
        # Janela casada com a proporcao remota 16:9 (+barra),
        # centrada: sem faixa preta dentro dela.
        self.assertIn(
            ("moveresize", 510, 150, 1180, 700), lib.chamadas)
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
