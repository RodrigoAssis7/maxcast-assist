"""Correção do encaixe: título genérico, reparent verificado, log."""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["MAXCAST_ASSIST_LOG"] = os.path.join(
    os.path.dirname(__file__), ".encaixe-teste.log"
)

import tempfile
import unittest
from pathlib import Path

from app.client.janela_remota import (
    GerenciadorJanelaRemota,
    JanelaRemota,
    candidatas_sessao,
    escolher_candidata_sessao,
)
from app.client.log_diagnostico import mascarar, registrar


class TestCandidataTituloGenerico(unittest.TestCase):
    def test_janela_nova_titulo_rustdesk_e_candidata(self):
        # Caso real do RustDesk Flutter: título "RustDesk" seco,
        # código dentro da janela. Nova desde o snapshot e grande
        # = sessão; a principal já existia e fica fora.
        principal = JanelaRemota(
            1, 10, "RustDesk", "rustdesk", 1100, 750,
            classe="rustdesk RustDesk",
        )
        sessao = JanelaRemota(
            2, 10, "RustDesk", "rustdesk", 1500, 950,
            classe="rustdesk RustDesk",
        )
        escolhida = escolher_candidata_sessao(
            [principal, sessao], "987654321", ids_antes=[1]
        )
        self.assertEqual(escolhida.window_id, 2)

    def test_titulo_generico_sem_snapshot_nao_rouba(self):
        sessao = JanelaRemota(
            2, 10, "RustDesk", "rustdesk", 1500, 950
        )
        self.assertIsNone(
            escolher_candidata_sessao([sessao], "987654321")
        )
        self.assertEqual(candidatas_sessao([sessao]), [])

    def test_titulo_generico_pequena_nao_e_sessao(self):
        dialogo = JanelaRemota(
            3, 10, "RustDesk", "rustdesk", 420, 300
        )
        self.assertIsNone(escolher_candidata_sessao(
            [dialogo], "987654321", ids_antes=[1]
        ))

    def test_dialogo_nunca_e_candidata(self):
        dialogo = JanelaRemota(
            4, 10, "Autenticação", "rustdesk", 900, 600,
            tipo="_NET_WM_WINDOW_TYPE_DIALOG",
        )
        self.assertIsNone(escolher_candidata_sessao(
            [dialogo], "987654321", ids_antes=[1]
        ))

    def test_classe_identifica_rustdesk_sem_processo(self):
        sessao = JanelaRemota(
            5, None, "RustDesk", "", 1500, 950,
            classe="rustdesk RustDesk",
        )
        escolhida = escolher_candidata_sessao(
            [sessao], "987654321", ids_antes=[1]
        )
        self.assertEqual(escolhida.window_id, 5)


class LibX11Fake:
    """X11 de mentira: registra chamadas e simula o pai."""

    def __init__(self, pai_inicial=999, aceita=True):
        self.pai = pai_inicial
        self.aceita = aceita
        self.chamadas = []

    def XDefaultRootWindow(self, display):
        return 999

    def XQueryTree(self, display, janela, raiz, pai, filhos,
                   quantidade):
        pai._obj.value = self.pai
        quantidade._obj.value = 0
        return 1

    def XFree(self, ponteiro):
        pass

    def XInternAtom(self, display, nome, so_existente):
        return 42

    def XChangeProperty(self, *args):
        self.chamadas.append("hints")
        return 1

    def XUnmapWindow(self, display, janela):
        self.chamadas.append("unmap")

    def XMapWindow(self, display, janela):
        self.chamadas.append("map")

    def XReparentWindow(self, display, janela, pai, x, y):
        self.chamadas.append(("reparent", pai))
        if self.aceita or pai == 999:
            self.pai = pai

    def XMoveResizeWindow(self, display, janela, x, y, w, h):
        self.chamadas.append(("moveresize", x, y, w, h))
        self.tamanho = (w, h)

    def XDeleteProperty(self, display, janela, atomo):
        self.chamadas.append("apagar_hints")
        return 1

    def XClearArea(self, display, janela, x, y, w, h, expose):
        self.chamadas.append(("clear", w, h))

    def XSync(self, display, descartar):
        self.chamadas.append("sync")

    def XRaiseWindow(self, display, janela):
        self.chamadas.append("raise")

    def XGetWindowAttributes(self, display, janela, atributos):
        # XWindowAttributes: x,y,width,height nos primeiros ints.
        import ctypes

        valores = (ctypes.c_int * 4).from_address(
            ctypes.addressof(atributos)
        )
        largura, altura = getattr(self, "tamanho", (0, 0))
        valores[0], valores[1] = 0, 0
        valores[2], valores[3] = largura, altura
        return 1

    def XFlush(self, display):
        pass

    def XSetInputFocus(self, display, janela, revert, tempo):
        self.chamadas.append("focus")

    def XSendEvent(self, display, janela, propagar, mascara, evento):
        self.chamadas.append("take_focus")
        return 1

    def XGetInputFocus(self, display, foco, reversao):
        foco._obj.value = 555
        reversao._obj.value = 2
        return 1

    def XTranslateCoordinates(self, display, origem, destino,
                              x, y, destino_x, destino_y, filho):
        destino_x._obj.value = 100
        destino_y._obj.value = 50
        filho._obj.value = 0
        return 1

    def XGetAtomName(self, display, atomo):
        import ctypes

        self._buffer_atomo = ctypes.create_string_buffer(
            b"_NET_WM_STATE_FOCUSED"
        )
        return ctypes.cast(
            self._buffer_atomo, ctypes.c_void_p
        ).value

    def XGetWindowProperty(self, *args):
        # Sem propriedade: _propriedade_lista_x11 devolve [].
        return 1


