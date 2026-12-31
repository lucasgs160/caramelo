"""Modo apresentação: a tela da plateia, a de quem apresenta, ponteiro, riscos e anotações."""
import json
from dataclasses import replace
from pathlib import Path

import pymupdf, pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox
from editor import anonimizar, apresentar, favoritos, janela_arquivos, pecas
from editor.pdfio import compor
from editor.sessao import Aba
from test_lados import janela, usar  # noqa: F401
from test_tela import ate, esperar

TAMANHOS = ((960, 540, 0), (600, 800, 0), (960, 540, 90), (400, 400, 0), (300, 1200, 0), (960, 540, 180))


def aula(c, tamanhos=TAMANHOS):
    d = pymupdf.open()
    for i, (w, h, r) in enumerate(tamanhos):
        p = d.new_page(width=w, height=h); p.insert_text((40, 60), f"Parte {i + 1} segredo", fontsize=24)
        p.draw_rect((2, 2, w - 2, h - 2), color=(0, 0, 1), width=4); p.set_rotation(r)
    d.save(str(c)); d.close(); return Path(c)


class Tela:
    """Um monitor de mentira: nada aparece no de verdade."""
    def __init__(self, w, h): self.t = w, h


@pytest.fixture
def ts(monkeypatch):
    """As telas ligadas. A primeira é a do app."""
    lista, onde = [Tela(1366, 768)], {}
    def abrir(w, tela, por_cima=False): onde[w] = tela; w.setAttribute(Qt.WA_DontShowOnScreen); w.resize(*tela.t); w.show()
    monkeypatch.setattr(apresentar, "telas", lambda: lista); monkeypatch.setattr(apresentar, "abrir_em", abrir); monkeypatch.setattr(apresentar, "manter_acesa", lambda s: acesa.append(s)); acesa = []
    lista_ = type("Telas", (), dict(lista=lista, onde=onde, acesa=acesa)); return lista_


@pytest.fixture
def w(app, tmp_path, ts):
    w = janela(tmp_path / "dados"); w.abrir_arquivo(str(aula(tmp_path / "aula.pdf"))); esperar(60); yield w
    if w.apresentacao: w.apresentacao.sair(False)
    if w.guias: w.close()


@pytest.fixture
def duas(ts): ts.lista.append(Tela(1920, 1080)); return ts


def comecar(w, i=0, **k): w.vista.ir_para(i); w.apresentar(**k); esperar(20); return w.apresentacao
def tecla(x, k, mod=Qt.NoModifier): QApplication.sendEvent(x, QKeyEvent(QEvent.KeyPress, k, mod))
def mouse(f, tipo, p, b=Qt.LeftButton, bs=None): QApplication.sendEvent(f, QMouseEvent(tipo, QPointF(p), f.mapToGlobal(QPointF(p)), b, b if bs is None else bs, Qt.NoModifier))
def clique(f, p=None): p = p or QPointF(f.width() / 2, f.height() / 2); mouse(f, QEvent.MouseButtonPress, p); mouse(f, QEvent.MouseButtonRelease, p, bs=Qt.NoButton)
def na_tela(f, x, y): r, (w, h) = f.lugar(f.pag), f.pag.tam; return QPointF(r.x() + x * r.width() / w, r.y() + y * r.height() / h)
def riscar(f, a, b): mouse(f, QEvent.MouseButtonPress, na_tela(f, *a)); mouse(f, QEvent.MouseMove, na_tela(f, *b), Qt.NoButton, Qt.LeftButton); mouse(f, QEvent.MouseButtonRelease, na_tela(f, *b), bs=Qt.NoButton)
def pronta(a, f): return ate(lambda: a.pixmap(f.pag, round(f.lugar(f.pag).width() * f.devicePixelRatioF()))[1])
def cor(f, x, y): p = na_tela(f, x, y); im = f.grab().toImage(); k = im.devicePixelRatio(); return im.pixelColor(round(p.x() * k), round(p.y() * k))
def perto(f, x, y): p = na_tela(f, x, y); im = f.grab().toImage(); return min((im.pixelColor(round(p.x()) + i, round(p.y()) + k) for i in range(-2, 3) for k in range(-2, 3)), key=lambda c: c.green())  # uma linha fina pode cair entre dois pixels
def parecida(a, b, folga=40): b = QColor(b); return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue())) <= folga
def responder(monkeypatch, qual):
    """Troca a pergunta da saída. `qual`: o texto do botão, ou None para Esc."""
    vistos = []
    def ex(m):
        vistos.append(m.text()); b = next(b for b in m.buttons() if b.text() == qual) if qual else m.escapeButton(); monkeypatch.setattr(QMessageBox, "clickedButton", lambda _: b)
    monkeypatch.setattr(QMessageBox, "exec", ex); return vistos


# ================================================================ entrar, passar as páginas e sair
def test_atalho_menu_e_lista(w):
    s = next(s for s in w.findChildren(apresentar.QObject) if type(s).__name__ == "QShortcut" and s.key().toString() == "Shift+F5"); s.activated.emit(); assert w.apresentacao and w.apresentacao.plateia.isVisible()
    a = w.apresentacao; w.apresentar(); assert w.apresentacao is a and not w.isEnabled(); a.sair(); assert w.apresentacao is None and w.isEnabled()
    assert any("Shift+F5" in x for g in pecas.ATALHOS for x in g[1])


def test_sem_pdf_nao_abre(app, tmp_path, ts):
    w = janela(tmp_path / "d"); w.apresentar(); assert w.apresentacao is None and w.isEnabled() and not ts.onde; w.close()


@pytest.mark.parametrize("k,mod,de,para", [(Qt.Key_Right, 0, 1, 2), (Qt.Key_Down, 0, 1, 2), (Qt.Key_Space, 0, 1, 2), (Qt.Key_PageDown, 0, 1, 2), (Qt.Key_Return, 0, 1, 2), (Qt.Key_Left, 0, 1, 0), (Qt.Key_Up, 0, 1, 0),
    (Qt.Key_PageUp, 0, 1, 0), (Qt.Key_Space, 1, 1, 0), (Qt.Key_Home, 0, 4, 0), (Qt.Key_End, 0, 1, 5), (Qt.Key_Right, 0, 5, 5), (Qt.Key_PageDown, 0, 5, 5), (Qt.Key_Left, 0, 0, 0)])
def test_teclas_nas_duas_telas(w, duas, k, mod, de, para):
    a = comecar(w, de)
    for t in (a.plateia, a.apresentador): a.ir(de); tecla(t, k, Qt.ShiftModifier if mod else Qt.NoModifier); assert a.i == para and w.apresentacao is a  # na última página, avançar não sai


def test_clique_avanca_e_dois_rapidos_sao_duas_paginas(w):
    a = comecar(w); f = a.plateia.folha; clique(f); assert a.i == 1; mouse(f, QEvent.MouseButtonDblClick, QPoint(300, 300)); assert a.i == 2; mouse(f, QEvent.MouseButtonPress, QPoint(300, 300), Qt.RightButton); assert a.i == 2


