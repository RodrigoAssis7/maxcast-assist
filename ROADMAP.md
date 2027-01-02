# Roadmap — Maxcast Assist

_Atualizado em 2027-01-01, a partir do estado real do repositório no GitHub._

## Objetivo

Aplicativo próprio de suporte remoto com identidade visual Maxcast, usando o RustDesk OSS modificado como mecanismo de acesso remoto. Dois aplicativos: o completo, só para administradores/funcionários da Max (dashboard, conexão remota, atendimentos em abas, histórico, configurações, sobre), e o simples do cliente (só o código dele, configurações limitadas e ajuda), pensado para clientes mais velhos. O técnico conecta pelo código e controla mouse/teclado do computador pessoal do cliente. Ferramentas gratuitas/open source, sem serviços pagos.

## Estado salvo no GitHub (2027-01-01)

- **`main` em `e1b8fd6`** — PR #1 (tela do cliente) e PR #2 (atividade recente, histórico, atendimentos com abas, configurações reais, sobre, pacote visual, configurações limitadas do cliente) mergeados. 152 testes nessa base.
- **PR #3 aberto, sem merge** — branch `feat/pacote-funcionarios`, head `057e820`: sobre dos funcionários com diagnóstico, Conexão Remota v3, barra de código no Acesso rápido do Dashboard, recuperação segura do socket IPC e a tentativa de conexão dentro do app. O head é uma **reversão para a árvore exata do commit `472db4e`** (233 testes), feita a pedido do Rodrigo depois dos testes reais de 2026-12-25. **A integração da janela está pausada nessa versão.**
- **PR #4 aberto, sem merge** — branch `feat/windows-compatibilidade`, base na branch do PR #3 (head inicial `d502c1f`, depois roadmap `25ea198` e recuperação do encaixe): compatibilidade Windows 10/11 no lado Python (IPC TCP local autenticado, caminhos `%LOCALAPPDATA%`, `rustdesk.exe`, janela via APIs nativas com fallback), `patches/rustdesk-windows-ipc.patch` para o fork, `docs/WINDOWS.md` e `requirements.txt`. 259 testes Linux passando após a recuperação do encaixe. **Nada foi compilado nem executado em Windows real ainda.**
- Fork do RustDesk: fica só na máquina do Rodrigo (`~/Documentos/rustdesk-source/rustdesk`, branch `maxcast-assist-integration`, último commit confirmado `95ceafd`). O patch de IPC Windows **ainda não foi aplicado** lá (em 2027-01-01 uma vírgula antes do `cd` impediu baixar a branch nova, então o arquivo do patch ainda não existia na máquina dele). Arquivos não rastreados do fork (`.pkgconfig/`, `return,`, `src/server/connection.rs.maxcast-bak`, `{}`) e `app/ui/main.py.bak` são intocáveis.

## O que funciona de verdade (confirmado em conexão real)

- IPC entre RustDesk modificado e Maxcast no Linux: socket Unix com permissões restritas, eventos `authorization_pending`/`connected`/`disconnected` com `peer_id`/`peer_name`, dispositivo aparece em Atendimentos e o cronômetro conta. Confirmado em conexão real (documentação de 2026-12-25 e testes reais).
- Aba da sessão aparece ao conectar, com nome/código e cronômetro; alternar entre abas não desconecta.
- Dashboard, Conexão Remota, Atendimentos, Histórico (busca/filtros), Configurações reais (tema, caminho do RustDesk, nome do técnico gravado no atendimento, retenção com opções prontas, exportar CSV, bandeja, iniciar com o sistema), Sobre dos funcionários e do cliente, temas claro/escuro no padrão visual aprovado.
- Atendimentos persistidos em SQLite com início/fim/duração/status e recuperação de interrompidos.
- Fechar o Maxcast Assist com a sessão encaixada travada devolve a janela do RustDesk para janela separada, onde a conexão funciona normalmente — a conexão em si está viva; a trava é estar encaixada durante a conexão/autorização.

## Problema central aberto: janela remota dentro do app

Destino aprovado: uma aba por aparelho com a tela remota **dentro** da janela do Maxcast, alternando entre conexões sem desconectar. Hoje o encaixe (reparent X11 via `XReparentWindow`) **nunca ficou utilizável estável** em teste real:

- Descoberta de 2026-12-25: localmente existe **uma única janela grande do RustDesk** — a própria janela da sessão. A janela "Seu Computador" vista nas fotos era o RustDesk dentro da área remota, não uma segunda janela local.
- Encaixar cedo (durante senha/autorização): cliques voltaram na versão `472db4e`, mas a conexão trava em "Conectando..." mesmo aceitando no outro PC, e a desconexão externa não atualiza a aba.
- Encaixar tarde (depois do `connected`): conecta, mas imagem e mouse congelam, com fantasma/duplicação.
- Tentativas posteriores (`e423e15`, `274461f`) pioraram ou repetiram o sintoma e foram revertidas para `472db4e` via `057e820`. Não iterar nisso sem mudar uma coisa por vez e validar no teste real.
- Alternativas registradas: corrigir o reparent (Rota A, atual), integração nativa no fork desenhando na área entregue pelo Maxcast (Rota B, destino recomendado se o reparent for frágil demais — ver `docs/INTEGRACAO_RUSTDESK.md`), ou janela separada administrada pelas abas como plano B funcional.

