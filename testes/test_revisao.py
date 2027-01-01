"""Defeitos achados na revisão de dezembro de 2026: cada teste reproduz um deles."""
import io, json, os
from datetime import date
from dataclasses import replace
import pymupdf, pytest
from PIL import Image
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox
from editor import anonimizar as A, campos as K, campos_pdf as KP, dialogos as D, fixos as X, imagem as I, impressao as P, vista as V
from editor.pdfio import SenhaNecessaria, compor
from editor.sessao import PADRAO, Aba, Sessao
from test_anonimizar import anon, salvar, tudo
from test_tela import esperar, j, objs  # noqa: F401

CIFRA = {"encryption": pymupdf.PDF_ENCRYPT_AES_256}
def campo(tipo, nome, y=300, **k): return K.novo(tipo, nome, {"x": 100, "y": y, "w": 150, "h": 20}, **k)
def folha(n=1):
    d = pymupdf.open()
    for i in range(n): d.new_page(width=600, height=800).insert_text((100, 200), f"pagina {i + 1}", fontsize=14)
    return d
def raiz(tmp_path): r = tmp_path / "abas"; r.mkdir(exist_ok=True); return r

# ---------------------------------------------------------------- 1. PDF juntado com senha
def com_protegido(tmp_path, base=None):
    b, s = tmp_path / "b.pdf", tmp_path / "Laudo.pdf"; folha(2).save(b, **({**CIFRA, "user_pw": base, "owner_pw": base} if base else {})); folha().save(s, **CIFRA, user_pw="xyz", owner_pw="xyz")
    a = Aba.nova(raiz(tmp_path), b, base); a.aplicar(a.estado.com_pags(a.estado.pags + tuple(a.inserir_pdf(s, "xyz")))); a.fechar(False); return a

@pytest.mark.parametrize("base", [None, "abc"])
def test_reabre_com_pdf_protegido_juntado(app, tmp_path, base):
    a = com_protegido(tmp_path, base); certas = {**({"base": base} if base else {})}
    with pytest.raises(SenhaNecessaria) as x: Aba.restaurar(a.pasta, certas)
    assert x.value.src != "base" and x.value.nome == "Laudo.pdf"
    b = Aba.restaurar(a.pasta, {**certas, x.value.src: "xyz"}); assert b.estado == a.estado and b.sujo and b.acervo.senhas["base"] == base
    b.salvar(tmp_path / "s.pdf"); d = pymupdf.open(tmp_path / "s.pdf"); assert bool(d.needs_pass) == bool(base) and (not base or d.authenticate(base)) and d.page_count == 3; b.fechar(True)

def test_janela_pede_a_senha_do_juntado(app, tmp_path, monkeypatch):
    import editor.janela as jan; a = com_protegido(tmp_path); s = Sessao(tmp_path); s.salvar_abas([a.pasta.name], 0); fila, textos = ["errada", "xyz"], []
    monkeypatch.setattr(QInputDialog, "getText", lambda *k: (textos.append(k[2]), (fila.pop(0), True))[1]); w = jan.Janela(s); w.restaurar_sessao()
    assert w.vista and len(w.aba.estado.pags) == 3 and "Laudo.pdf" in textos[0] and "incorreta" not in textos[0] and "incorreta" in textos[1] and not fila; w.close()

def test_pdf_juntado_e_desfeito_nao_pede_senha(app, tmp_path):
    a = com_protegido(tmp_path); b = Aba.restaurar(a.pasta, {next(k for k in a.nomes): "xyz"}); b.aplicar(b.estado.com_pags(b.estado.pags[:2])); b.fechar(False)
    c = Aba.restaurar(a.pasta); assert len(c.estado.pags) == 2; c.fechar(True)

# ---------------------------------------------------------------- 2 e 11. comentários e campos sob a tarja
R = pymupdf.Rect(100, 300, 500, 320); FRASE = "FULANO SECRETO DA SILVA"
def anotada(tipo, texto=FRASE):
    d = folha(); p = d[0]
    if tipo == "campo":
        w = pymupdf.Widget(); w.field_type, w.field_name, w.rect, w.field_value, w.text_fontsize = 7, "n", R, texto, 12; p.add_widget(w); return d
    an = {"grifo": p.add_highlight_annot, "quadro": p.add_rect_annot, "carimbo": p.add_stamp_annot, "caixa": lambda r: p.add_freetext_annot(r, texto)}[tipo](R)
    an.set_info(content=texto); an.update(); return d

