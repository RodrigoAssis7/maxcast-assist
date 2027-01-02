# Aviso de licença — RustDesk embutido

O Maxcast Assist usa o **RustDesk** como mecanismo de conexão
remota. O RustDesk é software livre licenciado sob a
**GNU Affero General Public License v3.0 (AGPL-3.0)**.

- Projeto original: https://github.com/rustdesk/rustdesk
- Texto completo da licença:
  https://www.gnu.org/licenses/agpl-3.0.html
- O binário que acompanha este pacote (`rustdesk/rustdesk` ou
  `rustdesk/rustdesk.exe`) é compilado de um fork modificado do
  RustDesk (integração de eventos com o Maxcast Assist via IPC
  local). As modificações estão versionadas como patches neste
  repositório, na pasta `patches/`:
  - `rustdesk-windows-ipc.patch` — eventos IPC também no Windows
    (TCP local autenticado);
  - `rustdesk-preencher-esticar.patch` — preenchimento da área
    da sessão (ainda não aplicado/compilado);
  - `rustdesk-escala-padrao.md` — notas de escala da sessão.
- Conforme a AGPL-3.0, quem recebe o binário tem direito ao
  código-fonte correspondente (fork + patches). Antes de
  distribuir o pacote fora da equipe, publique o fork modificado
  (ou uma oferta escrita do fonte) e inclua o texto integral da
  AGPL-3.0 nesta pasta como `AGPL-3.0.txt`.

Este aviso não substitui o texto da licença nem aconselhamento
jurídico; ele registra a obrigação para não ser esquecida na
distribuição.
