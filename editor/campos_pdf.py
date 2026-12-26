"""Leva os campos do app para o formato de formulário do PDF, e de volta."""
from __future__ import annotations

import json
import re

from PySide6.QtCore import QRectF

from . import campos, pintura
from .idioma import tr
from .tardio import pymupdf

CHAVE = "EditorPDF"
SCRIPT = "~Caramelo"
# nome do recurso, em normal e negrito, e a fonte padrão que todo leitor de PDF tem
FONTES = {"Arial": (("Helv", "Helvetica"), ("HeBo", "Helvetica-Bold")),
          "Times New Roman": (("TiRo", "Times-Roman"), ("TiBo", "Times-Bold")),
          "Courier New": (("Cour", "Courier"), ("CoBo", "Courier-Bold"))}
LEITURA, OBRIGATORIO, VARIAS_LINHAS = 1, 2, 1 << 12
SEM_DESMARCAR, OPCOES, BOTAO, SUSPENSA, VARIAS = 1 << 14, 1 << 15, 1 << 16, 1 << 17, 1 << 21


def S(t) -> str:
    return pymupdf.get_pdf_str(t)


def js(v) -> str:
    return json.dumps(v)


def rgb(cor: str) -> str:
    return "%.3f %.3f %.3f" % tuple(int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5))


def retangulo(o) -> QRectF:
    """Área exata do campo na página, sem a folga usada nos desenhos."""
    return pintura.giro(o).mapRect(pintura.ret(o))


def variantes(o) -> list[tuple[str, dict]]:
    """Aparências que o PDF precisa guardar: uma, ou marcada e desmarcada."""
    if o["tipo"] in campos.MARCAVEIS:
        sim = True if o["tipo"] == "caixa" else o["liga"]
        return [("sim", {**o, "valor": sim}), ("nao", {**o, "valor": False if o["tipo"] == "caixa" else ""})]
    return [("N", o)]


# ---------------------------------------------------------------- leitura

def valor_gravado(d, x: int, o: dict):
    """Resposta que está no PDF: outro leitor pode ter preenchido depois."""
    if o["tipo"] in campos.MARCAVEIS:
        t, v = d.xref_get_key(x, "AS")
        ligado = t == "name" and v != "/Off"
        return ligado if o["tipo"] == "caixa" else (o["liga"] if ligado else None)
    mu = pymupdf.mupdf
    obj = mu.pdf_load_object(pymupdf._as_pdf_document(d), x)
    v = mu.pdf_dict_get_inheritable(obj, mu.pdf_new_name("V"))
    if mu.pdf_is_array(v):
        lista = [mu.pdf_to_text_string(mu.pdf_array_get(v, i)) for i in range(mu.pdf_array_len(v))]
    else:
        t = mu.pdf_to_text_string(v) if mu.pdf_is_string(v) else ""
        lista = [t] if t else []
    if o["tipo"] == "multi":
        return [t for t in o["opcoes"] if t in lista]
    t = (lista or [""])[0].replace("\r\n", "\n").replace("\r", "\n")
    if o["formato"] in ("numero", "moeda") and t:
        n = campos.numero(t)
        return t if n is None else f"{n:.{o['casas']}f}"
    return t


# ---------------------------------------------------------------- scripts para outros leitores

_CONTA = {"SUM": "r+n[i]", "AVG": "r+n[i]", "PRD": "r*n[i]", "MIN": "Math.min(r,n[i])", "MAX": "Math.max(r,n[i])"}
_SO_DIGITOS = {"cpf": (11, r"/(\d{3})(\d{3})(\d{3})(\d{2})/", "$1.$2.$3-$4"),
               "cep": (8, r"/(\d{5})(\d{3})/", "$1-$2")}


