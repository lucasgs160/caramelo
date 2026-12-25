"""Formulários: montar, preencher, salvar e reabrir."""
from datetime import date
import pymupdf, pytest
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLineEdit
from editor import campos as K, campos_pdf, pintura
from editor.modelo import Estado
from editor.pdfio import compor
from editor.sessao import Aba
from test_tela import arrastar, ate, esperar, j, objs, tela

cx = lambda x, y, w=150, h=20: dict(x=x, y=y, w=w, h=h)
val = lambda a: K.valores(a.estado)

@pytest.fixture
def aba(app, pdf, tmp_path):
    a = Aba.nova(tmp_path / "abas", pdf); yield a; a.fechar(True)

def por(a, lista, i=0):
    u = a.estado.pags[i].uid; a.aplicar(a.estado.com_objs(u, a.estado.da_pagina(u) + tuple(lista)))

def clicar(v, i, x, y): QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, tela(v, i, x, y))

def escrever(v, t, fim=Qt.Key_Return):
    w = v.campo[0]; w.clear() if hasattr(w, "clear") else None; QTest.keyClicks(w, t); QTest.keyClick(w, fim)

# ------------------------------------------------------------------ regras
def test_formatos():
    f = lambda fm, t, **k: K.normalizar(K.novo("texto", "x", cx(0, 0), formato=fm, **k), t)
    assert f("cpf", "52998224725") == ("529.982.247-25", "") and "inválido" in f("cpf", "52998224724")[1]
    assert f("cnpj", "11222333000181") == ("11.222.333/0001-81", "") and f("cnpj", "11222333000182")[1]
    assert f("moeda", "1.234,5") == ("1234.50", "") and f("moeda", "R$ 1.234") == ("1234.00", "") and f("numero", "0,125", casas=3) == ("0.125", "")
    assert f("numero", "abc")[1] and f("data", "5/3/26") == ("05/03/2026", "") and f("data", "31/02/2026")[1]
    assert f("cep", "38400100")[0] == "38400-100" and f("telefone", "34999998888")[0] == "(34) 99999-8888" and f("telefone", "3432221111")[0] == "(34) 3222-1111"
    assert K.mostrar(K.novo("texto", "x", cx(0, 0), formato="moeda", valor="1234567.8")) == "R$ 1.234.567,80"
    assert K.mascara("data", "05032026") == "05/03/2026" and K.mascara("data", "5/3/2026") == "5/3/2026"

def test_iguais_conta_e_data(aba):
    por(aba, [K.novo("texto", "Nome", cx(50, 50)), K.novo("texto", "A", cx(50, 80), formato="numero"), K.novo("texto", "B", cx(50, 110), formato="numero"),
              K.novo("texto", "Soma", cx(50, 140), formato="numero", calc={"op": "SUM", "campos": ["A", "B"]}),
              K.novo("texto", "Dobro", cx(50, 170), formato="numero", calc={"op": "SUM", "campos": ["Soma", "Soma", "A"]}), K.novo("data", "Dia", cx(50, 200), auto="hoje")])
    por(aba, [K.novo("texto", "Nome", cx(50, 50))], 1)
    assert val(aba)["Dia"] == "" and val(aba)["Soma"] == ""  # nada muda só por abrir
    e = K.preencher(aba.estado, "Nome", "Ana"); assert all(o["valor"] == "Ana" for _, o in K.todos(e) if o["nome"] == "Nome") and K.valores(e)["Dia"] == date.today().strftime("%d/%m/%Y")
    e = K.preencher(K.preencher(e, "A", "10.00"), "B", "2.50"); assert K.valores(e)["Soma"] == "12.50" and K.valores(e)["Dobro"] == "35.00"
    e = K.limpar(e); assert not K.iniciado(e) and K.valores(e)["Soma"] == ""