def test_esc_volta_na_pagina_em_que_parou_e_a_janela_como_estava(w, ts):
    z, geo, painel = w.vista.zoom, w.geometry(), w.guia.painel.isVisible(); a = comecar(w, 1); a.ir(4); tecla(a.plateia, Qt.Key_Escape); esperar(60)
    assert w.apresentacao is None and w.vista.atual == 4 and w.pg.value() == 5 and (w.vista.zoom, w.geometry(), w.guia.painel.isVisible()) == (z, geo, painel) and w.isEnabled() and ts.acesa == [True, False] and not w.aba.sujo and not w.aba.hist.pode_desfazer


@pytest.mark.parametrize("i", range(len(TAMANHOS)))
@pytest.mark.parametrize("t", [(1920, 1080), (853, 480), (1080, 1920)])
def test_pagina_inteira_cabe(w, ts, i, t):
    ts.lista[0].t = t; a = comecar(w, i); f = a.plateia.folha; r, (pw, ph) = f.lugar(f.pag), f.pag.tam
    assert f.size().toTuple() == t; assert -1 <= r.left() and r.right() <= t[0] + 1 and -1 <= r.top() and r.bottom() <= t[1] + 1 and abs(r.width() / r.height() - pw / ph) < .02
    assert abs(r.width() - t[0]) < 2 or abs(r.height() - t[1]) < 2  # encosta em dois lados: é a maior possível
    assert pronta(a, f); assert all(perto(f, *p).green() < 130 for p in ((2, ph / 2), (pw - 2, ph / 2), (pw / 2, 2), (pw / 2, ph - 2)))  # a borda da página aparece nos quatro lados


def test_sair_antes_de_a_pagina_chegar(w):
    for _ in range(4): a = comecar(w); a.ir(3); a.ir(5); a.sair(); assert not a.oficina.isRunning()
    esperar(100); assert w.vista.atual == 5


def test_volta_para_a_aba_apresentada_no_par(w, tmp_path):
    w.abrir_arquivo(str(aula(tmp_path / "outra.pdf"))); w._abrir_lado_a_lado(w.guias[0]); esperar(80); g, o = w.guia, next(x for x in w.guias if x is not w.guia); a = comecar(w); a.ir(3); a.sair(); assert w.guia is g and g.vista.atual == 3 and o.vista.atual == 0


# ================================================================ duas telas
def test_uma_tela_so_mostra_a_da_plateia(w): a = comecar(w); assert a.plateia.isVisible() and not a.apresentador.isVisible()


def test_duas_telas_e_trocar(w, duas):
    a = comecar(w); app_, outra = duas.lista; assert duas.onde == {a.plateia: outra, a.apresentador: app_} and a.plateia.isVisible() and a.apresentador.isVisible(); a.ir(2); a.apresentador.b_trocar.click()
    assert duas.onde == {a.plateia: app_, a.apresentador: outra} and a.i == 2; tecla(a.plateia, Qt.Key_T); assert duas.onde[a.plateia] is outra


def test_ensaio_com_uma_tela(w, ts):
    a = comecar(w, preparar=True); assert a.apresentador.isVisible() and not a.plateia.isVisible(); a.trocar_telas(); assert a.plateia.isVisible() and not a.apresentador.isVisible(); a.trocar_telas(); assert a.apresentador.isVisible()


def test_ensaio_nunca_poe_as_anotacoes_diante_da_plateia(w, ts):
    a = comecar(w, preparar=True); ts.lista.append(Tela(1920, 1080)); a._telas_mudaram(None); esperar(20); assert ts.onde[a.apresentador] is ts.lista[0] and ts.onde[a.plateia] is ts.lista[1]; a.sair()
    a = comecar(w, preparar=True); assert ts.onde[a.apresentador] is ts.lista[0] and ts.onde[a.plateia] is ts.lista[1]


def test_desligar_uma_tela_no_meio(w, duas):
    a = comecar(w, 1); a.usar("caneta"); riscar(a.apresentador.folha, (50, 50), (200, 90)); a.apresentador.campo.setPlainText("não perder"); saiu = duas.lista.pop(); a._telas_mudaram(None); esperar(20)
    assert a.plateia.isVisible() and not a.apresentador.isVisible() and a.i == 1 and len(a.riscos[a.uid]) == 1 and a.falas[a.uid] == "não perder"; duas.lista.append(saiu); a._telas_mudaram(None); esperar(20); assert a.apresentador.isVisible() and a.plateia.isVisible()


def test_tela_some_e_a_pessoa_sai_em_seguida(w, duas): a = comecar(w); duas.lista.pop(); a._telas_mudaram(None); a.sair(); esperar(50); assert w.apresentacao is None and w.isEnabled()


# ================================================================ o que a plateia vê
def test_comentarios_ficam_so_com_quem_apresenta(app, tmp_path, duas):
    c = aula(tmp_path / "x.pdf", ((600, 400, 0), (600, 400, 0))); d = pymupdf.open(c); p = d[0]; p.add_text_annot((300, 200), "Só para mim"); h = p.add_highlight_annot(p.search_for("segredo")[:1]); h.set_info(content="Citar o estudo"); h.update(); d.saveIncr(); d.close()
    w = janela(tmp_path / "d"); w.abrir_arquivo(str(c)); esperar(60); w.aba.somar_objs(w.aba.estado.pags[0].uid, [{"id": "n1", "t": "nota", "x": 400.0, "y": 100.0, "w": 20.0, "h": 20.0, "rot": 0, "opac": 1, "texto": "Nota do app", "cor": "#ffd400"}])
    a = comecar(w); l = a.apresentador.lista; assert ate(lambda: l.count() == 3); t = [l.item(i).text() for i in range(3)]; assert "Só para mim" in t and "Nota do app" in t and "“segredo”\nCitar o estudo" in t
    for f in (a.plateia.folha, a.apresentador.folha):
        assert pronta(a, f) and all(parecida(cor(f, x + 8, y + 8), "white", 4) for x, y in ((300, 200), (400, 100))); r = pymupdf.open(c)[0].search_for("segredo")[0]; assert not parecida(cor(f, r.x0 + 1, r.y0 + 6), "white", 20)  # o marca-texto continua
    a.ir(1); assert not l.isVisible() and l.count() == 0; a.sair(); w.close()


def test_imprimir_sem_marcacoes_funciona_em_pagina_com_anotacao(app, tmp_path):
    """Defeito antigo: a página era recarregada e o desenho continuava com a de antes."""
    d = pymupdf.open(); p = d.new_page(width=300, height=300); p.insert_text((40, 60), "palavra", fontsize=20); p.add_text_annot((100, 100), "x"); p.add_highlight_annot(p.search_for("palavra")); d.save(tmp_path / "a.pdf")
    a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf"); e, r = a.estado, pymupdf.open(tmp_path / "a.pdf")[0].search_for("palavra")[0]; ponto = lambda im: im.pixelColor(round(r.x0 + 1), round(r.y0 + 3)).name()
    com, sem = compor(a.acervo, e, 0, 1, a.imagens), compor(a.acervo, e, 0, 1, a.imagens, marcas=False); assert ponto(com) != "#ffffff" and ponto(sem) == "#ffffff" and sem.pixelColor(108, 108).name() == "#ffffff" and ponto(compor(a.acervo, e, 0, 1, a.imagens)) == ponto(com); a.fechar(True)


