"""Imprimir em pôster: as folhas coladas têm de refazer a página inteira."""
import numpy as np
import pymupdf
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPageSize, QPainter
from PySide6.QtPrintSupport import QPrinter

from editor.impressao import DialogoImpressao, Paginas, imprimir, montar_poster, pintar_folha
from editor.pdfio import compor
from editor.sessao import Aba
from test_medidas import mat, rico
from test_tela import j  # noqa: F401

UTIL = QRectF(12, 12, 571, 818)


@pytest.fixture
def aba(app, tmp_path): rico(tmp_path / "a.pdf"); return Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None)


@pytest.mark.parametrize("colunas, cola, orient", [(2, 28.35, "retrato"), (2, 28.35, "paisagem"), (3, 0, "auto"), (1, 14, "auto"), (4, 42, "retrato")])
def test_as_folhas_coladas_refazem_a_pagina(aba, colunas, cola, orient):
    e = aba.estado; tams = [p.tam for p in e.pags]; fs = montar_poster([0], tams, colunas, cola, orient, (595, 842), UTIL); k, *_, c, l, s = fs[0]["poster"]; assert len(fs) == c * l and c == colunas
    uw, uh = (UTIL.height(), UTIL.width()) if fs[0]["deitada"] else (UTIL.width(), UTIL.height()); w, h = tams[0]
    assert abs(w * k - (c * uw - (c - 1) * s)) < .01 and (l - 1) * (uh - s) + s < h * k <= l * uh - (l - 1) * s + .01  # nenhuma folha a mais nem a menos
    W, H = round(w * k), round(h * k); t = QImage(W, H, QImage.Format_RGB32); t.fill(0xffff00ff); q = QPainter(t); fonte = Paginas(aba); margem = max(12, s / 2 + 1)
    for f in fs:
        im = QImage(595, 842, QImage.Format_RGB32); im.fill(0xffffffff); p = QPainter(im); pintar_folha(p, f, (595, 842), UTIL, 1, fonte); p.end()
        if f["deitada"]: r = QImage(842, 595, QImage.Format_RGB32); p = QPainter(r); p.rotate(-90); p.translate(-595, 0); p.drawImage(0, 0, im); p.end(); im = r; o = (12, 12)
        else: o = (12, 12)
        _, x, y, col, lin, *_ = f["poster"]; a = s / 2 if col else 0; b = s / 2 if lin else 0  # corta no meio da faixa de cola
        q.drawImage(QRectF(x + a, y + b, uw - a, uh - b), im, QRectF(o[0] + a, o[1] + b, uw - a, uh - b))
    q.end(); certo = mat(compor(aba.acervo, e, 0, k, aba.imagens)).astype(int); veio = mat(t).astype(int); n, m = min(len(certo), H), min(certo.shape[1], W); dif = abs(certo[:n, :m] - veio[:n, :m]).max(2) > 90
    assert dif.mean() < .012, dif.mean()


def test_pedaco_igual_a_pagina_inteira(aba):
    f = Paginas(aba)
    for i in (0, 1):
        inteira = mat(f(i, 2)); r, img = f.parte(i, 2, QRectF(100.3, 90.7, 200, 300)); x, y = round(r.x() * 2), round(r.y() * 2); p = mat(img); assert (abs(p.astype(int) - inteira[y:y + p.shape[0], x:x + p.shape[1]].astype(int)).max(2) > 40).mean() < .002


def test_impressao_em_pdf(aba, tmp_path):
    pr = QPrinter(QPrinter.HighResolution); pr.setOutputFormat(QPrinter.PdfFormat); pr.setOutputFileName(str(tmp_path / "p.pdf")); pr.setPageSize(QPageSize(QPageSize.A4)); pr.setFullPage(True); pr.setResolution(100)
    fs = montar_poster([0, 1], [p.tam for p in aba.estado.pags], 2); assert imprimir(pr, fs, Paginas(aba), {"escala": "ajustar", "cinza": True}); d = pymupdf.open(tmp_path / "p.pdf"); assert len(d) == len(fs) >= 8


def test_janela(j):
    d = DialogoImpressao(j.aba, 0); d._atualizar(); assert d.colunas.isHidden(); d.layout_.setCurrentIndex(7); d.colunas.setValue(3); d._atualizar()
    assert not d.colunas.isHidden() and not d.lados.isEnabled() and not d.duplex.isEnabled() and "cm, em" in d.medida_poster.text() and len(d.folhas) >= 9 * len(j.aba.estado.pags); d._ir(1); d.previa.grab()
    d.layout_.setCurrentIndex(0); d._atualizar(); assert d.lados.isEnabled() and len(d.folhas) == len(j.aba.estado.pags); d.reject()
