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


class TestClienteHostEmbutido(unittest.TestCase):
    """Cliente instalado: host sobe, código aparece, aceite clique."""

    def test_garantir_host_sobe_server_e_aceite_clique(self):
        from unittest.mock import MagicMock, patch
        from app.client.rustdesk import RustDesk
        processo = MagicMock()
        processo.poll.return_value = None
        with patch.object(RustDesk, "garantir_permissao_execucao",
                          return_value=True), \
                patch.object(RustDesk, "validar_executavel",
                             return_value=(True, "ok")), \
                patch.object(RustDesk, "preparar_aceite_detalhado",
                             return_value={}) as aceite, \
                patch("app.client.rustdesk.subprocess.Popen",
                      return_value=processo) as popen:
            RustDesk._processo_host = None
            self.assertIs(RustDesk.garantir_host(), processo)
            # Segunda vez reaproveita, não sobe outro host.
            self.assertIs(RustDesk.garantir_host(), processo)
        aceite.assert_called()
        # 1 host + 1 --option ao vivo (run usa Popen por dentro)
        self.assertGreaterEqual(popen.call_count, 1)
        self.assertEqual(popen.call_args_list[0][0][0][1], "--server")
        RustDesk._processo_host = None

    def test_host_sem_embutido_erro_claro(self):
        from unittest.mock import patch
        from app.client.rustdesk import RustDesk
        with patch.object(RustDesk, "garantir_permissao_execucao",
                          return_value=False), \
                patch.object(
                    RustDesk, "validar_executavel",
                    return_value=(False, "não encontrado")):
            with self.assertRaises(RuntimeError) as ctx:
                RustDesk.garantir_host()
        self.assertIn("Reinstale", str(ctx.exception))

    def test_codigo_espera_host_gerar(self):
        from unittest.mock import patch
        from app.client.rustdesk import RustDesk
        with patch.object(
                RustDesk, "obter_id",
                side_effect=[RuntimeError("sem id"), "123456789"]):
            codigo = RustDesk.obter_id_com_espera(
                tentativas=3, intervalo=0, dormir=lambda _: None)
        self.assertEqual(codigo, "123456789")

    def test_aceite_por_clique_grava_approve_mode(self):
        from unittest.mock import patch
        from app.client.rustdesk import RustDesk
        with TemporaryDirectory() as tmp:
            with patch.object(RustDesk, "_pasta_config_rustdesk",
                              return_value=Path(tmp)):
                self.assertTrue(
                    RustDesk.preparar_aceite_por_clique())
            texto = (Path(tmp) / "RustDesk2.toml").read_text()
        self.assertIn("approve-mode = 'password-click'", texto)

    def test_zip_preserva_permissao_execucao(self):
        import zipfile
        gerador = _carregar_gerador()
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            pacote = base / "MaxcastAssist-0.1.0-linux"
            (pacote / "rustdesk").mkdir(parents=True)
            for nome in ("MaxcastAssist-Atendente",
                         "MaxcastAssist-Cliente",
                         "instalar-maxcast-assist.sh"):
                (pacote / nome).write_text("#!/bin/sh\n")
                (pacote / nome).chmod(0o644)
            (pacote / "rustdesk" / "rustdesk").write_text("bin")
            (pacote / "rustdesk" / "rustdesk").chmod(0o644)
            zip_caminho = gerador.compactar(pacote)
            with zipfile.ZipFile(zip_caminho) as z:
                modos = {i.filename: i.external_attr >> 16
                         for i in z.infolist()}
        for nome, modo in modos.items():
            self.assertTrue(modo & 0o111, nome)

    def test_instalador_corrige_permissao_antes_de_exigir(self):
        texto = (RAIZ / "empacotamento"
                 / "instalar-maxcast-assist.sh").read_text()
        self.assertLess(texto.index('chmod +x "$ORIGEM'),
                        texto.index('if [ ! -f "$ORIGEM'))
        self.assertNotIn('[ ! -x "$ORIGEM', texto)


