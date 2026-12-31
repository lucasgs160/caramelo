"""Extrair as imagens de um PDF: o que sai, com que qualidade, e a janela."""
import io
from dataclasses import replace

import numpy as np
import pymupdf
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox, QProgressDialog

from editor import extrair
from editor.sessao import Aba
from test_tela import ate, j  # noqa: F401


def figura(w=400, h=300):
    a = np.zeros((h, w, 3), np.uint8)
    a[:, : w // 2], a[: h // 2, w // 2:], a[h // 2:, w // 2:] = (220, 30, 30), (30, 200, 30), (30, 30, 220)
    return Image.fromarray(a)


def gravada(img, formato="PNG", **k):
    b = io.BytesIO()
    img.save(b, formato, **k)
    return b.getvalue()


def abrir(tmp_path, fn, nome="doc.pdf"):
    d = pymupdf.open()
    fn(d)
    d.save(tmp_path / nome)
    d.close()
    return Aba.nova(tmp_path / "abas", tmp_path / nome, None)


def janela(aba):
    d = extrair.DialogoExtrair(aba)
    d.setAttribute(Qt.WA_DontShowOnScreen)
    d.show()
    assert ate(lambda: not d._relogio.isActive(), 20)
    return d


def tirar(aba, pasta, todas=True):
    d = janela(aba)
    if todas:
        d._marcar(True)
    pasta.mkdir(exist_ok=True)
    feitos, falhas = d.gravar(pasta)
    d.reject()
    assert not falhas
    return feitos


def uma(b):
    return lambda d: d.new_page().insert_image((50, 50, 350, 275), stream=b)


# ---------------------------------------------------------------- o que sai
@pytest.mark.parametrize("modo", ["RGB", "L"])
def test_foto_jpg_sai_igual_byte_a_byte(app, tmp_path, modo):
    b = gravada(figura().convert(modo), "JPEG", quality=90)
    f, = tirar(abrir(tmp_path, uma(b)), tmp_path / "s")
    assert f.suffix == ".jpg" and f.read_bytes() == b


@pytest.mark.parametrize("img,ext", [(figura(), "png"), (figura().convert("P"), "png"), (figura().convert("L"), "png"), (figura().convert("1"), "png")])
def test_sem_perda_continua_sem_perda(app, tmp_path, img, ext):
    f, = tirar(abrir(tmp_path, uma(gravada(img))), tmp_path / "s")
    assert f.suffix == f".{ext}" and Image.open(f).size == (400, 300)
    assert abs(np.asarray(Image.open(f).convert("RGB")).astype(int) - np.asarray(img.convert("RGB"))).max() <= 2


def test_cores_de_grafica_viram_jpg_comum(app, tmp_path):
    f, = tirar(abrir(tmp_path, uma(gravada(figura().convert("CMYK"), "JPEG", quality=95))), tmp_path / "s")
    i = Image.open(f)
    assert f.suffix == ".jpg" and i.mode == "RGB" and i.size == (400, 300) and i.getpixel((50, 50))[0] > 150 > i.getpixel((50, 50))[1]


@pytest.mark.parametrize("formato", ["PNG", "JPEG"])
def test_transparencia_continua(app, tmp_path, formato):
    if formato == "PNG":
        i = figura().convert("RGBA")
        i.putalpha(Image.linear_gradient("L").resize(i.size))
        fn = uma(gravada(i))
    else:  # uma foto com a máscara em outro tamanho
        fn = lambda d: d.new_page().insert_image((50, 50, 350, 275), stream=gravada(figura(), "JPEG"), mask=gravada(Image.linear_gradient("L").resize((200, 150))))  # noqa: E731
    f, = tirar(abrir(tmp_path, fn), tmp_path / "s")
    i = Image.open(f)
    assert f.suffix == ".png" and i.mode == "RGBA" and i.size == (400, 300) and i.getpixel((50, 5))[3] < 40 and i.getpixel((50, 295))[3] > 215


def test_formato_raro_vira_png(app, tmp_path):
    f, = tirar(abrir(tmp_path, uma(gravada(figura(), "JPEG2000"))), tmp_path / "s")
    assert f.suffix == ".png" and Image.open(f).size == (400, 300)


def test_cores_invertidas_saem_como_aparecem(app, tmp_path):
    def fn(d):
        uma(gravada(figura().convert("L")))(d)
        d.xref_set_key(d[0].get_images()[0][0], "Decode", "[1 0]")
    f, = tirar(abrir(tmp_path, fn), tmp_path / "s")
    assert abs(Image.open(f).convert("L").getpixel((50, 50)) - (255 - figura().convert("L").getpixel((50, 50)))) <= 2


def test_a_miniatura_nao_encolhe_a_pagina_nem_o_que_sai(app, tmp_path):
    """A biblioteca guarda a imagem aberta: encolhê-la para a miniatura já estragou o arquivo gravado."""
    a = abrir(tmp_path, uma(gravada(figura(1600, 1200).convert("P"))))
    f, = tirar(a, tmp_path / "s")
    assert Image.open(f).size == (1600, 1200)


# ---------------------------------------------------------------- o que é achado
def test_repetida_sai_uma_vez_e_a_nao_usada_nao_sai(app, tmp_path):
    def fn(d):
        x = d.new_page().insert_image((50, 50, 350, 275), stream=gravada(figura(), "JPEG"))
        d.new_page().insert_image((50, 50, 100, 100), xref=x)
        p = d.new_page()  # a terceira página só cita a imagem na lista de recursos
        d.xref_set_key(p.xref, "Resources", f"<</XObject<</Sobra {d[0].insert_image((0, 0, 60, 60), stream=gravada(figura(90, 90)))} 0 R>>>>")
    d = janela(abrir(tmp_path, fn))
    assert [(a.w, v) for a, v in d.achadas.items()] == [(400, [1, 2]), (90, [1])]
    d.reject()


def test_dentro_de_outro_desenho(app, tmp_path):
    def fn(d):
        o = pymupdf.open()
        uma(gravada(figura(), "JPEG"))(o)
        d.new_page().show_pdf_page(pymupdf.Rect(0, 0, 300, 400), o, 0)
    assert len(tirar(abrir(tmp_path, fn), tmp_path / "s")) == 1


def test_imagem_posta_no_app_tambem_sai(app, tmp_path):
    a = abrir(tmp_path, lambda d: d.new_page())
    b = gravada(figura(120, 90))
    (a.imagens.pasta).mkdir(exist_ok=True)
    (a.imagens.pasta / "x.png").write_bytes(b)
    u = a.estado.pags[0].uid
    a.aplicar(replace(a.estado, objs={u: ({"id": "1", "t": "imagem", "img": "x.png", "rot": 0, "opac": 1, "x": 0, "y": 0, "w": 100, "h": 75}, {"id": "2", "t": "nota", "texto": "oi", "rot": 0, "x": 9, "y": 9, "w": 18, "h": 18, "cor": "#ffcc00"})}), {u})
    f, = tirar(a, tmp_path / "s")
    assert f.read_bytes() == b


def test_imagem_estragada_nao_impede_as_outras(app, tmp_path):
    def fn(d):
        uma(gravada(figura()))(d)
        uma(gravada(figura(200, 100), "JPEG"))(d)
        d.update_stream(d[1].get_images()[0][0], b"nada", compress=False)
        d.xref_set_key(d[1].get_images()[0][0], "Filter", "/DCTDecode")
    d = janela(abrir(tmp_path, fn))
    (tmp_path / "s").mkdir()
    feitos, falhas = d.gravar(tmp_path / "s")
    assert len(feitos) + falhas == 2 and any(Image.open(f).size == (400, 300) for f in feitos)
    d.reject()


# ---------------------------------------------------------------- a janela
def tres(d):
    for w, h in ((400, 300), (30, 30), (300, 200)):
        d.new_page().insert_image((50, 50, 350, 275), stream=gravada(figura(w, h)))


def test_pequenas_vem_desmarcadas(app, tmp_path):
    d = janela(abrir(tmp_path, tres))
    assert [a.w for a in d.marcadas()] == [400, 300] and d.recado.text() == "2 de 3 imagens marcadas. 1 muito pequena ficou desmarcada."
    d.b_todas.click()
    assert len(d.marcadas()) == 3 and "pequena" not in d.recado.text()
    d.b_nenhuma.click()
    assert not d.marcadas() and not d.b_ir.isEnabled()
    d.reject()


def test_marcar_com_mouse_e_teclado(app, tmp_path):
    d = janela(abrir(tmp_path, tres))
    r = d.lista.visualItemRect(d.lista.item(0))
    QTest.mouseClick(d.lista.viewport(), Qt.LeftButton, pos=r.center())  # na miniatura
    assert len(d.marcadas()) == 1
    QTest.mouseClick(d.lista.viewport(), Qt.LeftButton, pos=r.topLeft() + QPoint(18, 30))  # na caixinha: não pode marcar e desmarcar
    assert len(d.marcadas()) == 2
    d.lista.setCurrentRow(1)
    QTest.keyClick(d.lista, Qt.Key_Space)
    assert len(d.marcadas()) == 3
    d.reject()


def test_pdf_sem_imagem(app, tmp_path):
    d = janela(abrir(tmp_path, lambda d: d.new_page().insert_text((72, 72), "só texto")))
    assert "não tem imagens" in d.recado.text() and not d.b_ir.isEnabled() and not d.b_todas.isEnabled()
    assert not any(x.isVisibleTo(d) for x in (d.explica, d.lista, d.b_todas, d.b_nenhuma, d.b_ir)) and d.b_nao.text() == "Fechar" and d.height() < 200
    d.reject()


def test_nomes_nao_escrevem_por_cima(app, tmp_path):
    a = abrir(tmp_path, uma(gravada(figura())), "relatório.pdf")
    um, dois = tirar(a, tmp_path / "s"), tirar(a, tmp_path / "s")
    assert um[0].name == "relatório - imagem 01 (página 1).png" and dois[0].name == "relatório - imagem 01 (página 1) (2).png"


def test_pelo_menu_ate_a_pasta(j, tmp_path, monkeypatch):
    m = QMenu()
    j._menu_casa(m)
    nome = "Extrair imagens…"
    assert nome in [a.text() for a in m.actions()] and nome in [a.text() for a in j.b_salvar.menu().actions()] and nome in [a.text() for a in j.b_converter.menu().actions()]
    d = pymupdf.open()
    tres(d)
    d.save(tmp_path / "fotos.pdf")
    j.abrir_arquivo(str(tmp_path / "fotos.pdf"))
    (tmp_path / "s").mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path / "s"))

    def exec_(d):
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        ate(lambda: not d._relogio.isActive())
        d.b_ir.click()
    monkeypatch.setattr(extrair.DialogoExtrair, "exec", exec_)
    recados = []
    monkeypatch.setattr(j, "avisar", recados.append)
    j.extrair_imagens()
    assert len(list((tmp_path / "s").iterdir())) == 2 and recados[0].startswith("2 imagens em")