def acoes_do_campo(o, livres=()) -> dict:
    """Tecla (K), formato (F) e conta (C). `livres`: campos sem formato, em que "1.234" é mil e tantos."""
    f, a = o["formato"], {}
    if f in ("numero", "moeda"):
        args = f'{o["casas"]},2,0,0,{js("R$ " if f == "moeda" else "")},true'
        a = {"K": f"AFNumber_Keystroke({args});", "F": f"AFNumber_Format({args});"}
    elif f == "data":
        a = {"K": 'AFDate_KeystrokeEx("dd/mm/yyyy");', "F": 'AFDate_FormatEx("dd/mm/yyyy");'}
    elif f == "cnpj":  # aceita letras nas 12 primeiras posições
        a = {"K": 'if(event.willCommit&&event.value){var d=String(event.value).toUpperCase().replace(/[^0-9A-Z]/g,"");'
                  'var m=/^([0-9A-Z]{2})([0-9A-Z]{3})([0-9A-Z]{3})([0-9A-Z]{4})([0-9]{2})$/.exec(d);'
                  f'if(!m){{app.alert({js(tr("CNPJ: são 14 letras ou números, e os 2 últimos são números."))});}}'
                  'else event.value=m[1]+"."+m[2]+"."+m[3]+"/"+m[4]+"-"+m[5];}'}
    elif f in _SO_DIGITOS:
        n, de, para = _SO_DIGITOS[f]
        a = {"K": 'if(event.willCommit&&event.value){var d=String(event.value).replace(/\\D/g,"");'
                  f'if(d.length!={n}){{app.alert({js(tr("{0}: são {1} números.", campos.FORMATOS[f], n))});}}'
                  f'else event.value=d.replace({de},{js(para)});}}'}
    elif f == "telefone":
        a = {"K": 'if(event.willCommit&&event.value){var d=String(event.value).replace(/\\D/g,"");'
                  'if(d.length==11)event.value=d.replace(/(\\d{2})(\\d{5})(\\d{4})/,"($1) $2-$3");'
                  'else if(d.length==10)event.value=d.replace(/(\\d{2})(\\d{4})(\\d{4})/,"($1) $2-$3");}'}
    if o["calc"] and o["calc"]["campos"]:
        # conta própria: a pronta (AFSimple_Calculate) erra com a vírgula decimal em alguns leitores
        a["C"] = (f'var c={js(o["calc"]["campos"])},l={js([c in livres for c in o["calc"]["campos"]])},n=[],vazio=true;for(var i=0;i<c.length;i++){{'
                  'var f=this.getField(c[i]);if(!f)continue;var v=f.value;'
                  # os leitores entregam "2.000" já como o número 2; o texto escrito está em valueAsString
                  'if(typeof v=="number"&&f.valueAsString!==undefined)v=f.valueAsString;v=String(v).replace(/[R$\\s]/g,"");if(v!="")vazio=false;'
                  'if(v.indexOf(",")>=0)v=v.replace(/\\./g,"").replace(",",".");'
                  'else if(l[i]&&/^-?[1-9][0-9]{0,2}([.][0-9]{3})+$/.test(v))v=v.replace(/\\./g,"");v=parseFloat(v);n.push(isNaN(v)?0:v);}'
                  f'var r=n.length?n[0]:0;for(i=1;i<n.length;i++)r={_CONTA[o["calc"]["op"]]};'
                  + ("if(n.length)r=r/n.length;" if o["calc"]["op"] == "AVG" else "")
                  + f'event.value=vazio?"":r.toFixed({o["casas"]});')
    return a


def script_mostrar(dono: dict, dependentes: list[dict], estados=None) -> str:
    """Mostra ou esconde os dependentes quando `dono` muda. `estados`: nomes internos das respostas dele."""
    if dono["tipo"] in campos.MARCAVEIS:
        s = f'var v=this.getField({js(dono["nome"])}).value;'
    else:
        s = "var v=event.value;"
    s += "var f;"
    for o in dependentes:
        alvo = o["cond"].get("valor", "")
        if dono["tipo"] == "caixa":
            teste = 'v=="Off"' if alvo == "nao" else 'v!="Off"'
        elif dono["tipo"] == "opcao":
            teste = f"v=={js((estados or {}).get(alvo) or campos.estado_pdf(alvo))}" if alvo else 'v!="Off"&&v!=""'
        else:
            teste = f"String(v).toLowerCase()=={js(alvo.lower())}" if alvo else 'String(v)!=""'
        ver = {"sempre": "visible", "tela": "noPrint", "papel": "noView"}[o["imprimir"]]
        s += f'f=this.getField({js(o["nome"])});if(f)f.display=({teste})?display.{ver}:display.hidden;'
    return s