@pytest.mark.parametrize("tipo", ["campo", "grifo", "quadro", "carimbo", "caixa"])
@pytest.mark.parametrize("larg", [10, 38, 200])
def test_tarja_estreita_leva_o_comentario_inteiro(app, tmp_path, tipo, larg):
    d = anotada(tipo); p = d[0]; r = pymupdf.Rect(next(iter(p.annots() if tipo != "campo" else p.widgets())).rect); p = None; s = salvar(tmp_path, d, [anon(1, r.x0 + 10, r.y0 - 2, larg, r.height + 4)])
    assert b"SECRETO" not in tudo(s); d = pymupdf.open(s); assert not list(d[0].annots()) and not list(d[0].widgets()) and "pagina 1" in d[0].get_text()

def test_comentario_vizinho_fica(app, tmp_path):
    s = salvar(tmp_path, anotada("grifo"), [anon(1, 110, 322, 60, 14)]); assert b"SECRETO" in tudo(s)  # linha de baixo
    d = folha(); p = d[0]; an = p.add_highlight_annot([pymupdf.Rect(300, 300, 500, 315), pymupdf.Rect(100, 318, 200, 333)]); an.set_info(content=FRASE); an.update()
    s = salvar(tmp_path, d, [anon(1, 105, 300, 100, 14)]); assert b"SECRETO" in tudo(s)  # dentro do retângulo geral, mas fora dos trechos grifados

def test_resposta_ao_comentario_sai_junto(app, tmp_path):
    d = anotada("grifo", "pergunta"); p = d[0]; pai = next(p.annots()).xref; an = p.add_text_annot((400, 600), "RESPOSTA SECRETO"); x = an.xref; d.xref_set_key(x, "IRT", f"{pai} 0 R")
    s = salvar(tmp_path, d, [anon(1, 110, 298, 30, 24)]); assert b"SECRETO" not in tudo(s)

def test_comentario_do_app_sob_a_tarja(app, tmp_path):
    g = {"id": "g", "t": "grifo", "cor": "#ffe45c", "opac": 1, "rot": 0, "nota": FRASE, "quads": [[100, 300, 500, 300, 100, 320, 500, 320]]}
    s = salvar(tmp_path, folha(), [anon(1, 110, 298, 38, 24)], [g]); assert b"SECRETO" not in tudo(s) and len(list(pymupdf.open(s)[0].annots())) == 1

def test_aviso_de_repeticao_le_comentarios_e_campos(app, tmp_path):
    d = folha(3); d[0].insert_text((100, 300), "FULANO SECRETO", fontsize=12); d[0].add_text_annot((400, 600), "é o Fulano Secreto"); d[2].add_text_annot((100, 300), "FULANO SECRETO")
    w = pymupdf.Widget(); w.field_type, w.field_name, w.rect, w.field_value = 7, "n", R, "FULANO SECRETO"; d[1].add_widget(w); c = tmp_path / "r.pdf"; d.save(c); a = Aba.nova(raiz(tmp_path), c)
    a.somar_objs(a.estado.pags[0].uid, [anon(1, 98, 288, 120, 16)]); assert A.repeticoes(a.acervo, a.estado) == ({"FULANO SECRETO": ["1 (comentário)", 2, "3 (comentário)"]}, True); a.fechar(True)

@pytest.mark.parametrize("giro", [0, 90])
def test_aviso_de_repeticao_le_a_parte_cortada(app, tmp_path, giro):
    d = folha(4)
    for i in (0, 1): d[i].insert_text((100, 40), "Fulano Secreto", fontsize=12)
    d[0].insert_text((100, 300), "FULANO SECRETO", fontsize=12); d[3].insert_text((100, 40), "outra coisa")
    for i in (0, 1, 3): d[i].set_cropbox((0, 80, 600, 800)); d[i].set_rotation(giro)
    c = tmp_path / "r.pdf"; d.save(c); a = Aba.nova(raiz(tmp_path), c); assert [a.acervo.cortada(p) for p in a.estado.pags] == [True, True, False, True]
    a.somar_objs(a.estado.pags[0].uid, [anon(1, 98, 208, 120, 16)]); assert A.repeticoes(a.acervo, a.estado) == ({"FULANO SECRETO": ["1 (parte cortada)", "2 (parte cortada)"]}, True); a.fechar(True)

