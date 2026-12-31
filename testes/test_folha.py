"""A folha dentro da foto: achar, endireitar e clarear. As fotos são feitas aqui, com os cantos conhecidos."""
import math
import numpy as np, pytest
from PIL import Image
from PySide6.QtGui import QImage
from editor import folha
from fotos_falsas import foto, pagina, q

PAG = [pagina(k, 900, 1273) for k in range(2)]


def erro(a, c): return max(math.dist(x, (min(1, max(0, u)), min(1, max(0, v)))) for x, (u, v) in zip(a, c))


@pytest.mark.parametrize("mesa", ["madeira", "escura", "clara", "verde"])
@pytest.mark.parametrize("s,inclina,gira,cheio", [(0, .02, 3, .6), (1, .06, 10, .72), (4, .06, 16, .7)])
def test_acha_os_quatro_cantos(app, mesa, s, inclina, gira, cheio):
    im, c = foto(mesa, 900, 1200, s, inclina, gira, cheio=cheio, pag=PAG[s % 2]); a = folha.achar(q(im)); assert a and erro(a, c) < .03 and folha.valida(a)
    reta, tam = folha.endireitar(q(im), a); assert tam == pytest.approx((595.276, 841.89)) and reta.width() / reta.height() == pytest.approx(210 / 297, abs=.003)


def test_folha_deitada(app):
    im, c = foto("escura", 1200, 900, 1, .04, 5, cheio=.75, pag=PAG[0].rotate(90, expand=True)); a = folha.achar(q(im)); assert erro(a, c) < .03 and folha.endireitar(q(im), a)[1] == pytest.approx((841.89, 595.276))


@pytest.mark.parametrize("img", [Image.new("RGB", (600, 800), (120, 90, 60)), Image.new("RGB", (30, 30), "white"), Image.fromarray(np.random.default_rng(1).integers(0, 255, (400, 300, 3), np.uint8))])
def test_sem_folha_nao_inventa(app, img): assert folha.achar(q(img)) is None


def test_imagem_nula(app): assert folha.achar(QImage()) is None


def test_pagina_reta_e_o_que_estava_na_folha(app):
    """Compara com a folha original: cada parte volta para o seu lugar."""
    im, c = foto("escura", 1500, 2000, 1, .05, 8, sombra=0, cheio=.75, pag=PAG[0]); reta, _ = folha.endireitar(q(im), c)
    a = np.asarray(PAG[0].convert("L").resize((90, 127), Image.BOX), float); g = reta.convertToFormat(QImage.Format_Grayscale8); b = np.frombuffer(g.constBits(), np.uint8).reshape(g.height(), g.bytesPerLine())[:, :g.width()]
    b = np.asarray(Image.fromarray(b.copy()).resize((90, 127), Image.BOX), float); assert np.corrcoef(a.ravel(), b.ravel())[0, 1] > .97


@pytest.mark.parametrize("w,h,esperado", [(1000, 1414, (595.276, 841.89)), (1100, 1424, (612, 792)), (1000, 1647, (612, 1008)), (1414, 1000, (841.89, 595.276)), (1000, 1000, (841.89, 841.89)), (400, 1600, (210.47, 841.89))])
def test_papel_pela_proporcao(w, h, esperado): assert folha.papel(w / h) == pytest.approx(esperado, abs=.1)


def test_foto_inteira_nao_e_esticada(app):
    i = QImage(800, 600, QImage.Format_RGB32); assert folha.endireitar(i, folha.INTEIRA)[0].size() == i.size(); g = QImage(9000, 3000, QImage.Format_RGB32); g.fill(0); assert folha.endireitar(g, folha.INTEIRA)[0].width() == folha.MAIOR


def test_cantos_do_avesso_nao_valem():
    assert folha.valida(folha.INTEIRA) and not folha.valida(((1, 0), (0, 0), (1, 1), (0, 1))) and not folha.valida(((0, 0), (1, 0), (.1, .1), (0, 1))) and not folha.valida(((0, 0),) * 4)


@pytest.mark.parametrize("modo", ["clarear", "cinza"])
def test_papel_fica_branco_e_a_cor_fica(app, modo):
    im, c = foto("madeira", 1200, 1600, 5, .02, 3, sombra=.5, cheio=.8, pag=PAG[0]); reta, _ = folha.endireitar(q(im), folha.achar(q(im))); w, h = reta.width(), reta.height()
    papel = lambda i: [i.pixelColor(int(x * w), int(y * h)).lightness() for x in (.04, .96) for y in (.2, .5, .8)]; assert min(papel(reta)) < 200  # noqa: E731
    t = folha.tratar(reta, modo); assert t.size() == reta.size() and min(papel(t)) > 240; azul = t.pixelColor(int(w * 460 / 595), int(h * 745 / 842)); assert (azul.blue() > azul.red() + 80) == (modo == "clarear") and azul.lightness() < 190


def test_como_na_foto_nao_muda(app): i = QImage(50, 50, QImage.Format_RGB32); i.fill(0x445566); assert folha.tratar(i, "original") is i


@pytest.mark.parametrize("w,h", [(1, 1), (3, 700), (700, 3), (50, 40)])
def test_imagens_minusculas_nao_quebram(app, w, h):
    i = QImage(w, h, QImage.Format_RGB32); i.fill(0x808080); [folha.tratar(i, m) for m in folha.MODOS]; folha.achar(i)
