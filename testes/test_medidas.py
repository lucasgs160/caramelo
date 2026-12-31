"""Cortar páginas e mudar o tamanho delas: o que se vê, o que vai para o arquivo e o que acompanha a página."""
from dataclasses import replace

import numpy as np
import pymupdf
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from editor import medidas
from editor.pdfio import compor
from editor.sessao import Aba, nova_pagina_branca

A4 = (595.276, 841.89)


def cortar(e, pag, r, **k): return medidas.mudar(e, [(pag, medidas.corte(pag, r))], **k)
def redimensionar(e, pag, *k): return medidas.mudar(e, [(pag, medidas.folha_nova(pag, *k))])


def mat(img):
    img = img.convertToFormat(QImage.Format_RGB888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, : img.width() * 3].reshape(img.height(), img.width(), 3).astype(int)


def blocos(a, n=10):
    """Médias de n por n: a borda de uma letra varia de um ponto a outro, o lugar das coisas não."""
    h, w = a.shape[0] // n * n, a.shape[1] // n * n
    return a[:h, :w].reshape(h // n, n, w // n, n, 3).mean((1, 3))


def rico(c, uu=0, caixa=None, giro=0):
    """Texto, degradê, textura, marcações, campo, link, sumário e nome, tudo na primeira página."""
    d = pymupdf.open(); d.new_page(width=600, height=800); d.new_page(width=600, height=800); p = d[0]
    p.insert_text((100, 200), "Palavra alvo", fontsize=20); p.draw_rect((95, 300, 205, 360), color=(0, 0, 1), width=2)
    x = p.xref
    sh = d.get_new_xref(); d.update_object(sh, "<</PatternType 2/Shading<</ShadingType 2/ColorSpace/DeviceRGB/Coords[300 0 500 0]/Extend[true true]/Function<</FunctionType 2/Domain[0 1]/C0[1 0 0]/C1[0 0 1]/N 1>>>>>>")
    ti = d.get_new_xref(); d.update_object(ti, "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 1/BBox[0 0 20 20]/XStep 20/YStep 20/Resources<<>>/Matrix[1 0 0 1 300 0]>>"); d.update_stream(ti, b"0 .6 0 rg 0 0 10 10 re f")
    d.xref_set_key(int(d.xref_get_key(x, "Resources")[1].split()[0]), "Pattern", f"<</Pa {sh} 0 R/Pb {ti} 0 R>>")
    pymupdf.TOOLS._insert_contents(p, b"q /Pattern cs /Pa scn 300 500 200 100 re f /Pb scn 300 300 200 100 re f Q", True)
    p.add_highlight_annot(pymupdf.Rect(100, 184, 160, 206)); p.add_ink_annot([[(100, 400), (150, 450), (200, 400)]]); giro or p.add_text_annot((400, 100), "nota")  # o balão tem tamanho fixo e não gira com a página
    w = pymupdf.Widget(); w.field_type, w.field_name, w.rect, w.text_fontsize, w.field_value = 7, "campo", pymupdf.Rect(100, 500, 250, 520), 12, "valor"; p.add_widget(w)
    p.insert_link({"kind": 2, "uri": "https://exemplo.com", "from": pymupdf.Rect(100, 600, 200, 620)}); q = d[1]
    q.insert_link({"kind": 1, "page": 0, "to": pymupdf.Point(100, 184), "from": pymupdf.Rect(10, 10, 60, 30)}); d.set_toc([[1, "Alvo", 1, {"kind": 1, "page": 0, "to": pymupdf.Point(100, 184)}]])
    if uu: d.xref_set_key(x, "UserUnit", str(uu))
    if caixa: d.xref_set_key(x, "CropBox", caixa)
    if giro: d.xref_set_key(x, "Rotate", str(giro))
    d.save(c); d.close()


def onde(p, k, dx, dy):
    """O que a página diz sobre cada coisa, levado à nova medida."""
    m = pymupdf.Matrix(k, 0, 0, k, dx, dy)
    return [p.search_for("Palavra")[0] * m, *(a.rect * m for a in p.annots() if a.type[0] != 0), *(w.rect * m for w in p.widgets()), *(l["from"] * m for l in p.get_links())]


def perto(a, b, f=1.):
    return len(a) == len(b) and all(max(abs(x - y) for x, y in zip(r, s)) < f for r, s in zip(a, b))


@pytest.mark.parametrize("extra", [{}, {"uu": 2}, {"caixa": "[50 40 560 780]"}, {"giro": 90}, {"giro": 270, "caixa": "[50 40 560 780]"}])
@pytest.mark.parametrize("como", ["corta", "aumenta", "diminui", "folga", "corta e aumenta"])
def test_tudo_acompanha_a_pagina(app, tmp_path, extra, como):
    rico(tmp_path / "a.pdf", **extra); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None); e, pag = a.estado, a.estado.pags[0]; w, h = pag.tam
    antes = onde(a.acervo._pag("base", 0), 1, 0, 0); cheia = mat(compor(a.acervo, e, 0, 1, a.imagens, "tela"))
    n = {"corta": lambda: cortar(e, pag, QRectF(30, 60, w - 70, h - 90)), "aumenta": lambda: redimensionar(e, pag, 842, 1191), "diminui": lambda: redimensionar(e, pag, 420, 595),
         "folga": lambda: redimensionar(e, pag, w + 100, h + 200, False), "corta e aumenta": lambda: redimensionar(c := cortar(e, pag, QRectF(30, 60, w - 70, h - 90)), c.pags[0], 842, 1191)}[como]()
    a.aplicar(n); k, dx, dy, nw, nh, _ = n.medidas["base|0"]; g = n.pags[0]; p = a.acervo._pag("base", 0)
    assert (round(p.rect.width, 2), round(p.rect.height, 2)) == (round(g.w, 2), round(g.h, 2)) == (round(nw, 2), round(nh, 2))
    levados = [r * pymupdf.Matrix(k, 0, 0, k, dx, dy) for r in antes]; dentro = [r for r in levados if r in p.rect]
    agora = [r for r in onde(p, 1, 0, 0) if r in p.rect]; assert perto(agora, dentro, 1.5 * k), (agora, dentro)
    p = None; tela = compor(a.acervo, n, 0, 1, a.imagens, "tela")
    # a imagem também: a página antiga, encolhida ou aumentada, tem de casar com a nova
    a.salvar(tmp_path / "b.pdf"); d = pymupdf.open(tmp_path / "b.pdf"); q = d[0]; assert q.rotation == pag.rot and (round(q.rect.width), round(q.rect.height)) == (round(g.tam[0]), round(g.tam[1]))
    s = q.get_pixmap(); gravada = mat(QImage(s.samples, s.width, s.height, s.stride, QImage.Format_RGB888).copy()); dif = float(abs(blocos(gravada) - blocos(mat(tela)[:s.height, :s.width])).max()); assert dif < 60
    alvo = d.get_toc(simple=False)[0][3]["to"]; s = q = None; d = pymupdf.open(tmp_path / "b.pdf"); q = d[0]; achado = q.search_for("Palavra")[0]; assert extra or max(abs(alvo.x - achado.x0), abs(alvo.y - 5.5 * k - achado.y0)) < 1
    m = [medidas.pintura.exibicao(g.w, g.h, g.rot).inverted()[0].map(x + .5, y + .5) for x, y in ((g.tam[0] / 2, g.tam[1] / 2), (g.tam[0] / 2 + 60 * k, g.tam[1] / 2 + 40 * k), (g.tam[0] * .4, g.tam[1] * .62))]
    v = medidas.pintura.exibicao(pag.w, pag.h, pag.rot); depois = mat(tela)
    for x, y in m:
        ox, oy = v.map((x - dx) / k, (y - dy) / k); u = medidas.pintura.exibicao(g.w, g.h, g.rot).map(x, y)
        if 3 < ox < w - 3 and 3 < oy < h - 3: dif = float(abs(cheia[int(oy) - 2:int(oy) + 3, int(ox) - 2:int(ox) + 3].mean((0, 1)) - depois[int(u[1]) - 2:int(u[1]) + 3, int(u[0]) - 2:int(u[0]) + 3].mean((0, 1))).max()); assert dif < 70
    a.desfazer(); voltou = onde(a.acervo._pag("base", 0), 1, 0, 0); assert perto(voltou, antes, .01); assert abs(mat(compor(a.acervo, a.estado, 0, 1, a.imagens, "tela")) - cheia).max() == 0