def test_renomear(aba):
    a, b, c = K.novo("texto", "A", cx(0, 0), ajuda="oi", valor="1"), K.novo("texto", "B", cx(0, 30)), K.novo("caixa", "C", cx(0, 60))
    por(aba, [a, b, c, K.novo("texto", "T", cx(0, 90), calc={"op": "SUM", "campos": ["B"]}), K.novo("texto", "D", cx(0, 120), cond={"campo": "B", "valor": ""})])
    e, erro = K.renomear(aba.estado, [b["id"]], "A"); assert not erro and [o["ajuda"] for _, o in K.todos(e) if o["nome"] == "A"] == ["oi", "oi"]
    assert next(o for _, o in K.todos(e) if o["nome"] == "T")["calc"]["campos"] == ["A"] and next(o for _, o in K.todos(e) if o["nome"] == "D")["cond"]["campo"] == "A"
    assert "outro tipo" in K.renomear(aba.estado, [c["id"]], "A")[1] and K.renomear(aba.estado, [c["id"]], " . ")[1]
    e = K.mudar(e, [a["id"]], {"obrig": True, "cor": "#ff0000"}); g = [o for _, o in K.todos(e) if o["nome"] == "A"]
    assert all(o["obrig"] for o in g) and [o["cor"] for o in g] == ["#ff0000", "#000000"]  # regra é comum, aparência não

# ------------------------------------------------------------------ PDF
def completo():
    return [K.novo("texto", "Nome", cx(50, 260), obrig=True, ajuda="Seu nome"), K.novo("texto", "Qtd", cx(50, 290), formato="numero", casas=0),
            K.novo("texto", "Preço", cx(50, 320), formato="moeda", alinhar="dir"), K.novo("texto", "Total", cx(50, 350), formato="moeda", calc={"op": "PRD", "campos": ["Qtd", "Preço", "sumiu"]}),
            K.novo("data", "Data", cx(50, 380), auto="hoje"), K.novo("caixa", "Aceito", cx(50, 410, 13, 13)),
            K.novo("opcao", "Sexo", cx(50, 440, 13, 13), liga="Não sei"), K.novo("opcao", "Sexo", cx(90, 440, 13, 13), liga="Sim"),
            K.novo("lista", "UF", cx(50, 470), opcoes=["MG", "SP"]), K.novo("multi", "Cores", cx(50, 500, 150, 62), opcoes=["Azul", "Verde", "Água"]),
            K.novo("longo", "Obs", cx(250, 500, 200, 60)), K.novo("botao", "Limpar", cx(250, 470)), K.novo("texto", "CPF", cx(300, 300, 150, 20), formato="cpf", rot=90),
            K.novo("texto", "Detalhe", cx(250, 410), cond={"campo": "Aceito", "valor": ""}), K.novo("assina", "Ass", cx(250, 600, 200, 60))]

RESP = {"Nome": "Ana Ção (teste)", "Qtd": "3", "Preço": "1234.50", "Sexo": "Não sei", "UF": "SP", "Cores": ["Azul", "Água"], "Obs": "linha 1\nlinha 2", "CPF": "529.982.247-25"}

