"""Ferramentas de leitura da 1.4: a prévia do destino de um link, os favoritos e a lista de marcações."""
from dataclasses import replace

import pymupdf, pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QHelpEvent, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolTip
from editor import previa
from test_tela import ate, esperar, j, tela  # noqa: F401

R = pymupdf.Rect
FRASE = "O resultado concorda com estudos anteriores, mas a amostra pequena pede cautela na leitura. "


def ligar(d, pares):
    """[(página, retângulo, destino do PDF)]: o destino é escrito como no arquivo, por exemplo "/XYZ 50 600 0"."""
    novos = {}
    for pg, r, alvo, dest in pares:
        alt = d[pg].mediabox.height
        x = d.get_new_xref()
        d.update_object(x, f"<</Type/Annot/Subtype/Link/Border[0 0 0]/Rect[{r[0]} {alt - r[3]} {r[2]} {alt - r[1]}]/Dest[{d.page_xref(alvo)} 0 R {dest}]>>")
        novos.setdefault(pg, []).append(f"{x} 0 R")
    for pg, xs in novos.items():
        d.xref_set_key(d.page_xref(pg), "Annots", f"[{' '.join(xs)}]")


def artigo(caminho, muda=None):
    """0: sumário; 1: texto com citações, figura, nota e link externo; 2: figura larga; 3: referências em duas colunas; 4: página qualquer."""
    d = pymupdf.open()
    for _ in range(5):
        d.new_page(width=600, height=800)
    pares = []
    for n, (t, pg, y) in enumerate((("1 Introducao", 1, 700), ("2 Metodos", 1, 400), ("3 Resultados", 2, 700), ("4 Conclusao", 3, 300))):
        d[0].insert_text((60, 120 + 24 * n), t, fontsize=11)
        d[0].insert_text((520, 120 + 24 * n), str(pg + 1), fontsize=11)
        pares.append((0, (58, 108 + 24 * n, 530, 124 + 24 * n), pg, f"/XYZ 50 {y} 0"))
    p = d[1]
    p.insert_textbox(R(60, 80, 540, 300), FRASE * 6, fontsize=11)
    for n, (t, alvo, dest) in enumerate((("[7]", 3, "/XYZ 50 {} 0"), ("[23]", 3, "/XYZ 312 {} 0"), ("Figura 3", 2, "/XYZ 60 700 0"), ("pagina 5", 4, "/Fit"), ("nota", 4, "/XYZ 60 140 0"))):
        y = 340 + 30 * n
        p.insert_text((60, y), "Como mostra o estudo", fontsize=11); p.insert_text((180, y), t, fontsize=11); p.insert_text((260, y), "sobre o mesmo tema.", fontsize=11)
        if "{}" in dest:  # o ponto de destino fica na linha de cima, como o LaTeX grava
            dest = dest.format(round(800 - (100 + 40 * (int(t.strip("[]")) - 1) % 640) + 14))
        pares.append((1, (178, y - 11, 240, y + 3), alvo, dest))
    d[2].draw_rect(R(60, 100, 540, 320), color=(.2, .4, .7), fill=(.8, .88, .97))
    d[2].insert_text((60, 340), "Figura 3. Tempo de sono e lembranca.", fontsize=10); d[2].insert_textbox(R(60, 380, 540, 700), FRASE * 14, fontsize=11)
    for n in range(32):
        x, y = (50, 312)[n // 16], 100 + 40 * (n % 16)
        d[3].insert_text((x, y), f"[{n + 1}] Autor {n + 1}, Outra autora. Sono e", fontsize=9)
        d[3].insert_text((x + 16, y + 12), f"lembranca, volume {n + 1}. Revista, 2021.", fontsize=9)
    d[4].insert_textbox(R(60, 80, 540, 600), FRASE * 12, fontsize=11); d[4].insert_text((60, 670), "1 Texto da nota de rodape.", fontsize=8)
    ligar(d, pares)
    d = pymupdf.open("pdf", d.tobytes()); d[1].insert_link({"kind": 2, "from": R(60, 600, 200, 620), "uri": "https://example.com"})
    if muda:
        muda(d)
    d.save(str(caminho)); return caminho


SETE, VINTE, FIGURA, SO_PAGINA, NOTA = ((200, 336 + 30 * n) for n in range(5))


@pytest.fixture
def a(j, tmp_path):
    j.abrir_arquivo(str(artigo(tmp_path / "artigo.pdf"))); j.vista.ir_para(1); esperar(250); return j


def mover(v, pos):
    vp = v.viewport(); QGuiApplication.sendEvent(vp, QMouseEvent(QEvent.MouseMove, QPointF(pos), QPointF(vp.mapToGlobal(pos)), Qt.NoButton, Qt.NoButton, Qt.NoModifier))


def parar(v, ponto, i=1):
    mover(v, tela(v, i, *ponto)); return ate(lambda: not v.cartao.isHidden(), 3)


def recorte(v, ponto, i=1):
    """(texto que a prévia mostra, retângulo) do link sob o ponto, sem passar pela tela."""
    it = v.itens[i]; k = v.link_em(it, QPointF(*ponto)); alvo = v._destino(it, k); ac = v.aba.acervo
    t = "".join(c.c for c in ac.letras(it.pag) if k["ret"].contains((c.x0 + c.x1) / 2, (c.y0 + c.y1) / 2))
    _, r, _ = previa.desenhar(ac, alvo.pag, t, k["x"], k["y"] if k["altura"] else None, 520, 340, 1)
    return "".join(c.c for c in ac.letras(alvo.pag) if r.contains((c.x0 + c.x1) / 2, (c.y0 + c.y1) / 2)), r


# ---------------------------------------------------------------- quando aparece
def test_aparece_ao_parar_e_some_ao_sair(a):
    v = a.vista; mover(v, tela(v, 1, *SETE)); esperar(150); assert v.cartao.isHidden(); assert ate(lambda: not v.cartao.isHidden(), 3)
    assert v.cartao.rodape == "Página 4" and v.cartao.accessibleName() == "Página 4"
    mover(v, tela(v, 1, SETE[0] + 5, SETE[1])); assert not v.cartao.isHidden()  # ainda no mesmo link
    mover(v, tela(v, 1, 300, 100)); assert v.cartao.isHidden(); esperar(500); assert v.cartao.isHidden()


def test_passar_direto_nao_abre(a):
    v = a.vista; mover(v, tela(v, 1, *SETE)); esperar(100); mover(v, tela(v, 1, 300, 100)); esperar(600); assert v.cartao.isHidden() and not v._pedidos


@pytest.mark.parametrize("como", ("rolar", "zoom", "tecla", "clique", "sair", "aba", "editar", "ferramenta"))
def test_some_com_qualquer_outra_acao(a, como, pdf):
    v = a.vista; assert parar(v, SETE); vp = v.viewport()
    if como == "rolar":
        c = QPointF(300, 300); QGuiApplication.sendEvent(vp, QWheelEvent(c, c, QPoint(), QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
    elif como == "zoom": v.definir_zoom(1.3)
    elif como == "tecla": QTest.keyClick(v, Qt.Key_Down)
    elif como == "clique": QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, tela(v, 1, *SETE)); assert v.atual == 3 and not a.b_voltar.isHidden()
    elif como == "sair": QGuiApplication.sendEvent(vp, QEvent(QEvent.Leave))
    elif como == "aba": a.abrir_arquivo(str(pdf))
    elif como == "editar": a.aba.somar_objs(a.aba.estado.pags[0].uid, [v.novo_objeto("forma", forma="retangulo", x=10, y=10, w=50, h=50)])
    else: a._ferramenta("grifo")
    assert v.cartao.isHidden() and v._espia is None


def test_link_externo_so_a_dica(a, monkeypatch):
    foi = []; monkeypatch.setattr(QToolTip, "showText", lambda _p, t, *_: foi.append(t)); v = a.vista
    v.ir_para(1, 200); esperar(100); assert not parar_curto(v, (100, 610)); p = tela(v, 1, 100, 610); v.viewportEvent(QHelpEvent(QEvent.ToolTip, p, p)); assert foi == ["https://example.com"]


def parar_curto(v, ponto, i=1):
    mover(v, tela(v, i, *ponto)); return ate(lambda: not v.cartao.isHidden(), .9)


def test_sumario_nao_tem_previa(a, monkeypatch):
    foi = []; monkeypatch.setattr(QToolTip, "showText", lambda _p, t, *_: foi.append(t)); v = a.vista; v.ir_para(0); esperar(100)
    for n in range(4): assert not parar_curto(v, (100, 117 + 24 * n), 0)
    p = tela(v, 0, 100, 117); v.viewportEvent(QHelpEvent(QEvent.ToolTip, p, p)); assert foi == ["Ir para a página 2"]


def test_com_a_previa_a_dica_nao_repete(a, monkeypatch):
    foi = []; monkeypatch.setattr(QToolTip, "showText", lambda _p, t, *_: foi.append(t)); v = a.vista; assert parar(v, SETE)
    p = tela(v, 1, *SETE); v.viewportEvent(QHelpEvent(QEvent.ToolTip, p, p)); assert not foi


def test_so_com_selecionar_e_mao(a):
    v = a.vista; a._ferramenta("mao"); assert parar(v, SETE); a._ferramenta("tinta"); assert not parar_curto(v, SETE)


# ---------------------------------------------------------------- o que mostra
def test_referencia_na_coluna_certa(a):
    t, r = recorte(a.vista, SETE); assert t.startswith("[7] Autor 7") and "[8]" in t and "[23]" not in t and "[6]" not in t and r.right() < 312
    t, r = recorte(a.vista, VINTE); assert t.startswith("[23] Autor 23") and "[7]" not in t and r.left() > 290


def test_figura_inteira_com_a_legenda(a):
    t, r = recorte(a.vista, FIGURA); assert "Figura 3" in t and r.top() <= 101 and r.bottom() >= 340 and r.left() <= 60 and r.right() >= 540 and t.count("O resultado") <= 1


def test_nota_e_link_que_so_diz_a_pagina(a):
    t, _ = recorte(a.vista, NOTA); assert "Texto da nota" in t
    _, r = recorte(a.vista, SO_PAGINA); assert (r.width(), r.height()) == (600, 800)


def test_destino_na_legenda_mostra_a_figura_acima(a, tmp_path):
    def muda(d):
        x = d[1].get_links()[2]["xref"]; d.xref_set_key(x, "Dest", f"[{d.page_xref(2)} 0 R/XYZ 60 468 0]")
    a.abrir_arquivo(str(artigo(tmp_path / "b.pdf", muda))); t, r = recorte(a.vista, FIGURA); assert "Figura 3" in t and r.top() <= 105


def test_pagina_girada_recortada_movida_e_apagada(a, tmp_path):
    v = a.vista; e = a.aba.estado; ps = e.pags
    a.aba.aplicar(replace(e, pags=(ps[0], ps[1], ps[2], ps[4], ps[3])), None); esperar(50); assert parar(v, SETE) and v.cartao.rodape == "Página 5"
    a.aba.aplicar(replace(a.aba.estado, pags=(*ps[:3], ps[4], replace(ps[3], rot=90))), None); esperar(50); _, r = recorte(v, SETE); assert (r.width(), r.height()) == (800, 600)
    a.aba.aplicar(replace(a.aba.estado, pags=(*ps[:3], ps[4])), None); esperar(50); assert not parar_curto(v, SETE)
    a.abrir_arquivo(str(artigo(tmp_path / "c.pdf", lambda d: d[3].set_cropbox(R(30, 60, 580, 760))))); assert recorte(a.vista, SETE)[0].startswith("[7] Autor 7")


def test_tarja_cobre_a_previa(a):
    """Vale antes de salvar: na prévia a tarja é preta, e não translúcida como na página."""
    v = a.vista; uid = a.aba.estado.pags[3].uid
    a.aba.somar_objs(uid, [v.novo_objeto("anon", x=40, y=300, w=250, h=200)]); esperar(50); assert parar(v, SETE); im = v.cartao.img
    assert ate(lambda: {im.pixelColor(x, y).name() for x in range(30, 200) for y in range(15, 60)} == {"#000000"}, 1)


def pagina(tmp_path, desenho):
    """(imagem, letras) de uma página de 600 x 800, para conferir só o recorte."""
    from editor.pdfio import Acervo
    d = pymupdf.open(); desenho(d.new_page(width=600, height=800)); p = tmp_path / "p"; p.mkdir(); d.save(p / "base.pdf"); a = Acervo(p); pg, = a.abrir("base")
    r = a.desenhar(pg, 1.0), a.letras(pg); a.fechar(); return r


def test_nota_com_o_numero_colado(app, tmp_path):
    def nota(p):
        p.insert_text((60, 690), "2outra nota, a anterior.", fontsize=8); p.insert_text((60, 700), "3os tres subtipos sao estes.", fontsize=8)
    r, figura = previa.recortar(*pagina(tmp_path, nota), "3", 60, 684); assert not figura and 688 <= r.top() <= 694.5


def test_equacao_inteira_pelo_numero_dela(app, tmp_path):
    """O número fica no meio da altura; o que passa acima dele, como um chapéu ou um expoente, também aparece."""
    def eq(p):
        p.insert_text((60, 280), "Texto antes da equacao."); p.draw_rect(R(200, 300, 300, 322), color=0, fill=0); p.insert_text((520, 316), "(4)", fontsize=10)
    r, _ = previa.recortar(*pagina(tmp_path, eq), "4", 60, 300); assert 290 < r.top() <= 300 and r.bottom() >= 322


@pytest.mark.parametrize("nome,acima", (("Figura", False), ("Figura", True), ("Tabela", False), ("Tabela", True)))
def test_legenda_acima_ou_abaixo(app, tmp_path, nome, acima):
    """A figura alta aparece inteira, com a legenda de qualquer lado, sem o texto corrido em volta."""
    def pag(p):
        assert p.insert_textbox(R(60, 60, 540, 130), FRASE * 3, fontsize=11, align=3) > 0
        p.draw_rect(R(150, 160, 450, 480) if not acima else R(150, 190, 450, 510), color=0, fill=(.6, .6, .9))
        p.insert_text((60, 500 if not acima else 180), f"{nome} 2. O que se viu no estudo.", fontsize=10)
        assert p.insert_textbox(R(60, 535, 540, 640), FRASE * 4, fontsize=11, align=3) > 0
    r, figura = previa.recortar(*pagina(tmp_path, pag), f"{nome} 2", 60, 490 if not acima else 170)
    assert figura and r.left() <= 60 and (r.top() <= 161 and 500 <= r.bottom() < 540 if not acima else 105 < r.top() <= 172 and 510 <= r.bottom() < 540), r


def test_nao_corta_linha_ao_meio(app, tmp_path):
    def linhas(p):
        for n in range(40): p.insert_text((60, 100 + 13.3 * n), f"{n + 1}. Autora, Outro autor. Titulo do trabalho gjpq ABD.", fontsize=11)
    img, letras = pagina(tmp_path, linhas); tem = previa._tinta(img).any(axis=1)
    for n in (1, 5, 9, 14, 22):
        r, _ = previa.recortar(img, letras, str(n), 60, 90 + 13.3 * (n - 1)); assert not tem[int(r.top())] and not tem[int(r.bottom())] and not tem[int(r.bottom()) - 1], (n, r)


# ---------------------------------------------------------------- onde fica
@pytest.mark.parametrize("larg,alt", ((1300, 900), (700, 600)))
def test_nao_sai_da_janela_nem_cobre_o_link(a, tmp_path, larg, alt):
    cantos = [(2, 2, 60, 16), (540, 2, 598, 16), (2, 784, 60, 798), (540, 784, 598, 798), (270, 390, 330, 404)]

    def muda(d):
        ligar(d, [(4, c, 3, "/XYZ 50 474 0") for c in cantos])
    a.resize(larg, alt); a.abrir_arquivo(str(artigo(tmp_path / "d.pdf", muda))); v = a.vista; esperar(150)
    for c in cantos:
        for zoom in (.5, 1.2):
            v.definir_zoom(zoom); v.mostrar(4, v.link_em(v.itens[4], QPointF(c[0] + 5, c[1] + 5))["ret"]); esperar(30)
            assert parar(v, (c[0] + 20, c[1] + 7), 4), (c, zoom); g = v.cartao.geometry(); area = v.viewport().rect()
            assert area.contains(g) and not g.intersects(v.na_tela(v.itens[4], v.link_em(v.itens[4], QPointF(c[0] + 5, c[1] + 5))["ret"])), (c, zoom, g, area)


def test_escura_e_com_marcacao(a):
    v = a.vista; assert parar(v, SETE); assert v.cartao.img.pixelColor(1, 1).lightness() > 240
    v.definir_pagina_escura(True); assert v.cartao.isHidden() and parar(v, SETE) and v.cartao.img.pixelColor(1, 1).lightness() < 60


def test_link_malformado_e_falha_no_desenho(a, monkeypatch):
    v = a.vista; monkeypatch.setattr(previa, "recortar", lambda *_: 1 / 0); assert not parar_curto(v, SETE) and v._espia and "chave" not in v._espia
    monkeypatch.undo(); mover(v, tela(v, 1, 300, 100)); assert parar(v, SETE)


# ---------------------------------------------------------------- sumário
def _letras(linhas):
    from editor.pdfio import Letra
    return [Letra(c, x + 5 * n, y, x + 5 * n + 5, y + 10, x + 5 * n, y + 8, 10, 1, 0, i) for i, (x, y, s) in enumerate(linhas) for n, c in enumerate(s)]


def _link(x0, y0, x1, y1, pagina, y=0.0):
    from PySide6.QtCore import QRectF
    return {"ret": QRectF(x0, y0, x1 - x0, y1 - y0), "pagina": pagina, "x": None, "y": y}


def test_o_que_e_linha_de_sumario():
    # só o número é link, alinhado à direita
    ls = _letras([(10, 20 * n, "Capitulo sobre o sono") for n in range(4)] + [(300, 20 * n, str(n + 3)) for n in range(4)]); ks = [_link(299, 20 * n, 306, 20 * n + 10, n + 2) for n in range(4)]
    previa.marcar_sumario(ks, ls); assert all(k["sumario"] for k in ks)
    # citações soltas no texto, mesmo em ordem
    ls = _letras([(10, 20 * n, f"Outro estudo [{n + 1}] mostrou o mesmo") for n in range(6)]); ks = [_link(75, 20 * n, 90, 20 * n + 10, 8, 50.0 * n) for n in range(6)]
    previa.marcar_sumario(ks, ls); assert not any(k["sumario"] for k in ks)
    # números no fim da linha em pontos diferentes, como as referências que apontam de volta ao texto
    fim = (300, 262, 341, 280); ls = _letras([(10, 20 * n, "Autora, Titulo do artigo") for n in range(4)] + [(x, 20 * n, "4") for n, x in enumerate(fim)]); ks = [_link(x - 1, 20 * n, x + 6, 20 * n + 10, n) for n, x in enumerate(fim)]
    previa.marcar_sumario(ks, ls); assert not any(k["sumario"] for k in ks)


# ---------------------------------------------------------------- achados da revisão de 29/12/2026
def test_esc_fecha_a_previa_antes_de_sair_da_tela_cheia(a):
    v = a.vista; foi = []; v.escapou.connect(lambda: foi.append(1)); assert parar(v, SETE)
    QTest.keyClick(v, Qt.Key_Escape); assert v.cartao.isHidden() and not foi
    mover(v, tela(v, 1, SETE[0] + 3, SETE[1])); esperar(600); assert v.cartao.isHidden(); QTest.keyClick(v, Qt.Key_Escape); assert foi  # não volta no mesmo link


@pytest.mark.parametrize("dest", ("/FitH {}", "/XYZ 0 {} 0", "/XYZ null {} null"))
def test_destino_que_nao_diz_a_coluna(a, tmp_path, dest):
    def muda(d):
        ks = d[1].get_links()
        for k, n in ((0, 7), (1, 23)): d.xref_set_key(ks[k]["xref"], "Dest", f"[{d.page_xref(3)} 0 R{dest.format(814 - (100 + 40 * (n - 1) % 640))}]")
    a.abrir_arquivo(str(artigo(tmp_path / "e.pdf", muda))); v = a.vista
    t, _ = recorte(v, VINTE); assert t.startswith("[23]") and "[7]" not in t; t, _ = recorte(v, SETE); assert t.startswith("[7]") and "[23]" not in t


@pytest.mark.parametrize("texto", ("2.3", "Figura 2.3", "Fig. 2.3a"))
def test_figura_com_numero_de_capitulo(app, tmp_path, texto):
    def pag(p):
        for y, n in ((100, "2.1"), (320, "2.3"), (540, "2.31")): p.draw_rect(R(150, y, 450, y + 150), fill=(.6, .6, .9)); p.insert_text((150, y + 170), f"Figura {n}. Uma figura.", fontsize=10)
    img, letras = pagina(tmp_path, pag); r, figura = previa.recortar(img, letras, texto, 60, 95); t = "".join(c.c for c in letras if r.contains(c.x0 + 1, (c.y0 + c.y1) / 2))
    assert figura and "Figura 2.3." in t


def test_pagina_enorme_nao_enche_a_memoria(app, tmp_path):
    from editor.pdfio import Acervo
    d = pymupdf.open(); p = d.new_page(width=9000, height=9000); p.insert_text((3000, 4000), "[5] Um cartaz enorme", fontsize=90); (tmp_path / "p").mkdir(); d.save(tmp_path / "p" / "base.pdf")
    a = Acervo(tmp_path / "p"); pg, = a.abrir("base"); original, tamanhos = a.desenhar, []
    a.desenhar = lambda *x: tamanhos.append((i := original(*x)).width() * i.height()) or i
    _, r, _ = previa.desenhar(a, pg, "5", 3000, 3900, 520, 340, 1); a.fechar(); assert max(tamanhos) <= 6e6 and r.contains(3100, 3970) and r.width() < 3000


def test_destino_em_branco_mostra_a_pagina(app, tmp_path):
    r, inteira = previa.recortar(*pagina(tmp_path, lambda p: p.insert_text((60, 100), "So isto no alto.")), "x", 60, 600); assert inteira and (r.width(), r.height()) == (600, 800)


def test_pagina_cheia_de_links_nao_trava():
    import time
    ls = _letras([(10, 12 * n, "palavra " * 14) for n in range(100)]); ks = [_link(50, 12 * (n % 100), 90, 12 * (n % 100) + 10, n) for n in range(150)]
    t = time.perf_counter(); previa.marcar_sumario(ks, ls); assert time.perf_counter() - t < .2


def test_mouse_que_treme_no_link_recomeca_a_espera(a):
    v = a.vista
    for n in range(6): mover(v, tela(v, 1, SETE[0] + n % 2, SETE[1])); esperar(120); assert v.cartao.isHidden() and not v._pedidos
    assert ate(lambda: not v.cartao.isHidden(), 3)


def test_resposta_atrasada_nao_aparece_no_link_errado(a):
    v = a.vista; assert parar(v, SETE); velha = v._espia["chave"]; mover(v, tela(v, 1, 300, 100)); mover(v, tela(v, 1, *VINTE))
    v._chegou_previa(velha, (v.cartao.img, None, 1)); assert v.cartao.isHidden()


def test_sem_espaco_fica_a_dica(a, monkeypatch):
    foi = []; monkeypatch.setattr(QToolTip, "showText", lambda _p, t, *_: foi.append(t)); v = a.vista; a.resize(700, 480); v.definir_zoom(16); v.mostrar(1, v.link_em(v.itens[1], QPointF(*SETE))["ret"]); esperar(100)
    p = v.viewport().rect().center(); mover(v, p); assert v._espia; esperar(700); assert v.cartao.isHidden(); v.viewportEvent(QHelpEvent(QEvent.ToolTip, p, p)); assert foi == ["Ir para a página 4"]


def test_some_quando_a_janela_perde_a_vez(a):
    assert parar(a.vista, SETE); QGuiApplication.sendEvent(a, QEvent(QEvent.WindowDeactivate)); assert a.vista.cartao.isHidden()


def test_citacao_marcada_tem_previa_e_comentada_mostra_o_comentario(a):
    v = a.vista; uid = a.aba.estado.pags[1].uid; o = v.novo_objeto("grifo", quads=[[178, 328, 240, 328, 178, 342, 240, 342]]); a.aba.somar_objs(uid, [o]); esperar(50); assert parar(v, SETE)
    a.aba.mudar_objs(uid, {o["id"]: {**o, "nota": "ler depois"}}); mover(v, tela(v, 1, 300, 100)); assert not parar_curto(v, SETE)


def test_uma_pagina_por_vez_e_meia_tela(a):
    v = a.vista; v.definir_modo("unica"); v.ir_para(1); esperar(100); assert parar(v, SETE); a.resize(683, 700); esperar(150); assert v.cartao.isHidden() and parar(v, SETE) and v.viewport().rect().contains(v.cartao.geometry())


def test_autor_e_ano(app, tmp_path):
    def refs(p):
        for n, t in enumerate(("Alves, B. (2019). Um.", "Brandao, C. (2020). Dois.", "Castro, D. (2021). Tres.")): p.insert_text((60, 300 + 16 * n), t, fontsize=11)
    img, letras = pagina(tmp_path, refs); r, _ = previa.recortar(img, letras, "Brandão et al., 2020", 60, 300); assert 303 < r.top() < 310


def test_figura_larga_em_pagina_de_duas_colunas(app, tmp_path):
    def pag(p):
        p.draw_rect(R(50, 80, 550, 280), fill=(.6, .6, .9)); p.insert_text((50, 300), "Figura 1. Uma legenda comprida que", fontsize=10); p.insert_text((50, 312), "continua na linha de baixo.", fontsize=10)
        for x in (50, 312): assert p.insert_textbox(R(x, 340, x + 238, 760), FRASE * 9, fontsize=10, align=3) > 0
    r, figura = previa.recortar(*pagina(tmp_path, pag), "Figura 1", 50, 76); assert figura and r.left() <= 50 and r.right() >= 550 and 311 <= r.bottom() < 340


# ================================================================ favoritos
def janela_com(j, d, tmp_path, nome="x.pdf"):
    d.save(str(tmp_path / nome)); j.abrir_arquivo(str(tmp_path / nome)); esperar(150); return j


def paginas(n, texto="Texto da pagina {}"):
    d = pymupdf.open()
    for i in range(n): d.new_page(width=600, height=800).insert_text((60, 100), texto.format(i + 1), fontsize=12)
    return d


def favs(a):
    """[(texto da página, nome)] dos favoritos, na ordem das páginas."""
    e = a.estado; return [("".join(c.c for c in a.acervo.letras(p)).split()[-1] if p.src != "branco" else "", e.favoritos[p.uid]) for p in e.pags if p.uid in e.favoritos]


def por(j, nomes):
    a = j.aba; a.aplicar(replace(a.estado, favoritos={a.estado.pags[i].uid: n for i, n in nomes.items()}), set())


def reabrir(tmp_path, caminho, senha=None):
    from editor.sessao import Aba
    (tmp_path / "abas2").mkdir(exist_ok=True); return Aba.nova(tmp_path / "abas2", caminho, senha)


NOMES_DIFICEIS = ("Conclusão: ação", 'Aspas "duplas" e \\barra\\', "Parenteses ) soltos ((", "Emoji 😀 e 中文", "")


def test_favoritos_voltam_e_nao_mexem_no_sumario(j, tmp_path):
    d = paginas(6); d.set_toc([[1, "Um", 1], [2, "Dois", 3], [1, "Tres", 5]]); janela_com(j, d, tmp_path); toc = j.aba.acervo.sumario()
    por(j, dict(enumerate(NOMES_DIFICEIS))); assert j.aba.sujo; j.aba.salvar(tmp_path / "s.pdf"); a = reabrir(tmp_path, tmp_path / "s.pdf")
    assert favs(a) == [(str(i + 1), n) for i, n in enumerate(NOMES_DIFICEIS)] and a.acervo.sumario() == toc and not a.sujo
    a.aplicar(replace(a.estado, favoritos={}), set()); a.salvar(tmp_path / "s.pdf"); a.fechar(True); b = reabrir(tmp_path, tmp_path / "s.pdf"); assert not b.estado.favoritos; b.fechar(True)  # retirar também é gravado


def test_favorito_acompanha_a_pagina(j, tmp_path):
    janela_com(j, paginas(6), tmp_path); por(j, {1: "dois", 4: "cinco"}); j._mover_paginas([4], 0); j._girar([0], 90); j._inserir_branca(1); assert favs(j.aba) == [("5", "cinco"), ("2", "dois")]
    j.aba.salvar(tmp_path / "s.pdf"); a = reabrir(tmp_path, tmp_path / "s.pdf"); assert favs(a) == [("5", "cinco"), ("2", "dois")] and [p.uid in a.estado.favoritos for p in a.estado.pags][:4] == [True, False, False, True]; a.fechar(True)
    j.aba.acervo.gravar(j.aba.estado, tmp_path / "parte.pdf", j.aba.imagens, [3, 4]); a = reabrir(tmp_path, tmp_path / "parte.pdf"); assert favs(a) == [("2", "dois")]; a.fechar(True)


def test_excluir_leva_o_favorito_e_desfazer_traz(j, tmp_path):
    janela_com(j, paginas(4), tmp_path); por(j, {2: "tres"}); j._excluir([2]); assert not j.aba.estado.favoritos and j.guia.painel.favoritas.count() == 0
    j.desfazer(); assert favs(j.aba) == [("3", "tres")] and j.guia.painel.favoritas.count() == 1; j.desfazer(); assert not j.aba.estado.favoritos and j.guia.painel.favoritas.count() == 0


def test_juntar_traz_os_favoritos_do_outro_pdf(j, tmp_path, monkeypatch):
    from editor import janela_paginas
    janela_com(j, paginas(3, "Outro {}00"), tmp_path, "o.pdf"); por(j, {1: "do outro"}); j.aba.salvar(tmp_path / "o2.pdf"); janela_com(j, paginas(2), tmp_path); por(j, {0: "meu"})
    monkeypatch.setattr(janela_paginas.QFileDialog, "getOpenFileNames", lambda *_: ([str(tmp_path / "o2.pdf")], "")); j._juntar(1); assert favs(j.aba) == [("1", "meu"), ("200", "do outro")]
    j.aba.salvar(tmp_path / "s.pdf"); a = reabrir(tmp_path, tmp_path / "s.pdf"); assert favs(a) == [("1", "meu"), ("200", "do outro")]; a.fechar(True)


def test_favoritos_resistem_a_senha_e_compactar(j, tmp_path):
    from editor.compactar import compactar
    janela_com(j, paginas(4), tmp_path); por(j, {1: "ação", 3: ""}); a = j.aba; a.acervo.gravar(a.estado, tmp_path / "c.pdf", a.imagens, senha="abc"); compactar(str(tmp_path / "c.pdf"), str(tmp_path / "k.pdf"), "forte", "abc")
    b = reabrir(tmp_path, tmp_path / "k.pdf", "abc"); assert favs(b) == [("2", "ação"), ("4", "")]
    b.aplicar(replace(b.estado, favoritos={**b.estado.favoritos, b.estado.pags[0].uid: "mais"}), set()); b.salvar(tmp_path / "k2.pdf"); b.fechar(True); c = reabrir(tmp_path, tmp_path / "k2.pdf", "abc"); assert favs(c) == [("1", "mais"), ("2", "ação"), ("4", "")]; c.fechar(True)


@pytest.mark.parametrize("dados", (True, False))
def test_anonimizar_limpa_os_nomes(j, tmp_path, dados):
    janela_com(j, paginas(3, "Paciente Fulano{} de Tal"), tmp_path); v = j.vista; por(j, {0: "Caso Fulano1 de Tal", 2: "Outro"})
    q = v.aba.acervo.buscar(v.itens[0].pag, "Fulano1 de Tal")[0]; r = R(q[0], q[1], q[6], q[7]); u = j.aba.estado.pags[0].uid
    j.aba.somar_objs(u, [v.novo_objeto("anon", x=r.x0 - 1, y=r.y0 - 1, w=r.width + 2, h=r.height + 2)]); a = j.aba; a.acervo.gravar(a.estado, tmp_path / "s.pdf", a.imagens, dados=dados)
    d = pymupdf.open(tmp_path / "s.pdf"); tudo = "".join(d.xref_object(x) for x in range(1, d.xref_length())) + "".join(d.xref_get_key(d.page_xref(i), "PieceInfo/Caramelo/Private/Favorito")[1] for i in range(3)); assert "Fulano1" not in tudo and "Fulano1".encode("utf-16-be").hex() not in tudo.lower(); d.close()
    b = reabrir(tmp_path, tmp_path / "s.pdf"); nomes = [b.estado.favoritos.get(p.uid) for p in b.estado.pags]; b.fechar(True); assert nomes == ([None] * 3 if dados else ["[anonimizado]", None, "Outro"])


def test_a_janela_de_anonimizar_avisa_dos_favoritos(j, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    visto = []; monkeypatch.setattr(QMessageBox, "exec", lambda m: visto.append(m.checkBox().text())); janela_com(j, paginas(2), tmp_path); j.aba.somar_objs(j.aba.estado.pags[0].uid, [j.vista.novo_objeto("anon", x=50, y=80, w=100, h=30)])
    j._confirmar_anon(j.aba, True); por(j, {0: ""}); j._confirmar_anon(j.aba, True); assert ["favoritos" in t for t in visto] == [False, True]


@pytest.mark.parametrize("valor", ("[1 2]", "5", "<</Private 3>>", "<</Private<</Favorito[(a)]>>>>", "<</Private<</Favorito(%s)>>>>" % ("x" * 9000), "<</Private<</Favorito(a\\000\\n\\tb)>>>>", "<</Private<</Favorito<FEFFD83D>>>>>"))
def test_favorito_malformado_nao_impede_abrir(j, tmp_path, valor):
    d = paginas(2); d.xref_set_key(d.page_xref(0), "PieceInfo", f"<</Caramelo {valor}>>"); janela_com(j, d, tmp_path); a = j.aba; assert len(a.estado.pags) == 2 and all(len(n) <= 120 and "\n" not in n for n in a.estado.favoritos.values())
    por(j, {0: "novo", 1: "dois"}); a.salvar(tmp_path / "s.pdf"); b = reabrir(tmp_path, tmp_path / "s.pdf"); assert favs(b) == [("1", "novo"), ("2", "dois")]; b.fechar(True)


def test_dados_de_outro_programa_na_pagina_ficam(j, tmp_path):
    """Duas páginas podem dividir o mesmo registro: o favorito de uma não pode aparecer na outra."""
    d = paginas(3); x = d.get_new_xref(); d.update_object(x, "<</Illustrator<</LastModified(D:2020)/Private 7>>>>")
    for i in (0, 1): d.xref_set_key(d.page_xref(i), "PieceInfo", f"{x} 0 R")
    janela_com(j, d, tmp_path); por(j, {0: "um"}); j.aba.salvar(tmp_path / "s.pdf"); b = reabrir(tmp_path, tmp_path / "s.pdf"); assert favs(b) == [("1", "um")]; b.fechar(True)
    d = pymupdf.open(tmp_path / "s.pdf"); assert [d.xref_get_key(d.page_xref(i), "PieceInfo/Illustrator/Private")[1] for i in (0, 1)] == ["7", "7"]; d.close()


def test_sessao_da_versao_anterior(j, tmp_path):
    import json
    from editor.sessao import Aba
    janela_com(j, paginas(3), tmp_path); por(j, {1: "dois"}); j.aba.salvar(tmp_path / "s.pdf"); a = reabrir(tmp_path, tmp_path / "s.pdf"); pasta = a.pasta; a.fechar(False)
    f = pasta / "estado.json"; d = json.loads(f.read_text("utf-8")); assert d["estado"].pop("favoritos"); f.write_text(json.dumps(d), "utf-8"); a = Aba.restaurar(pasta); assert favs(a) == [("2", "dois")] and not a.sujo; a.fechar(False)
    a = Aba.restaurar(pasta); assert favs(a) == [("2", "dois")]; a.aplicar(replace(a.estado, favoritos={}), set()); a.fechar(False); a = Aba.restaurar(pasta); assert not a.estado.favoritos; a.fechar(True)  # tirar de propósito não volta


def test_mil_favoritos(app, tmp_path):
    import time
    from editor import favoritos
    from editor.modelo import Pag
    d = pymupdf.open(); [d.new_page() for _ in range(1000)]; pags = [Pag(str(i), "base", i, 595, 842) for i in range(1000)]; t = time.perf_counter()
    favoritos.gravar(d, pags, {p.uid: "n" * 100 for p in pags}); assert len(favoritos.ler(d, pags)) == 1000 and time.perf_counter() - t < 3; d.close()


def ctrl_b(j):
    """A janela dos testes não aparece, e o Qt só entrega atalhos à janela ativa: aciona o próprio atalho."""
    from PySide6.QtGui import QShortcut
    s, = [s for s in j.findChildren(QShortcut) if s.key().toString() == "Ctrl+B"]; s.activated.emit()


def test_ctrl_b_menu_e_lista(j, tmp_path):
    from PySide6.QtWidgets import QMenu
    d = paginas(12); d.set_toc([[1, "Um", 1]]); janela_com(j, d, tmp_path); pa, v = j.guia.painel, j.vista; j._painel(); pa.mostrar(1); esperar(50); assert pa.sem_fav.isVisible() and not pa.favoritas.isVisible() and pa.toc.isVisible()
    v.ir_para(3); ctrl_b(j); f = pa.favoritas; assert f.isVisible() and [f.item(k).text() for k in range(f.count())] == ["Página 4"] and "Página 4" in j.recado.text() and v.ferramenta == "selecionar"
    m = QMenu(); j._acoes_paginas(m, [3]); assert "Retirar dos favoritos" in [x.text() for x in m.actions()]; m = QMenu(); j._acoes_paginas(m, [3, 7]); next(x for x in m.actions() if x.text() == "Adicionar aos favoritos").trigger(); assert f.count() == 2
    v.ir_para(0); QTest.mouseClick(f.viewport(), Qt.LeftButton, Qt.NoModifier, f.visualItemRect(f.item(1)).center()); assert v.atual == 7
    f.setCurrentRow(0); f.editItem(f.item(0)); from PySide6.QtWidgets import QLineEdit
    e = f.findChild(QLineEdit); e.setText("  Tabela\u0007 dos   resultados "); QTest.keyClick(e, Qt.Key_Return); esperar(50); assert f.item(0).text() == "Tabela dos resultados"
    j._mover_paginas([7], 0); assert [f.item(k).text() for k in range(2)] == ["Página 1", "Tabela dos resultados"]  # sem nome próprio, o número acompanha
    pa._renomear(f.item(1).data(Qt.UserRole)[0], ""); esperar(30); assert f.item(1).text() == "Página 5"; f.setCurrentRow(0); QTest.keyClick(f, Qt.Key_Delete); assert f.count() == 1
    QTest.keyClick(v, Qt.Key_B); assert v.ferramenta == "borracha"  # a tecla sozinha continua sendo a da borracha


def test_ctrl_b_enquanto_escreve_nao_favorita(j):
    v = j.vista; o = v.novo_objeto("texto", texto="abc", x=100, y=300, w=150, h=30); j.aba.somar_objs(j.aba.estado.pags[0].uid, [o]); v.editar_texto(v.itens[0], o); assert v.editor; ctrl_b(j); assert not j.aba.estado.favoritos


def test_pdf_assinado_pergunta_antes_de_favoritar(j, tmp_path):
    janela_com(j, paginas(2), tmp_path); a = j.aba; a.assinado, resposta = True, [False]; a.pedir_copia = lambda: resposta[0]; j._favoritar([0]); assert not a.estado.favoritos and "adicionada" not in j.recado.text(); resposta[0] = True; j._favoritar([0]); assert a.estado.favoritos


def test_nome_do_favorito_nao_e_formatacao(j, tmp_path):
    from PySide6.QtGui import Qt as Texto
    janela_com(j, paginas(2), tmp_path); por(j, {0: '<img src="http://x.invalid/a.png">'}); assert not Texto.mightBeRichText(j.guia.painel.favoritas.item(0).toolTip()) or "&lt;" in j.guia.painel.favoritas.item(0).toolTip()


# ================================================================ lista de marcações
def marcado(tmp_path=None, muda=None):
    """0: realce com comentário, sublinhado e riscado de fora, caneta e quadro; 1: comentário solto; 2: nada."""
    d = pymupdf.open()
    for _ in range(3): d.new_page(width=600, height=800).insert_textbox(R(60, 80, 540, 700), FRASE * 8, fontsize=12)
    p = d[0]; q = p.search_for("estudos anteriores"); a = p.add_highlight_annot(q[0]); a.set_colors(stroke=(1, .7, .82)); a.set_info(content="Ver o de 2021"); a.update()
    for f, k in ((p.add_underline_annot, 1), (p.add_strikeout_annot, 2)): f(q[k]).update()
    p.add_ink_annot([[(100, 720), (200, 740)]]).update(); p.add_rect_annot(R(300, 710, 400, 760)).update(); p.add_freetext_annot(R(420, 710, 520, 760), "caixa").update()
    d[1].add_text_annot((300, 40), "Pergunta para a aula").update()
    if muda: muda(d)
    return d


def abrir_marcas(j):
    if not j._painel_visivel(): j._painel()
    m = j.guia.painel.marcas; j.guia.painel.mostrar(2); assert pronta(m); return m


def pronta(m):
    esperar(100); return ate(lambda: not m._pausa.isActive() and not m.colhedor.isRunning() and not m._velha, 20) and (esperar(20) or True)


def linhas(m):
    ds = [m.lista.item(k).data(Qt.UserRole) for k in range(m.lista.count())]; return [(x["i"] + 1, x["t"], x["texto"], x["dito"]) for x in ds]


def test_entram_as_combinadas_e_so_elas(j, tmp_path):
    janela_com(j, marcado(), tmp_path); v, u = j.vista, j.aba.estado.pags[2].uid; q = [[60, 84, 200, 84, 60, 98, 200, 98]]
    tracos = dict(x=60, y=300, w=100, h=20, tracos=[[(0, 0), (1, 1)]])
    novos = [v.novo_objeto("grifo", quads=q), v.novo_objeto("sublinhado", quads=q), v.novo_objeto("riscado", quads=q), v.novo_objeto("nota", texto="Solto", x=400, y=20, w=20, h=20), v.novo_objeto("texto", texto="nao", x=60, y=400, w=90, h=20), v.novo_objeto("forma", forma="elipse", x=60, y=500, w=90, h=20)]
    from editor import pintura
    novos += [v.novo_objeto(t, **pintura.tracos_rel([[(60, 600), (160, 620), (200, 610)]])) for t in ("marca", "tinta")]; j.aba.somar_objs(u, novos); m = abrir_marcas(j); ls = linhas(m)
    assert [x[:2] for x in ls[:4]] == [(1, "grifo"), (1, "sublinhado"), (1, "riscado"), (2, "nota")] and ls[0][2:] == ("estudos anteriores", "Ver o de 2021") and ls[3][2:] == ("", "Pergunta para a aula")
    assert sorted(x[1] for x in ls[4:]) == ["grifo", "marca", "nota", "riscado", "sublinhado"] and ("marca", "Marca-texto livre") in [x[1:3] for x in ls[4:]] and all(x[2].startswith("O resultado concorda") for x in ls if x[1] in ("grifo", "sublinhado") and x[0] == 3), ls


def test_a_lista_acompanha_as_mudancas(j, tmp_path):
    janela_com(j, paginas(4), tmp_path); m = abrir_marcas(j); assert m.recado.isVisible() and "Nada marcado" in m.recado.text(); v = j.vista
    j._ferramenta("grifo"); from test_tela import arrastar; arrastar(v, tela(v, 0, 61, 96), tela(v, 0, 160, 96)); pronta(m); assert [x[2] for x in linhas(m)] == ["Texto da pagina 1"] and m.lista.isVisible()
    u = j.aba.estado.pags[0].uid; o = j.aba.estado.da_pagina(u)[0]; j.aba.mudar_objs(u, {o["id"]: {**o, "nota": "ler", "cor": "#a5ec8f"}}); pronta(m); assert linhas(m)[0][3] == "ler" and m.lista.item(0).data(Qt.UserRole)["cor"] == "#a5ec8f"
    j._mover_paginas([0], 3); pronta(m); assert linhas(m)[0][0] == 3; j.desfazer(); j.desfazer(); pronta(m); assert linhas(m)[0][::3] == (1, ""); j.desfazer(); pronta(m); assert not m.lista.count() and m.recado.isVisible(); j.refazer(); pronta(m); assert m.lista.count() == 1
    v.selecionar(u, [o["id"]]); v.apagar_selecao(); pronta(m); assert not m.lista.count()


def test_apagar_a_de_outro_programa(j, tmp_path):
    janela_com(j, marcado(), tmp_path); m = abrir_marcas(j); assert m.lista.count() == 4; m.lista.setCurrentRow(0); assert j.vista.sel_ext and j.vista.sel_ext[1]["nota"] == "Ver o de 2021"
    j.vista.apagar_selecao(); pronta(m); assert [x[1] for x in linhas(m)] == ["sublinhado", "riscado", "nota"]; j.desfazer(); pronta(m); assert m.lista.count() == 4


def test_clicar_leva_ao_trecho(j, tmp_path):
    janela_com(j, paginas(30), tmp_path); u = j.aba.estado.pags[25].uid; o = j.vista.novo_objeto("grifo", quads=[[60, 88, 160, 88, 60, 103, 160, 103]]); j.aba.somar_objs(u, [o]); m, v = abrir_marcas(j), j.vista; j._ferramenta("sublinhado")
    QTest.mouseClick(m.lista.viewport(), Qt.LeftButton, Qt.NoModifier, m.lista.visualItemRect(m.lista.item(0)).center()); assert v.sel == [o["id"]] and v.sel_uid == u and v.ferramenta == "selecionar" and v.viewport().rect().contains(tela(v, 25, 110, 95)) and v.atual == 25
    v.ir_para(0); QTest.mouseClick(m.lista.viewport(), Qt.LeftButton, Qt.NoModifier, m.lista.visualItemRect(m.lista.item(0)).center()); assert v.atual == 25  # clicar de novo na mesma linha volta a ela


def test_filtros(j, tmp_path):
    janela_com(j, paginas(3), tmp_path); v = j.vista; q = [[60, 88, 160, 88, 60, 103, 160, 103]]
    for i, (cor, nota) in enumerate((("#ffe45c", "a"), ("#ffe65c", ""), ("#a5ec8f", "b"))): j.aba.somar_objs(j.aba.estado.pags[i].uid, [{**v.novo_objeto("grifo", quads=q), "cor": cor, "nota": nota}])
    m = abrir_marcas(j); assert len(m._amostras) == 2 and m.b_nota.isVisible()  # os dois amarelos são um só para quem olha
    m._amostras[0].click(); assert [x[0] for x in linhas(m)] == [3]; m.b_nota.click(); m._amostras[0].click(); assert [x[0] for x in linhas(m)] == [1, 3]; [b.click() for b in m._amostras]; assert not m.lista.count() and "filtro" in m.recado.text()
    j.desfazer(); pronta(m); assert not m._amostras and [x[0] for x in linhas(m)] == [1]  # sobrou uma cor: o filtro dela não pode esconder a lista


def test_comeca_recolhido_e_so_le_ao_abrir(j, tmp_path):
    janela_com(j, marcado(), tmp_path); m = j.guia.painel.marcas; esperar(200); assert not j.guia.painel.isVisible() and not m._feito; j._painel(); esperar(150); assert not m._feito; assert abrir_marcas(j).lista.count() == 4


def test_tarja_esconde_da_lista(j, tmp_path):
    janela_com(j, marcado(), tmp_path); m, v = abrir_marcas(j), j.vista; p = j.aba.estado.pags; q = j.aba.acervo.buscar(p[0], "estudos anteriores")[0]
    j.aba.somar_objs(p[0].uid, [v.novo_objeto("anon", x=q[0], y=q[1], w=q[2] - q[0], h=q[5] - q[1])]); j.aba.somar_objs(p[2].uid, [v.novo_objeto("grifo", quads=[q]), v.novo_objeto("anon", x=q[0] - 5, y=q[1], w=60, h=q[5] - q[1])]); pronta(m)
    assert [x[1] for x in linhas(m)] == ["sublinhado", "riscado", "nota"] and "2021" not in str(linhas(m))


def test_ordem_de_leitura_em_duas_colunas(j, tmp_path):
    d = pymupdf.open(); p = d.new_page(width=600, height=800)
    for x, t in ((50, "esquerda"), (312, "direita")):
        for n in range(20): p.insert_text((x, 100 + 20 * n), f"{t}{n} de texto", fontsize=11)
    for t in ("direita2 ", "esquerda15", "esquerda3 "): p.add_highlight_annot(p.search_for(t)[0]).update()
    janela_com(j, d, tmp_path); assert [x[2].split()[0] for x in linhas(abrir_marcas(j))] == ["esquerda3", "esquerda15", "direita2"]


@pytest.mark.parametrize("giro", (0, 90, 270))
def test_trecho_em_pagina_girada_e_recortada(j, tmp_path, giro):
    def muda(d): d[0].set_rotation(giro); d[0].set_cropbox(R(40, 60, 560, 760))
    janela_com(j, marcado(muda=muda), tmp_path); m = abrir_marcas(j); assert linhas(m)[0][2] == "estudos anteriores"; m.lista.setCurrentRow(0); v = j.vista; assert v.sel_ext and v.sel_ext[1]["ret"].intersects(m.lista.item(0).data(Qt.UserRole)["ret"])


def test_palavra_partida_e_pagina_danificada(j, tmp_path, monkeypatch):
    from editor import marcacoes
    d = paginas(3); d[1].insert_text((60, 200), "um exem-", fontsize=12); d[1].insert_text((60, 214), "plo partido", fontsize=12); janela_com(j, d, tmp_path); q = lambda y, w: [60, y - 11, w, y - 11, 60, y + 3, w, y + 3]  # noqa: E731
    for i, qs in ((0, [q(100, 200)]), (1, [q(200, 200), q(214, 200)]), (2, [q(100, 200)])): j.aba.somar_objs(j.aba.estado.pags[i].uid, [j.vista.novo_objeto("grifo", quads=qs)])
    original = marcacoes.colher; monkeypatch.setattr(marcacoes, "colher", lambda a, p, o: 1 / 0 if p.idx == 0 else original(a, p, o)); assert [x[2] for x in linhas(abrir_marcas(j))] == ["um exemplo partido", "Texto da pagina 3"]


def test_livro_grande_nao_trava(j, tmp_path):
    import time
    d = paginas(1000)
    for p in d:
        for n in range(3): p.insert_text((60, 200 + 40 * n), "Um trecho qualquer do livro", fontsize=11); p.add_highlight_annot(R(60, 190 + 40 * n, 200, 204 + 40 * n))
    janela_com(j, d, tmp_path); j._painel(); m, vao, antes = j.guia.painel.marcas, [], [time.perf_counter()]
    from PySide6.QtCore import QTimer
    def bate(): t = time.perf_counter(); vao.append(t - antes[0]); antes[0] = t
    r = QTimer(interval=5); r.timeout.connect(bate); j.guia.painel.mostrar(2); antes[0] = time.perf_counter(); r.start(); assert ate(lambda: m.lista.count() == 3000 and not m.colhedor.isRunning(), 30); esperar(50); r.stop(); print("maior pausa", max(vao)); assert max(vao) < 1
    t = time.perf_counter(); u = j.aba.estado.pags[500].uid; j.aba.somar_objs(u, [j.vista.novo_objeto("nota", texto="nova", x=10, y=10, w=20, h=20)]); assert ate(lambda: m.lista.count() == 3001); print("mudar uma", time.perf_counter() - t); assert time.perf_counter() - t < 1.5


def test_fechar_durante_a_leitura(j, tmp_path):
    janela_com(j, paginas(300), tmp_path); j._painel(); j.guia.painel.mostrar(2); assert j.guia.painel.marcas.colhedor.isRunning(); j.fechar_guia(j.abas.currentIndex()); esperar(100); assert len(j.guias) == 1


def test_comentario_nao_e_formatacao(j, tmp_path):
    def muda(d): d[2].add_text_annot((100, 40), '<img src="http://x.invalid/a.png"> <b>oi</b>').update()
    janela_com(j, marcado(muda=muda), tmp_path); m = abrir_marcas(j); assert "<img" not in m.lista.item(m.lista.count() - 1).toolTip()


def test_reticencias_sempre_aparecem(app):
    """Um corte podia sair sem elas quando o sinal não cabia no lugar das duas últimas letras."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QFont, QImage, QPainter, QTextLayout
    from editor import pecas
    vistos = []; original = QTextLayout.draw
    class L(QTextLayout):
        def draw(self, *a): vistos.append((self.text(), sum(self.lineAt(k).textLength() for k in range(self.lineCount())))); original(self, *a)
    antes, pecas.QTextLayout = pecas.QTextLayout, L
    try:
        img = QImage(400, 100, QImage.Format_RGB32); p = QPainter(img); t = "Comparar com o grupo da manhã, que teve outra média de acertos e dormiu menos horas"
        for w in range(80, 300): pecas.em_linhas(p, QFont("Arial", 10), t, QRectF(0, 0, w, 60), 16, 2)
        p.end()
    finally: pecas.QTextLayout = antes
    assert len(vistos) == 220 and all((x.endswith("…") or x == t) and n == len(x) for x, n in vistos)


def test_marcas_do_app_em_pdf_assinado(j, tmp_path):
    """Em um PDF assinado, o que o app marcou antes continua como anotação do arquivo, e a lista precisa reconhecer."""
    from editor import pintura
    from editor.pdfio import Acervo
    janela_com(j, paginas(1), tmp_path); v = j.vista; t = pintura.tracos_rel([[(60, 600), (160, 620), (200, 610)]])
    j.aba.somar_objs(j.aba.estado.pags[0].uid, [v.novo_objeto("marca", **t), v.novo_objeto("tinta", **t), {**v.novo_objeto("grifo", quads=[[60, 88, 160, 88, 60, 103, 160, 103]]), "nota": "ação"}, v.novo_objeto("nota", texto="solta", x=300, y=300, w=20, h=20)])
    (tmp_path / "p").mkdir(); j.aba.salvar(tmp_path / "p" / "base.pdf"); a = Acervo(tmp_path / "p"); pg, = a.abrir("base"); ms = a.marcacoes(pg); a.fechar()
    assert sorted((m["t"], m["nota"]) for m in ms) == [("grifo", "ação"), ("marca", ""), ("nota", "solta")] and next(m for m in ms if m["t"] == "grifo")["cor"] == v.novo_objeto("grifo")["cor"]


# ================================================================ achados da revisão da etapa 4
@pytest.mark.parametrize("valor", ("5", "[1 2]", "999 0 R", "<</Illustrator<</Private<FF00FE41>/B(a\\(b\\))>>>>", "<</Caramelo 999 0 R>>"))
@pytest.mark.parametrize("indireto", (False, True))
def test_dados_de_pagina_danificados_nao_impedem_salvar(app, valor, indireto):
    """Uma referência a um objeto que não existe parava o salvamento."""
    from editor import favoritos
    from editor.modelo import Pag
    d = paginas(2)
    if indireto and valor != "999 0 R": x = d.get_new_xref(); d.update_object(x, valor); valor = f"{x} 0 R"
    for i in (0, 1): d.xref_set_key(d.page_xref(i), "PieceInfo", valor)
    ps = [Pag(str(i), "base", i, 600, 800) for i in (0, 1)]; assert favoritos.ler(d, ps) == {}
    favoritos.gravar(d, ps, {"0": "um"}); d = pymupdf.open("pdf", d.tobytes(garbage=3)); assert favoritos.ler(d, ps) == {"0": "um"}
    assert "Illustrator" not in str(valor) or d.xref_get_key(d.page_xref(0), "PieceInfo/Illustrator/Private")[0] == "string"


def test_menu_do_favorito(j, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QLineEdit, QMenu
    janela_com(j, paginas(3), tmp_path); por(j, {0: "um", 2: "tres"}); j._painel(); j.guia.painel.mostrar(1); esperar(50); f = j.guia.painel.favoritas; vistos = []
    escolher = [0]
    class Menu(QMenu):
        def exec(self, *_): vistos.append([x.text().split("\t")[0] for x in self.actions()]); self.actions()[escolher[0]].trigger()
    from editor import favoritos; monkeypatch.setattr(favoritos, "QMenu", Menu)
    f._menu(f.visualItemRect(f.item(1)).center()); assert vistos == [["Mudar o nome", "Retirar dos favoritos"]]; e = f.findChild(QLineEdit); assert e.text() == "tres"; e.setText("outro"); QTest.keyClick(e, Qt.Key_Escape); esperar(30); assert favs(j.aba)[1][1] == "tres"
    escolher[0] = 1; f._menu(f.visualItemRect(f.item(0)).center()); assert favs(j.aba) == [("3", "tres")]; f._menu(QPoint(5, 5000)); assert len(vistos) == 2


def marcar_em(j, i, cor="#ffe45c", nota=""):
    o = {**j.vista.novo_objeto("grifo", quads=[[60, 88, 160, 88, 60, 103, 160, 103]]), "cor": cor, "nota": nota}; j.aba.somar_objs(j.aba.estado.pags[i].uid, [o]); return o


def test_tab_nao_leva_a_pagina(j, tmp_path):
    """Passar pela lista com a tecla Tab trocava de página e de ferramenta."""
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtWidgets import QApplication
    janela_com(j, paginas(30), tmp_path); [marcar_em(j, i) for i in (25, 28)]; m, v = abrir_marcas(j), j.vista; v.ir_para(3); j._ferramenta("grifo")
    QApplication.sendEvent(m.lista, QFocusEvent(QEvent.FocusIn, Qt.TabFocusReason)); esperar(30); assert (v.atual, v.ferramenta) == (3, "grifo") and m.lista.currentRow() == 0
    QTest.keyClick(m.lista, Qt.Key_Return); assert (v.atual, v.ferramenta) == (25, "selecionar"); QTest.keyClick(m.lista, Qt.Key_Down); assert v.atual == 28 and len(v.sel) == 1


def test_delete_na_lista_apaga_so_a_selecionada(j, tmp_path):
    janela_com(j, paginas(5), tmp_path); [marcar_em(j, i) for i in (0, 1, 3)]; m = abrir_marcas(j); QTest.keyClick(m.lista, Qt.Key_Delete); pronta(m); assert m.lista.count() == 3
    m.lista.setCurrentRow(1); QTest.keyClick(m.lista, Qt.Key_Delete); pronta(m); assert [x[0] for x in linhas(m)] == [1, 4] and not m.lista.selectedItems()
    QTest.keyClick(m.lista, Qt.Key_Delete); pronta(m); assert m.lista.count() == 2; j.desfazer(); pronta(m); assert m.lista.count() == 3  # a segunda tecla não leva a vizinha


def test_delete_na_lista_apaga_a_de_outro_programa(j, tmp_path):
    janela_com(j, marcado(), tmp_path); m = abrir_marcas(j); m.lista.setCurrentRow(1); QTest.keyClick(m.lista, Qt.Key_Delete); pronta(m); assert [x[1] for x in linhas(m)] == ["grifo", "riscado", "nota"]


def test_filtro_resiste_a_outro_tom_da_mesma_cor(j, tmp_path):
    janela_com(j, paginas(3), tmp_path); marcar_em(j, 1); marcar_em(j, 2, "#a5ec8f"); m = abrir_marcas(j); m._amostras[0].click(); assert [x[0] for x in linhas(m)] == [3]
    marcar_em(j, 0, "#ffe65c"); pronta(m); assert [x[0] for x in linhas(m)] == [3] and [b.isChecked() for b in m._amostras] == [False, True]


def test_filtro_de_comentario_se_desliga_sozinho(j, tmp_path):
    janela_com(j, paginas(3), tmp_path); marcar_em(j, 0); marcar_em(j, 1, nota="ler"); m = abrir_marcas(j); m.b_nota.click(); assert [x[0] for x in linhas(m)] == [2]; j.desfazer(); pronta(m); assert [x[0] for x in linhas(m)] == [1] and not m.b_nota.isChecked()


@pytest.mark.parametrize("cor,sai", (("[.5]", "#808080"), ("[0 0 1 0]", "#ffff00"), ("[1 0 0]", "#ff0000"), ("[]", "#7d8590")))
def test_cor_em_cinza_ou_cmyk(j, tmp_path, cor, sai):
    def muda(d): p = d[0]; a = next(p.annots()); d.xref_set_key(a.xref, "C", cor)
    janela_com(j, marcado(muda=muda), tmp_path); assert abrir_marcas(j).lista.item(0).data(Qt.UserRole)["cor"] == sai


def test_comentario_que_repete_o_trecho(j, tmp_path):
    def muda(d): p = d[0]; a = next(p.annots()); a.set_info(content="estudos\ranteriores"); a.update()
    janela_com(j, marcado(muda=muda), tmp_path); assert linhas(abrir_marcas(j))[0][2:] == ("estudos anteriores", "")


def test_palavra_por_palavra_e_metade_de_palavra(j, tmp_path):
    d = paginas(2); d[1].insert_text((60, 200), "um exem-", fontsize=12); d[1].insert_text((60, 214), "plo partido", fontsize=12); janela_com(j, d, tmp_path); ps = j.aba.estado.pags; q = lambda t: list(j.aba.acervo.buscar(ps[0], t)[0])  # noqa: E731
    j.aba.somar_objs(ps[0].uid, [j.vista.novo_objeto("grifo", quads=[q("Texto"), q("da"), q("pagina")])]); j.aba.somar_objs(ps[1].uid, [j.vista.novo_objeto("grifo", quads=[[60, 189, 200, 189, 60, 203, 200, 203]])])
    assert [x[2] for x in linhas(abrir_marcas(j))] == ["Texto da pagina", "um exem-"]


def test_leitor_de_tela_ouve_o_tipo(j, tmp_path):
    janela_com(j, marcado(), tmp_path); m = abrir_marcas(j); ditos = [m.lista.item(k).data(Qt.AccessibleTextRole) for k in range(4)]
    assert ditos == ["Página 1: Marca-texto. estudos anteriores. Ver o de 2021", "Página 1: Sublinhado. estudos anteriores", "Página 1: Riscado. estudos anteriores", "Página 2: Comentário. Pergunta para a aula"]


def test_anotacao_quebrada_nao_leva_as_outras(j, tmp_path):
    def muda(d):
        p = d[2]
        for q in ("[1 2 3]", "(x)", "[/a/b/c/d/e/f/g/h]"): d.xref_set_key(p.add_highlight_annot(R(60, 84, 200, 98)).xref, "QuadPoints", q)
        x = d.get_new_xref(); d.update_object(x, "<</Type/Annot/Subtype/Highlight>>"); d.xref_set_key(p.xref, "Annots", d.xref_get_key(p.xref, "Annots")[1][:-1] + f" {x} 0 R 9999 0 R]")
    janela_com(j, marcado(muda=muda), tmp_path); o = marcar_em(j, 2); m = abrir_marcas(j); assert o["id"] in [m.lista.item(k).data(Qt.UserRole)["id"] for k in range(m.lista.count())]


@pytest.mark.parametrize("modo", ("continua", "unica"))
@pytest.mark.parametrize("giro", (90, 180))
def test_clicar_mostra_em_pagina_girada(j, tmp_path, giro, modo):
    janela_com(j, paginas(8), tmp_path); v = j.vista; j.aba.somar_objs(j.aba.estado.pags[5].uid, [v.novo_objeto("grifo", quads=[[60, 700, 160, 700, 60, 715, 160, 715]])]); j._girar([5], giro)
    if modo == "unica": v.definir_modo("unica")
    m = abrir_marcas(j); v.ir_para(0); m.lista.setCurrentRow(0); esperar(30); it = v.itens[5]; assert v.viewport().rect().contains(v.mapFromScene(it.mapToScene(it.transf.map(QPointF(110, 707)))))
