"""Imagens para PDF e PDF para imagens: o que entra no arquivo, a janela e os caminhos até ela."""
import io, shutil, zlib
from pathlib import Path
import numpy as np, pymupdf, pytest
from PIL import Image, ImageCms
from PIL.PngImagePlugin import PngInfo
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QAction, QColorSpace, QDragEnterEvent, QDragMoveEvent, QDropEvent, QImage, QImageReader
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMenu, QMessageBox, QToolButton
from editor import impressao, imagens_pdf as ip, janela as jan, janela_arquivos, tema
from editor.imagem import sem_dados
from editor.local import TEM_FORMATOS
from editor.sessao import Aba, Sessao
from test_idiomas import JANELA, OUTROS, em
from test_tela import ate, esperar, j  # noqa: F401

CORES = [(230, 20, 20), (20, 200, 20), (20, 20, 220), (240, 220, 30)]  # alto à esquerda, alto à direita, baixo à esquerda, baixo à direita
BRANCO = (255, 255, 255)

def quadro(w=400, h=300, modo="RGB"):
    a = np.zeros((h, w, 3), np.uint8); a[:h // 2, :w // 2], a[:h // 2, w // 2:], a[h // 2:, :w // 2], a[h // 2:, w // 2:] = CORES; return Image.fromarray(a).convert(modo)

def gravar(c, img=None, **k): (img or quadro()).save(c, **k); return c

def criar(tmp, *cs, papel="imagem", margem=0, giros=()):
    fs = [ip.ler_foto(c, k, n) for c in cs for n in [ip._paginas(c)] for k in range(n)]
    for f, g in zip(fs, giros): f.giro = g
    s = tmp / "saida.pdf"; s.unlink(missing_ok=True); assert ip.criar_pdf(fs, s, papel, margem) == []; return pymupdf.open("pdf", s.read_bytes())

def cantos(p, borda=.12):
    """As cores perto dos quatro cantos da página, na ordem de CORES."""
    m = p.get_pixmap(alpha=False); x, y = int(m.width * borda), int(m.height * borda)
    return [m.pixel(*q) for q in ((x, y), (m.width - 1 - x, y), (x, m.height - 1 - y), (m.width - 1 - x, m.height - 1 - y))]

def iguais(a, b, folga=14): return all(abs(x - y) <= folga for p, q in zip(a, b) for x, y in zip(p, q))

def dados(d, i=0): return d.xref_stream_raw(d[i].get_images()[0][0])

def cm(p): return round(p.rect.width / ip.CM, 1), round(p.rect.height / ip.CM, 1)

# ---------------------------------------------------------------- o que entra no arquivo
@pytest.mark.parametrize("k", [dict(quality=90), dict(quality=90, progressive=True), dict(quality=90, modo="L"), dict(quality=90, modo="CMYK")])
def test_jpeg_entra_sem_recomprimir(app, tmp_path, k):
    k = dict(k); c = gravar(tmp_path / "a.jpg", quadro(modo=k.pop("modo", "RGB")), **k); d = criar(tmp_path, c); assert dados(d) == sem_dados(c.read_bytes()) and "DCTDecode" in d.xref_object(d[0].get_images()[0][0])
    if quadro_rgb := Image.open(c).mode == "RGB": assert iguais(cantos(d[0]), CORES) and quadro_rgb

def test_jpeg_continua_igual_depois_de_salvar(app, tmp_path):
    """Direto, e também depois de fechar e reabrir o app, quando o PDF é gravado por outro caminho."""
    c = gravar(tmp_path / "a.jpg", quality=90); certo = sem_dados(c.read_bytes()); pasta = tmp_path / "abas" / "x"; pasta.mkdir(parents=True)
    ip.criar_pdf([ip.ler_foto(c)], pasta / "base.pdf"); a = Aba.montada(pasta, "a.pdf"); a.salvar(tmp_path / "1.pdf"); assert dados(pymupdf.open(tmp_path / "1.pdf")) == certo; a.fechar(False)
    a = Aba.restaurar(pasta); a.salvar(tmp_path / "2.pdf"); assert dados(pymupdf.open(tmp_path / "2.pdf")) == certo; a.fechar(True)

@pytest.mark.parametrize("aviso", range(1, 9))
def test_aviso_de_giro_da_camera(app, tmp_path, aviso):
    """Os oito valores, sem e com o giro escolhido na janela. A referência é o próprio Qt, que o app usa para mostrar imagens."""
    e = Image.Exif(); e[0x112] = aviso; c = gravar(tmp_path / "a.jpg", exif=e, quality=95); r = QImageReader(str(c)); r.setAutoTransform(True); certo = r.read(); f = ip.ler_foto(c)
    assert f.mini.size().toTuple()[0] < f.mini.height() if aviso > 4 else f.mini.width() > f.mini.height()
    for giro in (0, 90, 180, 270):
        img = certo.transformed(ip.QTransform().rotate(giro)); w, h = img.width(), img.height(); esperado = [img.pixelColor(*q).getRgb()[:3] for q in ((w // 8, h // 8), (w - w // 8, h // 8), (w // 8, h - h // 8), (w - w // 8, h - h // 8))]
        d = criar(tmp_path, c, giros=[giro]); p = d[0]; assert (p.rect.width > p.rect.height) == (w > h) and iguais(cantos(p), esperado), (aviso, giro)
        assert dados(d) == sem_dados(c.read_bytes()) and p.rotation == 0; d.close()

def test_giro_no_png_e_no_tiff(app, tmp_path):
    for n in ("a.png", "a.tif"): d = criar(tmp_path, gravar(tmp_path / n), giros=[90]); assert iguais(cantos(d[0]), [CORES[k] for k in (2, 0, 3, 1)]); d.close()
    d = criar(tmp_path, gravar(tmp_path / "b.tif", tiffinfo={0x112: 6})); assert iguais(cantos(d[0]), [CORES[k] for k in (2, 0, 3, 1)]) and d[0].rect.width < d[0].rect.height

def test_local_data_e_camera_nao_vao_para_o_pdf(app, tmp_path):
    e = Image.Exif(); e[0x10F] = "MarcaSecreta"; e[0x110] = "ModeloSecreto"; e[0x132] = "2026:12:01 08:09:10"; e.get_ifd(0x8825).update({1: "S", 2: (19., 55., 7.), 0x1D: "2026:12:01"}); e.get_ifd(0x8769)[0x927C] = b"NotaSecreta"
    t = PngInfo(); t.add_text("Author", "AutorSecreto"); t.add_itxt("XML:com.adobe.xmp", "XmpSecreto")
    cs = [gravar(tmp_path / "PastaSecreta.jpg", exif=e, comment=b"ComentarioSecreto", xmp=b"<x>XmpSecreto</x>"), gravar(tmp_path / "b.png", pnginfo=t), gravar(tmp_path / "c.png", quadro(modo="RGBA"), pnginfo=t),
          gravar(tmp_path / "d.webp", exif=e), gravar(tmp_path / "e.tif", tiffinfo={0x10F: "MarcaSecreta", 0x13B: "AutorSecreto"})]
    assert b"MarcaSecreta" in cs[0].read_bytes() and b"AutorSecreto" in cs[1].read_bytes()
    d = criar(tmp_path, *cs); tudo = (tmp_path / "saida.pdf").read_bytes() + b"".join(d.xref_object(x).encode() + (d.xref_stream(x) or b"") for x in range(1, d.xref_length()))
    assert len(d) == 5 and not [s for s in (b"Secret", b"2026:12:01", b"Exif", "Secret".encode("utf-16-le")) if s in tudo] and not any(d.metadata[k] for k in ("author", "title", "creator", "creationDate"))

def test_png_transparente_fica_com_fundo_branco(app, tmp_path):
    a = quadro(modo="RGBA"); a.paste((0, 0, 0, 0), (0, 0, 200, 150)); a.paste((0, 0, 0, 128), (200, 0, 400, 150)); esperado = [BRANCO, (127, 127, 127), *CORES[2:]]
    d = criar(tmp_path, gravar(tmp_path / "a.png", a)); assert iguais(cantos(d[0]), esperado, 3) and d[0].get_images()[0][1] == 0; d.close()
    b = quadro().quantize(4, dither=Image.Dither.NONE); b.info["transparency"] = b.getpixel((10, 10)); assert iguais(cantos(criar(tmp_path, gravar(tmp_path / "b.png", b))[0])[:1], [BRANCO], 1)
    assert iguais(cantos(criar(tmp_path, gravar(tmp_path / "c.gif", b))[0])[:1], [BRANCO], 1)

def test_png_vai_direto_e_sem_perda(app, tmp_path):
    ruido = np.random.default_rng(3).integers(0, 256, (90, 120, 3), np.uint8); tons = (np.arange(120 * 90).reshape(90, 120) * 6 % 65536).astype(np.uint16)
    for n, img, k in (("rgb", Image.fromarray(ruido), {}), ("cinza", Image.fromarray(ruido[..., 0]), {}), ("paleta", Image.fromarray(ruido).quantize(50), {}), ("bit", Image.fromarray(ruido).convert("1"), {}),
                      ("alfa", Image.fromarray(ruido).convert("RGBA"), {}), ("dezesseis", Image.fromarray(tons), {})):
        c = gravar(tmp_path / f"{n}.png", img, **k); d = criar(tmp_path, c); x = d[0].get_images()[0][0]; pix = pymupdf.Pixmap(d, x)
        if n != "dezesseis": assert np.array_equal(np.frombuffer(pymupdf.Pixmap(pymupdf.csRGB, pix).samples, np.uint8).reshape(90, 120, 3), np.asarray(img.convert("RGB"))), n
        else: assert abs(int(pix.pixel(50, 40)[0]) - int(tons[40, 50]) // 256) <= 1
        assert "FlateDecode" in d.xref_object(x) and (tmp_path / "saida.pdf").stat().st_size < c.stat().st_size + 2500, n; d.close()

def test_png_entrelacado(app, tmp_path):
    """O Pillow não grava assim; o arquivo é montado à mão, com um ponto de cada cor e as sete passagens."""
    px = [[CORES[0], CORES[1]], [CORES[2], CORES[3]]]; bloco = lambda t, c: len(c).to_bytes(4, "big") + t + c + zlib.crc32(t + c).to_bytes(4, "big")
    linhas = b"\0" + bytes(px[0][0]) + b"\0" + bytes(px[0][1]) + b"\0" + bytes(px[1][0]) + bytes(px[1][1])  # passagens 1, 6 e 7 de uma imagem 2 x 2
    c = tmp_path / "e.png"; c.write_bytes(b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", bytes([0, 0, 0, 2, 0, 0, 0, 2, 8, 2, 0, 0, 1])) + bloco(b"IDAT", zlib.compress(linhas)) + bloco(b"IEND", b""))
    d = criar(tmp_path, c); pix = pymupdf.Pixmap(d, d[0].get_images()[0][0]); assert [pix.pixel(x, y) for y in (0, 1) for x in (0, 1)] == CORES

def test_perfil_de_cor_vai_junto(app, tmp_path):
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    for n in ("a.jpg", "a.png", "p.png"): d = criar(tmp_path, gravar(tmp_path / n, quadro(modo="P" if n[0] == "p" else "RGB"), icc_profile=icc)); x = d[0].get_images()[0][0]; assert "ICCBased" in d.xref_object(int(d.xref_get_key(x, "ColorSpace")[1].split()[0]) if d.xref_get_key(x, "ColorSpace")[0] == "xref" else x) and iguais(cantos(d[0]), cantos(criar(tmp_path, gravar(tmp_path / ("s" + n), quadro(modo="P" if n[0] == "p" else "RGB")))[0]), 4), n
    d = criar(tmp_path, gravar(tmp_path / "ruim.png", icc_profile=b"isto nao e um perfil" * 20)); assert iguais(cantos(d[0]), CORES, 1)

def test_outros_formatos(app, tmp_path):
    for n in ("a.bmp", "a.gif", "a.webp", "a.tif"): assert iguais(cantos(criar(tmp_path, gravar(tmp_path / n))[0]), CORES, 45), n
    assert iguais(cantos(criar(tmp_path, gravar(tmp_path / "errada.png", format="JPEG", quality=95))[0]), CORES)  # vale o conteúdo, e não a extensão

def test_tiff_com_varias_paginas_e_gif_animado(app, tmp_path):
    c = gravar(tmp_path / "varias.tif", save_all=True, append_images=[Image.new("RGB", (300, 400), CORES[1]), Image.new("RGB", (400, 300), CORES[2])]); d = criar(tmp_path, c); assert len(d) == 3 and iguais(cantos(d[0]), CORES) and cantos(d[1])[0] == CORES[1] and cantos(d[2])[0] == CORES[2]
    assert [ip.ler_foto(c, k, 3).nome for k in range(3)] == ["varias.tif (1)", "varias.tif (2)", "varias.tif (3)"]; d.close()
    assert len(criar(tmp_path, gravar(tmp_path / "a.gif", save_all=True, append_images=[quadro().rotate(180)]))) == 1

def test_foto_maior_do_que_o_qt_abre(app, tmp_path):
    """Mais de 64 megapixels: não cabe no limite de memória do Qt, e entra porque não precisa ser lida inteira."""
    c = gravar(tmp_path / "g.jpg", Image.new("RGB", (9600, 7200), CORES[1]), quality=60); assert QImage(str(c)).isNull(); d = criar(tmp_path, c); assert dados(d) == sem_dados(c.read_bytes()) and cm(d[0]) == (29.7, 22.3)

def test_jpeg_cortado_e_a_mesma_imagem_duas_vezes(app, tmp_path):
    b = gravar(tmp_path / "a.jpg", quality=95).read_bytes(); (tmp_path / "c.jpg").write_bytes(b[:int(len(b) * .8)]); d = criar(tmp_path, tmp_path / "a.jpg", tmp_path / "c.jpg", tmp_path / "a.jpg", giros=[0, 0, 180])
    assert len(d) == 3 and iguais(cantos(d[1])[:1], CORES[:1], 20) and iguais(cantos(d[0]), CORES) and iguais(cantos(d[2]), CORES[::-1])

def test_nome_com_arroba_2x(app, tmp_path): assert iguais(cantos(criar(tmp_path, gravar(tmp_path / "logo@2x.png", quadro(modo="RGBA")))[0]), CORES, 1)  # o Qt desenharia na metade do tamanho

def test_folha_a3_a_600_dpi(app, tmp_path):
    antes = QImageReader.allocationLimit(); im = Image.new("1", (7016, 9921), 1); im.paste(0, (0, 0, 3508, 4960))
    for n in ("a.png", "a.tif"): c = gravar(tmp_path / n, im, dpi=(600, 600)); d = criar(tmp_path, c); assert cm(d[0]) == (29.7, 42) and iguais(cantos(d[0]), [(0, 0, 0), BRANCO, BRANCO, BRANCO], 1); d.close()
    assert QImageReader.allocationLimit() == antes  # o limite continua valendo para as imagens que vêm dentro dos PDFs

def test_perfil_dividido_no_jpeg_vai_inteiro(app, tmp_path):
    icc = bytes(QColorSpace(QColorSpace.AdobeRgb).iccProfile()); icc = (150_000).to_bytes(4, "big") + icc[4:] + bytes(range(1, 251)) * 600; icc = icc[:150_000]; c = gravar(tmp_path / "a.jpg", icc_profile=icc, quality=95); assert c.read_bytes().count(b"ICC_PROFILE") == 3
    d = criar(tmp_path, c, c); x = d[0].get_images()[0][0]; assert dados(d) == sem_dados(c.read_bytes()) and d.xref_stream(int(d.xref_get_key(x, "ColorSpace")[1].split()[1])) == icc and len(d) == 2

def test_cores_do_tiff_cmyk_seguem_o_perfil(app, tmp_path):
    certo = QImage(4, 4, QImage.Format_CMYK8888); certo.fill(Qt.red); assert ip._em_rgb(certo).format() == QImage.Format_RGB32
    for icc in (f.read_bytes() for f in Path(r"C:\Windows\System32\spool\drivers\color").glob("*.ic[cm]")):
        q = QColorSpace.fromIccProfile(icc)
        if icc[16:20] == b"CMYK" and q.isValid():
            im = quadro(modo="CMYK"); a, b = (cantos(criar(tmp_path, gravar(tmp_path / n, im, icc_profile=icc, **k))[0]) for n, k in (("a.tif", {}), ("a.jpg", {"quality": 100}))); assert iguais(a, b, 12); break
    else: pytest.skip("este Windows não tem um perfil CMYK que o Qt leia")

def test_miniatura_e_blocos_estranhos_do_jpeg_ficam_de_fora():
    im = io.BytesIO(); quadro().save(im, "JPEG"); b = im.getvalue(); n = 4 + int.from_bytes(b[4:6], "big") - 2 + 2; jfif = b[6:n]; seg = lambda m, c: b"\xff" + m + (len(c) + 2).to_bytes(2, "big") + c; assert jfif[:4] == b"JFIF" and sem_dados(b) == b
    com = b[:2] + seg(b"\xe0", jfif[:12] + b"\x02\x02" + b"MiniaturaXYZ") + seg(b"\xee", b"OutroPrograma") + b[n:]; assert sem_dados(com) == b
    ad = io.BytesIO(); quadro(modo="CMYK").save(ad, "JPEG"); assert b"Adobe" in sem_dados(ad.getvalue()) == ad.getvalue()

def test_tiff_cortado_avisa_que_faltam_paginas(casa, tmp_path):
    c = gravar(tmp_path / "v.tif", save_all=True, append_images=[quadro()] * 5); assert ip._paginas(c) == 6; c.write_bytes(c.read_bytes()[:int(c.stat().st_size * .6)])
    d = abrir(casa, c); n = len(nomes(d)); assert 2 <= n <= 4 and nomes(d)[0] == "v.tif (1)" and f"v.tif ({n + 1})" in d.aviso.text() and "Não foi possível abrir" in d.aviso.text(); d.reject()

@pytest.mark.so_windows
def test_caminho_com_mais_de_260_letras(app, tmp_path):
    p = Path("\\\\?\\" + str(tmp_path)) / ("a" * 120) / ("b" * 120); p.mkdir(parents=True); gravar(p / "foto.jpg"); c = Path(str(p / "foto.jpg")[4:]); assert len(str(c)) > 260 and ip.e_imagem(c); d = criar(tmp_path, c); assert dados(d) == sem_dados((p / "foto.jpg").read_bytes()); shutil.rmtree(p.parent)

def test_erro_que_ninguem_previu_nao_derruba_as_outras(casa, tmp_path, monkeypatch, avisos):
    ler, por = ip.ler_foto, ip._por_foto; monkeypatch.setattr(ip, "ler_foto", lambda c, *a: ler(c, *a) if "foto2" not in str(c) else [].falta); monkeypatch.setattr(ip, "_por_foto", lambda d, f, *a: por(d, f, *a) if "foto3" not in f.nome else {}["x"])
    d = abrir(casa, *cores(tmp_path)); assert nomes(d) == ["foto1.png", "foto3.png", "foto4.png"] and d.aviso.text() == "foto2.png não entrou. Não foi possível abrir a imagem."; assert len(aceitar(d)) == 2 and "foto3.png" in avisos[0]

# ---------------------------------------------------------------- tamanho da página
def test_tamanho_igual_ao_da_imagem(app, tmp_path):
    casos = [((4000, 3000), {}, (29.7, 22.3)), ((3000, 4000), {"dpi": (72, 72)}, (22.3, 29.7)), ((800, 600), {}, (21.2, 15.9)), ((2480, 3508), {"dpi": (300, 300)}, (21, 29.7)), ((3508, 4961), {"dpi": (300, 300)}, (29.7, 42)),
             ((600, 1500), {"dpi": (300, 300)}, (5.1, 12.7)), ((2880, 1800), {"dpi": (144, 144)}, (29.7, 18.6)), ((1728, 1100), {"dpi": (204, 98)}, (21.5, 28.5)), ((20, 20), {}, (.5, .5)), ((2048, 1536), {"dpi": (50800, 50800)}, (29.7, 22.3))]
    for tam, k, certo in casos:
        for n in ("a.png", "a.jpg"): d = criar(tmp_path, gravar(tmp_path / n, Image.new("RGB", tam, CORES[0]), **k)); assert cm(d[0]) == certo, (tam, k, n); assert cantos(d[0], .01) == [d[0].get_pixmap(alpha=False).pixel(0, 0)] * 4 or tam == (20, 20); d.close()
    e = Image.Exif(); e[0x112] = 6; e[0x11A] = e[0x11B] = 300.; e[0x128] = 2; assert cm(criar(tmp_path, gravar(tmp_path / "camera.jpg", Image.new("RGB", (4000, 3000)), exif=e))[0]) == (22.3, 29.7)  # a câmera escreve 300 dpi, mas não é o tamanho de um papel

@pytest.mark.parametrize("papel,tam", [("a4", (21, 29.7)), ("carta", (21.6, 27.9)), ("oficio", (21.6, 35.6))])
def test_papel_e_margem(app, tmp_path, papel, tam):
    deitada, em_pe = gravar(tmp_path / "d.png", Image.new("RGB", (400, 300), CORES[0])), gravar(tmp_path / "p.png", Image.new("RGB", (300, 400), CORES[0]))
    for margem in (0, 1, 2):
        d = criar(tmp_path, deitada, em_pe, papel=papel, margem=margem); assert cm(d[0]) == tam[::-1] and cm(d[1]) == tam
        for p in d:
            r = p.get_image_rects(p.get_images()[0][0])[0]; w, h = p.rect.width, p.rect.height; bordas = [r.x0, r.y0, w - r.x1, h - r.y1]
            assert min(bordas) == pytest.approx(margem * ip.CM, abs=.1) and abs(r.x0 - (w - r.x1)) < .1 and abs(r.y0 - (h - r.y1)) < .1 and max(r.width, r.height) / min(r.width, r.height) == pytest.approx(4 / 3, .002)
        d.close()
    d = criar(tmp_path, gravar(tmp_path / "recibo.png", Image.new("RGB", (600, 1200)), dpi=(300, 300)), papel=papel, margem=1); r = d[0].get_image_rects(d[0].get_images()[0][0])[0]; assert r.width == pytest.approx(144, .01)  # 5 cm no papel continuam 5 cm

def test_ida_e_volta(j, tmp_path):
    for dpi in (96, 300):
        cs = impressao.exportar_imagens(j.aba, [0, 1, 2], tmp_path, "png", dpi); d = criar(tmp_path, *cs)
        for p, orig in zip(d, j.aba.estado.pags): assert p.rect.width / p.rect.height == pytest.approx(orig.tam[0] / orig.tam[1], .002) and (dpi == 96 or p.rect.width == pytest.approx(orig.tam[0], abs=.5))
        d.close()

# ---------------------------------------------------------------- janela
@pytest.fixture
def casa(app, tmp_path):
    tema.aplicar(False); w = jan.Janela(Sessao(tmp_path / "dados")); w.setAttribute(Qt.WA_DontShowOnScreen); w.resize(1000, 760); w.aplicar_tema(); w.restaurar_sessao(); w.show(); esperar(30); yield w
    if w.isVisible(): w.close()

@pytest.fixture
def avisos(monkeypatch):
    foi = []; monkeypatch.setattr(QMessageBox, "warning", lambda *a: foi.append(a[2])); return foi

def pronta(d): assert ate(lambda: not d.leitura.isRunning() and not d.leitura.fila and not d.barra.isVisibleTo(d), 20); return d

def abrir(pai, *cs):
    d = ip.DialogoImagens([str(c) for c in cs], pai.sessao.abas_dir, pai); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); QApplication.setActiveWindow(d); d.lista.setFocus(); return pronta(d)

nomes = lambda d: [f.nome for f in d.lista.fotos()]
def marcar(d, *ls): d.lista.clearSelection(); d.lista.setCurrentRow(ls[0]); [d.lista.item(k).setSelected(True) for k in ls]

def cores(tmp, n=4): return [gravar(tmp / f"foto{k + 1}.png", Image.new("RGB", (400, 300), (40 * k, 0, 0))) for k in range(n)]

def aceitar(d): d.b_ir.click(); assert ate(lambda: d.result() == QDialog.Accepted, 20); return pymupdf.open(d.pasta / "base.pdf")

def test_so_libera_depois_que_a_ultima_entrou_na_lista(casa, tmp_path):
    """A leitura acaba um instante antes de a última imagem chegar à janela. Criar nesse instante a deixaria de fora."""
    d = ip.DialogoImagens([str(c) for c in cores(tmp_path)], casa.sessao.abas_dir, casa); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); assert d.leitura.wait(20000) and not d.leitura.fila
    d.lista.por(ip.ler_foto(tmp_path / "foto1.png", 0, 1)); d._situar(); assert not d.b_ir.isEnabled() and d.barra.isVisibleTo(d); pronta(d); assert d.b_ir.isEnabled() and len(nomes(d)) == 5; d.reject()

def test_ordem_giro_e_retirada(casa, tmp_path):
    d = abrir(casa, *reversed(cores(tmp_path))); assert nomes(d) == ["foto1.png", "foto2.png", "foto3.png", "foto4.png"]
    marcar(d, 0); QTest.keyClick(d.lista, Qt.Key_Right, Qt.AltModifier); assert nomes(d)[:2] == ["foto2.png", "foto1.png"] and d.lista.linhas() == [1]
    marcar(d, 3); QTest.keyClick(d.lista, Qt.Key_Left, Qt.AltModifier); QTest.keyClick(d.lista, Qt.Key_R, Qt.ControlModifier); assert nomes(d) == ["foto2.png", "foto1.png", "foto4.png", "foto3.png"]
    marcar(d, 1); QTest.keyClick(d.lista, Qt.Key_Delete); assert nomes(d) == ["foto2.png", "foto4.png", "foto3.png"] and d.lista.item(1).data(Qt.AccessibleTextRole) == "Página 2: foto4.png"
    p = aceitar(d); assert [cantos(x)[0][0] for x in p] == [40, 120, 80] and [x.rect.width > x.rect.height for x in p] == [True, False, True]

def test_ordem_dos_numeros(tmp_path): assert [Path(c).name for c in ip.em_ordem(["x/Foto 10.jpg", "x/foto 2.jpg", "x/foto 1.jpg", "x/a²3.png", "x/7.png", "x/capa.png"])] == ["7.png", "a²3.png", "capa.png", "foto 1.jpg", "foto 2.jpg", "Foto 10.jpg"]; assert [Path(c).stem for c in ip.em_ordem(["zebra.png", "IMG 10.30 (2).jpeg", "éter.png", "IMG 10.30 (1).jpeg", "Fim.png", "IMG 10.30.jpeg"])] == ["éter", "Fim", "IMG 10.30", "IMG 10.30 (1)", "IMG 10.30 (2)", "zebra"]

def soltar(alvo, mime, x=5, y=5, tecla=Qt.NoModifier):
    """Entrega à janela, como o Windows faz, e não direto a `alvo`: ela só passa adiante a quem aceita."""
    w, r = alvo.window(), (Qt.MoveAction | Qt.CopyAction, mime, Qt.LeftButton, tecla); p = getattr(alvo, "viewport", lambda: alvo)().mapTo(w, QPoint(int(x), int(y)))
    sim = False
    for e in (QDragEnterEvent(p, *r), QDragMoveEvent(p, *r), QDropEvent(QPointF(p), *r)): e.setAccepted(sim); QApplication.sendEvent(w.windowHandle(), e); sim = e.isAccepted(); assert sim or alvo is w and type(e) is QDropEvent, type(e).__name__  # o Qt repassa o sim anterior; a janela principal não responde ao fim
    return e.dropAction()

def urls(*cs): m = QMimeData(); m.setUrls([QUrl.fromLocalFile(str(c)) for c in cs]); return m

def test_arrastar_muda_a_ordem_e_soltar_arquivo_acrescenta(casa, tmp_path):
    cs = cores(tmp_path, 5); d = abrir(casa, *cs[:4]); m = QMimeData(); m.setData(ip.MIME, b"1"); r = lambda k: d.lista.visualItemRect(d.lista.item(k))
    marcar(d, 0); soltar(d.lista, m, r(2).center().x() + 5, r(2).center().y()); assert nomes(d) == ["foto2.png", "foto3.png", "foto1.png", "foto4.png"]
    marcar(d, 1, 3); soltar(d.lista, m, r(0).left() + 2, r(0).center().y()); assert nomes(d) == ["foto3.png", "foto4.png", "foto2.png", "foto1.png"] and d.lista.linhas() == [0, 1]
    marcar(d, 0); soltar(d.lista, m, 5, d.lista.viewport().height() - 2); assert nomes(d)[-1] == "foto3.png"; soltar(d.lista, m, r(3).left() + 2, r(3).center().y()); assert nomes(d)[-1] == "foto3.png"
    assert soltar(d.lista, urls(cs[4]), tecla=Qt.ShiftModifier) == Qt.CopyAction  # com Shift: se fosse "mover", o Windows apagaria a foto
    pronta(d); assert nomes(d)[-1] == "foto5.png" and len(nomes(d)) == 5; d.reject()

def test_imagem_quebrada_nao_impede_as_outras(casa, tmp_path, avisos):
    cs = cores(tmp_path, 3); cs[1].write_bytes(b"isto nao e imagem"); s = tmp_path / "desenho.svg"; s.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>"); d = abrir(casa, *cs, s, tmp_path / "sumiu.png")
    assert nomes(d) == ["foto1.png", "foto3.png"] and all(n in d.aviso.text() for n in ("foto2.png", "desenho.svg", "sumiu.png")) and d.b_ir.isEnabled()
    cs[0].unlink(); p = aceitar(d); assert len(p) == 1 and len(avisos) == 1 and "foto1.png" in avisos[0] and "foto3" not in avisos[0]  # apagada enquanto a janela estava aberta

def test_nenhuma_serve(casa, tmp_path, avisos):
    cs = cores(tmp_path, 1); d = abrir(casa, *cs); cs[0].unlink(); d.b_ir.click(); assert ate(lambda: avisos) and "foto1.png" in avisos[0] and d.isVisible() and not d.pasta and not list(casa.sessao.abas_dir.iterdir()); d.lista.setCurrentRow(0); d.lista.retirar(); assert not d.b_ir.isEnabled() and "Adicionar" in d.lista.vazia; d.reject()

def test_cancelar_a_criacao_volta_para_as_imagens(casa, tmp_path, monkeypatch):
    lento = ip._por_foto; monkeypatch.setattr(ip, "_por_foto", lambda *a: (ip.QThread.msleep(60), lento(*a))); d = abrir(casa, *cores(tmp_path, 6)); d.b_ir.click(); esperar(90); assert d.criacao and not d.lista.isEnabled() and d.b_nao.isEnabled() and d.barra.isVisibleTo(d)
    d.b_nao.click(); assert ate(lambda: not d.criacao) and d.isVisible() and len(nomes(d)) == 6 and d.b_ir.isEnabled() and not list(casa.sessao.abas_dir.iterdir()); assert len(aceitar(d)) == 6

def test_fechar_enquanto_le(casa, tmp_path):
    d = ip.DialogoImagens([str(c) for c in cores(tmp_path, 4)], casa.sessao.abas_dir, casa); d.reject(); esperar(80); assert not d.leitura.isRunning() and not d.leitura.fila and not list(casa.sessao.abas_dir.iterdir())

def test_margem_so_aparece_com_papel(casa, tmp_path):
    d = abrir(casa, *cores(tmp_path, 1)); assert not d.margem.isVisibleTo(d) and d.escolha()[0] == "imagem"
    for k in (1, 2, 3): d.papel.setCurrentIndex(k); assert d.margem.isVisibleTo(d)
    d.margem.setCurrentIndex(2); p = aceitar(d); assert cm(p[0]) == (35.6, 21.6) and p[0].get_image_rects(p[0].get_images()[0][0])[0].y0 >= 2 * ip.CM - .1

def test_botoes_com_nome_e_teclado(casa, tmp_path):
    d = abrir(casa, *cores(tmp_path, 2)); bs = d.findChildren(QToolButton); assert len(bs) == 4 and all(b.accessibleName() and "(" not in b.accessibleName() and b.toolTip() and b.focusPolicy() & Qt.TabFocus for b in bs) and not any(b.isEnabled() for b in bs)
    assert d.lista.accessibleName() and d.papel.accessibleName() == "Tamanho da página" and d.b_ir.isDefault(); marcar(d, 0); assert [b.isEnabled() for b in d.acoes] == [False, True, True, True]; marcar(d, 1); assert [b.isEnabled() for b in d.acoes] == [True, False, True, True]
    d.papel.setFocus(); QTest.keyClick(d.papel, Qt.Key_Delete); assert len(nomes(d)) == 2; d.reject()

def test_teclado_repetido_nao_troca_de_botao(casa, tmp_path):
    d = abrir(casa, *cores(tmp_path, 5)); antes, depois, girar, tira = d.acoes; marcar(d, 3); antes.setFocus(); [QTest.keyClick(antes, Qt.Key_Space) for _ in range(2)]; assert nomes(d)[1] == "foto4.png" and antes.hasFocus()
    QTest.keyClick(antes, Qt.Key_Space); assert nomes(d)[0] == "foto4.png" and d.lista.hasFocus()  # chegou ao começo: o foco não vai para o botão que desfaz
    tira.setFocus(); [QTest.keyClick(tira, Qt.Key_Space) for _ in range(2)]; assert nomes(d) == ["foto2.png", "foto3.png", "foto5.png"] and tira.hasFocus(); [QTest.keyClick(tira, Qt.Key_Space) for _ in range(3)]; assert not nomes(d) and d.lista.hasFocus(); d.reject()

def test_enter_faz_o_que_o_botao_em_foco_diz(casa, tmp_path, monkeypatch):
    d = abrir(casa, *cores(tmp_path, 2)); foi = []; monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a: (foi.append(1) or [], "")); marcar(d, 0); g = d.acoes[2]; g.setFocus(); QTest.keyClick(g, Qt.Key_Return); assert d.lista.fotos()[0].giro == 90 and not d.criacao
    d.b_mais.setFocus(); QTest.keyClick(d.b_mais, Qt.Key_Return); assert foi and not d.criacao; d.b_nao.setFocus(); QTest.keyClick(d.b_nao, Qt.Key_Return); assert not d.criacao and not d.isVisible()
    d = abrir(casa, *cores(tmp_path, 2)); assert d.lista.hasFocus() and d.b_ir.isDefault(); QTest.keyClick(d.lista, Qt.Key_Return); assert ate(lambda: d.result() == QDialog.Accepted, 20)

def test_aviso_continua_ao_adicionar_durante_a_leitura(casa, tmp_path, monkeypatch):
    lento = ip.ler_foto; monkeypatch.setattr(ip, "ler_foto", lambda *a: (ip.QThread.msleep(80), lento(*a))[1]); cs = cores(tmp_path, 5); cs[0].write_bytes(b"x"); d = ip.DialogoImagens([str(c) for c in cs[:4]], casa.sessao.abas_dir, casa)
    assert ate(lambda: d.fora) and d.leitura.isRunning(); d.adicionar([str(cs[4])]); pronta(d); assert "foto1.png" in d.aviso.text() and len(nomes(d)) == 4; d.adicionar([str(cs[1])]); assert not d.aviso.text(); pronta(d); d.reject()

def test_heic_diz_quais_tipos_servem(casa, tmp_path):
    c = tmp_path / "IMG_1.HEIC"; c.write_bytes(b"\0\0\0\x18ftypheic\0\0\0\0mif1heic" + bytes(200)); assert ip.e_imagem(c); d = abrir(casa, c); assert "PNG, JPG" in d.aviso.text(); d.reject()

def test_nome_longo_nao_alarga_as_janelas(casa, tmp_path, pdf):
    casa.resize(683, 700); c = tmp_path / ("n" * 110 + ".png"); c.write_bytes(b"x"); d = abrir(casa, c); assert d.width() <= 683 and "…" in d.aviso.text() and d.aviso.text().split(" não")[0].endswith(".png"); d.reject()
    a = casa._ler_pdf(shutil.copy(pdf, tmp_path / ("n" * 110 + ".pdf")) and tmp_path / ("n" * 110 + ".pdf")); e = impressao.DialogoExportar(a, None, casa); e.setAttribute(Qt.WA_DontShowOnScreen); e.show(); assert e.width() < 560; e.reject(); a.fechar(True)

@pytest.mark.parametrize("i", ("pt", *OUTROS))
def test_textos_cabem_em_meia_tela(i, tmp_path):
    c = gravar(tmp_path / "um nome de foto bem comprido.png"); r = em(i, JANELA.replace("PASTA", repr(str(tmp_path))) + f"""
from editor.imagens_pdf import DialogoImagens
from editor.impressao import DialogoExportar
j.fechar_guia(0); esperar(50); print(j.width(), end=" ")
def cortados(d): return [x.text() for x in (*d.findChildren(QLabel), *d.findChildren(QAbstractButton)) if x.text() and x.isVisibleTo(d) and not (isinstance(x, QLabel) and x.wordWrap()) and x.width() < x.sizeHint().width()]
print([x for x in cortados(j.inicio)], end=" ")
d = DialogoImagens([{str(c)!r}], j.sessao.abas_dir, j); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); d.papel.setCurrentIndex(1); esperar(300); print(d.width() <= 683, cortados(d), all(c.width() >= c.sizeHint().width() for c in (d.papel, d.margem)))
d.reject(); j.close()
""", tmp_path); assert r == "683 [] True [] True"

# ---------------------------------------------------------------- caminhos até a janela
@pytest.fixture
def aceita(monkeypatch):
    """A janela abre, cria o PDF e fecha sozinha. Guarda as imagens que recebeu."""
    veio = []
    def exec_(d): d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); pronta(d); veio.append(nomes(d)); d.b_ir.click(); ate(lambda: not d.isVisible(), 20); return d.result()
    monkeypatch.setattr(ip.DialogoImagens, "exec", exec_); return veio

def escolher(monkeypatch, *cs): monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a: ([str(c) for c in cs], "")); monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(cs[0]) if cs else "", ""))

