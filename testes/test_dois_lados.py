"""O mesmo PDF nos dois lados, rolar juntos e arrastar a aba para dividir a tela."""
import json
from pathlib import Path

import pymupdf, pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox
from editor import janela_arquivos
from editor.sessao import Sessao
from test_lados import LADOS, a_mostra, caixas, clicar, itens, janela, nomes, pdf, usar
from test_tela import arrastar, ate, esperar, objs, tela


@pytest.fixture
def w(app, tmp_path):
    """a (8 páginas), b (5) e c (20), cada um sozinho, com a em uso."""
    w = janela(tmp_path / "dados")
    for n, k in (("a", 8), ("b", 5), ("c", 20)): w.abrir_arquivo(str(pdf(tmp_path / f"{n}.pdf", k)))
    w.abas.setCurrentIndex(0); esperar(60); yield w
    if w.guias: w.close()


@pytest.fixture
def m(w):
    """O PDF a nos dois lados."""
    w._nos_dois_lados(w.guia); esperar(100); return w


def menu(w, g): q = QMenu(w); w._itens_aba(q, g); return q
def acao(w, g, texto): return next(x for x in menu(w, g).actions() if x.text() == texto)
def escolher(w, g, texto): q = menu(w, g); next(x for x in q.actions() if x.text() == texto).trigger(); esperar(80)


def rodar(v, passos):
    vp = v.viewport(); c = QPointF(vp.rect().center()); QApplication.sendEvent(vp, QWheelEvent(c, vp.mapToGlobal(c), QPoint(), QPoint(0, -120 * passos), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)); esperar(10)


# ================================================================ o mesmo PDF nos dois lados
def test_abre_pelo_menu_na_mesma_pagina(w):
    g = w.guia; g.vista.ir_para(3); assert itens(menu(w, g)) == ["Abrir lado a lado com", "Comparar com", "Este PDF nos dois lados", "Fechar"] and itens(menu(w, w.guias[1])) == ["Abrir lado a lado", "Comparar com a aba atual", "Este PDF nos dois lados", "Fechar"]
    escolher(w, g, "Este PDF nos dois lados"); o = w.guias[1]; assert nomes(w) == ["a", "a", "b", "c"] and w.guia is g and o.aba is g.aba and g.par.mesmo and o.vista.isVisible() and g.vista.isVisible() and o.vista.atual == 3
    assert "Este PDF nos dois lados" in w.abas.tabToolTip(1) and w.abas.accessibleTabName(0) == "a.pdf. Este PDF nos dois lados" and itens(menu(w, o)) == ["Rolar juntos", "Separar", "Trocar os lados", "Pôr um em cima do outro", "Fechar"]


def test_unico_pdf_aberto_e_aba_que_nao_esta_em_uso(w):
    escolher(w, w.guias[2], "Este PDF nos dois lados"); assert nomes(w) == ["a", "b", "c", "c"] and a_mostra(w) == ["c", "c"] and w.aba.nome == "c.pdf"
    for _ in range(4): w.fechar_guia(0)
    assert not w.guias


@LADOS
def test_editar_em_um_aparece_no_outro(m, k):
    g, o = usar(m, k); a = g.aba; m._ferramenta("grifo"); arrastar(g.vista, tela(g.vista, 0, 62, 96), tela(g.vista, 0, 220, 96)); assert len(a.estado.objs) == 1
    x = objs(m)[0]; assert o.vista.objeto_em(o.vista.itens[0], QPointF(100, 95))["id"] == x["id"] and g.sujo and o.sujo and all(m.abas.tabText(i).startswith("●") for i in (0, 1))
    clicar(m, o); assert m.b_desf.isEnabled(); m.desfazer(); assert not objs(m); m.refazer(); assert len(objs(m)) == 1; clicar(m, o, 100, 95); assert o.vista.sel == [x["id"]] and not g.vista.sel; o.vista.apagar_selecao(); assert not objs(m) and not g.vista.objeto_em(g.vista.itens[0], QPointF(100, 95))
    clicar(m, g); m.desfazer(); assert len(objs(m)) == 1  # um histórico só


