"""A barra de opções não alarga a janela, os links funcionam e o grifo comentado tem um sinal."""
from dataclasses import replace
import pymupdf, pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QDesktopServices, QHelpEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolTip
from editor import janela as jan, pdfio, tema, vista
from editor.sessao import Sessao
from test_tela import arrastar, ate, esperar, j, objs, tela  # noqa: F401

R, P = pymupdf.Rect, pymupdf.Point

@pytest.fixture
def ligado(tmp_path):
    """4 páginas; a 3ª girada. Um link de cada tipo na 1ª, a cada 30 pontos."""
    d = pymupdf.open()
    for i in range(4): d.new_page(width=600, height=800).insert_text((50, 500), f"Pagina {i + 1}", fontsize=20)
    d[2].set_rotation(90); p = d[0]
    for y, k in ((10, dict(kind=1, page=1, to=P(50, 300))), (40, dict(kind=1, page=2, to=P(50, 300))), (70, dict(kind=2, uri="https://example.com/a")),
                 (100, dict(kind=2, uri="www.example.com")), (130, dict(kind=2, uri="mailto:a@example.com")), (160, dict(kind=2, uri="file:///C:/x.exe")),
                 (190, dict(kind=5, file="b.pdf", page=0, to=P(0, 0))), (220, dict(kind=2, uri="javascript:alert(1)"))):
        p.insert_link({"from": R(10, y, 100, y + 20), **k})
    p.insert_text((52, 285), "endereco no texto", fontsize=12); p.insert_link({"from": R(50, 272, 160, 290), "kind": 2, "uri": "https://example.com/t"})
    d = pymupdf.open("pdf", d.tobytes()); novos = []
    for y, dest in ((480, "(cap4)"), (440, "(sumiu)")):
        x = d.get_new_xref(); d.update_object(x, f"<</Type/Annot/Subtype/Link/Rect[200 {y} 300 {y + 20}]/Dest{dest}>>"); novos.append(f"{x} 0 R")
    d.xref_set_key(d.pdf_catalog(), "Names", f"<</Dests<</Names[(cap4)[{d.page_xref(3)} 0 R/XYZ 50 600 null]]>>>>")
    pg = d.page_xref(0); d.xref_set_key(pg, "Annots", d.xref_get_key(pg, "Annots")[1][:-1] + " " + " ".join(novos) + "]")
    c = tmp_path / "ligado.pdf"; d.save(c); return c

@pytest.fixture
def web(monkeypatch):
    foi = []; monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: foi.append(u.toString()) or True); return foi

@pytest.fixture
def l(j, ligado, web):
    j.abrir_arquivo(str(ligado)); esperar(200); j.web = web; j.avisos = []; j.vista.aviso.connect(j.avisos.append); return j

def clicar(v, i, x, y, mod=Qt.NoModifier): QTest.mouseClick(v.viewport(), Qt.LeftButton, mod, tela(v, i, x, y))

# ---------------------------------------------------------------- janela que cresce
def test_nenhuma_ferramenta_alarga_a_janela(j):
    base = j.minimumSizeHint().width(); j.resize(base, 700); esperar(30)
    for f in ("selecionar", "mao", "grifo", "marca", "sublinhado", "riscado", "tinta", "borracha", "nota", "texto", "forma", "anon", "tarja"):
        j._ferramenta(f); esperar(20); assert j.minimumSizeHint().width() <= base and j.width() == base, f
    v = j.vista; v.definir_montagem(True); esperar(20); assert j.width() == base; v.definir_montagem(False); j._ferramenta("selecionar")
    arrastar(v, tela(v, 0, 99, 195), tela(v, 0, 250, 195)); esperar(20); assert v._tsel and j.width() == base

def test_recado_longo_nao_alarga(j):
    base = j.minimumSizeHint().width(); j.resize(base, 700); j.avisar("Salvo em C:\\" + "pasta comprida\\" * 40 + "fim.pdf"); esperar(30); assert j.width() == base and j.minimumSizeHint().width() <= base

