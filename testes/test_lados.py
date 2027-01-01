"""Dois PDFs lado a lado. O risco é agir no PDF errado: cada ação é feita com um lado e depois com o outro em uso."""
import json
from pathlib import Path

import pymupdf, pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QContextMenuEvent, QDropEvent, QGuiApplication, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox
from editor import janela as jan, janela_arquivos, tema
from editor.sessao import Aba, Sessao
from test_tela import arrastar, ate, esperar, objs, tela

LADOS = pytest.mark.parametrize("k", (0, 1), ids=("esquerda", "direita"))


def pdf(c, paginas=5, senha=None):
    d = pymupdf.open()
    for i in range(paginas): d.new_page(width=600, height=800).insert_text((60, 100), f"{Path(c).stem} pagina {i + 1} palavra", fontsize=14)
    d.save(str(c), **(dict(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=senha, owner_pw=senha) if senha else {})); d.close(); return Path(c)


def janela(dados, larg=1300):
    tema.aplicar(False); w = jan.Janela(Sessao(dados)); w.setAttribute(Qt.WA_DontShowOnScreen); w.resize(larg, 800); w.aplicar_tema(); w.show(); return w


@pytest.fixture
def p(app, tmp_path):
    """Abas a, b e c; a e b lado a lado, com a em uso."""
    w = janela(tmp_path / "dados")
    for n in "abc": w.abrir_arquivo(str(pdf(tmp_path / f"{n}.pdf")))
    w.abas.setCurrentIndex(0); w._abrir_lado_a_lado(w.guias[1]); esperar(120); yield w
    if w.guias: w.close()


nomes = lambda w: [g.nome[0] for g in w.guias]
a_mostra = lambda w: [g.nome[0] for g in w.guias if g.vista and g.vista.isVisible()]
ponto = lambda g, i=0, x=300, y=400: tela(g.vista, i, x, y)


def clicar(w, g, x=300, y=400):
    QTest.mouseClick(g.vista.viewport(), Qt.LeftButton, Qt.NoModifier, ponto(g, 0, x, y)); esperar(10)


def usar(w, k):
    """Passa a usar o lado k com um clique. Devolve (em uso, o outro)."""
    g, o = w.guias[k], w.guias[1 - k]
    if w.guia is g: clicar(w, o)
    clicar(w, g); assert w.guia is g and w.vista is g.vista; return g, o


@pytest.fixture
def caixas(monkeypatch):
    """Responde às perguntas pelo texto do botão."""
    vistas, resp = [], {}
    def clicado(m):
        return next((b for b in m.buttons() if b.text() == resp["botao"]), None)
    monkeypatch.setattr(QMessageBox, "exec", lambda m: vistas.append(m.text())); monkeypatch.setattr(QMessageBox, "clickedButton", clicado); return vistas, resp


# ================================================================ mostrar
def test_as_duas_aparecem_e_a_terceira_sozinha(p):
    assert nomes(p) == ["a", "b", "c"] and a_mostra(p) == ["a", "b"] and p.aba.nome == "a.pdf" and [bool(x.linha.property("uso")) for x in p._lado] == [True, False]
    v, u = (g.vista for g in p.guias[:2]); assert abs(v.width() - u.width()) <= 2 and v.mapTo(p, QPoint()).x() < u.mapTo(p, QPoint()).x() and p.minimumSizeHint().width() <= 683
    p.abas.setCurrentIndex(2); assert a_mostra(p) == ["c"]; p.abas.setCurrentIndex(1); assert a_mostra(p) == ["a", "b"] and p.aba.nome == "b.pdf" and [bool(x.linha.property("uso")) for x in p._lado] == [False, True]


def test_clicar_troca_o_lado_e_a_barra_acompanha(p):
    a, b = p.guias[:2]; b.vista.ir_para(3); a.vista.definir_ferramenta("grifo"); assert p.b_ferr["grifo"].isChecked()
    clicar(p, b); assert p.abas.currentIndex() == 1 and p.pg.value() == 4 and p.b_ferr["selecionar"].isChecked() and "b.pdf" in p.windowTitle() and a.vista.ferramenta == "grifo"
    a.vista.definir_ferramenta("tinta"); assert p.b_ferr["selecionar"].isChecked()  # o que muda do outro lado não mexe na barra
    clicar(p, a); assert p.b_ferr["tinta"].isChecked() and p.pg.value() == 1