def test_link_de_pagina_girada_depois_de_reabrir(app, tmp_path):
    """O PDF é aberto de novo por dentro ao guardar o OCR e ao cortar: os links tinham de ser lidos com a página em pé."""
    rico(tmp_path / "a.pdf", giro=90); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None); pag = a.estado.pags[0]; antes = a.acervo.links(pag)[0]["ret"]
    a.aplicar(cortar(a.estado, pag, QRectF(0, 0, 700, 500))); a.desfazer(); assert a.acervo.links(pag)[0]["ret"] == antes == QRectF(100, 600, 100, 20)


def test_objetos_do_app_e_ocr_vao_junto(app, tmp_path):
    rico(tmp_path / "a.pdf"); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None); pag = a.estado.pags[0]; u = pag.uid
    objs = [{"id": "g", "t": "grifo", "quads": [[100, 184, 160, 184, 100, 206, 160, 206]], "cor": "#ffee00", "opac": 1, "rot": 0},
            {"id": "t", "t": "texto", "texto": "uma linha que quebra em duas ou três aqui", "x": 300, "y": 600, "w": 100, "h": 60, "tam": 12, "fonte": "Arial", "cor": "#000000", "rot": 0, "opac": 1, "alinhar": "esq"},
            {"id": "f", "t": "forma", "forma": "retangulo", "x": 95, "y": 300, "w": 110, "h": 60, "esp": 2, "cor": "#ff0000", "rot": 0, "opac": 1}]
    a.somar_objs(u, objs); from editor.modelo import gravar_json; a.acervo.pasta_ocr.mkdir(exist_ok=True); gravar_json(a.acervo.pasta_ocr / "base_0.json", [{"t": 10, "d": [1, 0], "p": [["lida", 200, 700, 17]]}]); a.acervo.lidas.add(("base", 0))
    from editor import pintura; linhas = lambda o: round((pintura.altura_texto(o) - 2 * pintura.folga(o)) / o["tam"], 1)
    n0 = linhas(objs[1]); assert n0 > 2
    e = redimensionar(cortar(a.estado, pag, QRectF(50, 100, 500, 650)), replace(pag, w=500, h=650), 1000, 1400); a.aplicar(e); k, dx, dy, *_ = e.medidas["base|0"]; assert k == 2 and (dx, dy) == (-100, -150)
    g, t, f = a.estado.da_pagina(u); assert g["quads"][0][:2] == [100, 218] and (f["x"], f["y"], f["w"], f["esp"]) == (90, 450, 220, 4) and t["tam"] == 24 and linhas(t) == n0
    lida = [x for x in a.acervo.letras(a.estado.pags[0]) if x.c == "l"][-1]; assert (round(lida.ox), round(lida.oy), lida.tam) == (300, 1250, 20)
    a.salvar(tmp_path / "b.pdf"); r = pymupdf.open(tmp_path / "b.pdf")[0].search_for("lida")[0]; assert abs(r.x0 - 300) < 1 and r.y0 < 1250 < r.y1
    b = Aba.nova(tmp_path / "outras", tmp_path / "b.pdf", None); assert not b.estado.medidas and b.estado.pags[0].w == 1000 and [o["t"] for o in b.estado.da_pagina(b.estado.pags[0].uid)] == ["grifo", "texto", "forma"]


