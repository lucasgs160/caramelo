"""Reconhecimento de texto em páginas escaneadas, com o OCR do Windows e com o Tesseract, o dos outros sistemas."""
import json, threading, time
from dataclasses import replace
import pymupdf, pytest
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMessageBox
from editor import janela as jan, ocr, tema
from editor.pdfio import Letra
from editor.sessao import Aba, Sessao, girar


@pytest.fixture(autouse=True, params=("windows", "tesseract"))
def motor(request, monkeypatch):
    if request.param == "tesseract" and request.node.get_closest_marker("so_windows"): pytest.skip("só do Windows")
    monkeypatch.setattr(ocr, "TESSERACT", request.param == "tesseract")
    if ocr.motivo_indisponivel(): pytest.skip(f"sem o OCR: {request.param}")
    return request.param

FRASES = ["A avaliação da função pulmonar exige atenção", "conforme a região, entre 42% e 68% dos casos", "Não há consenso sobre o melhor ponto de corte"]

def esperar(ms):
    l = QEventLoop(); QTimer.singleShot(ms, l.quit); l.exec()

def ate(cond, s=20):
    fim = time.time() + s
    while not cond() and time.time() < fim: esperar(10)
    return cond()

def folha(d, carimbo=False, deitada=False):
    o = pymupdf.open(); p = o.new_page(width=600, height=800)
    for i in range(12): p.insert_text((60, 100 + i * 22), FRASES[i % 3], fontsize=12, fontname="tiro")
    px = p.get_pixmap(dpi=200); q = d.new_page(width=600, height=800)
    if deitada: q.set_mediabox(pymupdf.Rect(0, 0, 800, 600)); q = d[q.number]
    q.insert_image(q.rect, pixmap=px, rotate=90 if deitada else 0)
    if carimbo: q.insert_text((60, 780), "Baixado de exemplo.org", fontsize=9)
    return q

@pytest.fixture
def scan(tmp_path):
    """Escaneada comum, girada, deitada, com carimbo de texto e uma página comum."""
    d = pymupdf.open(); folha(d); folha(d).set_rotation(90); folha(d, deitada=True); folha(d, carimbo=True)
    d.new_page(width=600, height=800).insert_text((60, 100), "Página comum com texto", fontsize=12)
    c = tmp_path / "scan.pdf"; d.save(str(c)); d.close(); return c

def ler(a, *idx):
    erros = []
    def fio():
        try:
            for i in idx: a.acervo.reconhecer(a.estado.pags[i])
        except Exception as e: erros.append(e)
    h = threading.Thread(target=fio); h.start(); h.join(); assert not erros, erros

def linhas(a, i):
    s, n = [], None
    for t in a.acervo.letras(a.estado.pags[i]):
        if t.linha != n: s.append(""); n = t.linha
        s[-1] += t.c
    return [x.strip() for x in s]

def test_numeros_partidos_e_busca():
    j = lambda *p: [x[0] for x in ocr._juntar_numeros([(t, x, 0, w, 10) for t, x, w in p], 2.4)]
    assert j(("1", 0, 5), (",248", 7, 20)) == ["1,248"] and j(("8,", 0, 8), ("I", 10, 4), ("anos", 18, 20)) == ["8,1", "anos"]
    assert j(("1,", 0, 8), ("2,", 12, 8)) == ["1,", "2,"] and j(("I", 0, 4), ("acordo", 6, 20)) == ["I", "acordo"]
    ls = [{"t": 10, "d": [1, 0], "p": [["É", 0, 10, 6], ["necessá-", 9, 10, 40]]}, {"t": 10, "d": [1, 0], "p": [["rio", 0, 24, 14], ["ver", 18, 24, 14]]}]
    let = ocr.letras(ls, Letra, 0); assert "".join(t.c for t in let) == "É necessá-rio ver"
    [(a, b)] = ocr.buscar(let, ocr.alvo_da_busca("NECESSARIO  ver")); assert (let[a].c, a, b) == ("n", 2, len(let)) and ocr.buscar(let, "e necess") == [(0, 8)] and not ocr.buscar(let, "xyz")
    assert ocr.contar("necessario ver", ocr.corrido(ls)) == 1 and ocr.contar("fluxo", "ﬂuxo Fluxo") == 2