def test_rolar_nao_troca_e_a_barra_de_rolagem_troca(p):
    a, b = p.guias[:2]; vp = b.vista.viewport(); c = QPointF(vp.rect().center())
    QApplication.sendEvent(vp, QWheelEvent(c, vp.mapToGlobal(c), QPoint(), QPoint(0, -240), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)); esperar(20); assert b.vista.verticalScrollBar().value() > 0 and p.guia is a and a.vista.verticalScrollBar().value() == 0
    s = b.vista.verticalScrollBar(); QTest.mouseClick(s, Qt.LeftButton, Qt.NoModifier, QPoint(s.width() // 2, s.height() - 5)); assert p.guia is b


def test_tecla_tab_troca_junto_com_o_foco(p):
    from PySide6.QtGui import QFocusEvent
    a, b = p.guias[:2]; QApplication.sendEvent(b.vista, QFocusEvent(QEvent.FocusIn, Qt.TabFocusReason)); assert p.guia is b


def test_fechar_o_painel_nao_troca_de_lado(p):
    """Ao esconder o painel, o Qt passa o foco ao próximo da fila, que podia ser o outro PDF."""
    a, b = p.guias[:2]
    for g in (a, b):
        clicar(p, g); p._painel(); g.painel.mostrar(3); g.painel.campo.setFocus(); p._painel(); esperar(20); assert p.guia is g


# ================================================================ cada ação em um só PDF
@LADOS
def test_editar_so_o_lado_em_uso(p, k):
    g, o = usar(p, k); antes, v = o.aba.estado, g.vista
    p._ferramenta("grifo"); arrastar(v, tela(v, 0, 62, 96), tela(v, 0, 220, 96)); assert [x["t"] for x in objs(p)] == ["grifo"] and len(g.aba.estado.objs) == 1 and o.aba.estado is antes
    assert p.b_desf.isEnabled() and g.sujo and not o.sujo and [t.startswith("●") for t in (p.abas.tabText(i) for i in range(2))] == [k == 0, k == 1]
    p.desfazer(); assert not objs(p); p.refazer(); assert len(objs(p)) == 1; p._ferramenta("selecionar"); clicar(p, g, 100, 95); assert v.sel; v.apagar_selecao(); assert not objs(p)
    QGuiApplication.clipboard().setText("colado"); v.colar(); assert objs(p) and objs(p)[0]["texto"] == "colado"; p._favoritar([v.atual]); p._girar([0], 90); p._excluir([1]); assert len(g.aba.estado.pags) == 4 and g.aba.estado.favoritos
    p._modo("continuo"); z, y = o.vista.zoom, o.vista.verticalScrollBar().value(); p._zoom(1.5); p.pg.setValue(3); assert v.atual == 2 and o.vista.zoom == z and o.vista.verticalScrollBar().value() == y
    assert o.aba.estado is antes and not o.aba.hist.pode_desfazer; clicar(p, o); assert not p.b_desf.isEnabled()


@LADOS
def test_salvar_buscar_e_imprimir(p, k, tmp_path, monkeypatch):
    g, o = usar(p, k); outro = Path(o.caminho).read_bytes(); o.aba.aplicar(o.aba.estado.com_pags(o.aba.estado.pags[:3])); p._excluir([0]); p.salvar(); assert not g.sujo and o.sujo and Path(o.caminho).read_bytes() == outro
    d = pymupdf.open(g.caminho); assert len(d) == 4 and g.nome[0] + " pagina 2" in d[0].get_text(); d.close()
    n = tmp_path / "novo.pdf"; monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: (str(n), "")); p.salvar_como(); assert g.nome == "novo.pdf" and pymupdf.open(n).page_count == 4 and o.nome != "novo.pdf"
    p.buscar(); assert g.painel.isVisible() and not o.painel.isVisible(); g.painel.campo.setText("palavra"); g.painel.procurar(); assert ate(lambda: len(g.vista.achados) >= 4 if hasattr(g.vista, "achados") else g.painel.resultados.count() == 4); assert not o.painel.resultados.count()
    vistos = []
    class D:
        def __init__(self, a, *_): vistos.append(a)
        def exec(self): return 0
    monkeypatch.setattr(janela_arquivos, "DialogoImpressao", D); p.imprimir(); assert vistos == [g.aba]


@LADOS
def test_anonimizar_troca_so_um_e_o_par_continua(p, k, tmp_path, monkeypatch):
    g, o = usar(p, k); v = g.vista; antes = o.aba; n = tmp_path / "anon.pdf"; monkeypatch.setattr(p, "_confirmar_anon", lambda *_: "copia"); monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: (str(n), ""))
    p._ferramenta("anon"); arrastar(v, tela(v, 0, 62, 96), tela(v, 0, 220, 96)); assert p.salvar(); esperar(80)
    assert "pagina 1" not in pymupdf.open(n)[0].get_text() and o.aba is antes and not o.sujo and p.guia is g and g.vista is not v and sum(x.isVisible() for x in (g.vista, o.vista)) == 2 and p.guias[k] is g
    clicar(p, o); clicar(p, g); assert p.guia is g and a_mostra(p) == [x.nome[0] for x in p.guias[:2]]


