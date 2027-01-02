"""Consulta do ID local do RustDesk em thread separada."""

from PySide6.QtCore import QThread, Signal

from app.client.rustdesk import RustDesk


class ConsultaIDThread(QThread):
    sucesso = Signal(str)
    falha = Signal(str)

    def __init__(self, parent=None, preparar_host=False):
        super().__init__(parent)
        # App do cliente: sobe o host embutido antes de mostrar
        # o código, para o técnico conseguir conectar de verdade
        # e o cliente aceitar por clique.
        self.preparar_host = preparar_host

    def run(self):
        try:
            if self.preparar_host:
                RustDesk.garantir_host()
                self.sucesso.emit(RustDesk.obter_id_com_espera())
            else:
                self.sucesso.emit(RustDesk.obter_id())
        except Exception as erro:  # nunca morrer em silencio: tela ficava em Preparando para sempre
            self.falha.emit(str(erro))