@LADOS
def test_paginas_mudam_nos_dois(m, k):
    g, o = usar(m, k); o.vista.ir_para(5); uid = o.vista.itens[5].pag.uid; m._excluir([0, 1]); assert len(g.vista.itens) == len(o.vista.itens) == 6 and o.vista.itens[o.vista.atual].pag.uid == uid  # continua na página em que estava
    m._girar([0], 90); assert g.vista.itens[0].pag.rot == o.vista.itens[0].pag.rot == 90; m._excluir([1, 2, 3, 4, 5]); assert o.vista.atual == 0 and len(o.vista.itens) == 1; m.desfazer(); m.desfazer(); m.desfazer(); assert len(o.vista.itens) == len(g.vista.itens) == 8


@LADOS
def test_pagina_e_zoom_sao_de_cada_lado(m, k):
    g, o = usar(m, k); z = o.vista.zoom; m._zoom(1.5); m.pg.setValue(6); assert g.vista.atual == 5 and o.vista.atual == 0 and o.vista.zoom == z and m.pg.value() == 6; clicar(m, o); assert m.pg.value() == 1


@LADOS
def test_salvar_grava_uma_vez(m, k, tmp_path, monkeypatch):
    g, o = usar(m, k); vezes = []; fn = type(g.aba).salvar; monkeypatch.setattr(type(g.aba), "salvar", lambda a, p: (vezes.append(p), fn(a, p))); m._excluir([0]); m.salvar(); assert len(vezes) == 1 and not g.sujo and not o.sujo and pymupdf.open(g.caminho).page_count == 7
    n = tmp_path / "novo.pdf"; monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: (str(n), "")); assert m.salvar_como(); assert [x.nome for x in m.guias[:2]] == ["novo.pdf"] * 2 and m.abas.tabText(1 - k) == "novo.pdf"
    assert m.salvar_como()  # por cima dele mesmo: o outro lado não é "outra aba"


@LADOS
def test_fechar_um_lado_nao_pergunta_nem_perde(m, k, caixas):
    vistas, resp = caixas; g, o = usar(m, k); m._excluir([0]); pasta = g.pasta; m.fechar_guia(k); QApplication.sendPostedEvents(None, QEvent.DeferredDelete); esperar(30); assert not vistas and nomes(m) == ["a", "b", "c"] and m.guia is o and not o.par and o.sujo and Path(pasta).exists() and a_mostra(m) == ["a"]
    m._excluir([0]); m.desfazer(); m.desfazer(); assert len(o.vista.itens) == 8; m._excluir([0]); resp["botao"] = "Cancelar"; m.fechar_guia(0); assert len(vistas) == 1 and len(m.guias) == 3; resp["botao"] = "Não salvar"; m.fechar_guia(0); assert nomes(m) == ["b", "c"] and not Path(pasta).exists()


@LADOS
def test_separar_fecha_a_outra_vista(m, k):
    g, o = usar(m, k); escolher(m, g, "Separar"); assert nomes(m) == ["a", "b", "c"] and m.guia is g and not g.par and g.vista.isVisible() and g.vista.width() > 1200


def test_juntar_com_outro_pdf_fecha_a_segunda_vista(m):
    g = m.guia; escolher(m, m.guias[2], "Abrir lado a lado"); assert nomes(m) == ["a", "b", "c"] and a_mostra(m) == ["a", "b"] and m.guia is g and not g.par.mesmo
    m.abas.setCurrentIndex(2); escolher(m, m.guia, "Este PDF nos dois lados"); s = menu(m, m.guias[0]); m.abas.setCurrentIndex(0); m._separar(m.guia.par); assert itens(menu(m, m.guia).actions()[0].menu()) == ["b.pdf", "c.pdf"]  # c aparece uma vez só