@LADOS
def test_marcar_com_o_mesmo_gesto_que_troca_de_lado(p, k):
    """Com o painel aberto, trocar de lado muda o lugar das páginas: isso espera o gesto terminar."""
    p._painel(); g, o = p.guias[k], p.guias[1 - k]; clicar(p, o); assert ate(lambda: o.painel.isVisible() and not g.painel.isVisible()); esperar(50); g.vista.definir_ferramenta("grifo"); x = g.vista.viewport().mapTo(p, QPoint()).x()
    arrastar(g.vista, tela(g.vista, 0, 62, 96), tela(g.vista, 0, 220, 96)); assert p.guia is g and g.vista.viewport().mapTo(p, QPoint()).x() == x and [len(z.aba.estado.objs) for z in (g, o)] == [1, 0]
    assert ate(lambda: g.painel.isVisible() and not o.painel.isVisible())


def test_painel_espera_o_segundo_clique(p, monkeypatch):
    p._painel(); a, b = p.guias[:2]; p._assenta.setInterval(200); q = ponto(b); vp = b.vista.viewport()
    QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, q); esperar(120); QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, q); esperar(260); assert not b.painel.isVisible()  # ainda com o botão apertado
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, q); assert ate(lambda: b.painel.isVisible()) and not a.painel.isVisible()


def test_faixa_do_ocr_espera_o_gesto(p, monkeypatch):
    a, b = p.guias[:2]; monkeypatch.setattr(a.aba.acervo, "falta_ler", lambda _: True); monkeypatch.setattr(a.aba.acervo, "documento_escaneado", lambda _: True); p._situar_ocr(); esperar(30); assert p.faixa_ocr.isVisible(); y = b.vista.mapTo(p, QPoint()).y()
    QTest.mousePress(b.vista.viewport(), Qt.LeftButton, Qt.NoModifier, ponto(b)); esperar(20); assert p.guia is b and b.vista.mapTo(p, QPoint()).y() == y and not p.faixa_ocr.isEnabled(); QTest.mouseRelease(b.vista.viewport(), Qt.LeftButton, Qt.NoModifier, ponto(b))
    assert ate(lambda: not p.faixa_ocr.isVisible()) and p.faixa_ocr.isEnabled(); clicar(p, a); assert ate(lambda: p.faixa_ocr.isVisible())


@LADOS
def test_texto_aberto_ao_trocar_de_lado(p, k):
    g, o = usar(p, k); v = g.vista; t = v.novo_objeto("texto", texto="antes", x=100, y=300, w=200, h=30); g.aba.somar_objs(g.aba.estado.pags[0].uid, [t]); v.editar_texto(v.itens[0], t); v.editor.setPlainText("escrito aqui")
    clicar(p, o); esperar(30); assert p.guia is o and not v.editor and g.aba.estado.da_pagina(g.aba.estado.pags[0].uid)[0]["texto"] == "escrito aqui" and not o.aba.estado.objs


@LADOS
def test_campo_aberto_ao_trocar_de_lado(app, tmp_path, formulario, k):
    w = janela(tmp_path / "dados"); fs = [tmp_path / "f1.pdf", tmp_path / "f2.pdf"]
    for f in fs: f.write_bytes(formulario.read_bytes()); w.abrir_arquivo(str(f))
    w._abrir_lado_a_lado(w.guias[0]); esperar(100); g, o = usar(w, k); v = g.vista; QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, tela(v, 0, 120, 60)); esperar(30); c = QApplication.focusWidget() or w.focusWidget(); assert c.objectName() == "campoPdf"; QTest.keyClicks(c, "Ana")
    clicar(w, o); esperar(30); assert w.guia is o and list(g.aba.estado.forms.values()) == ["Ana"] and not o.aba.estado.forms; w.close()


@LADOS
def test_imagem_solta_vai_para_o_lado_certo(p, k, tmp_path):
    g, o = p.guias[k], p.guias[1 - k]; clicar(p, o); img = QImage(40, 30, QImage.Format_RGB32); img.fill(Qt.red); c = tmp_path / "i.png"; img.save(str(c)); m = QMimeData(); m.setUrls([QUrl.fromLocalFile(str(c))])
    vistos = []; p._imagem_de_arquivo = lambda x: vistos.append((p.guia, x)); p.dropEvent(QDropEvent(QPointF(g.vista.mapTo(p, g.vista.rect().center())), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier)); esperar(30); assert len(vistos) == 1 and vistos[0][0] is g