def test_o_cortado_continua_escondido_e_pode_voltar(app, tmp_path):
    d = pymupdf.open(); p = d.new_page(width=600, height=800); p.insert_text((10, 30), "segredo", fontsize=14); p.insert_text((200, 400), "corpo", fontsize=14); d.save(tmp_path / "a.pdf"); d.close()
    a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None); pag = a.estado.pags[0]; preto = lambda e: (mat(compor(a.acervo, e, 0, 1, a.imagens)) < 128).any(2)
    e = cortar(a.estado, pag, QRectF(100, 100, 400, 600)); a.aplicar(e); assert a.acervo.folha(e.pags[0]) == QRectF(-100, -100, 600, 800)
    e = redimensionar(e, e.pags[0], 600, 800, False); a.aplicar(e); m = preto(e); assert not m[:60, :90].any() and m[380:405, 200:260].any()  # a folha cresceu, e a margem não reapareceu
    a.salvar(tmp_path / "b.pdf"); s = pymupdf.open(tmp_path / "b.pdf")[0].get_pixmap(clip=(0, 0, 90, 60)); assert s.is_unicolor
    e = cortar(e, e.pags[0], a.acervo.folha(e.pags[0]), mostrar=True); a.aplicar(e); assert preto(e)[:60, :90].any()


