"""Digitalizar: scanner, celular e câmera simulados, a janela e o PDF que sai dela."""
import os, threading, time
from pathlib import Path
from types import SimpleNamespace as NS
import pymupdf, pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QMessageBox
from editor import aparelhos as ap, digitalizar as dg, folha, ocr
from fotos_falsas import foto, pagina, q
from test_tela import ate, esperar, j  # noqa: F401

PAG = pagina(0, 900, 1273)
A = ap.Aparelho


@pytest.fixture
def cel(tmp_path): d = tmp_path / "A55" / "storage" / "DCIM" / "Camera"; d.mkdir(parents=True); return d


@pytest.fixture
def abrir(app, tmp_path, monkeypatch):
    feitas = []
    def ir(*aparelhos, fonte=None):
        """Abre e vai para o botão do primeiro aparelho. Sem aparelho, fica na abertura."""
        monkeypatch.setattr(ap, "listar", lambda: list(aparelhos)); d = dg.DialogoDigitalizar(tmp_path / "abas"); feitas.append(d); d.show(); assert ate(lambda: not d.procurando)
        if fonte or aparelhos: d.entrar(fonte or ("scanner" if aparelhos[0].tipo == "scanner" else "camera"))
        return d
    yield ir
    for d in feitas:
        if not d._fim: d.done(0)
    assert not list((tmp_path / "abas").glob("digitalizar-*")) if (tmp_path / "abas").exists() else True  # nenhuma foto de documento sobra


def tirar(pasta, nome, s=1, mesa="escura", w=900, h=1200, **k): im, c = foto(mesa, w, h, s, .04, 6, cheio=.72, pag=PAG); im.save(Path(pasta) / nome, quality=90, **k); return c


def ligar(d, k=0): d.webcams.itemAt(k).widget().click()


def paradas(d): ok = ate(lambda: not d.preparo.fila and not d.preparo.isRunning(), 20); esperar(20); return ok  # o resultado chega à janela logo depois de a conta acabar


# ---------------------------------------------------------------- celular
def test_foto_nova_vira_pagina_e_as_antigas_nao(abrir, cel):
    tirar(cel, "antiga.jpg"); d = abrir(A("celular", str(cel), "A55")); assert ate(lambda: "Esperando" in d.t_celular.text()); time.sleep(.3); assert d.lista.count() == 0 and not d.b_criar.isEnabled()
    tirar(cel, "nova.jpg"); assert ate(lambda: d.lista.count() == 1, 15) and paradas(d); p = d.lista.fotos()[0]; assert p.nome == "nova.jpg" and p.achou and p.dpi[0] > 60 and d.b_criar.isEnabled()
    assert {f.name for f in cel.iterdir()} == {"antiga.jpg", "nova.jpg"}  # nada muda no celular


def test_foto_ainda_chegando_espera(app, cel):
    vistas, t = [], ap.Chegada(str(cel), None, cada=.15); t.chegou.connect(vistas.append); t.start(); assert ate(lambda: t.isRunning()); time.sleep(.4); c = cel / "x.jpg"
    for k in range(6): open(c, "ab").write(b"x" * 100); time.sleep(.1); app.processEvents()
    ate(lambda: vistas, 3); assert vistas == [str(c)]; time.sleep(.5); app.processEvents(); ap.encerrar(t); assert vistas == [str(c)]


def test_celular_que_some_e_volta(app, cel, monkeypatch):
    fora, estados, vistas = [False], [], []; real = ap.fotos_em
    def ler(p):
        if fora[0]: raise OSError("longe")
        return real(p)
    monkeypatch.setattr(ap, "fotos_em", ler); (cel / "a.jpg").write_bytes(b"1"); t = ap.Chegada(str(cel), None, cada=.05); t.alcance.connect(estados.append); t.chegou.connect(vistas.append); t.start(); assert ate(lambda: estados == [True])
    fora[0] = True; assert ate(lambda: estados == [True, False]); (cel / "b.jpg").write_bytes(b"2"); fora[0] = False; assert ate(lambda: vistas == [str(cel / "b.jpg")]) and estados == [True, False, True]; ap.encerrar(t)


def test_acha_o_celular_na_pasta_do_windows(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path)); assert ap.celulares() == []; f = tmp_path / "CrossDevice" / "Meu A55" / "storage" / "DCIM" / "Camera"; f.mkdir(parents=True); (tmp_path / "CrossDevice" / "Vazio").mkdir(); r = ap.celulares(); assert [(x.nome, x.responde) for x in r] == [("Meu A55", True), ("Vazio", False)] and r[0].id == str(f)


