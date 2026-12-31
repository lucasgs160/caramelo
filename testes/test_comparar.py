"""Comparar dois PDFs. O risco é dizer que nada mudou quando mudou, ou apontar o que não mudou."""
import random

import pymupdf, pytest
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from editor import comparar as c
from editor.sessao import Aba

FRASE = "O prazo de entrega do trabalho é de dez dias úteis, contados da data em que o contrato foi assinado pelas partes".split()


def feito(tmp, nome, *paginas, tam=(600, 800), fonte=11, topo=100, larg=60):
    """Cada página: um texto (quebrado em linhas de `larg` letras), uma lista de linhas ou uma função que desenha."""
    import textwrap
    d = pymupdf.open()
    for x in paginas:
        p = d.new_page(width=tam[0], height=tam[1])
        if callable(x): x(p); continue
        for k, l in enumerate(textwrap.wrap(x, larg) if isinstance(x, str) else x): p.insert_text((60, topo + k * 16), l, fontsize=fonte)
    f = tmp / f"{nome}.pdf"; d.save(str(f)); d.close(); return f


def ler(tmp, f):
    a = Aba.nova(tmp / "abas", f, None)
    return a, [c.palavras_da_pagina(a.acervo._letras_soltas(g), g, n) + c.palavras_soltas(a, a.estado, g, n) for n, g in enumerate(a.estado.pags)]


def comparar(tmp, a, b, **k):
    return c.comparar_palavras(ler(tmp, feito(tmp, "a", *a, **k))[1], ler(tmp, feito(tmp, "b", *b, **k))[1])


pares = lambda r: [(m.texto_a, m.texto_b) for m in r.mudancas]
t = " ".join(FRASE)
varias = lambda n, s=1: [" ".join(random.Random(s * 1000 + i).choices([f"palavra{k}" for k in range(400)], k=150)) for i in range(n)]


# ================================================================ palavras
def test_iguais_nao_tem_mudanca(tmp_path):
    r = comparar(tmp_path, [t, t], [t, t]); assert r.mudancas == [] and r.pares == [(0, 0), (1, 1)] and r.parecidos == 1 and (r.sairam, r.entraram) == (0, 0)


@pytest.mark.parametrize("de, para, espera", [
    ("dez dias", "vinte dias", [("dez", "vinte")]), ("foi assinado", "assinado", [("foi", "")]), ("assinado pelas", "assinado hoje pelas", [("", "hoje")]),
    ("úteis,", "úteis.", [("úteis,", "úteis.")]), ("trabalho", "Trabalho", [("trabalho", "Trabalho")]), ("é de", "e de", [("é", "e")])])
def test_palavra_trocada_tirada_ou_posta(tmp_path, de, para, espera):
    r = comparar(tmp_path, [t], [t.replace(de, para)]); assert pares(r) == espera; m = r.mudancas[0]; assert m.lugar_a and m.lugar_b and m.lugar_a[0] == m.lugar_b[0] == 0


def test_o_lugar_marcado_e_o_da_palavra(tmp_path):
    f = feito(tmp_path, "a", t); r = c.comparar_palavras(ler(tmp_path, f)[1], ler(tmp_path, feito(tmp_path, "b", t.replace("contrato", "acordo")))[1])
    q = r.mudancas[0].saiu[0].quads[0]; d = pymupdf.open(str(f)); w = next(w for w in d[0].get_text("words") if w[4] == "contrato")
    assert abs(q[0] - w[0]) < 1 and abs(q[2] - w[2]) < 1 and w[1] - 1 < (q[1] + q[5]) / 2 < w[3] + 1


def test_outra_quebra_de_linha_e_de_pagina_nao_e_mudanca(tmp_path):
    longo = " ".join([t] * 8)
    assert pares(c.comparar_palavras(ler(tmp_path, feito(tmp_path, "a", longo, larg=60))[1], ler(tmp_path, feito(tmp_path, "b", longo, larg=43))[1])) == []
    m = longo.split(); r = comparar(tmp_path, [" ".join(m[:100]), " ".join(m[100:])], [" ".join(m[:60]), " ".join(m[60:])]); assert pares(r) == []