def acao(m, t): return next(a for a in m.actions() if a.text() == t)

def test_botao_converter_e_resultado_por_salvar(casa, tmp_path, monkeypatch, aceita):
    m = casa.b_converter.menu(); assert casa.b_converter.isVisibleTo(casa) and [a.text() for a in m.actions()] == ["Digitalizar…", "Imagens para PDF…", "Juntar em um PDF…", "PDF para imagens…", "Extrair imagens…", *(["Salvar em PDF/A ou PDF/X…"] if TEM_FORMATOS else [])]
    escolher(monkeypatch); acao(m, "Imagens para PDF…").trigger(); assert not casa.guias and not aceita  # desistiu na escolha dos arquivos
    escolher(monkeypatch, *cores(tmp_path, 2)); acao(m, "Imagens para PDF…").trigger(); assert len(casa.guias) == 1 and len(casa.vista.itens) == 2 and casa.guia.sujo and casa.abas.tabText(0) == "● Imagens.pdf" and not casa.guia.caminho
    foi = []; monkeypatch.setattr(QMessageBox, "exec", lambda m: (foi.append(m.text()), next(b for b in m.buttons() if b.text() == "Cancelar").click())); casa.fechar_guia(0); assert len(foi) == 1 and "Imagens.pdf" in foi[0] and len(casa.guias) == 1
    casa.close(); w = jan.Janela(Sessao(casa.sessao.dados)); w.setAttribute(Qt.WA_DontShowOnScreen); w.restaurar_sessao(); w.show(); assert w.guia.sujo and len(w.vista.itens) == 2  # volta na próxima abertura, ainda por salvar
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "junto.pdf"), "")); assert w.salvar() and not w.guia.sujo and len(pymupdf.open(tmp_path / "junto.pdf")) == 2; w.close()