def test_heic_diz_o_que_fazer(abrir, cel):
    d = abrir(A("celular", str(cel), "A55")); assert ate(lambda: "Esperando" in d.t_celular.text()); (cel / "a.HEIC").write_bytes(b"\0" * 50); assert ate(lambda: "HEIC" in d.aviso.text(), 15) and "JPEG" in d.aviso.text() and d.lista.count() == 0


def test_foto_deitada_pelo_celular(abrir, cel):
    """O celular grava deitada e anota o giro."""
    im, _ = foto("escura", 900, 1200, 1, .03, 4, cheio=.75, pag=PAG); e = Image.Exif(); e[0x112] = 6; im.rotate(90, expand=True).save(cel / "g.jpg", exif=e, quality=92); d = abrir(); d.adicionar([str(cel / "g.jpg")]); assert ate(lambda: d.lista.count() == 1, 15); f = d.lista.fotos()[0]; assert f.achou and f.pontos[1] > f.pontos[0]


# ---------------------------------------------------------------- cantos, aparência e lista
def test_ajustar_cantos_refaz_a_pagina(abrir, tmp_path):
    tirar(tmp_path, "a.jpg"); d = abrir(); d.adicionar([str(tmp_path / "a.jpg")]); assert ate(lambda: d.lista.count() == 1, 15) and paradas(d); p = d.lista.fotos()[0]; antes = p.caminho
    d.b_cantos.setChecked(True); assert d.quadro.cantos and "Arraste" in d.nota_pagina.text(); a, b = d.quadro._pontos()[0].toPoint(), QPoint(20, 20)
    QTest.mousePress(d.quadro, Qt.LeftButton, pos=a); QTest.mouseMove(d.quadro, b); QTest.mouseRelease(d.quadro, Qt.LeftButton, pos=b); assert paradas(d) and p.caminho != antes and p.cantos[0][0] < .05 and not antes.exists() and p.caminho.exists()
    k = p.cantos; d.quadro.setFocus(); QTest.keyClick(d.quadro, Qt.Key_Space); QTest.keyClick(d.quadro, Qt.Key_Left); assert paradas(d) and p.cantos[1][0] < k[1][0] and p.cantos[0] == k[0]


def test_canto_nao_vira_a_folha_do_avesso(app):
    x = dg.Quadro(); x.resize(400, 500); x.mostrar(QImage(300, 400, QImage.Format_RGB32), folha.INTEIRA); assert not x._levar(0, 1.0, 1.0) and x.cantos == list(folha.INTEIRA) and x._levar(0, .2, .1)


def test_aparencia_e_giro(abrir, tmp_path):
    tirar(tmp_path, "a.jpg"); d = abrir(); d.adicionar([str(tmp_path / "a.jpg")]); assert ate(lambda: d.lista.count() == 1, 15) and paradas(d); p = d.lista.fotos()[0]; c = p.cantos
    d.modo.setCurrentIndex(1); d.modo.activated.emit(1); assert paradas(d) and p.modo == "cinza" and p.cantos == c and QImage(str(p.caminho)).isGrayscale(); d._girar(); assert p.giro == 90


def test_so_vale_o_ultimo_pedido(abrir, tmp_path):
    tirar(tmp_path, "a.jpg"); d = abrir(); d.adicionar([str(tmp_path / "a.jpg")]); assert ate(lambda: d.lista.count() == 1, 15) and paradas(d); p = d.lista.fotos()[0]
    for k in (1, 2, 1, 2): d.modo.activated.emit(k)
    assert paradas(d) and p.modo == "original" and not QImage(str(p.caminho)).isGrayscale() and len(list(d.trabalho.glob("*.jpg"))) == 2  # a cópia da foto e a página


def test_sem_contorno_a_foto_entra_inteira_e_avisa(abrir, tmp_path):
    Image.new("RGB", (600, 800), (90, 120, 90)).save(tmp_path / "x.png"); d = abrir(); d.adicionar([str(tmp_path / "x.png")]); assert ate(lambda: d.lista.count() == 1, 15) and "não foi achado" in d.nota_pagina.text() and d.lista.fotos()[0].cantos == folha.INTEIRA


