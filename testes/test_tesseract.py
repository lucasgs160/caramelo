"""O leitor de texto dos outros sistemas: o Tesseract do PyMuPDF, em um processo à parte."""
import threading, time

import numpy as np, pymupdf, pytest
from PIL import Image

from editor import ocr, tesseract

pytestmark = pytest.mark.skipif(not tesseract.pasta(), reason="sem os idiomas: rode empacotar/idiomas_ocr.py")


def pagina(*textos, dpi=250, gira=0):
    """Cada texto é (x, y, letra, linha)."""
    d = pymupdf.open(); p = d.new_page(width=595, height=842)
    for x, y, tam, t in textos: p.insert_text((x, y), t, fontsize=tam, fontname="helv")
    px = p.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY); im = Image.frombytes("L", (px.width, px.height), px.samples).rotate(-gira, Image.BICUBIC, fillcolor=255)
    return np.asarray(im)


def frases(linhas): return [" ".join(p[0] for p in ln) for ln in linhas]


@pytest.fixture(scope="module")
def leitor():
    yield tesseract.Ajudante("pt")


CORRIDO = [(60, 90 + i * 20, 11, f"Linha {i + 1}: a avaliação da função exige atenção à região.") for i in range(20)]


VARIADO = [(60, 90 + i * 20, 11, ("A avaliação da função exige atenção", "Opções de pagamento: boleto ou cartão", "O juízo determinou nova audiência")[i % 3] + f" {i + 1}") for i in range(20)]


@pytest.mark.parametrize("gira", (0, -6, -1.2, .7, 3))
def test_pagina_torta(leitor, gira):
    a = pagina(*CORRIDO, gira=gira); ang, ls = leitor.ler(a); assert abs(ang - gira) < .15 and frases(ls) == [t for *_, t in CORRIDO]
    x, y = ls[0][0][1] / (250 / 72), (ls[0][0][2] + ls[0][0][4]) / (250 / 72); assert abs(x - 60) < 1.5 and abs(y - 90) < 1.5  # o L de "Linha" apoia na linha de base


def test_colunas_na_ordem(leitor):
    a, b = ([(x, 90 + i * 18, 10, f"{n} {i + 1} com algum texto para encher") for i in range(25)] for x, n in ((50, "esquerda"), (320, "direita")))
    assert frases(leitor.ler(pagina(*a, *b))[1]) == [t for *_, t in a + b]


def test_palavras_curtas_nao_colam(leitor): t = "conforme a região e o histórico de 1 a 3 anos"; assert frases(leitor.ler(pagina(*[(60, 90 + i * 15, 8, t) for i in range(20)]))[1]) == [t] * 20


def test_altura_de_cada_palavra(leitor):
    [(a, b, *_)] = leitor.ler(pagina((60, 200, 20, "mama Hora")))[1]; assert a[0] == "mama" and b[0] == "Hora" and b[4] > 1.2 * a[4]


def test_pagina_vazia_e_foto(leitor):
    assert leitor.ler(np.full((900, 700), 255, np.uint8)) == (0, []) and leitor.ler(np.zeros((900, 700), np.uint8))[0] == 0
    leitor.ler(np.random.default_rng(0).integers(0, 255, (900, 700), np.uint8)); leitor.ler(np.full((3, 3), 200, np.uint8)); assert leitor.vivo()


def test_processo_que_morre_avisa_e_o_seguinte_funciona(monkeypatch):
    monkeypatch.setattr(ocr, "TESSERACT", True); a = pagina(*CORRIDO[:3]); ocr._local.__dict__.pop("ajudante", None); assert len(ocr._ler(a)[1]) == 3
    p = ocr._local.ajudante; p._p.kill(); p._p.wait(); assert not p.vivo()
    with pytest.raises(RuntimeError, match="parou"): p.ler(a)
    assert len(ocr._ler(a)[1]) == 3; del ocr._local.ajudante


def test_processo_termina_com_a_thread(monkeypatch):
    monkeypatch.setattr(ocr, "TESSERACT", True); ps = []
    def fio(): ocr._ler(pagina(*CORRIDO[:2])); ps.append(ocr._local.ajudante._p)
    t = threading.Thread(target=fio); t.start(); t.join(); fim = time.time() + 5
    while ps[0].poll() is None and time.time() < fim: time.sleep(.05)
    assert ps[0].poll() is not None