def test_uma_imagem_da_nome_a_aba(casa, tmp_path, aceita): casa.imagens_para_pdf([str(gravar(tmp_path / "Recibo & nota.png"))]); assert casa.aba.nome == "Recibo & nota.pdf" and casa.guia.sujo

def test_menu_do_cachorro(casa, pdf):
    t = lambda: [a.text() for a in m.actions()]; m = QMenu(); casa._menu_casa(m); assert t()[:6] == ["Abrir PDF…", "Criar PDF em branco", "Digitalizar…", "Imagens para PDF…", "Juntar em um PDF…", "PDF para imagens…"]
    casa.abrir_arquivo(str(pdf)); casa._menu_casa(m); assert t().count("PDF para imagens…") == t().count("Imagens para PDF…") == t().count("Juntar em um PDF…") == 1 and t().index("PDF para imagens…") > t().index("Neste PDF"); assert not any("Exportar" in x.text() for x in casa.findChildren(QAction)) and "PDF para imagens…" in [a.text() for a in casa.b_salvar.menu().actions()]

def test_soltar_imagens_na_tela_inicial(casa, tmp_path, aceita, pdf):
    t = tmp_path / "nota.docx"; t.write_bytes(b"PK"); soltar(casa, urls(t, tmp_path)); esperar(50); assert not aceita and not casa.guias
    soltar(casa, urls(*cores(tmp_path, 2), t)); assert ate(lambda: casa.guias) and aceita == [["foto1.png", "foto2.png"]]

