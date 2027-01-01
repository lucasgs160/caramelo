"""PDF/A e PDF/X: o que sai do arquivo, a conferência por validadores independentes e a janela."""
import hashlib
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pymupdf
import pytest
import validadores
from PIL import Image
from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QMenu, QMessageBox

from editor import baixar, converter as c, extras, formatos, local, pacotes, recorte
from test_tela import ate, j  # noqa: F401

PASTAS = tuple(dict.fromkeys((local.MODELOS, local.RAIZ / "modelos")))
TEM_GS = any((p / n).exists() for p in PASTAS for n in (pacotes.DLL, pacotes.PACOTE))
com_gs = pytest.mark.skipif(not TEM_GS, reason="sem o Ghostscript em modelos")
com_validador = pytest.mark.skipif(not (TEM_GS and validadores.TEM), reason="sem o Ghostscript ou sem os validadores (testes/validadores.py)")


def _foto(modo="RGB", formato="JPEG", **k):
    g = Image.linear_gradient("L").resize((400, 300))
    b = io.BytesIO()
    Image.merge("RGB", (g, g.rotate(180), g)).convert(modo).save(b, formato, **k)
    return b.getvalue()


def _texto(d):
    for i in range(3):
        p = d.new_page()
        p.insert_text((72, 100), f"Página {i + 1}: ação e coração", fontsize=14)
        p.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(72, 200, 200, 220), "uri": "https://example.com"})
        p.insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(72, 240, 200, 260), "page": 0})
    d.set_toc([[1, "Um", 1], [1, "Dois", 2]])
    d.set_metadata({"title": "Relatório de ação", "author": "Fulana"})
    d[1].set_rotation(90)


def _marcas(d):
    p = d.new_page()
    p.insert_text((72, 100), "Texto marcado e anotado")
    p.add_highlight_annot((70, 85, 200, 105))
    p.add_text_annot((300, 300), "nota")
    p.add_freetext_annot((72, 400, 250, 440), "caixa de texto")
    p.insert_text((72, 500), "texto do OCR", render_mode=3)


def _transparente(d):
    p = d.new_page()
    p.insert_text((72, 72), "Sobre a transparência")
    p.draw_circle((200, 200), 60, fill=(0, 0, 1), fill_opacity=.4)
    a = Image.open(io.BytesIO(_foto())).convert("RGBA")
    a.putalpha(Image.linear_gradient("L").resize(a.size))
    b = io.BytesIO()
    a.save(b, "PNG")
    p.insert_image((50, 300, 250, 450), stream=b.getvalue())
    d.new_page().insert_text((72, 72), "Página comum")


def _proibidos(d):
    p = d.new_page()
    p.insert_text((72, 72), "Formulário")
    w = pymupdf.Widget()
    w.field_name, w.field_type, w.rect, w.field_value = "nome", pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.Rect(72, 100, 300, 120), "Maria"
    w.script = "app.alert('x')"
    p.add_widget(w)
    p.add_file_annot((400, 400), b"abc", "solto.txt")
    d.embfile_add("dados.txt", b"abc", "dados.txt")
    x = d.get_new_xref()
    d.update_object(x, "<</S/JavaScript/JS(app.alert\\(1\\))>>")
    d.xref_set_key(d.pdf_catalog(), "OpenAction", f"{x} 0 R")


def _camadas(d):
    p = d.new_page()
    p.insert_text((72, 72), "visível", oc=d.add_ocg("vista", on=True))
    p.insert_text((72, 172), "SEGREDO", oc=d.add_ocg("oculta", on=False))


def _soltos(d):
    """O link e o marca-texto gravados dentro da própria lista da página, e uma página só de desenho com transparência."""
    p = d.new_page()
    p.insert_text((72, 100), "Texto com link")
    d.xref_set_key(p.xref, "Annots", "[<</Type/Annot/Subtype/Link/Rect[72 700 200 720]/Border[0 0 0]/A<</S/URI/URI(https://example.com)>>>>]")
    d.new_page().draw_circle((200, 200), 60, fill=(0, 0, 1), fill_opacity=.4)


