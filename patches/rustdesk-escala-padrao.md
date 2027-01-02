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
