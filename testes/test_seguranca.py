"""Um PDF não é de confiança: ele não executa programas nem faz o app buscar arquivos fora da aba."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace as N

import pymupdf
import pytest
from PySide6.QtCore import QEvent
from PySide6.QtGui import QHelpEvent, QImage, Qt
from PySide6.QtWidgets import QLabel, QToolTip

from editor import impressao, janela_objetos, local, pecas, pintura
from editor.imagem import ler_imagem
from editor.sessao import Aba, Sessao
from editor.vista import Vista

VERMELHO = 0xff3366


def figura(p, w=333, h=222):
    i = QImage(w, h, QImage.Format_RGB32)
    i.fill(VERMELHO)
    assert i.save(str(p))
    return p


def svg(alvo):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="50" height="50">'
            f'<image width="50" height="50" xlink:href="{Path(alvo).as_posix()}"/></svg>').encode()


def com_imagem(tmp_path, mudar):
    """PDF com uma imagem posta pelo Caramelo e depois adulterado por `mudar(doc, xref da anotação, xref da imagem)`."""
    a = Aba.nova(tmp_path / "abas", None)
    n = a.guardar_imagem(figura(tmp_path / "f.png", 40, 40).read_bytes(), "png")
    a.somar_objs(a.estado.pags[0].uid, [{"id": "abc", "t": "imagem", "rot": 0, "opac": 1, "img": n, "orig": n, "x": 50, "y": 50, "w": 100, "h": 100}])
    a.salvar(tmp_path / "x.pdf")
    a.fechar(True)
    d = pymupdf.open(tmp_path / "x.pdf")
    x = next(x for x, *_ in d[0].annot_xrefs() if d.xref_get_key(x, "EditorPDF")[0] == "string")
    mudar(d, x, int(d.xref_get_key(x, "EditorPDFImg")[1].split()[0]))
    d.save(tmp_path / "mau.pdf")
    d.close()
    return Aba.nova(tmp_path / "abas", tmp_path / "mau.pdf")


def objetos(a):
    return [o for l in a.estado.objs.values() for o in l]


@pytest.mark.skipif(sys.platform != "win32", reason="só do Windows")
def test_programa_do_windows_pelo_caminho_completo(app, monkeypatch):
    chamado = []
    monkeypatch.setattr(impressao.QProcess, "startDetached", lambda *a: chamado.append(a[0]))
    impressao.DialogoImpressao._propriedades(N(impressora=N(currentText=lambda: "X")))
    p = Path(chamado[0])
    assert p.is_absolute() and p.is_file() and p.name == "rundll32.exe" and p.parent.name.lower() == "system32"


def test_sai_da_pasta_do_pdf(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    local.sair_da_pasta_do_pdf()
    assert Path.cwd() != tmp_path


@pytest.mark.parametrize("caminho", ["absoluto", r"\\servidor\pasta\x.png", "..\\..\\x.png"])
def test_pdf_nao_escolhe_o_arquivo_da_imagem_original(app, tmp_path, monkeypatch, caminho):
    fora = str(figura(tmp_path / "fora.png")) if caminho == "absoluto" else caminho

    def mudar(d, x, _):
        o = json.loads(d.xref_get_key(x, "EditorPDF")[1])
        d.xref_set_key(x, "EditorPDF", pymupdf.get_pdf_str(json.dumps({**o, "orig": fora, "img": fora})))
    a = com_imagem(tmp_path, mudar)
    o, = objetos(a)
    assert "orig" not in o and o["img"] != fora
    # uma aba guardada antes desta correção ainda pode trazer o caminho
    vistos = []
    monkeypatch.setattr(janela_objetos, "EditorImagem", lambda img, pai, orig=None, editando=False: vistos.append(orig) or N(exec=lambda: 0))
    janela_objetos.Objetos._editar_objeto(N(aba=a), a.estado.pags[0].uid, {**o, "orig": fora})
    assert vistos == [None]
    assert a.imagens.caminho(fora).parent in (a.pasta, a.pasta.parent)
    a.fechar(True)


def test_svg_no_lugar_da_imagem_do_pdf(app, tmp_path):
    fora = figura(tmp_path / "fora.png", 50, 50)

    def mudar(d, _, i):
        d.update_object(i, "<</Type/XObject/Subtype/Image/Width 50/Height 50/ColorSpace/DeviceRGB/BitsPerComponent 8>>")
        d.update_stream(i, svg(fora), new=True, compress=False)
        d.xref_set_key(i, "Filter", "/DCTDecode")
    a = com_imagem(tmp_path, mudar)
    assert not objetos(a)
    a.salvar(tmp_path / "salvo.pdf")
    a.fechar(True)


@pytest.mark.parametrize("nome", ["a.svg", "a.png", "a.jpg"])
def test_svg_nao_entra_como_imagem(app, tmp_path, nome):
    (tmp_path / nome).write_bytes(svg(figura(tmp_path / "fora.png")))
    with pytest.raises(ValueError):
        ler_imagem(tmp_path / nome)
    assert pintura.abrir_imagem(tmp_path / nome).isNull()


@pytest.mark.parametrize("fmt", ["png", "jpg", "bmp", "webp", "tiff"])
def test_formatos_anunciados_continuam_abrindo(app, tmp_path, fmt):
    f = figura(tmp_path / f"a.{fmt}")
    assert ler_imagem(f)[0].width() == 333
    trocada = f.rename(tmp_path / "trocada.png")  # a extensão errada não atrapalha
    assert ler_imagem(trocada)[0].width() == 333


@pytest.mark.parametrize("tipo", ["nota", "campo"])
def test_dica_mostra_o_texto_do_pdf_sem_formatar(app, tmp_path, tipo):
    mau = f'<img src="{figura(tmp_path / "fora.png", 3000, 20).as_posix()}">'
    d = pymupdf.open()
    p = d.new_page()
    if tipo == "nota":
        p.add_text_annot((100, 100), mau)
    else:
        w = pymupdf.Widget()
        w.field_type, w.field_name, w.field_label, w.rect = pymupdf.PDF_WIDGET_TYPE_TEXT, "n", mau, pymupdf.Rect(90, 90, 200, 120)
        p.add_widget(w)
    d.save(tmp_path / "d.pdf")
    a = Aba.nova(tmp_path / "abas", tmp_path / "d.pdf")
    v = Vista(a, Sessao(tmp_path / "dados").config)
    v.resize(900, 900)
    v.show()
    app.processEvents()
    r = a.acervo.anotacoes(a.estado.pags[0])[0]["ret"] if tipo == "nota" else a.acervo.campos("base")[0]["ret"]
    pos = v.na_tela(v.itens[0], r).center()
    v.viewportEvent(QHelpEvent(QEvent.ToolTip, pos, v.viewport().mapToGlobal(pos)))
    assert "&lt;img" in QToolTip.text() and "<img" not in QToolTip.text()
    assert QLabel(mau).sizeHint().width() >= 3000  # sem a proteção, a imagem de fora entraria na dica
    assert QLabel(QToolTip.text()).sizeHint().width() < 2500
    QToolTip.hideText()
    v.desenhista.parar()
    v.close()
    a.fechar(True)


def test_titulo_do_sumario_sem_formatar(app, tmp_path):
    from editor.paineis import Painel
    d = pymupdf.open()
    d.new_page()
    d.set_toc([[1, '<img src="//servidor/x.png">', 1]])
    d.save(tmp_path / "s.pdf")
    a = Aba.nova(tmp_path / "abas", tmp_path / "s.pdf")
    v = Vista(a, Sessao(tmp_path / "dados").config)
    pa = Painel(v)
    pa._itens = a.acervo.sumario()
    pa._encher_sumario()
    assert "<img" not in pa.arvore.topLevelItem(0).toolTip(0)
    v.desenhista.parar()
    a.fechar(True)


def test_avisos_da_janela_sao_texto_simples(app):
    assert pecas.Dica("x").textFormat() == Qt.PlainText
    assert pecas.sem_formato("Olá, 2 < 3 & fim") == "Olá, 2 < 3 & fim"


def test_marca_malformada_nao_impede_de_abrir(app, tmp_path):
    a = com_imagem(tmp_path, lambda d, x, _: d.xref_set_key(x, "EditorPDF", "(" + "[" * 200000 + ")"))
    assert not objetos(a)
    a.fechar(True)


@pytest.mark.parametrize("estrago", ["filtro", "jpx", "mascara", "tamanho"])
def test_imagem_danificada_nao_impede_de_abrir(app, tmp_path, estrago):
    def mudar(d, x, i):
        if estrago == "tamanho":
            d.xref_set_key(i, "Width", "60000")
            d.xref_set_key(i, "Height", "60000")
        elif estrago == "mascara":
            d.xref_set_key(i, "SMask", f"{d.pdf_catalog()} 0 R")
        else:
            d.update_stream(i, b"nao sou imagem", compress=False)
            d.xref_set_key(i, "Filter", "/JPXDecode" if estrago == "jpx" else "/DCTDecode")
    a = com_imagem(tmp_path, mudar)
    assert len(a.estado.pags) == 1 and not objetos(a)
    a.fechar(True)


def test_colar_na_caixa_de_texto_nao_busca_arquivos(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QTextDocument
    from PySide6.QtTest import QTest
    from editor import vista
    fora = QUrl.fromLocalFile(str(figura(tmp_path / "fora.png")))
    m = QMimeData()
    m.setHtml(f'<p>Olá <b>você</b> <img src="{fora.toString()}"></p>')
    m.setText("Olá você")
    # a área de transferência da pessoa não é tocada
    monkeypatch.setattr(vista, "QGuiApplication", N(clipboard=lambda: N(mimeData=lambda: m)))
    a = Aba.nova(tmp_path / "abas", None)
    v = Vista(a, Sessao(tmp_path / "dados").config)
    v.setAttribute(Qt.WA_DontShowOnScreen)
    v.resize(900, 700)
    v.show()
    v.montar()
    o = v.novo_objeto("texto", texto="", x=50, y=50, w=200, h=30)
    ed = vista.EditorTexto(v, v.itens[0], o, True)
    ed.setFocus()
    QTest.keyClick(v.viewport(), Qt.Key_V, Qt.ControlModifier)
    assert ed.obj["texto"] == "Olá você" and "<img" not in ed.document().toHtml()
    ed.document().setHtml(m.html())  # mesmo que a formatação entre por outro caminho
    ed.document().size()
    assert ed.document().resource(QTextDocument.ImageResource, fora).width() == 1 and not ed.acceptDrops()
    v.desenhista.parar()
    v.close()
    a.fechar(True)


def test_recorte_sem_telemetria(app):
    """Em outro processo: a biblioteca lê a opção uma vez só, ao ser carregada."""
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "-B", "-c", "import os\nfrom editor import recorte as r\nr.ler_modelo = lambda n: b'x'\n"
                        "import onnxruntime as o\nv = []\no.disable_telemetry_events = lambda: v.append(1)\n"
                        "try: r._sessao(r.OLHO)\nexcept Exception: pass\nprint(v, os.environ['ORT_DISABLE_TELEMETRY'])"],
                       cwd=Path(__file__).parent.parent, capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == "[1] 1", r.stderr


def test_fechar_com_outra_abertura_ainda_ligada(app, monkeypatch, capfd):
    """O canal some com a janela: o recado pela metade não pode virar erro."""
    import time

    import shiboken6
    from PySide6.QtNetwork import QLocalServer
    monkeypatch.setattr(local, "CANAL", f"caramelo-fechar-{os.getpid()}")
    s, veio, erros = QLocalServer(), [], []
    monkeypatch.setattr(sys, "excepthook", lambda *e: erros.append(e[1]))
    assert s.listen(local.CANAL)
    local.receber(s, veio.append)
    with local._ligar():
        fim = time.monotonic() + 5
        while not s.children() and time.monotonic() < fim:
            app.processEvents()
        for _ in range(20):
            app.processEvents()
        shiboken6.delete(s)
        app.processEvents()
    assert not veio and not erros and "already deleted" not in capfd.readouterr().err


def test_canal_de_outra_conta_nao_recebe_os_caminhos(app, monkeypatch):
    import threading
    import time
    from PySide6.QtNetwork import QLocalServer
    monkeypatch.setattr(local, "CANAL", f"caramelo-dono-{os.getpid()}")
    s, veio = QLocalServer(), []
    assert s.listen(local.CANAL)
    local.receber(s, veio.append)
    with local._ligar() as c:
        assert local._e_meu(c)
    monkeypatch.setattr(local, "_e_meu", lambda c: False)
    r = []
    t = threading.Thread(target=lambda: r.append(local.entregar(["C:\\segredo.pdf"])))
    t.start()
    fim = time.time() + 3
    while t.is_alive() and time.time() < fim:
        app.processEvents()
        time.sleep(.01)
    app.processEvents()
    assert r == [None] and not any("segredo" in x for x in veio)
    s.close()


@pytest.mark.skipif(sys.platform != "win32", reason="só do Windows")
def test_dono_do_sistema_nao_e_a_pessoa():
    """Um arquivo do próprio Windows tem outro dono: a conferência precisa dizer não."""
    with open(r"C:\Windows\System32\notepad.exe", "rb") as f:
        assert not local._e_meu(f)
