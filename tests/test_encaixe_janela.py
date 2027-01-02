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
        pais = getattr(self, "pais", {})
        pai._obj.value = pais.get(int(janela), self.pai)
        quantidade._obj.value = 0
        return 1

    def XFree(self, ponteiro):
        pass

    def XInternAtom(self, display, nome, so_existente):
        return 42

    def XChangeProperty(self, *args):
        self.chamadas.append("hints")
        self.propriedades = getattr(self, "propriedades", [])
        self.propriedades.append(args)
        return 1

    def XSetWindowBorderWidth(self, display, janela, largura):
        self.chamadas.append(("borda", largura))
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

        valores = (ctypes.c_int * 64).from_address(
            ctypes.addressof(atributos)
        )
        largura, altura = getattr(self, "tamanho", (0, 0))
        valores[0], valores[1] = 0, 0
        valores[2], valores[3] = largura, altura
        valores[23] = getattr(self, "map_state", 2)
        return 1

    def XFlush(self, display):
        pass

    def XSetInputFocus(self, display, janela, revert, tempo):
        self.chamadas.append("focus")
        self.foco_atual = int(janela)

    def XSendEvent(self, display, janela, propagar, mascara, evento):
        self.chamadas.append(("send_event", int(janela), int(mascara)))
        self.chamadas.append("take_focus")
        return 1

    def XGetInputFocus(self, display, foco, reversao):
        foco._obj.value = getattr(self, "foco_atual", 555)
        reversao._obj.value = 2
        return 1

    def XQueryPointer(self, display, janela, raiz, filha,
                      raiz_x, raiz_y, win_x, win_y, mascara):
        x, y = getattr(self, "ponteiro", (10, 10))
        win_x._obj.value = x
        win_y._obj.value = y
        return 1


class TestReparentVerificado(unittest.TestCase):
    def test_reparent_confirma_pai(self):
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        ok = gerenciador._reparent_x11(lib, 1, 555, 777, 800, 600)
        self.assertTrue(ok)
        self.assertEqual(lib.pai, 777)
        self.assertIn("unmap", lib.chamadas)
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
        # Hints min=max=area escritos (apagar nao bastava: o
        # RustDesk encolhia a janela e a tela abria cortada).
        self.assertNotIn("apagar_hints", lib.chamadas)
        valores = None
        for args in lib.propriedades:
            if len(args) >= 8 and args[7] == 18:
                valores = list(args[6])
        self.assertIsNotNone(valores)
        self.assertEqual(valores[5:9], [1620, 590, 1620, 590])
        self.assertIn(("borda", 0), lib.chamadas)
        # Janela filha exatamente no tamanho da área, em 0,0.
        self.assertIn(("moveresize", 0, 0, 1620, 590),
                      lib.chamadas)
        # Sem expose forcado: ConfigureNotify repinta; clear
        # congelava a pintura GL/gerava fantasma.
        self.assertFalse(any(
            isinstance(c, tuple) and c[0] == "clear"
            for c in lib.chamadas))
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


