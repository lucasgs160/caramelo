"""Usa a janela real, sem exibi-la, com mouse e teclado simulados."""
import time
from dataclasses import replace
import pymupdf, pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QEvent, QEventLoop, QTimer
from PySide6.QtGui import QColor, QImage, QGuiApplication, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QMessageBox
from editor import pintura, janela as jan, tema
from editor.sessao import Sessao, Aba
from editor.imagem import EditorImagem

def esperar(ms):
    """QTest.qWait segura as threads do Python; o laço normal, como o do app, não."""
    l = QEventLoop(); QTimer.singleShot(ms, l.quit); l.exec()

def ate(cond, s=5):
    fim = time.time() + s
    while not cond() and time.time() < fim: esperar(10)
    return cond()

@pytest.fixture
def j(app, tmp_path, pdf):
    tema.aplicar(False); s = Sessao(tmp_path / "dados"); w = jan.Janela(s); w.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(1300, 900); w.aplicar_tema(); w.show(); w.abrir_arquivo(str(pdf)); esperar(250); yield w
    if w.guias: w.close()

def tela(v, i, x, y):
    it = v.itens[i]; return v.viewportTransform().map(it.mapToScene(it.transf.map(QPointF(x, y)))).toPoint()

def arrastar(v, a, b, mod=Qt.NoModifier, passos=6):
    vp = v.viewport(); QTest.mousePress(vp, Qt.LeftButton, mod, a)
    from PySide6.QtGui import QMouseEvent
    for k in range(1, passos + 1):
        p = QPointF(a.x() + (b.x() - a.x()) * k / passos, a.y() + (b.y() - a.y()) * k / passos)
        QGuiApplication.sendEvent(vp, QMouseEvent(QEvent.MouseMove, p, vp.mapToGlobal(p), Qt.NoButton, Qt.LeftButton, mod))
    QTest.mouseRelease(vp, Qt.LeftButton, mod, b)

objs = lambda j, i=0: j.aba.estado.da_pagina(j.aba.estado.pags[i].uid)

def test_grifo_na_altura_da_letra(j):
    v = j.vista; j._ferramenta("grifo"); arrastar(v, tela(v, 0, 101, 195), tela(v, 0, 285, 195)); o = objs(j)[0]; q = o["quads"][0]
    assert o["t"] == "grifo" and abs((q[5] - q[1]) - 20 * .98) < .5 and q[1] > 200 - 20 * .8  # letra de 20 pt com base em y=200
    arrastar(v, tela(v, 0, 101, 238), tela(v, 0, 185, 238)); q2 = objs(j)[1]["quads"][0]; assert abs((q2[5] - q2[1]) - 9 * .98) < .3
    j.desfazer(); j.desfazer(); assert not objs(j); j.refazer(); assert len(objs(j)) == 1
    # página girada: o grifo acompanha o texto
    v.ir_para(1); esperar(50); arrastar(v, tela(v, 1, 101, 195), tela(v, 1, 285, 195)); assert abs(objs(j, 1)[0]["quads"][0][1] - q[1]) < .5

def test_selecionar_copiar_texto(j):
    v = j.vista; arrastar(v, tela(v, 0, 99, 195), tela(v, 0, 180, 238)); t = v.texto_selecionado(); assert t.startswith("Texto da pagina 1\nSegunda")
    v.copiar(); assert QGuiApplication.clipboard().text() == t
    QTest.mouseDClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, tela(v, 0, 120, 195)); assert v.texto_selecionado() == "Texto"

def test_traco_forma_borracha(j):
    v = j.vista
    for f, forma in (("tinta", None), ("marca", None), ("forma", "elipse"), ("forma", "seta")):
        j._ferramenta(f, forma); arrastar(v, tela(v, 0, 100, 300), tela(v, 0, 250, 360))
    assert [o["t"] for o in objs(j)] == ["tinta", "marca", "forma", "forma"]; e = objs(j)[2]
    assert abs(e["x"] - 100) < 1.5 and abs(e["w"] - 150) < 2.5 and abs(e["h"] - 60) < 2.5 and v.ferramenta == "selecionar"
    j._ferramenta("borracha"); arrastar(v, tela(v, 0, 100, 330), tela(v, 0, 250, 330), passos=30); assert [o["t"] for o in objs(j)] == ["forma", "forma"]

