import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import csv
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication, QMessageBox

from app.client.autostart import definir_iniciar_com_sistema
from app.client.ipc import EventoIPC
from app.client.rustdesk import RustDesk
from app.data.atendimentos import BancoAtendimentos
from app.data.configuracoes import RETENCOES_HISTORICO, Configuracoes
from app.ui.main import MainWindow


def inserir(banco, connection_id, dias_atras, status, tecnico=""):
    inicio = (
        datetime.now(timezone.utc) - timedelta(days=dias_atras)
    ).isoformat(timespec="seconds")
    with banco._conectar() as conexao:
        conexao.execute(
            """
            INSERT INTO atendimentos (
                connection_id, peer_id, peer_name, peer_platform,
                tecnico, inicio, fim, duracao_segundos, status
            ) VALUES (?, '123456789', 'PC', 'Windows', ?, ?, ?, 60, ?)
            """,
            (connection_id, tecnico, inicio, inicio, status),
        )


def inserir_em(banco, connection_id, inicio, status):
    texto = inicio.isoformat(timespec="seconds")
    with banco._conectar() as conexao:
        conexao.execute(
            """
            INSERT INTO atendimentos (
                connection_id, peer_id, peer_name, peer_platform,
                tecnico, inicio, fim, duracao_segundos, status
            ) VALUES (?, '123456789', 'PC', 'Windows', '', ?, ?, 60, ?)
            """,
            (connection_id, texto, texto, status),
        )


