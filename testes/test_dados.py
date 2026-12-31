"""Título, autor, assunto e palavras-chave: ler, mudar e gravar nos dois lugares em que o PDF os guarda."""
import xml.etree.ElementTree as ET

import pymupdf
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from editor import dados
from editor.sessao import Aba
from test_tela import j  # noqa: F401

XMP = """<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:pdf="http://ns.adobe.com/pdf/1.3/" pdf:Keywords="velha" pdf:Producer="Gerador"/>
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/"><pdfaid:part>2</pdfaid:part><dc:title><rdf:Alt><rdf:li xml:lang="x-default">Título velho</rdf:li></rdf:Alt></dc:title><dc:creator><rdf:Seq><rdf:li>Nome velho</rdf:li></rdf:Seq></dc:creator><dc:subject><rdf:Bag><rdf:li>velha</rdf:li></rdf:Bag></dc:subject></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>"""


def abrir(tmp_path, xmp=XMP, **k):
    d = pymupdf.open(); d.new_page(); d.new_page()
    d.set_metadata({"title": "Título velho", "author": "Nome velho", "keywords": "velha", "creator": "Editor X", "producer": "Gerador", "creationDate": "D:20260102101500-03'00'"})
    if xmp: d.set_xml_metadata(xmp)
    d.save(tmp_path / "a.pdf", **k); d.close(); return Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", k.get("user_pw"))


def mudar(a, **novos):
    d = dados.DialogoDados(a); d.setAttribute(Qt.WA_DontShowOnScreen); d.show()
    for k, v in novos.items(): d.campos[k].setText(v)
    d._aplicar()
    if d.novo: a.aplicar(d.novo)
    return d


def test_muda_so_o_que_foi_mudado(app, tmp_path):
    a = abrir(tmp_path); d = mudar(a, title="Função & <ação> 🙂", author="", subject=" Um\tassunto "); assert a.estado.dados == {"title": "Função & <ação> 🙂", "author": "", "subject": "Um assunto"}
    assert "Editor X" in [x.text() for x in d.fatos.values()] and any("2026" in x.text() or "/26" in x.text() for x in d.fatos.values())
    a.salvar(tmp_path / "b.pdf"); r = pymupdf.open(tmp_path / "b.pdf"); m = r.metadata
    assert (m["title"], m["author"], m["subject"], m["keywords"], m["creator"], m["creationDate"]) == ("Função & <ação> 🙂", "", "Um assunto", "velha", "Editor X", "D:20260102101500-03'00'") and m["modDate"]
    x = r.get_xml_metadata(); assert "Função &amp; &lt;ação&gt; 🙂" in x and "velho" not in x and "Um assunto" in x and 'Keywords="velha"' in x and "<pdfaid:part>2" in x and x.count("velha") == 2
    ET.fromstring(x[x.index("<x:"):x.rindex("<?")]); r.close(); assert "Nome velho".encode("utf-16-be") not in (b := (tmp_path / "b.pdf").read_bytes()) and b"Nome velho" not in b
    a.desfazer(); assert not a.estado.dados; mudar(a, keywords="nova, outra"); a.salvar(tmp_path / "c.pdf"); x = pymupdf.open(tmp_path / "c.pdf").get_xml_metadata(); assert "velha" not in x and "<pdf:Keywords>nova, outra" in x and "Título velho" in x


@pytest.mark.parametrize("xmp, fica", [(None, False), ("<x:xmpmeta quebrado", False), (XMP, True)])
def test_xmp_ausente_quebrado_e_com_senha(app, tmp_path, xmp, fica):
    a = abrir(tmp_path, xmp, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="abc", owner_pw="abc"); mudar(a, title="Novo"); a.salvar(tmp_path / "b.pdf")
    d = pymupdf.open(tmp_path / "b.pdf"); assert d.authenticate("abc") and d.metadata["title"] == "Novo" and bool(d.get_xml_metadata()) == fica and len(d) == 2


def test_sem_mudanca_e_volta_com_a_sessao(app, tmp_path):
    a = abrir(tmp_path); assert mudar(a).novo is None and not a.sujo; mudar(a, title="Outro"); mudar(a, title="Título velho"); assert a.estado.dados == {}; mudar(a, title="Outro"); a.persistir(); a.fechar(False)
    b = Aba.restaurar(a.pasta, {}); assert b.estado.dados == {"title": "Outro"} and dados.DialogoDados(b).campos["title"].text() == "Outro"


def test_anonimizar_apaga_os_dados_novos(app, tmp_path):
    a = abrir(tmp_path); mudar(a, author="Quem escreveu"); a.somar_objs(a.estado.pags[0].uid, [{"id": "t", "t": "anon", "x": 10, "y": 10, "w": 50, "h": 20, "rot": 0}]); a.salvar(tmp_path / "b.pdf"); assert b"Quem escreveu" not in (tmp_path / "b.pdf").read_bytes() and not pymupdf.open(tmp_path / "b.pdf").metadata["author"]


@pytest.mark.parametrize("t", ["", "D:", "lixo", "D:2026", "D:20261340", "D:20260102101500Z", "20260102", "D:20260102101500+05'30'"])
def test_datas(app, t): assert isinstance(dados.data(t), str) and (dados.data(t) or t in ("", "D:", "lixo", "D:20261340"))


def test_pelo_menu(j, tmp_path, monkeypatch):
    abrir(tmp_path); j.abrir_arquivo(str(tmp_path / "a.pdf"))
    def exec_(d): d.campos["title"].setText("Pelo menu"); d._aplicar(); return QDialog.Accepted
    monkeypatch.setattr(dados.DialogoDados, "exec", exec_); next(x for x in j.b_salvar.menu().actions() if x.text().startswith("Dados")).trigger(); assert j.aba.estado.dados == {"title": "Pelo menu"} and j.guia.sujo


def test_texto_longo_nao_e_cortado(app, tmp_path):
    d = pymupdf.open(); d.new_page(); d.set_metadata({"keywords": "palavra, " * 400 + "fim"}); d.save(tmp_path / "a.pdf"); a = Aba.nova(tmp_path / "abas", tmp_path / "a.pdf", None)
    assert mudar(a).novo is None and mudar(a, title="Novo").novo.dados == {"title": "Novo"}