# ---------------------------------------------------------------- 3. respostas com sinais
def test_respostas_com_sinais_nao_se_confundem(app, tmp_path):
    sangue = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]; assert len(set(map(K.estado_pdf, sangue))) == 8 and K.estado_pdf("A+") == "A_mais" and K.estado_pdf("Pós-graduação") == "Pos_graduacao"
    assert len(set(K.estados_pdf(["Sim", "Sim!", "sim", "Sim?", "Off"]).values())) == 5 and "Off" not in K.estados_pdf(["Off"]).values()
    c, s = tmp_path / "g.pdf", tmp_path / "g2.pdf"; folha().save(c); a = Aba.nova(raiz(tmp_path), c); ops = [campo("opcao", "Tipo", 300 + 30 * i, liga=x, valor="A-") for i, x in enumerate([*sangue, "A -"])]
    a.somar_objs(a.estado.pags[0].uid, [*ops, campo("texto", "Obs", 650, cond={"campo": "Tipo", "valor": "A-"})]); a.salvar(s); a.fechar(True); d = pymupdf.open(s); p = d[0]; ws = [w for w in p.widgets() if w.field_name == "Tipo"]
    assert len({w.on_state() for w in ws}) == 9 and [d.xref_get_key(w.xref, "AS")[1] != "/Off" for w in ws] == [x == "A-" for x in [*sangue, "A -"]]
    assert "A_menos" in "".join(d.xref_object(x) for x in range(1, d.xref_length()) if "JavaScript" in d.xref_object(x)); d.close()
    a = Aba.nova(raiz(tmp_path), s); assert {o["valor"] for o in objs_da(a) if o["tipo"] == "opcao"} == {"A-"}; a.fechar(True)

def objs_da(a): return a.estado.da_pagina(a.estado.pags[0].uid)

# ---------------------------------------------------------------- 4. contas com ponto de milhar
def conta(app, tmp_path, valores, no_total=2, **k):
    c = tmp_path / "c.pdf"; folha().save(c); a = Aba.nova(raiz(tmp_path), c); a.somar_objs(a.estado.pags[0].uid, [*(campo("texto", n, 300 + 30 * i, **k) for i, n in enumerate(valores)),
        campo("texto", "Total", 600, formato="numero", casas=no_total, calc={"op": "SUM", "campos": list(valores)})]); e = a.estado
    for n, v in valores.items(): e = K.preencher(e, n, v)
    a.aplicar(e); return a, K.valores(e)["Total"]

def test_ponto_de_milhar_em_campo_livre(app, tmp_path):
    assert K.ler_numero("1.234") == 1234 and K.ler_numero("0.500") == .5 and K.ler_numero("1.234.567,8") == 1234567.8 and K.ler_numero("12.34") == 12.34
    a, t = conta(app, tmp_path, {"x": "1.234", "y": "R$ 2.000,50", "z": "3"}); assert t == "3237.50"; a.fechar(True)
    a, t = conta(app, tmp_path, {"x": "1.234", "y": "2.000"}, 3, formato="numero", casas=3); assert t == "3.234"; a.fechar(True)  # com formato, o guardado é o decimal interno

@pytest.mark.parametrize("formato,total", [("", "3234.000"), ("numero", "3.234")])
def test_conta_igual_em_outro_leitor(app, formato, total):
    """Como no Acrobat: `value` de um texto que parece número já vem convertido, e `valueAsString` é o que foi escrito."""
    from PySide6.QtQml import QJSEngine
    js = KP.acoes_do_campo(campo("texto", "Total", formato="numero", casas=3, calc={"op": "SUM", "campos": ["x", "y"]}), () if formato else ("x", "y"))["C"]
    motor = QJSEngine(); r = motor.evaluate('var w={x:"1.234",y:"2.000"},event={};function getField(n){var s=w[n];return {value:s!==""&&!isNaN(s)?Number(s):s,valueAsString:s};}(function(){%s}).call({getField:getField});event.value' % js)
    assert not r.isError() and r.toString() == total