class TestSessaoEmBranco(unittest.TestCase):
    """Video 02/01: sessao abre em branco no ThinkPad."""

    def test_codec_vp9_gravado_global_e_peer(self):
        from unittest.mock import patch
        from app.client.rustdesk import RustDesk
        with TemporaryDirectory() as tmp:
            with patch.object(RustDesk, "_pasta_config_rustdesk",
                              return_value=Path(tmp)):
                self.assertTrue(
                    RustDesk.garantir_escala_adaptativa("123456789"))
            global_ = (Path(tmp) / "RustDesk2.toml").read_text()
            peer = (Path(tmp) / "peers" / "123456789.toml").read_text()
        self.assertIn("codec-preference = 'vp9'", global_)
        self.assertIn("codec-preference = 'vp9'", peer)

    def test_host_windows_sobe_portatil_principal(self):
        # --tray sozinho NAO sobe host (core_main: start_tray
        # e retorna); Windows precisa --server + --tray.
        from unittest.mock import MagicMock, patch
        from app.client.rustdesk import RustDesk
        processo = MagicMock()
        processo.poll.return_value = None
        with patch.object(RustDesk, "garantir_permissao_execucao",
                          return_value=True), \
                patch.object(RustDesk, "validar_executavel",
                             return_value=(True, "ok")), \
                patch.object(RustDesk, "preparar_aceite_detalhado",
                             return_value={}), \
                patch("app.client.rustdesk.eh_windows",
                      return_value=True), \
                patch.object(RustDesk, "host_usuario_rodando",
                             side_effect=[False, True]), \
                patch("app.client.rustdesk.subprocess.Popen",
                      return_value=processo) as popen:
            RustDesk._processo_host = None
            RustDesk.garantir_host()
        argumentos = [c[0][0][1] for c in popen.call_args_list]
        self.assertEqual(argumentos[:1], ["--noinstall"])
        RustDesk._processo_host = None
        RustDesk._processo_tray = None


