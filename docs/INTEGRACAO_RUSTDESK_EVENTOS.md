# Integração RustDesk — Eventos de conexão

## Objetivo

Permitir que o Maxcast Assist acompanhe o estado real das conexões remotas, sem depender apenas do processo externo do RustDesk.

## Pontos de integração identificados

Código-fonte analisado: RustDesk 1.5.4.

Arquivo: `src/server/connection.rs`

### 1. Conexão autenticada

`AuthedConnID::new()`

- Registra a conexão em `AUTHED_CONNS`.
- Recebe o tipo de conexão (`AuthConnType`).
- `AuthConnType::Remote` identifica controle remoto.
- A criação ocorre após o fluxo de autenticação.

**Evento candidato:** `connected`.

Esse evento representa autenticação concluída, não necessariamente a primeira imagem de vídeo recebida.

### 2. Encerramento da conexão

`impl Drop for AuthedConnID`

- Remove a conexão de `AUTHED_CONNS`.
- Executa a limpeza dos recursos associados.
- Permite identificar o encerramento de uma conexão autenticada.

**Evento candidato:** `disconnected`.

A implementação deverá considerar reconexões e evitar notificações duplicadas.

## Tipos de conexão

O Maxcast Assist deverá acompanhar inicialmente apenas:

`AuthConnType::Remote`

Não confundir controle remoto com transferência de arquivos, encaminhamento de portas ou visualização de câmera.

## Eventos previstos

| Evento | Significado |
|---|---|
| `authorization_pending` | Aguardando autorização do cliente |
| `connected` | Autenticação remota concluída |
| `disconnected` | Conexão autenticada encerrada |

## Segurança

- Comunicação exclusivamente local entre o RustDesk modificado e o Maxcast Assist.
- Nenhuma senha ou credencial deverá ser transmitida nos eventos.
- O cliente deverá autorizar explicitamente a conexão.
- O cliente poderá encerrar a sessão a qualquer momento.

## Próxima etapa

Implementar um mecanismo IPC local para transmitir eventos estruturados ao Maxcast Assist, preservando o comportamento original do RustDesk.