def test_conta_no_motor_do_mupdf(app, tmp_path):
    a, _ = conta(app, tmp_path, {"x": "1.234", "y": "2.000,50"}, 2); s = tmp_path / "s.pdf"; a.salvar(s); a.fechar(True); d = pymupdf.open(s); mu = pymupdf.mupdf
    P_ = pymupdf._as_pdf_document(d); mu.pdf_enable_js(P_); p = d[0]; x = next(w.xref for w in p.widgets() if w.field_name == "Total"); d.xref_set_key(x, "V", "()"); mu.pdf_calculate_form(P_); assert d.xref_get_key(x, "V")[1] == "3234.50"

# ---------------------------------------------------------------- 5 e 6. memória
def test_impressao_nao_guarda_o_documento(app, tmp_path):
    c = tmp_path / "p.pdf"; d = pymupdf.open(); [d.new_page() for _ in range(20)]; d.save(c); a = Aba.nova(raiz(tmp_path), c); f = P.Paginas(a)
    for i in range(20): f(i, 300 / 72); assert sum(x.sizeInBytes() for x in f._cache.values()) <= P.Paginas.MEMORIA
    assert f(19, 300 / 72) is f(19, 300 / 72); f.MEMORIA = 1; assert not f(0, 1).isNull() and len(f._cache) == 1; a.fechar(True)

def test_limite_das_paginas_guardadas(j, monkeypatch):
    v = j.vista; monkeypatch.setattr(V, "MEMORIA", 5e6); img = QImage(500, 500, QImage.Format_RGB888); img.fill(QColor("white")); v._cache.clear(); v._bytes = 0
    for k in [*range(40), 39, 39]: v._chegou(("pag", k, 0, 0, 0, 0, v.aba.acervo.versao), img); assert v._bytes == sum(map(V._peso, v._cache.values())) <= 5e6
    assert len(v._cache) == 5

# ---------------------------------------------------------------- 7. numeração
def test_numerar_depois_de_excluir_a_pagina_inicial(j):
    a = j.aba; a.aplicar(replace(a.estado, fixos={"num": {**X.NUM, "da": 3}})); a.aplicar(a.estado.com_pags(a.estado.pags[:1])); d = D.DialogoNumeros(a, 0, j); assert not d.previa.pixmap().isNull(); d._aplicar(); assert d.fixos["num"]["da"] == 1

# ---------------------------------------------------------------- 8 e 9. CNPJ e datas
def test_cnpj_com_letras(app):
    n = lambda t: K.normalizar({"formato": "cnpj"}, t); assert n("12abc34501de35") == ("12.ABC.345/01DE-35", "") and n("12.ABC.345/01DE-36")[1] and n("11222333000181") == ("11.222.333/0001-81", "") and n("11222333000182")[1] and n("1")[1] and n("AAAAAAAAAAAAAA")[1]
    assert K.mascara("cnpj", "12ab") == "12.AB" and K.mascara("cpf", "12ab3") == "123"

def test_cnpj_com_letras_em_outro_leitor(app, tmp_path):
    c, s = tmp_path / "c.pdf", tmp_path / "s.pdf"; folha().save(c); a = Aba.nova(raiz(tmp_path), c); a.somar_objs(a.estado.pags[0].uid, [campo("texto", "CNPJ", formato="cnpj")]); a.salvar(s); a.fechar(True)
    d = pymupdf.open(s); mu = pymupdf.mupdf; P_ = pymupdf._as_pdf_document(d); mu.pdf_enable_js(P_); p = d[0]; w = next(p.widgets()); mu.pdf_set_text_field_value(w._annot, "12abc34501de35"); assert d.xref_get_key(w.xref, "V")[1] == "12.ABC.345/01DE-35"

def test_ano_com_dois_numeros(app):
    n = lambda t, nome="": K.normalizar({"formato": "data", "nome": nome}, t)[0]; h = date.today(); assert n("05/03/85") == "05/03/1985" and n(f"05/03/{(h.year + 5) % 100:02}") == f"05/03/{h.year + 5}"
    assert n(f"05/03/{(h.year + 5) % 100:02}", "Data de nascimento") == f"05/03/{h.year - 95}" and n("05/03/1930") == "05/03/1930" and n("05/03/10", "Nascimento") == "05/03/2010"

