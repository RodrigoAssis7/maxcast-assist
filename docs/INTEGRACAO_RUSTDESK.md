# Integração Maxcast Assist com RustDesk

## Objetivo

Integrar o RustDesk OSS ao Maxcast Assist, permitindo iniciar,
acompanhar e encerrar sessões remotas com autorização explícita
do usuário atendido.

## Problema identificado

O comando --connect pode encaminhar a solicitação para uma
instância RustDesk já aberta.

O processo auxiliar pode terminar após encaminhar a solicitação.
Portanto, seu PID não representa o ciclo de vida da sessão remota.

O Maxcast Assist não deve utilizar o PID como indicador de conexão.

## Estratégia

Criar uma extensão no RustDesk OSS para transmitir eventos
de sessão ao Maxcast Assist por comunicação local autenticada.

Não depender de interpretação de logs ou de processos auxiliares.

## Eventos

- request_sent: solicitação iniciada pelo Maxcast Assist.
- authorization_pending: solicitação chegou ao estágio de autorização.
- connected: autenticação da conexão concluída.
- attempt_ended: tentativa encerrada antes da autorização.
- disconnected: sessão autenticada encerrada.

Uma tentativa encerrada antes da autorização não deve ser
classificada automaticamente como recusa.

## Pontos de integração no RustDesk

Investigar e instrumentar os eventos internos:

- Data::Login, considerando o campo authorized.
- Data::Close.
- Data::Disconnected.

O evento Login com authorized=false indica que a conexão
ainda não foi autorizada.

O evento Login com authorized=true indica que a autorização
foi concluída.

Close e Disconnected devem permitir identificar o encerramento.

Esses eventos fazem parte da implementação interna do RustDesk,
não de uma API pública estável.

## Conexão dentro do app

O técnico pode abrir as conexões dentro da janela do Maxcast
Assist, uma aba por sessão. Há duas rotas:

### Rota A — encaixar a janela (implementada, experimental)

O RustDesk abre a janela dele normalmente e o Maxcast encaixa
essa janela na aba da sessão:

- Linux X11: `QWindow.fromWinId` + `createWindowContainer`.
- Windows: a janela vira filha da área da aba (`SetParent`),
  sem bordas, acompanhando o tamanho.
- Linux Wayland: não existe encaixar janela de outro programa;
  a sessão fica na janela separada, com aviso honesto na aba.

Para encaixar a janela certa, o evento IPC pode informar a
janela da sessão. Campos opcionais e retrocompatíveis:

```json
{
  "event": "connected",
  "connection_id": 123,
  "peer_id": "123456789",
  "peer_name": "NOTEBOOK-01",
  "peer_platform": "Windows 11",
  "window_id": 83886081,
  "process_id": 4321,
  "window_title": "123456789 - RustDesk"
}
```

- `window_id`: ID da janela no X11. No Windows, o fork pode
  mandar `window_handle` ou `hwnd` com o HWND; o Maxcast aceita
  os três nomes.
- `process_id` (ou `pid`): processo dono da janela.
- `window_title`: título atual da janela da sessão.

Sem `window_id`, o Maxcast procura a janela no sistema e só
encaixa se houver uma única candidata segura (processo RustDesk
e título batendo com código/nome do cliente). Na dúvida, não
encaixa: a conexão continua na janela separada, com botões
"Tentar encaixar" e "Trazer para frente" na aba.

### Rota B — definitiva, depende do fork

Para o encaixe perfeito, o RustDesk modificado precisa:

1. Rodar um processo por sessão, sem encaminhar a conexão para
   uma instância já aberta.
2. Aceitar na largada a área filha que o Maxcast entregar
   (handle da janela-mãe via IPC/linha de comando) e desenhar a
   tela remota direto nela, sem abrir janela própria nem barra
   de título.
3. Receber comandos pelo IPC local, por `connection_id`:
   encerrar, qualidade de imagem, foco de teclado, tela cheia
   e redimensionamento.
4. Continuar enviando os eventos atuais, incluindo
   `window_id`/`process_id` enquanto a rota A existir.
5. Avisar também recusa/fim de tentativa antes da autorização,
   para a aba não ficar esperando para sempre.

Enquanto a rota B não existe, encerrar pela aba só funciona
quando a janela da sessão foi localizada com segurança; nos
outros casos o botão fica desabilitado com explicação, sem
fingir que encerrou.

## Comunicação local

Linux:
- Socket Unix.
- Diretório restrito ao usuário.
- Permissões restritas.
- Validação da identidade do processo conectado.

Windows:
- Named pipe.
- Controle de acesso restrito ao usuário da sessão.

Não expor uma porta de controle remota.

## Segurança

- O cliente deve aprovar manualmente a conexão.
- Não implementar acesso oculto ou persistente.
- Não armazenar senhas do RustDesk no Maxcast Assist.
- Não transmitir credenciais nos eventos.
- O cliente deve poder encerrar a sessão.
- O técnico deve conseguir identificar o estado real da sessão.

## Compatibilidade e licença

A versão de referência atual é RustDesk 1.5.4.

A extensão deverá respeitar a licença AGPL do RustDesk
e suas obrigações de distribuição e disponibilização do código-fonte.

## Fora do escopo atual

- Interface gráfica.
- Empacotamento em executável Windows.
- Servidor próprio.
- Infraestrutura paga.
- Distribuição de versão modificada antes da validação técnica.

## Critério de conclusão

O Maxcast Assist deverá receber eventos confiáveis de autorização,
conexão e encerramento, sem depender do PID do processo auxiliar.
