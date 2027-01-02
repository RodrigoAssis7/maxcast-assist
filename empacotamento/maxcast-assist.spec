# PyInstaller: atendente e cliente como aplicativos de verdade.
# Gera MaxcastAssist-Atendente(.exe) e MaxcastAssist-Cliente(.exe)
# na mesma pasta do pacote único; o RustDesk embutido entra ao
# lado, em rustdesk/, pelo empacotamento/gerar_pacote.py.
# Uso: python empacotamento/gerar_pacote.py --rustdesk <binario>
import os

RAIZ = os.path.abspath(os.path.join(SPECPATH, ".."))


def _app(entrada, nome):
    analise = Analysis(
        [os.path.join(RAIZ, entrada)],
        pathex=[RAIZ],
        binaries=[],
        datas=[],
        hiddenimports=[],
        hookspath=[],
        runtime_hooks=[],
        excludes=[],
        noarchive=False,
    )
    pyz = PYZ(analise.pure)
    return EXE(
        pyz,
        analise.scripts,
        analise.binaries,
        analise.datas,
        [],
        name=nome,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,  # aplicativo, sem janela de terminal
        disable_windowed_traceback=False,
    )


atendente = _app("app/ui/main.py", "MaxcastAssist-Atendente")
cliente = _app("app/ui/cliente.py", "MaxcastAssist-Cliente")