@pytest.mark.parametrize("i", [0, 2])
def test_tarja_ainda_nao_salva_cobre_em_todo_lugar(w, duas, i):
    pag = w.aba.estado.pags[i]; w.aba.somar_objs(pag.uid, [{"id": "t1", "t": "anon", "rot": 0, "x": 30.0, "y": 30.0, "w": 260.0, "h": 50.0}]); assert anonimizar.ha(w.aba.estado); a = comecar(w, i)
    from editor import pintura
    x, y = pintura.exibicao(pag.w, pag.h, pag.rot).map(QPointF(150, 52)).toTuple()
    for f in (a.plateia.folha, a.apresentador.folha): assert pronta(a, f) and parecida(cor(f, x, y), "black", 6)
    a.andar(-1 if i else 1); a.ir(max(0, i - 1)); f = a.apresentador.proxima
    if i: assert pronta(a, f) and parecida(cor(f, x, y), "black", 6)


# ================================================================ ponteiro e riscos
@pytest.mark.parametrize("i", [0, 1, 2, 5])
def test_ponteiro_no_mesmo_ponto_das_duas_telas(w, duas, i):
    a = comecar(w, i); f, o = a.apresentador.folha, a.plateia.folha; assert pronta(a, f) and pronta(a, o); a.apresentador.fer.modos["ponteiro"].click(); x, y = (n * .6 for n in f.pag.tam); mouse(f, QEvent.MouseMove, na_tela(f, x, y), Qt.NoButton)
    assert all(parecida(cor(k, x, y), apresentar.PONTEIRO, 8) for k in (f, o)); QApplication.sendEvent(f, QEvent(QEvent.Leave)); assert a.ponteiro is None and all(parecida(cor(k, x, y), "white", 4) for k in (f, o))
    a.sair(); assert not any(w.aba.estado.objs.values()) and not w.aba.sujo


@pytest.mark.parametrize("i", [0, 1, 2, 5])
def test_risco_no_mesmo_ponto_na_plateia_e_no_pdf(w, duas, i, tmp_path, monkeypatch):
    a = comecar(w, i); f, o = a.apresentador.folha, a.plateia.folha; assert pronta(a, f) and pronta(a, o); a.apresentador.fer.modos["caneta"].click(); (pw, ph), uid = f.pag.tam, a.uid; p, q = (pw * .3, ph * .5), (pw * .7, ph * .5)
    mouse(f, QEvent.MouseButtonPress, na_tela(f, *p)); mouse(f, QEvent.MouseMove, na_tela(f, *q), Qt.NoButton, Qt.LeftButton); assert parecida(perto(o, pw * .5, ph * .5), apresentar.CORES["caneta"][0], 60)  # antes de soltar, já aparece na outra tela
    mouse(f, QEvent.MouseButtonRelease, na_tela(f, *q), bs=Qt.NoButton); assert a.i == i and all(parecida(perto(k, pw * .5, ph * .5), apresentar.CORES["caneta"][0], 90) for k in (f, o))
    vistos = responder(monkeypatch, "Guardar"); a.sair(); assert len(vistos) == 1; ob = w.aba.estado.da_pagina(uid); assert len(ob) == 1 and ob[0]["t"] == "tinta"
    w.aba.salvar(tmp_path / "s.pdf"); pm = pymupdf.open(tmp_path / "s.pdf")[i].get_pixmap(); assert parecida(QColor(*pm.pixel(round(pw * .5), round(ph * .5))), apresentar.CORES["caneta"][0], 60); w.desfazer(); assert not w.aba.estado.da_pagina(uid)


@pytest.mark.parametrize("resposta,ficam", [("Guardar", 2), ("Descartar", 0), (None, 2)])
def test_guardar_descartar_e_fechar_a_pergunta(w, monkeypatch, resposta, ficam):
    a = comecar(w); f = a.plateia.folha; a.usar("caneta"); riscar(f, (100, 100), (300, 150)); a.ir(1); riscar(f, (100, 100), (300, 150)); uids = list(a.riscos); vistos = responder(monkeypatch, resposta); a.sair()
    e = w.aba.estado; assert vistos == ["Guardar no PDF os riscos feitos na apresentação?"] and sum(len(e.da_pagina(u)) for u in uids) == ficam and w.aba.sujo == bool(ficam)
    if ficam: w.desfazer(); assert not any(w.aba.estado.da_pagina(u) for u in uids) and not w.aba.hist.pode_desfazer  # um passo só


def test_sem_riscos_nao_pergunta(w, monkeypatch):
    vistos = responder(monkeypatch, "Guardar"); a = comecar(w); f = a.plateia.folha; a.sair(); a = comecar(w); f = a.plateia.folha; a.usar("caneta"); riscar(f, (100, 100), (300, 150)); tecla(a.plateia, Qt.Key_Z, Qt.ControlModifier); a.sair(); assert not vistos and not w.aba.sujo


def test_desfazer_limpar_e_cores(w, duas):
    a = comecar(w); p, f = a.apresentador, a.apresentador.folha; assert not p.fer.b_desf.isEnabled() and not any(b.isVisible() for _, _, b in p.fer.cores); tecla(p, Qt.Key_C); assert p.fer.modos["caneta"].isChecked() and [c for f_, c, b in p.fer.cores if b.isVisible()] == list(apresentar.CORES["caneta"])
    riscar(f, (100, 100), (300, 150)); p.fer.cores[1][2].click(); riscar(f, (100, 200), (300, 250)); assert [r["cor"] for r in a.riscos[a.uid]] == list(apresentar.CORES["caneta"][:2]); u = a.uid; a.ir(1); assert not p.fer.b_desf.isEnabled(); a.desfazer_risco(); assert len(a.riscos[u]) == 2  # só o que está à vista
    a.ir(0); p.fer.b_desf.click(); assert len(a.riscos[u]) == 1; p.fer.b_limpar.click(); assert not a.riscos.get(u) and not p.fer.b_limpar.isEnabled(); tecla(p, Qt.Key_C); assert a.ferramenta == ""; clique(f); assert a.i == 1


def test_mudar_de_pagina_no_meio_do_risco(w):
    a = comecar(w); f = a.plateia.folha; a.usar("caneta"); u = a.uid; mouse(f, QEvent.MouseButtonPress, na_tela(f, 100, 100)); mouse(f, QEvent.MouseMove, na_tela(f, 200, 100), Qt.NoButton, Qt.LeftButton); a.andar(1); mouse(f, QEvent.MouseMove, na_tela(f, 250, 100), Qt.NoButton, Qt.LeftButton)
    assert len(a.riscos[u]) == 1 and a.traco is None and a.uid not in a.riscos


def test_cursor_some_parado_e_volta(w):
    a = comecar(w); f = a.plateia.folha; a.plateia._parado.timeout.emit(); assert f.cursor().shape() == Qt.BlankCursor; mouse(f, QEvent.MouseMove, QPointF(50, 50), Qt.NoButton); assert f.cursor().shape() == Qt.ArrowCursor; a.usar("caneta"); a.plateia._parado.timeout.emit(); assert f.cursor().shape() == Qt.BitmapCursor


