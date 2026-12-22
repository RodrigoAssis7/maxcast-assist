# Roadmap — Maxcast Assist

## Objetivo

Desenvolver um aplicativo próprio de suporte remoto com identidade visual Maxcast, usando o RustDesk OSS como mecanismo de acesso remoto. O projeto prioriza ferramentas gratuitas e open source, sem custos pessoais obrigatórios ou dependência de serviços pagos.

## Fase 1 — Prova de conceito

- [x] Instalar e executar o RustDesk no Linux Mint.
- [x] Instalar o RustDesk no Windows 10.
- [x] Validar conexão entre os dois computadores.
- [x] Confirmar compartilhamento de tela e controle remoto em uma sessão autorizada.
- [x] Confirmar que o usuário do computador remoto precisa aceitar a conexão de teste.
- [ ] Formalizar o teste de encerramento da sessão pelo usuário remoto.
- [ ] Avaliar estabilidade da conexão em uso prolongado.

**Status:** prova de conceito multiplataforma realizada. Uma conexão real iniciada pela interface do Maxcast Assist também foi utilizada para visualizar e controlar o computador remoto após a aceitação do usuário. O teste prolongado e a validação formal do encerramento pelo lado atendido continuam pendentes.

## Fase 2 — Pesquisa e integração com o RustDesk

- [x] Investigar os parâmetros de linha de comando do RustDesk.
- [x] Implementar consulta do ID local com `--get-id`.
- [x] Implementar abertura de conexão com `--connect` pela classe Python.
- [x] Implementar validação do ID remoto e tratamento de erros básicos de execução.
- [x] Integrar a inicialização do RustDesk à aplicação, incluindo diretório de trabalho e ambiente de bibliotecas.
- [x] Implementar no código-fonte do RustDesk o envio dos eventos `connected` e `disconnected` por socket Unix.
- [x] Incluir `peer_id`, `peer_name` e `peer_platform` no evento `connected`.
- [x] Compilar o binário RustDesk modificado para Linux.
- [x] Implementar o servidor IPC local no Maxcast Assist, com validação de mensagens e permissões restritas do socket.
- [x] Criar testes automatizados para o protocolo IPC e seu servidor.
- [ ] Confirmar em uma conexão real que o binário modificado emite os eventos automaticamente e que os dados do dispositivo remoto chegam corretamente.
- [ ] Avaliar a necessidade de servidor próprio e comparar alternativas de infraestrutura.
- [ ] Revisar licenciamento, redistribuição e custos da solução.

**Status:** integração de linha de comando, código-fonte dos eventos, compilação Linux e recepção IPC implementados. Os testes automatizados cobrem o protocolo e o servidor com eventos controlados; a emissão automática pelo binário modificado durante uma conexão real ainda precisa ser confirmada.

## Fase 3 — Definição tecnológica

- [x] Escolher Python e PySide6 para a interface desktop inicial.
- [x] Definir o RustDesk OSS modificado como mecanismo remoto.
- [x] Definir IPC por socket Unix e mensagens JSON para o protótipo Linux.
- [ ] Definir e implementar mecanismo equivalente de IPC no Windows.
- [ ] Definir configuração portátil dos caminhos do executável e das bibliotecas do RustDesk.
- [ ] Definir estratégia de instalação, atualização e distribuição para Linux e Windows.

**Status:** arquitetura inicial do protótipo Linux definida e implementada. A portabilidade para Windows e a estratégia de distribuição continuam em aberto.

## Fase 4 — MVP