@pytest.mark.parametrize("a, b, muda", [
    (["o anda-", "mento da obra"], ["o andamento da obra"], 0), (["um guarda-", "chuva preto"], ["um guarda-chuva", "preto"], 0), (["veja site.com/", "pagina agora"], ["veja site.com/pagina", "agora"], 0),
    (["foi anti-inflamatório ontem"], ["foi antiinflamatório ontem"], 1), (["saldo de -5 reais"], ["saldo de 5 reais"], 1), (["fica a baixo"], ["fica abaixo"], 1), (["o anda-", "mento da obra"], ["o andamentos da obra"], 1)])
def test_hifen_no_fim_da_linha(tmp_path, a, b, muda):
    assert len(comparar(tmp_path, [a], [b]).mudancas) == muda


def test_mudancas_perto_viram_uma_e_as_palavras_iguais_nao_sao_marcadas(tmp_path):
    r = comparar(tmp_path, [t], [t.replace("dez dias úteis", "vinte dias corridos")]); assert pares(r) == [("dez dias úteis,", "vinte dias corridos,")]
    m = r.mudancas[0]; assert [p.texto for p in m.saiu] == ["dez", "úteis,"] and [p.texto for p in m.entrou] == ["vinte", "corridos,"] and (r.sairam, r.entraram) == (2, 2)


def test_trecho_reescrito_nao_e_picado_por_coincidencias(tmp_path):
    a, b = "um dois três quatro cinco seis de sete oito nove dez onze doze", "alfa beta gama delta épsilon zeta de eta teta iota capa lambda mi"
    r = comparar(tmp_path, [t + " " + a + " " + t], [t + " " + b + " " + t]); assert pares(r) == [(a, b)]


def test_pagina_posta_e_pagina_tirada(tmp_path):
    p = varias(6); nova = " ".join(FRASE); r = comparar(tmp_path, p, [p[0], nova, *p[1:4], p[5]])
    assert r.pares == [(0, 0), (None, 1), (1, 2), (2, 3), (3, 4), (4, None), (5, 5)] and [(bool(m.saiu), bool(m.entrou)) for m in r.mudancas] == [(False, True), (True, False)]


def test_pagina_toda_reescrita_continua_par(tmp_path):
    p, q = varias(3), varias(3, 2); assert comparar(tmp_path, p, [p[0], q[1], p[2]]).pares == [(0, 0), (1, 1), (2, 2)]


def test_cabecalho_e_numero_de_pagina_nao_contam_por_pagina(tmp_path):
    """Com uma página a mais, todos os números andam: nada disso é mudança."""
    p = varias(8)
    def com(cab, ps, de=1):
        def des(i, x):
            def f(pg):
                pg.insert_text((60, 40), f"{cab}", fontsize=9); pg.insert_text((300, 780), f"Página {i + de} de 40", fontsize=9)
                for k in range(0, len(x.split()), 8): pg.insert_text((60, 100 + k * 2), " ".join(x.split()[k:k + 8]), fontsize=9)
            return f
        return [des(i, x) for i, x in enumerate(ps)]
    assert pares(comparar(tmp_path, com("Contrato versão 1", p), com("Contrato versão 1", p, 5))) == []
    r = comparar(tmp_path, com("Contrato versão 1", p), com("Contrato versão 1", [*p[:3], t, *p[3:]])); assert pares(r) == [("", t)]
    r = comparar(tmp_path, com("Contrato versão 1", p), com("Contrato versão 2", p)); assert pares(r) == [("1", "2")] and r.mudancas[0].paginas == 8
    r = comparar(tmp_path, com("Contrato versão 1", p), com("Contrato versão 1", p[:2])); assert all("Página" not in x + y and "Contrato" not in x + y for x, y in pares(r)) and r.entraram == 0


