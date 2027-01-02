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


def diretorio_config_rustdesk(env=None, sistema=None, home=None):
    """Pasta de configuração do RustDesk (peers/*.toml).

    Linux: ``$XDG_CONFIG_HOME/rustdesk`` (ou ``~/.config/rustdesk``);
    se uma instalação antiga já usa ``RustDesk`` com maiúsculas,
    essa pasta existente vence. Windows:
    ``%APPDATA%\\RustDesk\\config``. ``MAXCAST_RUSTDESK_CONFIG_DIR``
    força o caminho (testes e instalações fora do padrão).
    """
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)
    forcado = str(
        env.get("MAXCAST_RUSTDESK_CONFIG_DIR") or "").strip()
    if forcado:
        return Path(forcado).expanduser()
    if eh_windows(sistema):
        base = str(env.get("APPDATA") or "").strip()
        raiz = Path(base) if base else home / "AppData" / "Roaming"
        return raiz / "RustDesk" / "config"
    base = str(env.get("XDG_CONFIG_HOME") or "").strip()
    raiz = Path(base) if base else home / ".config"
    padrao = raiz / "rustdesk"
    alternativo = raiz / "RustDesk"
    if alternativo.is_dir() and not padrao.is_dir():
        return alternativo
    return padrao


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
                            existe=None):
    """Executável inicial; a tela de Configurações pode trocar.

    ``MAXCAST_RUSTDESK_BIN`` sempre vence. No Windows, devolve o
    primeiro candidato que existe (fork local, instalação por
    usuário, Program Files); se nenhum existir, devolve o caminho
    do fork, para a tela de Configurações mostrar onde ele é
    esperado e o técnico corrigir manualmente.
    """
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)
    forcado = str(env.get("MAXCAST_RUSTDESK_BIN") or "").strip()
    if forcado:
        return forcado
    if eh_windows(sistema):
        existe = (lambda p: Path(p).is_file()) if existe is None \
            else existe
        candidatos = _candidatos_rustdesk_windows(env, home)
        for candidato in candidatos:
            if existe(candidato):
                return str(candidato)
        return str(candidatos[0])
    return str(
        home / "Documentos" / "rustdesk-source" / "rustdesk"
        / "target" / "release" / "rustdesk"
    )


def ambiente_rustdesk(executavel, env=None, sistema=None):
    """Ambiente do processo RustDesk.

    Linux: ``LD_LIBRARY_PATH`` com a pasta do binário (como
    sempre). Windows: a pasta do ``.exe`` entra na frente do
    ``PATH`` (DLLs ao lado do executável) e ``LD_LIBRARY_PATH``
    não é configurado nem repassado.
    """
    ambiente = dict(os.environ if env is None else env)
    if eh_windows(sistema):
        diretorio = str(PureWindowsPath(str(executavel)).parent)
        ambiente.pop("LD_LIBRARY_PATH", None)
        atual = ambiente.get("PATH", "")
        partes = [p for p in atual.split(os.pathsep) if p]
        if diretorio not in partes:
            partes.insert(0, diretorio)
        ambiente["PATH"] = ";".join(partes)
        return ambiente
    diretorio = str(Path(str(executavel)).expanduser().resolve().parent)
    bibliotecas = ambiente.get("LD_LIBRARY_PATH", "")
    caminhos = [diretorio]
    if bibliotecas:
        caminhos.append(bibliotecas)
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
    ao lado). Linux: preserva o comportamento histórico (raiz do
    fork, dois níveis acima de ``target/release``).
    """
    if eh_windows(sistema):
        return str(PureWindowsPath(str(executavel)).parent)
    caminho = Path(str(executavel)).expanduser().resolve()
    pais = caminho.parents
    return str(pais[2]) if len(pais) > 2 else str(pais[-1])
