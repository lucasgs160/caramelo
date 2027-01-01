"""Retirar o fundo e escolher elemento, no editor de imagem."""
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient, QTransform
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from editor import recorte  # noqa: E402
from editor.imagem import EditorImagem, _alfa  # noqa: E402

app = QApplication.instance() or QApplication([])
com_modelos = pytest.mark.skipif(not all((recorte.PASTAS[0] / n).exists() for n in (recorte.FUNDO, recorte.OLHO, recorte.MAO)), reason="sem modelos")


def ate(cond, seg=40):
    t = time.time()
    while not cond():
        assert time.time() - t < seg, "demorou demais"
        app.processEvents()
        time.sleep(.01)


def papel():
    """Anel azul sobre papel com sombra."""
    y, x = np.mgrid[:400, :600]
    a = np.stack([240 - x / 20 - y / 25] * 3, -1)
    a[np.abs(np.hypot(x - 300, y - 200) - 100) < 5] = (20, 40, 160)
    a = np.ascontiguousarray(a.astype(np.uint8))
    return QImage(a.tobytes(), 600, 400, 1800, QImage.Format_RGB888).copy()


def cena():
    """Duas bolas sobre um fundo de várias cores."""
    img = QImage(900, 600, QImage.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.fillRect(0, 0, 900, 360, QColor("#8fc0e8"))
    p.fillRect(0, 360, 900, 240, QColor("#5d8f4a"))
    p.setPen(Qt.NoPen)
    for x, c in ((250, "#d8342b"), (640, "#f2c21c")):
        g = QRadialGradient(x - 40, 260, 170)
        g.setColorAt(0, QColor(c).lighter(150))
        g.setColorAt(1, QColor(c).darker(130))
        p.setBrush(g)
        p.drawEllipse(QPointF(x, 310), 120, 120)
    p.end()
    return img


def test_fundo_de_papel_some_e_o_traco_fica():
    d = EditorImagem(papel())
    d.tirar_fundo()
    assert not d.b_ok.isEnabled()
    ate(lambda: d.b_ok.isEnabled())
    a = _alfa(d.tela.mascara)
    assert a[5, 5] == 0 and a[200, 200] == 255 and a[200, 300] == 255  # fora, traço, miolo
    assert not d.b_dentro.isHidden()
    d.tirar_fundo(True)
    ate(lambda: d.b_ok.isEnabled())
    a = _alfa(d.tela.mascara)
    assert a[200, 300] == 0 and a[200, 200] == 255 and d.b_dentro.isHidden()
    d.tela.desfazer()  # as duas retiradas contam como uma só
    assert _alfa(d.tela.mascara).min() == 255 and not d.tela._antes
    d.tirar_fundo()
    ate(lambda: d.b_ok.isEnabled())
    d.accept()
    assert d.imagem.width() < 220 and d.tocada


def test_foto_nao_e_tratada_como_papel():
    assert recorte.fundo_liso(recorte.matriz(cena())) is None


def test_degrade_escuro_vai_para_o_modelo():
    y, x = np.mgrid[:400, :600]
    luz = np.clip(70 - np.hypot(x - 300, y - 200) / 3, 4, 70)
    a = np.stack([luz, luz * .8, luz * 1.4], -1).astype(np.uint8)
    cor = recorte.fundo_liso(a)
    assert cor is None or recorte._mascara_lisa(a, cor, False) is None


def test_janela_cabe_em_tela_baixa():
    d = EditorImagem(papel())
    d.show()
    d.resize(900, 600)
    ate(lambda: d.height() <= 600, 3)  # no Linux, quem muda o tamanho é o gerenciador de janelas
    assert d.b_ok.mapTo(d, d.b_ok.rect().bottomLeft()).y() < 600
    d.reject()


def test_sem_o_modelo_a_janela_avisa_e_continua_usavel(monkeypatch, tmp_path):
    monkeypatch.setattr(recorte, "PASTAS", (tmp_path,))
    pediu = []
    monkeypatch.setattr(EditorImagem, "_baixar", lambda s, nomes: pediu.append(nomes))
    recorte.soltar()
    d = EditorImagem(cena())
    d.tirar_fundo()
    ate(lambda: d.b_ok.isEnabled())
    assert "179 MB" in d.dica.text() and not d.tela._antes
    d.b_elem.click()
    ate(lambda: d._fim is None)
    assert "37 MB" in d.dica.text() and pediu == [[recorte.FUNDO], [recorte.OLHO, recorte.MAO]]
    d.reject()


@com_modelos
def test_retira_fundo_de_foto():
    d = EditorImagem(cena())
    d.tirar_fundo()
    ate(lambda: d.b_ok.isEnabled())
    a = _alfa(d.tela.mascara)
    assert a[310, 250] > 200 and a[310, 640] > 200 and a[40, 450] < 40 and a[560, 450] < 40
    d.reject()


@com_modelos
def test_escolher_elemento_por_clique():
    d = EditorImagem(cena())
    t = d.tela
    d.b_elem.click()
    t.clicou.emit(QPointF(250, 310), True)  # clique dado antes de a leitura terminar
    ate(lambda: t.marca is not None)
    assert t.marca[310, 250] == 255 and t.marca[310, 640] == 0 and t.marca[40, 450] == 0
    assert d.manter.isEnabled()
    t.clicou.emit(QPointF(640, 310), True)
    assert len(t.elementos) == 2 and t.marca[310, 640] == 255
    t.clicou.emit(QPointF(640, 310), False)  # botão direito desmarca
    assert t.marca[310, 640] == 0 and t.marca[310, 250] == 255
    d.accept()  # marcado e não aplicado: é o recorte desejado
    assert 220 < d.imagem.width() < 270 and 220 < d.imagem.height() < 270
    assert not recorte._sessoes  # memória devolvida ao fechar


@com_modelos
def test_remover_elemento_e_fechar_durante_a_leitura():
    d = EditorImagem(cena())
    d.b_elem.click()
    ate(lambda: d._lido is not None)
    d.tela.clicou.emit(QPointF(250, 310), True)
    d.remover.click()
    a = _alfa(d.tela.mascara)
    assert a[310, 250] == 0 and a[310, 640] == 255 and d.tela.marca is None
    d.tela.transformar(QTransform().rotate(90))
    d._modo("elemento")  # imagem girada: precisa ler de novo
    assert d._fim is not None
    d.reject()
    for _ in range(300):
        app.processEvents()
        time.sleep(.01)
    assert d._lido is None


@com_modelos
def test_da_imagem_ao_pdf_salvo(app, tmp_path, pdf, monkeypatch):
    """O fundo retirado não vai para o arquivo, nem escondido."""
    import pymupdf
    from editor import janela as jan, tema
    from editor.sessao import Sessao
    tema.aplicar(False)
    w = jan.Janela(Sessao(tmp_path / "dados"))
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(1300, 900)
    w.show()
    w.abrir_arquivo(str(pdf))
    ate(lambda: w.vista.itens)

    def usar(d):
        d.tirar_fundo()
        ate(lambda: d.b_ok.isEnabled())
        d.accept()
        return d.result()
    monkeypatch.setattr(EditorImagem, "exec", usar)
    w._nova_imagem(cena(), None, "png")
    o = [o for p in w.aba.estado.pags for o in w.aba.estado.da_pagina(p.uid)]
    assert [x["t"] for x in o] == ["imagem"]
    w.salvar()
    ate(lambda: not w.aba.sujo)
    w.close()
    d = pymupdf.open(str(pdf))
    achou = 0
    for x in range(1, d.xref_length()):
        if d.xref_get_key(x, "Subtype")[1] == "/Image" and d.xref_get_key(x, "ColorSpace")[1] != "/DeviceGray":
            px = pymupdf.Pixmap(d, x)
            a = np.frombuffer(px.samples, np.uint8).reshape(px.h, px.w, px.n)[:, :, :3].astype(int)
            achou += 1
            for cor in ((0x8F, 0xC0, 0xE8), (0x5D, 0x8F, 0x4A)):
                assert (np.abs(a - cor).max(2) < 6).mean() < .02
    assert achou
    r = d[0].get_pixmap(dpi=72)
    a = np.frombuffer(r.samples, np.uint8).reshape(r.h, r.w, r.n).astype(int)
    assert ((a[:, :, 0] > 170) & (a[:, :, 1] < 90) & (a[:, :, 2] < 90)).sum() > 300  # a bola vermelha está lá
