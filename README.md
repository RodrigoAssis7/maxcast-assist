# Maxcast Assist

Aplicativo de suporte remoto e assistência técnica para uso autorizado pela equipe de suporte da Maxcast.

> **Status:** planejamento e validação técnica. Ainda não é um produto pronto para uso em atendimentos reais.

## Objetivo

Construir uma solução de suporte remoto que permita ao técnico auxiliar um usuário mediante solicitação e autorização explícita, com controles de segurança e possibilidade de auditoria.

## Escopo inicial (MVP)

- Aplicativo cliente para Windows.
- Geração ou apresentação de um código temporário de sessão.
- Aprovação explícita da conexão pelo usuário atendido.
- Compartilhamento de tela e controle remoto somente durante a sessão autorizada.
- Indicador visível de sessão ativa e opção para encerrá-la.
- Infraestrutura de conexão sob administração autorizada.
- Registro mínimo de eventos da sessão, sem coletar conteúdo desnecessário.

## Diretrizes de segurança

- Nenhum acesso oculto, persistente ou sem consentimento.
- O usuário atendido deve iniciar ou aprovar cada sessão e poder encerrá-la.
- Códigos de sessão devem ser temporários e não funcionar como credenciais permanentes.
- Comunicação protegida por criptografia e configuração segura do servidor.
- Segredos, senhas, chaves privadas e dados de clientes não devem ser versionados.
- Testes iniciais somente em máquinas e redes autorizadas, com dados fictícios.
- Antes de qualquer implantação, revisar segurança, privacidade, licenças e políticas internas da empresa.

## Estratégia técnica

A primeira hipótese é avaliar o **RustDesk** como mecanismo de acesso remoto, em vez de implementar do zero captura de tela, transporte de vídeo, entrada de mouse/teclado e travessia de NAT.

A escolha final depende de uma prova de conceito, dos requisitos de personalização, da infraestrutura e da compatibilidade das licenças. Qualquer distribuição de componentes modificados deverá cumprir as respectivas licenças, incluindo as obrigações aplicáveis da AGPL quando pertinente.

## Plataformas

- Desenvolvimento: Linux Mint no ThinkPad.
- Testes do cliente: Windows 10 em computador autorizado.
- Repositório: GitHub.

## Etapas

1. Documentar requisitos e limites de segurança.
2. Validar uma conexão de teste com a tecnologia selecionada.
3. Definir arquitetura cliente, servidor e fluxo de autorização.
4. Implementar e testar o MVP Windows.
5. Realizar revisão de segurança e licenças antes de qualquer piloto.

## Aviso

Este projeto é um protótipo em desenvolvimento. Não deve ser usado para acessar computadores de clientes ou sistemas corporativos até que exista autorização formal, validação técnica e aprovação dos responsáveis pela infraestrutura e segurança.

## Licença

A licença deste repositório ainda não foi definida. Isso não altera as licenças dos componentes de terceiros que venham a ser utilizados.
