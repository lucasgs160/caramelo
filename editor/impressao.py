"""Caixa de impressão própria, com prévia, e a janela de PDF para imagens."""
from __future__ import annotations

import math
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QMarginsF, QPointF, QProcess, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPen
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton, QSizePolicy, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

from . import tema
from .idioma import tr, trn
from .local import WINDOWS, do_windows
from .modelo import MM, ler_intervalo, ordem_livreto
from .pdfio import compor
from .pecas import Dialogo, Dica

GRADES = {1: (1, 1), 2: (2, 1), 4: (2, 2), 6: (3, 2), 9: (3, 3), 16: (4, 4)}  # colunas x linhas, papel deitado


def montar_folhas(paginas: list[int], tams: list[tuple], por_folha=1, livreto=False, orient="auto",
                  papel=(595.0, 842.0)) -> list[dict]:
    """Cada face: {'deitada': bool, 'celulas': [(índice ou None, retângulo de 0 a 1)]}"""
    if livreto:
        return [{"deitada": True, "celulas": [(e, QRectF(0, 0, .5, 1)), (d, QRectF(.5, 0, .5, 1))]}
                for e, d in ordem_livreto(paginas)]
    folhas = []
    for i in range(0, len(paginas), por_folha):
        bloco = paginas[i:i + por_folha]
        a, b = GRADES[por_folha]

        def aproveita(deitada):
            """Maior escala que a página alcança nesta orientação."""
            pw, ph = (papel[1], papel[0]) if deitada else papel
            c, l = (max(a, b), min(a, b)) if deitada else (min(a, b), max(a, b))
            w, h = tams[bloco[0]]
            return min(pw / c / w, ph / l / h)
        deitada = {"retrato": False, "paisagem": True}.get(orient, aproveita(True) > aproveita(False) * 1.001)
        c, l = (max(a, b), min(a, b)) if deitada else (min(a, b), max(a, b))
        folhas.append({"deitada": deitada, "celulas": [
            (p, QRectF((k % c) / c, (k // c) / l, 1 / c, 1 / l)) for k, p in enumerate(bloco)]})
    return folhas


MARCA = 11.0  # pontos: o risco que mostra onde a folha seguinte encosta


def montar_poster(paginas: list[int], tams: list[tuple], colunas=2, cola=28.35, orient="auto", papel=(595.0, 842.0), util=None) -> list[dict]:
    """Cada página ampliada até ocupar `colunas` folhas de largura e quantas forem precisas de altura.

    `cola`: a faixa, em pontos, que se repete entre duas folhas vizinhas. `util`: a parte do papel em pé em que a impressora alcança.
    Cada face leva "poster": (escala, x e y do canto dela no pôster, em pontos, coluna, linha, colunas, linhas, cola).
    """
    util = util or QRectF(0, 0, *papel)
    folhas = []
    for i in paginas:
        w, h = tams[i]
        opcoes = []
        for deitada in (False, True):
            if orient != "auto" and deitada != (orient == "paisagem"):
                continue
            uw, uh = (util.height(), util.width()) if deitada else (util.width(), util.height())
            s = min(cola, uw / 3, uh / 3)
            k = (colunas * uw - (colunas - 1) * s) / w
            linhas = max(1, math.ceil((h * k - s) / (uh - s) - 1e-6))
            opcoes.append((w * k * h * k / (colunas * linhas * uw * uh), not deitada, deitada, uw, uh, s, k, linhas))
        _, _, deitada, uw, uh, s, k, linhas = max(opcoes)
        folhas += [{"deitada": deitada, "celulas": [(i, QRectF(0, 0, 1, 1))], "poster": (k, c * (uw - s), l * (uh - s), c, l, colunas, linhas, s)}
                   for l in range(linhas) for c in range(colunas)]
    return folhas


def _pintar_poster(p, folha, area: QRectF, px: float, imagem, cinza):
    i, (k, x, y, c, l, colunas, linhas, s) = folha["celulas"][0][0], folha["poster"]
    w, h = imagem.tam(i)
    parte = QRectF(x / k, y / k, area.width() / px / k, area.height() / px / k).intersected(QRectF(0, 0, w, h))
    if not parte.isEmpty():
        parte, img = imagem.parte(i, k * px, parte)
        if cinza:
            img = img.convertToFormat(QImage.Format_Grayscale8)
        p.save()
        p.setClipRect(area, Qt.IntersectClip)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF(area.x() + (parte.x() * k - x) * px, area.y() + (parte.y() * k - y) * px, parte.width() * k * px, parte.height() * k * px), img)
        p.restore()
    if s:  # riscos curtos nas pontas: até ali vai a cola, e ali encosta a borda da folha vizinha
        p.setPen(QPen(QColor(120, 120, 120), max(1.0, .4 * px)))
        m, g = min(MARCA, s) * px, s * px
        for bx in ([area.left() + g] if c else []) + ([area.right() - g] if c + 1 < colunas else []):
            for a, b in ((area.top(), m), (area.bottom(), -m)):
                p.drawLine(QPointF(bx, a), QPointF(bx, a + b))
        for by in ([area.top() + g] if l else []) + ([area.bottom() - g] if l + 1 < linhas else []):
            for a, b in ((area.left(), m), (area.right(), -m)):
                p.drawLine(QPointF(a, by), QPointF(a + b, by))


def pintar_folha(p: QPainter, folha: dict, papel_px: tuple, util_px: QRectF, px_ponto: float, imagem, escala="ajustar",
                 pct=100, cinza=False):
    """Pinta uma face no papel em pé; faces deitadas são giradas. `imagem(i, escala)` devolve a página."""
    p.save()
    larg, alt = papel_px
    area = QRectF(util_px)
    if folha["deitada"]:
        p.translate(larg, 0)
        p.rotate(90)
        area = QRectF(util_px.top(), larg - util_px.right(), util_px.height(), util_px.width())
        larg, alt = alt, larg
    if "poster" in folha:
        _pintar_poster(p, folha, area, px_ponto, imagem, cinza)
        p.restore()
        return
    varias = len(folha["celulas"]) > 1
    for i, c in folha["celulas"]:
        if i is None:
            continue
        cel = QRectF(area.x() + c.x() * area.width(), area.y() + c.y() * area.height(),
                     c.width() * area.width(), c.height() * area.height())
        if varias:
            f = min(cel.width(), cel.height()) * .02
            cel.adjust(f, f, -f, -f)
        w, h = imagem.tam(i)
        cabe = min(cel.width() / w, cel.height() / h)
        k = cabe if escala == "ajustar" or varias else px_ponto * (pct / 100)
        if escala == "reduzir" and not varias:
            k = min(cabe, px_ponto)
        centro = cel.center() if escala == "ajustar" or varias else QRectF(0, 0, larg, alt).center()
        alvo = QRectF(centro.x() - w * k / 2, centro.y() - h * k / 2, w * k, h * k)
        img = imagem(i, k)
        if cinza:
            img = img.convertToFormat(QImage.Format_Grayscale8)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(alvo, img)
    p.restore()


class Paginas:
    """Fornece as páginas prontas, com ou sem marcações. Guarda só as últimas: em 600 dpi, uma A4 ocupa 140 MB."""
    MEMORIA = 200e6

    def __init__(self, aba, marcas=True, limite=None):
        self.aba, self.marcas, self.limite = aba, marcas, limite
        self._cache: OrderedDict = OrderedDict()

    def tam(self, i):
        return self.aba.estado.pags[i].tam

    def parte(self, i, k, r: QRectF) -> tuple[QRectF, QImage]:
        """Um pedaço da página. Volta com ele o retângulo certo: os lados caem em pontos inteiros da imagem."""
        k = min(k, self.limite or k)
        w, h = self.tam(i)
        x0, y0, x1, y1 = math.floor(r.left() * k) / k, math.floor(r.top() * k) / k, min(w, math.ceil(r.right() * k) / k), min(h, math.ceil(r.bottom() * k) / k)
        r = QRectF(x0, y0, x1 - x0, y1 - y0)
        img = self(i, k, r)
        return QRectF(x0, y0, img.width() / k, img.height() / k), img

    def __call__(self, i, k, parte=None):
        if self.limite:
            k = min(k, self.limite)
        ch = (i, round(k, 3), parte and parte.getRect())
        if ch not in self._cache:
            w, h = (parte.width(), parte.height()) if parte else self.tam(i)
            nova = w * k * h * k * 4  # abre espaço antes de compor, para as duas não ocuparem memória juntas
            while self._cache and nova + sum(x.sizeInBytes() for x in self._cache.values()) > self.MEMORIA:
                self._cache.popitem(last=False)
            self._cache[ch] = compor(self.aba.acervo, self.aba.estado, i, k, self.aba.imagens, "impressao", self.marcas, parte)
        self._cache.move_to_end(ch)
        return self._cache[ch]


class Previa(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(420, 480)
        self.folha = None
        self.papel = (595.0, 842.0)
        self.util = QRectF(0, 0, 595, 842)
        self.args = {}
        self.fonte = None

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(tema.C["fundo"]))
        if not self.folha:
            return
        w, h = self.papel
        deit = self.folha["deitada"]
        vw, vh = (h, w) if deit else (w, h)
        k = min((self.width() - 40) / vw, (self.height() - 40) / vh)
        p.translate((self.width() - vw * k) / 2, (self.height() - vh * k) / 2)
        p.fillRect(QRectF(3, 4, vw * k, vh * k), QColor(0, 0, 0, 50))
        p.fillRect(QRectF(0, 0, vw * k, vh * k), Qt.white)
        p.setClipRect(QRectF(0, 0, vw * k, vh * k))
        if deit:  # mostra a folha deitada como será lida
            p.rotate(-90)
            p.translate(-w * k, 0)
        u = QRectF(self.util.x() * k, self.util.y() * k, self.util.width() * k, self.util.height() * k)
        pintar_folha(p, self.folha, (w * k, h * k), u, k, self.fonte, **self.args)
        p.setPen(QPen(QColor(169, 101, 42, 110), 1, Qt.DashLine))
        p.drawRect(u)


def _foco_no_principal(botao):
    """No Linux, o Enter aciona o que está em foco: começando em uma lista, ela abriria, e Ctrl+P e Enter não imprimiria."""
    if not WINDOWS:
        botao.setFocus()


class DialogoImpressao(Dialogo):
    def __init__(self, aba, atual: int, pai=None):
        super().__init__(pai)
        self.aba, self.atual = aba, atual
        self.setWindowTitle(tr("Imprimir"))
        self.resize(940, 680)
        raiz = QHBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)
        lado = QWidget()
        lado.setObjectName("lateral")
        lado.setFixedWidth(412 if WINDOWS else 432)  # no Linux, a mesma letra sai um pouco mais larga
        v = QVBoxLayout(lado)
        v.setContentsMargins(18, 18, 18, 18)
        f = QFormLayout()
        f.setVerticalSpacing(9)
        v.addLayout(f)
        self.impressora = QComboBox()
        self.impressora.addItems(QPrinterInfo.availablePrinterNames())
        self.impressora.setCurrentText(QPrinterInfo.defaultPrinterName())
        f.addRow(tr("Impressora"), self.impressora)
        self.prop = QPushButton(tr("Propriedades da impressora"))
        self.prop.setToolTip(tr("Abre a janela do fabricante: bandeja, tipo de papel e qualidade da tinta."))
        self.prop.clicked.connect(self._propriedades)
        f.addRow("", self.prop)
        if not WINDOWS:
            f.setRowVisible(self.prop, False)  # essa janela é do Windows
        self.copias = QSpinBox()
        self.copias.setRange(1, 999)
        self.juntas = QCheckBox(tr("Agrupar|cópias"))
        self.juntas.setChecked(True)
        self.juntas.setToolTip(tr("Imprime o documento inteiro antes de começar a próxima cópia."))
        h = QHBoxLayout()
        h.addWidget(self.copias)
        h.addWidget(self.juntas)
        h.addStretch()
        f.addRow(tr("Cópias"), h)
        self.quais = self._combo([tr("Todas"), tr("Página atual"), tr("Intervalo")])
        f.addRow(tr("Páginas"), self.quais)
        self.intervalo = QLineEdit()
        self.intervalo.setPlaceholderText(tr("Ex.: 1-3, 5, 8-12"))
        f.addRow("", self.intervalo)
        self.lados = self._combo([tr("Todos"), tr("Só ímpares (frentes)"), tr("Só pares (versos)")])
        f.addRow(tr("Lados"), self.lados)
        self.duplex = self._combo([tr("Só um lado"), tr("Frente e verso, borda longa"), tr("Frente e verso, borda curta")])
        f.addRow(tr("Frente e verso"), self.duplex)
        self.papel = QComboBox()
        f.addRow(tr("Papel"), self.papel)
        self.orient = self._combo([tr("Automática"), tr("Retrato"), tr("Paisagem")])
        f.addRow(tr("Orientação"), self.orient)
        self.layout_ = self._combo([tr("1 página por folha"), tr("2 páginas por folha"), tr("4 páginas por folha"), tr("6 páginas por folha"),
                                    tr("9 páginas por folha"), tr("16 páginas por folha"), tr("Livreto"), tr("Pôster: 1 página em várias folhas")])
        f.addRow(tr("Disposição"), self.layout_)
        self.colunas = QSpinBox()
        self.colunas.setRange(1, 10)
        self.colunas.setValue(2)
        self.cola = self._combo([tr("Sem faixa para colar"), tr("{0} mm para colar", 5), tr("{0} mm para colar", 10), tr("{0} mm para colar", 15)])
        self.cola.setCurrentIndex(2)
        self.cola.setToolTip(tr("Faixa que se repete nas folhas vizinhas. Os riscos nas pontas mostram onde cada folha encosta."))
        f.addRow(tr("Largura"), self.colunas)
        f.addRow("", self.cola)
        self.medida_poster = QLabel()
        self.medida_poster.setObjectName("dica")
        self.medida_poster.setWordWrap(True)
        f.addRow("", self.medida_poster)
        self._form = f
        self.escala = self._combo([tr("Ajustar ao papel"), tr("Reduzir só se não couber"), tr("Tamanho real"), tr("Personalizada")])
        self.pct = QSpinBox()
        self.pct.setRange(10, 400)
        self.pct.setValue(100)
        self.pct.setSuffix(" %")
        f.addRow(tr("Escala"), self.escala)
        f.addRow("", self.pct)
        self.qualidade = self._combo([tr("Rascunho (150 dpi)"), tr("Normal (300 dpi)"), tr("Alta (600 dpi)")])
        self.qualidade.setCurrentIndex(1)
        f.addRow(tr("Qualidade"), self.qualidade)
        self.cinza = QCheckBox(tr("Tons de cinza"))
        self.marcas = QCheckBox(tr("Imprimir marca-texto, riscos e comentários"))
        self.marcas.setChecked(True)
        f.addRow("", self.cinza)
        f.addRow("", self.marcas)
        self.aviso = QLabel()
        self.aviso.setObjectName("aviso")
        self.aviso.setWordWrap(True)
        v.addWidget(self.aviso)
        v.addStretch()
        b = QHBoxLayout()
        cancelar = QPushButton(tr("Cancelar"))
        cancelar.clicked.connect(self.reject)
        self.ok = QPushButton(tr("Imprimir"))
        self.ok.setObjectName("principal")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self._imprimir)
        for w in (self.prop, cancelar):
            w.setAutoDefault(False)  # senão o Enter em um campo abriria as propriedades da impressora
        b.addWidget(cancelar)
        b.addWidget(self.ok, 1)
        v.addLayout(b)
        dir_ = QVBoxLayout()
        dir_.setSpacing(0)
        self.previa = Previa()
        dir_.addWidget(self.previa, 1)
        nav = QWidget()
        nav.setObjectName("rodape")
        nh = QHBoxLayout(nav)
        self.ant, self.prox, self.rotulo = QToolButton(), QToolButton(), QLabel()
        self.ant.setIcon(tema.icone("anterior"))
        self.prox.setIcon(tema.icone("proximo"))
        self.ant.setToolTip(tr("Folha anterior"))
        self.prox.setToolTip(tr("Próxima folha"))
        self.ant.clicked.connect(lambda: self._ir(-1))
        self.prox.clicked.connect(lambda: self._ir(1))
        nh.addStretch()
        for w in (self.ant, self.rotulo, self.prox):
            nh.addWidget(w)
        nh.addStretch()
        dir_.addWidget(nav)
        raiz.addWidget(lado)
        raiz.addLayout(dir_, 1)
        self.k = 0
        self.folhas = []
        self._espera = QTimer(self, singleShot=True, interval=150)
        self._espera.timeout.connect(self._atualizar)
        self.impressora.currentIndexChanged.connect(self._trocou)
        for w in (self.quais, self.lados, self.papel, self.orient, self.layout_, self.escala, self.duplex, self.cola):
            w.currentIndexChanged.connect(lambda _: self._espera.start())
        for w in (self.pct, self.colunas):
            w.valueChanged.connect(lambda _: self._espera.start())
        self.intervalo.textChanged.connect(lambda _: self._espera.start())
        self.cinza.toggled.connect(lambda _: self._espera.start())
        self.marcas.toggled.connect(lambda _: self._espera.start())
        self._trocou()
        _foco_no_principal(self.ok)

    @staticmethod
    def _combo(itens):
        c = QComboBox()
        c.addItems(itens)
        return c

    def _trocou(self):
        info = QPrinterInfo.printerInfo(self.impressora.currentText())
        self.papel.blockSignals(True)
        antes = self.papel.currentText() or info.defaultPageSize().name()
        self.papel.clear()
        for t in info.supportedPageSizes() or [QPageSize(QPageSize.A4)]:
            self.papel.addItem(t.name(), t)
        i = self.papel.findText(antes)
        self.papel.setCurrentIndex(i if i >= 0 else max(0, self.papel.findText("A4")))
        self.papel.blockSignals(False)
        tem = any(m in info.supportedDuplexModes() for m in (QPrinter.DuplexLongSide, QPrinter.DuplexShortSide, QPrinter.DuplexAuto))
        self._tem_duplex = tem
        if not tem:
            self.duplex.setCurrentIndex(0)
        self.duplex.setToolTip("" if tem else tr("Esta impressora não informa frente e verso automático. "
                               "Imprima as frentes, vire o papel e imprima os versos usando “Lados”."))
        self.cinza.setEnabled(True)
        self._atualizar()

    def _propriedades(self):
        QProcess.startDetached(do_windows("rundll32.exe"), ["printui.dll,PrintUIEntry", "/e", "/n", self.impressora.currentText()])

    def paginas(self) -> list[int]:
        n = len(self.aba.estado.pags)
        q = self.quais.currentIndex()
        return list(range(n)) if q == 0 else [self.atual] if q == 1 else ler_intervalo(self.intervalo.text(), n)

    def _criar_impressora(self) -> QPrinter:
        pr = QPrinter(QPrinterInfo.printerInfo(self.impressora.currentText()), QPrinter.HighResolution)
        pr.setPageSize(self.papel.currentData())
        pr.setPageOrientation(QPageLayout.Portrait)
        pr.setFullPage(True)
        return pr

    def opcoes(self) -> dict:
        esc = ("ajustar", "reduzir", "real", "real")[self.escala.currentIndex()]
        return {"escala": esc, "pct": self.pct.value() if self.escala.currentIndex() == 3 else 100,
                "cinza": self.cinza.isChecked()}

    def _atualizar(self):
        self.intervalo.setVisible(self.quais.currentIndex() == 2)
        self.pct.setVisible(self.escala.currentIndex() == 3)
        livreto, poster = self.layout_.currentIndex() == 6, self.layout_.currentIndex() == 7
        self.colunas.setSuffix(" " + trn(self.colunas.value(), "folha", "folhas"))
        for w in (self.colunas, self.cola, self.medida_poster):
            self._form.setRowVisible(w, poster)
        self.lados.setEnabled(not poster)  # o pôster se cola: não tem verso
        self.duplex.setEnabled(self._tem_duplex and not poster)
        self.escala.setEnabled(self.layout_.currentIndex() == 0)
        self.orient.setEnabled(not livreto)
        msg = ""
        try:
            pags = self.paginas()
        except ValueError as e:
            pags, msg = [], str(e) if "página" in str(e) or "intervalo" in str(e) else tr("Intervalo inválido. Use, por exemplo, 1-3, 5.")
        if not self.impressora.count():
            pags, msg = [], tr("Nenhuma impressora instalada no Windows.") if WINDOWS else tr("Nenhuma impressora instalada neste computador.")
        self.folhas = []
        if pags:
            pr = self._criar_impressora()
            lay = pr.pageLayout()
            r = lay.fullRect(QPageLayout.Point)
            self.previa.papel = (r.width(), r.height())
            m = lay.minimumMargins()
            self.previa.util = r.marginsRemoved(QMarginsF(m))
            por = [1, 2, 4, 6, 9, 16, 2, 1][self.layout_.currentIndex()]
            orient = ["auto", "retrato", "paisagem"][self.orient.currentIndex()]
            tams = [p.tam for p in self.aba.estado.pags]
            if poster:
                self.folhas = montar_poster(pags, tams, self.colunas.value(), self.cola.currentIndex() * 5 * MM, orient, self.previa.papel, self.previa.util)
                k, *_, c, l, _ = self.folhas[0]["poster"]
                w, h = tams[pags[0]]
                self.medida_poster.setText(
                    trn(c * l, "Página {1}: {2} × {3} cm, em {0} folha.", "Página {1}: {2} × {3} cm, em {0} folhas.", pags[0] + 1, round(w * k / MM / 10), round(h * k / MM / 10)) +
                    (" " + tr("Ao todo, {0} folhas.", len(self.folhas)) if len(pags) > 1 else ""))
            else:
                self.folhas = montar_folhas(pags, tams, por, livreto, orient, self.previa.papel)
            passo = 0 if poster else self.lados.currentIndex()
            if passo:
                self.folhas = self.folhas[passo - 1::2]
            if not self.folhas:
                msg = tr("Não há versos para imprimir.")
            if livreto and self.duplex.currentIndex() == 1:
                msg = tr("Para livreto, use frente e verso pela borda curta.")
        self.aviso.setText(msg)
        self.ok.setEnabled(bool(self.folhas))
        if not self.previa.fonte or self.previa.fonte.marcas != self.marcas.isChecked():
            self.previa.fonte = Paginas(self.aba, self.marcas.isChecked(), 1.6)
        self.previa.args = self.opcoes()
        self._ir(0)

    def _ir(self, d):
        n = len(self.folhas)
        self.k = max(0, min(n - 1, self.k + d))
        self.previa.folha = self.folhas[self.k] if n else None
        self.rotulo.setText(tr("Folha {0} de {1}", self.k + 1, n) if n else tr("Sem folhas"))
        self.ant.setEnabled(self.k > 0)
        self.prox.setEnabled(self.k < n - 1)
        self.previa.update()

    def _imprimir(self):
        pr = self._criar_impressora()
        pr.setDocName(self.aba.nome)
        pr.setResolution((150, 300, 600)[self.qualidade.currentIndex()])
        pr.setDuplex((QPrinter.DuplexNone, QPrinter.DuplexLongSide, QPrinter.DuplexShortSide)[self.duplex.currentIndex() if self.layout_.currentIndex() != 7 else 0])
        pr.setColorMode(QPrinter.GrayScale if self.cinza.isChecked() else QPrinter.Color)
        try:
            if imprimir(pr, self.folhas, Paginas(self.aba, self.marcas.isChecked()), self.opcoes(),
                        self.copias.value(), self.juntas.isChecked(), self):
                self.accept()
        except OSError as e:
            QMessageBox.warning(self, tr("Imprimir"), str(e))


def imprimir(pr: QPrinter, folhas, fonte, opcoes, copias=1, juntas=True, pai=None) -> bool:
    sequencia = folhas * copias if juntas else [f for f in folhas for _ in range(copias)]
    if juntas and copias > 1 and pr.duplex() != QPrinter.DuplexNone and len(folhas) % 2:
        vazia = {"deitada": False, "celulas": []}  # cada cópia começa em folha nova
        sequencia = (folhas + [vazia]) * copias
    p = QPainter()
    if not p.begin(pr):
        raise OSError(tr("A impressora não respondeu. Confira se ela está ligada e tente de novo."))
    lay, dpi = pr.pageLayout(), pr.resolution()
    papel = pr.paperRect(QPrinter.DevicePixel)
    util = lay.fullRect(QPageLayout.Point).marginsRemoved(QMarginsF(lay.minimumMargins()))
    k = dpi / 72
    util = QRectF(util.x() * k, util.y() * k, util.width() * k, util.height() * k)
    prog = None
    if pai:
        prog = QProgressDialog(tr("Enviando para a impressora…"), tr("Cancelar"), 0, len(sequencia), pai)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(400)
    for n, folha in enumerate(sequencia):
        if prog:
            prog.setValue(n)
            QApplication.processEvents()
            if prog.wasCanceled():
                pr.abort()
                p.end()
                return False
        if n and not pr.newPage():
            p.end()
            raise OSError(tr("A impressão foi interrompida pela impressora."))
        pintar_folha(p, folha, (papel.width(), papel.height()), util, k, fonte, **opcoes)
    p.end()
    if prog:
        prog.setValue(len(sequencia))
    return True


class DialogoExportar(QDialog):
    """PDF para imagens. `atual` é None quando o PDF foi escolhido só para isto e não está na tela."""

    def __init__(self, aba, atual, pai=None):
        super().__init__(pai)
        self.aba, self.atual = aba, atual
        self.setWindowTitle(tr("PDF para imagens"))
        self.setMinimumWidth(440)
        v = QVBoxLayout(self)
        f = QFormLayout()
        v.addLayout(f)
        if atual is None:
            nome = Dica(aba.nome, Qt.ElideMiddle)
            nome.setMinimumWidth(240)
            nome.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # um nome longo não alarga a janela
            f.addRow(tr("Arquivo"), nome)
        self.quais = DialogoImpressao._combo([tr("Página atual"), tr("Todas"), tr("Intervalo")][atual is None:])
        self.intervalo = QLineEdit()
        self.intervalo.setPlaceholderText(tr("Ex.: 1-3, 5, 8-12"))
        self.intervalo.setEnabled(False)
        self.quais.currentIndexChanged.connect(lambda i: self.intervalo.setEnabled(i == self.quais.count() - 1))
        self.formato = DialogoImpressao._combo([tr("PNG (sem perda)"), tr("JPG (arquivo menor)")])
        self.dpi = DialogoImpressao._combo([tr("96 dpi (tela)"), "150 dpi", tr("300 dpi (impressão)"), tr("600 dpi (publicação)")])
        self.dpi.setCurrentIndex(2)
        self.marcas = QCheckBox(tr("Incluir marca-texto, riscos e comentários"))
        self.marcas.setChecked(True)
        for t, w in ((tr("Páginas"), self.quais), ("", self.intervalo), (tr("Formato"), self.formato), (tr("Resolução"), self.dpi), ("", self.marcas)):
            f.addRow(t, w)
        self.aviso = QLabel()
        self.aviso.setObjectName("aviso")
        v.addWidget(self.aviso)
        h = QHBoxLayout()
        h.addStretch()
        c, o = QPushButton(tr("Cancelar")), QPushButton(tr("Escolher pasta e exportar"))
        o.setObjectName("principal")
        o.setDefault(True)
        c.clicked.connect(self.reject)
        o.clicked.connect(self._exportar)
        h.addWidget(c)
        h.addWidget(o)
        v.addLayout(h)
        _foco_no_principal(o)
        self.feitos: list[Path] = []

    def _exportar(self):
        n = len(self.aba.estado.pags)
        try:
            i = self.quais.currentIndex() + (self.atual is None)
            pags = [self.atual] if i == 0 else list(range(n)) if i == 1 else ler_intervalo(self.intervalo.text(), n)
        except ValueError:
            self.aviso.setText(tr("Intervalo inválido. O documento tem {0} páginas.", n))
            return
        ini = str(self.aba.caminho.parent) if self.aba.caminho else str(Path.home())
        pasta = QFileDialog.getExistingDirectory(self, tr("Pasta para as imagens"), ini)
        if not pasta:
            return
        try:
            self.feitos = exportar_imagens(self.aba, pags, Path(pasta), ("png", "jpg")[self.formato.currentIndex()],
                                           (96, 150, 300, 600)[self.dpi.currentIndex()], self.marcas.isChecked(), self)
        except OSError as e:
            self.aviso.setText(str(e))
            return
        self.accept()


def exportar_imagens(aba, pags, pasta: Path, ext, dpi, marcas=True, pai=None) -> list[Path]:
    feitos, casas = [], len(str(len(aba.estado.pags)))
    prog = QProgressDialog(tr("Exportando páginas…"), tr("Cancelar"), 0, len(pags), pai) if pai else None
    if prog:
        prog.setWindowModality(Qt.WindowModal)
    for n, i in enumerate(pags):
        if prog:
            prog.setValue(n)
            if prog.wasCanceled():
                break
        img = compor(aba.acervo, aba.estado, i, dpi / 72, aba.imagens, "tela", marcas)
        img.setDotsPerMeterX(round(dpi / .0254))
        img.setDotsPerMeterY(round(dpi / .0254))
        base = f"{Path(aba.nome).stem} - {tr('página')} {i + 1:0{casas}d}"
        c, k = pasta / f"{base}.{ext}", 2
        while c.exists():
            c, k = pasta / f"{base} ({k}).{ext}", k + 1
        if not img.save(str(c), quality=93 if ext == "jpg" else -1):
            raise OSError(tr("Não foi possível gravar {0}. Confira o espaço e a permissão da pasta.", c.name))
        feitos.append(c)
    if prog:
        prog.setValue(len(pags))
    return feitos
