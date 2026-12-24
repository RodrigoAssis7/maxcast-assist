"""Ícones de módulo do Maxcast Assist.

Ícone de linha laranja dentro de um quadradinho arredondado, na
frente de cada módulo/seção das telas (dashboard, conexão,
atendimentos, histórico, configurações e sobre) — pacote visual
aprovado pelo Rodrigo a partir das prévias do dashboard.

Tudo desenhado em vetor com QPainter, sem emoji e sem imagem
externa. As cores vêm do dicionário de tema (``cores``): o traço é
o laranja do tema e o quadradinho usa ``icon_bg``/``icon_border``
quando existirem (no claro, laranja bem clarinho).
"""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

# Tipos de ícone disponíveis.
TIPOS = (
    "radio",        # ondas de rádio (boas-vindas / Maxcast)
    "monitores",    # dois monitores (sessões ativas)
    "calendario",   # calendário com check (atendimentos hoje)
    "pulso",        # linha de pulso (status do serviço)
    "conexao",      # monitor com seta de entrada (nova conexão)
    "relogio",      # relógio (atividade recente / histórico)
    "raio",         # acesso rápido
    "dispositivo",  # monitor (este dispositivo)
    "lista",        # lista (atendimentos)
    "aparencia",    # sol/lua (aparência)
    "engrenagem",   # configurações / conexão remota
    "sino",         # notificações
    "escudo",       # serviço e dados
    "info",         # sobre
    "ajuda",        # fone/chat (precisa de ajuda)
    "aplicativo",   # janela de aplicativo (este aplicativo)
    "codigo",       # monitor com cerquilha (meu código, cliente)
    "texto",        # Aa (tamanho do texto, cliente)
    "ligar",        # botão liga/desliga (iniciar com o computador)
)