def _digitalizada(d):
    """Uma folha de scanner, com o texto do OCR por baixo e uma marca transparente por cima. A segunda não tem a marca."""
    b = io.BytesIO()
    Image.new("L", (2480, 3508), 240).save(b, "PNG")
    for marca in (True, False):
        p = d.new_page()
        p.insert_image(p.rect, stream=b.getvalue())
        p.insert_text((72, 100), "texto do OCR", render_mode=3)
        if marca:
            p.draw_rect((70, 85, 200, 105), fill=(1, 1, 0), fill_opacity=.4)


def _para_corte(d):
    """Medidas de corte e sangria em página que não começa no zero, nos quatro giros; uma só com ArtBox; uma sem nada."""
    for g in (0, 90, 180, 270):
        p = d.new_page()
        p.insert_text((102, 72), "corte")
        for k, v in (("MediaBox", "[-30 -30 565 812]"), ("BleedBox", "[0 -10 550 790]"), ("TrimBox", "[10 0 540 780]"), ("Rotate", str(g))):
            d.xref_set_key(p.xref, k, v)
    d.xref_set_key(d.new_page().xref, "ArtBox", "[20 20 500 800]")
    d.new_page()


def _espalhado(d):
    """O mesmo que os proibidos e as camadas, mas com cada parte em um objeto próprio, como outros programas gravam."""
    _camadas(d)
    d.embfile_add("dados.txt", b"abc", "dados.txt")
    raiz = d.pdf_catalog()

    def separar(x, k):
        n = d.get_new_xref()
        d.update_object(n, d.xref_get_key(x, k)[1])
        d.xref_set_key(x, k, f"{n} 0 R")
        return n
    n = separar(raiz, "Names")
    s = d.get_new_xref()
    d.update_object(s, "<</Names[(a)<</S/JavaScript/JS(app.alert\\(1\\))>>]>>")
    d.xref_set_key(n, "JavaScript", f"{s} 0 R")
    if d.xref_get_key(raiz, "OCProperties")[0] == "dict":
        separar(raiz, "OCProperties")
    o = int(d.xref_get_key(raiz, "OCProperties")[1].split()[0])
    if d.xref_get_key(o, "D")[0] == "dict":
        separar(o, "D")


def _fotos(d):
    for b in (_foto(), _foto("CMYK"), _foto("L"), _foto("P", "PNG"), _foto("1", "PNG"), _foto(formato="JPEG2000")):
        d.new_page().insert_image((50, 50, 350, 275), stream=b)


def _sem_fonte(d):
    d.new_page().insert_text((72, 72), "Letra que não veio", fontsize=20)
    for x in range(1, d.xref_length()):
        if d.xref_get_key(x, "Type")[1] == "/Font":
            d.xref_set_key(x, "BaseFont", "/Inexistente")
            d.xref_set_key(x, "Subtype", "/TrueType")


SENHA = "abç"
AMOSTRAS = {"texto": _texto, "marcas": _marcas, "transparente": _transparente, "proibidos": _proibidos, "camadas": _camadas, "espalhado": _espalhado, "soltos": _soltos, "digitalizada": _digitalizada, "corte": _para_corte, "fotos": _fotos, "sem_fonte": _sem_fonte}


@pytest.fixture(scope="module")
def feitos(tmp_path_factory):
    """Todas as amostras nos três formatos: {(amostra, formato): (arquivo, relatório)}."""
    pasta, r = tmp_path_factory.mktemp("ação 100%d"), {}  # % e acento no caminho, que o Ghostscript estranha
    dll = c.biblioteca(PASTAS)
    for n, fn in AMOSTRAS.items():
        d = pymupdf.open()
        fn(d)
        cifra = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": SENHA, "owner_pw": SENHA} if n == "proibidos" else {}
        d.save(pasta / f"{n}.pdf", **cifra)
        d.close()
        antes = (pasta / f"{n}.pdf").read_bytes()
        for f in c.FORMATOS:
            r[n, f] = pasta / f"{n}-{f}.pdf", c.converter(dll, pasta, f"{n}.pdf", f"{n}-{f}.pdf", f, SENHA if cifra else None, "Título do arquivo")
        assert (pasta / f"{n}.pdf").read_bytes() == antes
    assert len(list(pasta.iterdir())) == len(AMOSTRAS) * 4  # nenhuma cópia de trabalho para trás
    return r


def abrir(feitos, n, f):
    return pymupdf.open(feitos[n, f][0])