def test_detecta_escaneadas(app, scan, pdf, tmp_path):
    a = Aba.nova(tmp_path / "ab", scan); A, P = a.acervo, a.estado.pags
    assert [A.escaneada(p) for p in P] == [True] * 4 + [False] and A.documento_escaneado(P); a.fechar(True)
    b = Aba.nova(tmp_path / "ab", pdf); assert not any(b.acervo.falta_ler(p) for p in b.estado.pags) and not b.acervo.documento_escaneado(b.estado.pags); b.fechar(True)

def test_reconhece_no_lugar_e_grava(app, scan, tmp_path):
    a = Aba.nova(tmp_path / "ab", scan); antes = scan.read_bytes(); ler(a, 0, 1, 2, 3)
    for i in range(4): assert linhas(a, i)[-12:] == FRASES * 4 or linhas(a, i)[:12] == FRASES * 4, linhas(a, i)
    t = a.acervo.letras(a.estado.pags[0]); assert abs(t[0].ox - 60) < 1.5 and abs(t[0].oy - 100) < 1 and all(abs(x.tam - 12) < .8 for x in t) and t[0].dx > .999
    t = a.acervo.letras(a.estado.pags[1]); assert abs(t[0].ox - 60) < 1.5 and abs(t[0].oy - 100) < 1 and t[0].dx > .999  # girada só na exibição
    assert abs(a.acervo.letras(a.estado.pags[2])[0].dy) > .999  # deitada
    assert sum("exemplo.org" in x for x in linhas(a, 3)) == 1  # o carimbo não se repete
    for p in a.estado.pags[:4]: a.leu_pagina(p)
    assert a.sujo and not a.hist.sujo; a.persistir(); d = json.loads((a.pasta / "estado.json").read_text("utf-8")); assert d["sujo"] and not d["editado"]
    pasta = a.pasta; a.fechar(False); a = Aba.restaurar(pasta); assert a.sujo and not a.hist.sujo and linhas(a, 0) == FRASES * 4  # o app fechou e voltou
    a.salvar(tmp_path / "s.pdf"); assert not a.sujo and scan.read_bytes() == antes
    d = pymupdf.open(str(tmp_path / "s.pdf")); o = pymupdf.open(str(scan))
    assert [p.rotation for p in d] == [p.rotation for p in o] and all(d[i].get_pixmap(dpi=50).samples == o[i].get_pixmap(dpi=50).samples for i in range(5))
    q = d[0].search_for("função pulmonar"); assert len(q) == 4 and d[4].get_text() == o[4].get_text()
    c = pymupdf.open(); q = c.new_page(width=600, height=800)  # a mesma página antes de virar imagem
    for i in range(12): q.insert_text((60, 100 + i * 22), FRASES[i % 3], fontsize=12, fontname="tiro")
    v, w = q.get_text("words", sort=True), d[0].get_text("words", sort=True); assert [x[4] for x in v] == [x[4] for x in w]
    pior = max(max(abs(x[0] - y[0]), abs(x[2] - y[2])) for x, y in zip(v, w)); assert pior < 2, pior  # o OCR mede a tinta; o PDF, a largura da letra
    b = Aba.nova(tmp_path / "ab", tmp_path / "s.pdf"); assert not b.acervo.falta_ler(b.estado.pags[0]) and linhas(b, 0) == FRASES * 4 and not b.sujo
    # a posição de cada letra é a mesma antes e depois de salvar
    for x, y in zip(a.acervo.letras(a.estado.pags[0]), b.acervo.letras(b.estado.pags[0])): assert x.c == y.c and abs(x.ox - y.ox) < .6 and abs(x.tam - y.tam) < .1
    d.close(); a.salvar(tmp_path / "s.pdf"); d = pymupdf.open(str(tmp_path / "s.pdf")); assert len(d[0].search_for("função pulmonar")) == 4  # salvar de novo não duplica
    a.fechar(True); b.fechar(True)

def test_texto_segue_as_paginas(app, scan, tmp_path):
    a = Aba.nova(tmp_path / "ab", scan); ler(a, 0); P = a.estado.pags
    a.aplicar(a.estado.com_pags([P[4], girar(P[0], 90), P[3]])); a.salvar(tmp_path / "s.pdf"); d = pymupdf.open(str(tmp_path / "s.pdf"))
    assert d[1].rotation == 90 and "avaliação" in d[1].get_text() and "avaliação" not in d[2].get_text() and "comum" in d[0].get_text()
    a.acervo.gravar(a.estado, tmp_path / "x.pdf", a.imagens, [1]); d = pymupdf.open(str(tmp_path / "x.pdf")); assert len(d) == 1 and "avaliação" in d[0].get_text()
    novas = a.inserir_pdf(scan); a.aplicar(a.estado.com_pags([*a.estado.pags, *novas[:1]])); ler(a, 3); assert linhas(a, 3) == FRASES * 4
    d.close(); a.salvar(tmp_path / "s2.pdf"); d = pymupdf.open(str(tmp_path / "s2.pdf")); assert "avaliação" in d[3].get_text(); a.fechar(True)