def test_mover_redimensionar_girar(j):
    v = j.vista; j._ferramenta("forma", "retangulo"); arrastar(v, tela(v, 0, 100, 300), tela(v, 0, 200, 360)); o0 = objs(j)[0]
    arrastar(v, tela(v, 0, 150, 330), tela(v, 0, 200, 380)); o = objs(j)[0]; assert abs(o["x"] - o0["x"] - 50) < 1.5 and abs(o["y"] - o0["y"] - 50) < 1.5
    al = v.alcas(); arrastar(v, tela(v, 0, *al["giro"].toTuple()), tela(v, 0, o["x"] + 160, o["y"] + 30)); assert abs(objs(j)[0]["rot"] - 90) < 3
    antes = v.alcas()["nw"]; se = v.alcas()["se"]; arrastar(v, tela(v, 0, *se.toTuple()), tela(v, 0, se.x() - 20, se.y() + 30))
    d = v.alcas()["nw"]; assert abs(d.x() - antes.x()) < .1 and abs(d.y() - antes.y()) < .1  # o canto oposto não sai do lugar
    QTest.keyClick(v, Qt.Key_Delete); assert not objs(j)

def test_mover_para_outra_pagina(j):
    v = j.vista; j._ferramenta("forma", "retangulo"); v.definir_zoom(.35); esperar(30); v.ir_para(0)
    arrastar(v, tela(v, 0, 100, 600), tela(v, 0, 200, 660)); a = tela(v, 0, 150, 630); b = tela(v, 1, 300, 400); arrastar(v, a, b)
    assert not objs(j, 0) and len(objs(j, 1)) == 1 and objs(j, 1)[0]["rot"] == 270

def digitar(v, t):
    for c in t: QGuiApplication.sendEvent(v.scene(), QKeyEvent(QEvent.KeyPress, 0, Qt.NoModifier, c))

def test_texto(j, tmp_path):
    v = j.vista; j._ferramenta("texto"); QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, tela(v, 0, 120, 500)); assert v.editor
    digitar(v, "Observação: ação " * 6); h = v.editor.obj["h"]; v.terminar_texto(); o = objs(j)[0]; assert o["texto"].startswith("Observação") and h > 30 and abs(o["h"] - h) < .01
    j._mudar(tam=20.0, negrito=True, cor="#d62f2f"); n = objs(j)[0]; assert n["tam"] == 20 and n["negrito"] and n["h"] > o["h"]
    j.aba.salvar(tmp_path / "t.pdf"); d = pymupdf.open(str(tmp_path / "t.pdf")); assert "Observação" in list(d[0].annots())[0].info["content"]
    j._ferramenta("texto"); QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, tela(v, 0, 120, 700)); v.terminar_texto(); assert len(objs(j)) == 1  # vazio não fica

def test_alinhar_camadas_grupo_colar(j):
    v = j.vista; uid = j.aba.estado.pags[0].uid
    fs = [v.novo_objeto("forma", forma="retangulo", x=100 + i * 90, y=300 + i * 35, w=40 + i * 10, h=30) for i in range(3)]
    j.aba.somar_objs(uid, fs); v.selecionar(uid, [f["id"] for f in fs]); v.alinhar("topo"); assert len({o["y"] for o in objs(j)}) == 1
    v.alinhar("dist_h"); o = sorted(objs(j), key=lambda k: k["x"]); assert abs((o[1]["x"] - o[0]["x"] - o[0]["w"]) - (o[2]["x"] - o[1]["x"] - o[1]["w"])) < .01
    v.agrupar(); v.selecionar(uid, [fs[0]["id"]]); assert len(v.sel) == 3; v.agrupar(False)
    v.selecionar(uid, [fs[0]["id"]]); v.ordenar("frente"); assert objs(j)[-1]["id"] == fs[0]["id"]; v.ordenar("recuar"); assert objs(j)[1]["id"] == fs[0]["id"]
    v.copiar(); v.colar(); assert len(objs(j)) == 4 and len({o["id"] for o in objs(j)}) == 4
    # um objeto só: alinha à página, também com a página girada
    u1 = j.aba.estado.pags[1].uid; f = v.novo_objeto("forma", forma="retangulo", x=100, y=100, w=50, h=30); j.aba.somar_objs(u1, [f]); v.selecionar(u1, [f["id"]]); v.alinhar("centro_h")
    it = v.itens[1]; assert abs(it.transf.mapRect(pintura.caixa(objs(j, 1)[0])).center().x() - it.pag.tam[0] / 2) < .01

