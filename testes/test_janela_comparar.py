"""A comparação na janela: marcas no PDF certo, lista, rolagem pelo conteúdo, e o que acontece ao editar, trocar, salvar e fechar."""
from pathlib import Path

import pymupdf, pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox
from editor import janela_comparar as jc
from test_comparar import feito, t, varias
from test_lados import janela, nomes
from test_tela import ate, esperar


def abrir(tmp, a, b, larg=1300, modo=None, outros=(), **k):
    w = janela(tmp / "dados", larg)
    for n, p in (("a", a), ("b", b), *outros): w.abrir_arquivo(str(feito(tmp, n, *p, **k)))
    w.abas.setCurrentIndex(0); w._comparar_com(w.guias[0], w.guias[1]); c = w._comparacao(); assert ate(lambda: c.palavras is not None and not c.trabalhando)
    if modo: w.b_visual.click(); assert ate(lambda: c.pronta and not c.trabalhando, 15)
    return w, c


@pytest.fixture
def fechar():
    ws = []; yield lambda x: (ws.append(x[0]), x)[1]
    for w in ws:
        if w.guias: w.close()


tecla = lambda w, s: next(x for x in w.findChildren(QShortcut) if x.key().toString() == s).activated.emit()
textos = lambda c: [(x.texto_a, x.texto_b) for x in c.itens]
cor = lambda v, i, x, y: (lambda p: v.grab().toImage().pixelColor(p))(v.mapFromScene(v.itens[i].mapToScene(x, y)))


def test_marca_cada_lado_e_lista(app, tmp_path, fechar):
    w, c = fechar(abrir(tmp_path, [t], [t.replace("contrato", "acordo")])); assert nomes(w) == ["a", "b"] and textos(c) == [("contrato", "acordo")]
    assert w.faixa_comparar.isVisible() and w.painel_dif.isVisible() and w.lista_dif.count() == 1 and w.t_comparar.text() == "1 diferença: 1 palavra saiu, 1 entrou" and w.n_antes.text() == "Antes: a.pdf" and w.n_depois.text() == "Depois: b.pdf"
    a, b = (g.vista for g in w.guias); esperar(300); q = c.palavras.mudancas[0]
    def tons(v, p): x, y = p.quads[0][0], p.quads[0][1]; k = cor(v, 0, x + 12, y + 1.6); return k.red(), k.green()
    r, g = tons(a, q.saiu[0]); assert r > g + 20; r, g = tons(b, q.entrou[0]); assert g > r + 20


def test_nada_muda_nos_arquivos_nem_no_desfazer(app, tmp_path, fechar):
    w, c = fechar(abrir(tmp_path, [t], [t + " fim"])); antes = [(tmp_path / f"{n}.pdf").read_bytes() for n in "ab"]; w._andar_diferenca(1); w._comparar(w.guia.par, False)
    assert [(tmp_path / f"{n}.pdf").read_bytes() for n in "ab"] == antes and not any(g.sujo or g.aba.hist.pode_desfazer for g in w.guias)


def test_andar_leva_os_dois_lados(app, tmp_path, fechar):
    p = varias(6); q = [*p[:2], t, *p[2:5], p[5].replace(p[5].split()[70], "TROCADA")]; w, c = fechar(abrir(tmp_path, p, q)); a, b = (g.vista for g in w.guias)
    k = next(k for k, x in enumerate(c.itens) if "TROCADA" in x.texto_b); assert (c.itens[k].pag_a, c.itens[k].pag_b) == (5, 6) and c.itens[k].titulo() == "Página 7 (antes, 6)"
    w.lista_dif.setCurrentRow(k); assert (a.atual, b.atual) == (5, 6) and w.t_dif.text() == f"{k + 1} de {len(c.itens)}"
    ys = [v.mapFromScene(v.itens[i].mapRectToScene(r).center()).y() for v, i, r in ((a, 5, c.itens[k].ret_a), (b, 6, c.itens[k].ret_b))]; assert abs(ys[0] - ys[1]) < 30
    tecla(w, "F7"); assert c.atual == (k + 1) % len(c.itens); tecla(w, "Shift+F7"); assert c.atual == k


def test_comeca_pela_que_esta_perto(app, tmp_path, fechar):
    p = varias(5); q = [x + f" extra{n}" for n, x in enumerate(p)]; w, c = fechar(abrir(tmp_path, p, q)); w.guias[0].vista.ir_para(3); w._andar_diferenca(1); assert "extra3" in c.itens[c.atual].texto_b


