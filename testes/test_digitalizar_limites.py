"""Digitalizar no limite: fotos de todo tipo, uso ao acaso, fechar no meio de tudo, muitas folhas, teclado, idiomas e telas pequenas."""
import os, random, subprocess, sys, time
from pathlib import Path
import numpy as np, pymupdf, pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QDialog, QLabel, QListWidget, QMessageBox
from editor import aparelhos as ap, digitalizar as dg, folha
from editor.sessao import Sessao
from fotos_falsas import foto, pagina, q
from test_digitalizar import A, PAG, Cam, Scanner, abrir, cam, cel, com, ligar, paradas, tirar  # noqa: F401
from test_tela import ate


def fazer(tmp_path, origem, cantos=None, modo="original"):
    """A página que sai de uma foto, sem a janela."""
    d = tmp_path / "t"; d.mkdir(exist_ok=True); p = dg.Preparo(d, None); f, _, c, achou = p.foto(origem, cantos, modo)(dg.DialogoDigitalizar._pagina_vazia("x")); return f, c, achou


def azul_embaixo(img):
    """O quadrado azul das páginas de teste fica embaixo, à direita: diz se a página está em pé."""
    c = lambda x, y: img.pixelColor(int(img.width() * x), int(img.height() * y)); k = c(.775, .89); return k.blue() > k.red() + 60  # noqa: E731


# ---------------------------------------------------------------- fotos de todo tipo
@pytest.mark.parametrize("giro", range(1, 9))
def test_giro_anotado_pelo_celular(app, tmp_path, giro):
    im, _ = foto("escura", 900, 1200, 1, .03, 4, cheio=.75, pag=PAG); T = Image.Transpose
    volta = {2: T.FLIP_LEFT_RIGHT, 3: T.ROTATE_180, 4: T.FLIP_TOP_BOTTOM, 5: T.TRANSPOSE, 6: T.ROTATE_90, 7: T.TRANSVERSE, 8: T.ROTATE_270}.get(giro); im = im.transpose(volta) if volta is not None else im
    e = Image.Exif(); e[0x112] = giro; im.save(tmp_path / "a.jpg", exif=e, quality=92); f, _, achou = fazer(tmp_path, tmp_path / "a.jpg"); assert achou and f.pontos[1] > f.pontos[0] and azul_embaixo(QImage(str(f.caminho)))


@pytest.mark.parametrize("modo,ext", [("L", "jpg"), ("L", "png"), ("P", "png"), ("1", "png"), ("RGBA", "png"), ("I;16", "png"), ("CMYK", "jpg"), ("RGB", "webp"), ("RGB", "jpeg"), ("RGB", "JPG")])
def test_formatos_de_imagem(app, tmp_path, modo, ext):
    im, _ = foto("escura", 700, 900, 1, .03, 4, cheio=.8, pag=PAG); im = Image.fromarray(np.asarray(im.convert("L"), np.uint16) * 257) if modo == "I;16" else im.convert(modo); im.save(tmp_path / f"a.{ext}")
    for m in folha.MODOS: f, _, _ = fazer(tmp_path, tmp_path / f"a.{ext}", modo=m); assert not QImage(str(f.caminho)).isNull() and f.pontos[0] > 300


def test_foto_inteira_mantem_a_proporcao(app, tmp_path):
    """Uma foto de 3 por 4, sem folha, não é uma Carta."""
    for w, h in ((1500, 2000), (2000, 1500), (900, 1600), (1000, 1000)):
        Image.new("RGB", (w, h), (90, 120, 90)).save(tmp_path / "x.jpg"); f, c, achou = fazer(tmp_path, tmp_path / "x.jpg"); assert not achou and f.dpi[0] == pytest.approx(f.dpi[1], rel=.002)


def test_foto_de_50_megapixels(app, tmp_path):
    im, c = foto("escura", 1530, 2040, 1, .03, 4, cheio=.8, pag=PAG); im.resize((6120, 8160)).save(tmp_path / "g.jpg", quality=85); i = time.time(); f, a, achou = fazer(tmp_path, tmp_path / "g.jpg", modo="clarear"); assert achou and max(f.pontos) <= folha.MAIOR and time.time() - i < 25 and f.caminho.stat().st_size < 6e6