class TestFoto0101GeometriaMouseSaude(unittest.TestCase):
    def test_tamanho_fisico_usa_escala_da_area(self):
        class Area:
            def width(self): return 1000
            def height(self): return 500
            def devicePixelRatioF(self): return 1.5
        self.assertEqual(
            GerenciadorJanelaRemota._tamanho_fisico_area(Area()),
            (1500, 750))

    def test_saude_ancestral_oculto_nao_e_falha(self):
        gerenciador = GerenciadorJanelaRemota(
            env={"XDG_SESSION_TYPE": "x11"})
        lib = LibX11Fake()
        lib.pai = 777
        lib.XCloseDisplay = lambda display: None
        gerenciador._abrir_display = lambda: (lib, 1)
        gerenciador._atributos_x11 = lambda *_a: {
            "x": 0, "y": 0, "largura": 800, "altura": 600,
            "map_state": 1, "override_redirect": False}
        class Area:
            def winId(self): return 777
            def width(self): return 800
            def height(self): return 600
            def devicePixelRatioF(self): return 1.0
        saudavel, motivo = gerenciador.saude_encaixe_detalhada(
            JanelaRemota(555, 10, "rustdesk", "rustdesk"), Area())
        self.assertIsNone(saudavel)
        self.assertIn("ancestral oculto", motivo)

    def test_sem_grab_de_clique_na_janela_encaixada(self):
        # Provado em Xvfb (01/01): XGrabButton passivo na janela
        # do RustDesk roubava ButtonPress/Release e o arrasto da
        # view do Flutter, mesmo assincrono com owner_events --
        # era o mouse morto dentro do encaixe. Nada de grab.
        fonte = Path(
            "app/client/janela_remota.py").read_text(
                encoding="utf-8")
        self.assertNotIn("lib.XGrabButton(", fonte)
        self.assertNotIn("_vigiar_cliques", fonte)

    def _gerenciador_ponteiro(self, lib):
        gerenciador = GerenciadorJanelaRemota(
            env={"XDG_SESSION_TYPE": "x11"})
        lib.XCloseDisplay = lambda display: None
        lib.pais = {555: 777, 777: 888, 888: 999}
        lib.tamanho = (800, 600)
        gerenciador._abrir_display = lambda: (lib, 1)
        return gerenciador

    def test_foco_volta_para_filha_com_ponteiro_dentro(self):
        lib = LibX11Fake()
        lib.foco_atual = 888  # topo do Maxcast, nao a filha
        lib.ponteiro = (100, 100)
        gerenciador = self._gerenciador_ponteiro(lib)
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        self.assertTrue(
            gerenciador.focar_se_ponteiro_dentro(janela))
        self.assertIn("focus", lib.chamadas)

    def test_sem_foco_com_ponteiro_fora_ou_outro_app(self):
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        lib = LibX11Fake()
        lib.foco_atual = 888
        lib.ponteiro = (900, 100)  # fora da filha (800x600)
        gerenciador = self._gerenciador_ponteiro(lib)
        self.assertFalse(
            gerenciador.focar_se_ponteiro_dentro(janela))
        self.assertNotIn("focus", lib.chamadas)
        # Foco em outro aplicativo: nunca roubar.
        lib2 = LibX11Fake()
        lib2.foco_atual = 4242
        lib2.ponteiro = (100, 100)
        gerenciador2 = self._gerenciador_ponteiro(lib2)
        self.assertFalse(
            gerenciador2.focar_se_ponteiro_dentro(janela))
        self.assertNotIn("focus", lib2.chamadas)
        # Ja focada: nao reaplica (sem churn a cada 250ms).
        lib3 = LibX11Fake()
        lib3.foco_atual = 555
        lib3.ponteiro = (100, 100)
        gerenciador3 = self._gerenciador_ponteiro(lib3)
        self.assertFalse(
            gerenciador3.focar_se_ponteiro_dentro(janela))
        self.assertNotIn("focus", lib3.chamadas)


    def test_rodape_some_encaixada_para_tela_inteira(self):
        from PySide6.QtWidgets import QApplication
        from app.ui.sessao_remota import PaginaSessaoRemota
        app = QApplication.instance() or QApplication([])
        pagina = PaginaSessaoRemota("teste", nome="Cliente")
        pagina.mostrar_encaixe(None)
        self.assertTrue(pagina.rodape_label.isHidden())
        pagina.mostrar_separada("separada", pode_trazer=True)
        self.assertFalse(pagina.rodape_label.isHidden())
        pagina.deleteLater()
        app.processEvents()


class TestCrashTentarEncaixar0101(unittest.TestCase):
    def test_toda_funcao_x_chamada_tem_assinatura(self):
        # Crash real 01/01 23:37: funcao X sem argtypes truncava
        # o Display* de 64 bits para c_int e derrubava o processo
        # inteiro logo apos o clique em Tentar encaixar.
        import re
        from pathlib import Path

        fonte = Path(
            "app/client/janela_remota.py").read_text(
                encoding="utf-8")
        chamadas = set(re.findall(r"lib\.(X[A-Za-z]+)\(", fonte))
        assinadas = set(re.findall(
            r"lib\.(X[A-Za-z]+)\.argtypes", fonte))
        self.assertEqual(chamadas - assinadas, set())
        self.assertIn("XQueryPointer", assinadas)
        self.assertIn("XInitThreads", fonte)

    def test_liberar_apaga_hints_min_max(self):
        gerenciador = GerenciadorJanelaRemota(
            env={"XDG_SESSION_TYPE": "x11"})
        lib = LibX11Fake()
        lib.pai = 777
        lib.XCloseDisplay = lambda display: None
        gerenciador._abrir_display = lambda: (lib, 1)
        gerenciador._liberar_x11(
            JanelaRemota(555, 10, "rustdesk", "rustdesk"))
        self.assertIn("apagar_hints", lib.chamadas)
        self.assertEqual(lib.pai, 999)


class TestFocoTopoEFilha(unittest.TestCase):
    def test_ativa_topo_antes_do_foco_na_filha(self):
        # Log real: foco ficava na area/ancestral. Ativar o topo
        # via _NET_ACTIVE_WINDOW (send_event para a raiz) antes
        # do XSetInputFocus na filha.
        gerenciador = GerenciadorJanelaRemota()
        lib = LibX11Fake()
        lib.pais = {555: 777, 777: 888, 888: 999}
        lib.XCloseDisplay = lambda display: None
        gerenciador._abrir_display = lambda: (lib, 1)
        janela = JanelaRemota(555, 10, "rustdesk", "rustdesk")
        self.assertTrue(gerenciador._focar_x11(janela, area_id=777))
        eventos_raiz = [c for c in lib.chamadas
                        if isinstance(c, tuple)
                        and c[0] == "send_event" and c[1] == 999]
        self.assertTrue(eventos_raiz)
        self.assertLess(
            lib.chamadas.index(eventos_raiz[0]),
            lib.chamadas.index("focus"))