class TestHostNaoAceita(unittest.TestCase):
    """02/01: codigo na tela, nada para aceitar no outro PC."""

    def _host(self, poll, ao_vivo, rodando=True):
        from unittest.mock import MagicMock, patch
        from app.client.rustdesk import RustDesk
        processo = MagicMock()
        processo.poll.return_value = poll
        patches = [
            patch.object(RustDesk, "garantir_permissao_execucao",
                         return_value=True),
            patch.object(RustDesk, "validar_executavel",
                         return_value=(True, "ok")),
            patch.object(RustDesk, "preparar_aceite_detalhado",
                         return_value={}),
            patch.object(RustDesk, "aplicar_opcao_ao_vivo",
                         return_value=ao_vivo),
            patch.object(RustDesk, "host_usuario_rodando",
                         return_value=rodando),
            patch.object(RustDesk, "diagnostico_host",
                         return_value="host_rodando=False"),
            patch("app.client.rustdesk.subprocess.Popen",
                  return_value=processo),
        ]
        mocks = [p.start() for p in patches]
        vivo = mocks[3]
        self.addCleanup(lambda: [p.stop() for p in patches])
        RustDesk._processo_host = None
        self.addCleanup(
            lambda: setattr(RustDesk, "_processo_host", None))
        return RustDesk, processo, vivo

    def test_host_existente_recebe_aceite_ao_vivo(self):
        # Processo novo sai rapido = ja havia host rodando com
        # config antiga; aceite aplicado ao vivo nele.
        RustDesk, _processo, vivo = self._host(poll=0, ao_vivo=True)
        RustDesk.garantir_host(espera=0, dormir=lambda _: None)
        vivo.assert_called_with("approve-mode", "password-click")

    def test_host_morto_erro_claro_com_diagnostico(self):
        RustDesk, _processo, _vivo = self._host(
            poll=0, ao_vivo=False, rodando=False)
        with self.assertRaises(RuntimeError) as ctx:
            RustDesk.garantir_host(espera=0, dormir=lambda _: None)
        self.assertIn("não ficou rodando", str(ctx.exception))
        self.assertIn("host_rodando=False", str(ctx.exception))

    def test_option_sem_admin_nao_e_sucesso(self):
        # --option sem instalado+admin imprime o aviso e sai 0.
        from unittest.mock import MagicMock, patch
        from app.client.rustdesk import RustDesk
        resultado = MagicMock(
            returncode=0,
            stdout="Installation and administrative "
                   "privileges required!",
            stderr="")
        with patch("app.client.rustdesk.subprocess.run",
                   return_value=resultado):
            self.assertFalse(RustDesk.aplicar_opcao_ao_vivo(
                "approve-mode", "click"))

    def test_instaladores_troca_segura_sem_cp_por_cima(self):
        sh = (RAIZ / "empacotamento"
              / "instalar-maxcast-assist.sh").read_text()
        bat = (RAIZ / "empacotamento"
               / "Instalar-Maxcast-Assist.bat").read_text()
        self.assertNotIn('cp -a "$ORIGEM/." "$DESTINO/"', sh)
        self.assertIn('mv "$DESTINO" "$ANTIGO"', sh)
        self.assertIn('mv "$NOVO" "$DESTINO"', sh)
        self.assertIn("fechar o app antigo", sh.lower())
        self.assertNotIn('robocopy "%ORIGEM%." "%DESTINO%"', bat)
        self.assertIn('ren "%DESTINO%"', bat)
        self.assertIn('ren "%NOVO%"', bat)

    def test_instalador_windows_nunca_deixa_sem_app(self):
        # 02/01: "nao tem app dnv" no ciclo fechar/instalar.
        # O instalador apagava o -antigo logo no comeco (se a
        # troca anterior tinha falhado, era o unico app), nao
        # conferia atalhos/executaveis e dizia "Pronto!" mesmo
        # com o PowerShell falhando.
        bat = (RAIZ / "empacotamento"
               / "Instalar-Maxcast-Assist.bat").read_text()
        # Recuperacao do -antigo antes de qualquer exclusao.
        self.assertIn("restaurando a", bat)
        self.assertIn('set "LEGADO=', bat)
        # Antiga so sai depois de atalhos conferidos: a
        # exclusao do backup vem depois de criar_atalhos.
        self.assertLess(bat.index("call :criar_atalhos"),
                        bat.index('rmdir /s /q "%ANTIGO%"'))
        self.assertNotIn('if exist "%ANTIGO%" rmdir /s /q '
                         '"%ANTIGO%"\nif exist "%NOVO%"', bat)
        # Atalhos conferidos de verdade, com erro propagado.
        self.assertIn("Atalho OK:", bat)
        self.assertIn("ErrorActionPreference='Stop'", bat)
        self.assertIn("atalho nao foi criado", bat)
        # Falha no meio restaura/mantem a anterior e abre o
        # Cliente dela, saindo com erro claro.
        self.assertIn("falha_troca_restaura", bat)
        self.assertIn("versao anterior foi mantida", bat)
        self.assertIn('start "" "%ALVO%\\MaxcastAssist-Cliente.exe"',
                      bat)
        # Sucesso abre o Cliente e aponta a pasta instalada.
        self.assertIn("instalado e conferido", bat)
        self.assertIn('start "" "%DESTINO%\\MaxcastAssist-Cliente.exe"',
                      bat)
        # Instalador dentro da pasta instalada nao troca a
        # propria pasta (matava o .bat no meio).
        self.assertIn("ja_instalado", bat)
        # Fecha so o Maxcast da pasta instalada, sem apagar
        # atalho e sem tocar no servico RustDesk.
        self.assertIn("CloseMainWindow", bat)

    def test_aceite_grava_config_usuario_e_servico(self):
        from unittest.mock import patch
        from app.client.rustdesk import RustDesk
        with TemporaryDirectory() as tmp:
            usuario = Path(tmp) / "usuario"
            servico = Path(tmp) / "servico"
            with patch.object(
                    RustDesk, "pastas_config_rustdesk",
                    return_value=[usuario, servico]):
                self.assertTrue(
                    RustDesk.preparar_aceite_por_clique())
            for pasta in (usuario, servico):
                texto = (pasta / "RustDesk2.toml").read_text()
                self.assertIn("approve-mode = 'password-click'", texto)


