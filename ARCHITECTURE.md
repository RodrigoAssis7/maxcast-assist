# Arquitetura — Maxcast Assist

## 1. Visão geral

O Maxcast Assist será um aplicativo de suporte remoto desenvolvido para
facilitar o atendimento técnico da Maxcast.

O objetivo é permitir que um atendente autorizado visualize e controle
o computador de um cliente mediante autorização explícita.

## 2. Objetivos do MVP

- Aplicativo cliente para Windows.
- Identificação da sessão por código.
- Solicitação de conexão pelo atendente.
- Autorização explícita do cliente.
- Visualização remota da tela.
- Controle remoto de mouse e teclado, mediante permissão.
- Encerramento da sessão pelo cliente.
- Interface com identidade visual da Maxcast.

## 3. Arquitetura proposta

### Cliente

Aplicativo executado no computador do cliente.

Responsabilidades:
- Apresentar a interface do Maxcast Assist.
- Exibir o código de conexão.
- Solicitar autorização para acesso remoto.
- Informar quando uma sessão estiver ativa.
- Permitir o encerramento da conexão.

### Infraestrutura remota

Responsável pelos componentes necessários para estabelecer
e manter as conexões remotas.

RustDesk será avaliado como tecnologia-base para essa camada.

### Servidor

Camada futura para funcionalidades próprias da Maxcast, como:
- Gerenciamento de sessões.
- Autenticação de atendentes.
- Registro de eventos.
- Administração e monitoramento.

## 4. Tecnologias candidatas

- RustDesk: tecnologia de acesso remoto a ser validada.
- Git: controle de versão.
- GitHub: hospedagem do código.
- Linux Mint: ambiente principal de desenvolvimento.
- Windows: plataforma inicial de execução do cliente.

As tecnologias definitivas serão confirmadas após as provas de conceito.

## 5. Segurança

O sistema deverá seguir os seguintes princípios:

- Nenhum acesso remoto sem autorização do cliente.
- Indicação visível de sessão ativa.
- Possibilidade de encerrar a sessão a qualquer momento.
- Proteção das credenciais e dos dados de conexão.
- Controle de permissões.
- Registro de eventos relevantes.
- Nenhuma funcionalidade de acesso oculto ou persistente sem consentimento.

## 6. Licenciamento

Antes de distribuir uma versão personalizada, será necessário
avaliar as condições de licenciamento do RustDesk e de todos
os componentes utilizados.

## 7. Etapas técnicas

1. Validar o funcionamento do RustDesk em dois computadores.
2. Avaliar a possibilidade de personalização da experiência.
3. Definir a tecnologia da interface própria.
4. Desenvolver o fluxo de autorização e conexão.
5. Implementar e testar o MVP.
6. Avaliar a implantação da infraestrutura própria.

## 8. Decisões pendentes

- Tecnologia definitiva da interface.
- Modelo de integração com o RustDesk.
- Necessidade de servidor próprio.
- Modelo de autenticação dos atendentes.
- Estratégia de distribuição e atualização do aplicativo.