def test_paginas(j):
    n = lambda: [(p.src, p.idx, p.rot) for p in j.aba.estado.pags]
    j._inserir_branca(1); assert n()[1][0] == "branco" and len(j.vista.itens) == 4; j._girar([0], 90); assert n()[0][2] == 90
    j._mover_paginas([0], 3); assert n()[2][1] == 0 and n()[2][0] == "base"; j._excluir([0, 1]); assert len(n()) == 2
    for _ in range(4): j.desfazer()
    assert n() == [("base", 0, 0), ("base", 1, 90), ("base", 2, 0)]

def test_assinatura(j, tmp_path):
    from editor.assinatura import DialogoAssinatura, RESERVA_W, RESERVA_H, area_ocupada
    d = DialogoAssinatura(); ok = d.botoes.button(d.botoes.StandardButton.Ok); assert not ok.isEnabled()
    d.linhas[0][0].setText("Ana Souza"); QTest.keyClicks(d.linhas[0][1], "52998224724"); assert not ok.isEnabled() and "não é válido" in d.aviso.text()
    d.linhas[0][1].clear(); QTest.keyClicks(d.linhas[0][1], "52998224725"); assert ok.isEnabled() and d.dados()[0]["cpf"] == "529.982.247-25"
    w, h = d.medidas(); assert abs(w - RESERVA_W) < .1 and abs(h - RESERVA_H) < .1
    dados = [{"nome": f"Pessoa {i}", "cpf": "529.982.247-25", "cargo": ""} for i in range(3)]; j.inserir_assinaturas(dados, w, h); a = objs(j); assert len(a) == 3
    pag = j.aba.estado.pags[0]
    for o in a:
        r = pintura.partes_assinatura(o)["reserva"]; assert r.height() >= RESERVA_H - .1 and not area_ocupada(j.aba, pag, r.adjusted(1, 1, -1, -1.5), [])
        assert not j.vista.tem_conflito(pag, o)
    ruim = {**a[0], "x": 100, "y": 170}; j.aba.mudar_objs(pag.uid, {a[0]["id"]: ruim}); assert j.vista.tem_conflito(pag, objs(j)[0])
    j.vista.selecionar(pag.uid, [a[0]["id"]]); j._reposicionar(); assert not j.vista.tem_conflito(pag, objs(j)[0])
    # página cheia: cria outra
    j.aba.somar_objs(j.aba.estado.pags[2].uid, [j.vista.novo_objeto("forma", forma="retangulo", x=5, y=5, w=490, h=590)]); j.vista.ir_para(2)
    j.inserir_assinaturas(dados[:1], w, h, sem_lugar="nova"); assert len(j.aba.estado.pags) == 4 and objs(j, 3)[0]["t"] == "assinatura"
    j.aba.salvar(tmp_path / "a.pdf"); assert pymupdf.open(str(tmp_path / "a.pdf")).page_count == 4

def test_imagem(j, tmp_path, monkeypatch):
    img = QImage(400, 300, QImage.Format_RGB32); img.fill(QColor(200, 30, 30)); img.save(str(tmp_path / "f.jpg"), quality=95)
    d = EditorImagem(img); t = d.tela; t._enquadrar(); t.modo = "elipse"; t.caixa = QRectF(100, 50, 200, 200); t.recortar(True); r = t.resultado()
    assert abs(r.width() - 200) <= 2 and r.pixelColor(2, 2).alpha() == 0 and r.pixelColor(100, 100) == QColor(200, 30, 30)
    t.modo = "laco"; t.pontos = [QPointF(150, 100), QPointF(250, 100), QPointF(200, 200)]; t._fechar(); t.recortar(False); assert t.resultado().pixelColor(100, 70).alpha() == 0
    t.modo = "restaurar"; t.pincel = 40; t._guardar(); t._pincelar(QPointF(200, 120), QPointF(200, 121)); assert t.resultado().pixelColor(100, 70).alpha() == 255
    t.desfazer(); t.desfazer(); t.desfazer(); assert t.resultado().width() == 400
    monkeypatch.setattr(EditorImagem, "exec", lambda s: (s._sem_editar(), QDialog.Accepted)[1]); j._imagem_de_arquivo(str(tmp_path / "f.jpg")); o = objs(j)[0]
    assert o["t"] == "imagem" and (j.aba.pasta / o["img"]).read_bytes() == (tmp_path / "f.jpg").read_bytes() and abs(o["w"] / o["h"] - 4 / 3) < .01
    def recorta(s): s.tela.modo = "retangulo"; s.tela.caixa = QRectF(0, 0, 200, 300); s.accept(); return QDialog.Accepted
    monkeypatch.setattr(EditorImagem, "exec", recorta); j._editar_objeto(j.vista.sel_uid, o); n = objs(j)[0]; assert abs(n["w"] - o["w"] / 2) < 1 and n["orig"] == o["orig"]
    s = tmp_path / "i.pdf"; j.aba.salvar(s); d = pymupdf.open(str(s))
    larg = [int(d.xref_get_key(x, "Width")[1]) for x in range(1, d.xref_length()) if d.xref_get_key(x, "Subtype")[1] == "/Image"]
    assert 200 in larg and 400 not in larg  # vai o recorte; a parte cortada não vai junto

