"""Achar páginas vazias ou repetidas, sem tomar por vazia uma página que tem alguma coisa."""
import io
from dataclasses import replace

import numpy as np
import pymupdf
from PIL import Image, ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QMenu

from editor import janela_medidas, repetidas
from editor.modelo import MM
from editor.sessao import Aba
from test_tela import ate, j  # noqa: F401


def foto(*coisas, ruido=6, sombra=True, semente=1, q=85):
    """Uma folha escaneada: papel com granulado, sombra na borda e poeira."""
    r = np.random.default_rng(semente)
    a = np.clip(238 + r.normal(0, ruido, (1169, 827)), 0, 255).astype(np.uint8)
    if sombra:
        a[:, :14] = 40
        a[-9:, :] = 70
    for y, x in r.integers(80, 700, (25, 2)):
        a[y, x] = 60
    img = Image.fromarray(a)
    for xy, t, cor in coisas:
        ImageDraw.Draw(img).text(xy, t, fill=cor, font_size=16)
    b = io.BytesIO()
    img.save(b, "JPEG", quality=q)
    return b.getvalue()


def escaneada(d, b):
    d.new_page(width=595, height=842).insert_image((0, 0, 595, 842), stream=b)


def abrir(tmp_path, *paginas):
    d = pymupdf.open()
    for fn in paginas:
        fn(d)
    d.save(tmp_path / "a.pdf")
    d.close()
    return Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None)


def achar(a):
    b = repetidas.Busca(a)
    return [b.ver(i) for i in range(len(a.estado.pags))]


def texto(t, y=100, **k):
    return lambda d: d.new_page().insert_text((60, y), t, **k)


def vazia(d):
    d.new_page()


def test_paginas_comuns(app, tmp_path):
    def fundo(d): d.new_page().draw_rect((0, 0, 595, 842), fill=(1, 1, .9), color=None)
    def linha_clara(d): d.new_page().draw_line((50, 400), (500, 400), color=(.93, .93, .93), width=.3)
    def branco_no_branco(d): d.new_page().insert_text((60, 100), "escondido", color=(1, 1, 1))
    def comentario(d): d.new_page().add_text_annot((100, 100), "olhar isto")
    def campo(d):
        w = pymupdf.Widget(); w.field_name, w.field_type, w.rect = "nome", pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.Rect(50, 50, 200, 70); d.new_page().add_widget(w)
    def maior(d): d.new_page(width=842, height=1191).insert_text((60, 100), "um")
    a = abrir(tmp_path, vazia, texto("um"), texto("um"), fundo, linha_clara, branco_no_branco, comentario, campo, maior, texto("dois"), texto("um"), vazia, texto("a 1 b"), texto("a 7 b"))
    assert achar(a) == ["vazia", None, 1, "vazia", None, None, None, None, None, None, 1, "vazia", None, None]


def test_paginas_escaneadas(app, tmp_path):
    verso = [((100, 300 + 40 * k), "o outro lado da folha", 205) for k in range(6)]  # letra que transparece do verso
    um, outro = foto(((200, 400), "Total: 1.250,00", 30)), foto(((200, 400), "Total: 7.250,00", 30))
    a = abrir(tmp_path, *(lambda d, b=b: escaneada(d, b) for b in (foto(), foto(*verso, semente=2), foto(((400, 1080), "12", 40)), um, outro, foto(((200, 400), "Total: 1.250,00", 30), q=80), um, foto(sombra=False, ruido=2))))
    r = achar(a)
    assert r[:2] == ["vazia"] * 2 and r[7] == "vazia"
    assert r[2:5] == [None] * 3 and r[6] == 3  # só o número da página já é conteúdo; um algarismo diferente não é a mesma página