class TestServicoWindowsCodigo(unittest.TestCase):
    """02/01 head 5c2ead1: servico vivo, Cliente sem codigo.

    taskkill nos rustdesk.exe deu "Acesso negado" (servico
    SYSTEM/LocalService). Host era dado como morto (cmdline
    ilegivel sem admin) e o --get-id do embutido lia a config
    do usuario, nao a do servico.
    """

    def test_servico_running_e_host_vivo(self):
        from unittest.mock import patch
        from app.client.rustdesk import RustDesk
        RustDesk._processo_host = None
        with patch.object(RustDesk, "servico_windows_estado",
                          return_value="RUNNING"), \
                patch.object(RustDesk, "processos_rustdesk",
                             return_value=[{
                                 "pid": 1, "sessao": "0",
                                 "caminho": "", "args": ""}]):
            self.assertTrue(RustDesk.host_rodando())

    def test_processo_sessao0_sem_args_e_host(self):
        from unittest.mock import patch
        from app.client.rustdesk import RustDesk
        RustDesk._processo_host = None
        with patch("app.client.rustdesk.eh_windows",
                   return_value=True), \
                patch.object(RustDesk, "servico_windows_estado",
                             return_value="desconhecido"), \
                patch.object(RustDesk, "processos_rustdesk",
                             return_value=[{
                                 "pid": 1, "sessao": "0",
                                 "caminho": "", "args": ""}]):
            self.assertTrue(RustDesk.host_rodando())

    def test_codigo_vem_da_config_do_servico(self):
        from unittest.mock import patch
        from app.client.rustdesk import RustDesk
        with TemporaryDirectory() as tmp:
            usuario = Path(tmp) / "usuario"
            servico = Path(tmp) / "servico"
            usuario.mkdir(); servico.mkdir()
            (usuario / "RustDesk.toml").write_text(
                "id = '111111111'\n")
            (servico / "RustDesk.toml").write_text(
                "id = '222222222'\n")
            with patch("app.client.rustdesk.eh_windows",
                       return_value=True), \
                    patch.object(
                        RustDesk, "servico_windows_estado",
                        return_value="RUNNING"), \
                    patch.object(
                        RustDesk, "pastas_config_rustdesk",
                        return_value=[usuario, servico]), \
                    patch.object(
                        RustDesk, "garantir_permissao_execucao",
                        return_value=True):
                self.assertEqual(RustDesk.obter_id(), "222222222")

    def test_servico_sozinho_sobe_portatil_do_usuario(self):
        # Video 02/01 head 4bb827d: codigo no Windows, tela
        # branca no ThinkPad, nada para aceitar. So o servico
        # (sessao 0) rodava; quem mostra o dialogo de aceite
        # e o --server da sessao do usuario, que nunca subia.
        from unittest.mock import MagicMock, patch
        from app.client.rustdesk import RustDesk
        RustDesk._processo_host = None
        processo = MagicMock(); processo.poll.return_value = None
        with patch.object(RustDesk, "garantir_permissao_execucao",
                          return_value=True), \
                patch.object(RustDesk, "validar_executavel",
                             return_value=(True, "ok")), \
                patch.object(RustDesk,
                             "preparar_aceite_detalhado",
                             return_value={}), \
                patch.object(RustDesk, "host_rodando",
                             return_value=True), \
                patch.object(RustDesk, "host_usuario_rodando",
                             side_effect=[False, True]), \
                patch.object(RustDesk, "aplicar_opcao_ao_vivo",
                             return_value=True), \
                patch("app.client.rustdesk.eh_windows",
                      return_value=True), \
                patch("app.client.rustdesk.subprocess.Popen",
                      return_value=processo) as popen:
            RustDesk.garantir_host(espera=0, dormir=lambda _: None)
        argumentos = [c[0][0][1] for c in popen.call_args_list]
        self.assertEqual(argumentos[:1], ["--noinstall"])
        RustDesk._processo_host = None
        RustDesk._processo_tray = None

    def test_host_usuario_ignora_servico_sessao0(self):
        from unittest.mock import patch
        from app.client.rustdesk import RustDesk
        RustDesk._processo_host = None
        with patch("app.client.rustdesk.eh_windows",
                   return_value=True), \
                patch.object(RustDesk, "processos_rustdesk",
                             return_value=[
                                 {"pid": 1, "sessao": "0",
                                  "caminho": "",
                                  "args": "rustdesk --service"},
                                 {"pid": 2, "sessao": "0",
                                  "caminho": "",
                                  "args": "rustdesk --server"}]):
            self.assertFalse(RustDesk.host_usuario_rodando())
            self.assertTrue(RustDesk.host_rodando())

    def test_config_servico_sem_permissao_nao_derruba_codigo(self):
        # Print Windows head 48a6720: Cliente "Indisponivel",
        # [WinError 5] em ServiceProfiles\LocalService\...
        # Roaming. is_dir() sem admin levantava e escapava.
        from unittest.mock import patch
        from pathlib import Path as _P
        from app.client.rustdesk import RustDesk
        original = _P.is_dir

        def is_dir_sem_permissao(self):
            if "ServiceProfiles" in str(self):
                raise PermissionError(
                    5, "Acesso negado", str(self))
            return original(self)

        with TemporaryDirectory() as tmp:
            usuario = Path(tmp) / "usuario"
            usuario.mkdir()
            with patch("app.client.rustdesk.eh_windows",
                       return_value=True), \
                    patch.object(
                        RustDesk, "_pasta_config_rustdesk",
                        return_value=usuario), \
                    patch.object(_P, "is_dir",
                                 is_dir_sem_permissao), \
                    patch.object(
                        RustDesk, "servico_windows_estado",
                        return_value="RUNNING"), \
                    patch.object(RustDesk, "host_rodando",
                                 return_value=True), \
                    patch.object(RustDesk, "processos_rustdesk",
                                 return_value=[]):
                # Pasta do servico indisponivel, sem levantar.
                self.assertEqual(
                    RustDesk.pastas_config_rustdesk(), [usuario])
                # Diagnostico e aceite tambem nao levantam.
                self.assertIn("config=",
                              RustDesk.diagnostico_host())
                RustDesk.preparar_aceite_detalhado()
            # Codigo segue para as outras fontes: config do
            # usuario / --get-id embutido, sem admin.
            (usuario / "RustDesk.toml").write_text(
                "id = '333333333'\n")
            with patch("app.client.rustdesk.eh_windows",
                       return_value=True), \
                    patch.object(
                        RustDesk, "servico_windows_estado",
                        return_value="RUNNING"), \
                    patch.object(
                        RustDesk, "_pasta_config_rustdesk",
                        return_value=usuario), \
                    patch.object(_P, "is_dir",
                                 is_dir_sem_permissao), \
                    patch.object(
                        RustDesk, "garantir_permissao_execucao",
                        return_value=True):
                self.assertEqual(RustDesk.obter_id(),
                                 "333333333")

    def test_instalador_windows_respeita_servico(self):
        bat = (RAIZ / "empacotamento"
               / "Instalar-Maxcast-Assist.bat").read_text()
        self.assertIn("sc.exe query RustDesk", bat)
        self.assertIn("RUNNING", bat)
        self.assertIn("Executar como administrador", bat)
        self.assertNotIn("taskkill /", bat.lower())


