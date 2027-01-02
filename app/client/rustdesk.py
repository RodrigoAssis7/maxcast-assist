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
    _processo_host = None
    _processo_tray = None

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
            if servico.parent.parent.is_dir():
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
        gravou = False
        for pasta in cls.pastas_config_rustdesk():
            try:
                # approve-mode=click sozinho nao basta se o
                # servico foi parado na interface do RustDesk
                # (stop-service=Y: host nunca registra no
                # rendezvous, nada chega para aceitar) ou se a
                # verificacao ficou restrita. Limpa os tres.
                for chave, valor in (
                        ("approve-mode", "click"),
                        ("verification-method",
                         "use-both-passwords"),
                        ("stop-service", "")):
                    cls._definir_opcao_toml(
                        pasta / "RustDesk2.toml", chave,
                        valor, secao="options")
                gravou = True
            except Exception:
                continue
        return gravou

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
    def host_rodando(cls):
        """True se ha processo host (--server/--service) vivo.

        --tray sozinho NAO e host: no core_main.rs ele so
        chama start_tray() e retorna, sem start_server. Era
        esse o bug: Windows subia so o icone, nenhum host
        registrava no rendezvous e nada chegava para aceitar.
        """
        processo = cls._processo_host
        if processo is not None and processo.poll() is None:
            return True
        for proc in cls.processos_rustdesk():
            args = proc.get("args") or ""
            if "--server" in args or "--service" in args:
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
            f"{Path(cls.EXECUTAVEL).expanduser().is_file()}",
            f"host_rodando={cls.host_rodando()}",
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
            try:
                servico = subprocess.run(
                    ["sc.exe", "query", "RustDesk"],
                    capture_output=True, text=True,
                    timeout=cls.TIMEOUT, check=False)
                estado = re.search(
                    r"STATE\s*:\s*\d+\s+(\w+)",
                    servico.stdout or "")
                linhas.append(
                    "servico_windows="
                    + (estado.group(1) if estado
                       else "nao_instalado"))
            except Exception:
                linhas.append("servico_windows=?")
        for pasta in cls.pastas_config_rustdesk():
            opcoes = cls._ler_opcoes_config(pasta)
            linhas.append(
                f"config={pasta} existe={pasta.is_dir()} "
                f"approve-mode={opcoes.get('approve-mode', '-')}"
                " verification-method="
                f"{opcoes.get('verification-method', '-')}"
                f" stop-service={opcoes.get('stop-service', '-')}"
                " rendezvous_proprio="
                f"{bool(opcoes.get('custom-rendezvous-server'))}")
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
        cls.preparar_aceite_por_clique()
        processo = cls._processo_host
        if processo is not None and processo.poll() is None:
            return processo
        # --server e o HOST (start_server: rendezvous, aceite,
        # captura) nos dois sistemas. --tray sozinho NAO sobe
        # host nenhum (core_main.rs: start_tray e retorna) --
        # subir so --tray no Windows era o bug de 02/01: icone
        # na bandeja, codigo na tela, mas nada registrava e
        # nenhum pedido chegava para aceitar. No Windows sobe
        # --server E --tray (icone); o dialogo de aceite e do
        # processo de conexao que o --server abre.
        try:
            cls._processo_host = subprocess.Popen(
                [cls.EXECUTAVEL, "--server"],
                env=cls.ambiente(),
                cwd=cls._diretorio_trabalho(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **opcoes_processo_desanexado()
            )
            if eh_windows():
                try:
                    cls._processo_tray = subprocess.Popen(
                        [cls.EXECUTAVEL, "--tray"],
                        env=cls.ambiente(),
                        cwd=cls._diretorio_trabalho(),
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        **opcoes_processo_desanexado()
                    )
                except OSError:
                    cls._processo_tray = None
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
            if not cls.host_rodando():
                raise RuntimeError(
                    "O programa de conexão não ficou rodando "
                    "neste computador, então nenhum pedido "
                    "chegaria para aceitar. Feche o RustDesk "
                    "(ícone perto do relógio), abra o Maxcast "
                    "Assist de novo e, se continuar, reinicie o "
                    "computador. Diagnóstico:\n"
                    + cls.diagnostico_host())
            cls.aplicar_opcao_ao_vivo("approve-mode", "click")
        else:
            cls.aplicar_opcao_ao_vivo("approve-mode", "click")
        if not cls.host_rodando():
            raise RuntimeError(
                "Não consegui confirmar a conexão pronta neste "
                "computador. Feche e abra o Maxcast Assist de "
                "novo. Diagnóstico:\n"
                + cls.diagnostico_host())
        return cls._processo_host

    @classmethod
    def obter_id_com_espera(cls, tentativas=15, intervalo=2,
                            dormir=time.sleep):
        """Espera o host gerar o código na primeira abertura."""
        ultimo = None
        for tentativa in range(max(1, tentativas)):
            try:
                return cls.obter_id()
            except RuntimeError as erro:
                ultimo = erro
                if tentativa + 1 < tentativas:
                    dormir(intervalo)
        raise RuntimeError(
            "O código não apareceu. Feche e abra o Maxcast "
            f"Assist de novo. ({ultimo})")

    @classmethod
    def obter_id(cls):
        """Obtém o identificador local do RustDesk."""

        cls.garantir_permissao_execucao()
        try:
            resultado = subprocess.run(
                [cls.EXECUTAVEL, "--get-id"],
                cwd=cls._diretorio_trabalho(),
                capture_output=True,
                text=True,
                timeout=cls.TIMEOUT,
                check=False,
                env=cls.ambiente()
            )

            if resultado.returncode != 0:
                detalhe = (resultado.stderr or "").strip()
                if "shared librar" in detalhe or \
                        "cannot open" in detalhe:
                    raise RuntimeError(
                        "Falta uma biblioteca do RustDesk "
                        "embutido. Reinstale pelo pacote "
                        "completo do Maxcast Assist.")
                raise RuntimeError(
                    detalhe or "Falha ao consultar o ID do RustDesk."
                )

            identificador = resultado.stdout.strip()

            if not cls.validar_id(identificador):
                raise RuntimeError(
                    "O RustDesk retornou um identificador inválido."
                )

            return identificador

        except FileNotFoundError:
            raise RuntimeError(
                "RustDesk não está instalado ou não foi encontrado."
            )

        except subprocess.TimeoutExpired:
            raise RuntimeError("Tempo limite ao consultar o RustDesk.")

        except PermissionError:
            raise RuntimeError("Sem permissão para executar o RustDesk.")

        except OSError as erro:
            raise RuntimeError(f"Erro ao executar RustDesk: {erro}")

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
