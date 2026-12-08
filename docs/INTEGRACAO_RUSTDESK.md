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