@LADOS
def test_comentar_so_no_lado_em_uso(p, k, monkeypatch):
    from PySide6.QtWidgets import QDialog, QPlainTextEdit
    monkeypatch.setattr(QDialog, "exec", lambda d: (d.findChild(QPlainTextEdit).setPlainText("rever"), QDialog.Accepted)[1]); g, o = p.guias[k], p.guias[1 - k]; clicar(p, o); g.vista.definir_ferramenta("nota"); clicar(p, g)  # um clique só: troca de lado e comenta
    assert p.guia is g and [(x["t"], x["texto"]) for x in objs(p)] == [("nota", "rever")] and not o.aba.estado.objs


@LADOS
def test_reconhecer_texto_segue_no_lado_em_que_comecou(app, tmp_path, k):
    import test_ocr
    if test_ocr.ocr.motivo_indisponivel(): pytest.skip("sem OCR")
    w = janela(tmp_path / "dados")
    for n in ("f1", "f2"): d = pymupdf.open(); test_ocr.folha(d); test_ocr.folha(d); c = tmp_path / f"{n}.pdf"; d.save(str(c)); d.close(); w.abrir_arquivo(str(c))
    w._abrir_lado_a_lado(w.guias[0]); esperar(100); g, o = usar(w, k); assert ate(lambda: w.faixa_ocr.isVisible() and w.faixa_ocr.isEnabled()); w.b_ocr_doc.click(); assert g.leitor.ativo and not o.leitor.ativo
    clicar(w, o); assert ate(lambda: not w._assenta.isActive()) and not w.p_ocr.isVisible() and w.b_ocr_doc.isVisible()  # a faixa passa a falar do outro PDF
    assert ate(lambda: not g.leitor.ativo, 40) and g.sujo and not o.sujo and not any(g.aba.acervo.falta_ler(x) for x in g.aba.estado.pags) and all(o.aba.acervo.falta_ler(x) for x in o.aba.estado.pags); w.close()


def test_montagem_do_formulario_so_no_lado_em_uso(p):
    a, b = p.guias[:2]; p._montagem(); assert a.campos.isVisible(); clicar(p, b); assert ate(lambda: not a.campos.isVisible()) and not b.campos.isVisible() and not p.b_form.isChecked() and a.vista.montando; clicar(p, a); assert ate(lambda: a.campos.isVisible()) and p.b_form.isChecked()


# ================================================================ fechar, separar e trocar
@LADOS
def test_fechar_um_deixa_o_outro_na_janela(p, k):
    g, o = usar(p, k); p.fechar_guia(k); esperar(50); assert p.guia is o and a_mostra(p) == [o.nome[0]] and not o.par and len(p.guias) == 2 and o.vista.width() > 1200 and p.abas.tabIcon(0).isNull(); clicar(p, o); p._zoom(1.1)


@LADOS
def test_fechar_o_que_nao_esta_em_uso(p, k):
    g, o = usar(p, k); p.fechar_guia(1 - k); esperar(50); assert p.guia is g and a_mostra(p) == [g.nome[0]] and not g.par


def test_fechar_com_edicao_pergunta(p, caixas):
    vistas, resp = caixas; g, o = usar(p, 1); p._excluir([0]); clicar(p, o); resp["botao"] = "Cancelar"; p.fechar_guia(1); assert len(vistas) == 1 and "b.pdf" in vistas[0] and len(p.guias) == 3 and a_mostra(p) == ["a", "b"] and p.guia is g
    clicar(p, o); resp["botao"] = "Não salvar"; p.fechar_guia(1); esperar(30); assert nomes(p) == ["a", "c"] and p.guia is o and a_mostra(p) == ["a"]


def test_fechar_a_terceira_e_o_ultimo(p):
    p.abas.setCurrentIndex(2); p.fechar_guia(2); assert a_mostra(p) == ["a", "b"]; p.fechar_guia(0); p.fechar_guia(0); assert not p.guias and p.pilha.currentWidget() is p.inicio


def test_separar_e_trocar(p):
    a, b = p.guias[:2]; p._moveu_divisoria(); p.lados.setSizes([800, 400]); p._moveu_divisoria(); f = a.par.fracao; assert f > .6; larg = a.vista.width()
    p._trocar_lados(a.par); esperar(30); assert nomes(p) == ["b", "a", "c"] and p.guia is a and a.vista.mapTo(p, QPoint()).x() > b.vista.mapTo(p, QPoint()).x() and abs(a.par.fracao - (1 - f)) < .01 and abs(a.vista.width() - larg) < 12
    p._separar(a.par); assert a_mostra(p) == ["a"] and not a.par and not b.par and a.vista.width() > 1200; p.abas.setCurrentIndex(0); assert a_mostra(p) == ["b"]