# ================================================================ a tela de quem apresenta
def test_proxima_pagina_numero_e_fim(w, duas):
    a = comecar(w, 4); p = a.apresentador; assert p.numero.text() == "Página 5 de 6" and p.proxima.pag is a.pags[5]; clique(p.proxima); assert a.i == 5 and p.proxima.pag is None and p.proxima.accessibleName() == "Fim da apresentação" and not p.b_depois.isEnabled(); p.proxima.grab(); clique(p.proxima); assert a.i == 5; p.b_antes.click(); assert a.i == 4


def test_tira_pula_de_pagina(w, duas):
    a = comecar(w); t = a.apresentador.tira; esperar(30); assert ate(lambda: a.miniatura(a.pags[0]) is not None) and t.a_vista()[0] == 0; t.clicked.emit(t.model().index(3, 0)); assert a.i == 3 and t.a_vista()[0] == 3 and t.model().data(t.model().index(3, 0), Qt.ToolTipRole) == "Página 4"


def test_tempo(w, duas, monkeypatch):
    a = comecar(w); p = a.apresentador; agora = [0]; monkeypatch.setattr(a, "tempo", type("T", (), dict(elapsed=lambda s: agora[0], restart=lambda s: agora.__setitem__(0, 0)))()); agora[0] = 65_000; p._horas(); assert p.passou.text() == "1:05"
    p.b_pausa.click(); agora[0] = 500_000; p._horas(); assert p.passou.text() == "1:05" and p.b_pausa.accessibleName() == "Continuar o tempo"; p.b_pausa.click(); agora[0] = 3_600_000; p._horas(); assert p.passou.text() == "1:01:05"; a.zerar(); p._horas(); assert p.passou.text() == "0:00"


@pytest.mark.parametrize("t", [(853, 480), (1093, 614), (1366, 768), (1920, 1080)])
def test_cabe_na_tela(w, ts, t):
    ts.lista[0].t = t; a = comecar(w, preparar=True); a.usar("caneta"); a.apresentador.campo.setPlainText("fala"); a.comentarios[a.uid] = (a.aba.estado.da_pagina(a.uid), [("", "nota " * 40)]); a.chegou.emit(); esperar(40); p = a.apresentador; m = p.minimumSizeHint(); assert m.width() <= t[0] and m.height() <= t[1], (m, t)
    assert p.size().toTuple() == t and p.folha.width() > p.proxima.width()


def test_botoes_tem_nome(w, duas):
    from PySide6.QtWidgets import QToolButton
    a = comecar(w); assert all(b.accessibleName() and b.toolTip() for b in a.apresentador.findChildren(QToolButton))


# ================================================================ anotações
def test_anotar_guardar_e_reabrir(w, duas, tmp_path):
    a = comecar(w); p = a.apresentador; assert not p.aviso.isVisible(); p.campo.setFocus(); p.campo.setPlainText("  Começar pela pergunta.\nDepois, o gráfico ✓ "); assert p.aviso.isVisible(); a.ir(2); assert p.campo.toPlainText() == ""; p.campo.setPlainText("Três"); a.sair()
    e = w.aba.estado; assert [e.falas.get(x.uid) for x in e.pags[:3]] == ["Começar pela pergunta.\nDepois, o gráfico ✓", None, "Três"] and w.aba.sujo; w._mover_paginas([0], 6); w._excluir([1]); w.aba.salvar(tmp_path / "s.pdf")
    b = Aba.nova(tmp_path / "abas", tmp_path / "s.pdf"); assert [b.estado.falas.get(x.uid) for x in b.estado.pags] == [None] * 4 + ["Começar pela pergunta.\nDepois, o gráfico ✓"]; b.fechar(True); assert "pergunta" not in "".join(p.get_text() for p in pymupdf.open(tmp_path / "s.pdf"))


def test_escrever_nao_passa_a_pagina(w, duas):
    a = comecar(w); c = a.apresentador.campo; c.setFocus(); tecla(c, Qt.Key_Space); tecla(c, Qt.Key_Right); tecla(c, Qt.Key_Return); assert a.i == 0; tecla(c, Qt.Key_PageDown); assert a.i == 1; tecla(c, Qt.Key_Escape); assert w.apresentacao is a; tecla(a.apresentador, Qt.Key_Escape); assert w.apresentacao is None


def test_guardar_enquanto_escreve_nao_mexe_no_texto(w, duas):
    a = comecar(w); c = a.apresentador.campo; a.apresentador.activateWindow(); c.setFocus(); c.setPlainText("uma frase"); cur = c.textCursor(); cur.setPosition(3); c.setTextCursor(cur); a.apresentador.guardar_fala(); assert c.toPlainText() == "uma frase" and (not c.hasFocus() or c.textCursor().position() == 3)


def test_favorito_e_anotacao_na_mesma_pagina(tmp_path, app):
    d = pymupdf.open(aula(tmp_path / "a.pdf")); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf"); u, v = a.estado.pags[0].uid, a.estado.pags[1].uid; a.aplicar(replace(a.estado, favoritos={u: "Início"}, falas={u: "Fala", v: "Outra"}), set()); a.salvar(tmp_path / "b.pdf"); d.close()
    b = Aba.nova(tmp_path / "abas", tmp_path / "b.pdf"); x, y = (p.uid for p in b.estado.pags[:2]); assert b.estado.favoritos == {x: "Início"} and b.estado.falas == {x: "Fala", y: "Outra"}; b.aplicar(replace(b.estado, favoritos={}), set()); b.salvar(tmp_path / "c.pdf")
    c = Aba.nova(tmp_path / "abas", tmp_path / "c.pdf"); assert not c.estado.favoritos and list(c.estado.falas.values()) == ["Fala", "Outra"]; [z.fechar(True) for z in (a, b, c)]


def bruto(c): d = pymupdf.open(c); return "\n".join(d.xref_object(x) for x in range(1, d.xref_length())) + Path(c).read_bytes().decode("latin-1")


def test_anotacao_apagada_sai_do_arquivo(tmp_path, app):
    """Gravar só as mudanças, no fim do arquivo, deixaria o texto antigo dentro dele."""
    aula(tmp_path / "a.pdf"); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf"); u = a.estado.pags[0].uid; a.aplicar(replace(a.estado, falas={u: "Piada sobre fulano"}), set()); a.salvar(tmp_path / "b.pdf"); assert "fulano" in bruto(tmp_path / "b.pdf")
    b = Aba.nova(tmp_path / "abas", tmp_path / "b.pdf"); u = b.estado.pags[0].uid; b.aplicar(replace(b.estado, falas={u: "Outra coisa"}), set()); b.salvar(tmp_path / "c.pdf"); t = bruto(tmp_path / "c.pdf"); assert "fulano" not in t and "Outra coisa" in t; a.fechar(True); b.fechar(True)


def test_copia_sem_as_anotacoes(w, tmp_path, monkeypatch):
    m = w.b_salvar.menu(); item = next(x for x in m.actions() if x.text().startswith("Cópia sem as anotações")); m.aboutToShow.emit(); assert not item.isVisible(); a = w.aba; a.aplicar(replace(a.estado, falas={a.estado.pags[0].uid: "Piada sobre fulano"}), set()); a.salvar(tmp_path / "com.pdf"); m.aboutToShow.emit(); assert item.isVisible()
    n = tmp_path / "sem.pdf"; monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: (str(n), "")); item.trigger(); assert "fulano" not in bruto(n) and "fulano" in bruto(tmp_path / "com.pdf") and w.aba.estado.falas and not w.aba.sujo and w.aba.caminho == tmp_path / "com.pdf" and len(pymupdf.open(n)) == 6
    avisos = []; monkeypatch.setattr(QMessageBox, "warning", lambda *x: avisos.append(x[-1])); monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: (str(tmp_path / "com.pdf"), "")); item.trigger(); assert len(avisos) == 1 and "fulano" in bruto(tmp_path / "com.pdf")