def _acao(codigo: str) -> str:
    return f"<</S/JavaScript/JS{S(codigo)}>>"


def _aa(d: dict) -> str:
    return "/AA<<" + "".join(f"/{k}{_acao(v)}" for k, v in d.items()) + ">>" if d else ""


# ---------------------------------------------------------------- gravação

def _novo(d, corpo: str) -> int:
    x = d.get_new_xref()
    d.update_object(x, corpo)
    return x


def _embutir(d, x, chave, vazio="<<>>"):
    """Traz para dentro do objeto x um valor que esteja em outro objeto, ou cria vazio."""
    t, v = d.xref_get_key(x, chave)
    if t == "xref":
        d.xref_set_key(x, chave, d.xref_object(int(v.split()[0]), compressed=True))
    elif t == "null":
        d.xref_set_key(x, chave, vazio)


def _somar(d, x, chave, refs):
    if refs:
        _embutir(d, x, chave, "[]")
        v = d.xref_get_key(x, chave)[1].strip()
        d.xref_set_key(x, chave, "[" + v[1:-1] + " " + " ".join(f"{r} 0 R" for r in refs) + "]")


def _formulario(d) -> int:
    cat = d.pdf_catalog()
    t, v = d.xref_get_key(cat, "AcroForm")
    if t == "xref":
        af = int(v.split()[0])
    else:
        af = _novo(d, v if t == "dict" else "<</Fields[]/DA(/Helv 0 Tf 0 g)>>")
        d.xref_set_key(cat, "AcroForm", f"{af} 0 R")
    _embutir(d, af, "DR")
    _embutir(d, af, "DR/Font")
    for par in FONTES.values():
        for rec, base in par:
            if d.xref_get_key(af, f"DR/Font/{rec}")[0] == "null":
                d.xref_set_key(af, f"DR/Font/{rec}", "%d 0 R" % _novo(
                    d, f"<</Type/Font/Subtype/Type1/BaseFont/{base}/Encoding/WinAnsiEncoding>>"))
    if d.xref_get_key(af, "DR/Font/ZaDb")[0] == "null":  # desenho dos vistos
        d.xref_set_key(af, "DR/Font/ZaDb", "%d 0 R" % _novo(d, "<</Type/Font/Subtype/Type1/BaseFont/ZapfDingbats>>"))
    return af


def _script_do_documento(d, codigo: str):
    """Data automática nos leitores que executam scripts."""
    cat = d.pdf_catalog()
    _embutir(d, cat, "Names")
    _embutir(d, cat, "Names/JavaScript")
    if d.xref_get_key(cat, "Names/JavaScript/Kids")[0] != "null":
        return  # lista de scripts dividida em ramos: melhor não mexer
    _embutir(d, cat, "Names/JavaScript/Names", "[]")
    v = d.xref_get_key(cat, "Names/JavaScript/Names")[1].strip()[1:-1]
    v = re.sub(re.escape(f"({SCRIPT})") + r"\s*\d+ 0 R", "", v)
    x = _novo(d, _acao(codigo))
    d.xref_set_key(cat, "Names/JavaScript/Names", f"[{v}({SCRIPT}){x} 0 R]")


def limpar_script(d):
    cat = d.pdf_catalog()
    t, v = d.xref_get_key(cat, "Names/JavaScript/Names")
    if t == "array" and f"({SCRIPT})" in v:
        d.xref_set_key(cat, "Names/JavaScript/Names",
                       re.sub(re.escape(f"({SCRIPT})") + r"\s*\d+ 0 R", "", v))


def arrumar(d):
    """Depois de retirar os campos do app: tira também o script e as contas que apontavam para eles."""
    limpar_script(d)
    t, v = d.xref_get_key(d.pdf_catalog(), "AcroForm")
    if t == "xref":
        af = int(v.split()[0])
        t, v = d.xref_get_key(af, "CO")
        if t == "array":
            vivos = [n for n in re.findall(r"(\d+) 0 R", v) if d.xref_object(int(n), compressed=True) != "null"]
            d.xref_set_key(af, "CO", "[" + " ".join(f"{n} 0 R" for n in vivos) + "]")


