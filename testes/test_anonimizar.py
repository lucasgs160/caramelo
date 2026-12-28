"""O que foi marcado precisa sumir do arquivo inteiro, e o resto da página não pode sair do lugar."""
import io
import pymupdf, pytest
from PIL import Image, ImageDraw
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox
from editor import anonimizar as A
from editor.sessao import Aba
from test_tela import arrastar, ate, esperar, j, objs, tela  # noqa: F401

S = "SEGREDO"

def anon(i, x, y, w, h): return {"id": f"a{i}", "t": "anon", "x": x, "y": y, "w": w, "h": h, "rot": 0}

def tudo(c, senha=None) -> bytes:
    """Cada objeto do arquivo, descomprimido, usado ou não."""
    d = pymupdf.open(c)
    if senha: assert d.authenticate(senha)
    s = b"".join(d.xref_object(x).encode() + (d.xref_stream(x) or b"" if d.xref_is_stream(x) else b"") for x in range(1, d.xref_length()))
    s += str(d.metadata).encode() + str(d.get_toc()).encode() + b"".join(p.get_text().encode() for p in d); d.close(); return s

def tem(c, t=S, **k): b = tudo(c, **k); return any(x in b for x in (t.encode(), t.encode().hex().encode(), t.encode().hex().upper().encode(), t.encode("utf-16-be"), t.encode("utf-16-be").hex().encode()))

def salvar(tmp_path, d, marcas, extra=(), pag=0, **k):
    c = tmp_path / "e.pdf"; d.save(str(c)); d.close(); r = tmp_path / "abas"; r.mkdir(exist_ok=True); a = Aba.nova(r, c)
    a.somar_objs(a.estado.pags[pag].uid, [*extra, *marcas]); s = tmp_path / "s.pdf"; a.acervo.gravar(a.estado, s, a.imagens, **k); a.fechar(True); return s

def lugares(p): return [(c["c"], round(c["origin"][0], 1), round(c["origin"][1], 1)) for b in p.get_text("rawdict")["blocks"] for l in b.get("lines", ()) for s in l["spans"] for c in s["chars"] if c["c"] != " "]

def test_palavra_some_e_vizinhas_ficam(app, tmp_path):
    d = pymupdf.open(); d.new_page(); p = d[0]
    for i, t in enumerate((f"antes {i} depois fim" if i != 1 else f"antes {S} depois fim" for i in range(3))): p.insert_text((60, 100 + 12 * i), t, fontsize=12)
    antes = lugares(p); q = p.search_for(S)[0]; s = salvar(tmp_path, d, [anon(1, q.x0, 112 - 9.1, q.width, 11.8)]); d = pymupdf.open(s)
    esperado = list(antes); i = "".join(c[0] for c in antes).index(S); del esperado[i:i + len(S)]; veio = lugares(d[0])
    assert [c[0] for c in veio] == [c[0] for c in esperado] and all(abs(a[1] - b[1]) < .3 and a[2] == b[2] for a, b in zip(veio, esperado)); d.close(); assert not tem(s)

def test_camadas_ocultas_do_arquivo(app, tmp_path):
    d = pymupdf.open(); d.new_page(); d.new_page(); p = d[0]; p.insert_text((60, 200), "x " + S, fontsize=12); c = p.get_contents()[-1]
    d.update_stream(c, b"/Span <</ActualText (" + S.encode() + b" \\(b\\))>> BDC\n" + d.xref_stream(c) + b"\nEMC"); p.insert_text((60, 300), S, fontsize=12, oc=d.add_ocg("o", on=False)); p = d[0]
    w = pymupdf.Widget(); w.field_type = 7; w.field_name = "f"; w.field_value = S; w.rect = pymupdf.Rect(60, 400, 200, 420); p.add_widget(w); p.add_freetext_annot(pymupdf.Rect(60, 440, 200, 460), S)
    p.insert_link({"kind": 2, "from": pymupdf.Rect(60, 400, 200, 420), "uri": "http://x/" + S}); d.set_toc([[1, "Caso " + S, 1], [1, "Outro", 2]]); d.set_metadata({"title": S, "author": "Fulano"})
    s = salvar(tmp_path, d, [anon(1, 55, 188, 120, 16), anon(2, 55, 288, 120, 16), anon(3, 55, 395, 150, 70)]); assert not tem(s) and not tem(s, "Fulano"); d = pymupdf.open(s)
    assert [t[1] for t in d.get_toc()] == [A.SUBSTITUTO, "Outro"] and not list(d[0].widgets()) and not list(d[0].annots()) and not d[0].get_links()