def test_rolar_segue_o_conteudo(app, tmp_path, fechar):
    p = varias(7); w, c = fechar(abrir(tmp_path, p, [*p[:2], t, t, *p[2:]])); a, b = (g.vista for g in w.guias)
    a.rolar_ate(4.2); assert abs(b.posicao() - 6.2) < .06; b.rolar_ate(5.2); assert abs(a.posicao() - 3.2) < .06; a.rolar_ate(.3); assert abs(b.posicao() - .3) < .06
    w._modo("unica"); a.ir_para(3); assert b.atual == 5
    w._rolar_juntos(w.guia.par, False); a.ir_para(1); assert b.atual == 5


def test_encerrar_volta_ao_lado_a_lado(app, tmp_path, fechar):
    p = varias(3); w, c = fechar(abrir(tmp_path, p, [t, *p])); w._comparar(w.guia.par, False); par = w.guia.par
    assert par and par.comparacao is None and par.juntos is None and not w.faixa_comparar.isVisible() and not w.painel_dif.isVisible() and all(g.vista.pintar_diferencas is None for g in w.guias)
    w._rolar_juntos(par, True); w._comparar(par); c = par.comparacao; assert ate(lambda: c.pronta); w.guias[0].vista.rolar_ate(1.0); w._comparar(par, False); assert abs(par.juntos - 1) < .06


def test_trocar_os_lados_troca_antes_e_depois(app, tmp_path, fechar):
    w, c = fechar(abrir(tmp_path, [t], [t.replace("dez", "vinte")])); w.b_inverter.click(); assert ate(lambda: c.pronta and textos(c) == [("vinte", "dez")]) and nomes(w) == ["b", "a"] and w.n_antes.text() == "Antes: b.pdf"


def test_editar_refaz_a_comparacao(app, tmp_path, fechar):
    p = varias(3); w, c = fechar(abrir(tmp_path, p, p)); assert c.itens == [] and w.t_comparar.text() == "Nenhuma palavra mudou." and "Visual" in w.nota_dif.text()
    w._usar(w.guias[1]); w.vista.ir_para(1); e = w.aba.estado
    from dataclasses import replace
    w.aba.aplicar(replace(e, pags=e.pags[:1] + e.pags[2:]), None); assert ate(lambda: len(c.itens) == 1) and c.itens[0].texto_a.startswith(p[1][:20]) and c.itens[0].pag_b == 0
    w.desfazer(); assert ate(lambda: c.itens == [])


@pytest.mark.parametrize("lado", (0, 1))
def test_fechar_um_deles_no_meio_da_conta(app, tmp_path, fechar, lado):
    p = varias(12); w = janela(tmp_path / "dados"); fechar((w, 0))
    for n in "ab": w.abrir_arquivo(str(feito(tmp_path, n, *p)))
    w._comparar_com(*w.guias); c = w._comparacao(); assert c.trabalhando; w.fechar_guia(lado); esperar(100); assert len(w.guias) == 1 and not w.faixa_comparar.isVisible() and w._comparacao() is None and w.vista.pintar_diferencas is None


def test_fechar_a_janela_no_meio(app, tmp_path):
    p = varias(12); w = janela(tmp_path / "dados")
    for n in "ab": w.abrir_arquivo(str(feito(tmp_path, n, *p)))
    w._comparar_com(*w.guias); w.b_visual.click(); esperar(30); w.close(); assert not w.guias


def test_outra_aba_esconde_e_a_volta_mostra(app, tmp_path, fechar):
    w, c = fechar(abrir(tmp_path, [t], [t + " fim"], outros=[("c", [t])])); w.abas.setCurrentIndex(2); assert not w.faixa_comparar.isVisible() and not w.painel_dif.isVisible() and w.lista_dif.count() == 0
    w.abas.setCurrentIndex(1); assert w.faixa_comparar.isVisible() and w.lista_dif.count() == 1; w._abrir_lado_a_lado(w.guias[2]); assert c.par.comparacao is None and not w.faixa_comparar.isVisible()


def test_salvar_com_outra_copia_continua_comparando(app, tmp_path, fechar):
    """Ao anonimizar ou pôr senha, a cópia de trabalho é trocada: as marcas têm de ir para a nova."""
    w, c = fechar(abrir(tmp_path, [t], [t + " fim"])); g = w.guias[0]; w._reabrir(g, tmp_path / "a.pdf", None); assert ate(lambda: c.pronta and not c.trabalhando) and textos(c) == [("", "fim")] and c.abas[0] is g.aba and g.vista.pintar_diferencas


