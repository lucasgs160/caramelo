"""Desenha o ícone dos PDFs (editor/documento.ico) e o cachorro das miniaturas (empacotar/miniaturas/cao.png).

    .venv\\Scripts\\python.exe empacotar\\icones.py

Só é preciso rodar de novo quando o desenho mudar: os dois resultados ficam guardados no projeto.
"""
import io
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen
from PySide6.QtSvg import QSvgRenderer

RAIZ = Path(__file__).resolve().parent.parent
TAMANHOS = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
PAPEL, BORDA, LINHA, DOBRA, MARCADO = "#FFFEFC", "#BFA88A", "#D8C6AC", "#A9652A", "#FFE45C"


def documento(p: QPainter, cao: QSvgRenderer, t: int):
    """Uma folha com o cachorro na frente, em um quadro de 256. Pequena, perde as linhas e o cachorro cresce."""
    pequeno = t <= 24
    d = 60 if pequeno else 52  # a dobra do canto
    f = QPainterPath(QPointF(58, 8))
    f.lineTo(212 - d, 8)
    f.lineTo(212, 8 + d)
    f.lineTo(212, 234)
    f.quadTo(212, 248, 198, 248)
    f.lineTo(58, 248)
    f.quadTo(44, 248, 44, 234)
    f.lineTo(44, 22)
    f.quadTo(44, 8, 58, 8)
    p.setPen(QPen(QColor(BORDA), max(5, 256 / t)))
    p.setBrush(QColor(PAPEL))
    p.drawPath(f)
    q = QPainterPath(QPointF(212 - d, 8))
    q.lineTo(212, 8 + d)
    q.lineTo(226 - d, 8 + d)
    q.quadTo(212 - d, 8 + d, 212 - d, d - 6)
    q.closeSubpath()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(DOBRA))
    p.drawPath(q)
    if not pequeno:
        for x, y, w, h, cor in ((68, 48, 66, 13, LINHA), (64, 72, 124, 24, MARCADO), *(((68, 108, 48, 13, LINHA),) if t >= 40 else ())):
            p.setBrush(QColor(cor))
            p.drawRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
    cao.render(p, QRectF(78, 82, 176, 176) if pequeno else QRectF(106, 108, 146, 146))


def desenhar(t: int, fn) -> Image.Image:
    im = QImage(t, t, QImage.Format_ARGB32_Premultiplied)
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(t / 256, t / 256)
    fn(p)
    p.end()
    b = QBuffer()
    b.open(QBuffer.WriteOnly)
    im.save(b, "PNG")
    return Image.open(io.BytesIO(bytes(b.data())))


if __name__ == "__main__":
    app = QGuiApplication(sys.argv[:1])
    cao = QSvgRenderer(str(RAIZ / "editor" / "marca" / "caramelo.svg"))
    ims = [desenhar(t, lambda p, t=t: documento(p, cao, t)) for t in TAMANHOS]
    ims[-1].save(RAIZ / "editor" / "documento.ico", sizes=[(t, t) for t in TAMANHOS], append_images=ims[:-1])
    desenhar(512, lambda p: cao.render(p, QRectF(0, 0, 256, 256))).save(RAIZ / "empacotar" / "miniaturas" / "cao.png", optimize=True)