@LADOS
def test_anonimizar_troca_o_conteudo_dos_dois(m, k, tmp_path, monkeypatch):
    g, o = usar(m, k); o.vista.ir_para(4); n = tmp_path / "anon.pdf"; monkeypatch.setattr(m, "_confirmar_anon", lambda *_: "copia"); monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: (str(n), "")); pasta = g.pasta
    m._ferramenta("anon"); arrastar(g.vista, tela(g.vista, 0, 62, 96), tela(g.vista, 0, 220, 96)); assert m.salvar(); assert ate(lambda: all(x.vista and x.vista.isVisible() for x in (g, o))); esperar(50)
    assert g.aba is o.aba and g.aba.nome == "anon.pdf" and not Path(pasta).exists() and all("pagina 1" not in "".join(c.c for c in x.aba.acervo.letras(x.vista.itens[0].pag)) for x in (g, o)) and o.vista.atual == 4 and m.guia is g and g.par is o.par
    m._excluir([1]); assert len(o.vista.itens) == 7


@LADOS
def test_reconhecer_texto_com_um_lado_fechado_no_meio(app, tmp_path, k):
    import test_ocr
    if test_ocr.ocr.motivo_indisponivel(): pytest.skip("sem OCR")
    w = janela(tmp_path / "dados"); d = pymupdf.open(); [test_ocr.folha(d) for _ in range(3)]; c = tmp_path / "f.pdf"; d.save(str(c)); d.close(); w.abrir_arquivo(str(c)); w._nos_dois_lados(w.guia); esperar(100); g, o = usar(w, k)
    assert g.leitor is o.leitor and ate(lambda: w.faixa_ocr.isVisible() and w.faixa_ocr.isEnabled()); w.b_ocr_doc.click(); clicar(w, o); assert ate(lambda: not w._assenta.isActive()) and w.p_ocr.isVisible(); w.fechar_guia(k); assert ate(lambda: not o.leitor.ativo, 40)
    assert not any(o.aba.acervo.falta_ler(x) for x in o.aba.estado.pags) and o.sujo and o.vista.itens; w.close()


@LADOS
def test_volta_ao_abrir_o_app(m, k, tmp_path):
    g, o = usar(m, k); m._excluir([7]); m._zoom(1.4); m.guias[0].vista.ir_para(2); m.guias[1].vista.ir_para(6); z = [x.vista.zoom for x in m.guias[:2]]; m.close(); d = json.loads((tmp_path / "dados" / "sessao.json").read_text("utf-8")); assert len(d["abas"]) == 3  # a versão anterior não pode abrir a mesma pasta duas vezes
    w = janela(tmp_path / "dados"); assert w.preparar() and nomes(w) == ["a", "a", "b", "c"]; w.restaurar_sessao(); assert ate(lambda: a_mostra(w) == ["a", "a"]); esperar(80); g, o = w.guias[:2]; assert g.aba is o.aba and w.guia is w.guias[k] and [x.vista.atual for x in (g, o)] == [2, 6] and len(g.vista.itens) == 7 and g.sujo
    assert all(abs(x.vista.zoom - y) < .02 for x, y in zip((g, o), z)); w.close()


@pytest.mark.parametrize("dois", (False, True))
def test_fechar_logo_ao_abrir_nao_perde_a_pagina(w, tmp_path, dois):
    if dois: w._nos_dois_lados(w.guia); esperar(60); w.guias[1].vista.ir_para(5)
    w.guias[0].vista.ir_para(2); w.close()
    for _ in range(2): n = janela(tmp_path / "dados"); n.restaurar_sessao(); n.close()  # antes de a página ir para o lugar
    n = janela(tmp_path / "dados"); n.restaurar_sessao(); assert ate(lambda: len(a_mostra(n)) == 1 + dois); esperar(60); assert [g.vista.atual for g in n.guias[:1 + dois]] == [2, 5][:1 + dois]; n.close()