def test_formulario_na_tela(j, formulario, tmp_path):
    j.abrir_arquivo(str(formulario)); esperar(150); v = j.vista
    QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, tela(v, 0, 60, 60)); assert v.campo; QTest.keyClicks(v.campo[0], "Maria"); QTest.keyClick(v.campo[0], Qt.Key_Tab)
    assert j.aba.estado.forms["base|nome"] == "Maria" and v.campo and v.campo[1]["nome"] == "obs"; v.terminar_campo(); v.ir_para(0)
    QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, tela(v, 0, 57, 97)); assert j.aba.estado.forms["base|aceito"] is True
    j.aba.salvar(tmp_path / "f.pdf"); assert next(pymupdf.open(str(tmp_path / "f.pdf"))[0].widgets()).field_value == "Maria"

def test_busca(j):
    p = j.guia.painel; p.campo.setText("segunda"); p.procurar(); assert ate(lambda: p.resultados.count() == 3 and "resultados" in p.situacao.text()) and "3 resultados" in p.situacao.text()
    p.andar(1); assert j.vista.achado_atual[0] == j.aba.estado.pags[1].uid

def test_fechar_app_nao_pergunta_e_volta(app, j, pdf, formulario, monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec", lambda s: pytest.fail("não deveria perguntar"))
    j.abrir_arquivo(str(formulario)); j.abas.setCurrentIndex(0); esperar(50); v = j.vista; j._ferramenta("tinta"); arrastar(v, tela(v, 0, 100, 300), tela(v, 0, 250, 360))
    v.ir_para(2); esperar(30); antes = pdf.read_bytes(); feito = objs(j); j.close(); assert pdf.read_bytes() == antes
    k = jan.Janela(Sessao(j.sessao.dados)); k.setAttribute(Qt.WA_DontShowOnScreen); k.resize(1300, 900); k.aplicar_tema(); k.show(); k.restaurar_sessao(); esperar(200)
    assert k.abas.count() == 2 and k.abas.currentIndex() == 0 and k.abas.tabText(0).startswith("●") and k.guias[1].widget is None
    assert objs(k) == feito and k.vista.atual == 2; k.close()

def test_fechar_aba_pergunta(j, pdf, monkeypatch):
    v = j.vista; j._ferramenta("tinta"); arrastar(v, tela(v, 0, 100, 300), tela(v, 0, 250, 360)); pasta = j.aba.pasta; resp = {}
    def responder(m): resp["b"] = next(b for b in m.buttons() if b.text() == resp["quero"]); resp["n"] = resp.get("n", 0) + 1
    monkeypatch.setattr(QMessageBox, "exec", responder); monkeypatch.setattr(QMessageBox, "clickedButton", lambda s: resp["b"])
    resp["quero"] = "Cancelar"; j.fechar_guia(0); assert len(j.guias) == 1 and pasta.exists()
    resp["quero"] = "Salvar"; j.fechar_guia(0); assert not j.guias and not pasta.exists() and len(list(pymupdf.open(str(pdf))[0].annots())) == 1 and resp["n"] == 2

def test_pdf_assinado_pede_copia(j, monkeypatch):
    j.aba.assinado = True; j.aba.pedir_copia = lambda: False; j._girar([0], 90); assert j.aba.estado.pags[0].rot == 0
    j.aba.pedir_copia = lambda: (j.aba.desvincular(), True)[1]; j._girar([0], 90); assert j.aba.estado.pags[0].rot == 90 and j.aba.caminho is None

def test_temas_modos_zoom(j):
    j._tema(); j._pagina_escura(); j._modo("unica"); v = j.vista; v.ir_para(1); esperar(150); assert v.atual == 1 and not v.itens[0].isVisible()
    v.definir_zoom(12); assert ate(lambda: v.itens[1].detalhe); j._modo("continuo"); v.ajustar("pagina"); esperar(50); assert v.zoom < 2
    for f in j.b_ferr: j._ferramenta(f, "seta" if f == "forma" else None)

def test_impressao(j, tmp_path):
    from PySide6.QtPrintSupport import QPrinter
    from PySide6.QtGui import QPageSize
    from editor.impressao import montar_folhas, imprimir, Paginas, exportar_imagens, DialogoImpressao
    t = [(600, 800)] * 5; assert len(montar_folhas([0,1,2,3,4], t, 2)) == 3 and montar_folhas([0, 1], t, 2)[0]["deitada"] and not montar_folhas([0], t)[0]["deitada"] and montar_folhas([0], [(800, 600)])[0]["deitada"]
    f = montar_folhas(range(5), t, livreto=True); assert [[c[0] for c in x["celulas"]] for x in f] == [[None, 0], [1, None], [None, 2], [3, 4]]
    com = j.vista.novo_objeto("forma", forma="retangulo", x=50, y=300, w=200, h=100, fundo="#ff0000"); j.aba.somar_objs(j.aba.estado.pags[0].uid, [com])
    for por, n in ((1, 3), (2, 2)):
        pr = QPrinter(QPrinter.HighResolution); pr.setOutputFormat(QPrinter.PdfFormat); s = tmp_path / f"p{por}.pdf"; pr.setOutputFileName(str(s)); pr.setPageSize(QPageSize(QPageSize.A4)); pr.setFullPage(True); pr.setResolution(150)
        assert imprimir(pr, montar_folhas([0, 1, 2], [p.tam for p in j.aba.estado.pags], por), Paginas(j.aba), {"escala": "ajustar"}); d = pymupdf.open(str(s)); assert d.page_count == n
        d[0].get_pixmap(dpi=60).save(str(tmp_path / f"p{por}.png"))
    a = exportar_imagens(j.aba, [0, 1], tmp_path, "png", 150); im = QImage(str(a[0])); assert im.width() == 1250 and im.pixelColor(300, 700) == QColor("#ff0000")
    D = DialogoImpressao(j.aba, 0); D.quais.setCurrentIndex(2); D.intervalo.setText("9"); D._atualizar(); assert not D.ok.isEnabled() and "1 a 3" in D.aviso.text(); D.intervalo.setText("2-3"); D._atualizar(); assert len(D.folhas) == 2

def test_mudar_paginas_com_busca_ativa(j):
    p = j.guia.painel; p.campo.setText("segunda"); p.procurar(); assert ate(lambda: p.resultados.count() == 3)
    j._excluir([0]); assert not p.resultados.count() and not j.vista.achados
    p._enter(); assert ate(lambda: p.resultados.count() == 2); p.andar(1); j.desfazer(); assert not p.resultados.count()

def test_ajustar_nao_troca_de_pagina(j):
    v = j.vista
    for modo in ("pagina", "largura", "pagina"):
        v.ir_para(1); v.ajustar(modo); esperar(20); assert v.atual == 1

def test_forma_vazada_nao_herda_pincel(j):
    from PySide6.QtGui import QPainter
    img = QImage(100, 100, QImage.Format_RGB32); img.fill(Qt.white); p = QPainter(img); p.setBrush(QColor("#0000ff"))
    pintura.pintar(p, j.vista.novo_objeto("forma", forma="retangulo", x=10, y=10, w=80, h=80, fundo=""), j.aba.imagens); p.end()
    assert img.pixelColor(50, 50) == QColor("#ffffff")

def test_impressao_pelo_driver_do_windows(j, tmp_path):
    """Passa pelo driver "Microsoft Print to PDF"; o nome .bin evita o gerador de PDF do próprio Qt."""
    from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
    from editor.impressao import DialogoImpressao, imprimir, Paginas
    if "Microsoft Print to PDF" not in QPrinterInfo.availablePrinterNames(): pytest.skip("sem a impressora virtual")
    d = DialogoImpressao(j.aba, 0); d.impressora.setCurrentText("Microsoft Print to PDF"); d.layout_.setCurrentIndex(1); d._atualizar()
    pr = d._criar_impressora(); pr.setResolution(300); s = tmp_path / "saida.bin"; pr.setOutputFileName(str(s)); assert pr.outputFormat() == QPrinter.NativeFormat
    assert imprimir(pr, d.folhas, Paginas(j.aba), d.opcoes()); assert ate(lambda: s.exists() and s.stat().st_size > 1000, 15)
    esperar(500); doc = pymupdf.open(stream=s.read_bytes(), filetype="pdf"); assert doc.page_count == 2
    pm = doc[0].get_pixmap(dpi=50); assert min(pm.samples) < 128  # há conteúdo na folha
    doc[0].get_pixmap(dpi=70).save(str(tmp_path / "folha.png"))

def _por(j, i=0, nome="Ana Souza"):
    from editor.assinatura import DialogoAssinatura
    j.vista.ir_para(i); j.inserir_assinaturas([{"nome": nome, "cpf": "529.982.247-25", "cargo": ""}], *DialogoAssinatura.medidas(), sem_lugar="nova")
    return j.vista.selecionados()[0]

def test_area_do_selo_nao_encolhe(j):
    from editor.assinatura import DialogoAssinatura, RESERVA_W, RESERVA_H
    from PySide6.QtWidgets import QAbstractSpinBox
    assert not DialogoAssinatura().findChildren(QAbstractSpinBox)  # nada de medidas para digitar
    v = j.vista; o = _por(j); assert not v.alcas()  # nem alças para puxar
    r = pintura.ret(o); arrastar(v, tela(v, 0, r.right(), r.bottom()), tela(v, 0, r.right() - 120, r.bottom() - 60)); n = objs(j)[0]
    assert abs(n["w"] - RESERVA_W) < .1 and abs(n["reserva"] - RESERVA_H) < .1

def test_soltar_assinatura_sobre_texto(j):
    v = j.vista; o = _por(j); c = pintura.ret(o).center(); avisos = []; v.aviso.connect(avisos.append)
    arrastar(v, tela(v, 0, c.x(), c.y()), tela(v, 0, 200, 215)); n = objs(j)[0]
    assert not v.tem_conflito(v.itens[0].pag, n) and "espaço livre mais próximo" in avisos[-1] and (n["x"], n["y"]) != (o["x"], o["y"])
    c = pintura.ret(n).center(); arrastar(v, tela(v, 0, c.x(), c.y()), tela(v, 0, c.x() + 20, c.y() + 90)); m = objs(j)[0]
    assert abs(m["y"] - n["y"] - 90) < 1.5 and abs(m["x"] - n["x"] - 20) < 1.5  # em lugar livre, fica onde a pessoa soltou
    v.duplicar(); assert len(objs(j)) == 2 and not v.assinaturas_com_problema()

def test_sem_espaco_a_assinatura_volta(j):
    v = j.vista; o = _por(j); uid = j.aba.estado.pags[0].uid; p = v.itens[0].pag; avisos = []; v.aviso.connect(avisos.append)
    # tudo ocupado, menos o lugar exato onde ela está (deslocada para longe da grade de procura)
    o = {**o, "x": 33.0, "y": 401.0}; j.aba.mudar_objs(uid, {o["id"]: o}); r = pintura.ret(o)
    cheio = [QRectF(0, 0, p.w, r.top() - 1), QRectF(0, r.bottom() + 1, p.w, p.h - r.bottom() - 1), QRectF(r.right() + 1, r.top() - 1, p.w - r.right() - 1, r.height() + 2)]
    j.aba.somar_objs(uid, [v.novo_objeto("forma", forma="retangulo", fundo="#dddddd", esp=.5, x=c.x(), y=c.y(), w=c.width(), h=c.height()) for c in cheio])
    j.aba.mudar_objs(uid, {o["id"]: None}); j.aba.somar_objs(uid, [o]); assert not v.assinaturas_com_problema()
    v.selecionar(uid, [o["id"]]); c = r.center(); arrastar(v, tela(v, 0, c.x(), c.y()), tela(v, 0, c.x() + 150, c.y() - 90))
    n = next(x for x in objs(j) if x["id"] == o["id"]); assert (n["x"], n["y"]) == (33.0, 401.0) and "voltou ao lugar" in avisos[-1]

def test_salvar_confere_a_area(j, tmp_path, monkeypatch):
    v = j.vista; o = _por(j); uid = j.aba.estado.pags[0].uid; avisos = []; v.aviso.connect(avisos.append)
    j.aba.somar_objs(uid, [v.novo_objeto("texto", texto="por cima", x=o["x"] + 20, y=o["y"] + 10, w=80, h=20)]); assert "não cabe mais" in avisos[-1] and "Ana Souza" in avisos[-1]
    resp = {"quero": "Cancelar"}; monkeypatch.setattr(QMessageBox, "exec", lambda m: resp.update(b=next(b for b in m.buttons() if b.text() == resp["quero"]), t=m.text()))
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda m: resp["b"]); s = tmp_path / "x.pdf"
    assert not j._gravar(j.aba, s) and not s.exists() and "Ana Souza, página 1: há conteúdo na área" in resp["t"]
    resp["quero"] = "Corrigir e salvar"; assert j._gravar(j.aba, s) and not v.assinaturas_com_problema(); d = pymupdf.open(str(s)); assert len(list(d[0].annots())) == 2; d.close()

