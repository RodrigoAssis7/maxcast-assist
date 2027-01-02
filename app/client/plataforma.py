"""Diferenças de sistema operacional, num lugar só.

Linux continua exatamente como era (dados em
``~/.local/share/maxcast-assist``, RustDesk do fork compilado,
``LD_LIBRARY_PATH``, ``start_new_session``). Windows usa
``%LOCALAPPDATA%\\MaxcastAssist``, ``rustdesk.exe``, ``PATH`` e
``creationflags`` — nunca opções exclusivas de POSIX.

Todas as funções aceitam ``sistema``/``env``/``home`` para os
testes simularem o outro sistema sem tocar na máquina real.
"""

import os
import sys
from pathlib import Path, PureWindowsPath


def eh_windows(sistema=None):
    sistema = sys.platform if sistema is None else sistema
    return str(sistema).lower().startswith("win")


def diretorio_dados_padrao(env=None, sistema=None, home=None):
    """Pasta de dados do app (banco, configurações, log, lock)."""
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)
    if eh_windows(sistema):
        base = str(env.get("LOCALAPPDATA") or "").strip()
        raiz = Path(base) if base else home / "AppData" / "Local"
        return raiz / "MaxcastAssist"
    base = str(env.get("XDG_DATA_HOME") or "").strip()
    raiz = Path(base) if base else home / ".local" / "share"
    return raiz / "maxcast-assist"


def diretorio_aplicativo(env=None, executavel=None, congelado=None):
    """Pasta do aplicativo instalado (download único).

    No pacote final (PyInstaller) é a pasta do executável do
    Maxcast Assist; rodando do código-fonte, é a raiz do projeto.
    ``MAXCAST_ASSIST_HOME`` força a pasta (testes/instaladores).
    """
    env = os.environ if env is None else env
    forcado = str(env.get("MAXCAST_ASSIST_HOME") or "").strip()
    if forcado:
        return Path(forcado).expanduser()
    if congelado is None:
        congelado = bool(getattr(sys, "frozen", False))
    if congelado:
        exe = executavel or sys.executable
        return Path(str(exe)).expanduser().resolve().parent
    return Path(__file__).resolve().parents[2]


def candidatos_rustdesk_embutido(env=None, sistema=None,
                                 pasta_app=None):
    """RustDesk que vem DENTRO do download do Maxcast Assist.

    Estrutura do pacote único::

        MaxcastAssist/
          MaxcastAssist-Atendente(.exe)
          MaxcastAssist-Cliente(.exe)
          rustdesk/rustdesk(.exe)   <- embutido, procurado primeiro
    """
    nome = "rustdesk.exe" if eh_windows(sistema) else "rustdesk"
    base = (Path(pasta_app) if pasta_app is not None
            else diretorio_aplicativo(env=env))
    return [base / "rustdesk" / nome, base / nome]


def caminho_rustdesk_embutido(env=None, sistema=None, pasta_app=None,
                              existe=None):
    """Caminho do RustDesk embutido, se ele estiver no pacote."""
    existe = (lambda p: Path(p).is_file()) if existe is None else existe
    for candidato in candidatos_rustdesk_embutido(
            env=env, sistema=sistema, pasta_app=pasta_app):
        if existe(candidato):
            return str(candidato)
    return None


def _candidatos_rustdesk_windows(env, home):
    candidatos = []
    # Fork compilado na máquina de desenvolvimento (mesma
    # estrutura de pastas do Linux, com .exe).
    candidatos.append(
        home / "Documentos" / "rustdesk-source" / "rustdesk"
        / "target" / "release" / "rustdesk.exe"
    )
    local = str(env.get("LOCALAPPDATA") or "").strip()
    if local:
        candidatos.append(
            Path(local) / "Programs" / "RustDesk" / "rustdesk.exe"
        )
    for variavel in ("ProgramFiles", "ProgramFiles(x86)"):
        base = str(env.get(variavel) or "").strip()
        if base:
            candidatos.append(Path(base) / "RustDesk" / "rustdesk.exe")
    return candidatos


def caminho_rustdesk_padrao(env=None, sistema=None, home=None,
                            existe=None, pasta_app=None):
    """Executável inicial; a tela de Configurações pode trocar.

    Ordem: ``MAXCAST_RUSTDESK_BIN`` (forçado) > RustDesk
    **embutido no pacote** (``rustdesk/rustdesk[.exe]`` ao lado
    do app — download único, sem instalar nada separado) >
    fork local/instalação do sistema. Sem nenhum existente,
    devolve o caminho esperado do embutido, para a tela de
    Configurações mostrar onde ele deveria estar.
    """
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)
    forcado = str(env.get("MAXCAST_RUSTDESK_BIN") or "").strip()
    if forcado:
        return forcado
    existe = (lambda p: Path(p).is_file()) if existe is None else existe
    embutido = caminho_rustdesk_embutido(
        env=env, sistema=sistema, pasta_app=pasta_app, existe=existe)
    if embutido:
        return embutido
    if eh_windows(sistema):
        candidatos = _candidatos_rustdesk_windows(env, home)
        for candidato in candidatos:
            if existe(candidato):
                return str(candidato)
    else:
        fork = (home / "Documentos" / "rustdesk-source" / "rustdesk"
                / "target" / "release" / "rustdesk")
        if existe(fork):
            return str(fork)
    return str(candidatos_rustdesk_embutido(
        env=env, sistema=sistema, pasta_app=pasta_app)[0])


