"""Consulta do ID local do RustDesk em thread separada."""

from PySide6.QtCore import QThread, Signal

from app.client.rustdesk import RustDesk


class ConsultaIDThread(QThread):
    sucesso = Signal(str)
    falha = Signal(str)

    def __init__(self, parent=None, preparar_host=False):
        super().__init__(parent)
        # App do cliente: antes de mostrar o código, deixa o
        # computador pronto para receber a conexão (host do
        # RustDesk de pé). Sem isso o código aparece, mas o
        # técnico não consegue conectar.
        self.preparar_host = preparar_host

    def run(self):
        try:
            if self.preparar_host:
                RustDesk.garantir_host()
            self.sucesso.emit(RustDesk.obter_id())
        except RuntimeError as erro:
            self.falha.emit(str(erro))
