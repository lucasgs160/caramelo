import hashlib, json, shutil
import numpy as np, pymupdf, pytest
from dataclasses import replace
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QImage, QColor
from editor import modelo as m, pintura
from editor.pdfio import compor, Acervo, SenhaNecessaria, PdfInvalido
from editor.sessao import Aba, Sessao, nova_pagina_branca, girar

def matriz(img):
    img = img.convertToFormat(QImage.Format_RGB888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width()*3].reshape(img.height(), img.width(), 3).astype(int)

def todos(pasta):
    img = QImage(60, 40, QImage.Format_ARGB32); img.fill(QColor(0, 120, 200)); 
    for x in range(30):
        for y in range(20): img.setPixelColor(x, y, QColor(0, 0, 0, 0))
    img.save(str(pasta / "i.png"))
    b = {"rot": 0, "opac": 1}
    q = [[100, 185, 250, 185, 100, 204, 250, 204]]
    return [dict(b, id="a", t="grifo", cor="#ffe45c", quads=q), dict(b, id="b", t="sublinhado", cor="#d62f2f", quads=q),
            dict(b, id="c", t="riscado", cor="#1f5fd6", quads=[[100, 230, 180, 230, 100, 242, 180, 242]]),
            dict(b, id="d", t="marca", cor="#a5ec8f", esp=14, **pintura.tracos_rel([[(100, 300), (160, 310), (220, 300), (300, 305)]])),
            dict(b, id="e", t="tinta", cor="#d62f2f", esp=3, **pintura.tracos_rel([[(100, 350), (150, 380), (200, 340)]])),
            dict(b, id="f", t="texto", x=100, y=400, w=200, h=40, texto="Olá, ação e coração", fonte="Arial", tam=14, cor="#1d2430", fundo="#eeeeee", traco="#ff0000", esp=1, **{"alinhar": "centro"}),
            dict(id="g", t="imagem", x=320, y=300, w=120, h=80, rot=30, opac=.6, img="i.png"),
            dict(id="h", t="forma", forma="estrela", x=320, y=420, w=80, h=80, rot=15, opac=.8, cor="#12834a", fundo="#ffe45c", esp=2),
            dict(b, id="i", t="forma", forma="seta", x=300, y=600, w=-150, h=-60, cor="#000000", esp=3),
            dict(b, id="j", t="nota", x=400, y=150, w=18, h=18, cor="#ffe45c", texto="Conferir"),
            dict(b, id="k", t="assinatura", x=100, y=480, w=200, h=pintura.altura_assinatura(70, 10, True), reserva=70, nome="Ana Souza", cpf="529.982.247-25", cargo="Médica", tam=10)]

@pytest.fixture
def aba(app, pdf, tmp_path):
    a = Aba.nova(tmp_path / "abas", pdf); yield a; a.fechar(True)

def com_tudo(a):
    e = a.estado
    for p in e.pags: e = e.com_objs(p.uid, todos(a.pasta))
    a.aplicar(e)

def test_util():
    assert m.cpf_valido("529.982.247-25") and not m.cpf_valido("529.982.247-24") and not m.cpf_valido("111.111.111-11")
    assert m.cpf_formatado("52998224725") == "529.982.247-25"
    assert m.ler_intervalo("1-3, 5, 8-", 9) == [0, 1, 2, 4, 7, 8]
    for ruim in ("0", "11", "a", "", "3-99"):
        with pytest.raises(ValueError): m.ler_intervalo(ruim, 10)
    assert m.ordem_livreto([1,2,3,4,5]) == [(None,1),(2,None),(None,3),(4,5)]
    assert m.ordem_livreto(range(8)) == [(7,0),(1,6),(5,2),(3,4)]