def test_arquivo_ruim_nao_impede_os_outros(abrir, tmp_path):
    (tmp_path / "r.jpg").write_bytes(b"nada"); tirar(tmp_path, "b.jpg"); d = abrir(); d.adicionar([str(tmp_path / "r.jpg"), str(tmp_path / "some.jpg"), str(tmp_path / "b.jpg")]); assert ate(lambda: d.lista.count() == 1, 20) and paradas(d) and "r.jpg" in d.aviso.text() and "some.jpg" in d.aviso.text()


# ---------------------------------------------------------------- câmera
class Cam(ap.Camera):
    vivas, imagens = 0, []
    def run(self):
        Cam.vivas += 1
        for i in Cam.imagens:
            while not self.livre and not self.isInterruptionRequested(): time.sleep(.01)
            self.livre = False; self.quadro.emit(i)
        while not self.isInterruptionRequested(): time.sleep(.01)
        Cam.vivas -= 1


@pytest.fixture
def cam(monkeypatch, app): preta = QImage(1280, 720, QImage.Format_RGB32); preta.fill(0); Cam.vivas, Cam.imagens = 0, [preta, preta, q(foto("escura", 1280, 720, 1, .03, 4, cheio=.85, pag=PAG)[0])]; monkeypatch.setattr(ap, "Camera", Cam); return Cam


def test_camera_so_liga_quando_pedem(abrir, cam):
    d = abrir(A("camera", "c", "Webcam")); time.sleep(.2); assert cam.vivas == 0 and d.camera is None and not d.b_capturar.isVisible()
    ligar(d); assert ate(lambda: d.b_capturar.isEnabled()) and cam.vivas == 1 and "1280 × 720" in d.t_camera.text(); d.b_capturar.click(); assert ate(lambda: d.lista.count() == 1, 15) and d.lista.fotos()[0].achou and d.lista.fotos()[0].dpi[0] < 96
    d.b_fontes["galeria"].click(); assert cam.vivas == 0 and d.camera is None and d.fonte == "galeria"


def test_quadros_pretos_ainda_nao_sao_imagem(abrir, cam):
    cam.imagens = cam.imagens[:2]; d = abrir(A("camera", "c", "Celular")); ligar(d); assert ate(lambda: "Esperando a imagem" in d.t_camera.text()) and not d.b_capturar.isEnabled() and d.quadro.img is None


def test_fechar_desliga_a_camera(abrir, cam): d = abrir(A("camera", "c", "Webcam")); ligar(d); assert ate(lambda: cam.vivas == 1); d.reject(); assert cam.vivas == 0


@pytest.mark.so_windows
def test_camera_com_erro_volta_ao_botao(abrir, monkeypatch):
    class Ruim(ap.Camera):
        def _rodar(self): raise OSError(22, "x", None, 0x80070005 - (1 << 32))
    monkeypatch.setattr(ap, "Camera", Ruim); d = abrir(A("camera", "c", "Webcam")); ligar(d); assert ate(lambda: "Privacidade" in d.t_camera.text()) and d.camera is None and d.t_camera.isVisible() and d.webcams.itemAt(0).widget().isVisible()


# ---------------------------------------------------------------- scanner
class Conf:
    def __init__(self, duplex=False, formatos=(1,)):
        r = lambda x: NS(dpi_x=x, dpi_y=x)  # noqa: E731
        self.min_resolution, self.max_resolution, self.desired_resolution, self.can_scan_duplex, self.formatos, self.default_format = r(75), r(400), r(200), duplex, formatos, 0
    def is_color_mode_supported(self, m): return m != 2
    def is_format_supported(self, f): return int(f) in self.formatos


class Op:
    """Grava uma folha a cada 50 ms, como o Windows, em outra linha de execução."""
    def __init__(self, s, pasta):
        self.status, self.progress, self.s = 0, None, s; self.t = threading.Thread(target=self._ir, args=(Path(pasta.path),)); self.t.start()
    def _ir(self, pasta):
        for k in range(self.s.folhas):
            if self.status == 2: return
            time.sleep(.05); Image.new("RGB", (1240, 1754), (250, 250, 240 - k)).save(pasta / f"Scan_{k}.{self.s.ext}", **({"dpi": (150, 150)} if self.s.com_dpi else {}))
            if self.progress: self.progress(self, k + 1)
        self.status = 3 if self.s.erro else 1
    def cancel(self): self.status = 2
    def get_results(self):
        if self.s.erro: raise OSError(22, "papel", None, self.s.erro - (1 << 32))