def test_dois_cliques_na_barra_dividem_ao_meio(p, tmp_path):
    a, b = p.guias[:2]; barra = p.lados.handle(1)
    for empilhado in (False, True):
        p._empilhar(a.par, empilhado); esperar(30); p.lados.setSizes([800, 300]); p._moveu_divisoria(); assert a.par.fracao > .6
        c = barra.rect().center(); QTest.mouseClick(barra, Qt.LeftButton, Qt.NoModifier, c); assert a.par.fracao > .6  # um clique só não mexe
        QTest.mouseDClick(barra, Qt.LeftButton, Qt.NoModifier, c); esperar(30); x, y = p.lados.sizes(); assert a.par.fracao == .5 and abs(x - y) <= 2
    QTest.mousePress(barra, Qt.LeftButton, Qt.NoModifier, c); QTest.mouseMove(barra, c + QPoint(0, 60)); QTest.mouseRelease(barra, Qt.LeftButton, Qt.NoModifier, c); assert barra._parada is False
    p.lados.setSizes([500, 200]); p._moveu_divisoria(); QTest.mouseDClick(barra, Qt.LeftButton, Qt.NoModifier, c); p.close()
    assert json.loads((tmp_path / "dados" / "sessao.json").read_text("utf-8"))["pares"][0][2] == .5


def test_botao_do_rodape_volta_a_um_pdf(p):
    a, b, c = p.guias; assert p.b_separar.isVisible() and "separar" in p.abas.tabToolTip(0)
    p.abas.setCurrentIndex(2); assert not p.b_separar.isVisible(); p.abas.setCurrentIndex(1); assert p.b_separar.isVisible()
    p.resize(880, 800); esperar(20); assert not p.b_separar.isVisible(); p.resize(1300, 800); esperar(20); assert p.b_separar.isVisible()
    QTest.mouseClick(p.b_separar, Qt.LeftButton); esperar(20); assert a_mostra(p) == ["b"] and not a.par and not b.par and not p.b_separar.isVisible() and nomes(p) == ["a", "b", "c"] and "separar" not in p.abas.tabToolTip(1)
    p._nos_dois_lados(b); esperar(30); v = p.vista; v.pagina_da_volta = lambda: 3; p._empilhar(b.par, True); v.ir_para(1); esperar(30); assert p.b_voltar.isVisible() and p.b_separar.isVisible(); p.resize(780, 700); esperar(30); assert p.b_voltar.isVisible() and not p.b_separar.isVisible(); del v.pagina_da_volta; v.ir_para(2); esperar(30); assert p.b_separar.isVisible(); p.resize(1300, 800); esperar(20); assert p.b_separar.isVisible(); p.b_separar.click(); esperar(20); assert nomes(p) == ["a", "b", "c"] and not p.b_separar.isVisible()


DO_PAR, DE_FORA = ["Rolar juntos", "Comparar", "Separar", "Trocar os lados", "Pôr um em cima do outro", "Fechar"], ["Abrir lado a lado", "Comparar com a aba atual", "Este PDF nos dois lados", "Fechar"]


def itens(m): return [x.text() for x in m.actions() if not x.isSeparator()]


def test_menu_da_aba(p):
    def menu(g): m = QMenu(p); p._itens_aba(m, g); return m
    def escolher(g, t): m = menu(g); next(x for x in m.actions() if x.text() == t).trigger()
    a, b, c = p.guias; assert itens(menu(a)) == itens(menu(b)) == DO_PAR and itens(menu(c)) == DE_FORA
    menu(c).actions()[0].trigger(); esperar(80); assert nomes(p) == ["a", "c", "b"] and a_mostra(p) == ["a", "c"] and not b.par and p.guia is a  # troca o par de quem está em uso
    escolher(a, "Separar"); m = menu(a); s = m.actions()[0].menu(); assert s.title() == "Abrir lado a lado com" and itens(s) == ["c.pdf", "b.pdf"]; s.actions()[1].trigger(); esperar(50); assert nomes(p) == ["a", "b", "c"] and a_mostra(p) == ["a", "b"]
    menu(c).actions()[-1].trigger(); menu(b).actions()[-1].trigger(); assert nomes(p) == ["a"] and itens(menu(a)) == DE_FORA[2:]


def test_dois_pares(p, tmp_path):
    p.abrir_arquivo(str(pdf(tmp_path / "d.pdf"))); p._abrir_lado_a_lado(p.guias[2]); esperar(60); assert nomes(p) == ["a", "b", "d", "c"] and a_mostra(p) == ["d", "c"]; p.abas.setCurrentIndex(1); assert a_mostra(p) == ["a", "b"]; p.abas.setCurrentIndex(3); assert a_mostra(p) == ["d", "c"]