class IconeModulo(QWidget):
    """Quadradinho arredondado com ícone de linha laranja."""

    def __init__(self, tipo, cores, parent=None, tamanho=44,
                 quadradinho=True):
        super().__init__(parent)
        self.tipo = tipo if tipo in TIPOS else "info"
        self.cores = cores
        self.quadradinho = quadradinho
        self.setFixedSize(tamanho, tamanho)
        self.setObjectName("iconeModulo")
        # Para testes e acessibilidade: o tipo fica no nome acessível.
        self.setAccessibleName(f"icone-{self.tipo}")

    def atualizar_tema(self, cores):
        self.cores = cores
        self.update()

    # -- desenho ----------------------------------------------------
    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        laranja = QColor(self.cores.get("orange", "#F28C28"))
        verde = QColor(self.cores.get("green", "#22C55E"))

        if self.quadradinho:
            fundo = QColor(
                self.cores.get(
                    "icon_bg",
                    self.cores.get("surface_alt", "#202F46"),
                )
            )
            borda = QColor(
                self.cores.get(
                    "icon_border", self.cores.get("border", "#2B3B52")
                )
            )
            pintor.setPen(QPen(borda, 1))
            pintor.setBrush(fundo)
            pintor.drawRoundedRect(
                QRectF(0.5, 0.5, self.width() - 1, self.height() - 1),
                10, 10,
            )

        # Área útil do desenho: centro do quadradinho, com respiro.
        lado = min(self.width(), self.height())
        margem = lado * 0.26 if self.quadradinho else lado * 0.08
        area = QRectF(
            (self.width() - lado) / 2 + margem,
            (self.height() - lado) / 2 + margem,
            lado - 2 * margem,
            lado - 2 * margem,
        )
        espessura = max(1.6, lado * 0.045)
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        pintor.setPen(
            QPen(laranja, espessura,
                 Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                 Qt.PenJoinStyle.RoundJoin)
        )
        desenhar = getattr(self, f"_desenhar_{self.tipo}")
        desenhar(pintor, area, laranja, verde)
        pintor.end()

    # Cada desenho recebe a área útil e traça em coordenadas dela.
    def _desenhar_radio(self, p, a, laranja, verde):
        cx, cy = a.center().x(), a.center().y()
        p.setBrush(laranja)
        p.setPen(Qt.PenStyle.NoPen)
        r = a.width() * 0.09
        p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(laranja, max(1.6, a.width() * 0.09),
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for fracao in (0.34, 0.62):
            raio = a.width() * fracao
            caixa = QRectF(cx - raio, cy - raio, 2 * raio, 2 * raio)
            p.drawArc(caixa, 35 * 16, 110 * 16)    # arco superior
            p.drawArc(caixa, 215 * 16, 110 * 16)   # arco inferior

    def _monitor(self, p, caixa):
        p.drawRoundedRect(caixa, 3, 3)
        cx = caixa.center().x()
        base_y = caixa.bottom() + caixa.height() * 0.16
        p.drawLine(int(cx), int(caixa.bottom()), int(cx), int(base_y))
        largura = caixa.width() * 0.42
        p.drawLine(int(cx - largura / 2), int(base_y),
                   int(cx + largura / 2), int(base_y))

    def _desenhar_monitores(self, p, a, laranja, verde):
        tras = QRectF(a.left() + a.width() * 0.34, a.top(),
                      a.width() * 0.62, a.height() * 0.52)
        frente = QRectF(a.left(), a.top() + a.height() * 0.30,
                        a.width() * 0.66, a.height() * 0.54)
        p.drawRoundedRect(tras, 3, 3)
        # Frente com fundo do quadradinho para não cruzar as linhas.
        fundo = QColor(self.cores.get(
            "icon_bg", self.cores.get("surface_alt", "#202F46")))
        p.setBrush(fundo)
        p.drawRoundedRect(frente, 3, 3)
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx = frente.center().x()
        base_y = a.bottom()
        p.drawLine(int(cx), int(frente.bottom()), int(cx), int(base_y))
        p.drawLine(int(cx - frente.width() * 0.22), int(base_y),
                   int(cx + frente.width() * 0.22), int(base_y))
        # Pontinho verde de conectado no monitor da frente.
        p.setBrush(verde)
        p.setPen(Qt.PenStyle.NoPen)
        r = a.width() * 0.085
        centro = frente.center()
        p.drawEllipse(QRectF(centro.x() - r, centro.y() - r, 2 * r, 2 * r))

    def _desenhar_calendario(self, p, a, laranja, verde):
        caixa = QRectF(a.left(), a.top() + a.height() * 0.10,
                       a.width(), a.height() * 0.84)
        p.drawRoundedRect(caixa, 3, 3)
        topo = caixa.top() + caixa.height() * 0.30
        p.drawLine(int(caixa.left()), int(topo),
                   int(caixa.right()), int(topo))
        for fracao in (0.28, 0.72):
            x = caixa.left() + caixa.width() * fracao
            p.drawLine(int(x), int(a.top()),
                       int(x), int(caixa.top() + caixa.height() * 0.16))
        # Check verdinho no corpo do calendário.
        p.setPen(QPen(verde, max(1.8, a.width() * 0.10),
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        caminho = QPainterPath()
        caminho.moveTo(caixa.left() + caixa.width() * 0.30,
                       caixa.top() + caixa.height() * 0.62)
        caminho.lineTo(caixa.left() + caixa.width() * 0.46,
                       caixa.top() + caixa.height() * 0.78)
        caminho.lineTo(caixa.left() + caixa.width() * 0.72,
                       caixa.top() + caixa.height() * 0.46)
        p.drawPath(caminho)

    def _desenhar_pulso(self, p, a, laranja, verde):
        caminho = QPainterPath()
        y = a.center().y()
        pontos = (
            (0.0, 0.0), (0.30, 0.0), (0.44, -0.34), (0.60, 0.34),
            (0.72, 0.0), (1.0, 0.0),
        )
        for indice, (fx, fy) in enumerate(pontos):
            x = a.left() + a.width() * fx
            yy = y + a.height() * fy
            if indice == 0:
                caminho.moveTo(x, yy)
            else:
                caminho.lineTo(x, yy)
        p.drawPath(caminho)

    def _desenhar_conexao(self, p, a, laranja, verde):
        caixa = QRectF(a.left(), a.top() + a.height() * 0.06,
                       a.width() * 0.92, a.height() * 0.70)
        self._monitor(p, caixa)
        # Seta entrando no monitor.
        cy = caixa.center().y()
        caminho = QPainterPath()
        caminho.moveTo(a.left() + a.width() * 0.22, cy)
        caminho.lineTo(a.left() + a.width() * 0.62, cy)
        caminho.moveTo(a.left() + a.width() * 0.48,
                       cy - a.height() * 0.15)
        caminho.lineTo(a.left() + a.width() * 0.64, cy)
        caminho.lineTo(a.left() + a.width() * 0.48,
                       cy + a.height() * 0.15)
        p.drawPath(caminho)

    def _desenhar_relogio(self, p, a, laranja, verde):
        p.drawEllipse(a)
        centro = a.center()
        caminho = QPainterPath()
        caminho.moveTo(centro.x(), a.top() + a.height() * 0.24)
        caminho.lineTo(centro.x(), centro.y())
        caminho.lineTo(a.left() + a.width() * 0.68,
                       a.top() + a.height() * 0.62)
        p.drawPath(caminho)

    def _desenhar_raio(self, p, a, laranja, verde):
        caminho = QPainterPath()
        caminho.moveTo(a.left() + a.width() * 0.58, a.top())
        caminho.lineTo(a.left() + a.width() * 0.24,
                       a.top() + a.height() * 0.56)
        caminho.lineTo(a.left() + a.width() * 0.46,
                       a.top() + a.height() * 0.56)
        caminho.lineTo(a.left() + a.width() * 0.38, a.bottom())
        caminho.lineTo(a.left() + a.width() * 0.80,
                       a.top() + a.height() * 0.40)
        caminho.lineTo(a.left() + a.width() * 0.55,
                       a.top() + a.height() * 0.40)
        caminho.closeSubpath()
        p.setBrush(laranja)
        p.drawPath(caminho)

    def _desenhar_dispositivo(self, p, a, laranja, verde):
        caixa = QRectF(a.left(), a.top() + a.height() * 0.08,
                       a.width(), a.height() * 0.68)
        self._monitor(p, caixa)
        p.setBrush(laranja)
        p.setPen(Qt.PenStyle.NoPen)
        r = a.width() * 0.07
        centro = caixa.center()
        p.drawEllipse(QRectF(centro.x() - r, centro.y() - r, 2 * r, 2 * r))

    def _desenhar_lista(self, p, a, laranja, verde):
        for fracao in (0.18, 0.50, 0.82):
            y = a.top() + a.height() * fracao
            p.setBrush(laranja)
            p.setPen(Qt.PenStyle.NoPen)
            r = a.width() * 0.07
            p.drawEllipse(QRectF(a.left(), y - r, 2 * r, 2 * r))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(laranja, max(1.6, a.width() * 0.09),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(int(a.left() + a.width() * 0.30), int(y),
                       int(a.right()), int(y))

    def _desenhar_aparencia(self, p, a, laranja, verde):
        # Sol com raios (tema claro/escuro).
        centro = a.center()
        raio = a.width() * 0.26
        p.drawEllipse(QRectF(centro.x() - raio, centro.y() - raio,
                             2 * raio, 2 * raio))
        import math
        for angulo in range(0, 360, 45):
            rad = math.radians(angulo)
            x1 = centro.x() + math.cos(rad) * a.width() * 0.38
            y1 = centro.y() + math.sin(rad) * a.height() * 0.38
            x2 = centro.x() + math.cos(rad) * a.width() * 0.50
            y2 = centro.y() + math.sin(rad) * a.height() * 0.50
            p.drawLine(int(x1), int(y1), int(x2), int(y2))

    def _desenhar_engrenagem(self, p, a, laranja, verde):
        import math
        centro = a.center()
        raio = a.width() * 0.30
        p.drawEllipse(QRectF(centro.x() - raio, centro.y() - raio,
                             2 * raio, 2 * raio))
        raio_interno = a.width() * 0.12
        p.drawEllipse(QRectF(centro.x() - raio_interno,
                             centro.y() - raio_interno,
                             2 * raio_interno, 2 * raio_interno))
        for angulo in range(0, 360, 45):
            rad = math.radians(angulo)
            x1 = centro.x() + math.cos(rad) * a.width() * 0.36
            y1 = centro.y() + math.sin(rad) * a.height() * 0.36
            x2 = centro.x() + math.cos(rad) * a.width() * 0.50
            y2 = centro.y() + math.sin(rad) * a.height() * 0.50
            p.drawLine(int(x1), int(y1), int(x2), int(y2))

    def _desenhar_sino(self, p, a, laranja, verde):
        caminho = QPainterPath()
        caminho.moveTo(a.left() + a.width() * 0.50, a.top())
        caminho.cubicTo(
            a.left() + a.width() * 0.24, a.top() + a.height() * 0.06,
            a.left() + a.width() * 0.20, a.top() + a.height() * 0.34,
            a.left() + a.width() * 0.20, a.top() + a.height() * 0.58,
        )
        caminho.lineTo(a.left() + a.width() * 0.10,
                       a.top() + a.height() * 0.78)
        caminho.lineTo(a.left() + a.width() * 0.90,
                       a.top() + a.height() * 0.78)
        caminho.lineTo(a.left() + a.width() * 0.80,
                       a.top() + a.height() * 0.58)
        caminho.cubicTo(
            a.left() + a.width() * 0.80, a.top() + a.height() * 0.34,
            a.left() + a.width() * 0.76, a.top() + a.height() * 0.06,
            a.left() + a.width() * 0.50, a.top(),
        )
        p.drawPath(caminho)
        p.drawArc(
            QRectF(a.left() + a.width() * 0.38,
                   a.top() + a.height() * 0.80,
                   a.width() * 0.24, a.height() * 0.20),
            180 * 16, 180 * 16,
        )

    def _desenhar_escudo(self, p, a, laranja, verde):
        caminho = QPainterPath()
        caminho.moveTo(a.center().x(), a.top())
        caminho.lineTo(a.right(), a.top() + a.height() * 0.16)
        caminho.cubicTo(
            a.right(), a.top() + a.height() * 0.58,
            a.left() + a.width() * 0.78, a.top() + a.height() * 0.86,
            a.center().x(), a.bottom(),
        )
        caminho.cubicTo(
            a.left() + a.width() * 0.22, a.top() + a.height() * 0.86,
            a.left(), a.top() + a.height() * 0.58,
            a.left(), a.top() + a.height() * 0.16,
        )
        caminho.closeSubpath()
        p.drawPath(caminho)
        # Check verdinho dentro do escudo.
        p.setPen(QPen(verde, max(1.8, a.width() * 0.10),
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        check = QPainterPath()
        check.moveTo(a.left() + a.width() * 0.34,
                     a.top() + a.height() * 0.48)
        check.lineTo(a.left() + a.width() * 0.47,
                     a.top() + a.height() * 0.62)
        check.lineTo(a.left() + a.width() * 0.68,
                     a.top() + a.height() * 0.34)
        p.drawPath(check)

    def _desenhar_info(self, p, a, laranja, verde):
        p.drawEllipse(a)
        centro = a.center()
        p.setBrush(laranja)
        p.setPen(Qt.PenStyle.NoPen)
        r = a.width() * 0.07
        y = a.top() + a.height() * 0.30
        p.drawEllipse(QRectF(centro.x() - r, y - r, 2 * r, 2 * r))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(laranja, max(1.8, a.width() * 0.10),
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(int(centro.x()), int(a.top() + a.height() * 0.46),
                   int(centro.x()), int(a.top() + a.height() * 0.74))

    def _desenhar_ajuda(self, p, a, laranja, verde):
        # Balão de conversa com pontinhos.
        caixa = QRectF(a.left(), a.top() + a.height() * 0.08,
                       a.width(), a.height() * 0.66)
        caminho = QPainterPath()
        caminho.addRoundedRect(caixa, 6, 6)
        caminho.moveTo(a.left() + a.width() * 0.30, caixa.bottom())
        caminho.lineTo(a.left() + a.width() * 0.30, a.bottom())
        caminho.lineTo(a.left() + a.width() * 0.56, caixa.bottom())
        p.drawPath(caminho)
        p.setBrush(laranja)
        p.setPen(Qt.PenStyle.NoPen)
        r = a.width() * 0.06
        for fracao in (0.30, 0.50, 0.70):
            x = a.left() + a.width() * fracao
            y = caixa.center().y()
            p.drawEllipse(QRectF(x - r, y - r, 2 * r, 2 * r))

    def _desenhar_aplicativo(self, p, a, laranja, verde):
        caixa = QRectF(a.left(), a.top() + a.height() * 0.08,
                       a.width(), a.height() * 0.84)
        p.drawRoundedRect(caixa, 4, 4)
        topo = caixa.top() + caixa.height() * 0.26
        p.drawLine(int(caixa.left()), int(topo),
                   int(caixa.right()), int(topo))
        p.setBrush(laranja)
        p.setPen(Qt.PenStyle.NoPen)
        r = a.width() * 0.055
        for fracao in (0.16, 0.32):
            x = caixa.left() + caixa.width() * fracao
            y = caixa.top() + caixa.height() * 0.13
            p.drawEllipse(QRectF(x - r, y - r, 2 * r, 2 * r))

    def _desenhar_codigo(self, p, a, laranja, verde):
        caixa = QRectF(a.left(), a.top() + a.height() * 0.08,
                       a.width(), a.height() * 0.68)
        self._monitor(p, caixa)
        # Cerquilha (#) dentro do monitor: o código do cliente.
        cx, cy = caixa.center().x(), caixa.center().y()
        dx = caixa.width() * 0.13
        dy = caixa.height() * 0.24
        inclinacao = caixa.width() * 0.05
        for sinal in (-1, 1):
            p.drawLine(
                int(cx + sinal * dx + inclinacao), int(cy - dy),
                int(cx + sinal * dx - inclinacao), int(cy + dy),
            )
            p.drawLine(
                int(cx - dx * 1.7), int(cy + sinal * dy * 0.45),
                int(cx + dx * 1.7), int(cy + sinal * dy * 0.45),
            )

    def _desenhar_texto(self, p, a, laranja, verde):
        # "Aa": A grande e a pequeno, como nos ajustes de fonte.
        from PySide6.QtGui import QFont

        fonte = QFont()
        fonte.setBold(True)
        fonte.setPixelSize(max(10, int(a.height() * 0.92)))
        p.setFont(fonte)
        p.setPen(laranja)
        p.drawText(
            QRectF(a.left(), a.top(), a.width() * 0.62, a.height()),
            Qt.AlignmentFlag.AlignCenter, "A",
        )
        fonte.setPixelSize(max(8, int(a.height() * 0.58)))
        p.setFont(fonte)
        p.drawText(
            QRectF(a.left() + a.width() * 0.52,
                   a.top() + a.height() * 0.34,
                   a.width() * 0.48, a.height() * 0.66),
            Qt.AlignmentFlag.AlignCenter, "a",
        )

    def _desenhar_ligar(self, p, a, laranja, verde):
        # Símbolo universal de liga/desliga: arco aberto + traço.
        centro = a.center()
        raio = a.width() * 0.40
        caixa = QRectF(centro.x() - raio, centro.y() - raio + a.height() * 0.08,
                       2 * raio, 2 * raio)
        # Arco deixando a abertura no topo (ângulos Qt: 0 = 3h, anti-horário).
        p.drawArc(caixa, 125 * 16, 290 * 16)
        p.drawLine(
            int(centro.x()), int(a.top()),
            int(centro.x()), int(centro.y() + a.height() * 0.02),
        )
