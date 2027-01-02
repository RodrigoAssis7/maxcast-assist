"""App do cliente em forma de app: host de pé + lançadores.

O ponto central: mostrar o código não basta. Ao abrir, a tela do
cliente precisa deixar o host do RustDesk rodando, senão o
técnico digita o código e a conexão nunca chega.
"""

import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.client.rustdesk import RustDesk

RAIZ = Path(__file__).resolve().parents[1]


class TestGarantirHost(unittest.TestCase):
    def _preparar(self, host_rodando):
        patches = [
            patch("app.client.rustdesk.os.path.isfile",
                  return_value=True),
            patch("app.client.rustdesk.os.access", return_value=True),
            patch.object(RustDesk, "garantir_aceite_por_clique",
                         return_value=True),
            patch.object(RustDesk, "_host_rodando",
                         side_effect=host_rodando),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_host_ja_rodando_nao_sobe_outro(self):
        self._preparar([True])
        with patch("app.client.rustdesk.subprocess.Popen") as popen:
            self.assertEqual(
                RustDesk.garantir_host(espera=0), "ja-rodando")
        popen.assert_not_called()

    def test_sobe_server_sem_janela(self):
        self._preparar([False])
        processo = MagicMock()
        processo.poll.return_value = None
        with patch("app.client.rustdesk.subprocess.Popen",
                   return_value=processo) as popen:
            self.assertEqual(
                RustDesk.garantir_host(espera=0), "server")
        self.assertEqual(
            popen.call_args.args[0],
            [RustDesk.EXECUTAVEL, "--server"],
        )

    def test_server_caiu_abre_janela_como_reserva(self):
        # --server sai na hora, nada de pé; a reserva abre o
        # RustDesk normal e aí o host aparece.
        self._preparar([False, False, True])
        processo = MagicMock()
        processo.poll.return_value = 1
        with patch("app.client.rustdesk.subprocess.Popen",
                   return_value=processo), \
                patch.object(RustDesk, "iniciar") as iniciar:
            self.assertEqual(
                RustDesk.garantir_host(espera=0), "janela")
        iniciar.assert_called_once_with()

    def test_sem_rustdesk_erro_honesto(self):
        with patch("app.client.rustdesk.os.path.isfile",
                   return_value=False):
            with self.assertRaisesRegex(
                    RuntimeError, "não está instalado"):
                RustDesk.garantir_host(espera=0)

    def test_nada_sobe_erro_honesto(self):
        self._preparar([False, False, False])
        processo = MagicMock()
        processo.poll.return_value = 1
        with patch("app.client.rustdesk.subprocess.Popen",
                   return_value=processo), \
                patch.object(RustDesk, "iniciar"):
            with self.assertRaisesRegex(
                    RuntimeError, "pronto para receber"):
                RustDesk.garantir_host(espera=0)


class TestAceitePorClique(unittest.TestCase):
    def _com_config(self, conteudo):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        if conteudo is not None:
            (base / "RustDesk2.toml").write_text(
                conteudo, encoding="utf-8")
        patcher = patch.object(
            RustDesk, "_pasta_config_rustdesk",
            return_value=base)
        patcher.start()
        self.addCleanup(patcher.stop)
        return base

    def test_grava_click_se_nao_existe(self):
        base = self._com_config("[options]\nview-style = 'adaptive'\n")
        self.assertTrue(RustDesk.garantir_aceite_por_clique())
        texto = (base / "RustDesk2.toml").read_text()
        self.assertIn("approve-mode = 'click'", texto)
        # Não apaga o que já estava lá.
        self.assertIn("view-style = 'adaptive'", texto)

    def test_respeita_escolha_existente(self):
        base = self._com_config(
            "[options]\napprove-mode = 'password'\n")
        self.assertFalse(RustDesk.garantir_aceite_por_clique())
        texto = (base / "RustDesk2.toml").read_text()
        self.assertIn("approve-mode = 'password'", texto)
        self.assertNotIn("click", texto)

    def test_sem_arquivo_cria(self):
        base = self._com_config(None)
        self.assertTrue(RustDesk.garantir_aceite_por_clique())
        self.assertIn(
            "approve-mode = 'click'",
            (base / "RustDesk2.toml").read_text(),
        )


class TestConsultaPreparaHost(unittest.TestCase):
    def test_cliente_prepara_host_antes_do_codigo(self):
        from app.ui.consulta_id import ConsultaIDThread

        ordem = []
        with patch("app.ui.consulta_id.RustDesk") as rustdesk:
            rustdesk.garantir_host.side_effect = (
                lambda: ordem.append("host"))
            rustdesk.obter_id.side_effect = (
                lambda: ordem.append("id") or "123456789")
            thread = ConsultaIDThread(preparar_host=True)
            recebidos = []
            thread.sucesso.connect(recebidos.append)
            thread.run()
        self.assertEqual(ordem, ["host", "id"])
        self.assertEqual(recebidos, ["123456789"])

    def test_tecnico_nao_prepara_host(self):
        from app.ui.consulta_id import ConsultaIDThread

        with patch("app.ui.consulta_id.RustDesk") as rustdesk:
            rustdesk.obter_id.return_value = "123456789"
            ConsultaIDThread().run()
        rustdesk.garantir_host.assert_not_called()

    def test_falha_do_host_vira_erro_na_tela(self):
        from app.ui.consulta_id import ConsultaIDThread

        with patch("app.ui.consulta_id.RustDesk") as rustdesk:
            rustdesk.garantir_host.side_effect = RuntimeError(
                "RustDesk não está instalado")
            thread = ConsultaIDThread(preparar_host=True)
            falhas = []
            thread.falha.connect(falhas.append)
            thread.run()
        self.assertEqual(falhas, ["RustDesk não está instalado"])
        rustdesk.obter_id.assert_not_called()


class TestLancadores(unittest.TestCase):
    def test_scripts_linux_sintaxe_valida(self):
        for nome in ("maxcast-assist-cliente.sh",
                     "maxcast-assist-atendente.sh",
                     "instalar-cliente-linux.sh"):
            caminho = RAIZ / "scripts" / nome
            self.assertTrue(caminho.is_file(), nome)
            resultado = subprocess.run(
                ["bash", "-n", str(caminho)],
                capture_output=True, text=True)
            self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def test_lancador_linux_abre_tela_do_cliente(self):
        texto = (RAIZ / "scripts"
                 / "maxcast-assist-cliente.sh").read_text()
        self.assertIn("-m app.ui.cliente", texto)
        self.assertIn(".venv/bin/python", texto)

    def test_instalador_cria_icones_das_duas_telas(self):
        texto = (RAIZ / "scripts"
                 / "instalar-cliente-linux.sh").read_text()
        self.assertIn("Maxcast Assist (Cliente)", texto)
        self.assertIn("Maxcast Assist (Atendente)", texto)
        self.assertIn(".local/share/applications", texto)
        self.assertIn("maxcast-assist-cliente.desktop", texto)
        self.assertIn("maxcast-assist-atendente.desktop", texto)

    def test_bats_windows_abrem_as_duas_telas(self):
        casos = (
            ("Maxcast-Assist-Cliente.bat", "-m app.ui.cliente"),
            ("Maxcast-Assist-Atendente.bat", "-m app.ui.main"),
        )
        for nome, modulo in casos:
            caminho = RAIZ / nome
            self.assertTrue(caminho.is_file(), nome)
            texto = caminho.read_text(
                encoding="utf-8", errors="replace")
            self.assertIn(modulo, texto)
            self.assertIn(r".venv\Scripts\pythonw.exe", texto)

    def test_instalador_windows_prepara_e_cria_atalhos(self):
        texto = (RAIZ / "Instalar-Maxcast-Assist.bat").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("-m venv .venv", texto)
        self.assertIn("pip install -r requirements.txt", texto)
        self.assertIn("criar-atalhos-windows.ps1", texto)
        # Acha Python fora do PATH (instalação padrão do usuário).
        self.assertIn(r"Programs\Python\Python3*", texto)

    def test_atalhos_windows_das_duas_telas(self):
        texto = (RAIZ / "scripts"
                 / "criar-atalhos-windows.ps1").read_text(
                     encoding="utf-8", errors="replace")
        self.assertIn("Maxcast Assist (Atendente)", texto)
        self.assertIn("Maxcast Assist (Cliente)", texto)
        self.assertIn("app.ui.main", texto)
        self.assertIn("app.ui.cliente", texto)

    def test_entradas_executavel_existem(self):
        for nome, modulo in (
                ("entrada_atendente.py", "app.ui.main"),
                ("entrada_cliente.py", "app.ui.cliente")):
            caminho = RAIZ / "packaging" / nome
            self.assertTrue(caminho.is_file(), nome)
            self.assertIn(modulo, caminho.read_text())
        gerador = (RAIZ / "scripts"
                   / "gerar-executaveis-windows.bat").read_text(
                       encoding="utf-8", errors="replace")
        self.assertIn("PyInstaller", gerador)
        self.assertIn("entrada_atendente.py", gerador)
        self.assertIn("entrada_cliente.py", gerador)


if __name__ == "__main__":
    unittest.main()