def test_texto_e_formulario_abertos_ao_trocar(app, tmp_path, formulario):
    w = janela(tmp_path / "dados"); w.abrir_arquivo(str(formulario)); w._nos_dois_lados(w.guia); esperar(100); g, o = w.guias; clicar(w, g, 120, 60); QTest.keyClicks(w.focusWidget(), "Ana"); clicar(w, o, 120, 60); esperar(30); assert list(g.aba.estado.forms.values()) == ["Ana"] and w.focusWidget().text() == "Ana"  # o outro lado já abre com o que foi escrito
    w.close()


def test_livro_grande_nos_dois_lados(app, tmp_path):
    import time
    w = janela(tmp_path / "dados"); w.abrir_arquivo(str(pdf(tmp_path / "g.pdf", 1000))); w._nos_dois_lados(w.guia); esperar(300); w._rolar_juntos(w.guia.par, True); t = time.time(); w._excluir([3]); assert time.time() - t < 1; t = time.time(); [rodar(w.vista, 3) for _ in range(20)]; assert (time.time() - t) / 20 < .1; w.close()


def test_senha_pede_uma_vez(app, tmp_path, monkeypatch):
    w = janela(tmp_path / "dados"); n = []; monkeypatch.setattr(type(w), "_pedir_senha", lambda *k: (n.append(1), "xyz")[1]); w.abrir_arquivo(str(pdf(tmp_path / "s.pdf", 4, "xyz"))); w._nos_dois_lados(w.guia); esperar(60); w.close(); n.clear(); w = janela(tmp_path / "dados"); w.restaurar_sessao(); assert ate(lambda: len(a_mostra(w)) == 2) and len(n) == 1; w.close()


def test_volta_com_outra_aba_a_mostra(m, tmp_path):
    m.guias[1].vista.ir_para(5); m.abas.setCurrentIndex(3); m.close(); w = janela(tmp_path / "dados"); w.restaurar_sessao(); esperar(60); assert a_mostra(w) == ["c"] and not w.guias[0].aba; w._gravar_sessao(); w.close()  # gravar sem ter lido o par não perde as páginas
    w = janela(tmp_path / "dados"); w.restaurar_sessao(); w.abas.setCurrentIndex(0); assert ate(lambda: a_mostra(w) == ["a", "a"]); esperar(60); assert w.guias[1].vista.atual == 5; w.close()


def test_abrir_o_arquivo_que_ja_esta_nos_dois(m, tmp_path):
    clicar(m, m.guias[1]); m.abrir_arquivo(str(tmp_path / "a.pdf")); assert m.guia is m.guias[1] and len(m.guias) == 4; m.abas.setCurrentIndex(3); m.abrir_arquivo(str(tmp_path / "a.pdf")); assert m.aba.nome == "a.pdf"


@pytest.mark.parametrize("resto", (5, {"visoes": 3}, {"visoes": [1, 2], "uso": "x"}, {"visoes": [None, {}], "empilhado": "sim"}, {"uso": 9}))
def test_registro_estranho(m, tmp_path, resto):
    m.close(); f = tmp_path / "dados" / "sessao.json"; d = json.loads(f.read_text("utf-8")); d["pares"][0][3] = resto; f.write_text(json.dumps(d), "utf-8"); w = janela(tmp_path / "dados"); w.restaurar_sessao(); assert ate(lambda: a_mostra(w) == ["a", "a"]) and not w.guia.par.empilhado; w.close()


# ================================================================ rolar juntos
@pytest.fixture
def r(w):
    """a (8 páginas) e c (20) lado a lado, com c uma página e meia à frente, rolando juntos."""
    w._abrir_lado_a_lado(w.guias[2]); esperar(100); w.guias[1].vista.rolar_ate(1.5); assert not acao(w, w.guia, "Rolar juntos").isChecked(); escolher(w, w.guia, "Rolar juntos"); assert acao(w, w.guia, "Rolar juntos").isChecked(); return w