def test_rotacao_igual_ao_mupdf(app, pdf, tmp_path):
    a = Aba.nova(tmp_path / "x", pdf); d = pymupdf.open(str(pdf))
    for r in (0, 90, 180, 270):
        p = replace(a.estado.pags[0], rot=r); d[0].set_rotation(r)
        px = d[0].get_pixmap(); ref = np.frombuffer(px.samples, np.uint8).reshape(px.h, px.w, 3).astype(int)
        assert np.abs(matriz(a.acervo.desenhar(p, 1)) - ref).max() < 3
        rec = a.acervo.desenhar(p, 2, QRectF(50, 60, 200, 100)); assert abs(rec.width() - 400) <= 2 and abs(rec.height() - 200) <= 2
    a.fechar(True)

def test_original_intacto_ate_salvar(aba, pdf):
    h = hashlib.md5(pdf.read_bytes()).hexdigest(); com_tudo(aba); aba.persistir()
    assert hashlib.md5(pdf.read_bytes()).hexdigest() == h and aba.hist.sujo

def test_pdf_salvo_igual_a_tela(aba, tmp_path):
    """Tela, impressão e o PDF gravado aberto em outro leitor precisam coincidir."""
    com_tudo(aba); s = tmp_path / "s.pdf"; aba.salvar(s); d = pymupdf.open(str(s))
    assert not aba.hist.sujo and d.page_count == 3
    for i in range(3):
        tela = matriz(compor(aba.acervo, aba.estado, i, 2, aba.imagens))
        px = d[i].get_pixmap(matrix=pymupdf.Matrix(2, 2)); real = np.frombuffer(px.samples, np.uint8).reshape(px.h, px.w, 3).astype(int)
        assert tela.shape == real.shape
        dif = (np.abs(tela - real).max(axis=2) > 90).mean()
        QImage(px.samples, px.w, px.h, px.stride, QImage.Format_RGB888).save(str(tmp_path / f"r{i}.png"))
        assert dif < .004, (i, dif)
    tipos = sorted(x.type[1] for x in d[0].annots())
    assert {"Highlight","Underline","StrikeOut","Ink","FreeText","Text","Stamp"} <= set(tipos) and len(tipos) == 11
    assert d[1].rotation == 90

def test_reabrir_editavel(aba, tmp_path):
    com_tudo(aba); s = tmp_path / "s.pdf"; aba.salvar(s); b = Aba.nova(tmp_path / "b", s)
    orig = aba.estado.da_pagina(aba.estado.pags[2].uid); volta = b.estado.da_pagina(b.estado.pags[2].uid)
    assert [o["id"] for o in volta] == [o["id"] for o in orig]
    assert [{k: v for k, v in o.items() if k != "img"} for o in volta] == [{k: v for k, v in o.items() if k != "img"} for o in orig]
    im = b.imagens.pegar(next(o for o in volta if o["t"] == "imagem")["img"]); assert im.pixelColor(5, 5).alpha() == 0 and im.pixelColor(50, 30) == QColor(0, 120, 200)
    # apagar tudo e salvar devolve a página limpa
    b.aplicar(replace(b.estado, objs={})); b.salvar(s); assert not list(pymupdf.open(str(s))[0].annots()); b.fechar(True)

def test_paginas(aba, tmp_path, pdf):
    p = aba.estado.pags; novas = aba.inserir_pdf(pdf)
    e = aba.estado.com_pags([p[2], nova_pagina_branca(300, 400), novas[1], girar(p[0], 90)])
    e = e.com_objs(p[2].uid, todos(aba.pasta)); aba.aplicar(e); s = tmp_path / "s.pdf"; aba.salvar(s); d = pymupdf.open(str(s))
    assert d.page_count == 4 and [x.rotation for x in d] == [0, 0, 90, 90]
    assert "pagina 3" in d[0].get_text() and d[1].get_text() == "" and "pagina 2" in d[2].get_text() and "pagina 1" in d[3].get_text()
    assert len(list(d[0].annots())) == 11; aba.desfazer(); assert aba.estado.pags == p