def test_o_que_foi_posto_no_app_conta(app, tmp_path):
    a = abrir(tmp_path, vazia, vazia, texto("x"), texto("x"), texto("x"), vazia)
    P = a.estado.pags; e = replace(a.estado, falas={P[5].uid: "falar do método"}, fixos={"num": {"formato": "{n}"}})
    a.aplicar(e); nota = {"id": "n", "t": "nota", "x": 50, "y": 50, "w": 20, "h": 20, "cor": "#ffcc00", "nota": "rever", "rot": 0}
    a.somar_objs(P[1].uid, [nota]); a.somar_objs(P[3].uid, [nota])
    assert achar(a) == ["vazia", None, None, None, 2, None]


def test_janela_so_exclui_o_que_esta_marcado(j, tmp_path, monkeypatch):
    a = abrir(tmp_path, texto("um"), vazia, texto("um"), texto("dois"), vazia); j.abrir_arquivo(str(tmp_path / "a.pdf")); assert len(j.aba.estado.pags) == 5
    def exec_(d):
        d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); assert ate(lambda: not d._relogio.isActive(), 20)
        assert d.marcadas() == [1, 2, 4] and d.b_ir.isEnabled() and not d.grande.pixmap().isNull()
        assert "2 páginas vazias, 1 repetida." == d.recado.text() and "3" in d.b_ir.text()
        d._marcar(""); assert not d.b_ir.isEnabled(); d._marcar("vazia"); d.lista.itemClicked.emit(d.lista.item(2)); assert d.marcadas() == [1]
        return QDialog.Accepted
    monkeypatch.setattr(repetidas.DialogoRepetidas, "exec", exec_); antes = j.aba.estado.pags
    m = QMenu(); j._menu_paginas(m); next(x for x in m.actions() if "repetidas" in x.text()).trigger()
    assert j.aba.estado.pags == antes[:1] + antes[2:]; j.aba.desfazer(); assert j.aba.estado.pags == antes


def test_nao_deixa_o_pdf_sem_paginas(app, tmp_path):
    a = abrir(tmp_path, vazia, vazia); d = repetidas.DialogoRepetidas(a); d.setAttribute(Qt.WA_DontShowOnScreen); d.show()
    assert ate(lambda: not d._relogio.isActive(), 20) and d.marcadas() == [0, 1] and not d.b_ir.isEnabled() and "ao menos uma" in d.recado.text()
    d.lista.item(0).setCheckState(Qt.Unchecked); assert d.b_ir.isEnabled(); d.reject()


# ---------------------------------------------------------------- janelas de cortar e de tamanho
def dialogo(a, D, atual=0, marcadas=()):
    d = D(a, atual, marcadas); marcadas or d.quais.setCurrentIndex(0); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); return d


def test_ajustar_corta_ate_o_conteudo_de_todas(app, tmp_path):
    def caixa(*r): return lambda d: d.new_page(width=600, height=800).draw_rect(r, fill=(0, 0, 0), color=None)
    a = abrir(tmp_path, caixa(100, 200, 300, 500), caixa(80, 300, 400, 600), lambda d: d.new_page(width=600, height=800)); d = dialogo(a, janela_medidas.DialogoCortar)
    assert not d.b_ok.isEnabled(); d.ajustar(); m = d.margens(); assert all(abs(x - y) < 1.5 for x, y in zip(m, (80 - 3 * MM, 200 - 3 * MM, 200 - 3 * MM, 200 - 3 * MM)))
    d._aplicar(); a.aplicar(d.novo); assert d.quantas == 3 and len({p.tam for p in a.estado.pags}) == 1 and a.acervo.desenhar(a.estado.pags[0], 1).width() == round(a.estado.pags[0].w)
    d = dialogo(a, janela_medidas.DialogoCortar, 1, [1]); assert d.b_mostrar.isVisibleTo(d); d.quais.setCurrentIndex(1); d._inteiras(); a.aplicar(d.novo); assert d.quantas == -1 and [p.w > 599 for p in a.estado.pags] == [False, True, False]