dif = lambda w: w.guias[1].vista.posicao() - w.guias[0].vista.posicao()


def test_posicao_e_rolar_ate_sao_inversas(w):
    v = w.guia.vista
    for modo in ("continuo", "unica"):
        w._modo(modo)
        for t in (0, .3, 1, 2.5, 6): v.rolar_ate(t); assert abs(v.posicao() - t) < .01 or modo == "unica" and int(v.posicao()) == int(t)
        v.rolar_ate(99); assert v.atual == 7; v.rolar_ate(-3); assert v.atual == 0 and v.verticalScrollBar().value() == 0


def test_comeca_desligado_e_desliga(w):
    w._abrir_lado_a_lado(w.guias[2]); esperar(80); a, c = w.guias[:2]; rodar(a.vista, 5); assert a.vista.posicao() > .3 and c.vista.verticalScrollBar().value() == 0
    escolher(w, a, "Rolar juntos"); rodar(a.vista, 3); assert c.vista.verticalScrollBar().value() > 0; y = c.vista.posicao(); escolher(w, a, "Rolar juntos"); rodar(a.vista, 3); assert c.vista.posicao() == y


@LADOS
def test_mantem_a_diferenca(r, k):
    g, o = r.guias[k], r.guias[1 - k]
    for n in (4, 7, -3): rodar(g.vista, n); assert abs(dif(r) - 1.5) < .01
    usar(r, k); r.pg.setValue(5); assert g.vista.atual == 4 and abs(dif(r) - 1.5) < .02; o.vista.rolar_ate(3); assert abs(dif(r) - 1.5) < .01


def test_o_mais_curto_espera_no_fim(r):
    a, c = r.guias[:2]; c.vista.rolar_ate(15); fim = a.vista.verticalScrollBar(); assert fim.value() == fim.maximum() and abs(c.vista.posicao() - 15) < .01  # o mais longo segue
    c.vista.rolar_ate(4.5); assert abs(dif(r) - 1.5) < .01; a.vista.rolar_ate(0); assert abs(dif(r) - 1.5) < .01


@LADOS
def test_zoom_e_largura_nao_puxam_o_outro(r, k):
    g, o = usar(r, k); r.guias[0].vista.rolar_ate(2); y = o.vista.posicao(); r._zoom(2); r._zoom(1.3); assert o.vista.posicao() == y; d = dif(r); rodar(g.vista, 1); assert abs(dif(r) - d) < .01  # e ninguém pula na rolagem seguinte
    y = o.vista.posicao(); z = o.vista.zoom; g.vista.ajustar("largura"); r._painel(); esperar(30); r.resize(1100, 800); esperar(30); assert abs(o.vista.posicao() - y) < .02; r.guias[1].vista.rolar_ate(15); a = r.guias[0].vista; r.resize(1300, 800); esperar(30); assert abs(r.guias[1].vista.posicao() - 15) < .02  # nem com o mais curto parado no fim


def test_rolar_juntos_o_mesmo_pdf_e_paginas_novas(m):
    a, b = m.guias[:2]; b.vista.rolar_ate(4); m._rolar_juntos(a.par, True); m._excluir([0]); assert abs(dif(m) - 4) < .02 or abs(dif(m) - 3) < .02; d = dif(m); rodar(a.vista, 2); assert abs(dif(m) - d) < .02


def test_uma_pagina_por_vez(r):
    r._modo("unica"); a, c = r.guias[:2]; d = round(r.guia.par.juntos); r.pg.setValue(4); assert a.vista.atual == 3 and c.vista.atual == 3 + d; clicar(r, c); r.pg.setValue(20); assert c.vista.atual == 19 and a.vista.atual == 7


