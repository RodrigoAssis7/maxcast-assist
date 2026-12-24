import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

from app.data.atendimentos import BancoAtendimentos
from app.ui.historico import (
    LIMITE_CARDS,
    CartaoHistorico,
    PaginaHistorico,
    filtrar_registros,
    grupo_periodo,
)
from app.ui.icones import pixmap_sistema
from app.ui.main import THEMES, MainWindow


AGORA = datetime(2026, 12, 24, 16, 0).astimezone()


def registro(status="finalizado", plataforma="Windows", horas_atras=1,
             duracao=52 * 60, nome="DESKTOP-PC", peer_id="123456789"):
    fim = AGORA - timedelta(hours=horas_atras)
    inicio = fim - timedelta(seconds=duracao)
    return {
        "peer_name": nome,
        "peer_id": peer_id,
        "peer_platform": plataforma,
        "inicio": inicio.isoformat(timespec="seconds"),
        "fim": fim.isoformat(timespec="seconds"),
        "duracao_segundos": duracao,
        "status": status,
    }


class TestIconesOficiais(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_tux_e_apple_carregam(self):
        tux = pixmap_sistema("linux")
        self.assertIsNotNone(tux)
        self.assertFalse(tux.isNull())
        self.assertEqual(tux.height(), 192)
        apple = pixmap_sistema("macos")
        self.assertIsNotNone(apple)
        self.assertFalse(apple.isNull())
        self.assertEqual(apple.height(), 160)
        # Cache: mesma instância nas chamadas seguintes.
        self.assertIs(pixmap_sistema("linux"), tux)

    def test_windows_e_generico_sem_pixmap(self):
        self.assertIsNone(pixmap_sistema("windows"))
        self.assertIsNone(pixmap_sistema("desconhecido"))


class TestAgrupamentoEFiltros(unittest.TestCase):
    def test_grupos_por_periodo(self):
        self.assertEqual(
            grupo_periodo(registro(horas_atras=1), AGORA), "Hoje"
        )
        self.assertEqual(
            grupo_periodo(registro(horas_atras=26), AGORA), "Ontem"
        )
        self.assertEqual(
            grupo_periodo(registro(horas_atras=24 * 10), AGORA),
            "Mais antigos",
        )

    def test_busca_por_nome_id_e_plataforma(self):
        registros = [
            registro(nome="DESKTOP-PC", peer_id="111111111"),
            registro(nome="Linux Mint", peer_id="222222222",
                     plataforma="Linux"),
        ]
        self.assertEqual(
            len(filtrar_registros(registros, "linux")), 1
        )
        self.assertEqual(
            len(filtrar_registros(registros, "111111")), 1
        )
        self.assertEqual(
            len(filtrar_registros(registros, "inexistente")), 0
        )

    def test_filtro_por_status(self):
        registros = [
            registro(status="finalizado"),
            registro(status="interrompido"),
        ]
        self.assertEqual(len(filtrar_registros(registros)), 2)
        self.assertEqual(
            len(filtrar_registros(registros, filtro="finalizado")), 1
        )
        self.assertEqual(
            len(filtrar_registros(registros, filtro="interrompido")), 1
        )


class TestPaginaHistorico(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def pagina(self, registros):
        pagina = PaginaHistorico(THEMES["dark"])
        pagina.atualizar(registros, agora=AGORA)
        return pagina

    def test_cards_agrupados_e_pills(self):
        pagina = self.pagina([
            registro(horas_atras=1),
            registro(status="interrompido", plataforma="Linux Mint",
                     nome="Linux Mint", horas_atras=2),
            registro(plataforma="macOS", nome="MacBook Air",
                     horas_atras=26),
            registro(plataforma="", nome="", horas_atras=24 * 5),
        ])
        self.assertEqual(len(pagina.cartoes), 4)
        sistemas = [c.icone.sistema for c in pagina.cartoes]
        self.assertEqual(
            sistemas, ["windows", "linux", "macos", "desconhecido"]
        )
        self.assertIn("Finalizado", pagina.cartoes[0].pill_label.text())
        self.assertIn(
            "Interrompido", pagina.cartoes[1].pill_label.text()
        )
        self.assertEqual(
            pagina.cartoes[3].nome_label.text(), "Cliente sem nome"
        )
        grupos = [
            w.text() for w in pagina.findChildren(QLabel)
            if w.objectName() == "historyGroup"
        ]
        self.assertEqual(grupos, ["HOJE", "ONTEM", "MAIS ANTIGOS"])

    def test_busca_e_filtro_na_interface(self):
        pagina = self.pagina([
            registro(nome="DESKTOP-PC"),
            registro(status="interrompido", nome="Linux Mint",
                     plataforma="Linux"),
        ])
        pagina.busca_input.setText("linux")
        self.assertEqual(len(pagina.cartoes), 1)
        pagina.busca_input.setText("")
        pagina.filtro_buttons["finalizado"].click()
        self.assertEqual(len(pagina.cartoes), 1)
        self.assertEqual(pagina.cartoes[0].status, "finalizado")
        pagina.filtro_buttons["todos"].click()
        self.assertEqual(len(pagina.cartoes), 2)

    def test_estado_vazio_e_sem_resultados(self):
        pagina = self.pagina([])
        self.assertEqual(len(pagina.cartoes), 0)
        vazios = [
            w for w in pagina.findChildren(QLabel)
            if w.objectName() == "historyEmpty"
        ]
        self.assertEqual(len(vazios), 1)
        self.assertIn("Nenhum atendimento encerrado", vazios[0].text())

        pagina = self.pagina([registro()])
        pagina.busca_input.setText("nada-a-ver")
        self.assertEqual(len(pagina.cartoes), 0)
        vazios = [
            w for w in pagina.findChildren(QLabel)
            if w.objectName() == "historyEmpty"
        ]
        self.assertIn("Nenhum atendimento encontrado", vazios[0].text())

    def test_limite_de_cards_renderizados(self):
        registros = [
            registro(peer_id=str(100000000 + i))
            for i in range(LIMITE_CARDS + 20)
        ]
        pagina = self.pagina(registros)
        self.assertEqual(len(pagina.cartoes), LIMITE_CARDS)

    def test_em_andamento_nao_entra_no_historico(self):
        em_andamento = registro(status="em_andamento")
        pagina = self.pagina([em_andamento, registro()])
        self.assertEqual(len(pagina.cartoes), 1)

    def test_refresh_nao_duplica(self):
        pagina = self.pagina([registro()])
        pagina.atualizar([registro(), registro()], agora=AGORA)
        self.assertEqual(len(pagina.cartoes), 2)


class TestHistoricoNaJanelaPrincipal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_historico_mostra_encerrados(self):
        with tempfile.TemporaryDirectory() as tempdir:
            banco = BancoAtendimentos(Path(tempdir) / "teste.db")
            banco.iniciar_atendimento(1, "111111111", "PC-WIN", "Windows")
            banco.finalizar_atendimento(1)
            banco.iniciar_atendimento(2, "222222222", "PC-LINUX", "Linux")

            with patch.object(MainWindow, "iniciar_servidor_ipc"):
                window = MainWindow(banco_atendimentos=banco)
            try:
                cartoes = window.historico_page.cartoes
                self.assertEqual(len(cartoes), 1)
                self.assertEqual(cartoes[0].icone.sistema, "windows")
                # Tema claro também aplica sem erro.
                window.toggle_theme()
                self.assertEqual(window.current_theme, "light")
            finally:
                window.close()


if __name__ == "__main__":
    unittest.main()
