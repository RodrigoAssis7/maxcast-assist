import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QLabel

from app.client.ipc import EventoIPC
from app.data.atendimentos import BancoAtendimentos
from app.ui.atendimentos import (
    CartaoAtendimento,
    PaginaAtendimentos,
    formatar_cronometro,
    texto_contador,
)
from app.ui.main import THEMES, MainWindow


AGORA = datetime(2026, 12, 24, 16, 28).astimezone()


def registro(connection_id=111, plataforma="Windows 11",
             minutos_atras=52, nome="DESKTOP-PC", peer_id="123456789",
             status="em_andamento"):
    inicio = AGORA - timedelta(minutes=minutos_atras)
    return {
        "connection_id": connection_id,
        "peer_name": nome,
        "peer_id": peer_id,
        "peer_platform": plataforma,
        "inicio": inicio.isoformat(timespec="seconds"),
        "fim": None,
        "duracao_segundos": None,
        "status": status,
    }


class TestPaginaAtendimentos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def pagina(self, registros):
        pagina = PaginaAtendimentos(THEMES["dark"])
        pagina.atualizar(registros, agora=AGORA)
        return pagina

    def test_cards_das_sessoes_ativas(self):
        pagina = self.pagina([
            registro(),
            registro(222, "Linux Mint 22", 24, "Linux Mint",
                     "987654321"),
            registro(333, "macOS", 7, "MacBook Air", "456789123"),
        ])
        self.assertEqual(len(pagina.cartoes), 3)
        self.assertTrue(all(
            isinstance(c, CartaoAtendimento) for c in pagina.cartoes
        ))
        primeiro = pagina.cartoes[0]
        self.assertEqual(primeiro.nome_label.text(), "DESKTOP-PC")
        self.assertIn("123456789", primeiro.sub_label.text())
        self.assertIn("Windows 11", primeiro.sub_label.text())
        self.assertEqual(primeiro.inicio_label.text(), "Início às 15:36")
        self.assertEqual(primeiro.pill_label.text(), "●  Conectado")
        self.assertEqual(primeiro.relativo_label.text(), "há 52 min")
        self.assertEqual(
            pagina.contador_label.text(),
            "●  3 sessões ativas agora",
        )
        self.assertIsNone(pagina.estado_vazio)

    def test_cronometro_avanca_com_o_tempo(self):
        pagina = self.pagina([registro(minutos_atras=52)])
        cartao = pagina.cartoes[0]
        self.assertEqual(cartao.cronometro_label.text(), "00:52:00")
        # Tick de 1 segundo, sem reconstruir o card.
        pagina.atualizar_cronometros(AGORA + timedelta(seconds=1))
        self.assertIs(pagina.cartoes[0], cartao)
        self.assertEqual(cartao.cronometro_label.text(), "00:52:01")
        pagina.atualizar_cronometros(AGORA + timedelta(minutes=8))
        self.assertEqual(cartao.cronometro_label.text(), "01:00:00")
        self.assertEqual(cartao.relativo_label.text(), "há 1 h")

    def test_formatar_cronometro_e_contador(self):
        self.assertEqual(formatar_cronometro(0), "00:00:00")
        self.assertEqual(formatar_cronometro(3725), "01:02:05")
        self.assertEqual(formatar_cronometro(-5), "00:00:00")
        self.assertEqual(texto_contador(0), "●  Nenhuma sessão ativa")
        self.assertEqual(texto_contador(1), "●  1 sessão ativa agora")
        self.assertEqual(texto_contador(2), "●  2 sessões ativas agora")

    def test_contador_singular_na_pagina(self):
        pagina = self.pagina([registro()])
        self.assertEqual(
            pagina.contador_label.text(), "●  1 sessão ativa agora"
        )

    def test_estado_vazio(self):
        pagina = self.pagina([])
        self.assertEqual(pagina.cartoes, [])
        self.assertIsNotNone(pagina.estado_vazio)
        # Sem botão duplicado: "+ Nova conexão" só na barra de abas.
        self.assertFalse(hasattr(pagina, "botao_iniciar_conexao"))
        textos = [
            rotulo.text()
            for rotulo in pagina.estado_vazio.findChildren(QLabel)
        ]
        self.assertTrue(
            any("+ Nova conexão" in texto for texto in textos)
        )
        self.assertEqual(
            pagina.contador_label.text(), "●  Nenhuma sessão ativa"
        )

    def test_sem_botao_nova_conexao_duplicado(self):
        # A única entrada de nova conexão é a aba na barra de
        # sessões; a página não repete o botão.
        pagina = self.pagina([registro()])
        self.assertFalse(hasattr(pagina, "botao_nova_conexao"))
        pagina.atualizar([], agora=AGORA)
        self.assertFalse(hasattr(pagina, "botao_iniciar_conexao"))

    def test_sessao_encerrada_sai_da_lista(self):
        pagina = self.pagina([registro(), registro(222)])
        pagina.atualizar([registro()], agora=AGORA)
        self.assertEqual(len(pagina.cartoes), 1)
        self.assertEqual(pagina.cartoes[0].connection_id, 111)
        # Registro finalizado não entra na tela de ativos.
        pagina.atualizar(
            [registro(status="finalizado")], agora=AGORA
        )
        self.assertEqual(pagina.cartoes, [])
        self.assertIsNotNone(pagina.estado_vazio)

    def test_clique_no_card_seleciona_e_emite_sinal(self):
        pagina = self.pagina([registro(), registro(222)])
        selecionadas = []
        pagina.sessao_selecionada.connect(selecionadas.append)
        pagina.cartoes[1].clicado.emit(222)
        self.assertEqual(selecionadas, [222])
        self.assertFalse(pagina.cartoes[0].selecionado)
        self.assertTrue(pagina.cartoes[1].selecionado)
        # Alternar de volta mantém as duas sessões na lista.
        pagina.cartoes[0].clicado.emit(111)
        self.assertEqual(selecionadas, [222, 111])
        self.assertTrue(pagina.cartoes[0].selecionado)
        self.assertFalse(pagina.cartoes[1].selecionado)
        self.assertEqual(len(pagina.cartoes), 2)

    def test_teclado_seleciona_card(self):
        pagina = self.pagina([registro()])
        selecionadas = []
        pagina.sessao_selecionada.connect(selecionadas.append)
        evento = QKeyEvent(
            QKeyEvent.Type.KeyPress, Qt.Key.Key_Return,
            Qt.KeyboardModifier.NoModifier,
        )
        pagina.cartoes[0].keyPressEvent(evento)
        self.assertEqual(selecionadas, [111])

    def test_tema_claro_e_escuro(self):
        pagina = self.pagina([registro()])
        pagina.atualizar_tema(THEMES["light"])
        self.assertIn(
            THEMES["light"]["green"],
            pagina.cartoes[0].styleSheet(),
        )
        pagina.atualizar_tema(THEMES["dark"])
        self.assertIn(
            THEMES["dark"]["green"],
            pagina.cartoes[0].styleSheet(),
        )