class Scanner:
    def __init__(self, folhas=1, erro=0, alimentador=True, formatos=(1,), ext="png", com_dpi=True): self.folhas, self.erro, self.ext, self.com_dpi, self.tem = folhas, erro, ext, com_dpi, alimentador; self.flatbed_configuration, self.feeder_configuration, self.pedidos = Conf(formatos=formatos), Conf(True, formatos), []
    def is_scan_source_supported(self, o): return int(o) == 1 or int(o) == 2 and self.tem
    def scan_files_to_folder_async(self, fonte, pasta): self.pedidos.append(int(fonte)); return Op(self, pasta)


def com(s, abrir, monkeypatch): monkeypatch.setattr(ap, "_abrir", lambda id: s); d = abrir(A("scanner", "s", "L3250")); assert ate(lambda: d.dpi.count() > 0); return d


@pytest.mark.so_windows
def test_scanner_oferece_so_o_que_ele_aceita(abrir, monkeypatch):
    d = com(Scanner(), abrir, monkeypatch); assert [d.dpi.itemData(k) for k in range(d.dpi.count())] == [150, 200, 300] and d.dpi.currentData() == 300 and [d.cor.itemData(k) for k in range(d.cor.count())] == ["cor", "cinza"] and d.duplex.isHidden(); d.origem.setCurrentIndex(1); assert not d.duplex.isHidden()
    d2 = com(Scanner(alimentador=False), abrir, monkeypatch); assert d2.origem.count() == 1 and d2.duplex.isHidden()


@pytest.mark.so_windows
@pytest.mark.parametrize("formato,ext", [(1, "png"), (3, "tif"), (2, "bmp"), (0, "jpg")])
def test_digitaliza_do_vidro(abrir, monkeypatch, formato, ext):
    s = Scanner(formatos=(formato,), ext=ext, com_dpi=ext != "bmp"); d = com(s, abrir, monkeypatch); d.dpi.setCurrentIndex(0); d.b_digitalizar.click(); assert ate(lambda: d.lista.count() == 1, 15) and s.pedidos == [1]; f = d.lista.fotos()[0]
    assert f.dpi == pytest.approx((150, 150), abs=1) and f.pontos == (1240, 1754) and int(s.flatbed_configuration.format) == formato and s.flatbed_configuration.desired_resolution.dpi_x == 150 and not d.b_cantos.isEnabled() and not d.modo.isEnabled()


@pytest.mark.so_windows
def test_alimentador_frente_e_verso_varias_folhas(abrir, monkeypatch):
    s = Scanner(folhas=5); d = com(s, abrir, monkeypatch); d.origem.setCurrentIndex(1); d.duplex.setChecked(True); d.b_digitalizar.click(); assert ate(lambda: d.lista.count() == 5, 20) and s.pedidos == [2] and s.feeder_configuration.duplex is True and s.feeder_configuration.max_number_of_pages == 0


@pytest.mark.so_windows
def test_papel_atolado_guarda_as_folhas_prontas(abrir, monkeypatch):
    d = com(Scanner(folhas=2, erro=0x80210002), abrir, monkeypatch); d.b_digitalizar.click(); assert ate(lambda: d.lista.count() == 2, 15) and paradas(d) and d.t_scanner.text() == "O papel atolou no scanner. As folhas já digitalizadas estão na lista."


@pytest.mark.so_windows
def test_parar_o_scanner(abrir, monkeypatch):
    d = com(Scanner(folhas=200), abrir, monkeypatch); d.b_digitalizar.click(); assert ate(lambda: "folha" in d.t_scanner.text() or "digitalizada" in d.t_scanner.text()) and d.b_digitalizar.text() == "Parar" and not d.b_criar.isEnabled(); d.reject(); assert d.isVisible() and ate(lambda: d.passada is None) and "interrompida" in d.t_scanner.text() and 0 < len(list(d.trabalho.glob("scanner-*/*"))) < 200


@pytest.mark.so_windows
def test_scanner_desligado_oferece_tentar_de_novo(abrir, monkeypatch):
    vezes = []
    def abre(id):
        vezes.append(id)
        if len(vezes) == 1: raise OSError(22, "x", None, 0x80210005 - (1 << 32))
        return Scanner()
    monkeypatch.setattr(ap, "_abrir", abre); d = abrir(A("scanner", "s", "L3250")); assert ate(lambda: "desligado" in d.t_scanner.text()) and d.b_digitalizar.text() == "Tentar de novo" and d.b_digitalizar.isEnabled(); d.b_digitalizar.click(); assert ate(lambda: d.b_digitalizar.text() == "Digitalizar") and d.t_scanner.text() == ""