def gravar(d, itens: list):
    """`itens`: [(xref da página, matriz da página, objeto, {variante: xref da aparência})], na ordem do Tab."""
    if not itens:
        return
    af = _formulario(d)
    vals = {}
    for _, _, o, _ in itens:
        vals.setdefault(o["nome"], o["valor"])
    itens = [(px, m, {**o, "calc": {**o["calc"], "campos": [c for c in o["calc"]["campos"] if c in vals]}}
              if o["calc"] else o, aps) for px, m, o, aps in itens]
    por_nome: dict[str, list] = {}
    for it in itens:
        por_nome.setdefault(it[2]["nome"], []).append(it)
    dependentes = {}
    for os_ in por_nome.values():
        o = os_[0][2]
        if o["cond"] and o["cond"]["campo"] in por_nome:
            dependentes.setdefault(o["cond"]["campo"], []).append(o)
    raizes, contas, refs_pag = [], [], {}
    widgets: dict[int, int] = {id(it): d.get_new_xref() for it in itens}
    livres = {n for n, g in por_nome.items() if campos.livre(g[0][2])}
    for nome, grupo in por_nome.items():
        o = grupo[0][2]
        estados = campos.estados_pdf(it[2]["liga"] for it in grupo) if o["tipo"] == "opcao" else {}
        campo, aa = _parte_campo(o, estados, livres)
        ver = script_mostrar(o, dependentes[nome], estados) if nome in dependentes else ""
        marcavel = o["tipo"] in campos.MARCAVEIS
        if ver and not marcavel:
            aa["V"] = ver
        aw = {"U": ver} if ver and marcavel else {}
        so_um = len(grupo) == 1 and o["tipo"] != "opcao"
        raiz = widgets[id(grupo[0])] if so_um else d.get_new_xref()
        for it in grupo:
            px, m, x, aps = it
            w = widgets[id(it)]
            corpo = _parte_widget(px, m, x, aps, vals, estados)
            if so_um:
                d.update_object(w, f"<<{corpo}{campo}{_aa({**aa, **aw})}>>")
            else:
                d.update_object(w, f"<<{corpo}/Parent {raiz} 0 R{_aa(aw)}>>")
        if not so_um:
            filhos = " ".join(f"{widgets[id(it)]} 0 R" for it in grupo)
            d.update_object(raiz, f"<<{campo}/Kids[{filhos}]{_aa(aa)}>>")
        raizes.append(raiz)
        if "C" in aa:
            contas.append(raiz)
    for it in itens:
        refs_pag.setdefault(it[0], []).append(widgets[id(it)])
    for px, refs in refs_pag.items():
        _somar(d, px, "Annots", refs)
    _somar(d, af, "Fields", raizes)
    _somar(d, af, "CO", contas)
    datas = [n for n, g in por_nome.items() if g[0][2]["auto"] == "hoje"]
    if datas:
        _script_do_documento(d, f'var n={js(datas)};for(var i=0;i<n.length;i++){{var f=this.getField(n[i]);'
                                'if(f&&f.value=="")f.value=util.printd("dd/mm/yyyy",new Date());}')


def _parte_campo(o, estados, livres) -> tuple[str, dict]:
    """O que pertence ao campo, e não a cada quadro dele na página."""
    t, v, p = o["tipo"], o["valor"], o["padrao"]
    ff = (LEITURA if campos.bloqueado(o) and t != "assina" else 0) | (OBRIGATORIO if o["obrig"] else 0)
    s, aa = f"/T{S(o['nome'])}", {}
    if o["ajuda"]:
        s += f"/TU{S(o['ajuda'])}"
    if t in campos.DIGITAVEIS:
        ff |= VARIAS_LINHAS if t == "longo" else 0
        s += f"/FT/Tx/V{S(v or '')}/DV{S(p or '')}" + (f"/MaxLen {o['max']}" if o["max"] and not o["formato"] else "")
        aa = acoes_do_campo(o, livres)
    elif t == "caixa":
        s += "/FT/Btn/V/%s/DV/%s" % ("Sim" if v else "Off", "Sim" if p else "Off")
    elif t == "opcao":
        ff |= OPCOES | SEM_DESMARCAR
        s += "/FT/Btn/V/%s/DV/%s" % (estados.get(v, "Off"), estados.get(p, "Off"))
    elif t in ("lista", "multi"):
        ff |= SUSPENSA if t == "lista" else VARIAS
        s += "/FT/Ch/Opt[" + "".join(S(x) for x in o["opcoes"]) + "]"
        if t == "lista":
            s += f"/V{S(v or '')}/DV{S(p or '')}"
        else:
            s += "/V[%s]/DV[%s]/I[%s]" % ("".join(map(S, v)), "".join(map(S, p or [])),
                                          " ".join(str(k) for k, x in enumerate(o["opcoes"]) if x in v))
    elif t == "botao":
        ff |= BOTAO
        s += "/FT/Btn"
    else:
        s += "/FT/Sig"
    return s + (f"/Ff {ff}" if ff else ""), aa


