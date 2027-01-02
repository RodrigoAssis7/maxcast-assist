"""Entrada do executável da tela do cliente (PyInstaller)."""

import sys

from app.ui.cliente import main

if __name__ == "__main__":
    sys.exit(main())