- [x] Criar a estrutura da interface com identidade visual Maxcast.
- [x] Implementar navegação entre as páginas principais da aplicação.
- [x] Implementar consulta e apresentação do ID local do RustDesk.
- [x] Integrar o fluxo de conexão remota à interface.
- [x] Implementar estrutura de abas para múltiplas sessões simultâneas.
- [x] Implementar tratamento dos eventos IPC `connected` e `disconnected` na interface.
- [x] Implementar feedback visual do estado das sessões.
- [x] Testar criação, duplicidade e remoção independente de abas com eventos simulados.
- [x] Testar bloqueio de conexão com o próprio ID e validação do ID remoto.
- [ ] Validar múltiplas conexões remotas reais simultâneas.
- [ ] Confirmar o recebimento dos eventos reais do binário modificado e associá-los às abas corretas.
- [x] Implementar persistência local dos atendimentos com SQLite.
- [x] Exibir atendimentos em andamento e histórico persistente.
- [ ] Registrar início, fim, duração, identificação do dispositivo remoto e técnico responsável.
- [ ] Implementar tratamento de sessões interrompidas por falha ou encerramento inesperado.
- [ ] Refinar o fluxo de autorização explícita e a opção de encerramento pelo usuário atendido.
- [ ] Definir se a visualização remota permanecerá na janela do RustDesk ou será incorporada ao Maxcast Assist.

**Status:** interface desktop funcional, conexão remota integrada, gerenciamento visual de múltiplas sessões e persistência SQLite implementados. As páginas Atendimentos e Histórico exibem os registros persistidos, incluindo o sistema operacional do dispositivo remoto. Os testes automatizados cobrem o banco, o IPC e a interface. A confirmação automática dos eventos em uma conexão RustDesk real e o teste de múltiplas sessões reais continuam pendentes.

## Fase 5 — Segurança e testes

- [x] Restringir as permissões do socket IPC local no Linux.
- [x] Validar formato, tamanho e tipos básicos das mensagens IPC.
- [x] Criar testes automatizados para IPC, integração de linha de comando e gerenciamento de sessões na interface.
- [ ] Testar permissões, consentimento e autorização explícita do usuário atendido em diferentes cenários.
- [ ] Garantir que não exista acesso remoto oculto ou persistente sem autorização.
- [ ] Verificar proteção de credenciais e dados de conexão.
- [ ] Testar falhas de comunicação IPC e encerramento inesperado dos processos.
- [ ] Testar várias sessões simultâneas reais, incluindo desconexões independentes.
- [ ] Revisar logs, privacidade e retenção de informações.
- [ ] Validar compatibilidade e comportamento no Windows.
- [ ] Executar testes de ponta a ponta em Linux e Windows.

**Status:** controles básicos e testes automatizados implementados no protótipo Linux. A validação de segurança completa e os testes de ponta a ponta ainda estão pendentes.

## Fase 6 — Infraestrutura e distribuição

- [ ] Definir a infraestrutura de conexão adequada ao cenário de uso.
- [ ] Avaliar alternativas gratuitas e open source antes de qualquer contratação.
- [ ] Configurar servidores próprios somente se forem necessários e aprovados.
- [ ] Preparar pacote/instalador para Windows.
- [ ] Preparar distribuição para Linux.
- [ ] Testar instalação, atualização e desinstalação.
- [ ] Realizar revisão final de segurança, licenciamento e custos.

**Status:** não iniciada. Nenhum serviço pago ou servidor próprio é requisito aprovado nesta etapa.

## Próximas tarefas

1. Confirmar em uma conexão RustDesk real o envio automático dos eventos `connected` e `disconnected` pelo socket IPC.
2. Validar se `peer_id`, `peer_name` e `peer_platform` chegam corretamente e são persistidos no atendimento.
3. Testar múltiplas conexões reais simultâneas e desconexões independentes.
4. Validar persistência dos registros após reiniciar a aplicação e recuperação de atendimentos interrompidos.
5. Completar os testes de encerramento pelo usuário remoto, duração do atendimento e identificação do técnico.

## Regra de desenvolvimento

Nenhuma fase será considerada concluída sem os testes correspondentes. Testes simulados validam apenas o componente simulado e não substituem testes reais de ponta a ponta. O status de cada item deve refletir o que foi efetivamente implementado e verificado.

A implementação não deverá permitir acesso remoto oculto ou sem autorização explícita do usuário atendido. O projeto deve priorizar ferramentas gratuitas e open source, sem exigir investimento pessoal ou serviços pagos obrigatórios.
