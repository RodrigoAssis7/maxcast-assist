"""Consulta do ID local do RustDesk em thread separada."""

from PySide6.QtCore import QThread, Signal

from app.client.rustdesk import RustDesk


class ConsultaIDThread(QThread):
    sucesso = Signal(str)
    falha = Signal(str)

    def run(self):
        try:
            self.sucesso.emit(RustDesk.obter_id())
        except RuntimeError as erro:
            self.falha.emit(str(erro))
