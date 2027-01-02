# As duas telas em forma de app — como testar de ponta a ponta

A tela do cliente é o aplicativo simples que fica no computador de
quem recebe o suporte: abre maximizada, mostra o código do
dispositivo e o cliente informa o código ao técnico, que conecta
pelo Maxcast Assist (app do técnico) e o cliente aceita clicando.

Ao abrir, a tela do cliente agora **prepara a conexão de verdade**:
sobe o host do RustDesk (`--server`, sem janela) se ele ainda não
estiver rodando e, se a configuração ainda não tiver modo de
aceite definido, grava aceite por clique (`approve-mode = 'click'`)
— sem senha para o cliente passar por telefone. Se o RustDesk não
existir na máquina, a tela mostra o erro em vez de um código que
ninguém consegue usar.

## O que existe hoje (honesto)

- Tela do cliente completa (`app/ui/cliente.py`): código, copiar,
  configurações limitadas e sobre/ajuda. Tela do atendente
  completa (`app/ui/main.py`), com a compatibilidade Windows já
  existente (IPC TCP autenticado, caminhos, encaixe com fallback
  para janela separada — ver `docs/WINDOWS.md`).
- As duas telas clicáveis nos dois sistemas: no Linux, ícones no
  menu e na Área de Trabalho (`scripts/instalar-cliente-linux.sh`
  cria os dois); no Windows, `Instalar-Maxcast-Assist.bat` prepara
  a venv, instala o PySide6 e cria os atalhos **Maxcast Assist
  (Atendente)** e **Maxcast Assist (Cliente)** na Área de
  Trabalho. Também há os arquivos de dois cliques
  `Maxcast-Assist-Atendente.bat` e `Maxcast-Assist-Cliente.bat`
  na raiz, e `scripts/gerar-executaveis-windows.bat` gera os
  `.exe` das duas telas com PyInstaller (ainda não gerados numa
  máquina Windows real).
- **Ainda não é um instalador para entregar ao cliente final.**
  Hoje ele depende do repositório clonado, da venv com PySide6 e
  de um RustDesk presente na máquina (no cliente pode ser o
  RustDesk comum; o fork modificado só é necessário no computador
  do técnico, para os eventos/encaixe). Empacotar tudo num
  instalador único (PyInstaller + RustDesk junto) é a próxima
  etapa, depois deste teste validar a conexão.
- Não há servidor/relay próprio: usa a rede pública do RustDesk,
  como nos testes já feitos.

## Teste de amanhã — as duas telas no Windows

Pré-requisitos no PC Windows: repositório clonado e RustDesk
instalado (o comum serve para o cliente; para o atendente
registrar atendimento e encaixar a tela, o `rustdesk.exe`
modificado — sem ele a conexão abre na janela separada do
RustDesk, sem registro automático). No ThinkPad: app atualizado
na branch `feat/windows-compatibilidade`.

1. No Windows, atualize a pasta do projeto:
   `git pull --no-rebase origin feat/windows-compatibilidade`
2. Dê dois cliques em **`Instalar-Maxcast-Assist.bat`** e espere
   terminar. Esperado: "Pronto!" e os dois atalhos na Área de
   Trabalho. Se a rede falhar no PySide6, rode de novo — ele
   continua de onde parou.
3. **Tela do cliente no Windows:** abra **Maxcast Assist
   (Cliente)**. Esperado: tela maximizada, "Preparando a
   conexão..." e depois o código grande com "Pronto para o
   suporte." No ThinkPad (atendente), digite esse código e
   conecte; no Windows aparece o pedido de conexão — aceite
   clicando. Esperado: a tela do Windows entra na aba do Maxcast
   no ThinkPad, mouse e teclado respondendo. Encerre pelo lado
   do cliente e confira que a sessão fecha no técnico.
4. **Tela do atendente no Windows:** abra **Maxcast Assist
   (Atendente)** no Windows e, no ThinkPad, abra a tela do
   cliente (ícone criado por `bash
   scripts/instalar-cliente-linux.sh`). Digite no atendente do
   Windows o código mostrado no ThinkPad e conecte; aceite no
   ThinkPad. Esperado: a tela do ThinkPad aparece para o
   atendente no Windows (na aba, se o RustDesk modificado
   estiver lá; senão, na janela separada do RustDesk, com a aba
   aguardando — anote qual dos dois aconteceu).
5. Abrir as duas telas ao mesmo tempo no mesmo Windows também
   funciona (instância única separada por tela), mas conectar do
   computador para ele mesmo não prova o fluxo: a prova são os
   passos 3 e 4, um em cada sentido.

Se pedir senha em vez de clique: a configuração daquela máquina já
tinha modo de aceite definido (o app não sobrescreve escolha
existente). Anote e ajuste no RustDesk daquele PC
(Configurações → Segurança → modo de aprovação: aceitar por
clique), reinicie o RustDesk e repita.

## Teste alternativo — cliente no ThinkPad (Linux)

```bash
cd ~/Documentos/maxcast-assist && git checkout feat/windows-compatibilidade && git pull --no-rebase origin feat/windows-compatibilidade && bash scripts/instalar-cliente-linux.sh
```

Depois abra **Maxcast Assist (Cliente)** pelo menu ou pela Área de
Trabalho e conecte a partir do outro computador com o código
mostrado. Conectar do mesmo computador para ele mesmo não prova o
fluxo do cliente — use sempre dois computadores.

## O que este teste prova (e o que não prova)

Prova: tela do cliente em forma de app clicável, host subindo
sozinho, código válido, aceite por clique e controle de ponta a
ponta. Não prova: instalador para cliente final, atualização
automática, nem o comportamento em máquinas sem Python/RustDesk —
isso é o empacotamento da próxima etapa.
