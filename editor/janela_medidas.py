"""Janelas de cortar margens e de mudar o tamanho das páginas."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QProgressDialog, QPushButton,
                               QRadioButton, QVBoxLayout, QWidget)

from . import medidas, tema
from .dialogos import _botoes, _texto
from .idioma import tr, trn
from .modelo import MM
from .pdfio import compor
from .pecas import Dialogo
from .tardio import np

MENOR = 28  # pontos, cerca de 1 cm: a menor página que pode sobrar
FOLHAS = (("A3", 297, 420), ("A4", 210, 297), ("A5", 148, 210), (tr("Carta"), 215.9, 279.4), (tr("Ofício"), 215.9, 355.6))


def mm(pontos: float) -> str:
    return f"{pontos / MM:.0f}"


def medida(w: float, h: float) -> str:
    return tr("{0} × {1} mm", mm(w), mm(h))


def conteudo(img: QImage) -> QRectF | None:
    """De onde até onde a página tem alguma coisa, de 0 a 1. None se ela está vazia."""
    img = img.convertToFormat(QImage.Format_Grayscale8)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width()].astype(np.int16)
    borda = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    cheio = np.abs(a - int(np.median(borda))) > 24
    ys, xs = np.flatnonzero(cheio.any(1)), np.flatnonzero(cheio.any(0))
    if not len(ys):
        return None
    h, w = a.shape
    return QRectF(QPointF(xs[0] / w, ys[0] / h), QPointF((xs[-1] + 1) / w, (ys[-1] + 1) / h))


class Folha(QWidget):
    """A página e, por cima dela, o que vai ficar. No corte, as bordas podem ser arrastadas."""
    arrastou = Signal(QRectF)
    PEGA = 10

    def __init__(self, movel: bool):
        super().__init__()
        self.setFixedSize(340, 420)
        self.img, self.pag, self.fica, self.folha = None, QRectF(), QRectF(), QRectF()  # em pontos da página
        self.movel, self._lados, self._ini = movel, "", None
        self.setMouseTracking(movel)

    def _escala(self):
        t = self.pag.united(self.folha) if not self.folha.isNull() else self.pag
        k = min((self.width() - 12) / t.width(), (self.height() - 12) / t.height())
        return k, QPointF(self.width() / 2 - t.center().x() * k, self.height() / 2 - t.center().y() * k)

    def _tela(self, r: QRectF) -> QRectF:
        k, o = self._escala()
        return QRectF(r.x() * k + o.x(), r.y() * k + o.y(), r.width() * k, r.height() * k)

    def paintEvent(self, _):
        if self.pag.isNull():
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        folha = self._tela(self.pag if self.folha.isNull() else self.folha)
        p.fillRect(folha, Qt.white)
        if self.img:
            p.drawImage(self._tela(self.pag), self.img)
        fica = self._tela(self.fica)
        fora = QPainterPath()
        fora.addRect(self._tela(self.pag).united(folha))
        dentro = QPainterPath()
        dentro.addRect(fica)
        p.fillPath(fora - dentro, QColor(20, 22, 28, 130))
        p.setPen(QPen(QColor(tema.C["fraco"]), 1))
        p.drawRect(self._tela(self.pag) if self.folha.isNull() else folha)
        if self.movel:
            p.setPen(QPen(QColor(tema.CARAMELO), 2))
            p.drawRect(fica)
            p.setPen(QPen(QColor(tema.ORELHA), 1))
            p.setBrush(QColor(tema.C["pegador"]))
            c = fica.center()
            for x, y in ((fica.left(), c.y()), (fica.right(), c.y()), (c.x(), fica.top()), (c.x(), fica.bottom()),
                         (fica.left(), fica.top()), (fica.right(), fica.top()), (fica.left(), fica.bottom()), (fica.right(), fica.bottom())):
                p.drawRect(QRectF(x - 3.5, y - 3.5, 7, 7))

    def _em(self, q: QPointF) -> str:
        r, s = self._tela(self.fica), self.PEGA
        if not r.adjusted(-s, -s, s, s).contains(q):
            return ""
        lados = ("e" if abs(q.x() - r.left()) < s else "d" if abs(q.x() - r.right()) < s else "") + \
                ("c" if abs(q.y() - r.top()) < s else "b" if abs(q.y() - r.bottom()) < s else "")
        return lados or "m"

    def mousePressEvent(self, e):
        if self.movel and e.button() == Qt.LeftButton and (l := self._em(e.position())):
            self._lados, self._ini = l, (e.position(), QRectF(self.fica))

    def mouseMoveEvent(self, e):
        if not self._ini:
            l = self._em(e.position()) if self.movel else ""
            self.setCursor({"": Qt.ArrowCursor, "m": Qt.SizeAllCursor, "e": Qt.SizeHorCursor, "d": Qt.SizeHorCursor, "c": Qt.SizeVerCursor,
                            "b": Qt.SizeVerCursor, "ec": Qt.SizeFDiagCursor, "db": Qt.SizeFDiagCursor}.get(l, Qt.SizeBDiagCursor))
            return
        (ini, r0), k, r = self._ini, self._escala()[0], QRectF(self._ini[1])
        dx, dy = (e.position().x() - ini.x()) / k, (e.position().y() - ini.y()) / k
        if self._lados == "m":
            r.translate(max(self.pag.left() - r0.left(), min(self.pag.right() - r0.right(), dx)), max(self.pag.top() - r0.top(), min(self.pag.bottom() - r0.bottom(), dy)))
        if "e" in self._lados:
            r.setLeft(max(self.pag.left(), min(r0.right() - MENOR, r0.left() + dx)))
        if "d" in self._lados:
            r.setRight(min(self.pag.right(), max(r0.left() + MENOR, r0.right() + dx)))
        if "c" in self._lados:
            r.setTop(max(self.pag.top(), min(r0.bottom() - MENOR, r0.top() + dy)))
        if "b" in self._lados:
            r.setBottom(min(self.pag.bottom(), max(r0.top() + MENOR, r0.bottom() + dy)))
        self.arrastou.emit(r)

    def mouseReleaseEvent(self, _):
        self._ini = None


class _DialogoMedidas(Dialogo):
    """Base das duas: em quais páginas, os ajustes à esquerda e a página à direita. `novo`: o estado pronto para aplicar."""
    movel = False

    def __init__(self, aba, atual: int, marcadas=(), pai=None):
        super().__init__(pai)
        self.aba, self.atual, self.novo, self.quantas = aba, atual, None, 0
        self.pag = aba.estado.pags[atual]
        QVBoxLayout(self)
        h = QHBoxLayout()
        h.setSpacing(20)
        self.layout().addLayout(h)
        esq = QVBoxLayout()
        esq.setSpacing(12)
        self.f = QFormLayout()
        esq.addLayout(self.f)
        h.addLayout(esq, 1)
        self.vista = Folha(self.movel)
        self.vista.pag = QRectF(0, 0, *self.pag.tam)
        h.addWidget(self.vista)
        self.quais = QComboBox()
        n, marcadas = len(aba.estado.pags), sorted(marcadas) or [atual]
        self.quais.addItem(tr("Todas"), range(n))
        self.quais.addItem(tr("Só a página {0}", marcadas[0] + 1) if len(marcadas) == 1 else tr("Só as {0} selecionadas", len(marcadas)), marcadas)
        self.quais.setCurrentIndex(1)  # o menu diz para quais páginas é
        self.quais.currentIndexChanged.connect(lambda _: self._mostrar())
        self.f.addRow(tr("Páginas"), self.quais)
        self._campos(esq)
        self.aviso = _texto("", "aviso")
        esq.addWidget(self.aviso)
        esq.addStretch()
        self.b_ok = _botoes(self, (tr("Cancelar"), self.reject), (self.acao, self._aplicar))[-1]
        k = min(328 / self.pag.tam[0], 408 / self.pag.tam[1]) * self.devicePixelRatioF()
        self.vista.img = compor(aba.acervo, aba.estado, atual, k, aba.imagens, "tela")
        self._mostrar()

    def paginas(self) -> list:
        return [self.aba.estado.pags[i] for i in self.quais.currentData()]

    def _aplicar(self):
        trocas = self.trocas()
        self.quantas = len(trocas)
        if trocas:
            self.novo = medidas.mudar(self.aba.estado, trocas)
        self.accept()


class DialogoCortar(_DialogoMedidas):
    movel = True
    acao = tr("Cortar")

    def _campos(self, esq):
        self.setWindowTitle(tr("Cortar margens"))
        self.lados = {}
        for k, t in (("c", tr("Em cima")), ("b", tr("Embaixo")), ("e", tr("À esquerda")), ("d", tr("À direita"))):
            s = self.lados[k] = QDoubleSpinBox()
            s.setDecimals(1)
            s.setRange(0, 2000)
            s.setSuffix(" mm")
            s.valueChanged.connect(lambda _: self._mostrar())
            self.f.addRow(t, s)
        self.b_ajustar = QPushButton(tr("Tirar as margens vazias"))
        self.b_ajustar.setToolTip(tr("Mede as páginas escolhidas e corta só até onde nenhuma delas tem conteúdo."))
        self.b_ajustar.setAutoDefault(False)
        self.b_ajustar.clicked.connect(lambda _=False: self.ajustar())
        esq.addWidget(self.b_ajustar)
        self.resumo = _texto("")
        esq.addWidget(self.resumo)
        esq.addWidget(_texto(tr("A margem cortada fica escondida, mas continua no arquivo. Para apagar o que está nela, anonimize antes de cortar.")))
        self.b_mostrar = QPushButton(tr("Mostrar a parte cortada"))
        self.b_mostrar.setToolTip(tr("As páginas escolhidas voltam a aparecer inteiras."))
        self.b_mostrar.setAutoDefault(False)
        self.b_mostrar.clicked.connect(lambda _=False: self._inteiras())
        self._cortadas = {}
        self.quais.currentIndexChanged.connect(lambda _: self._oferecer())
        self._oferecer()
        esq.addWidget(self.b_mostrar)
        self.vista.arrastou.connect(self._arrastou)

    def _cortada(self, pag) -> bool:
        if pag.uid not in self._cortadas:
            self._cortadas[pag.uid] = self.aba.acervo.cortada(pag)
        return self._cortadas[pag.uid]

    def _oferecer(self):
        self.b_mostrar.setVisible(any(map(self._cortada, self.paginas())))

    def margens(self) -> tuple:
        return tuple(self.lados[k].value() * MM for k in "ecdb")

    def _fica(self, pag) -> QRectF:
        e, c, d, b = self.margens()
        return QRectF(0, 0, *pag.tam).adjusted(e, c, -d, -b)

    def _por(self, e, c, d, b):
        for k, v in zip("ecdb", (e, c, d, b)):
            self.lados[k].blockSignals(True)
            self.lados[k].setValue(max(0, v) / MM)
            self.lados[k].blockSignals(False)
        self._mostrar()

    def _arrastou(self, r):
        w, h = self.pag.tam
        self._por(r.left(), r.top(), w - r.right(), h - r.bottom())

    def _mostrar(self):
        pequenas = sum(r.width() < MENOR or r.height() < MENOR for r in map(self._fica, self.paginas()))
        self.aviso.setText(trn(pequenas, "Em {0} página, sobraria menos de 1 cm. Diminua o corte.", "Em {0} páginas, sobraria menos de 1 cm. Diminua o corte.") if pequenas else "")
        self.b_ok.setEnabled(not pequenas and any(self.margens()))
        r = self._fica(self.pag)
        if r.width() > 0 and r.height() > 0:
            self.vista.fica = r
        self.resumo.setText(tr("Página {0}: de {1} para {2}.", self.atual + 1, medida(*self.pag.tam), medida(r.width(), r.height())) if self.b_ok.isEnabled() else "")
        self.resumo.setVisible(self.b_ok.isEnabled())
        self.vista.update()

    def ajustar(self):
        """A menor margem vazia entre as páginas, com 3 mm de folga."""
        pags, e = self.paginas(), replace(self.aba.estado, fixos={})
        indice = {p.uid: i for i, p in enumerate(e.pags)}
        prog = QProgressDialog(tr("Medindo as margens…"), tr("Cancelar"), 0, len(pags), self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(500)
        menor = None
        try:
            for n, pag in enumerate(pags):
                prog.setValue(n)
                QApplication.processEvents()
                if prog.wasCanceled():
                    return
                w, h = pag.tam
                r = conteudo(compor(self.aba.acervo, e, indice[pag.uid], min(1, 700 / max(w, h)), self.aba.imagens, "tela"))
                if r:
                    m = r.left() * w, r.top() * h, (1 - r.right()) * w, (1 - r.bottom()) * h
                    menor = m if menor is None else tuple(map(min, menor, m))
        finally:
            prog.reset()
            prog.deleteLater()
        if menor is None:
            self.aviso.setText(tr("Estas páginas estão vazias."))
            return
        self._por(*(v - 3 * MM for v in menor))
        if not any(self.margens()):
            self.aviso.setText(tr("Não há margem vazia para tirar: em alguma página, o conteúdo vai até a borda.") if len(pags) > 1 else
                               tr("Não há margem vazia para tirar: o conteúdo vai até a borda."))

    def trocas(self):
        return [(p, medidas.corte(p, self._fica(p))) for p in self.paginas()]

    def _inteiras(self):
        trocas = [(p, medidas.corte(p, self.aba.acervo.folha(p))) for p in self.paginas() if self._cortada(p)]
        self.quantas = -len(trocas)
        self.novo = medidas.mudar(self.aba.estado, trocas, mostrar=True)
        self.accept()


class DialogoTamanho(_DialogoMedidas):
    acao = tr("Aplicar")

    def _campos(self, esq):
        self.setWindowTitle(tr("Mudar o tamanho das páginas"))
        self.folha = QComboBox()
        for nome, w, h in FOLHAS:
            self.folha.addItem(f"{nome} ({medida(w * MM, h * MM)})", (w * MM, h * MM))
        self.folha.addItem(tr("Igual à página {0} ({1})", self.atual + 1, medida(*self.pag.tam)), self.pag.tam)
        self.folha.addItem(tr("Outro tamanho"), None)
        self.folha.setCurrentIndex(1)
        self.f.addRow(tr("Tamanho"), self.folha)
        self.w, self.h = QDoubleSpinBox(), QDoubleSpinBox()
        lado = QHBoxLayout()
        for s, v, t in ((self.w, self.pag.tam[0], tr("Largura")), (self.h, self.pag.tam[1], tr("Altura"))):
            s.setDecimals(1)
            s.setRange(10, 5000)
            s.setSuffix(" mm")
            s.setValue(v / MM)
            s.setAccessibleName(t)
            s.setToolTip(t)
            s.valueChanged.connect(lambda _: self._mostrar())
            if lado.count():
                lado.addWidget(QLabel("×"))
            lado.addWidget(s, 1)
        self.livre = QWidget()
        lado.setContentsMargins(0, 0, 0, 0)
        self.livre.setLayout(lado)
        self.f.addRow("", self.livre)
        self.orient = QComboBox()
        self.orient.addItems([tr("Como cada página está"), tr("Retrato"), tr("Paisagem")])
        self.f.addRow(tr("Orientação"), self.orient)
        self.caber, self.manter = QRadioButton(tr("Aumentar ou diminuir o conteúdo para caber")), QRadioButton(tr("Manter o conteúdo do mesmo tamanho, no centro"))
        self.caber.setChecked(True)
        for b in (self.caber, self.manter):
            esq.addWidget(b)
        self.resumo = _texto("")
        esq.addWidget(self.resumo)
        self.folha.currentIndexChanged.connect(lambda _: self._mostrar())
        self.orient.currentIndexChanged.connect(lambda _: self._mostrar())
        self.caber.toggled.connect(lambda _: self._mostrar())

    def alvo(self, pag) -> tuple:
        if self.folha.currentData() is None:
            return self.w.value() * MM, self.h.value() * MM
        w, h = self.folha.currentData()
        i = self.orient.currentIndex()
        deitada = pag.tam[0] > pag.tam[1] if i == 0 else i == 2
        return (max(w, h), min(w, h)) if deitada else (min(w, h), max(w, h))

    def _mostrar(self):
        livre = self.folha.currentData() is None
        self.f.setRowVisible(self.livre, livre)
        self.f.setRowVisible(self.orient, not livre)  # largura e altura já dizem se a folha fica em pé ou deitada
        w, h = self.alvo(self.pag)
        pw, ph = self.pag.tam
        k = min(w / pw, h / ph) if self.caber.isChecked() else 1
        v = self.vista
        v.folha = v.fica = QRectF((pw - w / k) / 2, (ph - h / k) / 2, w / k, h / k)
        v.update()
        muda = bool(self.trocas())
        self.resumo.setText(tr("Página {0}: de {1} para {2}, com o conteúdo em {3}%.", self.atual + 1, medida(pw, ph), medida(w, h), round(k * 100)) if muda else
                            trn(len(self.paginas()), "A página já tem esse tamanho.", "As páginas já têm esse tamanho."))
        fora = 0 if self.caber.isChecked() else sum(p.tam[0] > a[0] + 1 or p.tam[1] > a[1] + 1 for p in self.paginas() for a in [self.alvo(p)])
        self.aviso.setText(trn(fora, "Em {0} página, a folha é menor que o conteúdo, e as bordas ficam escondidas.",
                               "Em {0} páginas, a folha é menor que o conteúdo, e as bordas ficam escondidas.") if fora else "")
        self.b_ok.setEnabled(muda)

    def trocas(self):
        return [(p, medidas.folha_nova(p, *a, self.caber.isChecked())) for p in self.paginas() for a in [self.alvo(p)]
                if max(abs(x - y) for x, y in zip(p.tam, a)) > .5]
