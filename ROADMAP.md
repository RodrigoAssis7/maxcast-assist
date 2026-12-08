# Roadmap — Maxcast Assist

## Fase 1 — Prova de conceito
- [x] Instalar RustDesk no Linux Mint.
- [x] Instalar RustDesk no Windows 10.
- [x] Validar conexão entre os dois computadores.
- [ ] Testar controle de mouse e teclado.
- [ ] Validar autorização e encerramento da sessão.
- [ ] Avaliar estabilidade da conexão.

## Fase 2 — Pesquisa de integração
- [ ] Investigar os parâmetros de linha de comando do RustDesk.
- [ ] Verificar como consultar o ID e iniciar uma conexão.
- [ ] Avaliar configuração de servidor próprio.
- [ ] Comparar cliente externo configurado e cliente personalizado.
- [ ] Analisar licenciamento e custos.
- [ ] Definir estratégia de integração.

## Fase 3 — Definição tecnológica
- [ ] Escolher tecnologia da interface.
- [ ] Definir comunicação entre a interface e o RustDesk.
- [ ] Definir estrutura do cliente Windows.
- [ ] Definir estratégia de instalação e atualização.

## Fase 4 — MVP
- [ ] Criar interface com identidade visual Maxcast.
- [ ] Implementar identificação da sessão.
- [ ] Implementar fluxo de solicitação e autorização.
- [ ] Integrar o mecanismo de acesso remoto.
- [ ] Exibir indicador de sessão ativa.
- [ ] Permitir encerramento pelo cliente.

## Fase 5 — Segurança e testes
- [ ] Testar permissões e consentimento.
- [ ] Verificar proteção de credenciais.
- [ ] Testar falhas e encerramento inesperado.
- [ ] Revisar logs e privacidade.
- [ ] Validar compatibilidade com Windows.

## Fase 6 — Infraestrutura e distribuição
- [ ] Definir infraestrutura de conexão.
- [ ] Configurar servidores, se necessário.
- [ ] Preparar instalador Windows.
- [ ] Testar atualização e desinstalação.
- [ ] Realizar revisão final de segurança e licenciamento.

## Regra de desenvolvimento

Nenhuma fase será considerada concluída sem testes.
A implementação não deverá permitir acesso remoto oculto
ou sem autorização explícita do usuário atendido.
