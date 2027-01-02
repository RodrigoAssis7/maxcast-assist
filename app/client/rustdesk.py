import os
import re
import stat
import subprocess
import time
from pathlib import Path

from app.client.plataforma import (
    ambiente_rustdesk,
    caminho_rustdesk_padrao,
    diretorio_trabalho_rustdesk,
    eh_windows,
    opcoes_processo_desanexado,
)


class RustDesk:

    # Padrão inicial; a tela de Configurações pode trocar o caminho
    # em tempo de execução com definir_executavel().
    # Linux: fork compilado em ~/Documentos/.../rustdesk.
    # Windows: rustdesk.exe do fork local ou da instalação.
    EXECUTAVEL_PADRAO = caminho_rustdesk_padrao()
    EXECUTAVEL = EXECUTAVEL_PADRAO

    @classmethod
    def definir_executavel(cls, caminho):
        caminho = str(caminho or "").strip()
        cls.EXECUTAVEL = caminho or cls.EXECUTAVEL_PADRAO
        return cls.EXECUTAVEL

    @staticmethod
    def validar_executavel(caminho):
        """(ok, mensagem) para o status da tela de Configurações."""
        caminho = str(caminho or "").strip()
        if not caminho:
            return False, "Informe o caminho do executável do RustDesk."
        arquivo = Path(caminho).expanduser()
        if not arquivo.is_file():
            return False, "Executável não encontrado neste caminho."
        if eh_windows() and arquivo.suffix.lower() != ".exe":
            return False, (
                "No Windows o executável do RustDesk é um arquivo "
                ".exe (ex.: rustdesk.exe)."
            )
        if not os.access(arquivo, os.X_OK):
            return False, "O arquivo existe, mas não tem permissão de execução."
        return True, "Executável encontrado e pronto para conectar."

    @classmethod
    def _diretorio_trabalho(cls):
        return diretorio_trabalho_rustdesk(cls.EXECUTAVEL)

    TIMEOUT = 10
    TIMEOUT_CONSULTA = 3
    _cache_servico = (0.0, None)
    _processo_host = None
    _processo_tray = None
    # Aviso visivel na tela do Cliente quando o codigo aparece
    # mas algo nao pode ser garantido sem administrador (ex.:
    # servico RustDesk ja instalado: o codigo e dele e o
    # aceite por clique pode nao ter sido aplicado ao vivo).
    aviso_host = None

    @classmethod
    def ambiente(cls):
        """Ambiente do RustDesk.

        Inclui as variáveis do IPC já presentes em ``os.environ``
        (``MAXCAST_ASSIST_SOCKET`` no Linux;
        ``MAXCAST_ASSIST_IPC_ADDR``/``MAXCAST_ASSIST_IPC_TOKEN``
        no Windows), porque o servidor IPC as publica ali ao
        subir. Linux ganha ``LD_LIBRARY_PATH``; Windows ganha a
        pasta do .exe no ``PATH`` e nunca ``LD_LIBRARY_PATH``.

        Tambem pede ao fork o preenchimento da aba
        (``MAXCAST_ASSIST_PREENCHER=esticar`` e
        ``MAXCAST_ASSIST_SEM_LISTRA=1``): foto 02/01, cliente
        1024x768 (4:3) numa aba larga deixava margens cinzas
        laterais e a listra branca, porque o RustDesk so tem
        original/adaptive (proporcao mantida = faixa sobrando
        quando a proporcao do cliente difere da aba, e ele nao
        tem como saber a resolucao de todos os clientes). O
        fork com patches/rustdesk-preencher-esticar.patch le
        essas variaveis e estica X/Y independentes (preenche
        ponta a ponta sem cortar, deformacao leve assumida) e
        nao renderiza a listra. Sem o patch, sao ignoradas.
        """
        ambiente = ambiente_rustdesk(cls.EXECUTAVEL)
        ambiente["MAXCAST_ASSIST_PREENCHER"] = "esticar"
        ambiente["MAXCAST_ASSIST_SEM_LISTRA"] = "1"
        return ambiente

    @classmethod
    def garantir_permissao_execucao(cls):
        """Zip/instalador podem perder o +x; corrige sem terminal.

        Foto 02/01: Rodrigo precisou de chmod +x na mão para o
        instalador rodar. O app corrige o próprio embutido.
        """
        arquivo = Path(cls.EXECUTAVEL).expanduser()
        if eh_windows() or not arquivo.is_file():
            return arquivo.is_file()
        if os.access(arquivo, os.X_OK):
            return True
        try:
            arquivo.chmod(arquivo.stat().st_mode
                          | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
            return False
        return os.access(arquivo, os.X_OK)

    @staticmethod
    def _eh_diretorio(caminho):
        """is_dir sem levantar: sem permissao = indisponivel.

        Print Windows 02/01 (head 48a6720): Cliente aberto,
        "Indisponivel", [WinError 5] Acesso negado em
        C:\\Windows\\ServiceProfiles\\LocalService\\AppData\\
        Roaming. Era o is_dir() nessa pasta (perfil do
        servico, sem admin nao le) escapando e derrubando o
        codigo inteiro. Acesso negado aqui e so "esse caminho
        nao esta disponivel": segue para as outras fontes
        (--get-id instalado/embutido, config do usuario), sem
        exigir administrador.
        """
        try:
            return Path(caminho).is_dir()
        except OSError:
            return False

    @staticmethod
    def _eh_arquivo(caminho):
        try:
            return Path(caminho).is_file()
        except OSError:
            return False

    @classmethod
    def pastas_config_rustdesk(cls):
        """Pastas de config que o host pode estar lendo.

        Windows instalado como servico roda como LocalService e
        le ``C:\\Windows\\ServiceProfiles\\LocalService\\AppData\\
        Roaming\\RustDesk\\config`` -- NAO o %APPDATA% do usuario.
        Gravar approve-mode so no usuario era o bug do teste
        02/01: codigo aparecia, mas no outro PC nao chegava nada
        para aceitar (o servico seguia pedindo senha na config
        dele) e o atendente ficava na janela branca de espera.
        """
        pastas = [cls._pasta_config_rustdesk()]
        if eh_windows():
            servico = Path(
                os.environ.get("SystemRoot", r"C:\Windows")
            ) / "ServiceProfiles" / "LocalService" / "AppData" \
                / "Roaming" / "RustDesk" / "config"
            # Sem permissao de leitura (WinError 5 sem admin)
            # a pasta do servico simplesmente nao entra: o
            # codigo vem do --get-id/config do usuario.
            if cls._eh_diretorio(servico.parent.parent):
                pastas.append(servico)
        return pastas

    @classmethod
    def preparar_aceite_por_clique(cls):
        """Cliente aceita a conexão clicando, sem senha digitada.

        Grava em TODAS as pastas de config possiveis (usuario e
        servico do Windows). Pasta sem permissao e ignorada aqui;
        quem garante o aceite no host ja rodando e
        aplicar_opcao_ao_vivo().
        """
        return any(cls.preparar_aceite_detalhado().values())

    @classmethod
    def preparar_aceite_detalhado(cls):
        """{pasta: gravou} -- pasta do servico pode negar sem admin."""
        resultado = {}
        try:
            pastas = cls.pastas_config_rustdesk()
        except OSError:
            pastas = [cls._pasta_config_rustdesk()]
        for pasta in pastas:
            try:
                # approve-mode=click sozinho nao basta se o
                # servico foi parado na interface do RustDesk
                # (stop-service=Y: host nunca registra no
                # rendezvous, nada chega para aceitar) ou se a
                # verificacao ficou restrita. Limpa os tres.
                for chave, valor in (
                        ("approve-mode", "password-click"),
                        ("verification-method",
                         "use-temporary-password"),
                        ("stop-service", "")):
                    cls._definir_opcao_toml(
                        pasta / "RustDesk2.toml", chave,
                        valor, secao="options")
                resultado[str(pasta)] = True
            except Exception:
                resultado[str(pasta)] = False
        return resultado

    @classmethod
    def aplicar_opcao_ao_vivo(cls, chave, valor):
        """Aplica opcao no host JA rodando, via IPC do RustDesk.

        Host desanexado de um teste anterior continua vivo com a
        config antiga em memoria: gravar o arquivo nao muda o
        comportamento dele, e subir outro processo so encaminha
        para o existente. ``--option chave valor`` fala com o
        servidor rodando e aplica na hora.
        """
        try:
            resultado = subprocess.run(
                [cls.EXECUTAVEL, "--option", chave, valor],
                cwd=cls._diretorio_trabalho(),
                capture_output=True, text=True,
                timeout=cls.TIMEOUT, check=False,
                env=cls.ambiente())
            # --option exige RustDesk INSTALADO + administrador
            # (core_main.rs); no embutido/portatil sem admin ele
            # imprime "Installation and administrative
            # privileges required!" e sai com codigo 0. Tratar
            # isso como sucesso era falso positivo: nada era
            # aplicado ao host rodando.
            saida = (resultado.stdout or "") + (
                resultado.stderr or "")
            if "administrative privileges" in saida \
                    or "Installation and" in saida:
                return False
            return resultado.returncode == 0
        except Exception:
            return False

    @classmethod
    def processos_rustdesk(cls):
        """Processos rustdesk vivos: [{pid, args, caminho}].

        Windows via PowerShell/CIM (wmic foi removido); Linux
        via /proc. Sem permissao para ler cmdline de processo
        de outro usuario/servico, args vem vazio -- o pid e o
        caminho ainda provam que existe host.
        """
        processos = []
        try:
            if eh_windows():
                comando = (
                    "Get-CimInstance Win32_Process "
                    "-Filter \"Name='rustdesk.exe'\" | "
                    "ForEach-Object { \"$($_.ProcessId)|"
                    "$($_.SessionId)|$($_.ExecutablePath)|"
                    "$($_.CommandLine)\" }")
                resultado = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     comando],
                    capture_output=True, text=True,
                    timeout=cls.TIMEOUT, check=False)
                for linha in (resultado.stdout or "").splitlines():
                    partes = linha.strip().split("|", 3)
                    if len(partes) == 4 and partes[0].isdigit():
                        processos.append({
                            "pid": int(partes[0]),
                            "sessao": partes[1],
                            "caminho": partes[2],
                            "args": partes[3],
                        })
            else:
                for entrada in Path("/proc").iterdir():
                    if not entrada.name.isdigit():
                        continue
                    try:
                        bruto = (entrada / "cmdline").read_bytes()
                    except OSError:
                        continue
                    args = bruto.replace(
                        b"\x00", b" ").decode(
                        "utf-8", "replace").strip()
                    if "rustdesk" in args.lower():
                        processos.append({
                            "pid": int(entrada.name),
                            "sessao": "",
                            "caminho": args.split(" ")[0],
                            "args": args,
                        })
        except Exception:
            pass
        return processos

    @classmethod
    def servico_windows_estado(cls):
        """RUNNING/STOPPED/.../nao_instalado/None (fora do Windows).

        sc.exe query nao precisa de administrador. E a prova
        confiavel do servico: o processo dele roda como
        SYSTEM/LocalService, sem admin o CommandLine via CIM
        vem vazio e o taskkill responde "Acesso negado"
        (teste 02/01). Tratar isso como host morto era o bug:
        o Cliente nao mostrava codigo nenhum com o servico
        vivo e saudavel.
        """
        if not eh_windows():
            return None
        agora = time.monotonic()
        quando, valor = cls._cache_servico
        if valor is not None and agora - quando < 5:
            return valor
        try:
            resultado = subprocess.run(
                ["sc.exe", "query", "RustDesk"],
                capture_output=True, text=True,
                timeout=cls.TIMEOUT_CONSULTA, check=False)
        except Exception:
            return "desconhecido"
        estado = re.search(r"STATE\s*:\s*\d+\s+(\w+)",
                           resultado.stdout or "")
        valor = estado.group(1).upper() if estado else "nao_instalado"
        cls._cache_servico = (agora, valor)
        return valor

    @classmethod
    def host_rodando(cls):
        """True se ha host vivo: nosso, servico ou --server.

        --tray sozinho NAO e host. Processo na sessao 0 do
        Windows e o servico: args ilegivel sem admin conta
        como host presente, nao como ausencia.
        """
        processo = cls._processo_host
        if processo is not None and processo.poll() is None:
            return True
        if cls.servico_windows_estado() == "RUNNING":
            return True
        for proc in cls.processos_rustdesk():
            args = proc.get("args") or ""
            if "--server" in args or "--service" in args:
                return True
            if eh_windows() and str(proc.get("sessao")) == "0":
                return True
        return False

    @classmethod
    def host_usuario_rodando(cls):
        """True se ha --server na sessao do USUARIO logado.

        Video 02/01 head 4bb827d: Cliente Windows mostrava o
        codigo, atendente conectava e a sessao ficava branca,
        sem nada para aceitar no Windows. Causa: so o servico
        (sessao 0, LocalService) estava rodando e
        garantir_host() nao subia nada ("ja ha host"). Mas quem
        mostra o dialogo de aceite (connection manager) e
        sincroniza a config do usuario com o servico e o
        --server da sessao do usuario -- instalacao oficial do
        RustDesk e servico + --server por usuario. Servico
        sozinho = codigo na tela, pedido nunca aparece,
        atendente na pagina branca de espera.
        """
        processo = cls._processo_host
        if processo is not None and processo.poll() is None:
            return True
        for proc in cls.processos_rustdesk():
            args = proc.get("args") or ""
            if eh_windows() and str(proc.get("sessao")) == "0":
                continue
            # Print a5d40b6: so --tray legivel na sessao 3 e
            # processos sem permissao nas sessoes 0/3, servico
            # nao_instalado. O host portatil e o processo
            # PRINCIPAL (sem args/--noinstall/--cm): core_main
            # sobe start_server em thread quando args vazio.
            # Exigir "--server" tratava esse host como morto e
            # o Cliente ficava Indisponivel. --tray sozinho e
            # --connect (sessao de saida) nao sao host.
            if "--tray" in args or "--connect" in args:
                continue
            if ("--server" in args or "--cm" in args
                    or "--noinstall" in args
                    or not args.strip()
                    or args.strip().lower().endswith(
                        ("rustdesk", "rustdesk.exe"))):
                return True
        return False

    @classmethod
    def _ler_opcoes_config(cls, pasta):
        opcoes = {}
        try:
            texto = (pasta / "RustDesk2.toml").read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            return opcoes
        for chave in ("approve-mode", "verification-method",
                      "stop-service",
                      "custom-rendezvous-server",
                      "relay-server", "api-server"):
            achado = re.search(
                rf"^\s*{re.escape(chave)}\s*=\s*'([^']*)'",
                texto, re.M)
            if achado:
                opcoes[chave] = achado.group(1)
        return opcoes

    @classmethod
    def diagnostico_host(cls):
        """Texto de diagnostico para colar (sem codigo inteiro)."""
        linhas = [
            f"sistema={'windows' if eh_windows() else 'linux'}",
            f"executavel={cls.EXECUTAVEL}",
            "executavel_existe="
            f"{cls._eh_arquivo(Path(cls.EXECUTAVEL).expanduser())}",
            f"host_rodando={cls.host_rodando()}",
            "host_usuario_rodando="
            f"{cls.host_usuario_rodando()}",
        ]
        for proc in cls.processos_rustdesk():
            args = re.sub(r"\b\d{6,12}\b", "***",
                          proc.get("args") or "")
            linhas.append(
                f"processo pid={proc['pid']} "
                f"sessao={proc.get('sessao') or '-'} "
                f"caminho={proc.get('caminho') or '-'} "
                f"args={args or '(sem permissao)'}")
        if eh_windows():
            linhas.append(
                "servico_windows="
                + str(cls.servico_windows_estado()))
        try:
            pastas_diag = cls.pastas_config_rustdesk()
        except OSError:
            pastas_diag = []
        for pasta in pastas_diag:
            opcoes = cls._ler_opcoes_config(pasta)
            linhas.append(
                f"config={pasta} existe={cls._eh_diretorio(pasta)} "
                f"approve-mode={opcoes.get('approve-mode', '-')}"
                " verification-method="
                f"{opcoes.get('verification-method', '-')}"
                f" stop-service={opcoes.get('stop-service', '-')}"
                " rendezvous_proprio="
                f"{bool(opcoes.get('custom-rendezvous-server'))}")
        linhas.append(
            "modo_host=" + ("portatil-principal"
                            if eh_windows() else "server"))
        for pasta in pastas_diag:
            for log in sorted((pasta.parent / "log").glob("*.log"))[-2:] \
                    if cls._eh_diretorio(pasta.parent / "log") else []:
                try:
                    cauda = log.read_text(
                        encoding="utf-8", errors="replace"
                    ).splitlines()[-5:]
                except OSError:
                    continue
                for linha in cauda:
                    linhas.append(
                        "log_rustdesk="
                        + re.sub(r"\b\d{6,12}\b", "***", linha)[:300])
        return "\n".join(linhas)

    @classmethod
    def garantir_host(cls, espera=1.2, dormir=time.sleep):
        """Sobe o host do RustDesk embutido para receber conexão.

        Sem isso o app do cliente só consultava o código e
        ninguém conseguia conectar (e numa máquina limpa o
        --get-id nem tinha ID gerado: tela presa em
        "Preparando a conexão..."). --server é o processo host
        sem a janela principal do RustDesk; o aceite aparece
        para o cliente clicar (approve-mode=click). Se já
        houver host rodando, o novo processo sai rápido e o
        existente continua valendo.
        """
        cls.garantir_permissao_execucao()
        ok, mensagem = cls.validar_executavel(cls.EXECUTAVEL)
        if not ok:
            raise RuntimeError(
                "Não consegui preparar a conexão deste "
                f"computador: {mensagem} Reinstale o Maxcast "
                "Assist pelo pacote completo.")
        cls.aviso_host = None
        gravacao = cls.preparar_aceite_detalhado()
        processo = cls._processo_host
        if processo is not None and processo.poll() is None:
            return processo
        if cls.host_usuario_rodando():
            # Ja ha --server na sessao do usuario (nosso ou de
            # teste anterior): e ele quem mostra o aceite.
            # Reaplica o aceite por clique ao vivo nele.
            cls.aplicar_opcao_ao_vivo("approve-mode", "password-click")
            return cls._processo_host
        # Servico Windows rodando (sessao 0) NAO dispensa o
        # --server do usuario: sem ele nao ha dialogo de
        # aceite nem sincronizacao da config (approve-mode
        # gravado no usuario nunca chega ao servico) -- era
        # o "codigo aparece, nada para aceitar, tela branca"
        # do video 02/01. Sobe o embutido na sessao do usuario
        # mesmo com o servico vivo, como a instalacao oficial.
        # --server e o HOST (start_server: rendezvous, aceite,
        # captura) nos dois sistemas. --tray sozinho NAO sobe
        # host nenhum (core_main.rs: start_tray e retorna) --
        # subir so --tray no Windows era o bug de 02/01: icone
        # na bandeja, codigo na tela, mas nada registrava e
        # nenhum pedido chegava para aceitar. No Windows sobe
        # --server E --tray (icone); o dialogo de aceite e do
        # processo de conexao que o --server abre.
        # Mudanca de estrategia (print a5d40b6): no Windows o
        # --server embutido NAO fica de pe na sessao do usuario
        # (so --tray sobrou, servico nao_instalado, processos
        # sem permissao): ele encaminha/morre disputando o IPC
        # principal com processo existente. O caminho provado
        # do suporte rapido portatil e o processo PRINCIPAL
        # sem instalacao: --noinstall limpa os args e o
        # core_main sobe start_server na sessao do usuario,
        # com janela mostrando codigo + senha temporaria e o
        # dialogo de aceite. Aceite password-click: tecnico
        # entra com a senha temporaria OU cliente clica.
        comando_host = ([cls.EXECUTAVEL, "--noinstall"]
                        if eh_windows()
                        else [cls.EXECUTAVEL, "--server"])
        try:
            cls._processo_host = subprocess.Popen(
                comando_host,
                env=cls.ambiente(),
                cwd=cls._diretorio_trabalho(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **opcoes_processo_desanexado()
            )
        except PermissionError:
            raise RuntimeError(
                "Sem permissão para iniciar a conexão deste "
                "computador. Reinstale o Maxcast Assist.")
        except OSError as erro:
            raise RuntimeError(
                f"Erro ao preparar a conexão: {erro}")
        # Codigo na tela nao prova host aceitavel: --get-id le o
        # arquivo de config mesmo com host morto/velho. Espera o
        # processo recem-subido: se ele sai rapido, ja havia um
        # host rodando (servico oficial ou resto de teste
        # anterior) com a config antiga em memoria -- aplica o
        # aceite por clique AO VIVO nele. Se nem isso der, erro
        # claro em vez de mostrar codigo que ninguem aceita.
        dormir(espera)
        if cls._processo_host.poll() is not None:
            cls._processo_host = None
            # Saiu rapido: ou ja havia host (servico/resto de
            # teste) ou morreu. So vale se um host de verdade
            # (--server/--service) estiver vivo; --option ao
            # vivo sem admin nao aplica nada (ver
            # aplicar_opcao_ao_vivo), entao nao fingir sucesso:
            # a config gravada nas pastas e o que vale, e host
            # antigo com config velha em memoria precisa ser
            # fechado -- erro claro com diagnostico.
            if not cls.host_usuario_rodando():
                raise RuntimeError(
                    "O programa de conexão não ficou rodando "
                    "na sua sessão do Windows (só o serviço "
                    "está de pé, e ele não mostra o pedido "
                    "para aceitar), então nenhum pedido "
                    "chegaria para aceitar. Feche o RustDesk "
                    "(ícone perto do relógio), abra o Maxcast "
                    "Assist de novo e, se continuar, reinicie o "
                    "computador. Diagnóstico:\n"
                    + cls.diagnostico_host())
            cls.aplicar_opcao_ao_vivo("approve-mode", "password-click")
        else:
            cls.aplicar_opcao_ao_vivo("approve-mode", "password-click")
        if eh_windows():
            cls.aviso_host = (
                "Pronto para o suporte: informe o código ao "
                "técnico. Quando ele conectar, clique em "
                "Aceitar ou informe a senha temporária da "
                "janela do RustDesk.")
        if not cls.host_usuario_rodando():
            raise RuntimeError(
                "Não consegui confirmar a conexão pronta neste "
                "computador. Feche e abra o Maxcast Assist de "
                "novo. Diagnóstico:\n"
                + cls.diagnostico_host())
        return cls._processo_host

    @classmethod
    def obter_id_com_espera(cls, tentativas=15, intervalo=2,
                            dormir=time.sleep, prazo=20):
        """Espera o host gerar o código, com prazo total curto.

        Antes: 15 tentativas x (sc + dois --get-id de 10s) =
        minutos em "Preparando..." sem codigo nem erro (print
        Windows 02/01). Agora prazo total: codigo ou erro
        claro com diagnostico em segundos.
        """
        limite = time.monotonic() + prazo
        ultimo = None
        for tentativa in range(max(1, tentativas)):
            try:
                return cls.obter_id()
            except Exception as erro:
                ultimo = erro
                restante = limite - time.monotonic()
                if restante <= 0 or tentativa + 1 >= tentativas:
                    break
                dormir(min(intervalo, restante))
        raise RuntimeError(
            "O código não apareceu em "
            f"{prazo} segundos. Feche e abra o Maxcast "
            "Assist de novo; se continuar, rode o instalador "
            "uma vez como administrador (botão direito) e "
            f"abra de novo. ({ultimo})\nDiagnóstico:\n"
            + cls.diagnostico_host())

    @classmethod
    def _id_da_config(cls, pasta):
        """id gravado em RustDesk.toml da pasta, ou None."""
        try:
            texto = (pasta / "RustDesk.toml").read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            return None
        achado = re.search(
            r"^\s*id\s*=\s*['\"](\d{6,12})['\"]",
            texto, re.M)
        return achado.group(1) if achado else None

    @classmethod
    def _obter_id_executavel(cls, executavel):
        resultado = subprocess.run(
            [str(executavel), "--get-id"],
            cwd=diretorio_trabalho_rustdesk(str(executavel)),
            capture_output=True, text=True,
            timeout=cls.TIMEOUT_CONSULTA, check=False,
            env=cls.ambiente())
        # --get-id pode imprimir avisos junto do numero.
        achado = re.search(r"\b(\d{6,12})\b",
                           resultado.stdout or "")
        identificador = achado.group(1) if achado else ""
        if resultado.returncode == 0 and cls.validar_id(
                identificador):
            return identificador
        detalhe = (resultado.stderr or "").strip()
        if "shared librar" in detalhe or "cannot open" in detalhe:
            raise RuntimeError(
                "Falta uma biblioteca do RustDesk embutido. "
                "Reinstale pelo pacote completo do Maxcast "
                "Assist.")
        raise RuntimeError(
            detalhe or "Falha ao consultar o ID do RustDesk.")

    @classmethod
    def obter_id(cls):
        """Codigo do host que vai receber a conexao.

        Windows com servico RustDesk rodando: o codigo e o
        do SERVICO (config em ServiceProfiles\\LocalService),
        nao o da config do usuario que o --get-id do
        embutido le -- ler so o embutido era o bug de 02/01:
        servico vivo, Cliente sem codigo nenhum na tela.
        Ordem: config do servico, --get-id do instalado,
        config do usuario, --get-id do embutido.
        """
        cls.garantir_permissao_execucao()
        erros = []
        if eh_windows():
            # Config primeiro: leitura de arquivo, sem travar
            # em --get-id encaminhado ao servico (timeout a
            # cada tentativa = preparando infinito). Servico
            # rodando: codigo dele (ultima pasta) primeiro.
            try:
                pastas = cls.pastas_config_rustdesk()
            except OSError:
                pastas = [cls._pasta_config_rustdesk()]
            if cls.servico_windows_estado() == "RUNNING":
                pastas = list(reversed(pastas))
            for pasta in pastas:
                # Config sem permissao (servico, WinError 5)
                # e so uma fonte indisponivel, nao o fim.
                try:
                    identificador = cls._id_da_config(pasta)
                except OSError:
                    identificador = None
                if identificador:
                    return identificador
        if eh_windows() and \
                cls.servico_windows_estado() == "RUNNING":
            for candidato in (
                    Path(os.environ.get(
                        "ProgramFiles", r"C:\Program Files"))
                    / "RustDesk" / "RustDesk.exe",
                    Path(os.environ.get(
                        "ProgramFiles(x86)",
                        r"C:\Program Files (x86)"))
                    / "RustDesk" / "RustDesk.exe"):
                if cls._eh_arquivo(candidato):
                    try:
                        return cls._obter_id_executavel(candidato)
                    except Exception as erro:
                        erros.append(str(erro))
        try:
            return cls._obter_id_executavel(cls.EXECUTAVEL)
        except FileNotFoundError:
            erros.append(
                "RustDesk não está instalado ou não foi "
                "encontrado.")
        except subprocess.TimeoutExpired:
            erros.append("Tempo limite ao consultar o RustDesk.")
        except PermissionError:
            erros.append("Sem permissão para executar o RustDesk.")
        except OSError as erro:
            erros.append(f"Erro ao executar RustDesk: {erro}")
        except RuntimeError as erro:
            erros.append(str(erro))
        if eh_windows():
            try:
                pastas = cls.pastas_config_rustdesk()
            except OSError:
                pastas = [cls._pasta_config_rustdesk()]
            for pasta in pastas:
                try:
                    identificador = cls._id_da_config(pasta)
                except OSError:
                    identificador = None
                if identificador:
                    return identificador
        # Erro so quando TODAS as fontes falharam (config do
        # servico, --get-id instalado, config do usuario,
        # --get-id embutido) -- nunca por uma pasta sem
        # permissao sozinha.
        raise RuntimeError(
            "Não consegui obter o código de nenhuma fonte "
            "(configuração do serviço, RustDesk instalado, "
            "configuração do usuário e RustDesk embutido). "
            + (erros[-1] if erros else
               "Falha ao consultar o ID do RustDesk."))

    @staticmethod
    def validar_id(identificador):
        """Verifica o formato numérico do identificador."""

        if not isinstance(identificador, str):
            return False

        identificador = identificador.strip()

        return bool(re.fullmatch(r"\d{6,12}", identificador))

    @classmethod
    def iniciar(cls):
        """Inicia o RustDesk com o ambiente de integração configurado."""

        if not os.path.isfile(cls.EXECUTAVEL):
            raise RuntimeError(
                f"Executável RustDesk não encontrado: {cls.EXECUTAVEL}"
            )

        if not os.access(cls.EXECUTAVEL, os.X_OK):
            raise RuntimeError("O executável RustDesk não tem permissão.")

        try:
            return subprocess.Popen(
                [cls.EXECUTAVEL],
                env=cls.ambiente(),
                cwd=cls._diretorio_trabalho(),
                **opcoes_processo_desanexado()
            )

        except PermissionError:
            raise RuntimeError("Sem permissão para iniciar o RustDesk.")

        except OSError as erro:
            raise RuntimeError(f"Erro ao iniciar RustDesk: {erro}")

    @staticmethod
    def _pasta_config_rustdesk():
        if eh_windows():
            base = os.environ.get("APPDATA") or str(
                Path.home() / "AppData" / "Roaming")
            return Path(base) / "RustDesk" / "config"
        return Path.home() / ".config" / "rustdesk"

    @staticmethod
    def _definir_opcao_toml(caminho, chave, valor, secao=None):
        """Define chave='valor' preservando o resto do arquivo."""
        try:
            linhas = caminho.read_text(
                encoding="utf-8", errors="replace").splitlines()
        except OSError:
            linhas = []
        nova = f"{chave} = '{valor}'"
        padrao = re.compile(
            rf"^\s*{re.escape(chave)}\s*=")
        secao_atual = None
        for i, linha in enumerate(linhas):
            cab = re.match(r"^\s*\[([^\]]+)\]\s*$", linha)
            if cab:
                secao_atual = cab.group(1).strip()
                continue
            if secao_atual == secao and padrao.match(linha):
                if linha.strip() == nova:
                    return False
                linhas[i] = nova
                break
        else:
            if secao is None:
                # Topo do arquivo, antes de qualquer secao.
                linhas.insert(0, nova)
            else:
                for i, linha in enumerate(linhas):
                    if re.match(
                            rf"^\s*\[{re.escape(secao)}\]\s*$",
                            linha):
                        linhas.insert(i + 1, nova)
                        break
                else:
                    linhas += [f"[{secao}]", nova]
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(
            "\n".join(linhas).rstrip() + "\n", encoding="utf-8")
        return True

    @classmethod
    def garantir_escala_adaptativa(cls, identificador):
        """Forca Scale adaptive antes de conectar.

        Sem isso a imagem remota fica pequena/cortada no meio
        da aba mesmo com a janela ocupando a area inteira
        (teste real 02/01). Grava o padrao global
        (view-style em RustDesk2.toml [options]) e o da
        sessao (view_style no peers/<id>.toml), preservando
        todo o resto. Falha aqui nunca impede a conexao.
        """
        try:
            pasta = cls._pasta_config_rustdesk()
            cls._definir_opcao_toml(
                pasta / "RustDesk2.toml", "view-style",
                "adaptive", secao="options")
            cls._definir_opcao_toml(
                pasta / "peers" / f"{identificador}.toml",
                "view_style", "adaptive")
            # A sessao Flutter le a opcao da sessao pelo mapa
            # [options] do peer (chave com hifen); o campo
            # view_style sozinho e o legado. Gravar os dois.
            cls._definir_opcao_toml(
                pasta / "peers" / f"{identificador}.toml",
                "view-style", "adaptive", secao="options")
            # Barra da sessao recolhida: menos altura roubada
            # da imagem. A chave que o Flutter le e
            # collapse_toolbar (com sublinhado, opcao padrao do
            # usuario); a forma com hifen e a do cliente
            # customizado. Gravar as duas, global e peer --
            # so o hifen nao recolhia nada (foto 02/01).
            for chave in ("collapse_toolbar", "collapse-toolbar"):
                cls._definir_opcao_toml(
                    pasta / "RustDesk2.toml", chave,
                    "Y", secao="options")
                cls._definir_opcao_toml(
                    pasta / "peers" / f"{identificador}.toml",
                    chave, "Y", secao="options")
            # Codec: estatisticas reais 02/01 mostraram AV1 com
            # FPS 0 na sessao -- decodificacao AV1 por software
            # no ThinkPad nao entrega quadro e a aba fica em
            # branco. VP9 decodifica em qualquer maquina.
            for caminho in (
                    pasta / "RustDesk2.toml",
                    pasta / "peers" / f"{identificador}.toml"):
                cls._definir_opcao_toml(
                    caminho, "codec-preference", "vp9",
                    secao="options")
            try:
                from app.client.log_diagnostico import registrar

                registrar(
                    "escala: view-style=adaptive gravado em "
                    f"{pasta}/RustDesk2.toml [options] e no "
                    "peer (view_style + [options] view-style) "
                    "antes de conectar")
            except Exception:
                pass
            return True
        except Exception:
            return False

    @classmethod
    def conectar(cls, identificador):
        """Solicita uma conexão ao RustDesk."""

        if not isinstance(identificador, str):
            raise ValueError("O identificador deve ser um texto.")

        identificador = identificador.strip()

        if not cls.validar_id(identificador):
            raise ValueError("Identificador RustDesk inválido.")

        cls.garantir_permissao_execucao()
        cls.garantir_escala_adaptativa(identificador)
        try:
            processo = subprocess.Popen(
                [cls.EXECUTAVEL, "--connect", identificador],
                env=cls.ambiente(),
                cwd=cls._diretorio_trabalho(),
                **opcoes_processo_desanexado()
            )

            return processo.pid

        except FileNotFoundError:
            raise RuntimeError(
                "RustDesk não está instalado ou não foi encontrado."
            )

        except PermissionError:
            raise RuntimeError("Sem permissão para executar o RustDesk.")

        except OSError as erro:
            raise RuntimeError(f"Erro ao iniciar conexão: {erro}")