class TestAtendimentosNaJanela(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        caminho = Path(self.tempdir.name) / "teste.db"
        banco = BancoAtendimentos(caminho)
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow(banco_atendimentos=banco)

    def tearDown(self):
        self.window.close()
        self.tempdir.cleanup()

    def conectar(self, connection_id, peer_id="123456789",
                 nome="DESKTOP-PC", plataforma="Windows 11"):
        self.window.processar_evento_ipc(EventoIPC(
            "connected", connection_id, peer_id, nome, plataforma,
        ))

    def test_sem_tabela_e_estado_vazio_inicial(self):
        self.assertFalse(hasattr(self.window, "atendimentos_table"))
        pagina = self.window.atendimentos_page
        self.assertEqual(pagina.cartoes, [])
        self.assertIsNotNone(pagina.estado_vazio)

    def test_aba_nova_conexao_navega(self):
        self.window.show_page(2)
        self.window.barra_sessoes.botao_nova_conexao.click()
        self.assertEqual(self.window.pages.currentIndex(), 1)

    def test_clique_no_card_ativa_aba_sem_desconectar(self):
        self.conectar(111)
        self.conectar(222, "987654321", "Linux Mint", "Linux Mint 22")
        pagina = self.window.atendimentos_page
        self.assertEqual(len(pagina.cartoes), 2)
        self.assertEqual(self.window.barra_sessoes.quantidade(), 2)

        por_id = {c.connection_id: c for c in pagina.cartoes}
        por_id[111].clicado.emit(111)
        self.assertEqual(
            self.window.barra_sessoes.selecionada_id, 111
        )
        self.assertTrue(
            self.window.barra_sessoes.abas[111].selecionada
        )
        self.assertTrue(por_id[111].selecionado)

        # Navegar para a outra conexão mantém as duas ativas.
        por_id[222].clicado.emit(222)
        self.assertEqual(
            self.window.barra_sessoes.selecionada_id, 222
        )
        self.assertFalse(
            self.window.barra_sessoes.abas[111].selecionada
        )
        self.assertEqual(len(pagina.cartoes), 2)
        self.assertEqual(len(self.window.sessoes_ativas), 2)
        self.assertEqual(
            len(self.window.banco_atendimentos.listar_em_andamento()),
            2,
        )

    def test_desconectar_remove_card_e_aba(self):
        self.conectar(111)
        self.conectar(222)
        self.window.processar_evento_ipc(
            EventoIPC("disconnected", 111)
        )
        pagina = self.window.atendimentos_page
        self.assertEqual(len(pagina.cartoes), 1)
        self.assertEqual(pagina.cartoes[0].connection_id, 222)
        self.assertEqual(self.window.barra_sessoes.quantidade(), 1)


if __name__ == "__main__":
    unittest.main()


class TestBarraSessoes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        caminho = Path(self.tempdir.name) / "teste.db"
        banco = BancoAtendimentos(caminho)
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow(banco_atendimentos=banco)

    def tearDown(self):
        self.window.close()
        self.tempdir.cleanup()

    def conectar(self, connection_id, nome="DESKTOP-PC",
                 plataforma="Windows 11"):
        self.window.processar_evento_ipc(EventoIPC(
            "connected", connection_id, str(connection_id), nome,
            plataforma,
        ))

    def test_abas_aparecem_e_somem_com_sessoes(self):
        barra = self.window.barra_sessoes
        self.assertEqual(barra.quantidade(), 0)
        self.conectar(111)
        self.conectar(222, "Linux Mint", "Linux Mint 22")
        self.assertEqual(barra.quantidade(), 2)
        self.assertEqual(
            barra.abas[222].nome_label.text(), "Linux Mint"
        )
        self.window.processar_evento_ipc(
            EventoIPC("disconnected", 222)
        )
        self.assertEqual(barra.quantidade(), 1)
        self.assertNotIn(222, barra.abas)

    def test_clique_na_aba_sincroniza_com_card(self):
        self.conectar(111)
        self.conectar(222, "Linux Mint", "Linux Mint 22")
        barra = self.window.barra_sessoes
        barra.abas[111].clicada.emit(111)
        self.assertEqual(barra.selecionada_id, 111)
        pagina = self.window.atendimentos_page
        por_id = {c.connection_id: c for c in pagina.cartoes}
        self.assertTrue(por_id[111].selecionado)
        self.assertFalse(por_id[222].selecionado)
        # Alternar não desconecta nenhuma.
        barra.abas[222].clicada.emit(222)
        self.assertEqual(len(self.window.sessoes_ativas), 2)
        self.assertTrue(por_id[222].selecionado)

    def test_home_e_nova_conexao_navegam(self):
        barra = self.window.barra_sessoes
        self.window.show_page(2)
        barra.botao_home.click()
        self.assertEqual(self.window.pages.currentIndex(), 0)
        barra.botao_nova_conexao.click()
        self.assertEqual(self.window.pages.currentIndex(), 1)

    def test_selecionada_encerrar_seleciona_outra(self):
        self.conectar(111)
        self.conectar(222)
        barra = self.window.barra_sessoes
        barra.abas[222].clicada.emit(222)
        self.window.processar_evento_ipc(
            EventoIPC("disconnected", 222)
        )
        self.assertEqual(barra.selecionada_id, 111)
        self.window.processar_evento_ipc(
            EventoIPC("disconnected", 111)
        )
        self.assertIsNone(barra.selecionada_id)
        self.assertEqual(barra.quantidade(), 0)

    def test_muitas_abas_nao_quebram_layout(self):
        for i in range(15):
            self.conectar(1000 + i, f"Aparelho número {i} bem longo")
        barra = self.window.barra_sessoes
        self.assertEqual(barra.quantidade(), 15)
        self.window.resize(1050, 680)
        self.window.show()
        self.app.processEvents()
        self.assertLessEqual(barra.width(), self.window.width())
        # Nome longo truncado na aba.
        nome = barra.abas[1014].nome_label.text()
        self.assertLessEqual(len(nome), 18)
        self.assertTrue(nome.endswith("…"))

    def test_barra_visivel_nas_telas_principais_e_tema(self):
        self.conectar(111)
        for indice in range(4):
            self.window.show_page(indice)
            self.assertTrue(
                self.window.barra_sessoes.isVisibleTo(self.window)
            )
        self.window.toggle_theme()
        self.assertIn(
            THEMES["light"]["surface"],
            self.window.barra_sessoes.styleSheet(),
        )