def test_soltar_pdf_e_imagem_juntos(casa, tmp_path, aceita, pdf): soltar(casa, urls(pdf, *cores(tmp_path, 1))); assert ate(lambda: len(casa.guias) == 2) and {g.nome for g in casa.guias} == {"original.pdf", "foto1.pdf"}

def test_soltar_pdf_com_senha_e_imagem_pergunta_uma_coisa_por_vez(casa, tmp_path, pdf, monkeypatch):
    c = tmp_path / "s.pdf"; pymupdf.open(pdf).save(c, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="abc", owner_pw="abc"); foi = []; monkeypatch.setattr(casa, "_pedir_senha", lambda *a: (foi.append("senha"), esperar(80), foi.append("fim"), None)[-1]); monkeypatch.setattr(casa, "imagens_para_pdf", lambda cs: foi.append("imagens"))
    soltar(casa, urls(*cores(tmp_path, 1), c)); assert ate(lambda: len(foi) == 3) and foi == ["senha", "fim", "imagens"]

def test_soltar_imagem_com_pdf_aberto_continua_como_antes(j, tmp_path, aceita, monkeypatch):
    foi = []; monkeypatch.setattr(j, "_imagem_de_arquivo", foi.append); c = cores(tmp_path, 1)[0]; soltar(j, urls(c)); esperar(50); assert [Path(x) for x in foi] == [c] and not aceita and len(j.guias) == 1

