import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from app.data.atendimentos import BancoAtendimentos
from app.ui.atividade import (
    CartaoAtividade,
    SecaoAtividadeRecente,
    detectar_sistema,
    formatar_duracao_curta,
    formatar_tempo_relativo,
)
from app.ui.main import THEMES, MainWindow


AGORA = datetime(2026, 12, 24, 16, 0).astimezone()


def registro(status="finalizado", plataforma="Windows", minutos_atras=52,
             duracao=52 * 60, nome="DESKTOP-PC", peer_id="123456789"):
    fim = AGORA - timedelta(minutes=minutos_atras)
    inicio = fim - timedelta(seconds=duracao)
    return {
        "peer_name": nome,
        "peer_id": peer_id,
        "peer_platform": plataforma,
        "inicio": inicio.isoformat(timespec="seconds"),
        "fim": None if status == "em_andamento" else fim.isoformat(
            timespec="seconds"
        ),
        "duracao_segundos": None if status == "em_andamento" else duracao,
        "status": status,
    }


class TestFormatacaoAtividade(unittest.TestCase):
    def test_detectar_sistema(self):
        self.assertEqual(detectar_sistema("Windows"), "windows")
        self.assertEqual(detectar_sistema("windows 11"), "windows")
        self.assertEqual(detectar_sistema("Linux"), "linux")
        self.assertEqual(detectar_sistema("Linux Mint"), "linux")
        self.assertEqual(detectar_sistema("Darwin"), "macos")
        self.assertEqual(detectar_sistema("macOS"), "macos")
        self.assertEqual(detectar_sistema(""), "desconhecido")
        self.assertEqual(detectar_sistema(None), "desconhecido")

    def test_duracao_curta(self):
        self.assertEqual(formatar_duracao_curta(52 * 60), "52 min")
        self.assertEqual(formatar_duracao_curta(65 * 60), "1 h 05 min")
        self.assertEqual(formatar_duracao_curta(30), "menos de 1 min")
        self.assertEqual(formatar_duracao_curta(None), "menos de 1 min")

    def test_tempo_relativo(self):
        self.assertEqual(
            formatar_tempo_relativo(registro(minutos_atras=0), AGORA),
            "agora",
        )
        self.assertEqual(
            formatar_tempo_relativo(registro(minutos_atras=52), AGORA),
            "52 min atrás",
        )
        self.assertEqual(
            formatar_tempo_relativo(registro(minutos_atras=60), AGORA),
            "1 h atrás",
        )
        ontem = registro(minutos_atras=26 * 60)
        self.assertEqual(formatar_tempo_relativo(ontem, AGORA), "ontem")
        antigo = registro(minutos_atras=30 * 24 * 60)
        self.assertRegex(
            formatar_tempo_relativo(antigo, AGORA), r"^\d{2}/\d{2}/\d{4}$"
        )


class TestCartoesAtividade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def cartao(self, **kwargs):
        return CartaoAtividade(
            registro(**kwargs), THEMES["dark"], agora=AGORA
        )

    def test_card_windows_finalizado(self):
        cartao = self.cartao()
        self.assertEqual(cartao.icone.sistema, "windows")
        self.assertIn("Finalizado", cartao.pill_label.text())
        self.assertEqual(cartao.nome_label.text(), "DESKTOP-PC")
        self.assertEqual(cartao.id_label.text(), "ID: 123456789")
        self.assertIn("52 min", cartao.duracao_label.text())
        self.assertIn("Atendimento concluído", cartao.rodape_label.text())
        self.assertEqual(cartao.relativo_label.text(), "52 min atrás")

    def test_pill_finalizado_verdinha_nos_dois_temas(self):
        for tema in ("dark", "light"):
            cartao = CartaoAtividade(
                registro(), THEMES[tema], agora=AGORA
            )
            estilo = cartao.styleSheet()
            self.assertIn(THEMES[tema]["green"], estilo)
            self.assertIn("rgba(34, 197, 94, 0.13)", estilo)
            self.assertNotIn("rgba(148, 163, 184", estilo)

    def test_card_linux_interrompido(self):
        cartao = self.cartao(
            status="interrompido", plataforma="Linux Mint",
            nome="Linux Mint",
        )
        self.assertEqual(cartao.icone.sistema, "linux")
        self.assertIn("Interrompido", cartao.pill_label.text())
        self.assertIn("Conexão interrompida", cartao.rodape_label.text())

    def test_card_conectado_e_desconhecido(self):
        cartao = self.cartao(
            status="em_andamento", plataforma="", nome="",
            minutos_atras=0,
        )
        self.assertEqual(cartao.icone.sistema, "desconhecido")
        self.assertIn("Conectado", cartao.pill_label.text())
        self.assertEqual(cartao.nome_label.text(), "Cliente sem nome")
        self.assertIn("agora", cartao.horario_label.text())
        self.assertIn("Conexão em andamento", cartao.rodape_label.text())


class TestSecaoAtividade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_limite_de_quatro_cards(self):
        secao = SecaoAtividadeRecente(THEMES["dark"])
        secao.atualizar(
            [registro(peer_id=str(100000000 + i)) for i in range(6)],
            agora=AGORA,
        )
        self.assertEqual(len(secao.cartoes), 4)
        self.assertFalse(secao.vazio_label.isVisible())

    def test_estado_vazio(self):
        secao = SecaoAtividadeRecente(THEMES["dark"])
        secao.show()
        secao.atualizar([], agora=AGORA)
        self.assertEqual(len(secao.cartoes), 0)
        self.assertTrue(secao.vazio_label.isVisible())

    def test_botao_historico_emite_sinal(self):
        secao = SecaoAtividadeRecente(THEMES["dark"])
        chamadas = []
        secao.historico_solicitado.connect(lambda: chamadas.append(True))
        secao.historico_button.click()
        self.assertEqual(chamadas, [True])

    def test_refresh_nao_duplica_cards(self):
        secao = SecaoAtividadeRecente(THEMES["dark"])
        secao.atualizar([registro()], agora=AGORA)
        secao.atualizar([registro(), registro()], agora=AGORA)
        self.assertEqual(len(secao.cartoes), 2)


class TestDashboardAtividade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_dashboard_mostra_cards_e_navega_para_historico(self):
        with tempfile.TemporaryDirectory() as tempdir:
            banco = BancoAtendimentos(Path(tempdir) / "teste.db")
            banco.iniciar_atendimento(
                1, "111111111", "PC-WINDOWS", "Windows"
            )
            banco.finalizar_atendimento(1)
            banco.iniciar_atendimento(
                2, "222222222", "PC-LINUX", "Linux"
            )

            with patch.object(MainWindow, "iniciar_servidor_ipc"):
                window = MainWindow(banco_atendimentos=banco)
            try:
                cartoes = window.activity_section.cartoes
                self.assertEqual(len(cartoes), 2)
                sistemas = {c.icone.sistema for c in cartoes}
                self.assertEqual(sistemas, {"windows", "linux"})

                window.activity_section.historico_button.click()
                self.assertEqual(window.pages.currentIndex(), 3)
            finally:
                window.close()


if __name__ == "__main__":
    unittest.main()