def test_assinatura_antiga_pequena_e_corrigida(j, tmp_path, monkeypatch):
    """Espaços criados quando a medida era ajustável."""
    from editor.assinatura import RESERVA_W, RESERVA_H, com_area_minima
    v = j.vista; o = _por(j); uid = j.aba.estado.pags[0].uid; peq = {**o, "w": 80.0, "reserva": 30.0, "h": pintura.altura_assinatura(30, o["tam"], False)}
    linha = lambda x: pintura.partes_assinatura(x)["y"]; g = com_area_minima(peq); assert abs(linha(g) - linha(peq)) < .01 and g["w"] >= RESERVA_W and g["reserva"] >= RESERVA_H
    j.aba.mudar_objs(uid, {o["id"]: peq}); assert v.tem_conflito(v.itens[0].pag, objs(j)[0]) == "menor"
    v.selecionar(uid, [o["id"]]); j._reposicionar(); n = objs(j)[0]; assert n["w"] >= RESERVA_W and n["reserva"] >= RESERVA_H and not v.assinaturas_com_problema()

def test_pagina_girada_e_cheia(j):
    v = j.vista; o = _por(j, 1); assert not v.assinaturas_com_problema()
    j._girar([1], 90); assert [m for *_, m in v.assinaturas_com_problema()] == ["girada"]
    j._corrigir_assinaturas(v.assinaturas_com_problema()); assert not v.assinaturas_com_problema()
    u = j.aba.estado.pags[2].uid; p = v.itens[2].pag; s = {**o, "id": "velha", "x": 100, "y": 200, "rot": -p.rot % 360}
    j.aba.somar_objs(u, [v.novo_objeto("forma", forma="retangulo", x=5, y=5, w=p.w - 10, h=p.h - 10), s]); n = len(j.aba.estado.pags)
    j._corrigir_assinaturas(v.assinaturas_com_problema({u})); assert len(j.aba.estado.pags) == n + 1 and objs(j, 3)[0]["id"] == "velha" and not v.assinaturas_com_problema()