def test_dica_cortada_mostra_o_texto_inteiro_ao_passar_o_mouse(app, monkeypatch):
    foi = []; monkeypatch.setattr(QToolTip, "showText", lambda _p, t, *_: foi.append(t)); d = jan.Dica("uma frase bem comprida para esta largura"); d.resize(80, 20)
    ev = lambda: app.sendEvent(d, QHelpEvent(QEvent.ToolTip, QPoint(5, 5), QPoint(5, 5)))
    ev(); assert foi == [d.text()]; d.resize(900, 20); ev(); assert len(foi) == 1 and d.minimumSizeHint().width() == 0

def test_botoes_ficam_so_com_o_icone_quando_falta_espaco(j):
    v = j.vista; arrastar(v, tela(v, 0, 99, 195), tela(v, 0, 250, 195)); bs = [b for b in j.opcoes.findChildren(jan.QToolButton) if b.property("encolhe") and not b.isHidden()]; assert bs
    for larg, estilo in ((400, Qt.ToolButtonIconOnly), (3000, Qt.ToolButtonTextBesideIcon)):
        j.opcoes.setFixedWidth(larg); j.opcoes.caber(); assert all(b.toolButtonStyle() == estilo and b.toolTip() for b in bs)

def test_barra_se_ajusta_logo_que_aparece(j):
    """Os botões recém-criados já contam na largura, sem esperar a janela mudar de tamanho."""
    j.opcoes.setFixedWidth(420); v = j.vista; arrastar(v, tela(v, 0, 99, 195), tela(v, 0, 250, 195)); b = next(b for b in j.opcoes.findChildren(jan.QToolButton) if b.text() == "Anonimizar"); assert b.toolButtonStyle() == Qt.ToolButtonIconOnly

# ---------------------------------------------------------------- links
def test_link_da_web_abre_ao_clicar(l):
    v = l.vista
    for y in (80, 110, 140): clicar(v, 0, 50, y)
    assert l.web == ["https://example.com/a", "https://www.example.com", "mailto:a@example.com"] and not l.avisos
    clicar(v, 0, 90, 281); assert l.web[-1] == "https://example.com/t" and not v._tsel

def test_arquivo_programa_e_script_nao_abrem(l):
    for n, y in enumerate((170, 200, 230), 1): clicar(l.vista, 0, 50, y); assert len(l.avisos) == n and "segurança" in l.avisos[-1]
    assert not l.web

@pytest.mark.parametrize("uri,sai", [("https://a.b/c", "https://a.b/c"), ("HTTP://A.b", "HTTP://A.b"), ("www.a.com/x", "https://www.a.com/x"), ("mailto:x@y.z", "mailto:x@y.z"),
                                     ("file:///C:/a.exe", ""), ("javascript:alert(1)", ""), ("ms-settings:x", ""), ("C:/a.exe", ""), ("https://", ""), ("", ""), ("ftp://a.b", "")])
def test_so_web_e_email(uri, sai): assert pdfio._endereco(uri) == sai

def test_link_interno_salta_e_volta(l):
    v = l.vista; antes = v.guardar_posicao(); clicar(v, 0, 50, 20); assert v.atual == 1 and not l.b_voltar.isHidden() and "página 1" in l.b_voltar.text()
    topo = v.mapToScene(0, 0).y() - v.itens[1].pos().y(); assert abs(topo - 276) < 3  # 24 pontos acima do destino
    l.b_voltar.click(); d = v.guardar_posicao(); assert d["pag"] == antes["pag"] and abs(d["dy"] - antes["dy"]) < 2 and l.b_voltar.isHidden()

def test_volta_passo_a_passo_e_pelo_botao_do_mouse(l):
    v = l.vista; clicar(v, 0, 50, 20); v.ir_para(0); clicar(v, 0, 50, 50); assert v.atual == 2 and len(v._voltas) == 2
    QTest.mouseClick(v.viewport(), Qt.BackButton, Qt.NoModifier, QPoint(200, 200)); assert len(v._voltas) == 1; l._voltar(); assert not v._voltas; l._voltar()