@pytest.mark.parametrize("inteira", [False, True])
def test_localizacao_e_dados_da_foto_nao_vao_para_o_pdf(abrir, tmp_path, inteira):
    im, _ = foto("escura", 700, 900, 1, .03, 4, cheio=.8, pag=PAG); e = Image.Exif(); e[0x10F], e[0x110], e[0x10E] = "Marca#K7Q", "Modelo#K7Q", "Comentario#K7Q"; e.get_ifd(0x8825).update({1: "S", 2: (7.0, 13.0, 0.0), 3: "W", 4: (39.0, 18.0, 0.0)}); im.save(tmp_path / "a.jpg", exif=e, comment=b"Nota#K7Q")
    d = abrir(); d.adicionar([str(tmp_path / "a.jpg")]); assert ate(lambda: d.lista.count() == 1, 15) and paradas(d)
    if inteira: d.lista.fotos()[0].cantos = folha.INTEIRA; d.modo.activated.emit(2); assert paradas(d)
    assert b"#K7Q" not in d.lista.fotos()[0].caminho.read_bytes() and not Image.open(d.lista.fotos()[0].caminho).getexif().get_ifd(0x8825)
    d.b_criar.click(); assert ate(lambda: d.result() == QDialog.Accepted, 15); p = pymupdf.open(d.pasta / "base.pdf"); tudo = b"".join((p.xref_stream_raw(x) or b"") + p.xref_object(x).encode() for x in range(1, p.xref_length())); assert b"#K7Q" not in tudo and b"Exif" not in tudo


def test_letra_a_lapis_nao_some(app):
    """Traço cinza-claro sobre papel com sombra: precisa continuar visível no papel branco."""
    a = np.full((1200, 850, 3), 225, np.float32); a[300:900:30, 100:750] = 178; a *= np.linspace(1, .6, 850)[None, :, None]; i = q(Image.fromarray(a.astype(np.uint8)))
    for m in ("clarear", "cinza"):
        t = folha.tratar(i, m)
        for x in (150, 420, 700): assert t.pixelColor(x, 315).lightness() > 240 and t.pixelColor(x, 600).lightness() < 225, (m, x, t.pixelColor(x, 600).lightness())


def test_foto_impressa_na_pagina_nao_vira_papel(app):
    a = np.full((1200, 850, 3), 220, np.uint8); a[300:900, 150:700] = (45, 60, 40); t = folha.tratar(q(Image.fromarray(a)), "clarear"); assert t.pixelColor(425, 600).lightness() < 90 and t.pixelColor(60, 60).lightness() > 240