def test_valor_na_margem_que_varia_e_comparado(tmp_path):
    """Uma tabela que continua no alto da página não é número de página."""
    p = varias(4); com = lambda vs: [(lambda v, x: lambda pg: (pg.insert_text((60, 50), f"Total {v}"), pg.insert_textbox((60, 120, 540, 700), x, fontsize=10)))(v, x) for v, x in zip(vs, p)]
    assert pares(comparar(tmp_path, com([150, 990, 312, 77]), com([150, 990, 313, 77]))) == [("312", "313")]


def test_sem_espacos_entre_palavras(tmp_path):
    def f(x): return lambda p: p.insert_text((60, 100), x, fontname="japan", fontsize=12)
    r = comparar(tmp_path, [f("今日は天気がいいです")], [f("今日は天気が悪いです")]); assert pares(r) == [("いい", "悪い")] or pares(r) == [("い", "悪")]


def test_pagina_girada_marca_no_lugar(tmp_path):
    def f(x):
        def g(p): p.insert_text((100, 200), x); p.set_rotation(90)
        return g
    r = comparar(tmp_path, [f("valor cem reais")], [f("valor mil reais")]); assert pares(r) == [("cem", "mil")]; assert abs(r.mudancas[0].lugar_a[1].center().y() - 197) < 6


def test_campo_preenchido_e_caixa_de_texto_contam(tmp_path, formulario):
    a, pa = ler(tmp_path, formulario); b, _ = ler(tmp_path, formulario)
    b.acervo._forms.update({"base|nome": "Maria Souza"})
    o = {"id": "x", "t": "texto", "x": 60, "y": 300, "w": 100, "h": 20, "rot": 0, "texto": "Visto  em maio", "tam": 12}; e = b.estado.com_objs(b.estado.pags[1].uid, [o])
    pb = [c.palavras_da_pagina(b.acervo._letras_soltas(g), g, n) + c.palavras_soltas(b, e, g, n) for n, g in enumerate(e.pags)]
    r = c.comparar_palavras(pa, pb); assert [m.texto_b for m in r.mudancas] in (["Maria Souza", "Visto em maio"], ["Maria Souza Visto em maio"]) and r.sairam == 0


def test_vazios_nao_quebram(tmp_path):
    vazia = lambda p: None
    assert comparar(tmp_path, [vazia], [vazia]).pares == [(0, 0)]; r = comparar(tmp_path, [vazia], [t]); assert pares(r) == [("", t)] and r.mudancas[0].lugar_a is None and r.pares == [(0, 0)]
    r = comparar(tmp_path, [t], [vazia, vazia]); assert pares(r) == [(t, "")]


def test_alinhar_bate_com_o_metodo_lento():
    """Aplicar as mudanças achadas em `a` tem de dar `b`, sempre, e o grande tem de achar quase o mesmo que o lento."""
    import difflib
    for s in range(60):
        g = random.Random(s); a = [g.randrange(40 if s % 2 else 5000) for _ in range(g.randrange(0, 700))]; b = list(a)
        for _ in range(g.randrange(0, 25)):
            k = g.randrange(len(b) + 1); b[k:k + g.randrange(0, 9)] = [g.randrange(5000) for _ in range(g.randrange(0, 9))]
        r = c.alinhar(a, b); i = j = 0
        for x, y, n in r: assert x >= i and y >= j and n > 0 and a[x:x + n] == b[y:y + n]; i, j = x + n, y + n
        assert i <= len(a) and j <= len(b); m = sum(x[2] for x in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()); assert sum(x[2] for x in r) >= .97 * m - 2


def test_mapa_leva_ao_mesmo_trecho_e_volta(tmp_path):
    p = varias(6); r = comparar(tmp_path, p, [p[0], t, *p[1:]]); f = lambda x, v=False: c.corresponder(r.mapa, x, v)
    assert abs(f(3.1) - 4.1) < .05 and abs(f(4.1, True) - 3.1) < .05 and f(0) == 0 and f(6) == 7 and abs(f(.1) - .1) < .05 and 1 <= f(1.3, True) + .2 < 1.4
    xs = [f(k / 20) for k in range(121)]; assert xs == sorted(xs)