@pytest.mark.so_windows
def test_recusa_do_scanner_nao_fala_em_camera(app):
    e = OSError(22, "Acesso negado", None, 0x80070005 - (1 << 32)); assert "Câmera" not in ap.motivo(e) and "Acesso negado" in ap.motivo(e) and "Câmera" in ap.motivo(e, True)


def test_sem_espaco_diz_que_nao_gravou(app, tmp_path): assert dg._motivo(pytest.raises(ValueError, dg._gravar, QImage(5, 5, QImage.Format_RGB32), tmp_path / "nao-existe" / "a.jpg", (72, 72)).value).startswith("Não foi possível gravar")


# ---------------------------------------------------------------- o PDF
def test_cria_o_pdf_na_ordem_e_no_tamanho(abrir, tmp_path):
    for k in range(3): tirar(tmp_path, f"{k}.jpg", s=k)
    d = abrir(); d.adicionar([str(tmp_path / f"{k}.jpg") for k in range(3)]); assert ate(lambda: d.lista.count() == 3, 25) and paradas(d); d.lista.mover([2], 0); d.b_criar.click(); assert ate(lambda: d.result() == QDialog.Accepted, 15)
    p = pymupdf.open(d.pasta / "base.pdf"); assert p.page_count == 3 and all((round(x.rect.width), round(x.rect.height)) == (595, 842) for x in p) and d.nome.startswith("Digitalização 20") and d.nome.endswith(".pdf") and not d.trabalho.exists(); assert (d.pasta / "base.pdf").stat().st_size < 3e6


def test_cancelar_pergunta_antes_de_perder_paginas(abrir, tmp_path, monkeypatch):
    tirar(tmp_path, "a.jpg"); d = abrir(); d.adicionar([str(tmp_path / "a.jpg")]); assert ate(lambda: d.lista.count() == 1, 15) and paradas(d); vezes = []
    monkeypatch.setattr(QMessageBox, "exec", lambda m: vezes.append(m)); monkeypatch.setattr(QMessageBox, "clickedButton", lambda m: m.buttons()[len(vezes) > 1] if m.buttons()[0].text() != "Descartar" else m.buttons()[len(vezes) == 1]); d.reject(); assert d.isVisible() and len(vezes) == 1


def test_procurar_de_novo_mantem_o_aparelho(abrir, monkeypatch, cel):
    """Um scanner ligado depois de a janela abrir aparece, e a escolha de antes continua."""
    d = abrir(A("celular", str(cel), "A55")); monkeypatch.setattr(ap, "listar", lambda: [A("scanner", "s", "L3250"), A("celular", str(cel), "A55")]); d.b_procurar.click(); assert not d.b_procurar.isEnabled() and ate(lambda: len(d.scanners) == 1) and d.fonte == "camera" and d._celular().nome == "A55" and d.b_procurar.isEnabled() and ate(lambda: "Esperando" in d.t_celular.text())


@pytest.mark.so_windows
def test_um_botao_em_destaque_por_vez(abrir, monkeypatch):
    d = com(Scanner(), abrir, monkeypatch); assert d.b_digitalizar.objectName() == "principal"; d.b_digitalizar.click(); assert ate(lambda: d.lista.count() == 1, 15) and d.b_digitalizar.objectName() == "" and d.b_criar.objectName() == "principal"


# ---------------------------------------------------------------- os três botões
@pytest.mark.so_windows
def test_abertura_pergunta_de_onde_e_nao_liga_nada(abrir, cam, cel, monkeypatch):
    monkeypatch.setattr(ap, "_abrir", lambda id: pytest.fail("abriu o scanner")); d = abrir(); d2 = dg.DialogoDigitalizar(d.raiz); monkeypatch.setattr(ap, "listar", lambda: [A("celular", str(cel), "A55"), A("camera", "c", "W"), A("scanner", "s", "S")]); d2.show(); d2.procurar(); assert ate(lambda: not d2.procurando); time.sleep(.2)
    assert d2.telas.currentIndex() == 0 and list(d2.b_origens) == ["galeria", "camera", "scanner"] and all(b.isVisible() for b in d2.b_origens.values()) and len({b.size() .toTuple() for b in d2.b_origens.values()}) == 1 and not d2.b_criar.isVisible() and d2.b_nao.isVisible() and not d2.camera and not d2.chegada and cam.vivas == 0; d2.done(0)


