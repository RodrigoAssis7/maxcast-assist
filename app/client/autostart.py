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

# Entrada própria do aplicativo do cliente, para não conflitar com a
# do aplicativo do técnico quando os dois estão na mesma máquina.
NOME_CLIENTE = "MaxcastAssistCliente"
ARQUIVO_DESKTOP_CLIENTE = "maxcast-assist-cliente.desktop"


def comando_padrao(modulo="app.ui.main", executavel=None,
                   congelado=None):
    """Comando de abertura do app.

    No pacote final (PyInstaller, download único) o comando é o
    próprio executável do app — atendente ou cliente, conforme
    o módulo — sem Python nem terminal. Rodando do código-fonte,
    continua ``python -m app.ui.main/cliente``.
    """
    if congelado is None:
        congelado = bool(getattr(sys, "frozen", False))
    if congelado:
        exe = Path(executavel or sys.executable).resolve()
        if modulo.endswith("cliente"):
            nome = exe.name.replace("Atendente", "Cliente")
            if nome == exe.name:
                nome = "MaxcastAssist-Cliente" + exe.suffix
            exe = exe.parent / nome
        return f'"{exe}"', str(exe.parent)
    raiz = Path(__file__).resolve().parents[2]
    return f'"{sys.executable}" -m {modulo}', str(raiz)


def definir_iniciar_com_sistema(
    ativo,
    comando=None,
    diretorio_trabalho=None,
    plataforma=None,
    diretorio_autostart=None,
    modulo_winreg=None,
    nome=NOME,
    arquivo_desktop=ARQUIVO_DESKTOP,
    comentario="Suporte remoto da Maxcast para a equipe técnica",
):
    """Liga/desliga o início automático. Retorna True se aplicou.

    Sem os parâmetros extras, comporta-se como sempre: entrada do
    aplicativo do técnico. O app do cliente passa nome/arquivo/
    comando próprios.
    """
    if comando is None:
        comando, padrao_dir = comando_padrao()
        if diretorio_trabalho is None:
            diretorio_trabalho = padrao_dir
    plataforma = plataforma or sys.platform

    if plataforma.startswith("linux"):
        return _linux(
            ativo, comando, diretorio_trabalho, diretorio_autostart,
            arquivo_desktop, comentario,
        )
    if plataforma.startswith("win"):
        return _windows(ativo, comando, modulo_winreg, nome)
    raise RuntimeError(
        "Iniciar com o sistema ainda não é suportado nesta plataforma."
    )


def _linux(ativo, comando, diretorio_trabalho, diretorio_autostart,
           arquivo_desktop=ARQUIVO_DESKTOP,
           comentario="Suporte remoto da Maxcast para a equipe técnica"):
    pasta = (
        Path(diretorio_autostart)
        if diretorio_autostart is not None
        else Path.home() / ".config" / "autostart"
    )
    arquivo = pasta / arquivo_desktop
    if not ativo:
        arquivo.unlink(missing_ok=True)
        return True
    pasta.mkdir(parents=True, exist_ok=True)
    linhas = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Maxcast Assist",
        f"Comment={comentario}",
        f"Exec={comando}",
    ]
    if diretorio_trabalho:
        linhas.append(f"Path={diretorio_trabalho}")
    linhas += ["Terminal=false", "X-GNOME-Autostart-enabled=true", ""]
    arquivo.write_text("\n".join(linhas), encoding="utf-8")
    return True


def _windows(ativo, comando, modulo_winreg, nome=NOME):
    winreg = modulo_winreg
    if winreg is None:  # pragma: no cover - só existe no Windows
        import winreg
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0, winreg.KEY_SET_VALUE
    ) as chave:
        if ativo:
            winreg.SetValueEx(chave, nome, 0, winreg.REG_SZ, comando)
        else:
            try:
                winreg.DeleteValue(chave, nome)
            except FileNotFoundError:
                pass
    return True