def test_incorporar_uma_vez(app, scan, tmp_path, monkeypatch):
    a = Aba.nova(tmp_path / "ab", scan); A, P = a.acervo, a.estado.pags; ler(a, 0, 1); ler(a, 4); n = len(A.buscar(P[0], "consenso")); antes = linhas(a, 0)
    a.aplicar(replace(a.estado, ocultos=a.estado.ocultos)); para = threading.Event(); para.set(); A.incorporar(para); assert len(A.lidas) == 3  # interrompido: nada muda
    A.incorporar(); assert not A.lidas and not list(A.pasta_ocr.iterdir()) and linhas(a, 0) == antes and len(A.buscar(P[0], "consenso")) == n == 4 and len(A.buscar(P[0], "avaliacao DA funcao")) == 4
    assert [A.falta_ler(p) for p in P] == [False, False, True, True, False]; ler(a, 0); assert linhas(a, 0) == antes; A.incorporar(); assert linhas(a, 0) == antes  # ler de novo não duplica
    chamadas = []; monkeypatch.setattr(A, "_incorporar", lambda *x: chamadas.append(x)); a.salvar(tmp_path / "s.pdf"); a.salvar(tmp_path / "s.pdf"); assert not chamadas
    b = Aba.nova(tmp_path / "ab", tmp_path / "s.pdf"); assert not b.acervo.falta_ler(b.estado.pags[1]) and linhas(b, 0) == antes; b.fechar(True)
    # queda de energia entre trocar o PDF e apagar o rascunho
    A.pasta_ocr.mkdir(exist_ok=True); (A.pasta_ocr / "base_0.json").write_text(json.dumps([{"t": 12, "d": [1, 0], "p": [["dobro", 60, 100, 30]]}])); a.persistir(); pasta = a.pasta; a.fechar(False)
    a = Aba.restaurar(pasta); assert linhas(a, 0) == antes and not a.acervo.lidas; a.fechar(True)

def test_incorporar_mantem_formulario_e_senha(app, tmp_path):
    d = pymupdf.open(); p = folha(d); w = pymupdf.Widget(); w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT; w.field_name = "nome"; w.rect = pymupdf.Rect(60, 500, 300, 520); p.add_widget(w)
    p.add_highlight_annot(pymupdf.Rect(60, 90, 200, 110)); c = tmp_path / "f.pdf"; d.save(str(c), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="a", owner_pw="b"); d.close()
    a = Aba.nova(tmp_path / "ab", c, "a"); A, pag = a.acervo, a.estado.pags[0]; x = A.anotacoes(pag)[0]["xref"]
    a.aplicar(replace(a.estado, forms={"base|nome": "Ana"}, ocultos=frozenset({("base", 0, x)}))); img = A.desenhar(pag, 1); ler(a, 0); A.incorporar()
    assert A.desenhar(pag, 1) == img and linhas(a, 0)[:12] == FRASES * 4 and not A.anotacoes(pag); a.salvar(tmp_path / "s.pdf"); d = pymupdf.open(str(tmp_path / "s.pdf")); assert d.needs_pass and d.authenticate("a")
    assert next(d[0].widgets()).field_value == "Ana" and not list(d[0].annots()) and "avaliação" in d[0].get_text(); d.close(); a.fechar(True)

@pytest.fixture
def j(app, tmp_path, scan):
    tema.aplicar(False); w = jan.Janela(Sessao(tmp_path / "dados")); w.setAttribute(Qt.WA_DontShowOnScreen); w.resize(1300, 900); w.aplicar_tema(); w.show(); w.abrir_arquivo(str(scan)); esperar(250); yield w
    if w.guias: w.close()