@pytest.mark.parametrize("lingua, texto", [("en", "The patient should rest"), ("es", "El niño comió piña mañana"), ("fr", "L'élève a reçu ça à Noël")])
def test_outros_idiomas(lingua, texto): assert frases(tesseract.Ajudante(lingua).ler(pagina((60, 200, 16, texto)))[1]) == [texto]


@pytest.mark.parametrize("giro", (90, 270))
def test_pagina_deitada_para_os_dois_lados(app, monkeypatch, giro):
    """De cabeça para baixo, o Tesseract também devolve palavras: vale a posição em que ele lê melhor."""
    from types import SimpleNamespace as NS
    from PySide6.QtGui import QImage
    monkeypatch.setattr(ocr, "TESSERACT", True); a = np.ascontiguousarray(np.rot90(pagina(*VARIADO), giro // 90)); alt, larg = a.shape; k = 250 / 72
    ls = ocr.reconhecer(QImage(a.tobytes(), larg, alt, larg, QImage.Format_Grayscale8).copy(), NS(w=larg / k, h=alt / k, rot=0), k)
    assert [" ".join(p[0] for p in ln["p"]) for ln in ls] == [t for *_, t in VARIADO] and all(abs(ln["d"][1]) > .999 for ln in ls); del ocr._local.ajudante


@pytest.mark.parametrize("graus", (3, 5))
def test_desenho_inclinado_nao_entorta_o_texto(leitor, graus):
    """Traços fortes e inclinados pesam mais que as letras na conta do ângulo."""
    from PIL import ImageDraw
    im = Image.fromarray(pagina(*VARIADO)).copy(); d = ImageDraw.Draw(im); w, h = im.size
    for y in range(h * 6 // 10, h * 9 // 10, 14): d.line((300, y, w - 300, y + (w - 600) * np.tan(np.radians(graus))), fill=0, width=5)
    assert abs(tesseract.inclinacao(np.asarray(im)) - graus) < .3  # sozinha, a conta erra
    ang, ls = leitor.ler(np.asarray(im)); assert ang == 0 and frases(ls)[:20] == [t for *_, t in VARIADO]


def test_pdf_em_outro_idioma_que_o_do_app():
    textos = ["A avaliação da função não é opção", "El niño comió piña mañana", "The patient should rest"]; assert frases(tesseract.Ajudante("en").ler(pagina(*[(60, 200 + i * 60, 16, t) for i, t in enumerate(textos)]))[1]) == textos


def test_emendar_milhares_de_linhas():
    ls = [[("x", i % 50 * 40, i // 50 * 40, 20, 30, i // 50 * 40 + 30, 35)] for i in range(2500)]; t = time.time(); r = tesseract._emendar(ls); assert time.time() - t < .6 and sum(map(len, r)) == 2500 and len(r) == 50
    assert tesseract._emendar([]) == []


def test_fechar_o_pdf_nao_espera_a_pagina(app, monkeypatch, tmp_path):
    import test_ocr
    from editor.sessao import Aba
    monkeypatch.setattr(ocr, "TESSERACT", True); lendo, real = threading.Event(), tesseract.Ajudante.ler
    def ler(s, a): lendo.set(); return real(s, a)
    monkeypatch.setattr(tesseract.Ajudante, "ler", ler); d = pymupdf.open(); [test_ocr.folha(d, deitada=True) for _ in range(4)]; d.save(str(tmp_path / "d.pdf")); a = Aba.nova(tmp_path / "ab", tmp_path / "d.pdf")
    for espera in (0, .3, 1):  # antes de o processo abrir, abrindo e lendo
        le = ocr.Leitor(a.acervo); lendo.clear(); le.iniciar(a.estado.pags); r = le._r; espera and lendo.wait(10); time.sleep(espera); t = time.time(); le.parar()
        assert time.time() - t < 1 and not any(f.is_alive() for f in r.fios) and all(not x.vivo() or x._p.wait(3) is not None for x in r.ajudantes) and not a.acervo.lidas
    le, veio = ocr.Leitor(a.acervo), []; le.acabou.connect(lambda *k: veio.append(k)); le.iniciar(a.estado.pags[:1]); fim = time.time() + 60  # e depois disso ainda lê
    while not veio and time.time() < fim: app.processEvents(); time.sleep(.01)
    assert veio == [(1, "")]; a.fechar(True)