def test_destino_nomeado_e_destino_que_nao_existe(l):
    v = l.vista; clicar(v, 0, 250, 350); assert not l.web and "não está neste documento" in l.avisos[-1]
    clicar(v, 0, 250, 310); assert v.atual == 3

def test_pagina_de_destino_movida_ou_excluida(l):
    v = l.vista; e = l.aba.estado; l.aba.aplicar(replace(e, pags=(e.pags[0], e.pags[2], e.pags[3], e.pags[1])), None); esperar(50)
    clicar(v, 0, 50, 20); assert v.atual == 3
    v.ir_para(0); e = l.aba.estado; l.aba.aplicar(replace(e, pags=e.pags[:3]), None); esperar(50); clicar(v, 0, 50, 20); assert v.atual == 0 and "não está" in l.avisos[-1]

def test_arrastar_sobre_o_link_seleciona_sem_abrir(l):
    v = l.vista; arrastar(v, tela(v, 0, 52, 281), tela(v, 0, 140, 281)); assert not l.web and v._tsel and "endereco" in v.texto_selecionado()
    arrastar(v, tela(v, 0, 50, 80), tela(v, 0, 300, 90)); clicar(v, 0, 50, 80, Qt.ShiftModifier); assert not l.web

def test_link_com_a_mao_e_nao_com_as_outras_ferramentas(l):
    v = l.vista; l._ferramenta("mao"); clicar(v, 0, 50, 80); assert len(l.web) == 1; p = tela(v, 0, 50, 110); arrastar(v, p, p + QPoint(0, -40)); assert len(l.web) == 1
    v.ir_para(0); l._ferramenta("tinta"); clicar(v, 0, 50, 80); l._ferramenta("grifo"); clicar(v, 0, 90, 281); assert len(l.web) == 1

def test_cursor_e_dica_mostram_o_destino(l, monkeypatch):
    foi = []; monkeypatch.setattr(QToolTip, "showText", lambda _p, t, *_: foi.append(t)); v = l.vista
    for x, y in ((50, 80), (50, 50)):
        p = tela(v, 0, x, y); v._cursor(QPointF(p)); assert v.viewport().cursor().shape() == Qt.PointingHandCursor; v.viewportEvent(QHelpEvent(QEvent.ToolTip, p, p))
    assert foi == ["https://example.com/a", "Ir para a página 3"]

def test_links_continuam_no_arquivo_salvo(l, tmp_path):
    c = tmp_path / "s.pdf"; assert l._gravar(l.aba, c); assert len(pymupdf.open(c)[0].get_links()) == 11

def test_programa_com_nome_de_site_nao_abre(j, tmp_path):
    d = pymupdf.open(); d.new_page(); x = d.get_new_xref(); d.update_object(x, "<</Type/Annot/Subtype/Link/Rect[10 700 100 720]/A<</S/Launch/F(www.exemplo.exe)>>>>"); d.xref_set_key(d.page_xref(0), "Annots", f"[{x} 0 R]"); c = tmp_path / "x.pdf"; d.save(c)
    j.abrir_arquivo(str(c)); ks = j.aba.acervo.links(j.aba.estado.pags[0]); assert len(ks) == 1 and not ks[0]["url"] and ks[0]["pagina"] is None

# ---------------------------------------------------------------- sinal de comentário
def comentar(j, nota="lembrar disto"):
    v = j.vista; j._ferramenta("grifo"); arrastar(v, tela(v, 0, 101, 195), tela(v, 0, 285, 195)); j._ferramenta("selecionar"); o = {**objs(j)[-1], "nota": nota}; j.aba.mudar_objs(j.aba.estado.pags[0].uid, {o["id"]: o}); v.limpar_selecao(); return o

def foto(v, r):
    im = QImage(v.viewport().size(), QImage.Format_RGB32); v.viewport().render(im); a = v.na_tela(v.itens[0], r).adjusted(1, 1, -1, -1)
    return {im.pixelColor(x, y).name() for x in range(a.left(), a.right()) for y in range(a.top(), a.bottom())}