class TestReparentVerificado(unittest.TestCase):
    def test_reparent_confirma_pai(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        ok = gerenciador._reparent_x11(lib, 1, 555, 777, 800, 600)
        self.assertTrue(ok)
        self.assertEqual(lib.pai, 777)
        # Sem desmapear: unmap marcava a janela como oculta/
        # inativa e travava clique/pintura/conexão.
        self.assertNotIn("unmap", lib.chamadas)
        self.assertIn(("reparent", 777), lib.chamadas)

    def test_reparent_recusado_restaura_na_area_de_trabalho(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake(aceita=False)
        ok = gerenciador._reparent_x11(lib, 1, 555, 777, 800, 600)
        self.assertFalse(ok)
        # Devolvida para a raiz e remapeada: sessão não some.
        self.assertEqual(lib.pai, 999)
        self.assertEqual(lib.chamadas[-1], "map")


class TestLogDiagnostico(unittest.TestCase):
    def test_mascara_codigo_longo(self):
        self.assertNotIn("987654321", mascarar("peer 987654321 ok"))
        self.assertIn("***21", mascarar("peer 987654321 ok"))
        self.assertEqual(
            mascarar("janela 12345"), "janela 12345"
        )

    def test_registra_em_arquivo_mascarado(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta) / "encaixe.log"
            registrar(
                "sessão 987654321 encaixada",
                env={"MAXCAST_ASSIST_LOG": str(caminho)},
            )
            conteudo = caminho.read_text(encoding="utf-8")
            self.assertIn("[MAXCAST ENCAIXE]", conteudo)
            self.assertNotIn("987654321", conteudo)


if __name__ == "__main__":
    unittest.main()


class TestGeometriaEncaixe(unittest.TestCase):
    def test_reparent_redimensiona_exato_e_sem_decoracoes(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        ok = gerenciador._reparent_x11(lib, 1, 555, 777, 1620, 590)
        self.assertTrue(ok)
        # Decorações/hints tratados antes do reparent.
        self.assertLess(
            lib.chamadas.index("hints"),
            lib.chamadas.index(("reparent", 777)),
        )
        self.assertIn("apagar_hints", lib.chamadas)
        # Janela filha exatamente no tamanho da área, em 0,0.
        self.assertIn(("moveresize", 0, 0, 1620, 590),
                      lib.chamadas)
        # Sem expose forçado (XClearArea) na pintura GL:
        # gerava fantasma e imagem congelada. O aviso de
        # tamanho novo é o ConfigureNotify sintético
        # (XSendEvent), não dano de tela cheia.
        self.assertFalse(
            any(isinstance(c, tuple) and c[0] == "clear"
                for c in lib.chamadas)
        )
        self.assertIn("take_focus", lib.chamadas)
        self.assertIn("raise", lib.chamadas)

    def test_ajustar_geometria_confere_tamanho_real(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        real = gerenciador._ajustar_geometria_x11(
            lib, 1, 555, 1200, 700
        )
        self.assertEqual(real, (1200, 700))


class TestFluidezEncaixe(unittest.TestCase):
    def test_ajustar_geometria_exata_e_noop(self):
        # Reaplicar geometria/expose sem mudança travava a
        # visualização em tempo real do remoto.
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        gerenciador._atributos_x11 = lambda *_a: {
            "x": 0, "y": 0, "largura": 1200, "altura": 700,
            "map_state": 2, "override_redirect": False,
        }
        real = gerenciador._ajustar_geometria_x11(
            lib, 1, 555, 1200, 700
        )
        self.assertEqual(real, (1200, 700))
        self.assertEqual(lib.chamadas, [])

    def test_focar_nao_forca_expose(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        lib.tamanho = (1200, 700)
        gerenciador._abrir_display = lambda: (lib, 1)
        lib.XCloseDisplay = lambda display: None
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador._focar_x11(janela)
        self.assertIn("focus", lib.chamadas)
        # WM_TAKE_FOCUS: sem ele o Flutter pode se achar inativo
        # e congelar a pintura dentro da aba.
        self.assertIn("take_focus", lib.chamadas)
        self.assertFalse(
            any(isinstance(c, tuple) and c[0] == "clear"
                for c in lib.chamadas)
        )


class TestCliqueTecladoEncaixe(unittest.TestCase):
    """Relato real: clique não respondia na janela encaixada."""

    def test_focar_levanta_e_da_foco_real(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        lib.tamanho = (1200, 700)
        gerenciador._abrir_display = lambda: (lib, 1)
        lib.XCloseDisplay = lambda display: None
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        gerenciador._focar_x11(janela)
        # Filha no topo da área e com foco X real.
        self.assertIn("raise", lib.chamadas)
        self.assertIn("focus", lib.chamadas)
        # WM_TAKE_FOCUS + avisos XEmbed de ativa/com foco.
        self.assertGreaterEqual(lib.chamadas.count("take_focus"), 3)
        # Estado hidden/withdrawn limpo (WM_STATE normal).
        self.assertIn("hints", lib.chamadas)
        # Sem expose forçado: não congela a imagem.
        self.assertFalse(
            any(isinstance(c, tuple) and c[0] == "clear"
                for c in lib.chamadas)
        )

    def test_reparent_ativa_janela_filha(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        ok = gerenciador._reparent_x11(lib, 1, 555, 777, 800, 600)
        self.assertTrue(ok)
        # Logo após encaixar: raise + foco, sem esperar clique.
        self.assertIn("raise", lib.chamadas)
        self.assertIn("focus", lib.chamadas)

    def test_area_nao_rouba_foco_nem_intercepta(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        from app.ui.sessao_remota import AreaRemota, PaginaSessaoRemota

        app = QApplication.instance() or QApplication([])
        area = AreaRemota()
        # Área-mãe sem foco próprio e sem overlay transparente
        # capturando mouse sobre a janela filha.
        self.assertEqual(
            area.focusPolicy(), Qt.FocusPolicy.NoFocus
        )
        self.assertFalse(area.testAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        ))
        pagina = PaginaSessaoRemota("teste", nome="Cliente")
        pagina.mostrar_encaixe(None)
        pagina.focar()
        # Focar a página encaixada não dá foco Qt à área:
        # o teclado é da janela filha do RustDesk.
        self.assertFalse(pagina.area_encaixe.hasFocus())
        pagina.deleteLater()
        area.deleteLater()
        app.processEvents()


class TestEstadoAtivoEncaixe(unittest.TestCase):
    """Terceiro estado real: conecta e encaixa, mas congela.

    Fora do gerenciador ninguém marca a filha como focada;
    sem _NET_WM_STATE_FOCUSED o GTK/Flutter se trata como
    inativo e o frame clock para (mouse/janelas congelados).
    """

    def test_limpar_oculto_garante_focado(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        gerenciador._limpar_estado_oculto_x11(lib, 1, 555)
        # _NET_WM_STATE regravado (com FOCUSED) e WM_STATE
        # normal: duas escritas de propriedade.
        self.assertGreaterEqual(lib.chamadas.count("hints"), 2)

    def test_configure_sintetico_tamanho_exato(self):
        import ctypes

        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        eventos = []
        lib.XSendEvent = lambda d, j, p, m, e: eventos.append(
            bytes(e)
        ) or 1
        gerenciador._enviar_configure_x11(lib, 1, 555, 1620, 590)
        self.assertEqual(len(eventos), 1)
        inteiros = (ctypes.c_int * 24).from_buffer_copy(
            eventos[0]
        )
        self.assertEqual(inteiros[0], 22)  # ConfigureNotify
        self.assertEqual(inteiros[12], 100)  # x absoluto
        self.assertEqual(inteiros[13], 50)   # y absoluto
        self.assertEqual(inteiros[14], 1620)  # width
        self.assertEqual(inteiros[15], 590)   # height

    def test_log_estado_nao_quebra(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        lib.tamanho = (1620, 590)
        # Não levanta mesmo com X11 de mentira parcial.
        gerenciador._log_estado_janela_x11(
            lib, 1, 555, "teste"
        )
