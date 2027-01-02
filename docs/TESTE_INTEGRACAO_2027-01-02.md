# Roteiro do teste real de integração — 2027-01-02

Objetivo: provar a integração com o outro PC enquanto ele ainda está
disponível. Regra de ouro: **mudar uma coisa por vez** e guardar o log.

## Antes de começar

- Feche o Maxcast Assist antigo por completo (instância única: se ficar
  aberto, o novo comando só conversa com o antigo).
- Não cole códigos/senhas reais em chat, commit ou log compartilhado.

## 1. Atualizar e aplicar o patch do fork (um bloco só)

```bash
cd ~/Documentos/maxcast-assist && git fetch origin && git checkout feat/windows-compatibilidade && git pull --no-rebase origin feat/windows-compatibilidade && ls patches/ && cd ~/Documentos/rustdesk-source/rustdesk && git checkout maxcast-assist-integration && git apply --check ~/Documentos/maxcast-assist/patches/rustdesk-windows-ipc.patch && git apply ~/Documentos/maxcast-assist/patches/rustdesk-windows-ipc.patch && echo PATCH-OK
```

Esperado: terminar com `PATCH-OK`. Se o `git apply` recusar por
contexto, pare e anote a mensagem exata — não force.

## 2. Abrir o Maxcast no Linux e conferir sem regressão

```bash
cd ~/Documentos/maxcast-assist && source .venv/bin/activate && python -m app.ui.main
```

Esperado: Dashboard, abas, código e Configurações iguais a antes.
Se algo mudar aqui, é regressão: foto + log, e não siga para o teste.

## 3. Conexão real com o outro PC

1. Digite o código do outro PC e clique Conectar.
2. Esperado novo: a aba aparece aguardando e a tela do RustDesk abre
   em **janela separada**. Autorize/digite a senha **nela**. Isso é de
   propósito: encaixar nessa fase travava em "Conectando...".
3. Aceite no outro PC. Esperado: aba/cronômetro confirmam e, cerca de
   2 segundos depois do `connected`, a tela entra sozinha dentro da aba.
4. Dentro da aba, confira nesta ordem: imagem mexe em tempo real,
   mouse acompanha, clique responde, teclado digita, sem fantasma,
   trocar de aba e voltar não desconecta nem congela.
5. Encerre: aba some, atendimento finaliza no Histórico.

## 4. Se travar ou congelar (não fica preso)

- Clique em **Janela separada** na barra da aba: a tela volta para a
  janela do RustDesk sem encerrar conexão, aba, atendimento ou
  cronômetro. Continue o atendimento nela.
- Se o encaixe for forçado pelo botão **Tentar encaixar** antes de
  confirmar e o `connected` não chegar em 15s, o app libera sozinho
  para janela separada e avisa na tela.
- Não clique Tentar encaixar de novo no mesmo teste sem anotar o que
  aconteceu: uma mudança por vez.

## 5. Capturar o log (um bloco só, depois do teste)

```bash
cp ~/.local/share/maxcast-assist/encaixe.log ~/Documentos/encaixe-teste-2027-01-02.log && tail -n 120 ~/Documentos/encaixe-teste-2027-01-02.log
```

Guarde também: horário de cada passo, o que a tela mostrou e fotos.
Sem código/senha reais nas fotos compartilhadas.

## Plano B (se o encaixe falhar de novo)

Janela separada administrada pelas abas já é integração utilizável:
aba, cronômetro, atendimento e histórico funcionando, tela na janela
do RustDesk. Não perca o dia tentando encaixar: registre o log e
termine o teste no plano B.
