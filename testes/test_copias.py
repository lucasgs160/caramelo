"""Achatar e reparar: sempre em uma cópia."""
import re
from dataclasses import replace

import numpy as np
import pymupdf
import pytest
from PySide6.QtCore import Qt

from PySide6.QtWidgets import QFileDialog, QMessageBox

from editor import copias, reparar
from editor.sessao import Aba
from test_tela import ate, j  # noqa: F401


def desenho(caminho, i=0, senha=None):
    d = pymupdf.open(caminho); d.authenticate(senha or ""); s = d[i].get_pixmap(dpi=100); d.close()
    return np.frombuffer(s.samples, np.uint8).reshape(s.h, s.stride)[:, :s.w * 3].astype(int)


def marcado(c, senha=None):
    """Marcações, um campo preenchido, um escondido, link e sumário."""
    d = pymupdf.open(); p = d.new_page(width=600, height=800); p.insert_text((60, 100), "Texto da página", fontsize=20); d.new_page(width=600, height=800)
    p = d[0]; h = p.add_highlight_annot(p.search_for("Texto")[0]); h.set_info(content="segredo do comentario"); h.update(); p.add_text_annot((400, 100), "segredo da nota"); p.add_rect_annot((60, 300, 200, 360))
    e = p.add_rect_annot((300, 300, 400, 360)); e.set_flags(2); e.update()
    for nome, y, f in (("nome", 400, 4), ("oculto", 450, 2)):
        w = pymupdf.Widget(); w.field_name, w.field_type, w.rect, w.field_value = nome, pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.Rect(60, y, 200, y + 20), f"valor {nome}"; p.add_widget(w)
        d.xref_set_key(w.xref, "F", str(f))
    p.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(60, 500, 160, 520), "uri": "http://exemplo.org"}); d.set_toc([[1, "Início", 1]])
    k = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": senha, "owner_pw": senha} if senha else {}
    d.save(c, **k); d.close()


FORMA = {"id": "f", "t": "forma", "forma": "retangulo", "x": 60, "y": 600, "w": 110, "h": 60, "esp": 2, "cor": "#ff0000", "rot": 0, "opac": 1}


def aba(tmp_path, senha=None):
    marcado(tmp_path / "a.pdf", senha); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", senha); u = a.estado.pags[0].uid
    a.somar_objs(u, [FORMA]); a.aplicar(replace(a.estado, fixos={"num": {"formato": "{n}", "pos": "base_centro", "da": 1, "primeiro": 1, "tam": 10.0, "cor": "#1d2430"}}, falas={u: "fala minha"})); return a


def copiar(a, marcas, campos, destino):
    d = copias.DialogoAchatar(a, lambda d: __import__("shutil").copyfile(d.feito, destino)); d.setAttribute(Qt.WA_DontShowOnScreen); d.show()
    assert d.marcas.isChecked() and d.campos.isChecked() and d.b_ir.isEnabled()
    d.marcas.setChecked(marcas); d.campos.setChecked(campos); d._ir(); assert d.salvo == destino; return destino


@pytest.mark.parametrize("senha", [None, "abc"])
def test_achatar_tudo(app, tmp_path, senha):
    a = aba(tmp_path, senha); antes = a.estado; c = copiar(a, True, True, tmp_path / "c.pdf"); assert a.estado is antes and not list(a.pasta.glob("~*"))
    a.salvar(tmp_path / "n.pdf"); dif = abs(desenho(c, 0, senha) - desenho(tmp_path / "n.pdf", 0, senha)) > 40
    dif[120:170, 540 * 3:600 * 3] = False  # onde estava o balão
    assert dif.mean() < .0005
    d = pymupdf.open(c); assert bool(d.needs_pass) == bool(senha); d.authenticate(senha or ""); p = d[0]
    assert not list(p.annots()) and not list(p.widgets()) and not d.is_form_pdf and p.get_links()[0]["uri"] and d.get_toc()
    t = p.get_text(); assert "valor nome" in t and "oculto" not in t and "Texto da página" in t
    tudo = b"".join((d.xref_object(x).encode() + (d.xref_stream(x) or b"")) for x in range(1, d.xref_length())); assert b"segredo" not in tudo and b"fala minha" not in tudo and not re.search(rb"/EditorPDF\w* (?!null)", tudo)
    d.close(); b = Aba.nova(tmp_path / "outras", c, senha); assert not b.estado.objs and not b.estado.fixos and copias.o_que_ha(b) == (False, False)