@pytest.mark.parametrize("dados", [True, False])
def test_anonimizar_limpa_as_anotacoes(app, tmp_path, dados):
    aula(tmp_path / "a.pdf"); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf"); e = a.estado; u, v = e.pags[0].uid, e.pags[1].uid; r = pymupdf.open(tmp_path / "a.pdf")[0].search_for("segredo")[0]
    a.aplicar(replace(e, falas={u: "Contar o segredo\nOutra linha", v: "Sem relação"}), set()); a.somar_objs(u, [{"id": "t1", "t": "anon", "rot": 0, "x": r.x0, "y": r.y0, "w": r.width, "h": r.height}]); a.acervo.gravar(a.estado, tmp_path / "s.pdf", a.imagens, dados=dados)
    b = Aba.nova(tmp_path / "abas", tmp_path / "s.pdf"); f = list(b.estado.falas.values()); assert "Contar o segredo" not in bruto(tmp_path / "s.pdf"); assert f == ([] if dados else ["[anonimizado]\nOutra linha", "Sem relação"]); a.fechar(True); b.fechar(True)


def test_linhas_sem_textos():
    f = anonimizar.linhas_sem_textos; assert f("ligar para ana lima\noutra", {"Ana Lima"}) == "[anonimizado]\noutra" and f("ligar para Ana\nLima hoje", {"ana lima"}) == "[anonimizado]" and f("a\nb", {"c"}) == "a\nb"


def test_limpa_fala():
    f = favoritos.limpa_fala; assert f("a\r\nb\tc\x00\n") == "a\nb c" and len(f("x" * 20_000)) == favoritos.MAXIMO_FALA and f(" \n ") == ""


def test_juntar_pdf_traz_as_anotacoes(w, tmp_path, monkeypatch):
    aula(tmp_path / "o.pdf"); a = Aba.nova(tmp_path / "abas", tmp_path / "o.pdf"); a.aplicar(replace(a.estado, falas={a.estado.pags[1].uid: "Do outro"}), set()); a.salvar(tmp_path / "o.pdf"); a.fechar(True)
    monkeypatch.setattr("editor.janela_paginas.QFileDialog.getOpenFileNames", lambda *_: ([str(tmp_path / "o.pdf")], "")); w._juntar(2); e = w.aba.estado; assert e.falas == {e.pags[3].uid: "Do outro"}


def test_aba_guardada_antes_desta_versao(app, tmp_path):
    aula(tmp_path / "a.pdf"); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf"); a.aplicar(replace(a.estado, falas={a.estado.pags[0].uid: "Fica"}), set()); a.salvar(tmp_path / "b.pdf"); a.fechar(True)
    b = Aba.nova(tmp_path / "abas", tmp_path / "b.pdf"); p = b.pasta; b.fechar(False); f = p / "estado.json"; d = json.loads(f.read_text("utf-8")); del d["estado"]["falas"]; f.write_text(json.dumps(d), "utf-8")
    c = Aba.restaurar(p); assert list(c.estado.falas.values()) == ["Fica"]; c.fechar(True)


# ================================================================ assinado, fechar o app e o resto
@pytest.mark.parametrize("aceita", [True, False])
def test_pdf_assinado_so_pergunta_ao_sair(w, duas, monkeypatch, aceita):
    responder(monkeypatch, "Guardar"); a = w.aba; a.assinado = True; pedidos = []; a.pedir_copia = lambda: (pedidos.append(w.isEnabled()), setattr(a, "assinado", not aceita), aceita)[-1]; q = comecar(w); q.apresentador.campo.setPlainText("fala"); q.usar("caneta"); riscar(q.apresentador.folha, (100, 100), (200, 200)); u = q.uid; q.ir(1); q.ir(0)
    assert not pedidos and q.apresentador.campo.toPlainText() == "fala"; q.sair(); assert pedidos == [True] and (a.estado.falas.get(u) == "fala") == aceita and bool(a.estado.da_pagina(u)) == aceita


def test_fechar_o_app_no_meio_guarda_sem_perguntar(w, monkeypatch, tmp_path):
    vistos = responder(monkeypatch, "Descartar"); a = comecar(w, 1); a.usar("caneta"); riscar(a.plateia.folha, (100, 100), (200, 200)); a.apresentador.campo.setPlainText("fala"); u = a.uid; ab = w.aba; w.close(); assert not vistos and len(ab.estado.da_pagina(u)) == 1 and ab.estado.falas == {u: "fala"} and not a.oficina.isRunning()
    esperar(50); n = janela(tmp_path / "dados"); n.restaurar_sessao([]); esperar(200); assert n.aba.estado.falas == {u: "fala"} and len(n.aba.estado.da_pagina(u)) == 1 and n.vista.atual == 1; n.close()


def test_fechar_a_tela_pelo_sistema_sai(w): a = comecar(w); a.plateia.close(); esperar(30); assert w.apresentacao is None and w.isEnabled()


def test_atualizacao_espera_a_apresentacao(w): assert w.apresentacao is None; comecar(w); assert w._ocupada()


def test_pagina_danificada_aparece_em_branco(w, monkeypatch):
    monkeypatch.setattr(w.aba.acervo, "desenhar", lambda *a, **k: 1 / 0); a = comecar(w); f = a.plateia.folha; assert pronta(a, f) and parecida(cor(f, 300, 300), "white", 2); a.ir(1); assert w.apresentacao is a


def test_memoria_tem_limite(app, tmp_path, duas):
    w = janela(tmp_path / "d"); w.abrir_arquivo(str(aula(tmp_path / "g.pdf", ((960, 540, 0),) * 60))); esperar(60); a = comecar(w)
    for i in range(0, 60, 3): a.ir(i); assert pronta(a, a.plateia.folha)
    assert len(a._paginas) <= 14; a.sair(); w.close()


def test_seta_no_fim_da_anotacao_nao_passa_a_pagina(w, duas):
    a = comecar(w); c = a.apresentador.campo; c.setPlainText("fim"); c.moveCursor(c.textCursor().MoveOperation.End)
    for k in (Qt.Key_Right, Qt.Key_Down, Qt.Key_End): tecla(c, k); assert a.i == 0
    a.ir(1); tecla(c, Qt.Key_Left); tecla(c, Qt.Key_Backspace); tecla(c, Qt.Key_Z, Qt.ControlModifier); assert a.i == 1