# ---------------------------------------------------------------- validadores
@com_validador
def test_pdfa_passa_no_verapdf(feitos):
    fs = {p.name: f for (n, f), (p, _) in feitos.items() if f != "x1"}
    r = validadores.pdfa(*(p for (n, f), (p, _) in feitos.items() if f != "x1"))
    assert r == {n: (f"{f[1]}b", "") for n, f in fs.items()}


@com_validador
def test_pdfx_passa_no_jhove_e_um_pdf_comum_nao(feitos, pdf):
    ps = [p for (n, f), (p, _) in feitos.items() if f == "x1"]
    with ThreadPoolExecutor(3) as ex:
        *r, comum = ex.map(validadores.pdfx, [*ps, pdf])
    assert [x[0] for x in r] == ["Well-Formed and valid"] * len(ps) and all("PDF/X-1a" in x[1] for x in r)
    assert "PDF/X" not in comum[1]


# ---------------------------------------------------------------- o que fica e o que sai
@com_gs
def test_texto_links_sumario_e_dados_continuam(feitos):
    for f in ("a2", "a1"):
        d = abrir(feitos, "texto", f)
        assert [p.get_text().strip() for p in d] == [f"Página {i}: ação e coração" for i in (1, 2, 3)]
        assert len(d[0].get_links()) == 2 and len(d.get_toc()) == 2 and d.metadata["title"] == "Relatório de ação" and d.metadata["author"] == "Fulana"
        assert feitos["texto", f][1] == {"sai": {}, "imagem": [], "fontes": []} and d[1].rect.width > d[1].rect.height


@com_gs
def test_pdfx_tira_links_e_da_titulo(feitos):
    d, r = abrir(feitos, "texto", "x1"), feitos["texto", "x1"][1]
    assert r["sai"] == {"links": 6} and not d[0].get_links() and d.metadata["title"] == "Relatório de ação"
    assert abrir(feitos, "marcas", "x1").metadata["title"] == "Título do arquivo"  # o PDF/X exige um


@com_gs
def test_marcacoes(feitos):
    assert {a.type[1] for a in abrir(feitos, "marcas", "a2")[0].annots()} >= {"Highlight", "Text", "FreeText"}
    d, r = abrir(feitos, "marcas", "x1"), feitos["marcas", "x1"][1]
    assert r["sai"] == {"notas": 1, "marcas": 2} and not list(d[0].annots())
    m = d[0].get_pixmap(colorspace=pymupdf.csRGB)
    assert m.pixel(74, 88)[2] < 120  # o amarelo continua na página


@com_gs
def test_o_que_e_proibido_sai_e_e_contado(feitos):
    for f in c.FORMATOS:
        d, r = abrir(feitos, "proibidos", f), feitos["proibidos", f][1]
        assert r["sai"] == {"senha": 1, "scripts": 1, "anexos": 2, "campos": 1} and not d.needs_pass and not d.embfile_count() and not d.is_form_pdf
        assert "Maria" in d[0].get_text() and b"JavaScript" not in feitos["proibidos", f][0].read_bytes()


@com_gs
def test_transparencia_so_vira_imagem_onde_o_formato_nao_aceita(feitos):
    assert feitos["transparente", "a2"][1]["imagem"] == [] and "transparência" in abrir(feitos, "transparente", "a2")[0].get_text()
    for f in ("a1", "x1"):
        assert feitos["transparente", f][1]["imagem"] == [1] and "comum" in abrir(feitos, "transparente", f)[1].get_text()


@com_gs
def test_partes_em_objetos_separados(feitos):
    for f in c.FORMATOS:
        assert feitos["espalhado", f][1]["sai"] == {"scripts": 1, "anexos": 1} and not abrir(feitos, "espalhado", f).embfile_count()


@com_gs
@pytest.mark.parametrize("n", ["camadas", "espalhado"])
def test_camada_oculta_continua_oculta(feitos, n):
    for f in c.FORMATOS:
        d = abrir(feitos, n, f)
        assert "SEGREDO" not in d[0].get_text() and "vis" in d[0].get_text() and min(d[0].get_pixmap(clip=(60, 150, 200, 180)).samples) > 250


@com_gs
def test_letra_que_nao_veio_e_avisada(feitos):
    assert feitos["sem_fonte", "a2"][1]["fontes"] == ["Inexistente"] and feitos["texto", "a2"][1]["fontes"] == []