def test_achatar_so_uma_parte(app, tmp_path):
    a = aba(tmp_path); d = pymupdf.open(copiar(a, True, False, tmp_path / "m.pdf")); assert not list(d[0].annots()) and [w.field_name for w in d[0].widgets()] == ["nome", "oculto"]; d.close()
    d = pymupdf.open(copiar(a, False, True, tmp_path / "w.pdf")); assert len(list(d[0].annots())) == 5 and not list(d[0].widgets()); d.close()
    b = Aba.nova(tmp_path / "outras", tmp_path / "w.pdf", None); assert b.estado.fixos and [o["t"] for o in b.estado.da_pagina(b.estado.pags[0].uid)] == ["forma"]


def test_sem_nada_para_achatar(app, pdf, tmp_path):
    d = pymupdf.open(); d.new_page(); d.save(tmp_path / "l.pdf"); a = Aba.nova(tmp_path / "abas", tmp_path / "l.pdf", None)
    d = copias.DialogoAchatar(a, None); assert not d.b_ir.isEnabled() and not d.marcas.isEnabled(); d.reject()


# ---------------------------------------------------------------- reparar
def base(tmp_path, **k):
    d = pymupdf.open()
    for i in range(6):
        p = d.new_page(); p.insert_text((60, 100), f"pagina {i + 1}", fontsize=20)
    d.set_toc([[1, "um", 1]]); d.save(tmp_path / "o.pdf", deflate=True, **k); d.close(); return (tmp_path / "o.pdf").read_bytes()


def consertar(tmp_path, b, senha=None):
    (tmp_path / "r.pdf").write_bytes(b); (tmp_path / "s.pdf").unlink(missing_ok=True); r = reparar.reparar(tmp_path / "r.pdf", tmp_path / "s.pdf", senha)
    with pymupdf.open(tmp_path / "s.pdf") as d:
        d.authenticate(senha or ""); t = [int(re.search(r"\d+", p.get_text())[0]) for p in d]; assert len(t) == r["total"]
    return r, t


@pytest.fixture
def quieto():
    pymupdf.TOOLS.mupdf_display_errors(False); yield; pymupdf.TOOLS.mupdf_display_errors(True)