def test_sem_pdf_aberto_escolhe_um_que_nao_fica_na_tela(j, tmp_path, pdf, monkeypatch):
    j.fechar_guia(0)
    abas = len(list(j.sessao.abas_dir.iterdir()))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(pdf), ""))
    vistos = []
    monkeypatch.setattr(extrair.DialogoExtrair, "exec", lambda d: vistos.append(d.aba.nome))
    monkeypatch.setattr(QMessageBox, "exec", lambda m: pytest.fail("nada foi salvo"))
    j.extrair_imagens()
    assert vistos == ["original.pdf"] and not j.guias and len(list(j.sessao.abas_dir.iterdir())) == abas


def test_nome_com_espaco_e_acento(app, tmp_path):
    """O PDF escreve o nome da imagem com códigos: /Foto#201."""
    def fn(d):
        uma(gravada(figura()))(d)
        p = d[0]
        x, *_, nome, _ = p.get_images()[0]
        d.xref_set_key(p.xref, "Resources", f"<</XObject<</Foto#20#e71 {x} 0 R>>>>")
        for k in p.get_contents():
            d.update_stream(k, d.xref_stream(k).replace(b"/" + nome.encode(), b"/Foto#20#e71"))
    assert len(tirar(abrir(tmp_path, fn), tmp_path / "s")) == 1