def test_salvar_e_reabrir(aba, tmp_path):
    por(aba, completo()); por(aba, [K.novo("texto", "Nome", cx(100, 300))], 1); e = aba.estado
    for n, v in RESP.items(): e = K.preencher(e, n, v)
    aba.aplicar(e); s = tmp_path / "s.pdf"; aba.salvar(s)
    d = pymupdf.open(str(s)); w = {(p.number, x.field_name, k): x for p in d for k, x in enumerate(p.widgets())}
    v = {n: x.field_value for (_, n, _), x in reversed(w.items())}
    assert v["Nome"] == "Ana Ção (teste)" and v["Total"] == "3703.50" and v["UF"] == "SP" and v["Sexo"] == "Nao_sei" and d.is_form_pdf
    x = next(x for (_, n, _), x in w.items() if n == "Nome"); assert x.field_flags & 2 and x.field_label == "Seu nome" and x.rect == pymupdf.Rect(50, 260, 200, 280)
    tot = next(x for (_, n, _), x in w.items() if n == "Total"); assert "sumiu" not in tot.script_calc and "Qtd" in tot.script_calc and tot.field_flags & 1
    af = int(d.xref_get_key(d.pdf_catalog(), "AcroForm")[1].split()[0]); assert d.xref_get_key(af, "CO")[1].count(" R") == 1
    assert "util.printd" in d.xref_get_key(int(d.xref_get_key(d.pdf_catalog(), "Names/JavaScript/Names")[1].split(")")[1].split()[0]), "JS")[1]
    bot = next(x for (_, n, _), x in w.items() if n == "Limpar"); assert d.xref_get_key(bot.xref, "F")[1] == "0" and d.xref_get_key(bot.xref, "A/S")[1] == "/ResetForm"  # não sai no papel
    det = next(x for (_, n, _), x in w.items() if n == "Detalhe"); assert int(d.xref_get_key(det.xref, "F")[1]) & 2  # condição não satisfeita
    del w, x, tot, bot, det
    # outro programa responde
    for x in d[0].widgets():
        if x.field_name == "Nome": x.field_value = "Bia"; x.update()
        elif x.field_name == "Aceito": x.field_value = True; x.update()
        elif x.field_name == "Qtd": x.field_value = "2"; x.update()
    d.save(str(tmp_path / "s2.pdf")); d.close()
    b = Aba.nova(tmp_path / "b", tmp_path / "s2.pdf"); u = val(b)
    assert u["Nome"] == "Bia" and u["Aceito"] is True and u["Sexo"] == "Não sei" and u["Cores"] == ["Azul", "Água"] and u["Obs"] == "linha 1\nlinha 2" and u["Total"] == "2469.00"
    assert [len(b.estado.da_pagina(p.uid)) for p in b.estado.pags] == [15, 1, 0] and not b.acervo.campos("base") and not b.hist.sujo
    antes = {o["nome"]: o for o in completo()}
    for o in b.estado.da_pagina(b.estado.pags[0].uid):
        if o["tipo"] != "opcao": assert all(abs(o[k] - antes[o["nome"]][k]) < .01 for k in "xywh") and o["rot"] == antes[o["nome"]]["rot"] and o["opcoes"] == antes[o["nome"]]["opcoes"]
    # três gravações seguidas não acumulam campos, contas nem scripts
    for k in range(3):
        b.aplicar(K.preencher(b.estado, "Nome", f"N{k}")); b.salvar(tmp_path / "s3.pdf"); c = Aba.nova(tmp_path / f"c{k}", tmp_path / "s3.pdf"); b.fechar(True); b = c
    d = pymupdf.open(str(tmp_path / "s3.pdf")); af = int(d.xref_get_key(d.pdf_catalog(), "AcroForm")[1].split()[0])
    assert len(list(d[0].widgets())) == 15 and d.xref_get_key(af, "Fields")[1].count(" R") == 14 and d.xref_get_key(af, "CO")[1].count(" R") == 1 and d.xref_get_key(d.pdf_catalog(), "Names/JavaScript/Names")[1].count("Caramelo") == 1
    assert val(b)["Nome"] == "N2"; d.close(); b.fechar(True)

def test_apagar_campos_limpa_o_pdf(aba, tmp_path):
    por(aba, completo()); aba.salvar(tmp_path / "s.pdf"); b = Aba.nova(tmp_path / "b", tmp_path / "s.pdf")
    b.aplicar(b.estado.com_objs(b.estado.pags[0].uid, ())); b.salvar(tmp_path / "t.pdf"); d = pymupdf.open(str(tmp_path / "t.pdf"))
    assert not list(d[0].widgets()) and "Caramelo" not in str(d.xref_get_key(d.pdf_catalog(), "Names/JavaScript/Names")); d.close(); b.fechar(True)