def test_muitos_signatarios(j):
    from editor.assinatura import DialogoAssinatura
    v = j.vista; j.inserir_assinaturas([{"nome": f"Pessoa {i}", "cpf": "529.982.247-25", "cargo": "Membro"} for i in range(8)], *DialogoAssinatura.medidas(), False, sem_lugar="nova")
    todas = [(p, o) for p in j.aba.estado.pags for o in j.aba.estado.da_pagina(p.uid)]; assert len(todas) == 8 and len(j.aba.estado.pags) > 3 and not v.assinaturas_com_problema()
    assert all(p.h <= 900 for p in j.aba.estado.pags)

def test_grifar_com_uma_tecla(j):
    """Com texto selecionado, o número grifa na cor; sem seleção, pega o marca-texto."""
    v = j.vista; cs = j.cfg["cores_grifo"]; arrastar(v, tela(v, 0, 99, 195), tela(v, 0, 285, 195)); assert v._tsel
    QTest.keyClick(v, Qt.Key_2); o = objs(j)[0]; assert o["t"] == "grifo" and o["cor"] == cs[1] and not v._tsel and v.ferramenta == "selecionar"
    QTest.keyClick(v, Qt.Key_3); assert v.ferramenta == "grifo"; arrastar(v, tela(v, 0, 101, 238), tela(v, 0, 185, 238)); assert objs(j)[1]["cor"] == cs[2]
    j._ferramenta("selecionar"); v.selecionar(j.aba.estado.pags[0].uid, [o["id"]]); QTest.keyClick(v, Qt.Key_4); assert objs(j)[0]["cor"] == cs[3]
    v.limpar_selecao(); arrastar(v, tela(v, 0, 99, 195), tela(v, 0, 285, 195)); QTest.keyClick(v, Qt.Key_S); assert objs(j)[2]["t"] == "sublinhado"
    QTest.keyClick(v, Qt.Key_C); assert v.ferramenta == "tinta"; QTest.keyClick(v, Qt.Key_2); assert j._valor("cor") == j.cfg["cores_caneta"][1]