def test_corte_grande_demais_e_paginas_giradas(app, tmp_path):
    a = abrir(tmp_path, lambda d: d.new_page(width=600, height=800), lambda d: d.new_page(width=600, height=800).set_rotation(90)); d = dialogo(a, janela_medidas.DialogoCortar)
    d._por(0, 500, 0, 290); assert not d.b_ok.isEnabled() and "sobraria" in d.aviso.text(); d._por(50, 100, 30, 20); assert d.b_ok.isEnabled(); d._aplicar(); a.aplicar(d.novo)
    assert [tuple(map(round, p.tam)) for p in a.estado.pags] == [(520, 680), (720, 480)]
    d = dialogo(a, janela_medidas.DialogoTamanho); d._aplicar(); a.aplicar(d.novo); assert [tuple(map(round, p.tam)) for p in a.estado.pags] == [(595, 842), (842, 595)]
    d = dialogo(a, janela_medidas.DialogoTamanho); assert not d.b_ok.isEnabled()  # já são A4
    d.orient.setCurrentIndex(1); d.manter.setChecked(True); assert d.b_ok.isEnabled() and "1 página" in d.aviso.text(); d._aplicar(); assert d.quantas == 1


def test_menu_corta_em_um_passo_so(j, tmp_path, monkeypatch):
    abrir(tmp_path, texto("um"), texto("dois")); j.abrir_arquivo(str(tmp_path / "a.pdf")); antes = j.aba.estado
    def exec_(d): d.quais.setCurrentIndex(0); d._por(20, 20, 20, 20); d._aplicar(); return QDialog.Accepted
    monkeypatch.setattr(janela_medidas.DialogoCortar, "exec", exec_); m = QMenu(); j._menu_paginas(m); next(x for x in m.actions() if x.text().startswith("Cortar")).trigger()
    assert {round(p.w) for p in j.aba.estado.pags} == {555} and "2 páginas" in j.recado.text() if hasattr(j, "recado") else True
    j.aba.desfazer(); assert j.aba.estado == antes


def test_padrao_e_a_pagina_do_menu(app, tmp_path):
    a = abrir(tmp_path, texto("um"), texto("dois"), texto("três")); d = janela_medidas.DialogoCortar(a, 1, [1]); assert [p.uid for p in d.paginas()] == [a.estado.pags[1].uid]
    d._por(30, 30, 30, 30); assert "Página 2: de" in d.resumo.text(); d._aplicar(); a.aplicar(d.novo); assert [p.w < 590 for p in a.estado.pags] == [False, True, False]
    d = janela_medidas.DialogoCortar(a, 0, [0]); assert not d.b_mostrar.isVisibleTo(d); d.quais.setCurrentIndex(0); assert d.b_mostrar.isVisibleTo(d); d._inteiras(); assert d.quantas == -1  # a cortada é outra


def test_tamanho_livre_e_tamanho_igual(app, tmp_path):
    a = abrir(tmp_path, lambda d: d.new_page(width=600, height=800)); d = dialogo(a, janela_medidas.DialogoTamanho); d.folha.setCurrentIndex(6)
    assert not d.b_ok.isEnabled() and "já tem esse tamanho" in d.resumo.text() and not d.orient.isVisibleTo(d)
    d.w.setValue(300); d.h.setValue(200); assert d.b_ok.isEnabled(); d._aplicar(); a.aplicar(d.novo); assert [round(v / MM) for v in a.estado.pags[0].tam] == [300, 200]


def test_sem_nada_para_conferir(app, tmp_path):
    a = abrir(tmp_path, texto("um"), texto("dois")); d = repetidas.DialogoRepetidas(a); d.setAttribute(Qt.WA_DontShowOnScreen); d.show()
    while d._relogio.isActive(): app.processEvents()
    assert d.recado.isVisibleTo(d) and "Nenhuma" in d.recado.text() and d.b_nao.text() == "Fechar" and not d.b_ir.isVisibleTo(d) and not d.lista.isVisibleTo(d) and d.height() < 200