def test_copia_sem_anotacoes_espera_a_anonimizacao(w, tmp_path, monkeypatch):
    """Como as outras cópias: antes, a pessoa salva o que marcou para anonimizar."""
    a = w.aba; u = a.estado.pags[0].uid; a.aplicar(replace(a.estado, falas={u: "x"}), set()); a.somar_objs(u, [{"id": "t1", "t": "anon", "rot": 0, "x": 30.0, "y": 30.0, "w": 260.0, "h": 50.0}]); ditos = []
    monkeypatch.setattr(QMessageBox, "information", lambda *x: ditos.append(x[2])); monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: 1 / 0); w.copia_sem_falas(); assert len(ditos) == 1 and "Salve o documento primeiro" in ditos[0]


def test_copia_de_pdf_assinado_avisa(w, tmp_path, monkeypatch):
    a = w.aba; a.aplicar(replace(a.estado, falas={a.estado.pags[0].uid: "x"}), set()); a.assinado = True; monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: (str(tmp_path / "s"), "")); vistos = []; monkeypatch.setattr(w, "avisar", lambda t, *_: vistos.append(t)); w.copia_sem_falas(); assert (tmp_path / "s.pdf").exists() and "assinatura digital perde a validade" in vistos[0]


@pytest.mark.parametrize("t", [(853, 480), (1920, 1080)])
def test_todas_as_miniaturas_a_vista_chegam(app, tmp_path, ts, t):
    ts.lista[0].t = t; w = janela(tmp_path / "d"); w.abrir_arquivo(str(aula(tmp_path / "g.pdf", ((960, 540, 0),) * 40))); esperar(60); a = comecar(w, preparar=True); v = a.apresentador.tira; esperar(60)
    assert len(v.a_vista()) >= t[0] * .6 // 150 and ate(lambda: all(a.miniatura(a.pags[i]) for i in v.a_vista())); v.horizontalScrollBar().setValue(v.horizontalScrollBar().maximum()); assert 39 in v.a_vista() and ate(lambda: a.miniatura(a.pags[39]) is not None); a.sair(); w.close()


def test_direita_nao_se_sobrepoe_em_tela_baixa(w, ts):
    ts.lista[0].t = 853, 480; a = comecar(w, preparar=True); p = a.apresentador; p.campo.setPlainText("fala"); a.comentarios[a.uid] = (a.aba.estado.da_pagina(a.uid), [("", "nota " * 40)]); a.chegou.emit(); esperar(40); assert a.comentarios
    r = [x.geometry() for x in (p.proxima, p.campo, p.aviso, p.t_com, p.lista)]; assert all(x.bottom() < y.top() for x, y in zip(r, r[1:])) and r[-1].bottom() <= 480


def test_ocupa_a_tela_de_verdade(app):
    """A função de verdade, que os outros testes trocam. Com esta marca, nada aparece no monitor."""
    from PySide6.QtWidgets import QWidget
    w = QWidget(None, Qt.Window | Qt.FramelessWindowHint); w.setAttribute(Qt.WA_DontShowOnScreen); s = apresentar.telas()[0]
    for cima in (True, False, False): apresentar.abrir_em(w, s, cima); assert w.isVisible() and w.isFullScreen() and w.geometry() == s.geometry() and bool(w.windowFlags() & Qt.WindowStaysOnTopHint) == cima and w.windowFlags() & Qt.FramelessWindowHint
    w.close(); apresentar.manter_acesa(True); apresentar.manter_acesa(False)


def test_ponteiro_rapido_deixa_rastro_que_acaba(w, duas):
    a = comecar(w); f, o = a.apresentador.folha, a.plateia.folha; assert pronta(a, f) and pronta(a, o); a.usar("ponteiro")
    for x in (200, 500, 800): mouse(f, QEvent.MouseMove, na_tela(f, x, 400), Qt.NoButton)
    for k in (f, o): assert parecida(cor(k, 800, 400), apresentar.PONTEIRO, 8) and all(cor(k, x, 400).green() < 200 for x in (650, 740)) and parecida(cor(k, 150, 400), "white", 4)
    assert ate(lambda: len(a.rastro) == 1) and ate(lambda: not a._encurtar.isActive()) and all(parecida(cor(k, 650, 400), "white", 4) and parecida(cor(k, 800, 400), apresentar.PONTEIRO, 8) for k in (f, o))


def test_ponteiro_fora_da_pagina_fica_na_borda(w):
    a = comecar(w, 1); f = a.plateia.folha; a.usar("ponteiro"); assert f.lugar(f.pag).left() > 50; mouse(f, QEvent.MouseMove, QPointF(5, 300), Qt.NoButton); assert a.ponteiro.x() == 0 and a.ponteiro.y() > 0; mouse(f, QEvent.MouseMove, QPointF(f.width() - 1, f.height() + 50), Qt.NoButton); assert a.ponteiro == QPointF(*f.pag.tam)


def test_ponteiro_aparece_sem_mexer_o_mouse(w, monkeypatch):
    """Ao ligar e ao passar de página: o cursor está escondido, e a pessoa ficaria sem nada na tela."""
    a = comecar(w); f = a.plateia.folha; monkeypatch.setattr(f, "underMouse", lambda: True); monkeypatch.setattr(f, "mapFromGlobal", lambda p: QPointF(300, 300)); a.usar("ponteiro"); assert a.ponteiro is not None
    clique(f, QPointF(300, 300)); assert a.i == 1 and a.ponteiro is not None and len(a.rastro) == 1; a.usar("ponteiro"); assert a.ponteiro is None and not a.rastro and not a._encurtar.isActive()


def test_sair_com_o_rastro_na_tela(w): a = comecar(w); f = a.plateia.folha; a.usar("ponteiro"); [mouse(f, QEvent.MouseMove, QPointF(x, 300), Qt.NoButton) for x in (100, 600)]; a.sair(); esperar(200); assert w.apresentacao is None and w.isEnabled()


# ================================================================ marca-texto e botões sobre a página
@pytest.mark.parametrize("i", [0, 2])
def test_marca_texto_deixa_ler_e_vai_para_o_pdf(w, duas, i, tmp_path, monkeypatch):
    a = comecar(w, i); f, o = a.apresentador.folha, a.plateia.folha; assert pronta(a, f) and pronta(a, o); pw, ph = f.pag.tam; uid = a.uid; tecla(a.plateia, Qt.Key_G); assert a.ferramenta == "marca" and a.apresentador.fer.modos["marca"].isChecked() and f.cursor().shape() == Qt.BitmapCursor
    riscar(f, (pw * .3, ph * .5), (pw * .7, ph * .5)); esp = min(pw, ph) / 25
    for k in (f, o): assert all(parecida(cor(k, pw * .5, ph * .5 + d), "#ffe45c", 12) for d in (-esp * .3, 0, esp * .3)) and parecida(cor(k, pw * .5, ph * .5 + esp), "white", 4)
    responder(monkeypatch, "Guardar"); a.sair(); ob = w.aba.estado.da_pagina(uid); assert [x["t"] for x in ob] == ["marca"]; w.aba.salvar(tmp_path / "s.pdf"); p = pymupdf.open(tmp_path / "s.pdf")[i]; assert parecida(QColor(*p.get_pixmap().pixel(round(pw * .5), round(ph * .5))), "#ffe45c", 12) and "segredo" in p.get_text()


