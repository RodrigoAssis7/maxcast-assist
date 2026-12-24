"""Iniciar o Maxcast Assist junto com o sistema operacional.

Linux: arquivo ``.desktop`` em ``~/.config/autostart``.
Windows: valor ``MaxcastAssist`` na chave Run do usuário atual.
Outras plataformas: levanta ``RuntimeError`` para a interface avisar
que o recurso não está disponível, em vez de fingir que funcionou.
"""

import sys
from pathlib import Path

NOME = "MaxcastAssist"
ARQUIVO_DESKTOP = "maxcast-assist.desktop"
CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def comando_padrao():
    raiz = Path(__file__).resolve().parents[2]
    return f'"{sys.executable}" -m app.ui.main', str(raiz)


def definir_iniciar_com_sistema(
    ativo,
    comando=None,
    diretorio_trabalho=None,
    plataforma=None,
    diretorio_autostart=None,
    modulo_winreg=None,
):
    """Liga/desliga o início automático. Retorna True se aplicou."""
    if comando is None:
        comando, padrao_dir = comando_padrao()
        if diretorio_trabalho is None:
            diretorio_trabalho = padrao_dir
    plataforma = plataforma or sys.platform

    if plataforma.startswith("linux"):
        return _linux(ativo, comando, diretorio_trabalho, diretorio_autostart)
    if plataforma.startswith("win"):
        return _windows(ativo, comando, modulo_winreg)
    raise RuntimeError(
        "Iniciar com o sistema ainda não é suportado nesta plataforma."
    )


def _linux(ativo, comando, diretorio_trabalho, diretorio_autostart):
    pasta = (
        Path(diretorio_autostart)
        if diretorio_autostart is not None
        else Path.home() / ".config" / "autostart"
    )
    arquivo = pasta / ARQUIVO_DESKTOP
    if not ativo:
        arquivo.unlink(missing_ok=True)
        return True
    pasta.mkdir(parents=True, exist_ok=True)
    linhas = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Maxcast Assist",
        "Comment=Suporte remoto da Maxcast para a equipe técnica",
        f"Exec={comando}",
    ]
    if diretorio_trabalho:
        linhas.append(f"Path={diretorio_trabalho}")
    linhas += ["Terminal=false", "X-GNOME-Autostart-enabled=true", ""]
    arquivo.write_text("\n".join(linhas), encoding="utf-8")
    return True


def _windows(ativo, comando, modulo_winreg):
    winreg = modulo_winreg
    if winreg is None:  # pragma: no cover - só existe no Windows
        import winreg
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0, winreg.KEY_SET_VALUE
    ) as chave:
        if ativo:
            winreg.SetValueEx(chave, NOME, 0, winreg.REG_SZ, comando)
        else:
            try:
                winreg.DeleteValue(chave, NOME)
            except FileNotFoundError:
                pass
    return True
