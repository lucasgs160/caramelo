"""Exercita, dentro do programa gerado, o que depende de bibliotecas e arquivos que ele leva junto."""
import json
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def provar(pasta) -> int:
    pasta, saida = Path(pasta), {}
    from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QPainter
    from PySide6.QtNetwork import QSslSocket
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv[:1])

    windows = sys.platform == "win32"

    def item(nome, so_windows=False):
        def faz(fn):
            if so_windows and not windows:
                return
            try:
                saida[nome] = fn() or "ok"
            except Exception:
                saida[nome] = traceback.format_exc()[-900:]
            (pasta / "resultado.json").write_text(json.dumps(saida, ensure_ascii=False), encoding="utf-8")
        return faz

    def ate(cond, seg=30):
        t = time.time()
        while not cond():
            assert time.time() - t < seg, "demorou demais"
            app.processEvents()
            time.sleep(.01)
    from editor import VERSAO, atualizar, dialogos, imagem, imagens_pdf, impressao, local, ocr, pecas, recorte, tema
    from editor.baixar import DialogoModelo
    from editor.janela import Janela
    from editor.sessao import Aba, Sessao
    from editor.tardio import np, pymupdf
    arq = pasta / "artigo.pdf"
    d = pymupdf.open()
    for i in range(3):
        d.new_page(width=600, height=800).insert_text((60, 100), f"A memória e o sono, página {i + 1}", fontsize=24)
    d.save(arq)
    tema.aplicar(False)
    j = Janela(Sessao(pasta / "dados-prova"))
    j.aplicar_tema()

    @item("abrir, grifar, buscar e salvar")
    def _():
        j.show()
        j.abrir_arquivo(str(arq))
        ate(lambda: j.vista and j.vista.isVisible() and j.aba.acervo.letras(j.aba.estado.pags[0]))

        def desenhada():
            im = j.vista.viewport().grab().toImage()
            return any(im.pixelColor(x, y).lightness() < 60 for x in range(0, im.width(), 2) for y in range(0, im.height(), 2))
        fim = time.time() + 10  # com o computador ocupado, passa de 1 s
        while not desenhada():
            assert time.time() < fim, "a página não foi desenhada"
            app.processEvents()
            time.sleep(.05)
        pa = j.guia.painel
        pa.campo.setText("memoria")
        pa.procurar()
        ate(lambda: pa.resultados.count() == 3)
        n = j.aba.acervo.letras(j.aba.estado.pags[0])
        assert len(n) > 10
        j.aba.salvar(pasta / "salvo.pdf")
        assert pymupdf.open(pasta / "salvo.pdf").page_count == 3

    @item("ícones, letra e marca")
    def _():
        assert QImageReader.supportedImageFormats() and all(bytes(x) in [bytes(f) for f in QImageReader.supportedImageFormats()] for x in (b"jpeg", b"webp", b"tiff", b"gif", b"svg", b"ico"))
        assert tema.MARCA.exists() and any(tema.MARCA.iterdir()) and not j.b_salvar.icon().pixmap(20, 20).isNull()

    @item("OCR")
    def _():
        im = QImage(1200, 300, QImage.Format_Grayscale8)
        im.fill(QColor("white"))
        p = QPainter(im)
        p.setFont(QFont("Arial", 60))
        p.drawText(60, 180, "Resumo do capitulo")
        p.end()
        c = np.frombuffer(im.constBits(), np.uint8).reshape(300, im.bytesPerLine())[:, :1200]
        with ThreadPoolExecutor(1) as ex:  # como no app, fora da linha da interface
            t = str(ex.submit(ocr._ler, c.copy()).result(30))
        assert "Resumo" in t, t

    @item("compactar em outro processo")
    def _():
        dl = dialogos.DialogoCompactar(j.aba, j)
        dl.show()
        dl._ir()
        ate(lambda: dl.b_ir.isEnabled(), 40)
        assert "Não foi possível" not in dl.recado.text(), dl.recado.text()
        assert pymupdf.open(dl.saida).page_count == 3
        dl.reject()

    @item("reparar em outro processo")
    def _():
        from editor.copias import DialogoReparar
        b = (pasta / "salvo.pdf").read_bytes()
        (pasta / "estragado.pdf").write_bytes(b[:b.rfind(b"startxref")])
        dl = DialogoReparar(pasta / "estragado.pdf", None, None)
        dl.show()
        ate(lambda: dl.b_ir.isEnabled(), 40)
        assert pymupdf.open(dl.saida).page_count == 3
        dl.reject()

    @item("imprimir")
    def _():
        dl = impressao.DialogoImpressao(j.aba, 0, j)
        dl.show()
        dl.layout_.setCurrentIndex(7)
        dl._atualizar()
        assert not dl.impressora.count() or len(dl.folhas) > 3 and not dl.previa.grab().isNull()
        dl.reject()

    @item("imagens para PDF")
    def _():
        im, arqs = QImage(120, 80, QImage.Format_RGB32), [pasta / f"foto.{x}" for x in ("jpg", "png", "webp", "tif", "bmp", "gif.png")]
        im.fill(QColor("#3366cc"))
        for a in arqs:
            assert im.save(str(a)), a
        fora = imagens_pdf.criar_pdf([imagens_pdf.ler_foto(str(a)) for a in arqs], pasta / "fotos.pdf")
        assert not fora, fora
        with pymupdf.open(pasta / "fotos.pdf") as feito:
            assert len(feito) == len(arqs) and all(x.get_pixmap().pixel(9, 9)[2] > 180 for x in feito)
        dl = imagens_pdf.DialogoImagens([str(a) for a in arqs], pasta / "abas-fotos", j)
        dl.show()
        app.processEvents()
        dl.reject()

    @item("conexão segura para baixar")
    def _():
        assert QSslSocket.supportsSsl() and ("schannel" if windows else "openssl") in QSslSocket.availableBackends(), QSslSocket.availableBackends()
        DialogoModelo([recorte.OLHO]).reject()
        if os.environ.get("CARAMELO_PROVA_REDE"):  # de verdade, com os certificados do sistema
            from PySide6.QtCore import QUrl
            from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
            rede = QNetworkAccessManager()
            r = rede.head(QNetworkRequest(QUrl(recorte.endereco(recorte.OLHO))))
            ate(r.isFinished)
            assert r.error() == QNetworkReply.NoError, r.errorString()
            return "ok (com a internet)"

    @item("recorte por modelo")
    def _():
        if recorte.ler_modelo(recorte.FUNDO) is None:
            return "ok (sem os modelos aqui: o Caramelo oferece baixar)"
        rgb = np.random.default_rng(1).integers(0, 255, (300, 300, 3), np.uint8)
        assert recorte.sem_fundo(rgb, False)[0].shape == (300, 300)
        recorte.Elementos(rgb).em([(150, 150, True)])

    @item("extrair imagens")
    def _():
        from editor.extrair import DialogoExtrair
        from editor.sessao import Aba
        a = Aba.nova(pasta / "abas-extrair", pasta / "fotos.pdf", None)
        dl = DialogoExtrair(a, j)
        dl.show()
        fim = time.time() + 10
        while dl._relogio.isActive() and time.time() < fim:
            app.processEvents()
        (pasta / "extraidas").mkdir()
        dl._marcar(True)
        feitos, falhas = dl.gravar(pasta / "extraidas")
        dl.reject()
        a.fechar(True)
        assert len(feitos) == 6 and not falhas, (feitos, falhas)

    @item("PDF/A e PDF/X")
    def _():
        from editor import extras, formatos
        if extras.faltam(extras.FORMATOS):
            return "ok (sem o Ghostscript aqui: o Caramelo oferece baixar)"
        dl = formatos.DialogoFormato(j.aba, j)
        dl.show()
        for k in ("a2", "x1"):
            dl.formatos[k].setChecked(True)
            dl._ir()
            fim = time.time() + 30
            while not dl.b_ir.isEnabled() and time.time() < fim:
                app.processEvents()
            assert dl.feito, dl.recado.text()
        dl.reject()

    # ---------------------------------------------------------------- ataques
    vermelha = QImage(3000, 20, QImage.Format_RGB32)
    vermelha.fill(QColor("#ff3366"))
    fora = pasta / "fora.png"
    vermelha.save(str(fora))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="50" height="50">'
           f'<image width="50" height="50" xlink:href="{fora.as_posix()}"/></svg>').encode()

    def adulterado(nome, mudar):
        """Objetos que o app lê de um PDF com uma imagem do Caramelo, depois de adulterado."""
        a = Aba.nova(pasta / "abas-ataque", None)
        n = a.guardar_imagem(fora.read_bytes(), "png")
        a.somar_objs(a.estado.pags[0].uid, [{"id": "abc", "t": "imagem", "rot": 0, "opac": 1, "img": n, "orig": n, "x": 50, "y": 50, "w": 100, "h": 100}])
        a.salvar(pasta / f"{nome}-bom.pdf")
        a.fechar(True)
        d = pymupdf.open(pasta / f"{nome}-bom.pdf")
        x = next(x for x, *_ in d[0].annot_xrefs() if d.xref_get_key(x, "EditorPDF")[0] == "string")
        mudar(d, x, int(d.xref_get_key(x, "EditorPDFImg")[1].split()[0]))
        d.save(pasta / f"{nome}.pdf")
        d.close()
        a = Aba.nova(pasta / "abas-ataque", pasta / f"{nome}.pdf")
        r = [o for l in a.estado.objs.values() for o in l]
        a.fechar(True)
        return r

    @item("ataque: programa falso do Windows", so_windows=True)
    def _():
        from types import SimpleNamespace as N
        chamado, antes = [], impressao.QProcess
        impressao.QProcess = N(startDetached=lambda *a: chamado.append(a[0]))  # só anota: não abre a janela da impressora
        try:
            impressao.DialogoImpressao._propriedades(N(impressora=N(currentText=lambda: "X")))
        finally:
            impressao.QProcess = antes
        p = Path(chamado[0])
        assert p.is_absolute() and p.is_file() and p.parent.name.lower() == "system32", p

    @item("ataque: PDF aponta para um arquivo de fora")
    def _():
        def mudar(d, x, _):
            o = json.loads(d.xref_get_key(x, "EditorPDF")[1])
            d.xref_set_key(x, "EditorPDF", pymupdf.get_pdf_str(json.dumps({**o, "orig": str(fora), "img": str(fora)})))
        o, = adulterado("caminho", mudar)
        assert "orig" not in o and o["img"] != str(fora), o

    @item("ataque: SVG no lugar da imagem do PDF")
    def _():
        def mudar(d, _, i):
            d.update_object(i, "<</Type/XObject/Subtype/Image/Width 50/Height 50/ColorSpace/DeviceRGB/BitsPerComponent 8>>")
            d.update_stream(i, svg, new=True, compress=False)
            d.xref_set_key(i, "Filter", "/DCTDecode")
        assert not adulterado("svg", mudar)

    @item("ataque: imagem falsa incluída pela pessoa")
    def _():
        (pasta / "falsa.png").write_bytes(svg)
        try:
            imagem.ler_imagem(pasta / "falsa.png")
        except ValueError:
            return
        raise AssertionError("o SVG foi aceito")

    @item("ataque: dica de tela com imagem de fora")
    def _():
        from PySide6.QtWidgets import QLabel
        mau = f'<img src="{fora.as_posix()}">'
        assert QLabel(mau).sizeHint().width() >= 3000, "o teste não carregaria a imagem nem sem a proteção"
        assert QLabel(pecas.sem_formato(mau)).sizeHint().width() < 2500

    @item("ataque: modelo de recorte trocado")
    def _():
        antes, trocados = recorte.PASTAS, pasta / "modelos-trocados"
        recorte.soltar()
        try:
            recorte.PASTAS = (trocados,)
            trocados.mkdir()
            (trocados / recorte.MAO).write_bytes(bytes(recorte.ARQUIVOS[recorte.MAO][0]))
            recorte.exigir(recorte.MAO)
        except recorte.FaltaModelo:
            return
        finally:
            recorte.PASTAS = antes
        raise AssertionError("o modelo trocado foi aceito")

    @item("ataque: atualização falsa", so_windows=True)
    def _():
        # aviso assinado com uma chave descartável, que não é a do app
        aviso = '{"recado": "{\\"versao\\": \\"9.0.0\\", \\"tamanho\\": 1, \\"sha256\\": \\"2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881\\", \\"novidades\\": \\"ação\\"}", "assinatura": "U1NIU0lHAAAAAQAAAGgAAAATZWNkc2Etc2hhMi1uaXN0cDI1NgAAAAhuaXN0cDI1NgAAAEEEPH2eyiqsw/PcNcLfAQjLWcE4JNdKMyyaKAhA3XRMf6WqQHiPpRots0s1akbTeFE0rDhcsQIMHJCOA33sMTsexgAAAA9jYXJhbWVsby12ZXJzYW8AAAAAAAAABnNoYTUxMgAAAGQAAAATZWNkc2Etc2hhMi1uaXN0cDI1NgAAAEkAAAAgGFNBdxMyJl2jNBehxcX9NL0Jth6lfaOjto1JsZGm208AAAAhAP83+M4b53Ym20bPO4r8zPzrJjQvwUK7q0uXcnlllv5e"}'.encode()
        chave = "AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBDx9nsoqrMPz3DXC3wEIy1nBOCTXSjMsmigIQN10TH+lqkB4j6UaLbNLNWpG03hRNKw4XLECDByQjgN97DE7HsY="

        def aceita(b):
            try:
                return atualizar.ler_aviso(b).numero == "9.0.0"
            except ValueError:
                return False
        assert not aceita(aviso), "aceitou outra chave"
        antes, atualizar.CHAVES = atualizar.CHAVES, (chave,)
        try:
            assert aceita(aviso), "a conferência não funciona neste programa"
            assert not aceita(aviso.replace(b"9.0.0", b"9.0.1")), "aceitou um aviso alterado"
        finally:
            atualizar.CHAVES = antes

    @item("digitalizar: aparelhos e folha na foto")
    def _():
        """Não liga câmera nem scanner: carrega o que falaria com eles e pergunta os nomes ao Windows."""
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPolygonF
        from editor import aparelhos, folha
        if windows:
            from winrt.windows.devices.scanners import ImageScannerFormat, ImageScannerResolution
            from winrt.windows.media.capture import MediaCapture
            from winrt.windows.media.capture.frames import MediaFrameSourceKind
            from winrt.windows.storage import StorageFolder
            with ThreadPoolExecutor(1) as e:  # como no app: o Windows recusa essas perguntas na linha principal
                for c in ("IMAGE_SCANNER", "VIDEO_CAPTURE"):
                    e.submit(aparelhos._do_windows, c).result(30)
                e.submit(aparelhos.listar).result(30)
                e.submit(lambda: MediaCapture().close()).result(30)
            assert ImageScannerResolution(300.0, 300.0).dpi_x == 300 and ImageScannerFormat.PNG and MediaFrameSourceKind.COLOR is not None and StorageFolder
        foto = QImage(900, 1200, QImage.Format_RGB32)
        foto.fill(QColor(60, 50, 45))
        p = QPainter(foto)
        p.setBrush(QColor(235, 230, 215))
        p.drawPolygon(QPolygonF([QPointF(150, 160), QPointF(740, 190), QPointF(760, 1010), QPointF(120, 990)]))
        p.end()
        c = folha.achar(foto)
        assert c and abs(c[0][0] - 150 / 900) < .03 and abs(c[2][1] - 1010 / 1200) < .03, c
        pagina, _tam = folha.endireitar(foto, c)
        assert folha.tratar(pagina, "clarear").pixelColor(pagina.width() // 2, pagina.height() // 2).lightness() > 240

    @item("juntar PDF e imagem")
    def _():
        from editor.juntar import Montagem, ler
        foto = pasta / "juntar.png"
        QImage(40, 30, QImage.Format_RGB888).save(str(foto))
        m = Montagem(pasta / "juntar")
        for c in (arq, foto):
            m.por(ler(c))
        a = m.pronta()
        a.salvar(pasta / "juntado.pdf")
        a.fechar(True)
        with pymupdf.open(arq) as x, pymupdf.open(pasta / "juntado.pdf") as y:
            assert y.page_count == x.page_count + 1, y.page_count

    @item("comparar dois PDFs")
    def _():
        outro = pasta / "artigo-2.pdf"
        d = pymupdf.open(arq)
        d[1].insert_text((60, 200), "sonho", fontsize=24)
        d.save(outro)
        a = next(g for g in j.guias if g.vista)
        j.abrir_arquivo(str(outro))
        b = j.guia
        j._comparar_com(a, b)
        c = j._comparacao()
        ate(lambda: c.pronta and not c.trabalhando)
        assert any("sonho" in x.texto_a + x.texto_b for x in c.itens), c.itens
        c.mostrar("visual")
        ate(lambda: c.pronta and not c.trabalhando)
        assert any(x.tipo == "area" and x.pag_a == 1 for x in c.itens), c.itens
        j._comparar(b.par, False)
        j._separar(b.par)

    @item("versão no menu")
    def _():
        from PySide6.QtWidgets import QMenu
        m = QMenu()
        j._menu_casa(m)
        assert f"Sobre o Caramelo {VERSAO}…" in [a.text() for a in m.actions()]
        return f"ok ({VERSAO})"

    @item("idiomas")
    def _():
        from PySide6.QtCore import QLibraryInfo, QTranslator
        from editor import idioma
        for i in ("en", "es", "fr"):
            assert idioma.ler(i)["Salvar"] != "Salvar", i
        for i in ("pt_BR", "es", "fr"):
            assert QTranslator().load(f"qtbase_{i}", QLibraryInfo.path(QLibraryInfo.TranslationsPath)), f"qtbase_{i}"

    @item("programas de fora sem as bibliotecas do Caramelo")
    def _():
        assert windows or not os.environ.get("LD_LIBRARY_PATH"), os.environ["LD_LIBRARY_PATH"]

    @item("licenças")
    def _():
        nomes = {f.name for f in dialogos.DialogoSobre.licencas().iterdir()}
        falta = {"Caramelo - AGPL 3.txt", "Caramelo - nome e desenho.txt", "LGPL 3.txt", "GPL 3.txt", "Apache 2.0.txt", "Python - LICENSE.txt", "LEIA-ME.txt"} - nomes
        assert not falta, f"faltam {falta}"

    @item("dados na pasta da pessoa")
    def _():
        assert local.INSTALADO and local.RAIZ == Path(sys.executable).parent
        assert not str(local.PESSOAL).startswith(str(local.RAIZ))
    j.close()
    return 0