def arrastar_aba(w, de, para):
    """Arrasta a aba até passar do centro da outra."""
    from PySide6.QtGui import QMouseEvent
    t = w.abas; a, b = t.tabRect(de).center(), t.tabRect(para).center(); b = QPoint(b.x() + (20 if para > de else -20), a.y()); QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, a)
    for n in range(1, 31):
        q = QPointF(a.x() + (b.x() - a.x()) * n / 30, a.y()); QGuiApplication.sendEvent(t, QMouseEvent(QEvent.MouseMove, q, t.mapToGlobal(q), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)); esperar(3)
    QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, b); esperar(350)


@pytest.mark.parametrize("de,para,fica", ((0, 1, "bac"), (1, 0, "bac"), (2, 0, "cab"), (0, 2, "cab"), (1, 2, "cab"), (2, 1, "abc")))
def test_arrastar_abas(p, de, para, fica):
    """O par nunca se separa ao arrastar: a outra aba acompanha, e a ordem das abas é a dos lados."""
    par = p.guias[0].par; arrastar_aba(p, de, para); assert "".join(nomes(p)) == fica and [p.abas.tabText(i)[0] for i in range(3)] == list(fica) and [g.nome[0] for g in par.guias] == [x for x in fica if x != "c"]
    p.abas.setCurrentIndex(p.guias.index(par.guias[0])); esperar(30); x = [g.vista.mapTo(p, QPoint()).x() for g in par.guias]; assert x[0] < x[1] and sorted(a_mostra(p)) == ["a", "b"]


# ================================================================ janela e sessão
def test_janela_estreita(p):
    a, b = p.guias[:2]; clicar(p, b); p.resize(899, 800); esperar(30); assert a_mostra(p) == ["b"] and b.vista.width() > 800 and b.par; p.resize(900, 800); esperar(30); assert a_mostra(p) == ["a", "b"] and p.guia is b
    p.resize(700, 800); esperar(20); assert p.width() == 700; p._abrir_lado_a_lado(p.guias[2]); assert a_mostra(p) == ["b"] and "Alargue" in p.recado.text(); p.resize(1200, 800); esperar(80); assert a_mostra(p) == ["b", "c"]


def test_tela_cheia(p):
    a, b = p.guias[:2]; clicar(p, b); p._tela_cheia(True); esperar(50); assert p.lendo and a_mostra(p) == ["a", "b"]; clicar(p, a); assert p.guia is a and p.lendo; QTest.keyClick(a.vista, Qt.Key_Escape); esperar(50); assert not p.lendo and a_mostra(p) == ["a", "b"] and a.par is b.par


@LADOS
def test_volta_ao_abrir_o_app(p, k, tmp_path):
    usar(p, k); p.lados.setSizes([500, 795]); p._moveu_divisoria(); f = p.guia.par.fracao; p.guias[1].vista.ir_para(2); y = p.guias[1].vista.atual; p.close()
    w = janela(tmp_path / "dados"); assert w.preparar() and w.abas.accessibleTabName(0) == "a.pdf. Lado a lado com b.pdf"; w.restaurar_sessao(); assert not w.guias[1 - k].widget and w.guia is w.guias[k] and w._dividida()  # o outro é lido depois
    assert ate(lambda: a_mostra(w) == ["a", "b"]); esperar(60); assert w.guia is w.guias[k] and abs(w.guia.par.fracao - f) < .001 and abs(w.lados.sizes()[0] - 500) < 12 and w.guias[1].vista.atual == y and not w.guias[2].aba; clicar(w, w.guias[1 - k]); assert w.guia is w.guias[1 - k]; w.close()


def test_abrir_um_arquivo_nao_le_o_par(p, tmp_path):
    p.close(); w = janela(tmp_path / "dados"); w.restaurar_sessao([str(pdf(tmp_path / "e.pdf"))]); esperar(60); assert w.aba.nome == "e.pdf" and a_mostra(w) == ["e"] and [bool(g.aba) for g in w.guias] == [False] * 3 + [True] and w.guias[0].par; w.close()


def test_um_dos_dois_sumiu(p, tmp_path):
    import shutil
    pasta = p.guias[1].pasta; p.close(); shutil.rmtree(pasta); w = janela(tmp_path / "dados"); w.restaurar_sessao(); esperar(60); assert nomes(w) == ["a", "c"] and a_mostra(w) == ["a"] and not w.guia.par; w.close()


