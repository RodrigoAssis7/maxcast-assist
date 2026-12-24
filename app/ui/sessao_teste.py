"""Janela de teste da conexão por dentro do app.

Só é aberta pelo modo escondido de teste
(``MAXCAST_TESTE_SESSAO=1 python -m app.ui.main``): ela faz o
papel da janela do RustDesk para o técnico validar, na própria
máquina e sem outro computador, o encaixe na aba, a alternância
entre abas, o redimensionamento, o foco/teclado e o Encerrar.

Não é uma tela do produto: não aparece na interface normal, não
conecta em ninguém e não grava atendimento.
"""

import sys

# Identidade fixa da sessão fictícia. O título e o PID do processo
# filho são conferidos exatamente na localização da janela, para o
# encaixe nunca pegar outra janela por engano.
NOME_TESTE = "Computador de teste"
CODIGO_TESTE = "999999999"
TITULO_JANELA_TESTE = (
    f"{NOME_TESTE} — {CODIGO_TESTE} — Maxcast Assist (teste)"
)
CONNECTION_ID_TESTE = "teste-local"


def _morrer_com_o_pai():
    """No Linux, encerra junto se o Maxcast morrer de repente."""
    if not sys.platform.startswith("linux"):
        return
    try:
        import ctypes
        import os
        import signal

        PR_SET_PDEATHSIG = 1
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM)
        if os.getppid() == 1:
            # O pai já morreu antes de o sinal ser armado.
            raise SystemExit(0)
    except (OSError, AttributeError):
        pass


def criar_janela_teste():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QLabel,
        QLineEdit,
        QVBoxLayout,
        QWidget,
    )

    janela = QWidget()
    janela.setWindowTitle(TITULO_JANELA_TESTE)
    janela.resize(900, 560)
    janela.setStyleSheet(
        "background-color: #F4F7FB; color: #172338;"
        "font-family: sans-serif;"
    )

    layout = QVBoxLayout(janela)
    layout.setContentsMargins(40, 40, 40, 40)
    layout.setSpacing(14)
    layout.addStretch()

    titulo = QLabel("Tela de teste")
    titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
    titulo.setStyleSheet(
        "font-size: 26px; font-weight: 750; background: transparent;"
    )
    layout.addWidget(titulo)

    texto = QLabel(
        "Aqui entra a tela do cliente.\n"
        "Esta janela faz o papel da janela do RustDesk só para "
        "testar o encaixe dentro do Maxcast Assist."
    )
    texto.setAlignment(Qt.AlignmentFlag.AlignCenter)
    texto.setWordWrap(True)
    texto.setStyleSheet(
        "font-size: 15px; color: #5B6B80; background: transparent;"
    )
    layout.addWidget(texto)

    campo = QLineEdit()
    campo.setObjectName("campoTesteTeclado")
    campo.setPlaceholderText(
        "Clique aqui e digite para testar foco e teclado"
    )
    campo.setStyleSheet(
        "background-color: #FFFFFF; color: #172338;"
        "border: 1px solid #C3D0DE; border-radius: 8px;"
        "padding: 12px 14px; font-size: 15px;"
    )
    layout.addWidget(campo)
    layout.addStretch()
    return janela


def main():
    _morrer_com_o_pai()
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setApplicationName("Maxcast Assist (teste)")
    janela = criar_janela_teste()
    janela.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