def test_papel_e_tela(aba):
    por(aba, [K.novo("texto", "T", cx(50, 300), fundo="#ff0000", imprimir="tela"), K.novo("texto", "P", cx(300, 300), fundo="#0000ff", imprimir="papel")])
    def cor(modo, x):
        from PySide6.QtGui import QImage, QPainter
        im = QImage(600, 800, QImage.Format_RGB32); im.fill(Qt.white); p = QPainter(im); pag = aba.estado.pags[0]
        for o in K.filtrar(aba.estado, aba.estado.da_pagina(pag.uid), modo): pintura.pintar(p, o)
        p.end(); return im.pixelColor(x, 310).name()
    assert cor("tela", 125) == "#ff0000" and cor("tela", 375) == "#ffffff" and cor("papel", 125) == "#ffffff" and cor("papel", 375) == "#0000ff"
    im = compor(aba.acervo, aba.estado, 0, 1, aba.imagens); assert im.pixelColor(125, 310).name() == "#ffffff" and im.pixelColor(375, 310).name() == "#0000ff"  # o que vai à impressora

def test_condicao(aba):
    por(aba, [K.novo("caixa", "C", cx(0, 0)), K.novo("opcao", "O", cx(0, 20), liga="Sim"), K.novo("opcao", "O", cx(30, 20), liga="Não")]); e = aba.estado
    v = lambda cond, e: K.atende(cond, K.valores(e))
    assert not v({"campo": "C", "valor": ""}, e) and v({"campo": "C", "valor": "nao"}, e) and v({"campo": "X", "valor": ""}, e)
    e = K.preencher(K.preencher(e, "C", True), "O", "Não"); assert v({"campo": "C", "valor": ""}, e) and v({"campo": "O", "valor": "Não"}, e) and not v({"campo": "O", "valor": "Sim"}, e)

def test_desfazer_e_guardar(aba):
    por(aba, completo()); e = K.preencher(aba.estado, "Nome", "Ana"); aba.aplicar(e); aba.desfazer(); assert val(aba)["Nome"] == ""; aba.refazer()
    assert Estado.de_json(__import__("json").loads(__import__("json").dumps(aba.estado.para_json()))) == aba.estado

def test_converter(app, formulario, tmp_path):
    a = Aba.nova(tmp_path / "x", formulario); from dataclasses import replace
    a.aplicar(replace(a.estado, forms={"base|nome": "Zé", "base|aceito": True, "base|uf": "SP"})); e, n, s = campos_pdf.converter(a.acervo, a.estado, [])
    assert n == 4 and s == 0; a.aplicar(e); u = val(a); assert u["nome"] == "Zé" and u["aceito"] is True and u["uf"] == "SP"
    t = {o["nome"]: o for _, o in K.todos(e)}; assert t["obs"]["tipo"] == "longo" and t["uf"]["opcoes"] == ["MG", "SP", "RJ"] and abs(t["nome"]["w"] - 250) < .1
    assert not a.acervo.campos_da(a.estado.pags[0]); a.salvar(tmp_path / "s.pdf"); d = pymupdf.open(str(tmp_path / "s.pdf"))
    assert sorted(x.field_name for p in d for x in p.widgets()) == ["aceito", "nome", "obs", "uf"] and d[0].first_widget.field_value == "Zé"; d.close()
    a.desfazer(); assert len(a.acervo.campos_da(a.estado.pags[0])) == 3; a.fechar(True)

# ------------------------------------------------------------------ detecção
def folha(tmp_path):
    d = pymupdf.open(); p = d.new_page(width=600, height=800); q = lambda *a: p.insert_text(*a, fontsize=11)
    q((50, 60), "FICHA DE CADASTRO"); p.draw_line((50, 63), (170, 63))  # título sublinhado não é campo
    q((50, 100), "Nome: ______________________  Data: ___/___/_____")
    q((50, 148), "CPF:"); p.draw_line((90, 150), (300, 150)); q((50, 196), "Endereço"); p.draw_rect((50, 200, 300, 222))
    p.draw_rect((50, 250, 60, 260)); q((66, 259), "Aceito os termos"); q((50, 300), "Fumante: (   ) Sim   (   ) Não")
    for y in (400, 430, 460): p.draw_line((50, y), (350, y))
    for x in (50, 150, 350): p.draw_line((x, 400), (x, 460))
    q((55, 420), "Cidade"); q((55, 450), "UF"); q((50, 520), "Texto corrido, sem nada para preencher aqui.")
    c = tmp_path / "folha.pdf"; d.save(str(c)); d.close(); return c