def test_teclas_nao_roubam_a_digitacao(j, formulario):
    v = j.vista; QTest.keyClick(v, Qt.Key_T); assert v.ferramenta == "texto"
    QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, tela(v, 0, 120, 500)); digitar(v, "grs 123"); v.terminar_texto(); assert objs(j)[0]["texto"] == "grs 123"
    j.abrir_arquivo(str(formulario)); esperar(100); w = j.vista; QTest.mouseClick(w.viewport(), Qt.LeftButton, Qt.NoModifier, tela(w, 0, 60, 60)); QTest.keyClicks(w.campo[0], "g123"); w.terminar_campo()
    assert j.aba.estado.forms["base|nome"] == "g123" and w.ferramenta == "selecionar" and not objs(j)

def test_comentar_texto(j, monkeypatch):
    v = j.vista; arrastar(v, tela(v, 0, 99, 195), tela(v, 0, 285, 195)); monkeypatch.setattr(QDialog, "exec", lambda d: QDialog.Rejected); j._comentar_texto(); assert not objs(j)
    from PySide6.QtWidgets import QPlainTextEdit
    monkeypatch.setattr(QDialog, "exec", lambda d: (d.findChild(QPlainTextEdit).setPlainText("rever"), QDialog.Accepted)[1])
    arrastar(v, tela(v, 0, 99, 195), tela(v, 0, 285, 195)); j._comentar_texto(); assert objs(j)[0]["nota"] == "rever" and len(objs(j)) == 1

