"""Páginas favoritas: a lista acima do sumário e o lugar delas no PDF.

O nome fica na própria página, em PieceInfo, a parte que o formato reserva para dados de cada programa.
Assim o favorito acompanha a página, some com ela e não se mistura ao sumário do documento.
As anotações de quem apresenta ("falas") ficam no mesmo lugar, pelo mesmo motivo.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractItemView, QLineEdit, QListWidget, QListWidgetItem, QMenu, QStyle, QStyledItemDelegate

from . import tema
from .idioma import tr
from .pecas import sem_formato
from .tardio import pymupdf

LUGAR = "PieceInfo/Caramelo"
MAXIMO = 120  # letras no nome
MAXIMO_FALA = 10_000


def limpo(nome) -> str:
    """Uma linha só, sem caracteres de controle nem metades de emoji, que não podem ser gravadas."""
    t = "".join(c if c.isprintable() else " " for c in str(nome))
    return " ".join(t.split())[:MAXIMO].strip()


def limpa_fala(t) -> str:
    """Como `limpo`, mas com as linhas de quem escreveu."""
    t = str(t).replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c if c == "\n" or c.isprintable() else " " for c in t)[:MAXIMO_FALA].strip()


# ---------------------------------------------------------------- PDF
def ler(d, pags) -> dict:
    """{uid: nome}. Nome vazio quer dizer "Página N", que muda com a posição dela."""
    return {k: limpo(v) for k, v in _textos(d, pags, "Favorito")}


def ler_falas(d, pags) -> dict:
    return {k: t for k, v in _textos(d, pags, "Anotacao") if (t := limpa_fala(v))}


def _textos(d, pags, chave):
    for pag in pags:
        t, v = d.xref_get_key(d.page_xref(pag.idx), f"{LUGAR}/Private/{chave}")
        if t == "string":
            yield pag.uid, v


def gravar(d, pags, nomes: dict, falas: dict = {}) -> bool:
    """`pags` já estão na ordem final. Só toca nas páginas em que algo muda. Verdadeiro se uma anotação que estava no PDF saiu:
    gravar só as mudanças, no fim do arquivo, deixaria o texto antigo dentro dele."""
    apagou = False
    onde = [d.page_xref(i) for i in range(len(pags))]  # antes de mudar: cada mudança faz o MuPDF refazer o mapa de páginas
    for x, pag in zip(onde, pags):
        novos = {"Favorito": nomes.get(pag.uid), "Anotacao": falas.get(pag.uid)}
        antes = {k: d.xref_get_key(x, f"{LUGAR}/Private/{k}") for k in novos}
        if all(antes[k][0] == "null" if v is None else antes[k] == ("string", v) for k, v in novos.items()):
            continue
        apagou |= antes["Anotacao"][0] != "null" and antes["Anotacao"] != ("string", novos["Anotacao"])
        t, v = d.xref_get_key(x, "PieceInfo")
        if t == "xref":  # pode ser dividido com outras páginas: esta passa a ter o seu
            try:
                v = d.xref_object(int(v.split()[0]), compressed=True)
            except RuntimeError:  # aponta para um objeto que não existe: não pode impedir de salvar
                v = "<<>>"
            d.xref_set_key(x, "PieceInfo", v)
        novos = {k: v for k, v in novos.items() if v is not None}
        if not novos:
            d.xref_set_key(x, LUGAR, "null")
            continue
        agora = pymupdf.get_pdf_str(pymupdf.get_pdf_now())
        d.xref_set_key(x, "LastModified", agora)  # o formato pede a data quando há PieceInfo
        dentro = "".join(f"/{k} {pymupdf.get_pdf_str(v)}" for k, v in novos.items())
        d.xref_set_key(x, LUGAR, f"<</LastModified {agora}/Private<<{dentro}>>>>")
    return apagou


# ---------------------------------------------------------------- lista
class PintorFavorito(QStyledItemDelegate):
    def sizeHint(self, op, _idx):
        return QSize(100, op.fontMetrics.lineSpacing() + 12)

    def paint(self, p, op, idx):
        r = QRectF(op.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if op.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["marcado" if op.state & QStyle.State_Selected else "passa"]))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
        fita(p, QRectF(r.left() + 8, r.center().y() - 6, 8, 12))
        p.setFont(op.font)
        n = str(idx.data(Qt.UserRole)[1] + 1)
        w = op.fontMetrics.horizontalAdvance(n)
        p.setPen(QColor(tema.C["fraco"]))
        p.drawText(QRectF(r.right() - w - 8, r.top(), w + 2, r.height()), Qt.AlignRight | Qt.AlignVCenter, n)
        p.setPen(QColor(tema.C["texto"]))
        area = QRectF(r.left() + 24, r.top(), r.width() - w - 40, r.height())
        p.drawText(area, Qt.AlignLeft | Qt.AlignVCenter, op.fontMetrics.elidedText(idx.data(Qt.DisplayRole), Qt.ElideRight, int(area.width())))
        p.restore()

    def createEditor(self, pai, _op, _idx):
        e = QLineEdit(pai)
        e.setMaxLength(MAXIMO)
        e.setAccessibleName(tr("Nome do favorito"))
        return e

    def updateEditorGeometry(self, e, op, _idx):
        e.setGeometry(op.rect)

    def setModelData(self, e, _modelo, idx):
        self.parent().renomeou.emit(idx.data(Qt.UserRole)[0], e.text())


def fita(p, r: QRectF, contorno=None):
    """A fita de uma página favorita, com o recorte em V embaixo."""
    m = r.width() / 2
    p.setPen(QColor(contorno) if contorno else Qt.NoPen)
    p.setBrush(QColor(tema.ORELHA))
    p.drawPolygon([r.topLeft(), r.topRight(), r.bottomRight(), QPointF(r.left() + m, r.bottom() - m), r.bottomLeft()])


class ListaFavoritos(QListWidget):
    escolheu = Signal(int)
    renomeou = Signal(str, str)
    retirou = Signal(str)
    LINHAS = 8  # com mais que isso, a lista rola e o sumário continua à vista

    def __init__(self):
        super().__init__()
        self.setItemDelegate(PintorFavorito(self))
        self.setMouseTracking(True)
        self.setAccessibleName(tr("Favoritos"))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setEditTriggers(QAbstractItemView.EditKeyPressed)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.itemClicked.connect(self._ir)
        self.itemActivated.connect(self._ir)

    def _ir(self, it):
        self.escolheu.emit(it.data(Qt.UserRole)[1])

    def encher(self, estado):
        antes = self.currentItem().data(Qt.UserRole)[0] if self.currentItem() else ""
        self.clear()
        for i, p in enumerate(estado.pags):
            if p.uid not in estado.favoritos:
                continue
            nome = estado.favoritos[p.uid] or tr("Página {0}", i + 1)
            it = QListWidgetItem(nome)
            it.setFlags(it.flags() | Qt.ItemIsEditable)
            it.setData(Qt.UserRole, (p.uid, i))
            it.setData(Qt.AccessibleTextRole, tr("Página {0}: {1}", i + 1, nome))
            it.setToolTip(sem_formato(nome))
            self.addItem(it)
            if p.uid == antes:
                self.setCurrentItem(it)
        self._medir()

    def _medir(self):
        alt = self.sizeHintForRow(0) if self.count() else 0
        self.setFixedHeight(min(self.count(), self.LINHAS) * alt + (alt // 2 if self.count() > self.LINHAS else 0) + 2)

    def showEvent(self, e):
        super().showEvent(e)
        self._medir()  # a letra do tema só vale depois de aparecer

    def _menu(self, pos):
        it = self.itemAt(pos)
        if it:
            uid = it.data(Qt.UserRole)[0]
            m = QMenu(self)
            m.addAction(tr("Mudar o nome") + "\tF2", lambda: self.editItem(it))
            m.addAction(tr("Retirar dos favoritos") + "\t" + tr("Delete"), lambda: self.retirou.emit(uid))
            m.exec(self.viewport().mapToGlobal(pos))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete and self.currentItem():
            self.retirou.emit(self.currentItem().data(Qt.UserRole)[0])
            return
        super().keyPressEvent(e)