def test_oferta_busca_e_grifo(j):
    v, pa = j.vista, j.guia.painel; assert j.faixa_ocr.isVisible() and j.b_ocr_doc.isVisible() and not j.b_ocr_parar.isVisible()
    v.ir_para(4); esperar(50); assert not j.faixa_ocr.isVisible(); v.ir_para(0); esperar(50); assert j.faixa_ocr.isVisible()
    j.buscar(); pa.campo.setText("avaliacao"); assert ate(lambda: "4 páginas escaneadas" in pa.situacao.text()) and pa.b_ocr.isVisible()
    pa.b_ocr.click(); assert j.guia.leitor.ativo and j.b_ocr_parar.isVisible() and ate(lambda: not j.guia.leitor.ativo)
    assert not j.faixa_ocr.isVisible() and "4 páginas" in j.recado.text() and j.aba.sujo and ate(lambda: pa.resultados.count() == 16) and not pa.b_ocr.isVisible()
    n = len(FRASES[0]); v._tsel = ((0, 0), (0, n)); assert v.texto_selecionado() == FRASES[0]; v.copiar(); assert QGuiApplication.clipboard().text() == FRASES[0]
    v.marcar_texto("grifo"); q = j.aba.estado.da_pagina(j.aba.estado.pags[0].uid)[0]["quads"][0]; assert abs(q[0] - 60) < 2 and q[1] < 92 and 100 < q[5] < 104
    j.desfazer(); assert j.aba.sujo and j.aba.acervo.letras(j.aba.estado.pags[0])  # desfazer não apaga o texto reconhecido

def test_so_a_pagina_parar_dispensar(j, monkeypatch):
    j.b_ocr_pag.click(); assert ate(lambda: not j.guia.leitor.ativo) and [j.aba.acervo.falta_ler(p) for p in j.aba.estado.pags] == [False, True, True, True, False] and not j.faixa_ocr.isVisible()
    j.vista.ir_para(1); esperar(50); assert j.faixa_ocr.isVisible(); j.b_ocr_doc.click(); j.b_ocr_parar.click(); assert not j.guia.leitor.ativo and len(j.aba.acervo.lidas) < 5
    esperar(100); j.vista.ir_para(3); esperar(50); assert j.faixa_ocr.isVisible(); j.b_ocr_nao.click(); assert not j.faixa_ocr.isVisible() and j.aba.sem_oferta
    # documento assinado: pergunta antes, porque salvar com o texto invalida a assinatura
    j.aba.assinado = True; j.aba.pedir_copia = lambda: False; n = len(j.aba.acervo.lidas); j._ocr_paginas([3]); assert not j.guia.leitor.ativo and len(j.aba.acervo.lidas) == n
    j.aba.assinado = False; avisos = []; monkeypatch.setattr(QMessageBox, "warning", lambda *a: avisos.append(a[-1]))
    monkeypatch.setattr(j.aba.acervo, "reconhecer", lambda p: 1 / 0); j._ocr_paginas([2, 3]); assert ate(lambda: not j.guia.leitor.ativo) and len(avisos) == 1

def test_fechar_durante_o_ocr(j):
    j.b_ocr_doc.click(); j.close(); assert not j.guias

@pytest.mark.so_windows
def test_sem_portugues_pergunta_antes(j, monkeypatch):
    falas, qual = [], ["Cancelar"]
    monkeypatch.setattr(ocr, "sem_o_idioma", lambda: "English (United States)")
    def responder(m):
        falas.append(m.informativeText()); b = next(b for b in m.buttons() if b.text() == qual[0]); b.click()
    monkeypatch.setattr(QMessageBox, "exec", responder)
    p = j.aba.estado.pags[:1]; j._ocr_iniciar(p); assert not j.guia.leitor.ativo and "English" in falas[0] and "Português" in falas[0]
    qual[0] = "Reconhecer assim mesmo"; j._ocr_iniciar(p); assert j.guia.leitor.ativo and len(falas) == 2
    assert ate(lambda: not j.guia.leitor.ativo); assert j._ocr_idioma() and len(falas) == 2

@pytest.mark.so_windows
def test_idioma_do_windows(monkeypatch):
    from types import SimpleNamespace as N
    import winrt.windows.media.ocr as w
    def com(*tags): monkeypatch.setattr(w, "OcrEngine", N(available_recognizer_languages=[N(language_tag=t, display_name=t) for t in tags])); return ocr.sem_o_idioma()
    assert [com("en-US"), com("en-US", "pt-BR"), com("pt-PT"), com()] == ["en-US", "", "", ""]
