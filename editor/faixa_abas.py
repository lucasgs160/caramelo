"""A faixa de abas: a borda que une as duas de um par e o arraste que divide a área de leitura."""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QTabBar, QWidget

from . import tema


class Sombra(QWidget):
    """Mostra, por cima da área de leitura, onde cada PDF vai ficar se a aba for solta ali."""

    def __init__(self, pai):
        super().__init__(pai)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.zona, self.nomes = None, ("", "")
        self.hide()

    def mostrar(self, area: QRect, zona, arrastada: str, outra: str):
        """`zona`: (um em cima do outro?, a arrastada fica primeiro?)"""
        if self.isHidden() or (area, zona) != (self.geometry(), self.zona):
            self.zona, self.nomes = zona, (arrastada, outra)
            self.setGeometry(area)
            self.show()
            self.raise_()
            self.update()

    def metades(self) -> tuple[QRect, QRect]:
        """(a da arrastada, a da outra)"""
        empilhado, primeira = self.zona
        r = self.rect()
        if empilhado:
            a, b = QRect(0, 0, r.width(), r.height() // 2), QRect(0, r.height() // 2, r.width(), r.height() - r.height() // 2)
        else:
            a, b = QRect(0, 0, r.width() // 2, r.height()), QRect(r.width() // 2, 0, r.width() - r.width() // 2, r.height())
        return (a, b) if primeira else (b, a)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        fonte = p.font()
        fonte.setBold(True)
        p.setFont(fonte)
        aqui, ali = self.metades()
        for r, nome in ((ali, self.nomes[1]), (aqui, self.nomes[0])):  # opaca: a página por baixo é a da aba arrastada, e confundiria
            p.fillRect(r, QColor(tema.C["fundo"]))
            if r is aqui:
                c = QColor(tema.C["foco"])
                p.setPen(QPen(c, 2))
                c.setAlpha(60)
                p.setBrush(c)
                p.drawRoundedRect(QRectF(r).adjusted(6, 6, -6, -6), 8, 8)
            p.setPen(QColor(tema.C["texto"]))
            p.drawText(r.adjusted(16, 16, -16, -16), Qt.AlignCenter, p.fontMetrics().elidedText(nome, Qt.ElideMiddle, r.width() - 32))


class Abas(QTabBar):
    def __init__(self, janela):
        super().__init__()
        self.janela = janela
        self._apertou = None  # onde o arraste começou
        self._dividindo = self._desistiu = False

    def paintEvent(self, e):
        super().paintEvent(e)
        gs = self.janela.guias
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(tema.C["foco"]), 1.5))
        for i in range(min(len(gs), self.count()) - 1):
            if gs[i].par and gs[i].par is gs[i + 1].par:
                r = QRectF(self.tabRect(i).united(self.tabRect(i + 1))).adjusted(1, 6, -1, 8)  # aberta embaixo, como as abas
                p.drawRoundedRect(r, 9, 9)

    # ------------------------------------------------------------ arrastar para dividir
    def mousePressEvent(self, e):
        self._parar()
        self._desistiu = False
        self._apertou = e.position() if e.button() == Qt.LeftButton and self.tabAt(e.position().toPoint()) >= 0 else None
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        """Dentro da faixa, muda a ordem das abas; sobre a área de leitura, escolhe o lado."""
        if self._desistiu:
            return
        if not e.buttons() & Qt.LeftButton:  # soltou fora do alcance do app
            self._apertou = None
        zona = None
        if self._apertou is not None and (e.position() - self._apertou).manhattanLength() >= QApplication.startDragDistance():
            zona = self.janela.zona_do_arraste(e.globalPosition().toPoint())
        if zona:
            if not self._dividindo:
                self._dividindo = True
                self.grabKeyboard()  # para o Esc: o foco está na página
            self.janela.mostrar_sombra(zona)
            return
        self._parar()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        zona = self.janela.zona_do_arraste(e.globalPosition().toPoint()) if self._dividindo and e.button() == Qt.LeftButton else None
        self._parar()
        self._apertou = None
        self._desistiu = False
        super().mouseReleaseEvent(e)
        if zona:
            self.janela.soltou_aba(zona)

    def keyPressEvent(self, e):
        if self._dividindo:
            if e.key() == Qt.Key_Escape:
                self._parar()
                self._desistiu = True  # até soltar o botão
            return
        super().keyPressEvent(e)

    def tabRemoved(self, i):
        """Uma aba fechada no meio do arraste: soltar agora dividiria a tela com outra. O Qt ainda guarda a posição da
        aba apertada, que pode não existir mais, e o programa cairia se ele recebesse o próximo movimento."""
        self._parar()
        if self._apertou is not None:
            self._desistiu = True  # até soltar o botão
        self._apertou = None
        super().tabRemoved(i)

    def hideEvent(self, e):
        self._parar()
        super().hideEvent(e)

    def _parar(self):
        if self._dividindo:
            self._dividindo = False
            self.releaseKeyboard()
            self.janela.sombra.hide()