## Prazo imediato — teste de 2027-01-02

Só há até **amanhã, 2027-01-02**, para fechar a integração: um rapaz vem olhar o PC do Rodrigo e depois ele fica sem o outro computador para testar. A integração precisa estar funcionando nesse teste real. Ordem prática:

1. Baixar a branch `feat/windows-compatibilidade` e aplicar `patches/rustdesk-windows-ipc.patch` no fork (esperar `PATCH-OK`); conferir com `grep -n MAXCAST_ASSIST src/server/connection.rs` (só dois pontos: linhas ~2029 e ~7379).
2. Abrir o Maxcast no Linux (fechar o antigo por completo antes — instância única) e conferir que nada regrediu: Dashboard, abas, código, configurações.
3. Testar a conexão real com o outro PC: conectar pelo código, aceitar no outro lado, observar aba/cronômetro, mouse/teclado em tempo real, sem fantasma, encerrar e ver a aba sumir e o atendimento finalizar. Guardar o log de encaixe (`~/.local/share/maxcast-assist/encaixe.log`) e os eventos IPC com horário.
4. Se o encaixe falhar, plano B no mesmo teste: janela separada administrada pelas abas (aba, cronômetro, atendimento e histórico funcionando, tela na janela do RustDesk) — integração utilizável mesmo sem encaixe.

## Recuperação do encaixe preparada para o teste (2027-01-01, noite)

- Encaixe automático **só depois do IPC `connected` + 2s de estabilização**. Antes disso (senha/autorização) a janela fica separada e utilizável, com a aba explicando — encaixar nessa fase era o travamento em "Conectando..." do teste real.
- Encaixe forçado pelo botão antes do `connected`: se ele não chegar em 15s, o app **libera sozinho** para janela separada, sem perder aba/atendimento/cronômetro, e não re-encaixa sozinho.
- Aba encaixada tem botão visível **Janela separada** (escape se a imagem congelar) e vigia de saúde do encaixe (pai errado/desmapeada por 3 ticks libera sozinho).
- Sem IPC `connected` por 45s com janela identificada: confirma o atendimento mantendo janela separada, sem encaixe automático.
- Roteiro em `docs/TESTE_INTEGRACAO_2027-01-02.md`. **Nada disso está provado em teste real ainda** — a prova é o teste de 2027-01-02.

## O que falta (depois do teste de amanhã)

- [ ] Janela remota dentro do app utilizável estável (mouse/teclado em tempo real, sem travar em "Conectando...", sem fantasma, foco e redimensionamento corretos).
- [ ] Múltiplas sessões reais simultâneas: alternar sem desconectar, encerrar uma sem afetar as outras, desconexão externa fecha a aba e para o cronômetro, reconexão e recuperação de falhas.
- [ ] Windows de verdade: compilar o `rustdesk.exe` modificado com o patch, abrir o Maxcast no Windows 10/11, IPC autenticado real, encaixe ou fallback explícito, duas sessões. Checklist no fim de `docs/WINDOWS.md`.
- [ ] App do cliente: garantir o RustDesk host pronto para receber conexão ao abrir; instalação sem Python manual.
- [ ] Segurança: autenticação de quem conecta no socket Linux, revisão de logs/privacidade/retenção (LGPD), nenhuma conexão sem autorização.
- [ ] Distribuição: executáveis/instaladores Linux e Windows incluindo o RustDesk, instalação limpa em outro computador, desinstalação.
- [ ] Reprodutibilidade: patches/scripts de build do fork versionados, licença definida (AGPL), README/ARCHITECTURE refletindo o estado real, avaliar CI.
- [ ] Servidor de atualizações (o botão hoje avisa honestamente que não existe).
- [ ] Merge dos PRs #3 e #4 somente com aprovação explícita do Rodrigo, depois de validados em teste real.

**Definição de conclusão** (checklist de 2026-12-27): demonstração completa instalada em outro computador, com duas sessões reais independentes — abrir, digitar o código, aba correta, controlar, mais de uma simultaneamente, encerrar uma sem interferir na outra, registros corretos, cliente instalando sem Python nem configuração manual e recuperação de falhas.

## Regras

- Nenhuma fase é concluída só por código/testes automatizados: comportamento que depende da máquina real só vale com teste real.
- Sem acesso remoto oculto ou sem autorização explícita do usuário atendido.
- Merge e exclusão de branch só com autorização explícita; commit/push na branch de trabalho autorizados.
- Não tocar nos arquivos protegidos listados acima; sem códigos/senhas reais em commits, logs ou documentos.

## Estado 2027-01-02 (tarde) — login/aceite Windows aberto

Head `774ed9c`, PR #4 sem merge, 368 testes. Funciona: download único integrado, pacote Linux instalado, Cliente Windows mostrando código sem erro. Não funciona em teste real: pedido de aceite não chega no Windows e tela branca persiste no ThinkPad, mesmo com a estratégia `--noinstall` + `password-click`. Detalhe, evidências e causas descartadas em `docs/ESTADO_2027-01-02.md`. Rodrigo levou essa parte ao ChatGPT dele com handoff completo; escala/barra de tarefas também com o GPT. Não construir versão paralela sem ele trazer a resposta.