@pytest.mark.parametrize("webcams", [0, 1, 2])
def test_sem_celular_vinculado(abrir, webcams):
    """Quem não vinculou o celular vê as webcams abertas e como vincular. Sem webcam, só a explicação e procurar de novo."""
    d = abrir(*[A("camera", f"c{k}", f"Web {k}") for k in range(webcams)], fonte="camera"); assert "Nenhum celular vinculado" in d.t_como.text() and "iPhone" in d.t_como.text() and d.t_como.isVisible() and not d.t_celular.isVisible() and not d.b_vivo.isVisible() and d.quadro.vazio == "Nenhuma página ainda."
    assert d.b_webcams.isVisible() == bool(webcams) and [d.webcams.itemAt(k).widget().isVisible() for k in range(d.webcams.count())] == [True] * webcams and d.b_de_novo.isVisible() == (not webcams); d.entrar("galeria"); assert d.fotos_dos_celulares.count() == 0 and d.b_imagens.isVisible() and not d.b_de_novo.isVisible()


@pytest.mark.so_windows
def test_sem_scanner_ensina_e_procura_de_novo(abrir, monkeypatch):
    d = abrir(fonte="scanner"); assert "Nenhum scanner" in d.t_sem.text() and d.t_sem.isVisible() and not d.b_digitalizar.isVisible(); monkeypatch.setattr(ap, "_abrir", lambda id: Scanner()); monkeypatch.setattr(ap, "listar", lambda: [A("scanner", "s", "L3250")]); d.b_de_novo.click(); assert ate(lambda: d.b_digitalizar.isVisible() and d.dpi.count() > 0) and not d.t_sem.isVisible() and d.t_qual_scanner.text() == "L3250"


def test_celular_vinculado_que_nao_responde(abrir, tmp_path):
    d = abrir(A("celular", str(tmp_path / "longe"), "A55", False), A("camera", "c", "Web")); assert ate(lambda: "não responde" in d.t_celular.text()) and d.t_celular.isVisible() and not d.t_como.isVisible() and d.quadro.vazio == "Nenhuma página ainda." and d.webcams.itemAt(0).widget().isVisible(); d.entrar("galeria"); assert d.fotos_dos_celulares.count() == 0


def test_celular_que_demora_a_responder_entra_na_galeria(abrir, tmp_path):
    p = tmp_path / "lento"; d = abrir(A("celular", str(p), "A55", False)); assert ate(lambda: "não responde" in d.t_celular.text()) and d.fotos_dos_celulares.count() == 0; p.mkdir(); assert ate(lambda: "Esperando" in d.t_celular.text()) and d.fotos_dos_celulares.count() == 1 and d._celular().nome == "A55"


def test_clicar_de_novo_no_mesmo_botao_nao_recomeca(abrir, cel, cam):
    d = abrir(A("celular", str(cel), "A55"), A("camera", "c", "Web")); assert ate(lambda: "Esperando" in d.t_celular.text()); c = d.chegada; ligar(d); assert ate(lambda: cam.vivas == 1); d.b_fontes["camera"].click(); assert d.chegada is c and d.camera and cam.vivas == 1 and d.b_fontes["camera"].isChecked()


def test_procura_que_acaba_com_a_escolha_de_fotos_aberta(abrir, cel, monkeypatch):
    d = abrir(A("celular", str(cel), "A55"), fonte="galeria"); monkeypatch.setattr(ap, "listar", lambda: time.sleep(.3) or []); d.b_procurar.click(); foi = []
    monkeypatch.setattr(dg.QFileDialog, "getOpenFileNames", lambda *a: (foi.append(ate(lambda: not d.procurando)), ate(lambda: False, .2), ([], ""))[2]); b = d.fotos_dos_celulares.itemAt(0).widget(); QTest.mouseClick(b, Qt.LeftButton); assert foi == [True] and d.fotos_dos_celulares.count() == 0 and not b.isVisible()