@com_gs
@pytest.mark.parametrize("f,folga", [("a2", 8), ("a1", 8), ("x1", 45)])  # em CMYK as cores vivas mudam mesmo
def test_a_aparencia_continua(feitos, f, folga):
    for n in AMOSTRAS:
        if (n, f) == ("marcas", "x1") or n == "sem_fonte":  # o comentário saiu; a letra foi trocada
            continue
        a, b = pymupdf.open(feitos[n, f][0].with_name(f"{n}.pdf")), abrir(feitos, n, f)
        a.authenticate(SENHA)
        for p, q in zip(a, b, strict=True):
            for an in [x for x in p.annots() or () if x.type[1] == "FileAttachment"]:
                p.delete_annot(an)
            ms = [np.frombuffer(x.get_pixmap(dpi=50, colorspace=pymupdf.csRGB, alpha=False).samples, np.uint8).astype(int) for x in (p, q)]
            assert ms[0].shape == ms[1].shape and abs(ms[0] - ms[1]).mean() < folga, (n, p.number)


@com_gs
def test_link_gravado_na_propria_lista(feitos):
    assert all(len(abrir(feitos, "soltos", f)[0].get_links()) == 1 for f in ("a2", "a1"))
    assert feitos["soltos", "x1"][1]["sai"] == {"links": 1} and not abrir(feitos, "soltos", "x1")[0].get_links()


@com_gs
def test_paginas_que_viraram_imagem(feitos):
    """A que só tem desenho também é avisada. A digitalizada já era imagem: só conta se perdeu o texto do OCR."""
    assert [feitos["soltos", f][1]["imagem"] for f in c.FORMATOS] == [[], [2], [2]]
    assert [feitos["digitalizada", f][1]["imagem"] for f in c.FORMATOS] == [[], [1], [1]]
    assert "OCR" in abrir(feitos, "digitalizada", "x1")[1].get_text()


@com_gs
def test_pdfx_mantem_o_corte_e_a_sangria(feitos):
    d = abrir(feitos, "corte", "x1")
    ler = lambda i, k: [float(x) for x in d.xref_get_key(d[i].xref, k)[1].strip("[]").split()] if d.xref_get_key(d[i].xref, k)[0] == "array" else None  # noqa: E731
    assert [ler(i, "TrimBox") for i in range(4)] == [[40, 30, 570, 810], [30, 25, 810, 555], [25, 32, 555, 812], [32, 40, 812, 570]]
    assert ler(0, "BleedBox") == [30, 20, 580, 820] and ler(0, "ArtBox") is None and ler(4, "ArtBox") == [20, 20, 500, 800] and ler(4, "TrimBox") is None
    for i in range(6):  # todas têm um dos dois, e só um; e a sangria nunca é menor que o corte
        t, a, b = ler(i, "TrimBox"), ler(i, "ArtBox"), ler(i, "BleedBox")
        assert (t is None) != (a is None) and (b is None or all(x <= y for x, y in zip(b[:2], t[:2])) and all(x >= y for x, y in zip(b[2:], t[2:])))


# ---------------------------------------------------------------- preto de gráfica
@com_gs
def test_texto_preto_sai_so_na_tinta_preta(feitos):
    b = abrir(feitos, "texto", "x1")[0].read_contents()
    assert b"0 g" in b and b" k" not in b


@pytest.mark.parametrize("a,b", [
    (b"0 0 0 rg", b"0 g"), (b"q 0 0 0 RG 1 w", b"q 0 G 1 w"), (b".5 .5 .5 rg\n(x)Tj", b".5 g\n(x)Tj"), (b"0 0 0 rg[<41>]TJ", b"0 g[<41>]TJ"),
    (b"1 0 0 rg", b"1 0 0 rg"), (b"(0 0 0 rg) Tj", b"(0 0 0 rg) Tj"), (b"(a \\) ( 0 0 0 rg ) b) Tj 0 0 0 rg", b"(a \\) ( 0 0 0 rg ) b) Tj 0 g"),
    (b"% 0 0 0 rg\n0 0 0 rg", b"% 0 0 0 rg\n0 g"), (b"10 0 0 0 rg", b"10 0 g"), (b"0 0 0.0 rg", b"0 0 0.0 rg"),
    (b"BI /W 1 /H 1 ID 0 0 0 rg EI\n0 0 0 rg", b"BI /W 1 /H 1 ID 0 0 0 rg EI\n0 g")])