# ---------------------------------------------------------------- PDF para imagens
def exportando(monkeypatch, pasta, fazer=lambda d: None):
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(pasta)); visto = []
    def exec_(d): visto.append((d.windowTitle(), [d.quais.itemText(k) for k in range(d.quais.count())], d.quais.currentText())); fazer(d); d._exportar(); return d.result()
    monkeypatch.setattr(impressao.DialogoExportar, "exec", exec_); return visto

def test_pdf_para_imagens_sem_pdf_aberto(casa, tmp_path, pdf, monkeypatch):
    saida = tmp_path / "saida"; saida.mkdir(); visto = exportando(monkeypatch, saida, lambda d: d.dpi.setCurrentIndex(0)); escolher(monkeypatch, pdf); recado = []; monkeypatch.setattr(QMessageBox, "exec", lambda m: recado.append(m.text()))
    acao(casa.b_converter.menu(), "PDF para imagens…").trigger(); assert visto == [("PDF para imagens", ["Todas", "Intervalo"], "Todas")] and len(list(saida.glob("*.png"))) == 3 and "3 imagens" in recado[0]
    assert not casa.guias and not casa.cfg["recentes"] and not list(casa.sessao.abas_dir.iterdir())
    escolher(monkeypatch); casa.exportar(); assert len(visto) == 1