def test_so_o_grifo_comentado_tem_sinal(j):
    v = j.vista; o = comentar(j); r = v.itens[0].sinal_de(o); cor = QColor(tema.CARAMELO).name(); assert ate(lambda: cor in foto(v, v.itens[0].transf.inverted()[0].mapRect(r)))
    j.aba.mudar_objs(j.aba.estado.pags[0].uid, {o["id"]: {**o, "nota": ""}}); assert cor not in foto(v, v.itens[0].transf.inverted()[0].mapRect(r))

def test_clicar_no_sinal_abre_o_comentario(j):
    v = j.vista; o = comentar(j); v.pediuNota.disconnect(); foi = []; v.pediuNota.connect(lambda u, x: foi.append(x["nota"])); c = v.itens[0].sinal_de(o).center(); p = v.viewportTransform().map(v.itens[0].mapToScene(c)).toPoint()
    QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, p); j._ferramenta("mao"); QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, p); assert foi == ["lembrar disto"] * 2

@pytest.mark.parametrize("rot", [0, 90, 180, 270])
def test_sinal_cabe_na_pagina(j, rot):
    it = j.vista.itens[0]; it.pag = replace(it.pag, rot=rot)
    for x, y in ((0, 0), (560, 0), (0, 790), (560, 790)): assert it.boundingRect().contains(it.sinal_de({"quads": [[x, y, x + 40, y, x, y + 10, x + 40, y + 10]]}))

def test_sinal_nao_vai_para_o_pdf(j, tmp_path):
    comentar(j); c = tmp_path / "s.pdf"; assert j._gravar(j.aba, c); px = pymupdf.open(c)[0].get_pixmap(dpi=144); cor = QColor(tema.CARAMELO).getRgb()[:3]
    assert not any(px.pixel(x, y) == cor for x in range(540, 640) for y in range(330, 420))

# ---------------------------------------------------------------- menu do cachorro
def itens(j): m = jan.QMenu(); j._menu_casa(m); return {a.text(): a for a in m.actions() if a.text()}, m

def test_menu_separa_recentes_dos_abertos(j, pdf, ligado):
    t, _m = itens(j); assert pdf.name not in t and "Abertos recentemente" not in t and "Limpar recentes" not in t  # só há o que está aberto
    j.abrir_arquivo(str(ligado)); j.fechar_guia(1); t, _m = itens(j); assert ligado.name in t and pdf.name not in t and not t["Abertos recentemente"].isEnabled()
    t[ligado.name].trigger(); assert j.aba.nome == ligado.name and ligado.name not in itens(j)[0]

def test_limpar_recentes_nao_apaga_os_pdfs(j, pdf, ligado):
    j.abrir_arquivo(str(ligado)); j.fechar_guia(1); assert j._arq_capa(ligado).exists(); t, _m = itens(j); t["Limpar recentes"].trigger()
    assert Sessao(j.sessao.dados).config["recentes"] == [] and not j._arq_capa(ligado).exists() and ligado.exists() and pdf.exists() and j.recentes.count() == 0 and ligado.name not in itens(j)[0]


def test_menu_mais_curto_com_um_pdf_aberto(j, tmp_path):
    """Os dez recentes, com o que há em "Neste PDF", passariam da altura da tela."""
    for k in range(10): (tmp_path / f"r{k}.pdf").write_bytes(b"x")
    j.cfg["recentes"] = [str(tmp_path / f"r{k}.pdf") for k in range(10)]; quantos = lambda: sum(n.startswith("r") and n.endswith(".pdf") for n in itens(j)[0])
    assert j.vista and quantos() == 5
    while j.guias: j.fechar_guia(0)
    assert quantos() == 10


def test_dica_da_aba_ensina_o_lado_a_lado(j): assert "lado a lado ou comparar" in j.abas.tabToolTip(0) and "direito" not in j.abas.accessibleTabName(0)