def test_cinza_escrito_em_rgb(a, b):
    assert c._cinza(a) == b


# ---------------------------------------------------------------- a biblioteca
def test_biblioteca_trocada_nao_e_usada(tmp_path):
    (tmp_path / pacotes.DLL).write_bytes(bytes(pacotes.DLL_TAMANHO))
    (tmp_path / pacotes.PACOTE).write_bytes(bytes(pacotes.TAMANHO))
    with pytest.raises(FileNotFoundError):
        c.biblioteca((tmp_path,))


def test_tira_do_pacote_e_apaga_o_pacote(tmp_path, monkeypatch):
    import lzma
    import struct
    dll, outro = b"MZ" + b"D" * 5000, b"outro arquivo"
    filtro = {"id": lzma.FILTER_LZMA1, "dict_size": 1 << 16, "lc": 3, "lp": 0, "pb": 2}
    corpo = lzma.compress(b"".join(struct.pack("<I", len(x)) + x for x in (outro, dll, outro)), lzma.FORMAT_RAW, filters=[filtro])
    b = b"MZ programa" + struct.pack("<I", 0) + b"\xef\xbe\xad\xdeNullsoftInst" + bytes(8) + bytes([93]) + struct.pack("<I", 1 << 16) + corpo
    for k, v in {"TAMANHO": len(b), "SOMA": hashlib.sha256(b).hexdigest(), "DLL_TAMANHO": len(dll), "DLL_SOMA": hashlib.sha256(dll).hexdigest()}.items():
        monkeypatch.setattr(c, k, v)
    (tmp_path / pacotes.PACOTE).write_bytes(b)
    assert c.biblioteca((tmp_path,)).read_bytes() == dll and [f.name for f in tmp_path.iterdir()] == [pacotes.DLL]


def test_arquivo_estragado_tem_codigo_proprio(tmp_path, monkeypatch):
    (tmp_path / "modelos").mkdir()
    (tmp_path / "modelos" / pacotes.DLL).write_bytes(bytes(100))
    monkeypatch.setattr(local, "MODELOS", tmp_path / "modelos")
    monkeypatch.setattr(local, "RAIZ", tmp_path)
    assert c.principal([str(tmp_path), "a.pdf", "b.pdf", "a2"]) == pacotes.SEM_BIBLIOTECA


# ---------------------------------------------------------------- a janela
def janela(j, guardar=lambda d: None):
    d = formatos.DialogoFormato(j.aba, guardar, j)
    d.setAttribute(Qt.WA_DontShowOnScreen)
    d.show()
    return d


@com_gs
def test_pela_janela_ate_o_arquivo(j, tmp_path, monkeypatch):
    j.show()
    destino, antes = tmp_path / "saida.pdf", set(j.aba.pasta.iterdir())
    perguntas = []

    def exec_(d):
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        d.b_ir.click()
        assert ate(lambda: d.feito, 30), d.recado.text()
        assert "Nada precisou" in d.recado.text() and "veraPDF" in d.nota.text() and not destino.exists()
        d.b_ir.click()
    monkeypatch.setattr(formatos.DialogoFormato, "exec", exec_)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: perguntas.append(a[2]) or (str(destino), ""))
    j.salvar_formato()
    with pymupdf.open(destino) as d:
        assert d.page_count == 3 and c.declara(d, "a2")
    assert perguntas[0].endswith("original (PDF-A).pdf") and set(j.aba.pasta.iterdir()) == antes


@com_gs
def test_desistir_do_lugar_nao_perde_a_conversao(j, tmp_path):
    respostas = [None, tmp_path / "saida.pdf"]
    d = janela(j, lambda d: respostas.pop(0))
    d._ir()
    assert ate(lambda: d.feito, 30)
    d.b_ir.click()
    assert d.isVisible() and d.feito.exists() and d.b_ir.text() == "Salvar a cópia…"
    d.b_ir.click()
    assert not d.isVisible() and d.salvo == tmp_path / "saida.pdf" and not d.saida.exists()