def test_obter_id_com_espera_tem_prazo_total(monkeypatch):
    import time as _t
    from app.client.rustdesk import RustDesk
    monkeypatch.setattr(RustDesk, "obter_id",
                        classmethod(lambda cls: (_ for _ in ()).throw(
                            RuntimeError("sem id"))))
    monkeypatch.setattr(RustDesk, "diagnostico_host",
                        classmethod(lambda cls: "diag"))
    inicio = _t.monotonic()
    try:
        RustDesk.obter_id_com_espera(prazo=1, intervalo=0.2)
        raise AssertionError("devia falhar")
    except RuntimeError as erro:
        assert "não apareceu" in str(erro)
    assert _t.monotonic() - inicio < 5


def test_host_usuario_principal_sem_args_e_tray_nao(monkeypatch):
    # Print a5d40b6: so --tray legivel sessao 3, servico
    # nao_instalado, --server nao fica de pe. Host portatil e
    # o processo principal; tray sozinho nao conta.
    from app.client.rustdesk import RustDesk
    monkeypatch.setattr(RustDesk, "_processo_host", None)
    monkeypatch.setattr("app.client.rustdesk.eh_windows", lambda: True)
    monkeypatch.setattr(RustDesk, "processos_rustdesk", classmethod(
        lambda cls: [{"pid": 1, "sessao": "3", "caminho": "",
                      "args": "rustdesk.exe --tray"}]))
    assert not RustDesk.host_usuario_rodando()
    monkeypatch.setattr(RustDesk, "processos_rustdesk", classmethod(
        lambda cls: [{"pid": 2, "sessao": "3", "caminho": "",
                      "args": "rustdesk.exe --noinstall"}]))
    assert RustDesk.host_usuario_rodando()


def test_aceite_password_click_senha_temporaria(tmp_path, monkeypatch):
    from app.client.rustdesk import RustDesk
    monkeypatch.setattr(RustDesk, "_pasta_config_rustdesk",
                        staticmethod(lambda: tmp_path))
    monkeypatch.setattr("app.client.rustdesk.eh_windows", lambda: False)
    assert RustDesk.preparar_aceite_por_clique()
    texto = (tmp_path / "RustDesk2.toml").read_text()
    assert "approve-mode = 'password-click'" in texto
    assert "verification-method = 'use-temporary-password'" in texto