def test_objetos_do_app_sob_a_tarja(app, tmp_path):
    d = pymupdf.open(); d.new_page(); base = {"rot": 0, "opac": 1}
    tx = {**base, "id": "t", "t": "texto", "x": 60, "y": 100, "w": 300, "h": 20, "texto": S + " visivel", "cor": "#000000", "fonte": "Arial", "tam": 12, "alinhar": "esq", "negrito": False, "italico": False, "fundo": "", "traco": "", "esp": 1}
    nt = {**base, "id": "n", "t": "nota", "x": 60, "y": 200, "w": 20, "h": 20, "texto": S, "cor": "#ffe45c"}
    s = salvar(tmp_path, d, [anon(1, 58, 100, 68, 20), anon(2, 55, 195, 30, 30)], [tx, nt]); assert not tem(s); assert "visivel" in pymupdf.open(s)[0].get_text()

def test_pixels_somem_e_foto_nao_incha(app, tmp_path):
    im = Image.effect_noise((900, 900), 40).convert("RGB"); ImageDraw.Draw(im).rectangle((300, 300, 600, 600), fill=(255, 0, 0)); f = io.BytesIO(); im.save(f, "JPEG", quality=85); d = pymupdf.open()
    for i in range(2): d.new_page(width=600, height=600)
    d[0].insert_image(pymupdf.Rect(0, 0, 600, 600), stream=f.getvalue()); s = salvar(tmp_path, d, [anon(1, 195, 195, 210, 210)]); d = pymupdf.open(s)
    for x in range(1, d.xref_length()):  # nenhuma imagem do arquivo, usada ou não, guarda o vermelho
        if d.xref_get_key(x, "Subtype")[1] == "/Image": p = pymupdf.Pixmap(d, x); assert not any(p.pixel(p.width // 2 + k, p.height // 2)[0] > 200 > 100 > p.pixel(p.width // 2 + k, p.height // 2)[1] for k in (0, 5) if p.width > 50)
    assert s.stat().st_size < len(f.getvalue()) * 1.6 and d[0].get_pixmap().pixel(300, 300) == (0, 0, 0)

def test_assinatura_em_curvas_vira_imagem(app, tmp_path):
    d = pymupdf.open(); d.new_page(); p = d[0]; p.insert_text((60, 100), "texto que fica", fontsize=12); sh = p.new_shape()
    for k in range(6): sh.draw_bezier((100 + 20 * k, 300), (105 + 20 * k, 250), (115 + 20 * k, 350), (120 + 20 * k, 300))
    sh.finish(width=1); sh.commit(); s = salvar(tmp_path, d, [anon(1, 130, 260, 50, 80)]); p = pymupdf.open(s)[0]
    assert not any(i[0] == "c" for g in p.get_drawings() for i in g["items"]) and "texto que fica" in p.get_text()

def test_nome_repetido_no_meio_de_paragrafos(app, tmp_path):
    """Cada trecho apagado no meio de uma linha é corrigido, e não só o primeiro: a página continua sendo texto."""
    d = pymupdf.open(); d.new_page(); p = d[0]; p.insert_text((83, 130), "Paciente: " + S, fontsize=13)
    for y, t in ((196, f"Declaramos que {S} esteve nesta clínica na manhã de segunda-feira, das 8h às 10h."), (262, f"A pedido de {S}, este documento não informa o motivo."), (328, f"Se {S} precisar, a via de {S} fica na recepção.")):
        assert p.insert_textbox((83, y, 512, y + 60), t, fontsize=13, lineheight=1.5) >= 0
    qs = p.search_for(S); assert len(qs) == 5; antes = lugares(p)
    fora = lambda x, y: any(q.x0 - .5 <= x < q.x1 - .5 and q.y0 < y < q.y1 for q in qs)
    s = salvar(tmp_path, d, [anon(i, q.x0 - .5, q.y0 + 2, q.width + 1, q.height - 4) for i, q in enumerate(qs)]); assert not tem(s); d = pymupdf.open(s)
    esperado = [c for c in antes if not fora(*c[1:])]; veio = lugares(d[0]); assert not d[0].get_images() and [c[0] for c in veio] == [c[0] for c in esperado]
    assert all(abs(a[1] - b[1]) < .3 and abs(a[2] - b[2]) < .3 for a, b in zip(veio, esperado)); d.close()

def _curvas(p):
    sh = p.new_shape()
    for k in range(6): sh.draw_bezier((100 + 20 * k, 300), (105 + 20 * k, 250), (115 + 20 * k, 350), (120 + 20 * k, 300))
    sh.finish(width=1); sh.commit()

def test_pagina_que_virou_imagem_nao_e_escaneada(app, tmp_path):
    """O texto que sobrou foi gravado junto: não se oferece reconhecer, e a busca não diz que a página ficou de fora."""
    d = pymupdf.open(); d.new_page(); d[0].insert_text((60, 100), "texto que fica", fontsize=12); _curvas(d[0])
    s = salvar(tmp_path, d, [anon(1, 130, 260, 50, 80)]); r = tmp_path / "de_novo"; r.mkdir()
    for vez in range(2):  # ao reabrir e depois de salvar outra vez
        a = Aba.nova(r, s); pag, A_ = a.estado.pags[0], a.acervo
        assert pymupdf.open(s)[0].get_images() and A_.buscar(pag, "texto que fica") and not A_.falta_ler(pag) and not A_.documento_escaneado(a.estado.pags), vez
        s = tmp_path / f"s{vez}.pdf"; a.salvar(s); a.fechar(True)

def test_escaneada_que_virou_imagem_continua_escaneada(app, tmp_path):
    """Sem reconhecimento, a página tem palavras que a busca não vê: o aviso precisa continuar, mesmo com um cabeçalho em texto."""
    f = io.BytesIO(); Image.effect_noise((600, 800), 40).convert("RGB").save(f, "JPEG")
    for i, cabecalho in enumerate(("", "Folha 1")):
        d = pymupdf.open(); d.new_page(width=600, height=800); d[0].insert_image(d[0].rect, stream=f.getvalue()); _curvas(d[0])
        if cabecalho: d[0].insert_text((60, 40), cabecalho, fontsize=12)
        s = salvar(tmp_path, d, [anon(1, 130, 260, 50, 80)]); r = tmp_path / f"r{i}"; r.mkdir(); a = Aba.nova(r, s)
        assert cabecalho in pymupdf.open(s)[0].get_text() and a.acervo.falta_ler(a.estado.pags[0]); a.fechar(True)

def test_pagina_girada_e_dados_mantidos(app, tmp_path, pdf):
    d = pymupdf.open(pdf); d.set_metadata({"author": "Autora"}); s = salvar(tmp_path, d, [anon(1, 95, 183, 60, 22)], pag=1, dados=False); d = pymupdf.open(s)
    assert d[1].rotation == 90 and "Texto" not in d[1].get_text() and "da pagina 2" in d[1].get_text() and "Texto" in d[0].get_text() and d.metadata["author"] == "Autora"

def test_salvar_como_reaberto_mantem_grifos(app, tmp_path, pdf):
    r = tmp_path / "ab"; r.mkdir(); a = Aba.nova(r, pdf); a.somar_objs(a.estado.pags[0].uid, [{"id": "g", "t": "grifo", "cor": "#ffe45c", "opac": 1, "rot": 0, "quads": [[60, 90, 80, 90, 60, 103, 80, 103]]}])
    a.salvar(pdf); a.fechar(True); a = Aba.nova(r, pdf); a.salvar(tmp_path / "c.pdf"); a.fechar(True); assert len(list(pymupdf.open(tmp_path / "c.pdf")[0].annots())) == 1

# ---------------------------------------------------------------- na tela
def test_dois_modos(j):
    v = j.vista; j._anonimizar("anon"); arrastar(v, tela(v, 0, 101, 195), tela(v, 0, 185, 238)); o = objs(j); assert len(o) == 2 and {x["t"] for x in o} == {"anon"} and o[0]["grupo"] == o[1]["grupo"] and v.ferramenta == "anon"
    assert abs(o[0]["h"] - 20 * .98) < .5; j._anonimizar("tarja"); arrastar(v, tela(v, 0, 300, 400), tela(v, 0, 400, 450)); n = objs(j)[2]; assert n["t"] == "anon" and abs(n["w"] - 100) < 2 and v.ferramenta == "tarja"
    j.desfazer(); j.desfazer(); assert not objs(j); j._ferramenta("selecionar"); arrastar(v, tela(v, 0, 101, 195), tela(v, 0, 150, 195)); j._marcar("anon"); assert objs(j)[0]["t"] == "anon"
    v.selecionar(j.aba.estado.pags[0].uid, [objs(j)[0]["id"]]); assert "giro" not in v.alcas() and "se" in v.alcas()

def test_busca_marca_todas(j):
    j._buscar_para_anon("texto"); pa = j.guia.painel; assert ate(lambda: pa.b_anon.isVisibleTo(pa)); assert "3" in pa.b_anon.text(); pa.b_anon.click(); assert [len(objs(j, i)) for i in range(3)] == [1, 1, 1]
    pa.b_anon.click(); assert len(objs(j)) == 1  # não marca duas vezes

def test_salvar_pergunta_apaga_e_esquece(j, pdf, tmp_path, monkeypatch):
    resp = {}; monkeypatch.setattr(QMessageBox, "exec", lambda m: resp.update(b=next(b for b in m.buttons() if b.text() == resp["quero"]), t=m.informativeText())); monkeypatch.setattr(QMessageBox, "clickedButton", lambda m: resp["b"])
    v = j.vista; velha = j.aba.pasta; original = pdf.read_bytes(); j._anonimizar("anon"); arrastar(v, tela(v, 0, 101, 195), tela(v, 0, 285, 195)); arrastar(v, tela(v, 0, 101, 238), tela(v, 0, 185, 238))
    resp["quero"] = "Cancelar"; assert not j.salvar() and pdf.read_bytes() == original and len(objs(j)) == 2 and "Segunda linha menor" in resp["t"] and "2, 3" in resp["t"]
    c = tmp_path / "copia.pdf"; monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(c), "")); resp["quero"] = "Salvar uma cópia…"; assert j.salvar()
    assert pdf.read_bytes() == original and not tem(c, "pagina 1") and not velha.exists() and j.aba.caminho == c and not j.aba.sujo and not j.aba.hist.pode_desfazer and not objs(j) and len(j.guias) == 1
    assert not tem(j.aba.pasta / "base.pdf", "pagina 1"); j._anonimizar("tarja"); v = j.vista; v.ir_para(0); esperar(50); arrastar(v, tela(v, 0, 100, 400), tela(v, 0, 200, 450)); resp["quero"] = "Apagar no original"; assert j.salvar() and j.aba.caminho == c