@pytest.mark.so_windows
def test_enter_e_espaco_nos_botoes_da_abertura(abrir):
    for t, f in ((Qt.Key_Return, "camera"), (Qt.Key_Space, "scanner")): d = abrir(); d.activateWindow(); d.b_origens[f].setFocus(); QTest.keyClick(d.b_origens[f], t); assert d.fonte == f and d.telas.currentIndex() == 1


def test_webcams_ficam_recolhidas_com_o_celular(abrir, cel):
    d = abrir(A("celular", str(cel), "A55"), A("camera", "c", "Web 1"), A("camera", "d", "Web & 2")); w = [d.webcams.itemAt(k).widget() for k in range(2)]; assert d.b_webcams.text() == "Câmeras do computador (2)" and not w[0].isVisible(); d.b_webcams.click(); assert w[0].isVisible() and w[1].text() == "Web && 2" and w[1].accessibleName() == "Ligar a câmera Web & 2"; d.b_webcams.click(); assert not w[0].isVisible()


def test_camera_ao_vivo_do_celular_nao_e_webcam(abrir, cel, cam):
    """A câmera que o Windows cria para o celular fica com ele. E a foto tirada enquanto isso entra do mesmo jeito."""
    d = abrir(A("celular", str(cel), "A55 de Ana"), A("camera", "v", "A55 de Ana (Câmera Virtual do Windows)"), A("camera", "c", "Web")); assert [c.nome for c in d.cameras] == ["Web"] and d.b_vivo.isVisible() and ate(lambda: "Esperando" in d.t_celular.text()); d.b_vivo.click(); assert ate(lambda: d.b_capturar.isEnabled()) and d.camera.id == "v" and not d.b_vivo.isVisible() and d.t_viva.text() == "Câmera do celular: A55 de Ana" and not d.b_procurar.isEnabled()
    tirar(cel, "n.jpg"); assert ate(lambda: d.lista.count() == 1, 15) and cam.vivas == 1; d.b_desligar.click(); assert cam.vivas == 0 and d.b_vivo.isVisible() and d.chegada


@pytest.mark.so_windows
def test_dois_celulares_e_dois_scanners(abrir, tmp_path, monkeypatch):
    ps = [tmp_path / n for n in "ab"]; [p.mkdir() for p in ps]; s = {"1": Scanner(), "2": Scanner(alimentador=False)}; monkeypatch.setattr(ap, "_abrir", s.get); d = abrir(*[A("celular", str(p), p.name) for p in ps], A("scanner", "1", "S1"), A("scanner", "2", "S2")); assert d.qual_celular.isVisible(); d.qual_celular.setCurrentIndex(1); assert ate(lambda: "Esperando" in d.t_celular.text()) and d.chegada.pasta == str(ps[1])
    d.entrar("scanner"); assert d.qual_scanner.isVisible() and ate(lambda: d.origem.count() == 2); d.qual_scanner.setCurrentIndex(1); assert ate(lambda: d.origem.count() == 1) and d._scanner().id == "2"; d.qual_scanner.setCurrentIndex(0); assert d.origem.count() == 2


@pytest.mark.so_windows
def test_ir_e_voltar_mantem_as_opcoes_do_scanner(abrir, monkeypatch):
    vezes = []; monkeypatch.setattr(ap, "_abrir", lambda id: (vezes.append(id), time.sleep(.3), Scanner())[2]); d = abrir(A("scanner", "s", "L3250"))
    for f in ("galeria", "scanner", "galeria", "scanner"): d.entrar(f)
    assert ate(lambda: d.dpi.count() > 0) and vezes == ["s"] and d.dpi.currentData() == 300; d.origem.setCurrentIndex(1); d.dpi.setCurrentIndex(0); d.cor.setCurrentIndex(1); d.entrar("camera"); d.entrar("scanner"); assert (d.origem.currentData(), d.dpi.currentData(), d.cor.currentData()) == ("alimentador", 150, "cinza") and vezes == ["s"]


def test_nome_parecido_nao_troca_a_camera_do_celular(): cs = [A("camera", "2", "A55 (2) (Câmera Virtual)"), A("camera", "1", "A55 (Câmera Virtual)")]; assert ap.ao_vivo(A("celular", "x", "A55"), cs).id == "1" and ap.ao_vivo(A("celular", "y", "A55 (2)"), cs).id == "2" and ap.ao_vivo(A("celular", "z", "A5"), cs) is None and ap.ao_vivo(None, cs) is None