def test_marca_texto_sobre_o_texto_nao_o_esconde(w):
    a = comecar(w); f = a.plateia.folha; assert pronta(a, f); escuros = lambda: sum(im.pixelColor(x, y).lightness() < 90 for x in range(round(na_tela(f, 40, 0).x()), round(na_tela(f, 200, 0).x())) for y in range(round(na_tela(f, 0, 40).y()), round(na_tela(f, 0, 62).y())))
    a.plateia.botoes.hide(); im = f.grab().toImage(); antes = escuros(); a.usar("marca"); riscar(f, (30, 52), (300, 52)); im = f.grab().toImage(); assert antes > 50 and escuros() >= antes * .9 and parecida(im.pixelColor(na_tela(f, 295, 52).toPoint()), "#ffe45c", 12)


def test_shift_faz_linha_reta(w):
    a = comecar(w); f = a.plateia.folha; a.usar("marca"); mouse(f, QEvent.MouseButtonPress, na_tela(f, 100, 100))
    for x, y in ((150, 180), (200, 60), (300, 110)): QApplication.sendEvent(f, QMouseEvent(QEvent.MouseMove, na_tela(f, x, y), f.mapToGlobal(na_tela(f, x, y)), Qt.NoButton, Qt.LeftButton, Qt.ShiftModifier))
    mouse(f, QEvent.MouseButtonRelease, na_tela(f, 300, 110), bs=Qt.NoButton); assert len(a.riscos[a.uid][0]["tracos"][0]) == 4


def test_cada_ferramenta_lembra_a_sua_cor(w):
    a = comecar(w); q = a.plateia.botoes.fer; q.modos["caneta"].click(); q.cores[1][2].click(); q.modos["marca"].click(); assert a.cores["marca"] == apresentar.CORES["marca"][0]; q.cores[6][2].click(); q.modos["caneta"].click(); assert a.cores == {"caneta": apresentar.CORES["caneta"][1], "marca": apresentar.CORES["marca"][2]} and a.ferramenta == "caneta"


def test_botoes_na_plateia_com_uma_tela(w):
    """Quem não sabe os atalhos faz tudo pelos botões, inclusive passar de página com a caneta na mão."""
    a = comecar(w); b = a.plateia.botoes; assert not b.isVisible(); mouse(a.plateia.folha, QEvent.MouseMove, QPointF(b.geometry().center()), Qt.NoButton); assert b.isVisible() and not b.b_antes.isEnabled(); b.fer.modos["caneta"].click(); assert a.ferramenta == "caneta" and [c for _, c, x in b.fer.cores if x.isVisible()] == list(apresentar.CORES["caneta"])
    riscar(a.plateia.folha, (100, 100), (300, 150)); assert a.i == 0 and b.fer.b_desf.isEnabled(); b.b_depois.click(); assert a.i == 1 and not b.fer.b_desf.isEnabled(); b.b_antes.click(); b.fer.b_limpar.click(); assert a.i == 0 and not a.riscos.get(a.uid)
    b.fer.modos["ponteiro"].click(); assert a.ferramenta == "ponteiro"; b.b_trocar.click(); assert a.apresentador.isVisible() and not a.plateia.isVisible(); a.apresentador.b_trocar.click(); assert a.plateia.isVisible(); b.b_sair.click(); assert w.apresentacao is None and w.isEnabled()


def test_botoes_so_com_o_mouse_perto(w, monkeypatch):
    a = comecar(w); p, b, f = a.plateia, a.plateia.botoes, a.plateia.folha; mover = lambda q: mouse(f, QEvent.MouseMove, QPointF(q), Qt.NoButton); g = b.geometry(); longe, perto = g.topRight() + QPoint(200, -200), g.topRight() + QPoint(40, -40); assert not b.isVisible(); mover(longe); assert not b.isVisible(); mover(perto); assert b.isVisible(); mover(longe); assert not b.isVisible()
    mover(perto); p._parado.timeout.emit(); assert not b.isVisible()  # perto, mas parado: some com o cursor
    mover(perto); monkeypatch.setattr(b, "underMouse", lambda: True); p._parado.timeout.emit(); assert b.isVisible() and p._parado.isActive(); a.trocar_telas(); a.trocar_telas(); assert not b.isVisible()  # com o mouse neles, ficam


def test_botoes_nao_atrapalham_um_risco_no_canto(w):
    a = comecar(w); b, f = a.plateia.botoes, a.plateia.folha; a.usar("caneta"); q = QPointF(b.geometry().center()); mouse(f, QEvent.MouseMove, q, Qt.NoButton); assert b.isVisible(); fora = QPointF(b.geometry().topRight()) + QPointF(30, -30); mouse(f, QEvent.MouseButtonPress, fora); mouse(f, QEvent.MouseMove, q, Qt.NoButton, Qt.LeftButton); assert not b.isVisible(); mouse(f, QEvent.MouseButtonRelease, q, bs=Qt.NoButton); assert len(a.riscos[a.uid]) == 1; mouse(f, QEvent.MouseMove, q, Qt.NoButton); assert b.isVisible()


def test_com_duas_telas_a_plateia_nao_ve_botoes(w, duas):
    a = comecar(w); f, b = a.plateia.folha, a.plateia.botoes; perto = lambda: mouse(f, QEvent.MouseMove, QPointF(b.geometry().center()), Qt.NoButton); perto(); assert not b.isVisible(); saiu = duas.lista.pop(); a._telas_mudaram(None); esperar(20); perto(); assert b.isVisible(); duas.lista.append(saiu); a._telas_mudaram(None); esperar(20); assert not b.isVisible(); perto(); assert not b.isVisible()


@pytest.mark.parametrize("t", [(683, 384), (853, 480), (1920, 1080)])
def test_botoes_cabem_e_tem_nome(w, ts, t):
    from PySide6.QtWidgets import QToolButton
    ts.lista[0].t = t; a = comecar(w); b = a.plateia.botoes
    mouse(a.plateia.folha, QEvent.MouseMove, QPointF(b.geometry().center()), Qt.NoButton); assert b.isVisible()
    for m in ("caneta", "marca", "ponteiro"): a.usar(m); assert a.plateia.rect().contains(b.geometry()) and b.width() >= b.sizeHint().width()
    assert all(x.accessibleName() and x.toolTip() and x.focusPolicy() == Qt.NoFocus for x in b.findChildren(QToolButton))


def test_teclado_continua_depois_de_clicar_em_um_botao(w): a = comecar(w); a.plateia.botoes.fer.modos["ponteiro"].click(); tecla(a.plateia, Qt.Key_Space); assert a.i == 1 and a.ferramenta == "ponteiro"


@pytest.mark.parametrize("f", ["caneta", "marca"])
@pytest.mark.parametrize("dpr", [1.0, 1.25, 1.5, 2.0])
def test_cursor_tem_a_ponta_na_cor_e_no_lugar(app, f, dpr):
    for c in apresentar.CORES[f]:
        q = apresentar.cursor_de(f, c, dpr); pm = q.pixmap(); im = pm.toImage(); h = q.hotSpot(); assert pm.devicePixelRatio() == dpr and (h.x(), h.y()) == (6, 34)
        assert any(parecida(im.pixelColor(x, y), c, 25) for x in range(round((h.x() + 1) * dpr), round((h.x() + 7) * dpr)) for y in range(round((h.y() - 7) * dpr), round((h.y() - 1) * dpr))) and im.pixelColor(1, 1).alpha() == 0  # a ponta, onde o risco sai, tem a cor


