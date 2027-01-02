# Maxcast Assist no Windows 10/11

Estado honesto: o lado Python está adaptado e testado no Linux
(inclusive o IPC Windows, exercitado de verdade via TCP local).
**Nada foi compilado nem executado num Windows real ainda** — a
compatibilidade só se confirma com o teste em máquina Windows
descrito no fim deste documento. Não declare compatível antes
disso.

## O que muda por sistema

| Parte | Linux (como sempre) | Windows |
|---|---|---|
| IPC | Socket Unix `$XDG_RUNTIME_DIR/maxcast-assist.sock`, permissão 0600 | TCP só em `127.0.0.1`, porta dinâmica, token aleatório (`secrets`) |
| Variáveis p/ RustDesk | `MAXCAST_ASSIST_SOCKET` | `MAXCAST_ASSIST_IPC_ADDR` + `MAXCAST_ASSIST_IPC_TOKEN` |
| Dados (banco, config, log, lock) | `~/.local/share/maxcast-assist` | `%LOCALAPPDATA%\MaxcastAssist` |
| RustDesk padrão | `~/Documentos/rustdesk-source/rustdesk/target/release/rustdesk` | `rustdesk.exe` do fork local, depois `%LOCALAPPDATA%\Programs\RustDesk\`, depois `Program Files\RustDesk\` (primeiro que existir) |
| Ambiente do processo | `LD_LIBRARY_PATH` | pasta do `.exe` no `PATH`; sem `LD_LIBRARY_PATH` |
| Processo desanexado | `start_new_session` | `creationflags` (novo grupo + desanexado) |
| Janela da sessão | X11 `XReparentWindow` | `SetParent` + `SetWindowLongPtr`, com restauração do estado original |
| Iniciar com o sistema | `.desktop` em `~/.config/autostart` | chave Run do usuário (já existia) |

O caminho do RustDesk continua configurável manualmente na tela
de Configurações nos dois sistemas, e `MAXCAST_RUSTDESK_BIN`
continua vencendo o padrão.

## Protocolo IPC no Windows

1. O Maxcast sobe o servidor TCP em `127.0.0.1` numa porta livre
   escolhida pelo sistema e gera um token com `secrets`.
2. Endereço e token vão ao RustDesk pelo ambiente
   (`MAXCAST_ASSIST_IPC_ADDR=127.0.0.1:<porta>`,
   `MAXCAST_ASSIST_IPC_TOKEN=<token>`). O token nunca é
   registrado em log nem exibido na interface, e as variáveis
   são restauradas ao fechar o Maxcast.
3. Cada conexão do RustDesk manda, como **primeira linha**, um
   JSON de autenticação e depois os eventos, um JSON por linha,
   exatamente como no Linux:

   ```text
   {"auth": "<token>"}
   {"event": "connected", "connection_id": 123, "peer_id": "123456789", "peer_name": "PC-01", "peer_platform": "Windows 11"}
   {"event": "disconnected", "connection_id": 123}
   ```

4. Sem a primeira linha de autenticação válida, o servidor
   fecha a conexão sem processar evento nenhum. Conexões
   externas nunca são aceitas (o bind é só no loopback).
5. Eventos aceitos: `authorization_pending`, `connected`,
   `disconnected`, com os campos opcionais `window_id` /
   `window_handle` / `hwnd`, `process_id` / `pid` e
   `window_title`, como já era.

## Fork RustDesk (patch)

O fork não fica neste repositório. O patch dos dois pontos
Maxcast em `src/server/connection.rs` (evento `connected` perto
da linha 2029 e `disconnected` perto da linha 7379, hoje só
Linux com `UnixStream`) está em
`patches/rustdesk-windows-ipc.patch`, com as instruções de
aplicação no cabeçalho do próprio arquivo. Resumo:

- Aplicar na branch `maxcast-assist-integration`, sem tocar nos
  arquivos não rastreados (`.pkgconfig/`, `return,`,
  `src/server/connection.rs.maxcast-bak`, `{}`).
- O patch adiciona uma função única de envio que escolhe Unix
  socket no Linux e TCP autenticado no Windows, e troca os dois
  blocos `#[cfg(target_os = "linux")]` para chamá-la. Nenhum
  outro `UnixStream` interno do RustDesk é alterado.