def test_conversor_estragado_e_retirado_e_oferecido_de_novo(j, tmp_path, monkeypatch):
    monkeypatch.setattr(recorte, "PASTAS", (tmp_path,))
    with open(tmp_path / pacotes.DLL, "wb") as f:  # do tamanho certo, com outro conteúdo
        f.truncate(pacotes.DLL_TAMANHO)
    d = janela(j)
    d.saida.write_bytes(b"resto")
    d._proc = QProcess(d)
    d._fim(pacotes.SEM_BIBLIOTECA, QProcess.NormalExit)
    assert "baixar de novo" in d.recado.text() and not d.saida.exists() and extras.faltam(extras.FORMATOS) == [pacotes.PACOTE]
    d.reject()


def test_fechar_antes_de_comecar_nao_converte(j, monkeypatch):
    monkeypatch.setattr(extras, "faltam", lambda e: [])
    antes = set(j.aba.pasta.iterdir())
    d = janela(j)
    d._ir()
    d.reject()
    ate(lambda: False, .3)
    assert d._proc is None and set(j.aba.pasta.iterdir()) == antes


@com_gs
def test_mudar_de_formato_pede_outra_conversao(j):
    d = janela(j)
    d._ir()
    assert ate(lambda: d.feito, 30)
    d.formatos["x1"].setChecked(True)
    assert not d.feito and d.b_ir.text() == "Converter" and not d.nota.isVisible()
    d._ir()
    assert ate(lambda: d.feito, 30) and "SWOP" in d.nota.text() and d.width() == 540
    with pymupdf.open(d.feito) as f:
        assert c.declara(f, "x1") and not c.declara(f, "a2")
    d.reject()
    assert not d.saida.exists() and not d.entrada.exists()


@com_gs
def test_cancelar_no_meio_nao_deixa_nada(j):
    antes = set(j.aba.pasta.iterdir())
    d = janela(j)
    d._ir()
    assert ate(lambda: d._proc and d._proc.state() == QProcess.Running)
    d.b_nao.click()
    assert d._proc.state() == QProcess.NotRunning and set(j.aba.pasta.iterdir()) == antes


@com_gs
def test_falha_avisa_e_deixa_tentar_de_novo(j, monkeypatch):
    monkeypatch.setattr(extras, "faltam", lambda e: [])
    monkeypatch.setattr(formatos, "proprio", lambda *a: local.proprio("--converter", "pasta-que-nao-existe", *a[2:]))
    d = janela(j)
    d._ir()
    assert ate(lambda: d.b_ir.isEnabled(), 30) and "Não foi possível converter" in d.recado.text() and not d.feito and d.formatos["a1"].isEnabled()
    d.reject()


def test_sem_o_extra_oferece_baixar_e_a_recusa_nao_converte(j, monkeypatch, tmp_path):
    monkeypatch.setattr(recorte, "PASTAS", (tmp_path / "vazia",))
    vistos = []
    monkeypatch.setattr(baixar.DialogoModelo, "exec", lambda d: vistos.append([f[0] for f in d.fila]) or QDialog.Rejected)
    d = janela(j)
    d.b_ir.click()
    assert vistos == [[pacotes.PACOTE]] and d._proc is None and d.b_ir.isEnabled()
    d.reject()


def test_conteudo_marcado_para_anonimizar_nao_passa(j, monkeypatch):
    from editor import anonimizar
    monkeypatch.setattr(anonimizar, "ha", lambda e: True)
    falas = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: falas.append(a[2]))
    monkeypatch.setattr(formatos.DialogoFormato, "exec", lambda d: pytest.fail("abriu"))
    j.salvar_formato()
    assert "anonimizar" in falas[0]


def test_nos_menus(j):
    nome = "Salvar em PDF/A ou PDF/X…"
    m = QMenu()
    j._menu_casa(m)
    assert nome in [a.text() for a in m.actions()] and nome in [a.text() for a in j.b_salvar.menu().actions()] and nome in [a.text() for a in j.b_converter.menu().actions()]


def test_frases_do_relatorio():
    t = formatos.mudancas({"sai": {k: 2 for k in ("senha", "assinatura", "anexos", "midia", "scripts", "campos", "links", "notas", "marcas")}, "imagem": list(range(1, 12)), "fontes": ["A"]}, "x1")
    assert len(t) == 11 and "1, 2, 3, 4, 5, 6, 7, 8…" in t[9] and formatos.mudancas({"sai": {}, "imagem": [], "fontes": []}, "a2") == []