TODAS = [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize("estrago, refez", [(lambda b: b, ""), (lambda b: b[9:], "indice"), (lambda b: b"lixo " * 1000 + b, "indice"), (lambda b: b[:-300], "indice"),
    (lambda b: re.sub(rb"startxref\s+\d+", b"startxref\n0", b), "indice"), (lambda b: re.sub(rb"/Count \d+", b"/Count 0", b), "lista"),
    (lambda b: re.sub(rb"/Kids\s*\[[^\]]*\]", lambda m: b" " * len(m[0]), b).replace(b"/Type/Pages", b"/Type/Pagxx"), "lista"), (lambda b: b.replace(b"/Root", b"/Roxt"), "")])
def test_estragos_que_nao_perdem_paginas(tmp_path, quieto, estrago, refez):
    r, t = consertar(tmp_path, estrago(base(tmp_path))); assert t == TODAS and not r["perdidas"] and not r["falhas"] and (not refez or r[refez])
    assert refez or estrago(b"/Root") != b"/Root" or not (r["indice"] or r["lista"] or copias.recuperado(r))


def test_arquivo_cortado(tmp_path, quieto):
    b = base(tmp_path); r, t = consertar(tmp_path, b[:len(b) // 2]); assert r["lista"] and 2 <= len(t) < 6 and t == TODAS[:len(t)]
    b = base(tmp_path, use_objstms=1, garbage=3); r, t = consertar(tmp_path, b[:-250]); assert t == TODAS


def test_partes_perdidas_sao_avisadas(tmp_path, quieto):
    d = pymupdf.open()
    for i in range(3): d.new_page().insert_text((60, 100), f"pagina {i + 1}", fontsize=20)
    x = d[1].get_contents()[0]; y = d[2].get_fonts()[0][0]; d.new_page().insert_text((60, 100), "4", fontname="tiro"); f4 = d[3].get_fonts()[0][0]; d.save(tmp_path / "o.pdf", deflate=True); d.close()
    b = (tmp_path / "o.pdf").read_bytes()
    podre = re.sub(rb"(%d 0 obj.*?stream\r?\n)(.{12})" % x, lambda m: m[1] + b"\xff" * 12, b, count=1, flags=re.S); r, t = (lambda: (reparar.reparar(tmp_path / "p.pdf", tmp_path / "s.pdf"), 0))() if (tmp_path / "p.pdf").write_bytes(podre) else 0
    assert r["perdidas"] == [2] and r["total"] == 3 and "ficou de fora: 2." in " ".join(copias.recuperado(r))
    (tmp_path / "p.pdf").write_bytes(re.sub(rb"(?<!\d)%d 0 obj.*?endobj" % f4, lambda m: b" " * len(m[0]), b, flags=re.S)); r = reparar.reparar(tmp_path / "p.pdf", tmp_path / "s2.pdf"); assert r["falhas"] == [4] and r["total"] == 4


def test_pagina_excluida_nao_volta(tmp_path, quieto):
    base(tmp_path); d = pymupdf.open(tmp_path / "o.pdf"); d.delete_page(1); d.saveIncr(); d.close(); b = (tmp_path / "o.pdf").read_bytes(); assert b.count(b"/Type/Page/") + b.count(b"/Type/Page\n") >= 0
    r, t = consertar(tmp_path, b.replace(b"/Root", b"/Roxt")); assert t == [1, 3, 4, 5, 6]


def test_com_senha_e_sem_conserto(tmp_path, quieto):
    b = base(tmp_path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="abc", owner_pw="abc")
    for s in (None, "errada"):
        with pytest.raises(reparar.PedeSenha): consertar(tmp_path, b[:-20], s)
    r, t = consertar(tmp_path, b[:-20], "abc"); assert t == TODAS and pymupdf.open(tmp_path / "s.pdf").needs_pass
    for x in (b"%PDF-1.7\n", b"nada disso" * 200, b""):
        with pytest.raises(Exception): consertar(tmp_path, x)
        assert not reparar.tem_partes(tmp_path / "r.pdf")


def test_ao_abrir_oferece_reparar(j, tmp_path, monkeypatch):
    b = base(tmp_path); (tmp_path / "ruim.pdf").write_bytes(b[:len(b) // 2]); (tmp_path / "foto.pdf").write_bytes(b"\x89PNG" * 99); vistos = []
    monkeypatch.setattr(QMessageBox, "exec", lambda m: vistos.append([x.text() for x in m.buttons()]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: vistos.append(["Fechar"]))
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda m: next((x for x in m.buttons() if "reparar" in x.text()), None))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "boa.pdf"), ""))
    def exec_(d):
        d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); assert ate(lambda: d.b_ir.isEnabled(), 30); assert "recuperadas" in d.pronta.text() and "lista de páginas" in d.recado.text(); d.b_ir.click(); assert d.salvo and not d.pasta.exists()
    monkeypatch.setattr(copias.DialogoReparar, "exec", exec_); n = len(j.guias)
    j.abrir_arquivo(str(tmp_path / "foto.pdf")); assert len(vistos[0]) == 1 and len(j.guias) == n
    j.abrir_arquivo(str(tmp_path / "ruim.pdf")); assert len(vistos[1]) == 2 and j.aba.caminho.name == "boa.pdf" and (tmp_path / "ruim.pdf").read_bytes() == b[:len(b) // 2]


def test_senha_e_falha_na_janela(app, tmp_path):
    b = base(tmp_path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="abc", owner_pw="abc"); (tmp_path / "r.pdf").write_bytes(b[:-20]); pedidos = []
    d = copias.DialogoReparar(tmp_path / "r.pdf", None, lambda errou: pedidos.append(errou) or ("abc" if errou else "x")); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); assert ate(lambda: d.b_ir.isEnabled(), 40) and pedidos == [False, True]; d.reject()
    (tmp_path / "r.pdf").write_bytes(b"%PDF-1.4 1 0 obj <<"); d = copias.DialogoReparar(tmp_path / "r.pdf", None, None); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); assert ate(lambda: "nenhuma página" in d.recado.text(), 30) and not d.b_ir.isEnabled(); d.reject()


def test_intervalos():
    assert copias.intervalos([1, 2, 3, 7, 9, 10]) == "1-3, 7, 9-10" and copias.intervalos(range(1, 60, 2)).endswith("…")


def test_anexo_na_pagina_e_avisado(app, tmp_path):
    d = pymupdf.open(); p = d.new_page(); p.insert_text((100, 100), "texto"); d.save(tmp_path / "limpo.pdf"); p.add_file_annot((50, 50), b"dentro", "nota.txt"); d.save(tmp_path / "a.pdf")
    a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None); w = copias.DialogoAchatar(a, None)
    assert "1 arquivo anexado" in w.marcas.accessibleDescription() and w.marcas.isChecked()
    copias.achatar(tmp_path / "a.pdf", tmp_path / "b.pdf", None, True, False); assert not list(pymupdf.open(tmp_path / "b.pdf")[0].annots()) and (desenho(tmp_path / "b.pdf") == desenho(tmp_path / "limpo.pdf")).all()