def test_capas_e_menu(j, pdf):
    from PySide6.QtWidgets import QMenu
    assert j._arq_capa(pdf).exists(); j._encher_recentes(); assert j.recentes.count() == 1 and j.recentes.item(0).text() == pdf.stem
    j.fechar_guia(0); m = QMenu(); j._menu_casa(m); assert pdf.name in [a.text() for a in m.actions()]

def test_contraste_das_cores(app):
    """Texto com 4,5:1 e contornos de foco com 3:1, no claro e no escuro."""
    def lum(c):
        q = QColor(c); f = lambda x: x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4
        return .2126 * f(q.redF()) + .7152 * f(q.greenF()) + .0722 * f(q.blueF())
    def razao(a, b): x, y = sorted((lum(a), lum(b)), reverse=True); return (x + .05) / (y + .05)
    for t in (tema.CLARO, tema.ESCURO):
        for a, b in (("texto", "barra"), ("texto", "painel"), ("texto", "campo"), ("texto", "marcado"), ("texto", "ativo"), ("fraco", "barra"), ("fraco", "painel"), ("sobre", "realce"), ("na_faixa", "faixa"), ("alerta", "barra")):
            assert razao(t[a], t[b]) >= 4.5, (a, b, round(razao(t[a], t[b]), 2))
        assert razao(t["foco"], t["barra"]) >= 3 and razao(t["foco"], t["campo"]) >= 3

def test_escuro_sem_marrom(app):
    """Pedido do usuário: no escuro, fundos pretos, cinza bem escuro ou azul escuro."""
    for k in ("fundo", "barra", "painel", "campo", "borda", "passa", "marcado", "faixa", "ativo", "estudo", "rolagem"):
        q = QColor(tema.ESCURO[k]); assert q.red() <= q.green() <= q.blue(), k
    for k in ("fundo", "barra", "painel", "faixa"):
        assert QColor(tema.ESCURO[k]).lightness() < 45, k
