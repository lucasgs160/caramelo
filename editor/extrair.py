"""Extrair as imagens de um PDF: acha, mostra e grava cada uma no tamanho em que ela está guardada.

A foto que já é JPG e as cores que todo programa abre saem sem recompressão. O resto (transparência, cores
de gráfica, formatos raros) vira PNG, ou JPG de qualidade alta quando a foto já era JPG.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import NamedTuple

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QListWidget, QListWidgetItem, QProgressDialog,
                               QPushButton, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QVBoxLayout)

from . import tema
from .dialogos import _botoes, _justa, _texto
from .idioma import tr, trn
from .pecas import Dialogo
from .pdfio import LOCK
from .tardio import pymupdf

MINI = 128
PEQUENA = 48  # pontos no lado menor: ícone, traço ou pedaço de fundo


class Achada(NamedTuple):
    src: str  # de qual PDF da aba; vazio para a que foi inserida aqui
    xref: int
    mascara: int
    nome: str  # o arquivo, na que foi inserida aqui
    w: int
    h: int

    @property
    def pequena(self) -> bool:
        return min(self.w, self.h) < PEQUENA


def _nome(b: bytes) -> bytes:
    """O nome sem os códigos #xx, com que o PDF escreve espaço e acento."""
    return re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m[1], 16)]), b)


def _usados(fluxo: bytes) -> set[bytes]:
    """Os nomes das imagens que o conteúdo da página manda desenhar."""
    return {_nome(n) for n in re.findall(rb"/([^\s/\[\]<>()%]+)\s+Do\b", fluxo)}


def da_pagina(acervo, e, i: int) -> list[Achada]:
    """As imagens que a página usa. A lista de recursos de um PDF costuma trazer também as de outras páginas."""
    g, saida = e.pags[i], []
    if g.src in acervo.docs:
        with LOCK:
            d = acervo.docs[g.src]
            p = d[g.idx]
            usados = {}
            for x, mascara, w, h, _, _, _, nome, _, dono in p.get_images(full=True):
                if dono not in usados:
                    try:
                        usados[dono] = _usados(d.xref_stream(dono) or b"" if dono else p.read_contents())
                    except Exception:
                        usados[dono] = set()
                if x > 0 and w > 0 and h > 0 and (nome.encode("utf-8", "replace") in usados[dono] or nome.encode("latin-1", "replace") in usados[dono]):
                    saida.append(Achada(g.src, x, mascara, "", w, h))
    return saida


def inseridas(imagens, e, i: int) -> list[Achada]:
    """As que a pessoa pôs na página aqui no app. O que está na página de baixo já foi achado em da_pagina."""
    saida = []
    for o in e.da_pagina(e.pags[i].uid):
        if o["t"] == "imagem" and not (img := imagens.pegar(o["img"])).isNull():
            saida.append(Achada("", 0, 0, o["img"], img.width(), img.height()))
    return saida


def _sem_ajuste(d, x) -> bool:
    """A imagem é mostrada como está guardada, sem inverter cores nem tornar uma delas transparente."""
    return all(d.xref_get_key(x, k)[0] == "null" for k in ("Decode", "Mask")) and d.xref_get_key(x, "ImageMask")[1] != "true"


def _pix(d, a: Achada):
    """A imagem como a página a mostra, em cinza ou RGB, com a transparência."""
    p = pymupdf.Pixmap(d, a.xref)
    if p.colorspace is None:  # recorte de uma cor só: o que é pintado fica preto
        fundo = pymupdf.Pixmap(pymupdf.csGRAY, p.irect, False)
        fundo.clear_with(0)
        return pymupdf.Pixmap(fundo, p)
    if p.colorspace.n not in (1, 3) or p.colorspace.name not in ("DeviceRGB", "DeviceGray"):
        p = pymupdf.Pixmap(pymupdf.csGRAY if p.colorspace.n == 1 else pymupdf.csRGB, p)
    if a.mascara:
        m = pymupdf.Pixmap(d, a.mascara)
        if m.colorspace is None or m.alpha or m.n != 1:
            m = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.Pixmap(m, 0) if m.alpha and m.colorspace else m)
        if (m.width, m.height) != (p.width, p.height):
            m = pymupdf.Pixmap(m, p.width, p.height, None)
        if p.alpha:
            p = pymupdf.Pixmap(p, 0)
        p = pymupdf.Pixmap(p, m)
    return p