def _sem_pastas_pyinstaller(caminhos, separador):
    """Tira pastas temporarias do PyInstaller (_MEIxxxx).

    Video 02/01: cliente Windows mostrando o codigo, atendente
    no ThinkPad conectando e a sessao abrindo em branco
    (retangulo branco na aba). O atendente agora roda do
    pacote (PyInstaller), que injeta LD_LIBRARY_PATH/PATH com
    a pasta temporaria _MEI dele; repassar isso ao RustDesk
    embutido faz ele carregar biblioteca do pacote (Qt/ffmpeg
    de outra versao) em vez das dele -- janela abre, sessao
    nao pinta. Rodando via python -m nao havia _MEI e pintava.
    """
    return [
        p for p in caminhos
        if p and not any(
            parte.startswith("_MEI")
            for parte in p.replace("\\", "/").split("/"))
    ]


def ambiente_rustdesk(executavel, env=None, sistema=None):
    """Ambiente do processo RustDesk.

    Linux: ``LD_LIBRARY_PATH`` com a pasta do binário (como
    sempre). Windows: a pasta do ``.exe`` entra na frente do
    ``PATH`` (DLLs ao lado do executável) e ``LD_LIBRARY_PATH``
    não é configurado nem repassado. Nos dois, o ambiente do
    pacote PyInstaller (pastas _MEI, variaveis _PYI/_MEIPASS)
    nunca vaza para o RustDesk: sessao em branco no teste real.
    """
    ambiente = dict(os.environ if env is None else env)
    for chave in list(ambiente):
        if chave.startswith("_PYI") or chave == "_MEIPASS":
            ambiente.pop(chave, None)
    if eh_windows(sistema):
        diretorio = str(PureWindowsPath(str(executavel)).parent)
        ambiente.pop("LD_LIBRARY_PATH", None)
        ambiente.pop("LD_LIBRARY_PATH_ORIG", None)
        atual = ambiente.get("PATH", "")
        partes = _sem_pastas_pyinstaller(
            atual.split(";"), ";")
        if diretorio not in partes:
            partes.insert(0, diretorio)
        ambiente["PATH"] = ";".join(partes)
        return ambiente
    diretorio = str(Path(str(executavel)).expanduser().resolve().parent)
    # PyInstaller guarda o LD_LIBRARY_PATH original aqui.
    bibliotecas = ambiente.pop(
        "LD_LIBRARY_PATH_ORIG",
        ambiente.get("LD_LIBRARY_PATH", ""))
    caminhos = [diretorio] + [
        p for p in _sem_pastas_pyinstaller(
            bibliotecas.split(os.pathsep), os.pathsep)
        if p != diretorio]
    ambiente["LD_LIBRARY_PATH"] = os.pathsep.join(caminhos)
    return ambiente


# Valores numéricos do Windows (subprocess só expõe as constantes
# rodando no Windows; os números são estáveis da API Win32).
CREATE_NEW_PROCESS_GROUP = 0x00000200
DETACHED_PROCESS = 0x00000008


def opcoes_processo_desanexado(sistema=None):
    """kwargs do Popen para o RustDesk sobreviver ao Maxcast.

    Linux: ``start_new_session`` (como sempre). Windows: processo
    desanexado em novo grupo, sem ``start_new_session`` (opção
    exclusiva de POSIX, que o Windows rejeita).
    """
    if eh_windows(sistema):
        return {
            "creationflags": (
                CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS
            ),
            "close_fds": True,
        }
    return {"start_new_session": True}


def diretorio_trabalho_rustdesk(executavel, sistema=None):
    """cwd do RustDesk.

    Windows: a pasta do próprio ``.exe`` (DLLs e recursos ficam
    ao lado). Linux embutido (``<app>/rustdesk/rustdesk``): a
    pasta do binário. Linux fork de desenvolvimento
    (``.../target/release/rustdesk``): raiz do fork, como sempre.
    """
    if eh_windows(sistema):
        return str(PureWindowsPath(str(executavel)).parent)
    caminho = Path(str(executavel)).expanduser().resolve()
    pais = caminho.parents
    if len(pais) > 2 and pais[0].name == "release" \
            and pais[1].name == "target":
        return str(pais[2])
    return str(pais[0])