def test_cursor_acompanha_a_cor_e_a_ferramenta(w, duas):
    a = comecar(w); q = a.apresentador.fer; fs = (a.plateia.folha, a.apresentador.folha); im = lambda f: f.cursor().pixmap().cacheKey(); a.usar("caneta"); vistos = {im(fs[0])}; assert all(f.cursor().shape() == Qt.BitmapCursor for f in fs); q.cores[1][2].click(); vistos.add(im(fs[0])); a.usar("marca"); vistos.add(im(fs[0])); assert len(vistos) == 3 and im(fs[0]) == im(fs[1])
    a.usar("ponteiro"); assert all(f.cursor().shape() == Qt.BlankCursor for f in fs); a.usar("ponteiro"); assert all(f.cursor().shape() == Qt.ArrowCursor for f in fs)


# ------------------------------------------------------------ o que as revisões acharam
def slides(p, fundo, letra):
    d = pymupdf.open(); g = d.new_page(width=960, height=540); g.draw_rect(g.rect, fill=fundo, color=fundo); g.insert_text((80, 200), "Texto para marcar nesta linha", fontsize=40, color=letra); d.save(p); return p


@pytest.mark.parametrize("fundo,letra,tipo", [((1, 1, 1), (0, 0, 0), "marca"), ((.95, .9, .8), (0, 0, 0), "marca"), ((.08, .1, .16), (1, 1, 1), "tinta"), ((0, 0, 0), (1, 1, 0), "tinta"), ((.1, .25, .5), (1, 1, 1), "tinta")])
def test_marca_texto_aparece_em_fundo_claro_e_escuro(w, tmp_path, fundo, letra, tipo):
    w.abrir_arquivo(str(slides(tmp_path / "s.pdf", fundo, letra))); esperar(100); a = comecar(w); f = a.plateia.folha; ate(lambda: a.pixmap(a.pag, 0)[0]); a.usar("marca"); r = f.lugar(a.pag); k = r.width() / 960; riscar(f, (90, 187), (600, 187))
    o = a.riscos[a.uid][0]; assert o["t"] == tipo; im = f.grab().toImage(); d = im.devicePixelRatio(); dentro = [im.pixelColor(int((r.x() + x * k) * d), int((r.y() + 187 * k) * d)) for x in range(100, 590, 3)]; fora = im.pixelColor(int((r.x() + 300 * k) * d), int((r.y() + 400 * k) * d))
    assert max(abs(c.lightness() - fora.lightness()) + abs(c.hue() - fora.hue()) * (c.saturation() > 40) for c in dentro) > 25 and sum(c != fora for c in dentro) > len(dentro) * .9
    a.sair(False); assert w.aba.estado.da_pagina(w.aba.estado.pags[0].uid)[0]["t"] == tipo; w.aba.salvar(tmp_path / "x.pdf"); pm = pymupdf.open(tmp_path / "x.pdf")[0].get_pixmap(); assert pm.pixel(76, 187) == pm.pixel(300, 400) and pm.pixel(240, 187) != pm.pixel(300, 400)


def test_apagar_os_riscos_tem_volta(w):
    a = comecar(w); f = a.plateia.folha; q = a.plateia.botoes.fer; a.usar("caneta"); riscar(f, (100, 100), (300, 150)); riscar(f, (100, 200), (300, 250)); antes = list(a.riscos[a.uid]); q.b_limpar.click(); assert not a.riscos[a.uid] and not q.b_limpar.isEnabled() and q.b_desf.isEnabled()
    q.b_limpar.click(); a.limpar_riscos(); a.desfazer_risco(); assert a.riscos[a.uid] == antes; a.desfazer_risco(); assert a.riscos[a.uid] == antes[:1]; a.desfazer_risco(); assert not a.riscos[a.uid] and not q.b_desf.isEnabled(); a.desfazer_risco()


def test_riscos_todos_apagados_nao_perguntam_nem_sujam(w, monkeypatch):
    vistos = responder(monkeypatch, "Guardar"); a = comecar(w); a.usar("marca"); riscar(a.plateia.folha, (100, 100), (300, 100)); a.limpar_riscos(); a.sair(); assert not vistos and not w.aba.sujo


def test_dedo_no_canto_mostra_os_botoes_em_vez_de_passar_a_pagina(w):
    from PySide6.QtGui import QInputDevice, QMouseEvent, QPointingDevice
    a = comecar(w); f, b = a.plateia.folha, a.plateia.botoes; tela = QPointingDevice("dedo", 7, QInputDevice.DeviceType.TouchScreen, QPointingDevice.PointerType.Finger, QInputDevice.Capability.Position, 1, 1)
    def toque(q): QApplication.sendEvent(f, QMouseEvent(QEvent.MouseButtonPress, q, f.mapToGlobal(q), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier, tela))
    toque(QPointF(f.width() / 2, 100)); assert a.i == 1 and not b.isVisible(); toque(QPointF(b.geometry().center())); assert a.i == 1 and b.isVisible() and a.plateia._parado.isActive()
    a.plateia._parado.timeout.emit(); assert not b.isVisible(); mouse(f, QEvent.MouseButtonPress, QPointF(b.geometry().center())); assert a.i == 2  # o mouse, que já teria passado perto, continua avançando


def test_ao_sair_as_imagens_saem_da_memoria(w):
    a = comecar(w); fs = (a.plateia.folha, a.apresentador.folha, a.apresentador.proxima); ate(lambda: a._paginas); fs[0].grab(); assert fs[0]._fundo; a.sair(); assert not a._paginas and not a._minis and not any(f._fundo for f in fs) and a.oficina.isFinished()


def test_botao_escolhido_e_desativado_se_distinguem(w):
    a = comecar(w); b = a.plateia.botoes; b.situar(); b.show(); a.usar("caneta"); esperar(30); im = b.grab().toImage(); d = im.devicePixelRatio()
    def pontos(q): o = q.mapTo(b, QPoint(0, 0)); return [[im.pixelColor(int((o.x() + x) * d), int((o.y() + y) * d)) for x in range(4, q.width() - 4)] for y in range(4, q.height())]
    claro = lambda q: max(c.lightness() for l in pontos(q)[:-4] for c in l); assert claro(b.fer.modos["marca"]) > 230 > 190 > claro(b.b_antes) and claro(b.fer.b_desf) < 190
    linha = lambda q: any(c.hue() in range(20, 50) and c.saturation() > 100 for l in pontos(q)[-3:] for c in l); assert linha(b.fer.modos["caneta"]) and not linha(b.fer.modos["marca"]) and not linha(b.fer.modos["ponteiro"])


def test_apresentar_nos_dois_menus(w):
    """No menu do cachorro, só com um PDF aberto, e também na seta da tela cheia."""
    def do_cachorro(): m = QMenu(); w._menu_casa(m); return m, [a for a in m.actions() if a.text().startswith("Apresentar")]
    assert any(a.text() == "Apresentar\tShift+F5" for m in w.rodape.findChildren(QMenu) for a in m.actions())
    m, (a,) = do_cachorro(); a.trigger(); assert w.apresentacao
    w.apresentacao.sair(False); w.fechar_guia(0); assert not do_cachorro()[1]