def test_trocar_os_lados_mantem_a_diferenca(r):
    a, c = r.guias[:2]; r._trocar_lados(a.par); assert r.guias[0] is c; rodar(a.vista, 4); assert abs(c.vista.posicao() - a.vista.posicao() - 1.5) < .01


def test_muitos_zooms_nao_mudam_a_diferenca(r):
    r.guias[0].vista.rolar_ate(3); d = r.guia.par.juntos
    for _ in range(25): r._zoom(1.3); r._zoom(1 / 1.3)
    rodar(r.guias[0].vista, 1); rodar(r.guias[0].vista, -1); assert abs(r.guia.par.juntos - d) < .1 and abs(dif(r) - r.guia.par.juntos) < .02


def test_juntos_depois_de_anonimizar(m, tmp_path, monkeypatch):
    a, b = m.guias[:2]; b.vista.rolar_ate(3); m._rolar_juntos(a.par, True); n = tmp_path / "x.pdf"; monkeypatch.setattr(m, "_confirmar_anon", lambda *_: "copia"); monkeypatch.setattr(janela_arquivos.QFileDialog, "getSaveFileName", lambda *_: (str(n), "")); m._ferramenta("anon"); arrastar(a.vista, tela(a.vista, 0, 62, 96), tela(a.vista, 0, 220, 96)); assert m.salvar(); assert ate(lambda: b.vista and b.vista.isVisible()); esperar(80); rodar(a.vista, 1); assert abs(dif(m) - 3) < .05


def test_reabre_sem_rolar_juntos(r, tmp_path):
    r.close(); w = janela(tmp_path / "dados"); w.restaurar_sessao(); assert ate(lambda: len(a_mostra(w)) == 2) and w.guia.par.juntos is None; w.close()


# ================================================================ arrastar a aba
def pegar(w, i): t = w.abas; p = t.tabRect(i).center() - QPoint(12, 0); QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, p); return p
def levar(w, pos, botoes=Qt.LeftButton): t = w.abas; QApplication.sendEvent(t, QMouseEvent(QEvent.MouseMove, QPointF(t.mapFromGlobal(pos)), QPointF(pos), Qt.NoButton, botoes, Qt.NoModifier))
def soltar(w, pos): t = w.abas; QApplication.sendEvent(t, QMouseEvent(QEvent.MouseButtonRelease, QPointF(t.mapFromGlobal(pos)), QPointF(pos), Qt.LeftButton, Qt.NoButton, Qt.NoModifier)); esperar(350)
def na_area(w, x, y): return w.pilha.mapToGlobal(QPoint(round(w.pilha.width() * x), round(w.pilha.height() * y)))


BORDAS = pytest.mark.parametrize("x,y,empilhado,primeira", ((.05, .5, False, True), (.95, .5, False, False), (.5, .05, True, True), (.5, .95, True, False)), ids=("esquerda", "direita", "em cima", "embaixo"))


@BORDAS
def test_soltar_em_cada_borda(w, x, y, empilhado, primeira):
    """Arrasta c, com a em uso antes."""
    a, c = w.guias[0], w.guias[2]; pegar(w, 2); assert w.guia is c and w.sombra.isHidden(); levar(w, na_area(w, x, y)); s = w.sombra; assert s.isVisible() and s.zona == (empilhado, primeira) and s.nomes == ("c.pdf", "a.pdf") and s.size() == w.pilha.size()
    aqui = s.metades()[0]; assert aqui.contains(round(s.width() * x), round(s.height() * y)); s.grab(); soltar(w, na_area(w, x, y)); assert s.isHidden() and w.guia is c and c.par is a.par and c.par.guias == ([c, a] if primeira else [a, c]) and c.par.empilhado == empilhado and sorted(nomes(w)) == ["a", "b", "c"]
    assert ate(lambda: a.vista.isVisible() and c.vista.isVisible()); pa, pc = (g.vista.mapTo(w, QPoint()) for g in (a, c)); assert (pc.y() < pa.y() if primeira else pc.y() > pa.y()) if empilhado else (pc.x() < pa.x() if primeira else pc.x() > pa.x()); i = w.guias.index(c); assert abs(w.guias.index(a) - i) == 1 and w.guias[min(i, w.guias.index(a))] is c.par.guias[0]