class TestConfiguracoesDados(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.caminho = Path(self.tempdir.name) / "configuracoes.json"

    def tearDown(self):
        self.tempdir.cleanup()

    def test_padroes_e_round_trip(self):
        config = Configuracoes(self.caminho)
        self.assertEqual(config.tema, "escuro")
        self.assertEqual(config.retencao_historico, 90)
        self.assertEqual(config.retencao_dias, 90)
        self.assertTrue(config.avisar_conexao)
        self.assertFalse(config.iniciar_com_sistema)
        self.assertTrue(config.minimizar_para_bandeja)

        config.atualizar(tema="claro", tecnico="Rodrigo",
                         retencao_historico=30, avisar_conexao=False)
        relida = Configuracoes(self.caminho)
        self.assertEqual(relida.tema, "claro")
        self.assertEqual(relida.tecnico, "Rodrigo")
        self.assertEqual(relida.retencao_historico, 30)
        self.assertEqual(relida.retencao_dias, 30)
        self.assertFalse(relida.avisar_conexao)

    def test_arquivo_invalido_usa_padroes(self):
        self.caminho.write_text("{quebrado", encoding="utf-8")
        self.assertEqual(Configuracoes(self.caminho).tema, "escuro")
        self.caminho.write_text(
            json.dumps({"tema": "roxo", "retencao_dias": -5,
                        "tecnico": "Ana"}),
            encoding="utf-8",
        )
        config = Configuracoes(self.caminho)
        self.assertEqual(config.tema, "escuro")
        self.assertEqual(config.retencao_historico, 90)
        self.assertEqual(config.tecnico, "Ana")

    def test_todas_opcoes_retencao_persistem(self):
        for valor, _rotulo in RETENCOES_HISTORICO:
            with self.subTest(valor=valor):
                config = Configuracoes(self.caminho)
                config.atualizar(retencao_historico=valor)
                self.assertEqual(
                    Configuracoes(self.caminho).retencao_historico,
                    valor,
                )
        with self.assertRaises(ValueError):
            Configuracoes(self.caminho).atualizar(
                retencao_historico=45
            )

    def test_migracao_retencao_antiga_para_opcao_mais_proxima(self):
        casos = [
            (1, "diariamente"), (5, "diariamente"), (6, 10),
            (14, 10), (16, 20), (45, 30), (90, 90), (365, 90),
            (0, 90), (-5, 90), ("abc", 90), (None, 90),
        ]
        for antigo, esperado in casos:
            with self.subTest(antigo=antigo):
                self.caminho.write_text(
                    json.dumps({"retencao_dias": antigo}),
                    encoding="utf-8",
                )
                self.assertEqual(
                    Configuracoes(self.caminho).retencao_historico,
                    esperado,
                )
        # A chave nova tem precedência sobre a antiga.
        self.caminho.write_text(
            json.dumps({"retencao_dias": 10,
                        "retencao_historico": "nunca"}),
            encoding="utf-8",
        )
        self.assertEqual(
            Configuracoes(self.caminho).retencao_historico, "nunca"
        )

    def test_valor_invalido_rejeitado(self):
        config = Configuracoes(self.caminho)
        with self.assertRaises(ValueError):
            config.atualizar(tema="roxo")
        with self.assertRaises(KeyError):
            config.atualizar(inexistente=True)


class TestRetencaoExportacao(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.banco = BancoAtendimentos(
            Path(self.tempdir.name) / "teste.db"
        )
        inserir(self.banco, 1, 200, "finalizado", "Rodrigo")
        inserir(self.banco, 2, 200, "interrompido")
        inserir(self.banco, 3, 200, "em_andamento")
        inserir(self.banco, 4, 10, "finalizado")

    def tearDown(self):
        self.tempdir.cleanup()

    def test_retencao_nunca_apaga_ativos(self):
        self.assertEqual(self.banco.contar_antigos(90), 2)
        self.assertEqual(self.banco.apagar_antigos(90), 2)
        restantes = self.banco.listar_atendimentos()
        self.assertEqual(len(restantes), 2)
        self.assertEqual(
            {r["status"] for r in restantes},
            {"em_andamento", "finalizado"},
        )

    def test_nunca_limpar_nao_apaga_nada(self):
        self.assertEqual(self.banco.contar_antigos("nunca"), 0)
        self.assertEqual(self.banco.apagar_antigos("nunca"), 0)
        self.assertEqual(len(self.banco.listar_atendimentos()), 4)

    def test_limpar_diariamente_mantem_so_hoje_e_ativos(self):
        agora = datetime.now().astimezone().replace(
            hour=12, minute=0, second=0, microsecond=0
        )
        inserir_em(self.banco, 10, agora, "finalizado")
        inserir_em(
            self.banco, 11, agora - timedelta(days=1), "finalizado"
        )
        inserir_em(
            self.banco, 12, agora - timedelta(days=1), "interrompido"
        )
        inserir_em(
            self.banco, 13, agora - timedelta(days=30), "em_andamento"
        )
        # No setUp, 3 finalizados/interrompidos também são antigos.
        self.assertEqual(
            self.banco.contar_antigos("diariamente", agora=agora), 5
        )
        self.assertEqual(
            self.banco.apagar_antigos("diariamente", agora=agora), 5
        )
        restantes = self.banco.listar_atendimentos()
        self.assertEqual(
            {r["connection_id"] for r in restantes}, {10, 3, 13}
        )

    def test_exportar_csv_com_bom_e_colunas(self):
        destino = Path(self.tempdir.name) / "historico.csv"
        total = self.banco.exportar_csv(destino)
        self.assertEqual(total, 4)
        bruto = destino.read_bytes()
        self.assertTrue(bruto.startswith(b"\xef\xbb\xbf"))
        linhas = list(csv.reader(
            bruto.decode("utf-8-sig").splitlines(), delimiter=";"
        ))
        self.assertIn("Técnico", linhas[0])
        self.assertIn("Rodrigo", [linha[5] for linha in linhas[1:]])


class TestAutostart(unittest.TestCase):
    def test_linux_cria_e_remove_desktop(self):
        with tempfile.TemporaryDirectory() as pasta:
            definir_iniciar_com_sistema(
                True, comando='"/usr/bin/python" -m app.ui.main',
                diretorio_trabalho="/tmp/projeto",
                plataforma="linux", diretorio_autostart=pasta,
            )
            arquivo = Path(pasta) / "maxcast-assist.desktop"
            self.assertTrue(arquivo.exists())
            conteudo = arquivo.read_text(encoding="utf-8")
            self.assertIn("Exec=", conteudo)
            self.assertIn("Path=/tmp/projeto", conteudo)
            definir_iniciar_com_sistema(
                False, plataforma="linux", diretorio_autostart=pasta,
            )
            self.assertFalse(arquivo.exists())

    def test_windows_usa_chave_run(self):
        winreg = MagicMock()
        winreg.HKEY_CURRENT_USER = object()
        winreg.KEY_SET_VALUE = 2
        winreg.REG_SZ = 1
        definir_iniciar_com_sistema(
            True, comando="python -m app.ui.main",
            plataforma="win32", modulo_winreg=winreg,
        )
        winreg.SetValueEx.assert_called_once()
        self.assertEqual(
            winreg.SetValueEx.call_args.args[1], "MaxcastAssist"
        )
        definir_iniciar_com_sistema(
            False, plataforma="win32", modulo_winreg=winreg,
        )
        winreg.DeleteValue.assert_called_once()

    def test_plataforma_sem_suporte_avisa(self):
        with self.assertRaises(RuntimeError):
            definir_iniciar_com_sistema(True, plataforma="darwin")


class TestConfiguracoesUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        pasta = Path(self.tempdir.name)
        self.banco = BancoAtendimentos(pasta / "teste.db")
        self.config = Configuracoes(pasta / "configuracoes.json")
        self._rustdesk_anterior = RustDesk.EXECUTAVEL
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            self.window = MainWindow(
                banco_atendimentos=self.banco,
                configuracoes=self.config,
            )
        self.pagina = self.window.configuracoes_page

    def tearDown(self):
        self.window._saindo = True
        self.window.close()
        RustDesk.definir_executavel(self._rustdesk_anterior)
        self.tempdir.cleanup()

    def test_tema_claro_escuro_e_sistema(self):
        self.pagina.botoes_tema["claro"].click()
        self.assertEqual(self.window.current_theme, "light")
        self.assertEqual(self.config.tema, "claro")
        self.assertIn("Tema escuro", self.window.theme_button.text())

        self.window.toggle_theme()
        self.assertEqual(self.window.current_theme, "dark")
        self.assertEqual(self.config.tema, "escuro")
        self.assertTrue(self.pagina.botoes_tema["escuro"].isChecked())

        with patch.object(MainWindow, "_tema_do_sistema",
                          return_value="light"):
            self.pagina.botoes_tema["sistema"].click()
        self.assertEqual(self.window.current_theme, "light")
        self.assertEqual(self.config.tema, "sistema")

    def test_tema_persistido_reaplica_ao_abrir(self):
        self.config.atualizar(tema="claro")
        with patch.object(MainWindow, "iniciar_servidor_ipc"):
            outra = MainWindow(
                banco_atendimentos=self.banco,
                configuracoes=Configuracoes(self.config.caminho),
            )
        try:
            self.assertEqual(outra.current_theme, "light")
        finally:
            outra._saindo = True
            outra.close()

    def test_caminho_rustdesk_valida_e_e_usado(self):
        executavel = Path(self.tempdir.name) / "rustdesk"
        executavel.write_text("#!/bin/sh\n", encoding="utf-8")
        executavel.chmod(0o755)
        with patch.object(self.pagina, "consultar_id"):
            self.pagina.campo_rustdesk.setText(str(executavel))
            self.pagina._salvar_caminho_rustdesk()
        self.assertEqual(RustDesk.EXECUTAVEL, str(executavel))
        self.assertEqual(self.config.rustdesk_bin, str(executavel))
        self.assertIn("pronto", self.pagina.status_rustdesk.text())

        with patch.object(self.pagina, "consultar_id"):
            self.pagina.campo_rustdesk.setText("/nao/existe/rustdesk")
            self.pagina._salvar_caminho_rustdesk()
        self.assertIn(
            "não encontrado", self.pagina.status_rustdesk.text()
        )

    def test_id_dispositivo_copiar(self):
        self.pagina._id_recebido("123456789")
        self.assertEqual(
            self.pagina.id_dispositivo_label.text(), "123 456 789"
        )
        self.pagina._copiar_id()
        self.assertEqual(
            QApplication.clipboard().text(), "123456789"
        )

    def test_nome_tecnico_gravado_no_atendimento(self):
        self.pagina.campo_tecnico.setText("Rodrigo")
        self.pagina._salvar_tecnico()
        self.window.processar_evento_ipc(
            EventoIPC("connected", 777, "123456789", "PC", "Windows")
        )
        registro = self.banco.listar_em_andamento()[0]
        self.assertEqual(registro["tecnico"], "Rodrigo")

    def test_combo_retencao_opcoes_e_padrao(self):
        rotulos = [
            self.pagina.campo_retencao.itemText(i)
            for i in range(self.pagina.campo_retencao.count())
        ]
        self.assertEqual(rotulos, [
            "Limpar diariamente", "10 dias", "20 dias", "30 dias",
            "90 dias", "Nunca limpar",
        ])
        self.assertEqual(
            self.pagina.campo_retencao.currentText(), "90 dias"
        )
        self.assertTrue(
            self.pagina.botao_limpar_historico.isEnabled()
        )

    def test_cada_opcao_retencao_persiste_e_aplica(self):
        # Registro de 25 dias: sai em diariamente/10/20, fica no resto.
        for valor in ("diariamente", 10, 20, 30, 90, "nunca"):
            with self.subTest(valor=valor):
                inserir(self.banco, 99, 25, "finalizado")
                indice = self.pagina.campo_retencao.findData(valor)
                self.pagina.campo_retencao.setCurrentIndex(indice)
                self.assertEqual(self.config.retencao_historico, valor)
                self.assertEqual(
                    Configuracoes(self.config.caminho)
                    .retencao_historico,
                    valor,
                )
                restantes = [
                    r for r in self.banco.listar_atendimentos()
                    if r["connection_id"] == 99
                ]
                if valor in ("diariamente", 10, 20):
                    self.assertEqual(restantes, [])
                else:
                    self.assertEqual(len(restantes), 1)
                    with self.banco._conectar() as conexao:
                        conexao.execute(
                            "DELETE FROM atendimentos "
                            "WHERE connection_id = 99"
                        )

    def test_nunca_limpar_desabilita_botao_e_nao_apaga(self):
        inserir(self.banco, 1, 200, "finalizado")
        indice = self.pagina.campo_retencao.findData("nunca")
        self.pagina.campo_retencao.setCurrentIndex(indice)
        self.assertFalse(
            self.pagina.botao_limpar_historico.isEnabled()
        )
        self.assertIn("Nunca limpar", self.pagina.nota_retencao.text())
        self.pagina._limpar_historico()
        self.assertEqual(len(self.banco.listar_atendimentos()), 1)
        self.assertIn("nenhum registro", self.pagina.feedback.text())

    def test_limpar_diariamente_pela_pagina(self):
        agora = datetime.now().astimezone()
        inserir_em(self.banco, 1, agora, "finalizado")
        inserir_em(
            self.banco, 2, agora - timedelta(days=1), "finalizado"
        )
        inserir_em(
            self.banco, 3, agora - timedelta(days=10), "em_andamento"
        )
        indice = self.pagina.campo_retencao.findData("diariamente")
        self.pagina.campo_retencao.setCurrentIndex(indice)
        self.assertIn("só os atendimentos de hoje",
                      self.pagina.nota_retencao.text())
        restantes = self.banco.listar_atendimentos()
        self.assertEqual(
            {r["connection_id"] for r in restantes}, {1, 3}
        )

    def test_limpar_historico_confirma_com_contagem(self):
        inserir(self.banco, 1, 200, "finalizado")
        inserir(self.banco, 2, 200, "em_andamento")
        with patch(
            "app.ui.configuracoes.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ) as pergunta:
            self.pagina._limpar_historico()
        self.assertIn("1 atendimento", pergunta.call_args.args[2])
        restantes = self.banco.listar_atendimentos()
        self.assertEqual(len(restantes), 1)
        self.assertEqual(restantes[0]["status"], "em_andamento")

    def test_limpar_historico_cancelado_nao_apaga(self):
        inserir(self.banco, 1, 200, "finalizado")
        with patch(
            "app.ui.configuracoes.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ):
            self.pagina._limpar_historico()
        self.assertEqual(len(self.banco.listar_atendimentos()), 1)

    def test_exportar_pela_pagina(self):
        inserir(self.banco, 1, 1, "finalizado")
        destino = str(Path(self.tempdir.name) / "saida.csv")
        with patch(
            "app.ui.configuracoes.QFileDialog.getSaveFileName",
            return_value=(destino, "CSV (*.csv)"),
        ):
            self.pagina._exportar_historico()
        self.assertTrue(Path(destino).exists())
        self.assertIn("exportado", self.pagina.feedback.text())

    def test_toggles_persistem(self):
        self.pagina.toggle_avisar.setChecked(False)
        self.pagina.toggle_bandeja.setChecked(False)
        relida = Configuracoes(self.config.caminho)
        self.assertFalse(relida.avisar_conexao)
        self.assertFalse(relida.minimizar_para_bandeja)

    def test_iniciar_com_sistema_aplica_e_reverte_em_erro(self):
        with patch("app.ui.main.definir_iniciar_com_sistema") as aplicar:
            self.pagina.toggle_iniciar.setChecked(True)
        aplicar.assert_called_once_with(True)
        self.assertTrue(self.config.iniciar_com_sistema)

        with patch(
            "app.ui.main.definir_iniciar_com_sistema",
            side_effect=RuntimeError("sem suporte"),
        ):
            self.pagina.toggle_iniciar.setChecked(False)
        # Falhou: config e toggle voltam ao estado anterior.
        self.assertTrue(self.config.iniciar_com_sistema)
        self.assertTrue(self.pagina.toggle_iniciar.isChecked())

    def test_notificacao_respeita_toggle(self):
        bandeja = MagicMock()
        bandeja.isVisible.return_value = True
        self.window.icone_bandeja = bandeja
        evento = EventoIPC("connected", 1, "123456789", "PC", "Windows")
        self.window._notificar_conexao(evento)
        bandeja.showMessage.assert_called_once()
        self.config.atualizar(avisar_conexao=False)
        self.window._notificar_conexao(evento)
        bandeja.showMessage.assert_called_once()

    def test_fechar_minimiza_para_bandeja(self):
        bandeja = MagicMock()
        bandeja.isVisible.return_value = True
        self.window.icone_bandeja = bandeja
        self.window.show()
        self.window.close()
        self.assertTrue(self.window.isHidden())
        bandeja.showMessage.assert_called_once()

    def test_status_servico_real(self):
        self.window.servidor_ipc = None
        self.pagina.atualizar_status_servico()
        self.assertIn("inativo", self.pagina.status_servico.text())
        servidor = MagicMock()
        servidor.ativo = True
        self.window.servidor_ipc = servidor
        self.pagina.atualizar_status_servico()
        self.assertIn("ativo", self.pagina.status_servico.text())
        self.assertNotIn("inativo", self.pagina.status_servico.text())

    def test_verificar_atualizacoes_honesto(self):
        with patch(
            "app.ui.configuracoes.QMessageBox.information"
        ) as info:
            resultado = self.pagina.verificar_atualizacoes()
        self.assertFalse(resultado)
        self.assertIn(
            "servidor de atualizações", info.call_args.args[2]
        )


if __name__ == "__main__":
    unittest.main()