def test_visual_acha_o_desenho_e_a_pagina_nova(app, tmp_path, fechar):
    def des(cor_): return lambda p: (p.insert_text((60, 100), t[:60]), p.draw_rect(pymupdf.Rect(200, 300, 260, 340), color=cor_, fill=cor_))
    p = varias(2); w, c = fechar(abrir(tmp_path, [p[0], des((1, 0, 0)), p[1]], [p[0], des((0, 0, 1)), t, p[1]], modo="visual"))
    assert [(x.tipo, x.pag_a, x.pag_b) for x in c.itens] == [("area", 1, 1), ("pagina", None, 2)] and w.t_comparar.text() == "1 área diferente, 1 página só em um dos PDFs"
    r = c.itens[0].ret_a; assert abs(r.x() - 200) < 2 and abs(r.y() - 300) < 2 and abs(r.width() - 60) < 3; w.lista_dif.setCurrentRow(1); assert w.guias[1].vista.atual == 2
    w.b_palavras.click(); assert [x.tipo for x in c.itens] == ["texto"] and c.itens[0].texto_b == t; w.b_visual.click(); assert len(c.itens) == 2 and not c.trabalhando  # não faz a conta de novo


def test_visual_inclui_o_que_foi_feito_no_caramelo(app, tmp_path, fechar):
    w, c = fechar(abrir(tmp_path, [t], [t])); g = w.guias[1]; pag = g.aba.estado.pags[0]
    o = {"id": "q", "t": "forma", "forma": "retangulo", "x": 300, "y": 500, "w": 80, "h": 50, "rot": 0, "esp": 3, "cor": "#aa0000", "opac": 1}
    g.aba.aplicar(g.aba.estado.com_objs(pag.uid, [o]), {pag.uid}); w.b_visual.click(); assert ate(lambda: c.pronta and not c.trabalhando and c.itens, 10) and len(c.itens) == 1 and abs(c.itens[0].ret_b.center().x() - 340) < 4


def test_iguais_no_visual(app, tmp_path, fechar): w, c = fechar(abrir(tmp_path, [t], [t], modo="visual")); assert c.itens == [] and w.t_comparar.text() == "As páginas têm a mesma aparência."


def test_pagina_girada_no_app(app, tmp_path, fechar):
    w, c = fechar(abrir(tmp_path, [t], [t.replace("dez", "vinte")])); g = w.guias[1]
    from dataclasses import replace
    e = g.aba.estado; g.aba.aplicar(replace(e, pags=(replace(e.pags[0], rot=90),)), None); assert ate(lambda: not c.trabalhando and not c._relogio.isActive()) and textos(c) == [("dez", "vinte")]; w._andar_diferenca(1); g.vista.grab()


def test_escaneada_sem_texto_avisa(app, tmp_path, fechar):
    from PySide6.QtGui import QImage
    i = QImage(600, 800, QImage.Format_RGB32); i.fill(Qt.white); f = tmp_path / "i.png"; i.save(str(f)); w, c = fechar(abrir(tmp_path, [t, lambda p: p.insert_image(p.rect, filename=str(f))], [t])); assert c.sem_texto == 1 and "1 página escaneada" in w.nota_dif.text()


def test_documentos_sem_relacao_avisa(app, tmp_path, fechar): w, c = fechar(abrir(tmp_path, varias(3), ["alfa beta gama " * 40] * 3)); assert "Quase todo o texto" in w.nota_dif.text()


def test_janela_estreita(app, tmp_path, fechar):
    """Só um lado aparece, e a comparação continua valendo nele."""
    w, c = fechar(abrir(tmp_path, [t], [t.replace("dez", "vinte")], larg=700)); assert not w._dividida() and textos(c) == [("dez", "vinte")] and w.faixa_comparar.isVisible(); w._andar_diferenca(1); w._proxima(1); assert w.vista.pintar_diferencas; assert w.minimumSizeHint().width() <= 700


def test_menu_da_aba(app, tmp_path, fechar):
    w, c = fechar(abrir(tmp_path, [t], [t], outros=[("c", [t])])); acao = lambda g, nome: next((a for m in [QMenu(w)] if w._itens_aba(m, g) is None for a in list(m.actions()) if a.text() == nome), None)
    m = QMenu(w); w._itens_aba(m, w.guias[0]); a = next(a for a in m.actions() if a.text() == "Comparar"); assert a.isChecked(); a.trigger(); assert w._comparacao() is None
    m = QMenu(w); w._itens_aba(m, w.guias[2]); next(a for a in m.actions() if a.text() == "Comparar com a aba atual").trigger(); assert w._comparacao() and nomes(w) == ["a", "c", "b"] or nomes(w) == ["b", "a", "c"]
    w._comparar(w.guia.par, False); w._separar(w.guia.par); w._nos_dois_lados(w.guia); m = QMenu(w); w._itens_aba(m, w.guia); assert "Comparar" not in [a.text() for a in m.actions()]