def test_arrastar_a_aba_em_uso_junta_com_a_ultima(w):
    w.abas.setCurrentIndex(2); w.abas.setCurrentIndex(0); pegar(w, 0); levar(w, na_area(w, .9, .5)); assert w.sombra.nomes == ("a.pdf", "c.pdf"); soltar(w, na_area(w, .9, .5)); assert ate(lambda: sorted(a_mostra(w)) == ["a", "c"]) and w.guia.par.guias[1] is w.guia


@BORDAS
def test_unico_pdf_vai_para_os_dois_lados(w, x, y, empilhado, primeira):
    w.fechar_guia(2); w.fechar_guia(1); g = w.guia; pegar(w, 0); levar(w, na_area(w, x, y)); soltar(w, na_area(w, x, y)); assert ate(lambda: len(a_mostra(w)) == 2) and g.par.mesmo and g.par.empilhado == empilhado and g.par.guias.index(g) == (not primeira) and w.guia is g


def test_arrastar_uma_do_par_muda_a_divisao(m):
    a, b = m.guias[:2]; par = a.par; m._rolar_juntos(par, True); pegar(m, 0); levar(m, na_area(m, .5, .95)); soltar(m, na_area(m, .5, .95)); assert len(m.guias) == 4 and a.par is par and par.guias == [b, a] and par.empilhado and par.juntos is not None and m.guias[:2] == [b, a] and a.vista.mapTo(m, QPoint()).y() > b.vista.mapTo(m, QPoint()).y()


def test_esc_cancela(w):
    pegar(w, 2); levar(w, na_area(w, .1, .5)); assert w.sombra.isVisible(); QTest.keyClick(w.abas, Qt.Key_Escape); assert w.sombra.isHidden(); levar(w, na_area(w, .9, .5)); assert w.sombra.isHidden(); soltar(w, na_area(w, .9, .5)); assert not w.guia.par and nomes(w) == ["a", "b", "c"]
    pegar(w, 1); levar(w, na_area(w, .9, .5)); assert w.sombra.isVisible(); soltar(w, na_area(w, .9, .5)); assert w.guia.par  # e volta a funcionar


def test_voltar_para_a_faixa_ou_sair_da_janela(w):
    pegar(w, 2); levar(w, na_area(w, .1, .5)); levar(w, w.abas.mapToGlobal(w.abas.tabRect(2).center())); assert w.sombra.isHidden(); soltar(w, w.abas.mapToGlobal(w.abas.tabRect(2).center())); assert not w.guia.par
    fora = w.mapToGlobal(QPoint(w.width() + 200, 400)); pegar(w, 2); levar(w, na_area(w, .9, .5)); levar(w, fora); assert w.sombra.isHidden(); soltar(w, fora); assert not w.guia.par and nomes(w) == ["a", "b", "c"]


def test_soltar_o_botao_sem_o_app_saber(w):
    """Outro programa pode tomar o mouse no meio do arraste."""
    pegar(w, 2); levar(w, na_area(w, .9, .5)); levar(w, na_area(w, .8, .5), Qt.NoButton); assert w.sombra.isHidden() and not w.abas._dividindo; soltar(w, na_area(w, .8, .5)); assert not w.guia.par


def test_fechar_no_meio_do_arraste(w):
    pegar(w, 2); levar(w, na_area(w, .9, .5)); w.fechar_guia(2); assert w.sombra.isHidden(); levar(w, na_area(w, .8, .5)); soltar(w, na_area(w, .8, .5)); assert nomes(w) == ["a", "b"] and not any(g.par for g in w.guias)