def test_senha_recusada_abre_so_o_outro(app, tmp_path, monkeypatch):
    s = Sessao(tmp_path / "dados"); ids = []
    for n, senha in (("a", None), ("b", "xyz")): a = Aba.nova(s.abas_dir, pdf(tmp_path / f"{n}.pdf", senha=senha), senha); ids.append(a.pasta.name); a.fechar(False)
    s.salvar_abas(ids, 0, [[*ids, .5]]); pedidos = []; w = janela(tmp_path / "dados"); monkeypatch.setattr(w, "_pedir_senha", lambda *k: pedidos.append(k)); w.restaurar_sessao(); esperar(100); assert len(pedidos) == 1 and a_mostra(w) == ["a"] and w.vista.width() > 1200 and not w.guia.par and len(w.guias) == 2
    monkeypatch.setattr(w, "_pedir_senha", lambda *k: "xyz"); w._abrir_lado_a_lado(w.guias[1]); esperar(100); assert a_mostra(w) == ["a", "b"]; w.close()


@pytest.mark.parametrize("pares", (5, "x", [5], [["a"]], [[1, 2, 3]], [["nada", "outro", .5]], [["A", "B", .5, 1, 2]], [["A", "B", "x"]], [["A", "B", 7]], [["A", "B", .5], ["B", "C", .5]], [["C", "A", .3]]))
def test_registro_estranho(p, tmp_path, pares):
    ids = [Path(g.pasta).name for g in p.guias]; p.close(); f = tmp_path / "dados" / "sessao.json"; d = json.loads(f.read_text("utf-8"))
    d["pares"] = [[dict(zip("ABC", ids)).get(y, y) if isinstance(y, str) else y for y in x] if isinstance(x, list) else x for x in pares] if isinstance(pares, list) else pares; f.write_text(json.dumps(d), "utf-8")
    w = janela(tmp_path / "dados"); w.restaurar_sessao(); esperar(80); assert sorted(nomes(w)) == ["a", "b", "c"]; ps = {g.par for g in w.guias if g.par}; assert len(ps) == (pares not in (5, "x") and len(pares[0]) == 3 if isinstance(pares, list) and isinstance(pares[0], list) and str(pares[0][0]) in "ABC" and pares[0][2] != "x" else 0)
    for x in ps: i, j = (w.guias.index(g) for g in x.guias); assert j == i + 1 and .1 <= x.fracao <= .9
    w.close()


def test_sessao_da_versao_anterior(p, tmp_path):
    p.close(); f = tmp_path / "dados" / "sessao.json"; d = json.loads(f.read_text("utf-8")); assert d.pop("pares"); f.write_text(json.dumps(d), "utf-8"); w = janela(tmp_path / "dados"); w.restaurar_sessao(); esperar(40); assert a_mostra(w) == ["a"] and len(w.guias) == 3; w.close()


def test_barra_horizontal_nao_aparece_a_toa(p):
    """O arredondamento fazia a barra aparecer, sem ter o que rolar, em uma de cada dez larguras."""
    p._painel(); vistas = set()
    for x in range(900, 1300, 21):
        p.resize(x, 800); esperar(8); vistas |= {g.vista.horizontalScrollBar().isVisible() for g in p.guias[:2]}
    assert vistas == {False}; p._zoom(4); esperar(20); assert p.vista.horizontalScrollBar().isVisible(); p.vista.ajustar("largura"); assert not p.vista.horizontalScrollBar().isVisible()


# ================================================================ achados da revisão de 29/12/2026
@LADOS
def test_painel_do_lado_de_antes_nao_age_no_outro_pdf(p, k):
    """Até o gesto terminar, o painel que está na tela ainda é do outro lado: excluir ou mover ali mexia no PDF errado."""
    p._painel(); g, o = p.guias[k], p.guias[1 - k]; clicar(p, g); p._assentar_lados(); esperar(20); clicar(p, o); assert g.painel.isVisible() and p.guia is o
    q = g.painel.mapTo(p, g.painel.rect().center()); w = p.childAt(q); assert w is g.widget  # o clique passa pelo painel
    QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, w.mapFrom(p, q)); assert p.guia is g and not o.sujo; p._assentar_lados(); assert g.painel.isVisible() and p.childAt(q) is not g.widget  # e volta a usar o lado dele


def test_fechar_o_app_logo_depois_de_mover_a_divisoria(p, tmp_path):
    p._moveu_divisoria(); p.close(); esperar(700); assert len(json.loads((tmp_path / "dados" / "sessao.json").read_text("utf-8"))["abas"]) == 3


def test_sair_antes_de_o_outro_ser_lido(p, tmp_path):
    p.close(); w = janela(tmp_path / "dados"); w.restaurar_sessao(); w.abas.setCurrentIndex(2); esperar(100); assert not w.guias[1].widget and a_mostra(w) == ["c"]  # nem lê, nem pede a senha
    w.abas.setCurrentIndex(0); assert ate(lambda: a_mostra(w) == ["a", "b"]); w.close()