def test_detectar(app, tmp_path):
    a = Aba.nova(tmp_path / "x", folha(tmp_path)); L = K.detectar(a.acervo, a.estado.pags[0], [], [])
    r = [(o["tipo"], o["nome"], o["formato"], o["liga"]) for o in L]; print(r)
    assert ("texto", "Nome", "", "") in r and ("data", "Data", "data", "") in r and ("texto", "CPF", "cpf", "") in r and ("texto", "Endereço", "", "") in r
    assert ("caixa", "Aceito os termos", "", "") in r and ("opcao", "Fumante", "", "Sim") in r and ("opcao", "Fumante", "", "Não") in r
    assert ("texto", "Cidade", "", "") in r and ("texto", "UF", "", "") in r and len(r) == 9
    assert not K.detectar(a.acervo, a.estado.pags[0], [campos_pdf.retangulo(o) for o in L], []); a.fechar(True)

# ------------------------------------------------------------------ tela
def test_montar_e_preencher(j):
    v, pc = j.vista, j.guia.campos; j.b_form.click(); esperar(30); assert v.montando and pc.isVisible() and j.b_form.isChecked()
    pc.b_tipo["texto"].click(); arrastar(v, tela(v, 0, 100, 300), tela(v, 0, 300, 322)); esperar(20); o = objs(j)[0]
    assert o["tipo"] == "texto" and abs(o["w"] - 200) < 2.5 and v.ferramenta == "selecionar" and v.sel == [o["id"]] and pc.nome.text() == o["nome"]
    pc.nome.setFocus(); pc.nome.selectAll(); QTest.keyClicks(pc.nome, "Paciente"); QTest.keyClick(pc.nome, Qt.Key_Return); esperar(20); assert objs(j)[0]["nome"] == "Paciente"
    v.repetir_campo(); esperar(20); assert [x["nome"] for x in objs(j)] == ["Paciente", "Paciente"]
    v.duplicar(); esperar(20); assert objs(j)[2]["nome"] == "Paciente 2"; v.apagar_selecao()
    pc.b_tipo["opcao"].click()
    for x in (100, 140, 180): clicar(v, 0, x, 400)
    op = [x for x in objs(j) if x["tipo"] == "opcao"]; assert len({x["nome"] for x in op}) == 1 and len({x["liga"] for x in op}) == 3
    pc.b_tipo["caixa"].click(); clicar(v, 0, 100, 430)
    j.b_form.click(); esperar(30); assert not v.montando and not pc.isVisible()
    # preencher
    clicar(v, 0, 150, 311); escrever(v, "Ana"); assert [x["valor"] for x in objs(j)[:2]] == ["Ana", "Ana"]
    clicar(v, 0, 140, 400); assert {x["valor"] for x in objs(j) if x["tipo"] == "opcao"} == {op[1]["liga"]}
    clicar(v, 0, 100, 430); assert objs(j)[-1]["valor"] is True; clicar(v, 0, 100, 430); assert objs(j)[-1]["valor"] is False
    QTest.keyClick(v, Qt.Key_Delete); assert len(objs(j)) == 6  # preenchendo, campo não é apagado por engano
    v.setFocus(); QTest.keyClick(v, Qt.Key_A, Qt.ControlModifier); assert not v.sel

def test_mascara_tab_e_aviso(j):
    v = j.vista; por(j.aba, [K.novo("texto", "CPF", cx(100, 300), formato="cpf"), K.novo("texto", "Valor", cx(100, 330), formato="moeda"), K.novo("texto", "Fixo", cx(100, 360), leitura=True), K.novo("texto", "Fim", cx(100, 390), max=4)])
    clicar(v, 0, 150, 310); QTest.keyClicks(v.campo[0], "52998224724"); assert v.campo[0].text() == "529.982.247-24"; QTest.keyClick(v.campo[0], Qt.Key_Tab)
    assert "CPF inválido" in j.recado.text() and v.campo[1]["meu"]["nome"] == "Valor"; escrever(v, "1500,5", Qt.Key_Tab)
    assert val(j.aba)["Valor"] == "1500.50" and v.campo[1]["meu"]["nome"] == "Fim"; escrever(v, "abcdef"); assert val(j.aba)["Fim"] == "abcd"
    clicar(v, 0, 150, 340); assert v.campo[0].text() == "1.500,50"; QTest.keyClick(v.campo[0], Qt.Key_Escape); assert val(j.aba)["Valor"] == "1500.50"