def test_dialogo(app, tmp_path, fechar, monkeypatch):
    w = janela(tmp_path / "dados"); fechar((w, 0)); d = jc.DialogoComparar(w); assert not d.b_ir.isEnabled(); a, b = feito(tmp_path, "a", t), feito(tmp_path, "b", t + " fim")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(a), "")); d._procurar(0); assert not d.b_ir.isEnabled(); d._procurar(1); assert not d.b_ir.isEnabled() and "diferentes" in d.recado.text(); d.escolher(1, b.resolve()); assert d.b_ir.isEnabled() and not d.recado.text()
    monkeypatch.setattr(jc.DialogoComparar, "exec", lambda s: (s.escolher(0, a.resolve()), s.escolher(1, b.resolve()), 1)[2]); w.comparar_dois(); c = w._comparacao(); assert ate(lambda: c.pronta) and textos(c) == [("", "fim")] and nomes(w) == ["a", "b"]
    d = jc.DialogoComparar(w); assert [x.nome for x in d.escolhidos()] == ["a.pdf", "b.pdf"] and len(d.opcoes) == 2


def test_arquivo_que_nao_abre_nao_comeca(app, tmp_path, fechar, monkeypatch):
    w = janela(tmp_path / "dados"); fechar((w, 0)); a = feito(tmp_path, "a", t); r = tmp_path / "r.pdf"; r.write_bytes(b"nada"); monkeypatch.setattr(QMessageBox, "warning", lambda *_: None); monkeypatch.setattr(QMessageBox, "exec", lambda *_: 0)
    monkeypatch.setattr(jc.DialogoComparar, "exec", lambda s: (s.escolher(0, a.resolve()), s.escolher(1, r.resolve()), 1)[2]); w.comparar_dois(); assert nomes(w) == ["a"] and w._comparacao() is None


def test_mesmo_nome_mostra_a_pasta(app, tmp_path, fechar):
    w = janela(tmp_path / "dados"); fechar((w, 0)); (tmp_path / "v1").mkdir(); (tmp_path / "v2").mkdir()
    for v in ("v1", "v2"): w.abrir_arquivo(str(feito(tmp_path / v, "c", t)))
    d = jc.DialogoComparar(w); assert [d.caixas[0].itemText(k) for k in range(2)] == ["c.pdf (v1)", "c.pdf (v2)"]


def test_a_lista_pode_ser_escondida_e_isso_fica(app, tmp_path, fechar):
    w, c = fechar(abrir(tmp_path, [t], [t + " fim"])); w.b_dif_lista.click(); assert not w.painel_dif.isVisible() and w.faixa_comparar.isVisible() and w.sessao.config["lista_diferencas"] is False; w._andar_diferenca(1); assert w.t_dif.text() == "1 de 1"; w._lista_diferencas(); assert w.painel_dif.isVisible()
    w.resize(860, 800); esperar(30); assert not w.painel_dif.isVisible() and not w.b_dif_lista.isEnabled(); w.resize(1200, 800); esperar(30); assert w.painel_dif.isVisible()


def test_cabecalho_diz_em_quantas_paginas(app, tmp_path, fechar):
    com = lambda v: [(lambda x: lambda p: (p.insert_text((60, 40), f'Contrato versão {v}'), p.insert_textbox((60, 120, 540, 700), x, fontsize=10)))(x) for x in varias(4)]
    w, c = fechar(abrir(tmp_path, com(1), com(2))); assert [x.titulo() for x in c.itens] == ['Página 1 e em mais 3 páginas']


def test_texto_do_pdf_nao_vira_formatacao(app, tmp_path, fechar): w, c = fechar(abrir(tmp_path, [t], [t + " <img src=x>"])); assert "<img" not in w.lista_dif.item(0).toolTip()


# ------------------------------------------------------------ o que a revisão achou
def test_trocar_de_modo_durante_a_conta_usa_as_paginas_de_agora(app, tmp_path, fechar):
    """A lista de antes ainda está na tela, com os pares de páginas de antes da edição."""
    from dataclasses import replace
    p = varias(8); w, c = fechar(abrir(tmp_path, p, p)); g = w.guias[1]; e = g.aba.estado
    g.aba.aplicar(replace(e, pags=e.pags[3:]), None); c.comecar(); assert c._lendo; w.b_visual.click(); assert ate(lambda: c.pronta and not c.trabalhando, 20)
    assert [(x.tipo, x.pag_a, x.pag_b) for x in c.itens] == [("pagina", k, None) for k in range(3)] and c.palavras.pares[3:] == [(k + 3, k) for k in range(5)]