def test_pagina_escaneada_com_ocr(app, tmp_path):
    """Texto invisível torto sobre a digitalização: some o trecho, e a imagem segue com a resolução original."""
    im = Image.new("RGB", (1200, 1600), "white"); ImageDraw.Draw(im).rectangle((200, 380, 500, 420), fill=(200, 0, 0)); f = io.BytesIO(); im.save(f, "PNG"); d = pymupdf.open(); d.new_page(width=600, height=800); p = d[0]; p.insert_image(p.rect, stream=f.getvalue())
    m = pymupdf.Matrix(1.5); [p.insert_text((100, 200 + 14 * k), ("antes " if k else "") + S + f" depois {k}", fontsize=12, render_mode=3, morph=(pymupdf.Point(100, 200), m)) for k in range(3)]
    s = salvar(tmp_path, d, [anon(1, 95, 185, 62, 18)]); d = pymupdf.open(s); p = d[0]; t = p.get_text(); assert t.count(S) == 2 and "depois 0" in t and "antes" in t; x = p.get_images()[0]; q = pymupdf.Pixmap(d, x[0]); assert (q.width, q.height) == (1200, 1600) and q.pixel(230, 400)[0] in (0, 255) and q.pixel(460, 400)[0] == 200

def test_fechar_aba_salvando(j, pdf, monkeypatch):
    fila = ["Salvar", "Apagar no original"]; b = {}
    def responder(m): t = fila.pop(0); b["b"] = next(x for x in m.buttons() if x.text() == t)
    monkeypatch.setattr(QMessageBox, "exec", responder); monkeypatch.setattr(QMessageBox, "clickedButton", lambda m: b["b"])
    v = j.vista; raiz = j.aba.pasta.parent; j._anonimizar("anon"); arrastar(v, tela(v, 0, 101, 195), tela(v, 0, 285, 195)); j.fechar_guia(0)
    assert not j.guias and not fila and not list(raiz.iterdir()) and not tem(pdf, "pagina 1") and "pagina 2" in pymupdf.open(pdf)[1].get_text()

def test_mudar_o_tema_depois_de_confirmar(j, monkeypatch):
    """A janela de confirmação não pode deixar para trás um botão já destruído."""
    import gc; monkeypatch.setattr(QMessageBox, "exec", lambda m: None); monkeypatch.setattr(QMessageBox, "clickedButton", lambda m: None); v = j.vista; j._anonimizar("anon"); arrastar(v, tela(v, 0, 101, 195), tela(v, 0, 285, 195))
    for _ in range(6): assert j._confirmar_anon(j.aba, True) is None; gc.collect(); esperar(10); j._tema(); esperar(20)
    assert len(j.findChildren(QMessageBox)) <= 1
