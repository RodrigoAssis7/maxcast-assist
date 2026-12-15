# Maxcast Assist

Aplicativo desktop de suporte remoto em desenvolvimento, com identidade visual Maxcast e integração ao **RustDesk OSS** como mecanismo de conexão. O projeto está em fase de protótipo/MVP e ainda não é um produto pronto para implantação em atendimentos reais.

## Estado atual

A aplicação possui uma interface desktop em Python/PySide6 e integração com o RustDesk no ambiente Linux de desenvolvimento.

Funcionalidades implementadas:

- Interface desktop com identidade visual Maxcast e navegação entre as páginas principais.
- Consulta do ID local do RustDesk.
- Iniciação de conexão remota pela interface, utilizando o comando `--connect` do RustDesk.
- Validação básica do ID remoto e tratamento de erros de execução.
- Estrutura de abas para acompanhar múltiplas sessões na interface.
- Servidor IPC local por socket Unix para receber eventos do RustDesk.
- Tratamento de eventos `connected` e `disconnected` na interface.
- Binário RustDesk modificado para emitir eventos de conexão e desconexão; o evento de conexão inclui ID e nome do dispositivo remoto.
- Testes automatizados para IPC, integração da classe RustDesk e gerenciamento das abas de sessão.

**Validação atual:** a conexão remota foi testada entre o computador Linux de desenvolvimento e um segundo computador Windows, com aceitação no dispositivo remoto e controle da área de trabalho. A suíte automatizada atual passou com **37 testes**. Esse resultado não equivale a uma validação ponta a ponta de todos os eventos do binário modificado nem de múltiplas sessões reais simultâneas.

## Próximas etapas

1. Implementar persistência local de atendimentos com SQLite.
2. Registrar início, fim, duração e identificação do dispositivo remoto.
3. Integrar os registros aos eventos de conexão e desconexão, mantendo sessões simultâneas independentes.
4. Exibir atendimentos em andamento e histórico persistente na interface.
5. Confirmar em conexão real os eventos emitidos pelo binário RustDesk modificado, incluindo os dados do dispositivo remoto.
6. Testar múltiplas sessões reais, falhas e encerramento pelo usuário atendido.
7. Avançar na compatibilidade Windows, segurança, empacotamento e distribuição.

O planejamento detalhado e o estado de cada fase estão em [ROADMAP.md](ROADMAP.md).

## Arquitetura atual

| Componente | Tecnologia / abordagem |
|---|---|
| Interface desktop | Python + PySide6 |
| Mecanismo de acesso remoto | RustDesk OSS modificado |
| Inicialização e conexão | Integração com a linha de comando do RustDesk |
| Comunicação local | Socket Unix + mensagens JSON |
| Testes | unittest |
| Ambiente principal de desenvolvimento | Linux Mint |

A comunicação IPC por socket Unix está implementada para o protótipo Linux. A solução equivalente para Windows ainda precisa ser definida e implementada.

## Desenvolvimento

O projeto está sendo desenvolvido inicialmente no Linux Mint. O ambiente Python utiliza um ambiente virtual local (`.venv`) e as dependências do aplicativo devem ser instaladas conforme os arquivos de configuração presentes no repositório.

Para executar a suíte de testes no ambiente de desenvolvimento:

```bash
source .venv/bin/activate
python -m unittest discover -v
```

A integração atual utiliza um binário RustDesk compilado a partir do código-fonte modificado. O caminho do executável pode ser configurado pela variável de ambiente `MAXCAST_RUSTDESK_BIN`; sem ela, a aplicação utiliza o caminho de desenvolvimento definido no código. A configuração portátil para instalação e distribuição ainda está pendente.

## Diretrizes de segurança

- Nenhum acesso oculto, persistente ou sem consentimento.
- O usuário atendido deve aceitar a conexão e poder encerrá-la.
- Testes devem ocorrer somente em máquinas e redes autorizadas.
- Não versionar senhas, chaves privadas, tokens ou dados reais de clientes.
- Minimizar os dados armazenados e definir política de retenção antes de uso operacional.
- Testar falhas, encerramento inesperado e sessões simultâneas antes de qualquer piloto.
- Revisar segurança, privacidade, licenças e políticas internas da empresa antes de qualquer implantação.

## Licenciamento e componentes de terceiros

A licença deste repositório ainda não foi definida. O uso, a modificação e a redistribuição do RustDesk e de suas dependências devem cumprir as licenças aplicáveis, incluindo as obrigações da AGPL quando pertinentes. A definição da licença do Maxcast Assist não substitui nem altera as licenças dos componentes de terceiros.

## Aviso

Este projeto é um protótipo em desenvolvimento. Não deve ser utilizado para acessar computadores de clientes ou sistemas corporativos até que haja autorização formal, validação técnica, revisão de segurança e aprovação dos responsáveis pela infraestrutura e pela operação.