# ================================================================ aparência
def folha(f=None, w=600, h=800, e=c.ESCALA):
    i = QImage(round(w * e), round(h * e), QImage.Format_RGB32); i.fill(Qt.white); p = QPainter(i); p.setRenderHint(QPainter.Antialiasing); p.scale(e, e)
    if f: f(p)
    p.end(); return i


quadro = lambda x, y, w=40, h=30, cor="#336699": lambda p: p.fillRect(QRectF(x, y, w, h), QColor(cor))


def test_area_que_mudou():
    base = quadro(50, 50); assert c.areas_diferentes(folha(base), folha(base)) == [] == c.areas_diferentes(folha(), folha())
    r, = c.areas_diferentes(folha(base), folha(lambda p: (base(p), quadro(300, 400)(p)))); assert all(abs(x - y) < 1 for x, y in zip(r.getRect(), (300, 400, 40, 30)))
    assert len(c.areas_diferentes(folha(base), folha(lambda p: (base(p), quadro(300, 400)(p), quadro(100, 600)(p))))) == 2


def test_so_a_cor_tambem_e_mudanca(): assert len(c.areas_diferentes(folha(quadro(50, 50, cor="#c00000")), folha(quadro(50, 50, cor="#0000c0")))) == 1


def test_meio_ponto_de_deslocamento_nao_conta_e_dois_contam():
    assert c.areas_diferentes(folha(quadro(50, 50)), folha(quadro(50.4, 50.3))) == [] and c.areas_diferentes(folha(quadro(50, 50)), folha(quadro(52, 50)))


def test_ponto_e_virgula_se_distinguem(tmp_path):
    from editor.pdfio import compor
    ims = []
    for n, x in (("a", "Valor: 1.000 reais"), ("b", "Valor: 1,000 reais")):
        a, _ = ler(tmp_path, feito(tmp_path, n, [x], fonte=10)); ims.append(compor(a.acervo, a.estado, 0, c.ESCALA, a.imagens, "tela"))
    assert len(c.areas_diferentes(*ims)) == 1


def test_folhas_de_tamanhos_diferentes(): r = c.areas_diferentes(folha(quadro(50, 50)), folha(lambda p: (quadro(50, 50)(p), quadro(100, 850)(p)), h=900)); assert len(r) == 1 and r[0].top() > 800


def test_mudanca_demais_vira_uma_area_so():
    r = c.areas_diferentes(folha(), folha(lambda p: [quadro(20 + 90 * (k % 6), 20 + 90 * (k // 6), 20, 20)(p) for k in range(30)])); assert len(r) == 1 and r[0].width() > 400


def test_paginas_sem_texto_se_acham_pela_aparencia(tmp_path):
    ims = [folha(quadro(50 + 100 * k, 80 + 120 * k, 200, 200), e=.2) for k in range(4)]; m = lambda ks: {n: c.resumo_da_pagina(ims[k]) for n, k in enumerate(ks)}
    r = c.emparelhar([[]] * 4, [[]] * 3, [], [], [], lambda x, y: c.parecidas(m(range(4)), m([0, 2, 3]))); assert r == [(0, 0), (1, None), (2, 1), (3, 2)]


def test_area_volta_para_a_pagina_sem_giro():
    from editor.modelo import Pag
    r = c.na_pagina(Pag("u", "base", 0, 600, 800, 90), QRectF(790, 0, 10, 10)); assert (round(r.x()), round(r.y())) == (0, 0)


def test_poster_cabe_na_memoria():
    assert c.escala_para((595, 842), (595, 842)) == c.ESCALA and 14400 ** 2 * c.escala_para((14400, 14400), (595, 842)) ** 2 <= c.MAX_PONTOS * 1.01


def test_numero_enorme_na_margem_nao_quebra():
    P = lambda s, n: [c.Palavra(s, s, n, [[50, 20, 90, 20, 50, 30, 90, 30]], .03, True)]
    x = [P("9" * 5000, n) for n in range(4)]; assert c.comparar_palavras(x, x).mudancas == []