# ---------------------------------------------------------------- 10. dados da foto
def test_foto_nao_leva_dados_ocultos(app, tmp_path):
    from PIL.PngImagePlugin import PngInfo
    im = Image.effect_noise((300, 200), 60).convert("RGB"); e = Image.Exif(); e[0x010F] = "CAMERA-XYZ"; e.get_ifd(0x8825)[2] = (18.0, 55.0, 0.0); t = PngInfo(); t.add_text("Author", "CAMERA-XYZ")
    for nome, k in (("a.jpg", {"exif": e, "comment": b"CAMERA-XYZ", "icc_profile": b"perfil" * 20}), ("p.jpg", {"exif": e, "progressive": True}), ("r.jpg", {"exif": e, "restart_marker_blocks": 4}), ("b.png", {"pnginfo": t, "exif": e})):
        f = tmp_path / nome; im.save(f, **k); assert b"CAMERA-XYZ" in f.read_bytes(); q, b, ext = I.ler_imagem(f); assert b and b"CAMERA-XYZ" not in b and b"Exif" not in b and b"eXIf" not in b
        x, y = Image.open(io.BytesIO(b)), Image.open(f); assert x.tobytes() == y.tobytes() and x.info.get("icc_profile") == y.info.get("icc_profile")
    e[0x0112] = 6; im.save(tmp_path / "g.jpg", exif=e, comment=b"CAMERA-XYZ"); q, b, _ = I.ler_imagem(tmp_path / "g.jpg"); assert b is None and q.width() == 200 and b"CAMERA-XYZ" not in I.codificar(q)[0]
    (tmp_path / "s.jpg").write_bytes((tmp_path / "a.jpg").read_bytes() + b"SOBRA CAMERA-XYZ"); assert b"SOBRA" not in I.ler_imagem(tmp_path / "s.jpg")[1]
    with pytest.raises(ValueError): I.sem_dados(b"\xff\xd8\xff\xe1\x00\x10abc")

# ---------------------------------------------------------------- 12. extrair e dividir sobre um arquivo aberto
def test_extrair_e_dividir_nao_estragam_o_aberto(j, pdf, tmp_path, monkeypatch):
    avisos = []; monkeypatch.setattr(QMessageBox, "warning", lambda *k: avisos.append(k[2])); antes = pdf.read_bytes(); destino = [pdf]; monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *k: (str(destino[0]).upper() if destino[0] == pdf and os.name == "nt" else str(destino[0]), ""))
    j._extrair([0]); assert pdf.read_bytes() == antes and "aberto" in avisos[0]; destino[0] = tmp_path / "sem"; j._extrair([0, 2]); assert pymupdf.open(tmp_path / "sem.pdf").page_count == 2 and len(avisos) == 1
    p = tmp_path / "original - parte 1.pdf"; pymupdf.open(pdf).save(p); j.abrir_arquivo(str(p)); j.abas.setCurrentIndex(0); antes = p.read_bytes(); monkeypatch.setattr(QInputDialog, "getText", lambda *k, **q: ("1", True)); monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *k: str(tmp_path))
    j._dividir(); assert len(avisos) == 2 and p.read_bytes() == antes and not (tmp_path / "original - parte 2.pdf").exists()

# ---------------------------------------------------------------- 13. marca do app malformada
@pytest.mark.parametrize("marca", ["[1]", "3", '"x"', "null", "{}", '{"id":"z","t":"futuro","_ret":[%s]}', '{"id":"z","t":"texto","_ret":[%s]}', '{"id":"z","t":["a"],"_ret":[%s]}', '{"id":"z","t":"anon","x":1,"y":1,"w":9,"h":9,"rot":0,"_ret":[%s]}',
                                   '{"id":"z","t":"forma","forma":"retangulo","x":NaN,"y":1,"w":9,"h":9,"rot":0,"opac":1,"cor":"#000000","fundo":"","esp":1,"_ret":[%s]}', '{"id":"z","t":"grifo","cor":"#ffe45c","quads":[[1,2]],"_ret":[%s]}', '{"id":"z","t":"grifo","_ret":5}'])
