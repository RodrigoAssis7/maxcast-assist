# Maxcast Assist como aplicativo — download único

Pedido do Rodrigo (02/01/2027): baixar **só o Maxcast Assist**,
com o RustDesk já embutido dentro dele, para facilitar a vida
dele e a do cliente. Nada de baixar/instalar RustDesk separado,
nada de terminal nem Python para o usuário final.

## Como fica para quem baixa

Um `.zip` só por sistema
(`MaxcastAssist-<versão>-windows.zip` ou `-linux.zip`):

```text
MaxcastAssist-<versão>-<sistema>/
  MaxcastAssist-Atendente(.exe)   app do técnico (equipe Maxcast)
  MaxcastAssist-Cliente(.exe)     app do cliente (só o código)
  rustdesk/rustdesk(.exe)         RustDesk modificado EMBUTIDO
  Instalar-Maxcast-Assist.bat     dois cliques (Windows)
  instalar-maxcast-assist.sh      dois cliques (Linux)
  licencas/RUSTDESK-AGPL.md       aviso AGPL do RustDesk
  LEIA-ME.txt
```

1. Baixa o `.zip`, extrai.
2. Dois cliques no instalador: copia para
   `%LOCALAPPDATA%\Programs\MaxcastAssist` (Windows) ou
   `~/.local/opt/maxcast-assist` (Linux) e cria os atalhos
   **Maxcast Assist (Atendente)** e **Maxcast Assist (Cliente)**
   na Área de Trabalho (e Menu Iniciar / menu de aplicativos).
3. Abre pelo atalho. Ao abrir, o app procura o RustDesk nesta
   ordem: `MAXCAST_RUSTDESK_BIN` (forçado) > **embutido**
   (`rustdesk/rustdesk[.exe]` ao lado do app) > fork
   local/instalação do sistema. O caminho continua editável em
   Configurações, mas no pacote ele já vem certo.

## Como gerar o pacote (máquina de build)

Pré-requisitos de quem gera (o usuário final não precisa de
nada disso): Python 3.11+, `pip install pyinstaller`, e o
binário modificado do fork já compilado.

```bash
# Linux
python empacotamento/gerar_pacote.py \
  --rustdesk ~/Documentos/rustdesk-source/rustdesk/target/release/rustdesk

# Windows (na máquina Windows, com o rustdesk.exe modificado)
python empacotamento\gerar_pacote.py --rustdesk caminho\para\rustdesk.exe
```

Isso gera os dois aplicativos com PyInstaller
(`empacotamento/maxcast-assist.spec`, sem janela de terminal),
monta a pasta do pacote com o RustDesk embutido, instaladores
e licenças, e compacta em `dist/MaxcastAssist-<versão>-<sistema>.zip`
— o download único. Se o binário do RustDesk não for passado ou
não existir, o script para e diz o que falta: ele **nunca**
baixa um RustDesk comum da internet (sem o fork, não há IPC e
os atendimentos não são registrados).

## O que ainda falta compilar/provar (honesto)

- [ ] **Windows:** compilar o `rustdesk.exe` modificado do fork
      (patch em `patches/rustdesk-windows-ipc.patch`, passos em
      `docs/WINDOWS.md`). Sem isso, o pacote Windows não fecha —
      nada foi compilado nem executado num Windows real ainda.
- [ ] **Linux:** gerar o pacote com o binário atual do fork e
      testar o `.zip` numa máquina limpa (sem Python, sem o
      fork em `~/Documentos`): instalar pelos dois cliques,
      abrir atendente e cliente pelos atalhos, conectar.
- [ ] **Windows:** mesmo teste limpo no Windows 10 e 11
      (instalador, atalhos, IPC autenticado, encaixe/fallback).
- [x] **Cliente:** ao abrir, o app sobe o host do RustDesk
      embutido (`--server`), grava aceite por clique
      (`approve-mode=click`), espera o código ser gerado e só
      então mostra o código; erro claro se o embutido faltar.
      Falta provar em máquina limpa (item Linux acima).
- [ ] **Licença:** publicar o fork modificado (ou oferta do
      fonte) e incluir o texto integral da AGPL-3.0 em
      `licencas/` antes de distribuir fora da equipe — ver
      `licencas/RUSTDESK-AGPL.md`.
- [ ] Assinatura de código (Windows SmartScreen) e atualização
      automática: etapas futuras, sem servidor hoje.

Enquanto esses itens não forem provados em máquina real, o
pacote é **estrutura pronta para gerar**, não download final
validado.

## Funcionar nos dois PCs (passo a passo)

Mesmo `.zip` único nos dois computadores, sem RustDesk separado:

1. **PC do cliente:** extrai o zip, dois cliques no instalador,
   abre **Maxcast Assist (Cliente)**. Ele prepara a conexão
   (sobe o host embutido), mostra o código grande e fica
   esperando. O cliente informa o código ao técnico.
2. **PC do atendente:** mesmo zip, mesmo instalador, abre
   **Maxcast Assist (Atendente)**, digita o código do cliente
   e conecta — usando o RustDesk embutido dos dois lados.
3. **No PC do cliente** aparece o pedido de conexão: ele
   **clica para aceitar** (sem senha digitada). O técnico
   passa a controlar mouse e teclado.

Linux: esse fluxo já pode ser testado com o pacote gerado.
Windows: idem depois de compilar o `rustdesk.exe` modificado
do fork (item acima) e gerar o pacote na máquina Windows;
nada foi provado em Windows real ainda.