def test_o_que_foi_mudado_volta_ao_abrir_o_app(app, tmp_path):
    rico(tmp_path / "a.pdf"); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None); e = redimensionar(a.estado, a.estado.pags[0], *A4); a.aplicar(e); im = mat(compor(a.acervo, e, 0, 1, a.imagens)); a.fechar(False)
    b = Aba.restaurar(a.pasta, {}); assert b.estado.medidas == e.medidas and (mat(compor(b.acervo, b.estado, 0, 1, b.imagens)) == im).all()


def test_pagina_em_branco_e_pdf_juntado(app, tmp_path):
    rico(tmp_path / "a.pdf"); rico(tmp_path / "c.pdf", giro=90); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None); a.aplicar(a.estado.com_pags(a.estado.pags + (nova_pagina_branca(300, 300),) + tuple(a.inserir_pdf(tmp_path / "c.pdf"))))
    e = a.estado
    for p in e.pags: e = redimensionar(e, p, *A4)
    a.aplicar(e); a.salvar(tmp_path / "b.pdf"); d = pymupdf.open(tmp_path / "b.pdf"); assert {(round(p.rect.width), round(p.rect.height)) for p in d} == {(595, 842)} and len(d) == 5
    q = d[3]; assert q.rotation == 90 and q.search_for("Palavra") and next(q.annots()).rect.width > 20 and q.get_links()[0]["uri"]


def test_estilo_e_caixas_divididos_mudam_uma_vez_so(tmp_path):
    """Há programas que gravam uma borda ou uma caixa só, usada por várias marcações e páginas."""
    d = pymupdf.open(); xs = []
    for _ in range(2):
        p = d.new_page(width=600, height=800)
        for y in (50, 150): n = p.add_rect_annot((50, y, 150, y + 40)); n.set_border(width=2); n.update(); xs.append(n.xref)
    b, c = d.get_new_xref(), d.get_new_xref(); d.update_object(b, "<</W 2/S/S>>"); d.update_object(c, "[10 10 590 790]")
    for x in xs: d.xref_set_key(x, "BS", f"{b} 0 R")
    for i in range(2): d.xref_set_key(d.page_xref(i), "TrimBox", f"{c} 0 R")
    medidas.aplicar(d, {0: [2, 0, 0, 1200, 1600, None]}); d = pymupdf.open(stream=d.tobytes())
    assert [n.border["width"] for n in d[0].annots()] == [4, 4] and [n.border["width"] for n in d[1].annots()] == [2, 2]
    assert tuple(d[0].trimbox) == (20, 20, 1180, 1580) and tuple(d[1].trimbox) == (10, 10, 590, 790)
