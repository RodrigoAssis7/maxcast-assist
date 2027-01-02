#!/usr/bin/env bash
# Cria os ícones clicáveis "Maxcast Assist (Atendente)" e
# "Maxcast Assist (Cliente)" no menu de aplicativos e na Área
# de Trabalho (Linux). Rodar uma vez:
#   bash scripts/instalar-cliente-linux.sh
# Não instala nada no sistema: só aponta para este repositório.
set -e
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
chmod +x "$RAIZ/scripts/maxcast-assist-cliente.sh" \
         "$RAIZ/scripts/maxcast-assist-atendente.sh"

criar_icone() {
    local destino="$1" nome="$2" comentario="$3" lancador="$4"
    mkdir -p "$(dirname "$destino")"
    cat > "$destino" <<EOF
[Desktop Entry]
Type=Application
Name=$nome
Comment=$comentario
Exec=$lancador
Path=$RAIZ
Icon=computer
Terminal=false
Categories=Network;RemoteAccess;
EOF
    chmod +x "$destino"
    # GNOME/Mint: marca como confiável para o ícone da Área de
    # Trabalho abrir com dois cliques, sem aviso.
    gio set "$destino" metadata::trusted true 2>/dev/null || true
    echo "Ícone criado: $destino"
}

criar_par() {
    local pasta="$1"
    criar_icone "$pasta/maxcast-assist-atendente.desktop" \
        "Maxcast Assist (Atendente)" \
        "Suporte remoto da Maxcast: tela do técnico" \
        "$RAIZ/scripts/maxcast-assist-atendente.sh"
    criar_icone "$pasta/maxcast-assist-cliente.desktop" \
        "Maxcast Assist (Cliente)" \
        "Suporte remoto da Maxcast: mostra o código deste computador" \
        "$RAIZ/scripts/maxcast-assist-cliente.sh"
}

criar_par "$HOME/.local/share/applications"

MESA=""
if command -v xdg-user-dir >/dev/null 2>&1; then
    MESA="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
fi
if [ -z "$MESA" ] || [ ! -d "$MESA" ]; then
    for candidata in "$HOME/Área de Trabalho" "$HOME/Desktop"; do
        if [ -d "$candidata" ]; then MESA="$candidata"; break; fi
    done
fi
if [ -n "$MESA" ] && [ -d "$MESA" ]; then
    criar_par "$MESA"
fi

echo "Pronto. Abra 'Maxcast Assist (Atendente)' ou '(Cliente)' pelo menu ou pela Área de Trabalho."
