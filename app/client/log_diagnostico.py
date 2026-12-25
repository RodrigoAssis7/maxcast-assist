"""Log local de diagnóstico do encaixe da janela remota.

O encaixe depende da máquina real (gerenciador de janelas, título
e processo da janela do RustDesk), então cada passo e cada motivo
de falha ficam registrados num arquivo local simples, para o
técnico mandar de volta quando algo não encaixar. Códigos longos
(possível ID de cliente) são mascarados antes de gravar.
"""

import os
import re
import sys
from datetime import datetime
from pathlib import Path

_LIMITE_BYTES = 512 * 1024


def caminho_log(env=None):
    env = os.environ if env is None else env
    personalizado = str(env.get("MAXCAST_ASSIST_LOG") or "").strip()
    if personalizado:
        return Path(personalizado)
    base = str(env.get("XDG_DATA_HOME") or "").strip()
    pasta = (
        Path(base) if base
        else Path.home() / ".local" / "share"
    ) / "maxcast-assist"
    return pasta / "encaixe.log"


def mascarar(texto):
    """Esconde sequências longas de dígitos (código de cliente)."""
    return re.sub(
        r"\d[\d\s]{6,}\d",
        lambda m: "***" + re.sub(r"\D", "", m.group(0))[-2:],
        str(texto or ""),
    )


def registrar(mensagem, env=None):
    """Registra uma linha; nunca levanta nem quebra o fluxo."""
    linha = (
        f"{datetime.now():%Y-%m-%d %H:%M:%S} "
        f"[MAXCAST ENCAIXE] {mascarar(mensagem)}"
    )
    try:
        print(linha, file=sys.stderr)
    except Exception:
        pass
    try:
        caminho = caminho_log(env)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        if (
            caminho.exists()
            and caminho.stat().st_size > _LIMITE_BYTES
        ):
            caminho.write_text("", encoding="utf-8")
        with caminho.open("a", encoding="utf-8") as arquivo:
            arquivo.write(linha + "\n")
    except OSError:
        pass
    return linha