def test_palavras_na_tela_nao_mudam_de_pagina_sozinhas(app, tmp_path, fechar):
    from dataclasses import replace
    p = varias(6); w, c = fechar(abrir(tmp_path, p, [*p[:5], p[5] + " novissima"])); m = c.palavras.mudancas[0]; assert m.entrou[0].pag == 5
    g = w.guias[1]; e = g.aba.estado; g.aba.aplicar(replace(e, pags=e.pags[1:]), None); c.comecar(); velho = c.palavras; assert ate(lambda: c.palavras is not velho)
    assert m.entrou[0].pag == 5 and next(x for x in c.itens if "novissima" in x.texto_b).pag_b == 4


def test_reconhecer_texto_refaz_a_comparacao(app, tmp_path, fechar):
    w, c = fechar(abrir(tmp_path, [t], [t])); n = c.rodada; w._ocr_acabou(w.guias[0].aba, 1, ""); assert c._relogio.isActive() and ate(lambda: c.rodada > n and c.pronta and not c.trabalhando)


def test_erro_ao_pintar_nao_prende_a_conta(app, tmp_path, fechar, monkeypatch):
    from editor import pdfio
    w, c = fechar(abrir(tmp_path, [t], [t])); g = w.guias[1]; pag = g.aba.estado.pags[0]
    g.aba.aplicar(g.aba.estado.com_objs(pag.uid, [{"id": "q", "t": "forma", "forma": "retangulo", "x": 300, "y": 500, "w": 80, "h": 50, "rot": 0, "esp": 3, "cor": "#aa0000", "opac": 1}]), {pag.uid})
    def quebra(*_): raise MemoryError
    import sys; monkeypatch.setattr(pdfio, "sobrepor", quebra); monkeypatch.setattr(sys, "excepthook", lambda *_: None); w.b_visual.click()
    assert ate(lambda: c.pronta and not c.trabalhando, 10) and c.falhas == 1 and "1 página não pôde ser lida" in w.nota_dif.text()


def test_dois_sem_texto_nao_diz_que_nada_mudou(app, tmp_path, fechar):
    des = lambda p: p.draw_rect(pymupdf.Rect(50, 50, 90, 90), fill=(1, 0, 0)); w, c = fechar(abrir(tmp_path, [des], [des])); assert w.t_comparar.text() == "Nenhum dos dois PDFs tem texto."


def test_so_entrou_nao_mostra_zero(app, tmp_path, fechar): w, c = fechar(abrir(tmp_path, [t], [t + " fim mesmo"])); assert w.t_comparar.text() == "1 diferença: 2 palavras entraram"


def test_pagina_so_na_primeira_diferenca_dela(app, tmp_path, fechar):
    p = varias(2); s = p[0].split(); s[5], s[60] = "UM", "DOIS"; r = p[1].split(); r[20] = "TRES"; w, c = fechar(abrir(tmp_path, p, [" ".join(s), " ".join(r)]))
    assert [w.lista_dif.item(k).data(jc.TITULO) for k in range(3)] == ["Página 1", None, "Página 2"] and all("Página" in w.lista_dif.item(k).data(Qt.AccessibleTextRole) for k in range(3))


@pytest.mark.parametrize("na_tela", (0, 1))
def test_antes_e_a_aba_da_esquerda(app, tmp_path, fechar, na_tela):
    """Quem abre a versão antiga e depois a nova está com a nova na tela, e ela não pode virar o "antes"."""
    w = janela(tmp_path / "dados"); fechar((w, 0))
    for n, t in (("v1", "prazo de 30 dias"), ("v2", "prazo de 35 dias")): w.abrir_arquivo(str(feito(tmp_path, n, t))); esperar(60)
    w.abas.setCurrentIndex(na_tela); assert [x.nome for x in jc.DialogoComparar(w).escolhidos()] == ["v1.pdf", "v2.pdf"]
    m = QMenu(w); w._itens_aba(m, w.guias[1 - na_tela]); next(a for a in m.actions() if a.text() == "Comparar com a aba atual").trigger()
    c = w._comparacao(); assert ate(lambda: c.pronta) and [g.nome for g in c.par.guias] == ["v1.pdf", "v2.pdf"] and textos(c) == [("30", "35")]; w.close()