def test_pdf_para_imagens_por_intervalo_e_com_senha(casa, tmp_path, pdf, monkeypatch):
    c = tmp_path / "s.pdf"; pymupdf.open(pdf).save(c, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="abc", owner_pw="abc"); saida = tmp_path / "saida"; saida.mkdir(); monkeypatch.setattr(QMessageBox, "exec", lambda m: 0)
    exportando(monkeypatch, saida, lambda d: (d.dpi.setCurrentIndex(0), d.quais.setCurrentIndex(1), d.intervalo.setText("2-3"))); escolher(monkeypatch, c); senhas = iter(["errada", "abc"]); monkeypatch.setattr(casa, "_pedir_senha", lambda *a: next(senhas)); casa.exportar()
    assert sorted(x.name for x in saida.iterdir()) == ["s - página 2.png", "s - página 3.png"]; monkeypatch.setattr(casa, "_pedir_senha", lambda *a: None); casa.exportar(); assert len(list(saida.iterdir())) == 2 and not list(casa.sessao.abas_dir.iterdir())

def test_pdf_para_imagens_com_pdf_aberto(j, tmp_path, monkeypatch):
    saida = tmp_path / "saida"; saida.mkdir(); j.vista.ir_para(1); visto = exportando(monkeypatch, saida, lambda d: d.formato.setCurrentIndex(1)); j.exportar(); assert visto == [("PDF para imagens", ["Página atual", "Todas", "Intervalo"], "Página atual")] and [x.name for x in saida.iterdir()] == ["original - página 2.jpg"] and "1 imagem" in j.recado.text()
