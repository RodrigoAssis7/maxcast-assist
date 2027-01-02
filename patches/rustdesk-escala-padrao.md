# RustDesk: modo de exibição padrão ao conectar (tela cortada)

Estado: instrução para aplicar no fork na máquina do Rodrigo.
Nada disto foi aplicado nem compilado fora da máquina dele.

## Problema

A janela do RustDesk encaixada já ocupa a área inteira da aba
(geometria exata conferida no log, ex.: pedido = obtido). Mesmo
assim a imagem remota aparece menor, com margens pretas e corte
inferior: é o modo de exibição/escala interno do RustDesk, que
mantém a tela remota em tamanho/proporção próprios dentro da
janela. Do lado do Maxcast não dá para mudar essa escala.

## Conferência rápida no teste (sem recompilar)

Na barra de ferramentas da sessão do RustDesk, trocar o modo de
exibição para a opção de ajustar/escalar à janela (adaptive /
ajustar à tela) e ver se a imagem passa a preencher a área. Se
preencher, a causa está confirmada e o passo abaixo só torna
isso o padrão.

## Tornar padrão no fork

Na branch `maxcast-assist-integration`, localizar onde o modo de
exibição da sessão é definido:

```bash
cd ~/Documentos/rustdesk-source/rustdesk
grep -rn "view_style\|view-style\|ViewStyle\|adaptive" \
  src flutter/lib 2>/dev/null | head -40
```

Ajustar o valor padrão da sessão nova para o modo adaptativo
(ajustar/escalar à janela), sem remover as outras opções da
interface e sem tocar nos arquivos protegidos
(`.pkgconfig/`, `return,`, `src/server/connection.rs.maxcast-bak`,
`{}`). Depois recompilar o binário modificado do jeito já usado
no projeto e repetir o teste real: conectar, esperar o encaixe
automático e conferir imagem preenchendo a área, mouse e
teclado respondendo dentro do encaixe.

## Borda preta ao redor (letterbox)

Observação do Rodrigo (02/01): parece que o RustDesk coloca uma
borda preta em volta da janela. É o fundo preto da janela Flutter
aparecendo nas sobras: no modo adaptativo a imagem remota mantém
a proporção original (ex.: 16:9) dentro de uma área com outro
formato, e a diferença vira faixa preta dos lados ou em cima/
embaixo. Não é moldura do gerenciador de janelas.

Do lado do Maxcast, a área da sessão foi ampliada (sidebar e
cabeçalho somem na página da sessão) para o formato ficar perto
do 16:9 e a faixa encolher ao mínimo. Eliminar de vez só no
fork, escolhendo uma destas, no cálculo de escala do canvas
(`flutter/lib/models/model.dart`, `CanvasModel.updateViewStyle`):

1. Preencher cortando (crop): usar a maior razão entre largura e
   altura em vez da menor — some a borda, mas corta um pedaço
   da tela remota (não recomendado para suporte).
2. Esticar (stretch): escalar X e Y independentes — preenche sem
   corte, deforma levemente a imagem.
3. Fundo na cor do Maxcast: trocar o fundo preto do canvas pelo
   azul-marinho do tema — a faixa continua, mas some visualmente
   dentro da aba. É a opção segura recomendada se a faixa
   restante incomodar.

## Atualização 02/01 (bordas pretas, sem sidebar aprovado)

Do lado do Maxcast, o overlay agora é dimensionado na
proporção da tela remota (16:9 + barra do RustDesk) e
centrado na área: a imagem preenche a janela do RustDesk sem
faixa preta interna e sem corte (barra de tarefas remota
visível), e a sobra lateral da área é o fundo azul-marinho do
Maxcast, não preto. A config gravada antes de conectar ganhou
`collapse-toolbar = 'Y'` (global e peer), além de
`view-style = 'adaptive'`.

Se mesmo assim sobrar faixa (tela remota fora de 16:9) e o
objetivo for preencher a área inteira, só no fork: em
`flutter/lib/models/model.dart`, no cálculo de escala do
`CanvasModel` (modo adaptativo), trocar a razão única
`min(larguraCanvas/larguraRemota, alturaCanvas/alturaRemota)`
por razões independentes por eixo (stretch) ou pela maior
razão (crop, corta conteúdo — não recomendado). Nada disto
foi aplicado nem compilado no fork.

