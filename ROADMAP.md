# Roadmap — Maxcast Assist

## Objetivo

Desenvolver um aplicativo próprio de suporte remoto com identidade visual Maxcast, usando o RustDesk OSS como mecanismo de acesso remoto. O projeto deve priorizar ferramentas gratuitas e open source, sem custos pessoais obrigatórios.

## Fase 1 — Prova de conceito

- [x] Instalar RustDesk no Linux Mint.
- [x] Instalar RustDesk no Windows 10.
- [x] Validar conexão entre os dois computadores.
- [ ] Testar controle de mouse e teclado de ponta a ponta.
- [ ] Validar autorização explícita e encerramento da sessão pelo cliente.
- [ ] Avaliar estabilidade da conexão em uso prolongado.

**Status:** conexão multiplataforma comprovada na prova de conceito. Os testes de controle, autorização, encerramento e estabilidade ainda precisam ser formalizados.

## Fase 2 — Pesquisa e integração com o RustDesk

- [x] Investigar os parâmetros de linha de comando do RustDesk.
- [x] Confirmar a consulta do ID local com `--get-id`.
- [ ] Validar uma conexão real iniciada por `--connect` a partir do Maxcast Assist.
- [x] Implementar no código-fonte do RustDesk o envio dos eventos `connected` e `disconnected`.
- [x] Compilar o binário RustDesk modificado para Linux.
- [x] Definir comunicação local entre RustDesk e Maxcast Assist por socket Unix e mensagens JSON.
- [ ] Confirmar em uma conexão real que o RustDesk modificado emite os eventos automaticamente.
- [ ] Avaliar a necessidade de servidor próprio e comparar alternativas de infraestrutura.
- [ ] Revisar licenciamento, redistribuição e custos da solução.

**Status:** integração IPC implementada no código e compilada. O caminho de eventos foi validado com mensagens simuladas; a emissão real durante uma sessão remota ainda não foi comprovada.

## Fase 3 — Definição tecnológica

- [x] Escolher Python e PySide6 para a interface desktop inicial.
- [x] Definir o RustDesk OSS modificado como mecanismo remoto.
- [x] Definir IPC por socket Unix para o protótipo Linux.
- [ ] Definir e implementar o mecanismo equivalente de IPC no Windows.
- [ ] Definir configuração portátil dos caminhos do executável e das bibliotecas do RustDesk.
- [ ] Definir estratégia de instalação, atualização e distribuição para Linux e Windows.

## Fase 4 — MVP

- [x] Criar a estrutura inicial da interface com identidade visual Maxcast.
- [x] Implementar a estrutura de abas para múltiplas sessões simultâneas.
- [x] Implementar no painel o tratamento dos eventos IPC `connected` e `disconnected`.
- [x] Testar localmente a criação e remoção de abas com eventos IPC simulados.
- [ ] Implementar a página funcional de conexão remota.
- [ ] Integrar a inicialização do binário RustDesk modificado à interface.
- [ ] Ligar o botão de conexão ao comando do RustDesk e tratar erros de execução.
- [ ] Validar a identificação e o acompanhamento de sessões com eventos reais.
- [ ] Implementar o fluxo de solicitação e autorização explícita do atendimento.
- [ ] Exibir claramente o estado da sessão e permitir que o cliente encerre o acesso.
- [ ] Definir se a visualização remota permanecerá na janela do RustDesk ou será incorporada ao Maxcast Assist.

**Status:** interface, abas e gerenciamento local de eventos estão implementados. A página de conexão ainda é um placeholder; o painel ainda não inicia nem controla o RustDesk pelo fluxo da interface.

## Fase 5 — Segurança e testes

- [ ] Testar permissões, consentimento e autorização explícita do usuário atendido.
- [ ] Garantir que não exista acesso remoto oculto ou persistente sem autorização.
- [ ] Verificar proteção de credenciais e dados de conexão.
- [ ] Testar falhas de comunicação IPC e encerramento inesperado dos processos.
- [ ] Testar várias sessões simultâneas, incluindo desconexões independentes.
- [ ] Revisar logs, privacidade e retenção de informações.
- [ ] Validar compatibilidade e comportamento no Windows.
- [ ] Executar testes de ponta a ponta em Linux e Windows.

## Fase 6 — Infraestrutura e distribuição

- [ ] Definir a infraestrutura de conexão adequada ao cenário de uso.
- [ ] Configurar servidores próprios somente se forem necessários e aprovados.
- [ ] Preparar pacote/instalador para Windows.
- [ ] Preparar distribuição para Linux.
- [ ] Testar instalação, atualização e desinstalação.
- [ ] Realizar revisão final de segurança, licenciamento e custos.

## Próximas tarefas

1. Integrar o caminho configurável do binário RustDesk modificado e suas bibliotecas à classe `RustDesk`.
2. Criar a página funcional de conexão remota no Maxcast Assist.
3. Validar a inicialização e o comando de conexão pelo painel.
4. Quando houver acesso ao segundo computador, testar uma sessão real e confirmar os eventos automáticos de conexão e desconexão.
5. Só então avançar para autorização explícita, encerramento pelo cliente e testes de estabilidade.

## Regra de desenvolvimento

Nenhuma fase será considerada concluída sem testes correspondentes. Testes simulados validam apenas o componente simulado e não substituem testes de ponta a ponta.

A implementação não deverá permitir acesso remoto oculto ou sem autorização explícita do usuário atendido. O projeto deve priorizar ferramentas gratuitas e open source, sem exigir investimento pessoal ou serviços pagos obrigatórios.