def test_sessao_volta(app, pdf, tmp_path):
    a = Aba.nova(tmp_path / "abas", pdf); com_tudo(a); a.visao = {"pag": 2}; est = a.estado; a.fechar(False)
    b = Aba.restaurar(a.pasta); assert b.hist.sujo and b.estado == est and b.visao == {"pag": 2}
    pdf.unlink(); b.salvar(tmp_path / "outro.pdf"); assert not b.hist.sujo; b.fechar(True); assert not b.pasta.exists()

def test_falha_nao_corrompe(aba, pdf, monkeypatch):
    com_tudo(aba); h = pdf.read_bytes()
    monkeypatch.setattr(Acervo, "_anexar", lambda *a: (_ for _ in ()).throw(RuntimeError("queda")))
    with pytest.raises(RuntimeError): aba.salvar(pdf)
    assert pdf.read_bytes() == h and aba.hist.sujo and not [x for x in pdf.parent.iterdir() if x.name.startswith(".~")]

def test_formulario(app, formulario, tmp_path):
    a = Aba.nova(tmp_path / "abas", formulario); cs = {c["nome"]: c for c in a.acervo.campos("base")}
    assert cs["uf"]["opcoes"] == ["MG", "SP", "RJ"] and cs["obs"]["multilinha"] and cs["aceito"]["valor"] is False
    antes = matriz(a.acervo.desenhar(a.estado.pags[0], 1)).sum()
    a.aplicar(replace(a.estado, forms={"base|nome": "João Conceição", "base|aceito": True, "base|uf": "SP"}))
    assert matriz(a.acervo.desenhar(a.estado.pags[0], 1)).sum() != antes
    s = tmp_path / "s.pdf"; a.salvar(s); v = {w.field_name: w.field_value for w in pymupdf.open(str(s))[0].widgets()}
    assert v["nome"] == "João Conceição" and v["aceito"] not in (False, "Off") and v["uf"] == "SP"
    a.desfazer(); assert a.acervo.valor(cs["nome"]) in ("", None) and matriz(a.acervo.desenhar(a.estado.pags[0], 1)).sum() == antes; a.fechar(True)

def test_anotacao_externa(app, pdf, tmp_path):
    d = pymupdf.open(str(pdf)); d[0].add_highlight_annot(d[0].search_for("Texto")[0]); c = tmp_path / "ext.pdf"; d.save(str(c))
    a = Aba.nova(tmp_path / "abas", c); p = a.estado.pags[0]; an = a.acervo.anotacoes(p); assert len(an) == 1
    com = matriz(a.acervo.desenhar(p, 1)); a.aplicar(replace(a.estado, ocultos=frozenset({("base", 0, an[0]["xref"])})))
    sem = matriz(a.acervo.desenhar(p, 1)); assert (com != sem).any() and not a.acervo.anotacoes(p)
    a.salvar(tmp_path / "s.pdf"); assert not list(pymupdf.open(str(tmp_path / "s.pdf"))[0].annots())
    a.desfazer(); assert (matriz(a.acervo.desenhar(p, 1)) == com).all(); a.fechar(True)

def test_senha_e_invalido(app, pdf, tmp_path):
    d = pymupdf.open(str(pdf)); c = tmp_path / "senha.pdf"; d.save(str(c), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="abc", owner_pw="abc")
    with pytest.raises(SenhaNecessaria): Aba.nova(tmp_path / "abas", c)
    a = Aba.nova(tmp_path / "abas", c, "abc"); com_tudo(a); a.salvar(c); x = pymupdf.open(str(c)); assert x.needs_pass and x.authenticate("abc") and len(list(x[0].annots())) == 11; a.fechar(True)
    r = tmp_path / "ruim.pdf"; r.write_bytes(b"nada"); 
    with pytest.raises(PdfInvalido): Aba.nova(tmp_path / "abas", r)
    assert not list((tmp_path / "abas").iterdir())
