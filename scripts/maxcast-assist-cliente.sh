#!/usr/bin/env bash
# Abre a tela do cliente do Maxcast Assist (Linux).
# Usa a venv do repositório se existir; senão, o python3 do sistema.
set -e
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
if [ -x "$RAIZ/.venv/bin/python" ]; then
    exec "$RAIZ/.venv/bin/python" -m app.ui.cliente "$@"
fi
exec python3 -m app.ui.cliente "$@"