def test_controles_da_pagina_so_com_paginas(abrir, tmp_path): tirar(tmp_path, "a.jpg", w=500, h=660); d = abrir(fonte="galeria"); assert not d.b_cantos.isVisible(); d.adicionar([str(tmp_path / "a.jpg")]); assert ate(lambda: d.lista.count() == 1, 15) and d.b_cantos.isVisible() and d.acoes[0].isVisible(); d.lista.retirar(); assert not d.b_cantos.isVisible()


@pytest.mark.so_windows
def test_escolher_antes_de_a_procura_acabar(app, tmp_path, monkeypatch, cel):
    monkeypatch.setattr(ap, "listar", lambda: time.sleep(.6) or [A("celular", str(cel), "A55")]); d = dg.DialogoDigitalizar(tmp_path / "abas"); d.show(); d.b_origens["camera"].click(); assert d.t_busca.isVisible() and not d.t_como.isVisible(); assert ate(lambda: "Esperando" in d.t_celular.text()) and not d.t_busca.isVisible(); d.done(0)


def test_arquivo_solto_na_janela_e_copiado(abrir, tmp_path):
    """Se a resposta ao Explorador fosse "mover", ele apagaria a foto."""
    tirar(tmp_path, "a.jpg", w=500, h=660); d = abrir(); m = QMimeData(); m.setUrls([QUrl.fromLocalFile(str(tmp_path / "a.jpg"))]); tudo = Qt.CopyAction | Qt.MoveAction
    for t in (QDragEnterEvent, QDragMoveEvent): e = t(QPoint(9, 9), tudo, m, Qt.LeftButton, Qt.NoModifier); e.setDropAction(Qt.MoveAction); QApplication.sendEvent(d, e); assert e.isAccepted() and e.dropAction() == Qt.CopyAction
    e = QDropEvent(QPointF(9, 9), tudo, m, Qt.LeftButton, Qt.NoModifier); e.setDropAction(Qt.MoveAction); QApplication.sendEvent(d, e); assert e.dropAction() == Qt.CopyAction and d.fonte == "galeria" and ate(lambda: d.lista.count() == 1, 15) and (tmp_path / "a.jpg").exists()


def test_galeria_abre_a_pasta_do_celular(abrir, cel, monkeypatch, tmp_path):
    tirar(cel, "a.jpg", w=500, h=660); foi = []; monkeypatch.setattr(dg.QFileDialog, "getOpenFileNames", lambda *a: (foi.append(a[2]), ([str(cel / "a.jpg")], ""))[1]); d = abrir(A("celular", str(cel), "A55"), fonte="galeria"); b = d.fotos_dos_celulares.itemAt(0).widget(); assert b.text() == "Fotos do celular: A55…"; b.click(); d.b_imagens.click(); assert foi == [str(cel), ""] and ate(lambda: d.lista.count() == 2, 15) and not d.chegada


def test_aparelho_que_nao_responde_nao_prende_a_janela(app):
    class Lenta(ap.Busca):
        def run(self): time.sleep(1.2)
    t = Lenta(None); t.start(); i = time.time(); ap.encerrar(t, espera=100); assert time.time() - i < .8 and t in ap._soltas and ate(lambda: t not in ap._soltas)


def test_do_menu_ate_o_texto_reconhecido(j, tmp_path, monkeypatch):
    """O caminho todo: menu, foto, PDF em aba nova por salvar e OCR."""
    monkeypatch.setattr(ap, "listar", lambda: []); im, _ = foto("escura", 2400, 3200, 1, .03, 4, cheio=.85, pag=pagina(0, 2480, 3508)); im.save(tmp_path / "a.jpg", quality=92); m = QMenu(); j._menu_casa(m); assert "Digitalizar…" in [a.text() for a in m.actions()]
    def usar(d): d.show(); d.adicionar([str(tmp_path / "a.jpg")]); assert ate(lambda: d.lista.count() == 1, 25) and paradas(d); d.b_criar.click(); assert ate(lambda: d.result() == QDialog.Accepted, 15); return d.result()
    monkeypatch.setattr(dg.DialogoDigitalizar, "exec", usar); j.digitalizar(); a = j.aba; assert a.nome.startswith("Digitalização") and not a.caminho
    if ocr.motivo_indisponivel(): pytest.skip("sem o OCR do Windows")
    assert ate(lambda: not j.guia.leitor.ativo, 40) and len(a.acervo.buscar(a.estado.pags[0], "contrato")) > 25  # são 34 linhas