def _parte_widget(px, matriz, o, aps, vals, estados) -> str:
    t, tm = o["tipo"], ~matriz
    r = retangulo(o)
    a = pymupdf.Point(r.left(), r.bottom()) * tm
    b = pymupdf.Point(r.right(), r.top()) * tm
    ret = [round(v, 3) for v in (a.x, a.y, b.x, b.y)]
    f = {"sempre": 4, "tela": 0, "papel": 4 | 32}[o["imprimir"]]
    if not campos.atende(o["cond"], vals):
        f |= 2
    rec = FONTES[o["fonte"]][bool(o["negrito"])][0]
    if t in campos.MARCAVEIS:
        rec = "ZaDb"
    mk = (f"/R {-int(o['rot']) % 360}" if o["rot"] else "") + (f"/BC[{rgb(o['traco'])}]" if o["traco"] else "")
    mk += f"/BG[{rgb(o['fundo'])}]" if o["fundo"] else ""
    if t in campos.MARCAVEIS:
        mk += "/CA(l)" if t == "opcao" else "/CA(4)" if o["marca"] == "visto" else "/CA(8)"
        lig = estados[o["liga"]] if t == "opcao" else "Sim"
        ligado = o["valor"] == o["liga"] if t == "opcao" else bool(o["valor"])
        ap = f"/AS/{lig if ligado else 'Off'}/AP<</N<</{lig} {aps['sim']} 0 R/Off {aps['nao']} 0 R>>>>"
    else:
        ap = f"/AP<</N {aps['N']} 0 R>>"
    if t == "botao":
        mk += f"/CA{S(o['rotulo'])}"
        ap += {"limpar": "/A<</S/ResetForm>>", "imprimir": "/A<</S/Named/N/Print>>",
               "link": f"/A<</S/URI/URI{S(o['link'])}>>"}[o["acao"]]
    q = {"centro": 1, "dir": 2}.get(o["alinhar"], 0)
    guardado = json.dumps({**{k: v for k, v in o.items() if k != "valor"}, "_ret": ret})
    return ("/Type/Annot/Subtype/Widget/Rect[%.3f %.3f %.3f %.3f]/F %d/P %d 0 R/NM%s/DA(/%s %g Tf %s rg)%s"
            "/MK<<%s>>/BS<</W %g/S/S>>%s/%s%s" % (
                *ret, f, px, S(o["id"]), rec, o["tam"], rgb(o["cor"]), f"/Q {q}" if q else "",
                mk, max(1, round(o["esp"])) if o["traco"] else 0, ap, CHAVE, S(guardado)))


# ---------------------------------------------------------------- campos feitos em outro programa