@pytest.mark.parametrize("w,h,pontos", [(595, 842, (595.276, 841.89)), (612, 792, (612, 792)), (612, 1008, (612, 1008))])
@pytest.mark.parametrize("s,inclina", [(0, .02), (1, .05), (3, .05)])
def test_papel_certo_em_perspectiva(app, w, h, pontos, s, inclina):
    im, c = foto("escura", 1200, 1700, s, inclina, 6, cheio=.75, pag=PAG.resize((w * 3 // 2, h * 3 // 2))); assert folha.endireitar(q(im), folha.achar(q(im)))[1] == pytest.approx(pontos, abs=.1)


def test_cantos_ao_acaso_nunca_quebram(app):
    im = q(foto("escura", 300, 400, 1, .03, 4, cheio=.8, pag=PAG)[0]); r = random.Random(7); feitos = 0
    while feitos < 150:
        c = tuple((r.random(), r.random()) for _ in range(4))
        if folha.valida(c): feitos += 1; i, t = folha.endireitar(im, c); assert not i.isNull() and max(i.width(), i.height()) <= folha.MAIOR and 5 < min(t) and max(t) < 1009
    for s in range(12): c = folha.achar(q(Image.fromarray(np.random.default_rng(s).integers(0, 255, (r.randint(40, 300), r.randint(40, 300), 3), np.uint8)))); assert c is None or folha.valida(c)


# ---------------------------------------------------------------- celular
def test_rajada_de_fotos_entra_na_ordem(abrir, cel):
    d = abrir(A("celular", str(cel), "A55")); assert ate(lambda: "Esperando" in d.t_celular.text()); im = foto("escura", 500, 660, 1, .03, 4, cheio=.8, pag=PAG)[0]; t0 = time.time()
    for k in (3, 1, 4, 0, 2, 5): im.save(cel / f"f{k}.jpg"); os.utime(cel / f"f{k}.jpg", (t0 + k, t0 + k))
    assert ate(lambda: d.lista.count() == 6, 40) and [f.nome for f in d.lista.fotos()] == [f"f{k}.jpg" for k in range(6)]


def test_foto_presa_pelo_celular_e_tentada_de_novo(app, tmp_path, monkeypatch):
    tirar(tmp_path, "a.jpg", w=500, h=660); n, real = [], dg.shutil.copyfile
    def copia(a, b):
        n.append(1)
        if len(n) < 3: raise PermissionError(13, "em uso")
        return real(a, b)
    monkeypatch.setattr(dg.shutil, "copyfile", copia); f, _, _ = fazer(tmp_path, tmp_path / "a.jpg"); assert len(n) == 3 and f.pontos[0] > 100
    monkeypatch.setattr(dg.shutil, "copyfile", lambda a, b: (_ for _ in ()).throw(PermissionError(13, "em uso"))); pytest.raises(PermissionError, fazer, tmp_path, tmp_path / "a.jpg")


def test_celular_mudo_nao_esconde_o_scanner(app, monkeypatch):
    monkeypatch.setattr(ap, "_do_windows", lambda c: [type("D", (), {"id": "s", "name": "Epson"})] if c == "IMAGE_SCANNER" else []); monkeypatch.setattr(ap, "_celulares", lambda a: time.sleep(3)); real = ap.celulares; monkeypatch.setattr(ap, "celulares", lambda: real(.2)); i = time.time(); assert ap.listar() == [A("scanner", "s", "Epson")] and time.time() - i < 1.5


# ---------------------------------------------------------------- scanner
@pytest.mark.so_windows
def test_scanner_travado_nao_prende_a_janela(abrir, monkeypatch):
    d = com(Scanner(), abrir, monkeypatch); monkeypatch.setattr(ap, "_abrir", lambda id: time.sleep(4)); d.b_digitalizar.click(); assert ate(lambda: d.passada.isRunning()); d.reject(); assert d.isVisible() and "Parando" in d.t_scanner.text(); i = time.time(); d.reject(); assert not d.isVisible() and time.time() - i < 3; assert ate(lambda: not ap._soltas, 8)


@pytest.mark.so_windows
def test_scanner_so_automatico(abrir, monkeypatch):
    s = Scanner(); s.auto_configuration, s.is_scan_source_supported = s.flatbed_configuration, lambda o: int(o) == 3; monkeypatch.setattr(ap, "_abrir", lambda id: s); d = abrir(A("scanner", "s", "X")); assert ate(lambda: d.b_digitalizar.text() == "Digitalizar" and d.b_digitalizar.isEnabled()) and d.origem.isHidden() and d.dpi.isHidden() and d.cor.isHidden(); d.b_digitalizar.click(); assert ate(lambda: d.lista.count() == 1, 15) and s.pedidos == [3]


@pytest.mark.so_windows
def test_formato_que_o_windows_nao_garante(abrir, monkeypatch): d = com(Scanner(formatos=()), abrir, monkeypatch); d.b_digitalizar.click(); assert ate(lambda: d.lista.count() == 1, 15)  # vale o padrão do aparelho


@pytest.mark.so_windows
def test_o_windows_abre_a_pasta_de_trabalho_com_acentos(tmp_path):
    """A pasta do scanner é entregue ao Windows de verdade: o nome da conta pode ter qualquer letra."""
    from winrt.windows.storage import StorageFolder
    p = tmp_path / "João Ñandú 'ç' & 日本 🐶" / "scanner-1"; p.mkdir(parents=True); erro = []
    import threading
    def ir():
        try: erro.append(StorageFolder.get_folder_from_path_async(str(p)).get().path == str(p))
        except Exception as e: erro.append(e)
    t = threading.Thread(target=ir); t.start(); t.join(20); assert erro == [True]


@pytest.mark.so_windows
def test_60_folhas_sem_travar_a_janela(abrir, monkeypatch):
    d = com(Scanner(folhas=60), abrir, monkeypatch); d.dpi.setCurrentIndex(0); maior, ultimo = 0, time.perf_counter(); d.b_digitalizar.click(); fim = time.time() + 70
    while time.time() < fim and not (d.lista.count() == 60 and not d.preparo.fila): QApplication.processEvents(); t = time.perf_counter(); maior, ultimo = max(maior, t - ultimo), t; time.sleep(.002)
    assert d.lista.count() == 60 and maior < 1.0, maior; d.b_criar.click(); assert ate(lambda: d.result() == QDialog.Accepted, 30); assert pymupdf.open(d.pasta / "base.pdf").page_count == 60


@pytest.mark.so_windows
def test_scanner_e_fotos_no_mesmo_pdf(abrir, monkeypatch, tmp_path):
    d = com(Scanner(folhas=2), abrir, monkeypatch); d.b_digitalizar.click(); assert ate(lambda: d.lista.count() == 2, 15); tirar(tmp_path, "a.jpg", w=500, h=660); d.adicionar([str(tmp_path / "a.jpg")]); assert ate(lambda: d.lista.count() == 3, 15) and paradas(d); d.lista.setCurrentRow(2); d._girar(); d.b_criar.click(); assert ate(lambda: d.result() == QDialog.Accepted, 15)
    p = pymupdf.open(d.pasta / "base.pdf"); assert [(round(x.rect.width), round(x.rect.height)) for x in p] == [(595, 842), (595, 842), (842, 595)]


# ---------------------------------------------------------------- fechar no meio
@pytest.mark.parametrize("quando", ["procurando", "preparando", "camera", "exame", "criando"])
def test_fechar_no_meio(abrir, monkeypatch, tmp_path, cam, quando):  # noqa: F811
    monkeypatch.setattr(QMessageBox, "exec", lambda m: 0); monkeypatch.setattr(dg.DialogoDigitalizar, "_pode_descartar", lambda s: True)
    if quando == "procurando": monkeypatch.setattr(ap, "listar", lambda: time.sleep(1) or []); d = dg.DialogoDigitalizar(tmp_path / "abas"); d.show()
    elif quando == "exame": monkeypatch.setattr(ap, "_abrir", lambda id: time.sleep(1)); d = abrir(A("scanner", "s", "X"))
    else: d = abrir(A("camera", "c", "X"))
    if quando in ("preparando", "criando"):
        for k in range(3): tirar(tmp_path, f"{k}.jpg", s=k); d.adicionar([str(tmp_path / f"{k}.jpg")])
    if quando == "camera": ligar(d)
    if quando == "criando": assert ate(lambda: d.lista.count() == 3, 30) and paradas(d); d.b_criar.click(); d.reject(); ate(lambda: not d.criacao, 10)
    i = time.time()
    if d.isVisible(): d.reject()
    assert not d.isVisible() and time.time() - i < 3.5 and cam.vivas == 0 and ate(lambda: not ap._soltas, 6); d.deleteLater(); QApplication.processEvents(); time.sleep(.3); QApplication.processEvents()
    if quando != "criando": assert not [p for p in (tmp_path / "abas").glob("*")] if (tmp_path / "abas").exists() else True


def test_abrir_e_fechar_muitas_vezes(abrir, cam):
    import threading
    for _ in range(12): d = abrir(A("camera", "c", "X")); ligar(d); assert ate(lambda: cam.vivas == 1); d.reject(); assert cam.vivas == 0  # noqa: B023
    assert not ap._soltas and threading.active_count() < 12


def test_sair_do_programa_com_aparelho_mudo(tmp_path):
    """Uma tarefa que ainda espera o aparelho não pode derrubar o programa na saída."""
    c = "import sys,time; sys.path.insert(0,'.')\nfrom PySide6.QtWidgets import QApplication; app=QApplication([])\nfrom editor import aparelhos as ap\nclass L(ap.Busca):\n    def run(self): time.sleep(9)\nt=L(None); t.start(); ap.encerrar(t,espera=100); print('fim',ap.presas(),flush=True); import os\nif ap.presas(): os._exit(0)\nsys.exit(0)"
    r = subprocess.run([sys.executable, "-X", "faulthandler", "-c", c], capture_output=True, text=True, timeout=30, env={**os.environ, "EDITOR_PDF_DADOS": str(tmp_path)}); assert r.stdout.strip() == "fim True" and r.returncode == 0, (r.returncode, r.stderr[-600:])


def test_sobra_de_uma_queda_e_apagada(app, tmp_path): p = tmp_path / "dados" / "abas" / "digitalizar-abc"; p.mkdir(parents=True); (p / "foto.jpg").write_bytes(b"1"); Sessao(tmp_path / "dados").abas_salvas(); assert not p.exists()


# ---------------------------------------------------------------- uso ao acaso
@pytest.mark.parametrize("semente", range(4))
def test_uso_ao_acaso(abrir, tmp_path, monkeypatch, cam, semente):
    """Quarenta passos quaisquer. No fim, o PDF tem as páginas da lista, na ordem, no tamanho e com o giro dela."""
    r = random.Random(semente); cam.imagens = cam.imagens[2:]; monkeypatch.setattr(ap, "_abrir", lambda id: Scanner(folhas=2)); caps = []
    for k in range(3): tirar(tmp_path, f"{k}.jpg", s=k, w=420, h=560); caps.append(str(tmp_path / f"{k}.jpg"))
    (tmp_path / "r.jpg").write_bytes(b"x"); caps.append(str(tmp_path / "r.jpg")); d = abrir(A("scanner", "s", "S"), A("camera", "c", "C")); L = d.lista
    def esc():
        L.clearSelection()
        for k in r.sample(range(L.count()), min(L.count(), r.randint(1, 3))): L.item(k).setSelected(True)
    passos = [lambda: d.adicionar(r.sample(caps, 2)), lambda: d.b_fontes[r.choice(["galeria", "camera", "scanner"])].click(), lambda: d.webcams.itemAt(0).widget().isVisible() and ligar(d), lambda: d.b_desligar.isVisible() and d.b_desligar.click(), lambda: d.b_capturar.isEnabled() and d.b_capturar.click(),
              lambda: d.b_digitalizar.isVisible() and d.b_digitalizar.isEnabled() and d.b_digitalizar.click(), esc, lambda: d.acoes[r.randrange(4)].click(), lambda: d.modo.isEnabled() and d.modo.activated.emit(r.randrange(3)),
              lambda: d.b_cantos.isEnabled() and d.b_cantos.toggle(), lambda: d.quadro.cantos and (QTest.keyClick(d.quadro, r.choice([Qt.Key_Left, Qt.Key_Down, Qt.Key_Space, Qt.Key_Right])))]
    for _ in range(40): r.choice(passos)(); ate(lambda: False, r.choice([0, .01, .06])); assert d.isVisible() and (d.b_criar.isEnabled() is False or L.count())
    if d.passada: ate(lambda: not d.passada, 20)
    if not L.count(): d.adicionar(caps[:1])
    assert paradas(d) and ate(lambda: L.count() > 0 and not d.preparo.fila, 25); ate(lambda: False, .1); fs = L.fotos(); assert all(f.caminho.exists() for f in fs) and d.b_criar.isEnabled()
    quero = [tuple(round(n * 72 / k) for n, k in zip(f.pontos, f.dpi)) for f in fs]; quero = [t[::-1] if f.giro % 180 else t for t, f in zip(quero, fs)]; d.b_criar.click(); assert ate(lambda: d.result() == QDialog.Accepted, 30) and cam.vivas == 0
    p = pymupdf.open(d.pasta / "base.pdf"); feito = [(x.rect.width, x.rect.height) for x in p]; assert len(feito) == len(quero) and all(abs(a - b) <= 1.6 for x, y in zip(feito, quero) for a, b in zip(x, y)), (feito, quero)


# ---------------------------------------------------------------- teclado, leitor de tela, idiomas
def test_so_com_o_teclado(abrir, tmp_path):
    tirar(tmp_path, "a.jpg", w=500, h=660); d = abrir(); d.activateWindow(); d.adicionar([str(tmp_path / "a.jpg")] * 2); assert ate(lambda: d.lista.count() == 2, 20) and paradas(d); d.b_fontes["galeria"].setFocus(); vistos = set()
    for _ in range(30): vistos.add(QApplication.focusWidget()); QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
    podem = [w for t in (QAbstractButton, QComboBox, QListWidget) for w in d.findChildren(t) if w.isVisible() and w.isEnabled() and w.focusPolicy() & Qt.TabFocus]; assert not [w for w in podem if w not in vistos], [getattr(w, "text", w.objectName)() for w in podem if w not in vistos]
    d.lista.setFocus(); d.lista.setCurrentRow(1); QTest.keyClick(d.lista, Qt.Key_R, Qt.ControlModifier); assert d.lista.fotos()[1].giro == 90; f = d.lista.fotos()[1]; QTest.keyClick(d.lista, Qt.Key_Left, Qt.AltModifier); assert d.lista.fotos()[0] is f; QTest.keyClick(d.lista, Qt.Key_Delete); assert d.lista.count() == 1


def test_tudo_tem_nome_para_o_leitor_de_tela(abrir):
    d = abrir(A("scanner", "s", "X")); sem = [w for t in (QAbstractButton, QComboBox, QListWidget) for w in d.findChildren(t) if not w.objectName().startswith("qt_") and not (w.accessibleName() or getattr(w, "text", str)()) and w.parent() is not None and not isinstance(w.parent(), QComboBox)]; assert not sem and d.quadro.accessibleName() and all(b.accessibleDescription() for b in d.b_origens.values())


def test_nome_de_arquivo_com_marcas_nao_vira_formatacao(abrir, tmp_path):
    n = "&lt;b&gt;oi &amp; nota.jpg"; (tmp_path / n).write_bytes(b"x"); d = abrir(A("camera", "c", "<b>Cam</b> & cia")); d.adicionar([str(tmp_path / n)]); assert ate(lambda: n in d.aviso.text()) and d.aviso.textFormat() == Qt.PlainText and d.webcams.itemAt(0).widget().text() == "<b>Cam</b> && cia" and "<b>Cam" not in d.webcams.itemAt(0).widget().toolTip()


@pytest.mark.parametrize("escala", ["1", "1.5"])
@pytest.mark.parametrize("lingua", ["pt", "en", "es", "fr"])
def test_nenhum_texto_cortado(tmp_path, lingua, escala):
    r = subprocess.run([sys.executable, "-X", "utf8", __file__, str(tmp_path)], capture_output=True, text=True, encoding="utf-8", timeout=90, env={**os.environ, "CARAMELO_IDIOMA": lingua, "QT_SCALE_FACTOR": escala, "EDITOR_PDF_DADOS": str(tmp_path / "d"), "PYTHONPATH": os.pathsep.join([str(Path(__file__).parent), str(Path(__file__).parent.parent)])}); assert r.returncode == 0 and r.stdout.strip().endswith("CABE"), r.stdout[-1500:] + r.stderr[-800:]


def cortados(raiz):
    """Em um processo por idioma: abre cada parte da janela, grande e pequena, e procura texto maior que o lugar dele."""
    from PySide6.QtWidgets import QWidget
    from editor import tema
    app = QApplication([]); tema.aplicar(False); ruins = []; ap._recursos = lambda s: ap.Recursos(True, True, True, ("cor", "cinza", "pb"), (150, 300)); ap._abrir = lambda i: None; ap.listar = lambda: [A("scanner", "s", "EPSON L3250 Series"), A("celular", raiz, "A55"), A("camera", "v", "A55 (Virtual)"), A("camera", "c", "VGA WebCam"), A("camera", "d", "HD Pro Webcam C920 (046d:082d) com um nome muito comprido")]
    for larg, alt in ((1300, 900), (683, 560)):
        pai = QWidget(); pai.resize(larg, alt); d = dg.DialogoDigitalizar(Path(raiz) / "abas", pai); d.show(); assert ate(lambda: not d.procurando)
        for k in ("", "galeria", "camera", "webcams", "erro", "sem", "scanner"):
            if k == "sem": d._achou([]); d.entrar("camera")
            elif k == "scanner": d._achou(ap.listar()); d.entrar(k); assert ate(lambda: d.origem.count() == 2); d.origem.setCurrentIndex(1)
            elif k == "webcams": d.b_webcams.click()
            elif k and k != "erro": d.entrar(k)
            if k == "erro": d.t_camera.setText(max((ap.motivo(OSError(22, "", None, n - (1 << 32)), True) for n in (0x80070005, 0xC00D3704, 0xC00D3EA2)), key=len)); d._situar()
            ate(lambda: False, .05)
            if d.width() > max(larg, 660): ruins.append((larg, k, "largura", d.width()))
            for w in [*d.findChildren(QAbstractButton), *d.findChildren(QLabel), *d.findChildren(QComboBox)]:
                if not w.isVisible() or w.window() is not d or isinstance(w.parent(), QComboBox): continue
                falta = w.heightForWidth(w.width()) > w.height() + 1 if isinstance(w, QLabel) and w.wordWrap() else w.sizeHint().width() > w.width() + 1 if not isinstance(w, QComboBox) else any(w.fontMetrics().horizontalAdvance(w.itemText(n)) > w.width() - 26 for n in range(w.count()))
                if falta: ruins.append((larg, k, w.text() if hasattr(w, "text") else w.accessibleName(), w.size().toTuple(), w.sizeHint().toTuple()))
        d.reject()
    print(*ruins, sep="\n"); print("CORTADO" if ruins else "CABE")


if __name__ == "__main__": cortados(sys.argv[1])