def test_painel_configura(j):
    v, pc = j.vista, j.guia.campos; por(j.aba, [K.novo("texto", "A", cx(100, 300), formato="numero"), K.novo("texto", "T", cx(100, 330)), K.novo("lista", "L", cx(100, 360)), K.novo("caixa", "C", cx(100, 390, 13, 13))])
    a, t, l, c = objs(j); u = j.aba.estado.pags[0].uid; v.definir_montagem(True); at = lambda i: next(o for o in objs(j) if o["id"] == i)
    achar = lambda tipo, nome: next(w for w in pc.area.widget().findChildren(tipo) if w.accessibleName() == nome)
    def escolher(nome, dado):
        w = achar(QComboBox, nome); w.setCurrentIndex(w.findData(dado)); assert w.currentData() == dado; w.activated.emit(w.currentIndex()); esperar(20)
    v.selecionar(u, [t["id"]]); esperar(20); escolher("Formato", "moeda"); escolher("Preenchimento automático", "calc"); assert at(t["id"])["calc"] == {"op": "SUM", "campos": []}
    from PySide6.QtWidgets import QListWidget
    achar(QListWidget, "Campos que entram na conta").item(0).setCheckState(Qt.Checked); esperar(20); assert at(t["id"])["calc"]["campos"] == ["A"]
    v.selecionar(u, [a["id"]]); esperar(20); achar(QCheckBox, "Obrigatório").setChecked(True); escolher("Tela e impressão", "tela"); escolher("Mostrar só conforme a resposta de", "C"); escolher("Quando ela estiver", "nao")
    assert at(a["id"])["obrig"] and at(a["id"])["imprimir"] == "tela" and at(a["id"])["cond"] == {"campo": "C", "valor": "nao"}
    v.selecionar(u, [l["id"]]); esperar(20); from editor.painel_campos import TextoLongo
    w = achar(TextoLongo, "Itens, um por linha"); w.setFocus(); w.setPlainText("Zinco\nÁgua\n\nBário\nÁgua"); w.terminou.emit(); esperar(20); assert at(l["id"])["opcoes"] == ["Zinco", "Água", "Bário"]
    escolher("Valor inicial", "Bário"); assert at(l["id"])["valor"] == "Bário"
    v.selecionar(u, [a["id"], l["id"]]); esperar(20); v.alinhar("dir"); esperar(20); w = achar(QCheckBox, "Obrigatório"); w.setChecked(not w.isChecked()); esperar(20); assert len({at(i)["obrig"] for i in (a["id"], l["id"])}) == 1
    j.desfazer(); esperar(20)

def test_montagem_separa_campos_de_objetos(j):
    v = j.vista; j._ferramenta("forma", "retangulo"); arrastar(v, tela(v, 0, 100, 300), tela(v, 0, 300, 360)); por(j.aba, [K.novo("texto", "A", cx(120, 310))])
    f, a = objs(j); v.definir_montagem(True); clicar(v, 0, 110, 350); assert not v.sel; clicar(v, 0, 150, 320); assert v.sel == [a["id"]]
    arrastar(v, tela(v, 0, 150, 320), tela(v, 0, 180, 420)); assert abs(objs(j)[1]["y"] - 410) < 2
    al = v.alcas(); arrastar(v, tela(v, 0, *al["giro"].toTuple()), tela(v, 0, 400, 440)); assert objs(j)[1]["rot"] == 90
    QTest.keyClick(v, Qt.Key_G); assert v.montando  # letra solta não troca de ferramenta
    j._ferramenta("grifo"); assert not v.montando and v.ferramenta == "grifo" and not j.b_form.isChecked()