def test_fechar_logo_depois_de_soltar(w):
    """A divisão espera a faixa pôr as abas no lugar: se a aba se fecha antes, nada acontece."""
    pegar(w, 2); q = na_area(w, .9, .5); levar(w, q); t = w.abas; QApplication.sendEvent(t, QMouseEvent(QEvent.MouseButtonRelease, QPointF(t.mapFromGlobal(q)), QPointF(q), Qt.LeftButton, Qt.NoButton, Qt.NoModifier)); w.fechar_guia(2); esperar(60); assert nomes(w) == ["a", "b"] and not any(g.par for g in w.guias)


def test_fechar_o_app_no_meio_do_arraste(w):
    pegar(w, 2); levar(w, na_area(w, .9, .5)); w.close(); assert w.sombra.isHidden() and not w.abas._dividindo


def test_clique_curto_nao_divide(w):
    p = pegar(w, 1); g = w.abas.mapToGlobal(p); levar(w, g + QPoint(2, 1)); assert w.sombra.isHidden(); soltar(w, g); assert w.guia is w.guias[1] and not w.guia.par


def test_janela_pequena_so_oferece_o_que_cabe(w):
    w.resize(880, 800); esperar(20); assert w.zona_do_arraste(na_area(w, .02, .3)) == (True, True) and w.zona_do_arraste(na_area(w, .98, .7)) == (True, False); w.resize(900, 800); esperar(20); assert w.zona_do_arraste(na_area(w, .02, .3)) == (False, True)


# ================================================================ um em cima do outro
def test_empilhar_pelo_menu_janela_minima_e_volta(w, tmp_path):
    a = w.guia; w._abrir_lado_a_lado(w.guias[1]); esperar(60); b = w.guias[1]; escolher(w, a, "Pôr um em cima do outro"); assert a.vista.width() > 1200 and b.vista.mapTo(w, QPoint()).y() > a.vista.mapTo(w, QPoint()).y() and abs(a.vista.height() - b.vista.height()) < 4 and "Pôr lado a lado" in itens(menu(w, a))
    w.resize(683, 100); esperar(30); assert w.width() == 683 and a_mostra(w) == ["a", "b"] and all(g.vista.height() >= 200 for g in (a, b)); w.resize(1300, 800); esperar(30)
    w.lados.setSizes([400, 200]); w._moveu_divisoria(); f = a.par.fracao; assert f > .6; w.close(); n = janela(tmp_path / "dados"); n.restaurar_sessao(); assert ate(lambda: a_mostra(n) == ["a", "b"]) and n.guia.par.empilhado and abs(n.guia.par.fracao - f) < .001 and n.lados.orientation() == Qt.Vertical and n.lados.sizes()[0] > n.lados.sizes()[1]; escolher(n, n.guia, "Pôr lado a lado"); assert n.lados.orientation() == Qt.Horizontal and abs(n.lados.sizes()[0] - n.lados.sizes()[1]) < 3; n.close()


@LADOS
def test_empilhado_edita_so_o_lado_em_uso(w, k):
    w._abrir_lado_a_lado(w.guias[1]); esperar(60); w._empilhar(w.guia.par, True); esperar(30); g, o = w.guias[k], w.guias[1 - k]; q = QPointF(g.vista.viewport().rect().center()).toPoint(); QTest.mouseClick(g.vista.viewport(), Qt.LeftButton, Qt.NoModifier, q); assert w.guia is g; w._excluir([0]); assert g.sujo and not o.sujo; w._painel(); esperar(30); assert g.painel.isVisible() and not o.painel.isVisible() and w.height() == 800


def test_avisa_quando_nao_cabe(w):
    w._abrir_lado_a_lado(w.guias[1]); w.resize(880, 800); esperar(20); w._empilhar(w.guia.par, True); assert not w.recado.text() and ate(lambda: len(a_mostra(w)) == 2); w._empilhar(w.guia.par, False); assert "Alargue" in w.recado.text() and len(a_mostra(w)) == 1
