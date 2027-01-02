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
mkdir -p "$(dirname "$DESTINO")" "$APLICATIVOS"
# Troca segura/atômica: NUNCA copiar por cima de binário
# rodando (cp falhava "Área de texto ocupada" no
# rustdesk/rustdesk e a atualização ficava pela metade, com
# a versão velha continuando a rodar). Copia para pasta nova
# ao lado, renomeia a antiga e só então põe a nova no lugar;
# se algo falhar, a antiga volta intacta.
if pgrep -f "$DESTINO/" >/dev/null 2>&1; then
  echo "AVISO: o Maxcast Assist/RustDesk antigo está aberto."
  echo "A versão nova entra no lugar agora, mas só vale ao"
  echo "fechar o app antigo por completo e abrir de novo."
fi
NOVO="$DESTINO.novo.$$"
ANTIGO="$DESTINO.antigo.$$"
rm -rf "$NOVO" "$ANTIGO"
mkdir -p "$NOVO"
if ! cp -a "$ORIGEM/." "$NOVO/"; then
  echo "ERRO ao copiar os arquivos; instalação antiga intacta."
  rm -rf "$NOVO"
  exit 1
fi
chmod +x "$NOVO/MaxcastAssist-Atendente" \
         "$NOVO/MaxcastAssist-Cliente" \
         "$NOVO/rustdesk/rustdesk" \
         "$NOVO/instalar-maxcast-assist.sh"
chmod +x "$NOVO"/rustdesk/*.so* 2>/dev/null || true
if [ -d "$DESTINO" ]; then
  if ! mv "$DESTINO" "$ANTIGO"; then
    echo "ERRO: não consegui trocar a pasta antiga."
    echo "Feche o Maxcast Assist e o RustDesk e rode de novo."
    rm -rf "$NOVO"
    exit 1
  fi
fi
if ! mv "$NOVO" "$DESTINO"; then
  echo "ERRO ao pôr a versão nova no lugar; voltando a antiga."
  [ -d "$ANTIGO" ] && mv "$ANTIGO" "$DESTINO"
  rm -rf "$NOVO"
  exit 1
fi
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

# Confere app + atalhos ANTES de apagar a versão anterior:
# se algo não conferiu, a antiga continua lá para voltar.
for arquivo in "$DESTINO/MaxcastAssist-Atendente" \
               "$DESTINO/MaxcastAssist-Cliente" \
               "$DESTINO/rustdesk/rustdesk" \
               "$APLICATIVOS/maxcast-assist-atendente.desktop" \
               "$APLICATIVOS/maxcast-assist-cliente.desktop"; do
  if [ ! -e "$arquivo" ]; then
    echo "ERRO: não conferiu: $arquivo"
    echo "Versão anterior mantida em $ANTIGO (se existia)."
    exit 1
  fi
done
rm -rf "$ANTIGO" 2>/dev/null || true

echo "Pronto! Maxcast Assist instalado e conferido em $DESTINO"
echo "Atalhos criados e conferidos:"
echo "  Maxcast Assist (Atendente) - equipe da Maxcast"
echo "  Maxcast Assist (Cliente)   - mostra o código ao técnico"