def test_ordem_do_tab(j):
    v = j.vista; por(j.aba, [K.novo("texto", n, cx(x, y)) for n, x, y in (("d", 300, 330), ("a", 100, 302), ("c", 100, 330), ("b", 300, 299))]); pag = j.aba.estado.pags[0]
    nomes = lambda: [o["nome"] for o in K.na_ordem(j.aba.estado, pag)]; assert nomes() == ["a", "b", "c", "d"]
    v.definir_montagem(True); j._ferramenta("ordem"); clicar(v, 0, 350, 340); clicar(v, 0, 150, 340); assert nomes() == ["d", "c", "a", "b"]; clicar(v, 0, 350, 340); assert nomes() == ["c", "a", "b", "d"]

def test_detectar_na_tela(j, tmp_path):
    j.abrir_arquivo(str(folha(tmp_path))); esperar(150); v = j.vista; v.definir_montagem(True); j.guia.campos.detectar(False); esperar(30)
    assert len(objs(j)) == 9 and len(v.sel) == 9 and "9 campo" in j.recado.text(); j.desfazer(); assert not objs(j)

def test_botao_limpar_e_multipla(j):
    v = j.vista; por(j.aba, [K.novo("texto", "A", cx(100, 300), padrao="x", valor="y"), K.novo("botao", "B", cx(100, 330)), K.novo("multi", "M", cx(100, 400, 150, 60))])
    o = objs(j)[2]; h = pintura.tam_multi(o) * 1.3; clicar(v, 0, 150, 401 + h * .5); clicar(v, 0, 150, 401 + h * 2.5); assert val(j.aba)["M"] == ["Opção 1", "Opção 3"]
    clicar(v, 0, 150, 340); assert val(j.aba)["A"] == "x" and val(j.aba)["M"] == []; j.desfazer(); assert val(j.aba)["A"] == "y"

def test_scripts_em_outro_leitor(aba, tmp_path):
    """Os scripts rodam no motor de JavaScript do MuPDF, como em um leitor que os aceita."""
    from pymupdf import mupdf as mu
    soma = [K.novo("texto", op, cx(300, 20 + 25 * i), formato="numero", calc={"op": op, "campos": ["Qtd", "Preço"]}) for i, op in enumerate(("SUM", "AVG", "MIN", "MAX"))]
    por(aba, completo() + soma + [K.novo("texto", "Mais", cx(300, 130), cond={"campo": "Nome", "valor": "sim"})]); aba.salvar(tmp_path / "s.pdf")
    d = pymupdf.open(str(tmp_path / "s.pdf")); P = pymupdf._as_pdf_document(d); mu.pdf_enable_js(P); assert mu.pdf_js_supported(P)
    pg = d[0]; pp = pg.this if isinstance(pg.this, mu.PdfPage) else mu.pdf_page_from_fz_page(pg.this)
    def w(n):
        a = mu.pdf_first_widget(pp)
        while mu.pdf_load_field_name(mu.pdf_annot_obj(a)) != n: a = mu.pdf_next_widget(a)
        return a
    ler = lambda: {x.field_name: x.field_value for x in pg.widgets()}
    escondido = lambda n: bool(int(d.xref_get_key(next(x.xref for x in pg.widgets() if x.field_name == n), "F")[1]) & 2)
    assert ler()["Data"] == date.today().strftime("%d/%m/%Y") and escondido("Detalhe") and escondido("Mais")
    for n, v in (("Qtd", "3"), ("Preço", "1012,50"), ("CPF", "52998224725"), ("Nome", "Sim")): assert mu.pdf_set_text_field_value(w(n), v)
    mu.pdf_calculate_form(P); u = ler()
    assert u["Total"] == "3037.50" and u["CPF"] == "529.982.247-25" and [u[k] for k in ("SUM", "AVG", "MIN", "MAX")] == ["1015.50", "507.75", "3.00", "1012.50"]
    assert not escondido("Mais"); mu.pdf_toggle_widget(w("Aceito")); mu.pdf_annot_event_up(w("Aceito")); assert not escondido("Detalhe")
