import json
from dataclasses import dataclass


EVENTOS_PERMITIDOS = {
    "authorization_pending",
    "connected",
    "disconnected",
}

TAMANHO_MAXIMO = 4096


@dataclass(frozen=True)
class EventoIPC:
    event: str
    connection_id: int


def interpretar_evento(mensagem):
    """Valida e interpreta uma mensagem JSON recebida via IPC."""

    if not isinstance(mensagem, str):
        raise ValueError("A mensagem deve ser um texto.")

    if len(mensagem.encode("utf-8")) > TAMANHO_MAXIMO:
        raise ValueError("Mensagem IPC excede o tamanho permitido.")

    try:
        dados = json.loads(mensagem)
    except json.JSONDecodeError:
        raise ValueError("Mensagem IPC contém JSON inválido.")

    if not isinstance(dados, dict):
        raise ValueError("O evento IPC deve ser um objeto JSON.")

    evento = dados.get("event")
    identificador = dados.get("connection_id")

    if evento not in EVENTOS_PERMITIDOS:
        raise ValueError("Tipo de evento IPC não permitido.")

    if (
        not isinstance(identificador, int)
        or isinstance(identificador, bool)
        or identificador <= 0
    ):
        raise ValueError("Identificador de conexão inválido.")

    return EventoIPC(
        event=evento,
        connection_id=identificador,
    )