@pytest.mark.parametrize("fracao", (.1, .9))
def test_painel_deixa_lugar_para_a_pagina(p, fracao):
    p.resize(910, 800); par = p.guias[0].par; par.fracao = fracao; p._dividir_tela(par); esperar(20); antes = p.lados.sizes(); p._painel(); esperar(30)
    for g in (p.guias[0], p.guias[1]): clicar(p, g); p._assentar_lados(); esperar(30); assert g.vista.width() >= 195 and p.guias[1 - p.guias.index(g)].vista.width() >= 195 and p.width() == 910
    p._painel(); esperar(30); assert p.lados.sizes() == antes and par.fracao == fracao


def test_clicar_na_aba_troca_o_painel_na_hora(p):
    p._painel(); QTest.mouseClick(p.abas, Qt.LeftButton, Qt.NoModifier, p.abas.tabRect(1).center() - QPoint(15, 0)); esperar(10); assert p.guia is p.guias[1] and p.guias[1].painel.isVisible()


def test_menu_da_aba_pelo_teclado(p, monkeypatch):
    from editor import janela_lados
    vistos = []
    class Menu(QMenu):
        def exec(self, *_): vistos.append(itens(self))
    monkeypatch.setattr(janela_lados, "QMenu", Menu); r = p.abas.rect().center()
    for i in (0, 2): p.abas.setCurrentIndex(i); QApplication.sendEvent(p.abas, QContextMenuEvent(QContextMenuEvent.Keyboard, r, p.abas.mapToGlobal(r)))
    assert vistos == [DO_PAR, ["Abrir lado a lado com", "Comparar com", *DE_FORA[2:]]]


def test_nome_e_edicao_para_leitor_de_tela(p, tmp_path, monkeypatch):
    n = tmp_path / "novo.pdf"; monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: (str(n), "")); p.salvar_como(); assert "novo.pdf" in p.abas.tabToolTip(1) and p.abas.accessibleTabName(1) == "b.pdf. Lado a lado com novo.pdf"
    p._excluir([0]); assert p.abas.accessibleTabName(0) == "novo.pdf. Lado a lado com b.pdf. Há edições que não estão no arquivo original." and p.guias[1].vista.accessibleName() == "b.pdf"


def test_esc_fecha_a_previa_do_outro_lado(p, tmp_path):
    """Em tela cheia, com o mouse parado em um link do outro PDF, Esc saía da tela cheia e deixava a prévia."""
    from test_leitura import SETE, artigo, parar
    p.abrir_arquivo(str(artigo(tmp_path / "x.pdf"))); x = p.guia; p._abrir_lado_a_lado(p.guias[0]); esperar(60); o = x.par.outra(x); clicar(p, o); p._tela_cheia(True); esperar(50); assert parar(x.vista, SETE) and p.guia is o
    QTest.keyClick(o.vista, Qt.Key_Escape); assert x.vista.cartao.isHidden() and p.lendo; QTest.keyClick(o.vista, Qt.Key_Escape); assert not p.lendo


@pytest.mark.parametrize("fechada", (0, 1))
def test_fechar_do_par_com_outra_aba_na_tela(p, fechada):
    p.abas.setCurrentIndex(2); p.fechar_guia(fechada); QApplication.sendPostedEvents(None, QEvent.DeferredDelete); fica = "ba"[fechada]; assert a_mostra(p) == ["c"]; p.abas.setCurrentIndex(0); assert a_mostra(p) == [fica]; p._abrir_lado_a_lado(p.guias[1]); esperar(30); assert a_mostra(p) == [fica, "c"]


def test_zoom_com_a_roda_no_outro_lado(p):
    a, b = p.guias[:2]; antes, z = a.vista.zoom, p.zoom.text(); vp = b.vista.viewport(); c = QPointF(vp.rect().center()); QApplication.sendEvent(vp, QWheelEvent(c, vp.mapToGlobal(c), QPoint(), QPoint(0, 240), Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase, False)); assert p.guia is a and a.vista.zoom == antes and p.zoom.text() == z and b.vista.ajuste == "livre"


def test_trocar_de_lado_nao_move_a_pagina(p):
    p._painel(); par = p.guias[:2]
    for g in par: g.vista.ir_para(2, 200.)
    antes = [g.vista.guardar_posicao() for g in par]
    for _ in range(5):
        for g in reversed(par): clicar(p, g); p._assentar_lados(); esperar(5)
    assert all(x["pag"] == y["pag"] and abs(x["dy"] - y["dy"]) < 5 for x, y in zip(antes, (g.vista.guardar_posicao() for g in par)))
