"""Entrada do executável da tela do atendente (PyInstaller)."""

import sys

from app.ui.main import main

if __name__ == "__main__":
    sys.exit(main())