- Se existir um terceiro ponto Maxcast (ex.:
  `authorization_pending`) usando `MAXCAST_ASSIST_SOCKET`, ele
  deve chamar a mesma função — confira com
  `grep -n MAXCAST_ASSIST src/server/connection.rs`.
- Como o patch foi preparado sem acesso ao fork, o contexto das
  linhas pode precisar de ajuste manual se o arquivo tiver
  mudado desde o commit `95ceafd`. Aplique com
  `git apply --check` primeiro; se recusar, aplique à mão
  seguindo o cabeçalho do patch (a função é completa e
  autocontida).

## Compilar o RustDesk para Windows

Na máquina Windows (ou no ambiente de build que o fork já usa):

1. Instalar o Rust com o target MSVC:
   `rustup target add x86_64-pc-windows-msvc`
2. Instalar as dependências de build que o próprio RustDesk
   pede para Windows (Visual Studio Build Tools com C++,
   vcpkg e as bibliotecas do projeto, Flutter se a interface
   do fork for Flutter). Siga o procedimento de build Windows
   já existente no fork — este documento não substitui o dele.
3. Aplicar o patch acima na branch `maxcast-assist-integration`.
4. Compilar em release pelo caminho normal do fork, gerando o
   `rustdesk.exe` modificado.
5. Conferir que o executável gerado é o modificado (eventos
   Maxcast), não um RustDesk comum baixado da internet: sem o
   patch, o IPC não existe e os atendimentos não são
   registrados (a conexão em si continua abrindo).

`cargo check --target x86_64-pc-windows-msvc` no Linux só valida
parte do código e costuma falhar nas dependências nativas; ele
não prova o executável Windows.

## Rodar o Maxcast Assist no Windows

Pré-requisitos: Python 3.11+ (64 bits) e o `rustdesk.exe`
modificado compilado.

```powershell
cd maxcast-assist
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m app.ui.main
```

- App do cliente: `python -m app.ui.cliente`
- Se o RustDesk não for encontrado, ajuste o caminho em
  Configurações → Conexão remota (o status mostra se o `.exe`
  foi achado).
- Dados ficam em `%LOCALAPPDATA%\MaxcastAssist`
  (`atendimentos.db`, `configuracoes.json`, `encaixe.log`).

## Janela da sessão no Windows

A identificação usa `EnumWindows` + `GetWindowThreadProcessId` +
`GetWindowText` + `GetClassName`, com as mesmas salvaguardas do
Linux (processo precisa ser o RustDesk, título precisa bater
com código/nome, empate não encaixa, janela do próprio Maxcast
nunca). O encaixe usa `SetParent` + `SetWindowLongPtr`
(estilo/estilo estendido sem bordas), `SetWindowPos` com o
tamanho físico da área (DPI via `devicePixelRatio`), confere
que o pai virou a área e guarda estilo/pai/retângulo originais
para liberar a janela como ela era ao fechar o Maxcast ou
desligar "Abrir conexões dentro do app". Alternar de aba não
desconecta: cada sessão mantém sua janela filha. Se qualquer
passo falhar, o estado original é restaurado e a sessão segue
na janela separada, com o aviso e os botões Tentar encaixar /
Trazer para frente na aba — fallback explícito, sem simular
integração.

## O que só o teste em Windows real prova

- [ ] Maxcast abre no Windows 10 e no 11 (PySide6, bandeja,
      notificações, iniciar com o sistema, instância única).
- [ ] `rustdesk.exe` modificado compila e abre a partir do
      Maxcast (consulta de ID e `--connect`).
- [ ] Eventos IPC autenticados chegam (`connected` cria aba e
      atendimento com cronômetro; `disconnected` encerra).
- [ ] Token errado/ausente é recusado (nada é registrado).
- [ ] Janela da sessão encaixa na aba com mouse/teclado em
      tempo real, sem fantasma, em escala 100%, 125% e 150%.
- [ ] Duas sessões simultâneas: alternar abas sem desconectar,
      encerrar uma sem afetar a outra.
- [ ] Fechar o Maxcast devolve as janelas encaixadas para a
      área de trabalho, funcionando.
- [ ] Cancelar tentativa de conexão e desconexão externa
      atualizam aba, cronômetro e histórico.
- [ ] App do cliente abre, mostra o código e recebe a conexão.
