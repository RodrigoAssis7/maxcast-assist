#!/usr/bin/env bash
# Maxcast Assist — instalador de dois cliques (Linux).
# Download único: o RustDesk já vem embutido nesta pasta
# (rustdesk/rustdesk); não baixa nem instala mais nada,
# não precisa de Python nem de terminal depois de instalado.
set -euo pipefail

ORIGEM="$(cd "$(dirname "$0")" && pwd)"
DESTINO="$HOME/.local/opt/maxcast-assist"
APLICATIVOS="$HOME/.local/share/applications"
AREA_TRABALHO="$HOME/Desktop"
[ -d "$HOME/Área de Trabalho" ] && AREA_TRABALHO="$HOME/Área de Trabalho"

# O zip pode perder o +x: corrige aqui, sem terminal manual.
chmod +x "$ORIGEM/MaxcastAssist-Atendente" \
         "$ORIGEM/MaxcastAssist-Cliente" \
         "$ORIGEM/rustdesk/rustdesk" \
         "$ORIGEM/instalar-maxcast-assist.sh" 2>/dev/null || true
if [ ! -f "$ORIGEM/MaxcastAssist-Atendente" ]; then
  echo "ERRO: MaxcastAssist-Atendente não encontrado nesta pasta."
  echo "Extraia o .zip inteiro e rode o instalador de dentro dele."
  exit 1
fi
if [ ! -f "$ORIGEM/rustdesk/rustdesk" ]; then
  echo "ERRO: rustdesk/rustdesk embutido não encontrado."
  echo "O pacote está incompleto; baixe o .zip de novo."
  exit 1
fi

echo "Instalando o Maxcast Assist em $DESTINO..."
mkdir -p "$DESTINO" "$APLICATIVOS"
cp -a "$ORIGEM/." "$DESTINO/"
chmod +x "$DESTINO/MaxcastAssist-Atendente" \
         "$DESTINO/MaxcastAssist-Cliente" \
         "$DESTINO/rustdesk/rustdesk" \
         "$DESTINO/instalar-maxcast-assist.sh"
chmod +x "$DESTINO"/rustdesk/*.so* 2>/dev/null || true

criar_atalho() {
  # $1 arquivo, $2 nome, $3 executável, $4 comentário
  cat > "$1" <<EOF
[Desktop Entry]
Type=Application
Name=$2
Comment=$4
Exec="$DESTINO/$3"
Path=$DESTINO
Icon=$DESTINO/maxcast-assist.svg
Terminal=false
Categories=Network;RemoteAccess;
EOF
  chmod +x "$1"
}

criar_atalho "$APLICATIVOS/maxcast-assist-atendente.desktop" \
  "Maxcast Assist (Atendente)" "MaxcastAssist-Atendente" \
  "Suporte remoto da Maxcast para a equipe técnica"
criar_atalho "$APLICATIVOS/maxcast-assist-cliente.desktop" \
  "Maxcast Assist (Cliente)" "MaxcastAssist-Cliente" \
  "Mostra o código para o técnico da Maxcast"
if [ -d "$AREA_TRABALHO" ]; then
  cp "$APLICATIVOS/maxcast-assist-atendente.desktop" "$AREA_TRABALHO/"
  cp "$APLICATIVOS/maxcast-assist-cliente.desktop" "$AREA_TRABALHO/"
fi

echo "Pronto! Atalhos criados:"
echo "  Maxcast Assist (Atendente) - equipe da Maxcast"
echo "  Maxcast Assist (Cliente)   - mostra o código ao técnico"