def test_marca_malformada_vira_anotacao_comum(app, tmp_path, marca):
    d = folha(); an = d[0].add_rect_annot(pymupdf.Rect(100, 100, 200, 200)); r = d.xref_get_key(an.xref, "Rect")[1].strip("[]").split(); d.xref_set_key(an.xref, "EditorPDF", pymupdf.get_pdf_str(marca.replace("%s", ",".join(r)))); c = tmp_path / "m.pdf"; d.save(c)
    a = Aba.nova(raiz(tmp_path), c); assert not a.estado.objs and len(a.acervo.anotacoes(a.estado.pags[0])) == 1 and not compor(a.acervo, a.estado, 0, 1, a.imagens).isNull(); a.salvar(tmp_path / "s.pdf"); a.fechar(True)

@pytest.mark.parametrize("troca", [{"calc": {"op": "X", "campos": []}}, {"calc": 5}, {"cond": {"valor": ""}}, {"tipo": "outro"}, {"fonte": "Z"}, {"opcoes": 3}])
def test_campo_malformado_vira_campo_comum(app, tmp_path, troca):
    c, s = tmp_path / "c.pdf", tmp_path / "s.pdf"; folha().save(c); a = Aba.nova(raiz(tmp_path), c); a.somar_objs(a.estado.pags[0].uid, [campo("texto", "Nome", valor="Ana")]); a.salvar(s); a.fechar(True)
    d = pymupdf.open(s); x = next(d[0].widgets()).xref; o = json.loads(d.xref_get_key(x, "EditorPDF")[1]); d.xref_set_key(x, "EditorPDF", pymupdf.get_pdf_str(json.dumps({**o, **troca}))); d.save(c)
    a = Aba.nova(raiz(tmp_path), c); assert not a.estado.objs and a.acervo.campos("base")[0]["valor"] == "Ana"; a.fechar(True)

# ---------------------------------------------------------------- 14. registros danificados
def guardada(tmp_path):
    c = tmp_path / "k.pdf"; folha(2).save(c); s = Sessao(tmp_path); a = Aba.nova(s.abas_dir, c); a.somar_objs(a.estado.pags[0].uid, [campo("texto", "Nome", valor="Ana")]); a.fechar(False); s.salvar_abas([a.pasta.name], 0); return s, a

@pytest.mark.parametrize("estrago", ["{", "", "[1]", '{"nome": "k.pdf"}'])
def test_registro_danificado_volta_pela_copia(app, tmp_path, estrago, monkeypatch):
    import editor.janela as jan; s, a = guardada(tmp_path); a.persistir(); (a.pasta / "estado.json").write_text(estrago, "utf-8"); avisos = []; monkeypatch.setattr(QMessageBox, "warning", lambda *k: avisos.append(k[2]))
    w = jan.Janela(s); w.restaurar_sessao(); assert w.aba.estado == a.estado and w.aba.nome == "k.pdf" and len(avisos) == 1 and "anterior" in avisos[0]; w.close()
    b = Aba.restaurar(a.pasta); assert b.estado == a.estado and not b.recuperada; b.fechar(True)

def test_sem_registro_nenhum_volta_o_pdf(app, tmp_path):
    s, a = guardada(tmp_path); [(a.pasta / n).write_text("{", "utf-8") for n in ("estado.json", "estado.ant.json")]; infos, _ = s.abas_salvas(); assert len(infos) == 1 and infos[0]["sujo"]
    b = Aba.restaurar(a.pasta); assert b.recuperada == "pdf" and len(b.estado.pags) == 2 and b.caminho is None and b.sujo; b.fechar(True); assert not Sessao(tmp_path).abas_salvas()[0]

@pytest.mark.parametrize("lixo", ["[1]", "{", "5", '{"recentes": 3, "cores_grifo": [1], "ferramentas": {"a": 1}, "geometria": null, "painel": "x"}'])
def test_configuracao_danificada_volta_ao_padrao(app, tmp_path, lixo):
    [(tmp_path / n).write_text(lixo, "utf-8") for n in ("config.json", "sessao.json")]; s = Sessao(tmp_path); assert {**s.config, "idioma": PADRAO["idioma"]} == PADRAO and s.abas_salvas() == ([], 0)
    (tmp_path / "config.json").write_text('{"escuro": true, "recentes": ["a.pdf"]}', "utf-8"); s = Sessao(tmp_path); assert s.config["escuro"] is True and s.config["recentes"] == ["a.pdf"]; s.config["cores_grifo"].append("x"); assert "x" not in PADRAO["cores_grifo"]
