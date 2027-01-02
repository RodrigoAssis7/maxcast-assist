"""Forma de app + download único com RustDesk embutido.

Pedido 02/01/2027: baixar só o Maxcast Assist, RustDesk já
dentro, atendente e cliente como aplicativos com atalhos de
dois cliques, sem terminal/Python para o usuário final.
"""

import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.client.autostart import comando_padrao
from app.client.plataforma import (
    caminho_rustdesk_embutido,
    caminho_rustdesk_padrao,
    diretorio_aplicativo,
    diretorio_trabalho_rustdesk,
)

RAIZ = Path(__file__).resolve().parents[1]


def _carregar_gerador():
    spec = importlib.util.spec_from_file_location(
        "gerar_pacote", RAIZ / "empacotamento" / "gerar_pacote.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class TestRustDeskEmbutido(unittest.TestCase):
    def test_embutido_eh_procurado_primeiro_linux(self):
        caminho = caminho_rustdesk_padrao(
            env={}, sistema="linux", home=Path("/home/rodrigo"),
            existe=lambda p: True,
            pasta_app=Path("/opt/maxcast-assist"))
        self.assertEqual(
            caminho, "/opt/maxcast-assist/rustdesk/rustdesk")

    def test_embutido_eh_procurado_primeiro_windows(self):
        caminho = caminho_rustdesk_padrao(
            env={}, sistema="win32", home=Path(r"C:\Users\rodrigo"),
            existe=lambda p: True,
            pasta_app=Path(r"C:\MaxcastAssist"))
        self.assertTrue(caminho.endswith("rustdesk.exe"))
        self.assertIn("MaxcastAssist", caminho)
        self.assertNotIn("rustdesk-source", caminho)

    def test_env_forcado_vence_embutido(self):
        caminho = caminho_rustdesk_padrao(
            env={"MAXCAST_RUSTDESK_BIN": "/outro/rustdesk"},
            sistema="linux", existe=lambda p: True,
            pasta_app=Path("/opt/maxcast-assist"))
        self.assertEqual(caminho, "/outro/rustdesk")

    def test_sem_embutido_cai_para_fork_linux(self):
        caminho = caminho_rustdesk_padrao(
            env={}, sistema="linux", home=Path("/home/rodrigo"),
            existe=lambda p: "rustdesk-source" in str(p),
            pasta_app=Path("/opt/maxcast-assist"))
        self.assertIn("target/release/rustdesk", caminho)

    def test_sem_nada_aponta_para_o_embutido_esperado(self):
        caminho = caminho_rustdesk_padrao(
            env={}, sistema="linux", home=Path("/home/rodrigo"),
            existe=lambda p: False,
            pasta_app=Path("/opt/maxcast-assist"))
        self.assertEqual(
            caminho, "/opt/maxcast-assist/rustdesk/rustdesk")

    def test_caminho_embutido_ausente_eh_none(self):
        self.assertIsNone(caminho_rustdesk_embutido(
            sistema="linux", pasta_app=Path("/opt/x"),
            existe=lambda p: False))

    def test_diretorio_aplicativo_congelado_eh_pasta_do_exe(self):
        pasta = diretorio_aplicativo(
            env={}, executavel="/opt/maxcast/MaxcastAssist-Cliente",
            congelado=True)
        self.assertEqual(pasta, Path("/opt/maxcast"))

    def test_diretorio_aplicativo_env_forca(self):
        pasta = diretorio_aplicativo(
            env={"MAXCAST_ASSIST_HOME": "/tmp/pacote"})
        self.assertEqual(pasta, Path("/tmp/pacote"))

    def test_cwd_embutido_eh_pasta_do_binario(self):
        cwd = diretorio_trabalho_rustdesk(
            "/opt/maxcast-assist/rustdesk/rustdesk", sistema="linux")
        self.assertEqual(cwd, "/opt/maxcast-assist/rustdesk")

    def test_cwd_fork_preservado(self):
        cwd = diretorio_trabalho_rustdesk(
            "/home/rodrigo/Documentos/rustdesk-source/rustdesk"
            "/target/release/rustdesk", sistema="linux")
        self.assertEqual(
            cwd,
            "/home/rodrigo/Documentos/rustdesk-source/rustdesk")


class TestAutostartComoApp(unittest.TestCase):
    def test_congelado_atendente_sem_python(self):
        comando, pasta = comando_padrao(
            "app.ui.main",
            executavel="/opt/maxcast/MaxcastAssist-Atendente",
            congelado=True)
        self.assertEqual(
            comando, '"/opt/maxcast/MaxcastAssist-Atendente"')
        self.assertNotIn("-m", comando)
        self.assertEqual(pasta, "/opt/maxcast")

    def test_congelado_cliente_aponta_exe_irmao(self):
        comando, _ = comando_padrao(
            "app.ui.cliente",
            executavel=r"C:\MaxcastAssist\MaxcastAssist-Atendente.exe",
            congelado=True)
        self.assertIn("MaxcastAssist-Cliente.exe", comando)
        self.assertNotIn("-m", comando)


class TestMontarPacoteUnico(unittest.TestCase):
    def test_pacote_com_tudo_dentro(self):
        gerador = _carregar_gerador()
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            rustdesk = tmp / "rustdesk"
            rustdesk.write_bytes(b"binario-fake")
            executaveis = {}
            for nome in gerador.APPS:
                exe = tmp / nome
                exe.write_bytes(b"app-fake")
                executaveis[nome] = exe
            pacote = gerador.montar_pacote(
                tmp / "MaxcastAssist-teste", rustdesk, executaveis)
            self.assertTrue(
                (pacote / "MaxcastAssist-Atendente").is_file())
            self.assertTrue(
                (pacote / "MaxcastAssist-Cliente").is_file())
            self.assertTrue(
                (pacote / "rustdesk" / "rustdesk").is_file())
            self.assertTrue(
                (pacote / "Instalar-Maxcast-Assist.bat").is_file())
            self.assertTrue(
                (pacote / "instalar-maxcast-assist.sh").is_file())
            self.assertTrue(
                (pacote / "licencas" / "RUSTDESK-AGPL.md").is_file())
            self.assertIn(
                "download único",
                (pacote / "LEIA-ME.txt").read_text(encoding="utf-8"))
            zip_caminho = gerador.compactar(pacote)
            self.assertTrue(zip_caminho.is_file())

    def test_sem_rustdesk_compilado_para_e_avisa(self):
        gerador = _carregar_gerador()
        with TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                gerador.montar_pacote(
                    Path(tmp) / "pacote",
                    Path(tmp) / "rustdesk.exe", {})


class TestInstaladoresEDocumentacao(unittest.TestCase):
    def _ler(self, relativo):
        return (RAIZ / relativo).read_text(encoding="utf-8")

    def test_instalador_windows_atalhos_e_embutido(self):
        bat = self._ler("empacotamento/Instalar-Maxcast-Assist.bat")
        self.assertIn(r"rustdesk\rustdesk.exe", bat)
        self.assertIn("Maxcast Assist (Atendente)", bat)
        self.assertIn("Maxcast Assist (Cliente)", bat)
        self.assertIn(r"Programs\MaxcastAssist", bat)

    def test_instalador_linux_atalhos_e_embutido(self):
        sh = self._ler("empacotamento/instalar-maxcast-assist.sh")
        self.assertIn("rustdesk/rustdesk", sh)
        self.assertIn("Maxcast Assist (Atendente)", sh)
        self.assertIn("Maxcast Assist (Cliente)", sh)
        self.assertIn(".local/opt/maxcast-assist", sh)

    def test_spec_gera_os_dois_apps_sem_terminal(self):
        spec = self._ler("empacotamento/maxcast-assist.spec")
        self.assertIn("MaxcastAssist-Atendente", spec)
        self.assertIn("MaxcastAssist-Cliente", spec)
        self.assertIn("console=False", spec)

    def test_licenca_agpl_registrada(self):
        licenca = self._ler("licencas/RUSTDESK-AGPL.md")
        self.assertIn("AGPL-3.0", licenca)
        self.assertIn("patches/", licenca)

    def test_documentacao_honesta_do_que_falta(self):
        doc = self._ler("docs/PACOTE.md")
        self.assertIn("download único", doc)
        self.assertIn("rustdesk.exe", doc)
        self.assertIn("ainda falta compilar", doc)


if __name__ == "__main__":
    unittest.main()