def test_falha_ao_gravar_conta_o_que_saiu_e_nao_prende_a_janela(app, tmp_path, monkeypatch):
    d = janela(abrir(tmp_path, tres))
    (tmp_path / "s").mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path / "s"))
    _original, vezes = extrair.original, []

    def cheio(*a):
        vezes.append(1)
        if len(vezes) == 2:
            raise OSError(28, "Disco cheio")
        return _original(*a)
    monkeypatch.setattr(extrair, "original", cheio)
    d.b_ir.click()
    assert d.isVisible() and "Disco cheio. 1 imagem já tinha sido salva." in d.recado.text() and len(list((tmp_path / "s").iterdir())) == 1
    ate(lambda: False, 4.5)  # o diálogo de progresso abre sozinho depois de 4 s, se ninguém o encerrar
    assert not any(p.isVisible() for p in d.findChildren(QProgressDialog))
    d.reject()


def test_imagem_branca_aparece_nos_dois_temas(app, tmp_path):
    from editor import tema
    try:
        for escuro in (False, True):
            tema.aplicar(escuro)
            d = janela(abrir(tmp_path, uma(gravada(Image.new("L", (300, 200), 255)))))
            ate(lambda: False, .1)
            r, g = d.lista.visualItemRect(d.lista.item(0)), d.lista.viewport().grab().toImage()
            k = g.devicePixelRatio()
            linha = [g.pixelColor(int(r.center().x() * k), int(y * k)).lightness() for y in range(r.top(), r.top() + 90)]
            assert max(linha) > 245 and min(linha) < 200
            d.reject()
    finally:
        tema.aplicar(False)


def test_janela_nao_tem_duas_funcoes_com_o_mesmo_nome():
    """A janela principal é feita de várias partes: um nome repetido apagaria, sem aviso, a função da outra parte."""
    from editor.janela import Janela
    de = {}
    for parte in (Janela, *Janela.__bases__[:-1]):
        for nome in (k for k, v in vars(parte).items() if callable(v) and not k.startswith("__")):
            assert nome not in de, f"{nome}: {de[nome]} e {parte.__name__}"
            de[nome] = parte.__name__