def converter(acervo, e, usados) -> tuple[object, int, int]:
    """Troca os campos do PDF aberto por campos editáveis.
    Devolve o estado, quantos foram convertidos e quantos tinham scripts que o app não reproduz."""
    from dataclasses import replace
    feitos, perdidos, sai, usados = 0, 0, set(), list(usados)
    trocas: dict[str, str] = {}
    novos: dict[str, list] = {}
    pags = {p.idx: p for p in e.pags if p.src == "base"}
    for c in acervo.campos("base"):
        pag = pags.get(c["idx"])
        if not pag or ("base", c["idx"], c["xref"]) in e.ocultos or c["assinado"]:
            continue
        o, script = _de_fora(acervo, c)
        if c["nome"] not in trocas:
            trocas[c["nome"]] = campos.nome_livre(c["nome"].replace(".", " "), usados)
            usados.append(trocas[c["nome"]])
        o["nome"] = trocas[c["nome"]]
        perdidos += script
        feitos += 1
        sai.add(("base", c["idx"], c["xref"]))
        novos.setdefault(pag.uid, []).append(o)
    for uid, lista in novos.items():
        for o in lista:
            if o["calc"]:
                o["calc"]["campos"] = [trocas.get(n, n) for n in o["calc"]["campos"]]
        e = e.com_objs(uid, e.da_pagina(uid) + tuple(lista))
    return replace(e, ocultos=e.ocultos | sai), feitos, perdidos


def _cor(c) -> str:
    if not c:
        return ""
    c = list(c) * 3 if len(c) == 1 else list(c)
    if len(c) == 4:
        c = [(1 - x) * (1 - c[3]) for x in c[:3]]
    return "#" + "".join(f"{max(0, min(255, round(x * 255))):02x}" for x in c[:3])


def _de_fora(acervo, c) -> tuple[dict, bool]:
    w, v = acervo.detalhes_campo(c), acervo.valor(c)
    tipo = {"texto": "longo" if c["multilinha"] else "texto", "assinatura": "assina",
            "lista": "multi" if w["varias"] else "lista"}.get(c["tipo"], c["tipo"])
    r = c["ret"]
    rot = -w["giro"] % 360
    lw, lh = (r.height(), r.width()) if rot % 180 else (r.width(), r.height())
    k = {"rot": rot, "ajuda": c["rotulo"], "obrig": w["obrig"], "leitura": c["so_leitura"], "max": c["max"],
         "cor": _cor(w["cor"]) or "#000000", "fundo": _cor(w["fundo"]), "traco": _cor(w["traco"]),
         "esp": max(.5, w["esp"]) if w["traco"] else .8, "tam": round(c["tam"], 1), "imprimir": w["imprimir"],
         "alinhar": {1: "centro", 2: "dir"}.get(w["q"], "esq"), "negrito": "bo" in w["fonte"].lower(),
         "fonte": "Courier New" if w["fonte"].lower().startswith("co") else
                  "Times New Roman" if w["fonte"].lower().startswith("ti") else "Arial"}
    script, resto = "\n".join(w["scripts"].values()), dict(w["scripts"])
    if tipo in ("lista", "multi"):
        k["opcoes"] = c["opcoes"]
    if tipo == "caixa":
        k["valor"] = bool(v)
    elif tipo == "opcao":
        k.update(liga=c["liga"] or "Opção", valor=v if v and v != "Off" else "")
    elif tipo == "multi":
        k["valor"] = [x for x in (v if isinstance(v, list) else [v]) if x in c["opcoes"]]
    elif tipo not in ("botao", "assina"):
        k["valor"] = v or ""
    if tipo == "botao":
        k.update(rotulo=w["legenda"], **w["acao"])
        if not w["acao"]:
            resto["acao"] = "?"
    if tipo == "texto" and "AFDate" in script:
        tipo, k["formato"] = "data", "data"
        resto.pop("K", None), resto.pop("F", None)
    m = re.search(r"AFNumber_Format\((\d)", script)
    if m:
        k.update(formato="moeda" if "R$" in script or "R\\u0024" in script else "numero", casas=int(m[1]))
        resto.pop("K", None), resto.pop("F", None)
    m = re.search(r'AFSimple_Calculate\(\s*["\'](\w+)["\']\s*,\s*(?:new Array\s*)?[(\[](.*?)[)\]]', script, re.S)
    if m and m[1] in campos.CONTAS:
        k["calc"] = {"op": m[1], "campos": re.findall(r'["\']([^"\']+)["\']', m[2])}
        k.setdefault("formato", "numero")
        k.setdefault("casas", 2)
        resto.pop("C", None)
    o = campos.novo(tipo, c["nome"], {"x": r.center().x() - lw / 2, "y": r.center().y() - lh / 2, "w": lw, "h": lh}, **k)
    return o, bool(resto)