def original(acervo, imagens, a: Achada) -> tuple[str, bytes]:
    """(extensão, conteúdo) para gravar."""
    if not a.src:
        c = imagens.caminho(a.nome)
        return c.suffix.lstrip(".").lower() or "png", c.read_bytes()
    with LOCK:
        d = acervo.docs[a.src]
        info = d.extract_image(a.xref)
        if not info:
            raise ValueError(tr("Não foi possível abrir a imagem."))
        jpg = info["ext"] in ("jpeg", "jpg")
        if not a.mascara and (jpg or info["ext"] == "png") and info["colorspace"] in (1, 3) and _sem_ajuste(d, a.xref):
            return "jpg" if jpg else "png", info["image"]
        p = _pix(d, a)
        return ("jpg", p.tobytes("jpeg", jpg_quality=95)) if jpg and not p.alpha else ("png", p.tobytes("png"))


def miniatura(acervo, imagens, a: Achada, lado=MINI) -> QImage:
    if not a.src:
        img = imagens.pegar(a.nome)
    else:
        with LOCK:
            p = _pix(acervo.docs[a.src], a)
            k = lado / max(p.width, p.height)
            if k < 1:  # sempre uma cópia: a biblioteca guarda a original na memória e a usa de novo para gravar e para desenhar a página
                p = pymupdf.Pixmap(p, max(1, round(p.width * k)), max(1, round(p.height * k)), None)
            if p.n - p.alpha == 1:
                p = pymupdf.Pixmap(pymupdf.csRGB, p)
            img = QImage(p.samples, p.width, p.height, p.stride, QImage.Format_RGBA8888 if p.alpha else QImage.Format_RGB888).copy()
    return img if max(img.width(), img.height()) <= lado else img.scaled(lado, lado, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class PintorImagem(QStyledItemDelegate):
    """A miniatura com a caixinha no canto dela. `apagar`: a que não está marcada fica apagada."""
    TAM = QSize(MINI + 32, MINI + 60)

    def __init__(self, pai=None, apagar=True):
        super().__init__(pai)
        self.apagar = apagar

    def sizeHint(self, *_):
        return self.TAM

    def editorEvent(self, e, modelo, op, idx):
        """Só o teclado marca por aqui: o clique vale na miniatura toda, e quem cuida dele é a janela."""
        return e.type() == QEvent.KeyPress and super().editorEvent(e, modelo, op, idx)

    def paint(self, p, op, idx):
        img, sai = idx.data(Qt.UserRole + 1), Qt.CheckState(idx.data(Qt.CheckStateRole)) == Qt.Checked
        c = QRectF(op.rect).adjusted(3, 3, -3, -3)
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if op.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["passa"]))
            p.drawRoundedRect(c, 9, 9)
        if op.state & QStyle.State_HasFocus:
            p.setPen(QPen(QColor(tema.C["foco"]), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(c, 9, 9)
        x, y, w, h = c.center().x() - MINI / 2, c.top() + 8, MINI, MINI
        if img is not None and not img.isNull():
            w, h = img.width() / img.devicePixelRatio(), img.height() / img.devicePixelRatio()
            x, y = x + (MINI - w) / 2, y + (MINI - h) / 2
        r = QRect(round(x), round(y), max(1, round(w)), max(1, round(h)))
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setOpacity(1 if sai or not self.apagar else .4)
        if img is not None and not img.isNull():
            p.fillRect(r, Qt.white)
            if img.hasAlphaChannel():  # o xadrez de sempre, para a transparência aparecer nos dois temas
                p.save()
                p.setClipRect(r)
                for b in range(0, r.height(), 8):
                    for a in range(b % 16, r.width(), 16):
                        p.fillRect(r.x() + a, r.y() + b, 8, 8, QColor("#d3d3d3"))
                p.restore()
            p.drawImage(r, img)
        p.setPen(QColor(tema.C["fraco"]))  # sem a borda, uma imagem branca some no tema claro
        p.setBrush(Qt.NoBrush)
        p.drawRect(r.adjusted(0, 0, -1, -1))
        p.setOpacity(1)
        caixa = QStyleOptionViewItem(op)
        caixa.rect = QRect(r.x() - 6, r.y() - 6, 16, 16)
        caixa.state = QStyle.State_Enabled | (QStyle.State_On if sai else QStyle.State_Off)
        op.widget.style().drawPrimitive(QStyle.PE_IndicatorItemViewItemCheck, caixa, p, op.widget)
        p.setPen(QColor(tema.C["texto" if sai or not self.apagar else "fraco"]))
        p.drawText(QRectF(c.left(), c.top() + MINI + 14, c.width(), c.height() - MINI - 14), Qt.AlignHCenter | Qt.AlignTop, idx.data(Qt.DisplayRole))
        p.restore()


class DialogoExtrair(Dialogo):
    """As imagens do PDF em miniaturas; vai para a pasta o que estiver marcado."""

    def __init__(self, aba, pai=None):
        super().__init__(pai)
        self.aba, self.feitos, self.falhas = aba, [], 0
        self.achadas: dict[Achada, list[int]] = {}  # a imagem -> as páginas dela
        self.setWindowTitle(tr("Extrair imagens"))
        self.resize(720, 560)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        self.explica = _texto(tr("Cada imagem sai no tamanho em que está guardada no PDF. O PDF aberto não muda."), "")
        v.addWidget(self.explica)
        self.lista = QListWidget()
        self.lista.setObjectName("capas")
        self.lista.setAccessibleName(tr("Imagens do PDF"))
        self.lista.setViewMode(QListWidget.IconMode)
        self.lista.setMovement(QListWidget.Static)
        self.lista.setResizeMode(QListWidget.Adjust)
        self.lista.setSelectionMode(QAbstractItemView.SingleSelection)
        self.lista.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.lista.setItemDelegate(PintorImagem(self.lista))
        self.lista.setGridSize(PintorImagem.TAM)
        self.lista.setMouseTracking(True)
        self.lista.setMinimumHeight(260)
        self.lista.itemChanged.connect(lambda _: self._contar())
        self.lista.itemClicked.connect(lambda i: i.setCheckState(Qt.Unchecked if i.checkState() == Qt.Checked else Qt.Checked))
        v.addWidget(self.lista, 1)
        h = QHBoxLayout()
        self.b_todas, self.b_nenhuma = QPushButton(tr("Marcar todas")), QPushButton(tr("Desmarcar todas"))
        for b, s in ((self.b_todas, True), (self.b_nenhuma, False)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, s=s: self._marcar(s))
            h.addWidget(b)
        h.addStretch()
        v.addLayout(h)
        self.recado = _texto(tr("Procurando imagens…"))
        v.addWidget(self.recado)
        self.b_nao, self.b_ir = _botoes(self, (tr("Cancelar"), self.reject), (tr("Escolher pasta e salvar"), self._salvar))
        self._pagina, self._mini = 0, 0
        self._relogio = QTimer(self)
        self._relogio.timeout.connect(self._passo)
        self._relogio.start(0)
        self.finished.connect(self._relogio.stop)
        self._contar()

    # ------------------------------------------------------------ procurar
    def _passo(self):
        """Um pouco por vez, para a janela responder durante a busca."""
        fim, e = time.monotonic() + .03, self.aba.estado
        while time.monotonic() < fim:
            if self._pagina < len(e.pags):
                i = self._pagina
                self._pagina += 1
                try:
                    achadas = da_pagina(self.aba.acervo, e, i)
                except Exception:  # uma página estragada não impede as outras
                    achadas = []
                for a in dict.fromkeys(achadas + inseridas(self.aba.imagens, e, i)):
                    self._por(a, i + 1)
                if self._pagina == len(e.pags):
                    self._contar()
            elif self._mini < self.lista.count():
                item = self.lista.item(self._mini)
                self._mini += 1
                dpr = self.devicePixelRatioF()
                try:
                    img = miniatura(self.aba.acervo, self.aba.imagens, item.data(Qt.UserRole), round(MINI * dpr))
                    img.setDevicePixelRatio(dpr)
                except Exception:
                    continue  # fica só a moldura
                self.lista.blockSignals(True)
                item.setData(Qt.UserRole + 1, img)
                self.lista.blockSignals(False)
                self.lista.viewport().update()
            else:
                self._relogio.stop()
                return

    def _por(self, a: Achada, pagina: int):
        if a in self.achadas:
            self.achadas[a].append(pagina)
            return
        self.achadas[a] = [pagina]
        medida = f"{a.w} × {a.h}"
        i = QListWidgetItem(f"{tr('Página {0}', pagina)}\n{medida}")
        i.setData(Qt.UserRole, a)
        i.setData(Qt.AccessibleTextRole, f"{tr('Página {0}', pagina)}, {medida}")
        i.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
        i.setCheckState(Qt.Unchecked if a.pequena else Qt.Checked)
        self.lista.blockSignals(True)
        self.lista.addItem(i)
        self.lista.blockSignals(False)

    # ------------------------------------------------------------ marcar
    def _itens(self):
        return [self.lista.item(k) for k in range(self.lista.count())]

    def marcadas(self) -> list[Achada]:
        return [i.data(Qt.UserRole) for i in self._itens() if i.checkState() == Qt.Checked]

    def _marcar(self, sim: bool):
        self.lista.blockSignals(True)
        for i in self._itens():
            i.setCheckState(Qt.Checked if sim else Qt.Unchecked)
        self.lista.blockSignals(False)
        self.lista.viewport().update()
        self._contar()

    def _contar(self):
        n, total = len(self.marcadas()), self.lista.count()
        pronto = self._pagina >= len(self.aba.estado.pags)
        for b in (self.b_todas, self.b_nenhuma):
            b.setEnabled(pronto and total > 0)
        self.b_ir.setEnabled(pronto and n > 0)
        if not pronto:
            return
        if not total:
            self.recado.setText(tr("Este PDF não tem imagens. Desenhos e gráficos feitos de linhas não contam; para eles, use “PDF para imagens”."))
            self._nada()
            return
        pequenas = sum(i.data(Qt.UserRole).pequena and i.checkState() != Qt.Checked for i in self._itens())
        t = trn(total, "{1} de {0} imagem marcada.", "{1} de {0} imagens marcadas.", n)
        if pequenas:
            t += " " + trn(pequenas, "{0} muito pequena ficou desmarcada.", "{0} muito pequenas ficaram desmarcadas.")
        self.recado.setText(t)

    def _nada(self):
        """Sem o que marcar, fica só a resposta."""
        for w in (self.explica, self.lista, self.b_todas, self.b_nenhuma, self.b_ir):
            w.hide()
        self.b_nao.setText(tr("Fechar"))
        self.b_nao.setFocus()
        self.resize(420, 0)
        _justa(self)

    # ------------------------------------------------------------ gravar
    def _salvar(self):
        ini = str(self.aba.caminho.parent) if self.aba.caminho else str(Path.home())
        pasta = QFileDialog.getExistingDirectory(self, tr("Pasta para as imagens"), ini)
        if not pasta:
            return
        try:
            self.gravar(Path(pasta))
        except OSError as e:
            t = tr("Não foi possível gravar em {0}. {1}", pasta, e.strerror or e)
            if n := len(self.feitos):
                t += ". " + trn(n, "{0} imagem já tinha sido salva.", "{0} imagens já tinham sido salvas.")
            self.recado.setText(t)
            return
        if self.feitos:
            self.accept()
        elif self.falhas:
            self.recado.setText(tr("Não foi possível ler as imagens marcadas."))

    def gravar(self, pasta: Path) -> tuple[list[Path], int]:
        """Grava as marcadas. OSError se a pasta não aceitar; as que já saíram ficam em `feitos`."""
        quais = self.marcadas()
        self.feitos, self.falhas = [], 0
        casas = max(2, len(str(len(quais))))
        prog = QProgressDialog(tr("Salvando imagens…"), tr("Cancelar"), 0, len(quais), self)
        prog.setWindowModality(Qt.WindowModal)
        try:
            for n, a in enumerate(quais, 1):
                prog.setValue(n - 1)
                QApplication.processEvents()
                if prog.wasCanceled():
                    break
                try:
                    ext, b = original(self.aba.acervo, self.aba.imagens, a)
                except OSError:
                    raise
                except Exception:
                    self.falhas += 1
                    continue
                base = f"{Path(self.aba.nome).stem} - {tr('imagem')} {n:0{casas}d} ({tr('página')} {self.achadas[a][0]})"
                c, k = pasta / f"{base}.{ext}", 2
                while c.exists():
                    c, k = pasta / f"{base} ({k}).{ext}", k + 1
                try:
                    c.write_bytes(b)
                except OSError:
                    try:  # disco cheio: não deixa uma imagem pela metade
                        c.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise
                self.feitos.append(c)
        finally:
            prog.reset()  # senão, depois de um erro, ele ainda abriria sozinho por cima do aviso
            prog.deleteLater()
        return self.feitos, self.falhas