## Atualização 02/01 (janela inteira na aba)

Pedido do Rodrigo com foto do teste: a janela do RustDesk tem
que abrir inteira dentro da tela do Maxcast, preenchendo a
área da aba de ponta a ponta, sem sobra vazia em volta e sem
cortar a tela do outro PC. Do lado do Maxcast, o overlay
agora ocupa exatamente o retângulo inteiro da área da sessão
(largura e altura totais), maximizado contido nele, sem
centrar menor na proporção remota.

Compromisso assumido: preencher de ponta a ponta sem cortar
vem antes de não deformar. Se a proporção remota diferir da
área, a escala adaptativa pode deixar faixa interna; fechar
100% sem corte é o stretch no fork (razões independentes por
eixo no `CanvasModel`, item 2 acima), que deforma levemente.
Nada disto foi aplicado nem compilado no fork; o estado de
hoje do lado Maxcast é overlay na área inteira +
`view-style = 'adaptive'` + `collapse-toolbar = 'Y'`
gravados antes de conectar.

## Atualização 02/01 (listra branca no topo)

Foto do teste: a listra branca com logo, código da sessão e
minimizar/maximizar/fechar continua visível. Ela é a barra de
abas INTERNA do RustDesk Flutter (`DesktopTabBar`,
`kDesktopRemoteTabBarHeight = 28` em `flutter/lib/consts.dart`),
não decoração do Mint — `_MOTIF_WM_HINTS` não tira. No código
do RustDesk ela só some em fullscreen
(`tabBarHeight: fullscreen ? 0 : kDesktopRemoteTabBarHeight` em
`flutter/lib/desktop/pages/remote_tab_page.dart`).

Do lado do Maxcast (feito): a janela do overlay sobe a altura
da listra, ganha essa altura a mais e uma máscara XShape deixa
visível só o retângulo da aba — a tela do outro PC cai
exatamente na área, sem listra e sem cortar embaixo. Janela
separada limpa a máscara e volta inteira. E a chave de
recolher a barra da sessão agora é gravada também na forma
que o Flutter lê, `collapse_toolbar = 'Y'` (sublinhado), além
de `collapse-toolbar`.

Patch exato no fork (definitivo, sem recorte): em
`flutter/lib/desktop/pages/remote_tab_page.dart`, tratar a
sessão lançada pelo Maxcast como fullscreen só para a barra:
`tabBarHeight: 0` e não renderizar o `DesktopTabBar` quando a
variável de ambiente do Maxcast estiver presente (ex.:
`MAXCAST_ASSIST_SOCKET`/`MAXCAST_ASSIST_IPC_ADDR`), mantendo o
comportamento normal fora do Maxcast. Nada disto foi aplicado
nem compilado no fork.

## Atualização 02/01 (qualquer resolução de cliente)

Foto do teste: cliente em 1024x768 (4:3), sessão dentro da
aba sem sidebar (aprovado), Maxcast navegável e barra de
tarefas remota visível — mas margens cinzas grandes nas
laterais e a listra branca superior ainda visível. Ele teve
que mudar a proporção na mão para ficar assim e não tem como
saber a resolução de todos os clientes.

Arranjo final pedido: igual à foto, mas automático para
qualquer resolução/proporção, sem ele mudar proporção,
preenchendo a aba ponta a ponta, sem margens cinzas/pretas,
sem listra branca e sem cortar. Como o RustDesk só tem
original/adaptive (proporção mantida = faixa sobrando), isso
fecha com esticar X/Y independentes no fork:
`patches/rustdesk-preencher-esticar.patch`, ativado pelas
variáveis `MAXCAST_ASSIST_PREENCHER=esticar` e
`MAXCAST_ASSIST_SEM_LISTRA=1`, que o Maxcast agora sempre
passa ao lançar o RustDesk. Do lado do Maxcast: overlay no
retângulo inteiro da área para toda proporção detectada
(1024x768, 1440x900, 1920x1080, ultrawide testados), com a
proporção e o esticamento esperado registrados no log
(`overlay X11: ... esticamento=...`). Sem recompilar o fork
com o patch, as variáveis são ignoradas e o comportamento é
o de hoje (adaptive + recorte da listra). Nada foi aplicado
nem compilado no fork ainda.
