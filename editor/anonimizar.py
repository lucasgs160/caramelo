"""Anonimizar: apaga do PDF o que está sob as áreas marcadas, e não só cobre.

A marcação é um objeto comum (`t` = "anon") até salvar. Na gravação, o texto, os pixels e os
desenhos sob ela são retirados do arquivo, junto com as cópias que o PDF guarda fora da vista:
texto alternativo, campos, comentários, sumário, dados do arquivo e versões antigas de imagens.
"""
from __future__ import annotations

import math
import os
import re
import time
import unicodedata

from PySide6.QtCore import QRectF

from . import pintura
from .idioma import tr
from .tardio import pymupdf

SUBSTITUTO = "[anonimizado]"
PEGA = .25  # parte da letra que precisa estar sob a área; encostar na linha vizinha não a apaga
_OCULTO = re.compile(rb"/(?:ActualText|Alt|E)(?=[\s(<])")
_TEXTO = 1 | 2  # ligaduras e espaços como estão (TEXT_PRESERVE_LIGATURES e _WHITESPACE)


class Falhou(OSError):
    pass


class _Deslocou(Exception):
    """O texto vizinho saiu do lugar e não deu para corrigir."""


def area(o) -> QRectF:
    return pintura.giro(o).mapRect(pintura.ret(o))


def areas(objs) -> list[QRectF]:
    return [area(o) for o in objs if o["t"] == "anon"]


def ha(e, pags=None) -> int:
    """Quantas marcações existem no estado."""
    return sum(o["t"] == "anon" for p in (pags or e.pags) for o in e.da_pagina(p.uid))


def por_cima(objs) -> list:
    """Na tela e no papel, as tarjas ficam sempre sobre os outros objetos."""
    return sorted(objs, key=lambda o: o["t"] == "anon")


def separar(objs):
    """(áreas, objetos que ficam, ids dos que serão gravados na página e apagados em parte)."""
    rs = areas(objs)
    if not rs:
        return [], tuple(objs), set()
    ficam, assar = [], set()
    for o in objs:
        if o["t"] == "anon":
            continue
        if "quads" in o:
            if o.get("nota") and any(_toca(r, *_limites(q)) for q in o["quads"] for r in rs):
                o = {**o, "nota": ""}  # o comentário fala do trecho coberto
            q = [q for q in o["quads"]
                 if not any(_cruza(r, min(q[0::2]), min(q[1::2]), max(q[0::2]), max(q[1::2]), PEGA) for r in rs)]
            if q:
                ficam.append({**o, "quads": q} if len(q) < len(o["quads"]) else o)
            continue
        c = pintura.caixa(o)
        if any(r.intersects(c) for r in rs):
            if o["t"] in ("campo", "nota"):
                continue
            assar.add(o["id"])
        ficam.append(o)
    return rs, tuple(ficam), assar


def _cruza(r: QRectF, x0, y0, x1, y1, k=.1, kx=None) -> bool:
    """O retângulo pega mais que a parte `k` da altura e `kx` da largura da caixa?"""
    lx = min(r.right(), x1) - max(r.left(), x0)
    ly = min(r.bottom(), y1) - max(r.top(), y0)
    return lx > 0 and ly > 0 and lx > (x1 - x0) * (k if kx is None else kx) and ly > (y1 - y0) * k


def _toca(r: QRectF, x0, y0, x1, y1) -> bool:
    """A área entra na caixa mais que um encosto: 2 pontos, ou 10% nas caixas pequenas.

    Serve para o que sai por inteiro, como comentários e campos. Uma parte da largura não serve de
    medida: em um grifo de linha inteira, uma tarja sobre um nome é só um pedacinho dele.
    """
    if x1 - x0 < 1:
        x0, x1 = x0 - .5, x1 + .5
    if y1 - y0 < 1:
        y0, y1 = y0 - .5, y1 + .5
    lx = min(r.right(), x1) - max(r.left(), x0)
    ly = min(r.bottom(), y1) - max(r.top(), y0)
    return lx > min(2, (x1 - x0) * .1) and ly > min(2, (y1 - y0) * .1)


def _limites(q):
    return min(q[0::2]), min(q[1::2]), max(q[0::2]), max(q[1::2])


def _por(d, x, caminho: str, valor: str):
    """Como `xref_set_key`, mas atravessa partes do caminho que ficam em outro objeto."""
    partes = caminho.split("/")
    for k in range(len(partes) - 1, 0, -1):
        t, v = d.xref_get_key(x, "/".join(partes[:k]))
        if t == "xref":
            return _por(d, int(v.split()[0]), "/".join(partes[k:]), valor)
    d.xref_set_key(x, caminho, valor)


def recurso(d, p, tipo: str, nomes: dict):
    """Soma itens aos recursos da página, copiando antes os que ela divide com outras."""
    t, v = d.xref_get_key(p.xref, "Resources")
    if t == "null":  # herdados do pai
        pai = d.xref_get_key(p.xref, "Parent")
        while t == "null" and pai[0] == "xref":
            n = int(pai[1].split()[0])
            t, v = d.xref_get_key(n, "Resources")
            pai = d.xref_get_key(n, "Parent")
    if t == "xref":
        v = d.xref_object(int(v.split()[0]), compressed=True)
    d.xref_set_key(p.xref, "Resources", v if t != "null" else "<<>>")
    t, v = d.xref_get_key(p.xref, "Resources/" + tipo)
    if t == "xref":
        v = d.xref_object(int(v.split()[0]), compressed=True)
    dentro = v.strip()[2:-2] if t != "null" else ""
    novos = " ".join(f"/{k} {x} 0 R" for k, x in nomes.items() if not re.search(rf"/{k}\b", dentro))
    d.xref_set_key(p.xref, "Resources/" + tipo, f"<<{dentro} {novos}>>")


# ---------------------------------------------------------------- texto
def _caixa_letra(c, tam, dx, dy):
    """Caixa justa da letra, sem a sobra que as fontes reservam entre as linhas."""
    x0, y0, x1, y1 = c["bbox"]
    ox, oy = c["origin"]
    if abs(dx) > .99:
        return (x0, oy - .78 * tam, x1, oy + .24 * tam) if dx > 0 else (x0, oy - .24 * tam, x1, oy + .78 * tam)
    if abs(dy) > .99:
        return (ox - .24 * tam, y0, ox + .78 * tam, y1) if dy > 0 else (ox - .78 * tam, y0, ox + .24 * tam, y1)
    return x0, y0, x1, y1


def _letras(p):
    for b in p.get_text("rawdict", flags=_TEXTO)["blocks"]:
        for ln in b.get("lines", ()):
            dx, dy = ln["dir"]
            for s in ln["spans"]:
                for c in s["chars"]:
                    yield c["c"], _caixa_letra(c, s["size"], dx, dy), s["size"]


def _apagadas(p, rs):
    return [(c, cx, t) for c, cx, t in _letras(p) if any(_cruza(r, *cx, PEGA) for r in rs)]


def _trechos(p, rs):
    """[(alvos, há letra depois na mesma linha)]: cada trecho seguido de letras a apagar."""
    saida, linha, atual = [], None, None
    for b in p.get_text("rawdict", flags=_TEXTO)["blocks"]:
        for n, ln in enumerate(b.get("lines", ())):
            dx, dy = ln["dir"]
            atual = None
            for s in ln["spans"]:
                for c in s["chars"]:
                    x0, y0, x1, y1 = cx = _caixa_letra(c, s["size"], dx, dy)
                    if not any(_cruza(r, *cx, PEGA) for r in rs):
                        if atual and not c["c"].isspace():
                            atual[1] = True
                            atual = None
                        continue
                    if atual is None:
                        atual = [[], False]
                        saida.append(atual)
                    mx, my, w, h = (x0 + x1) / 2, (y0 + y1) / 2, max(.12, (x1 - x0) * .2), max(.12, (y1 - y0) * .1)
                    atual[0].append(pymupdf.Rect(mx - w, my - h, mx + w, my + h))
    return saida


def _marcos(p):
    """Letras visíveis: (letra, origem x, y, centro da caixa x, y), na ordem do arquivo."""
    saida = []
    for b in p.get_text("rawdict", flags=_TEXTO)["blocks"]:
        for ln in b.get("lines", ()):
            dx, dy = ln["dir"]
            for s in ln["spans"]:
                for c in s["chars"]:
                    if not c["c"].isspace():
                        x0, y0, x1, y1 = _caixa_letra(c, s["size"], dx, dy)
                        saida.append((c["c"], *c["origin"], (x0 + x1) / 2, (y0 + y1) / 2, s["size"]))
    return saida


def _sem(marcos, alvos):
    return [m for m in marcos if not any(a.x0 <= m[3] <= a.x1 and a.y0 <= m[4] <= a.y1 for a in alvos)]


def _andou(antes, depois) -> tuple | None:
    """Deslocamento da primeira letra fora do lugar, com o tamanho dela; None se nada andou."""
    if [m[0] for m in antes] != [m[0] for m in depois]:
        raise _Deslocou
    for a, b in zip(antes, depois):
        dx, dy = b[1] - a[1], b[2] - a[2]
        if math.hypot(dx, dy) > .08:
            return (dx if abs(dx) >= abs(dy) else dy), a[5]
    return None


def _fluxos(p) -> dict:
    d = p.parent
    return {0: p.read_contents(), **{x[0]: d.xref_stream(x[0]) or b"" for x in p.get_xobjects()}}


def _foto(p):
    return p.read_contents(), p.parent.xref_get_key(p.xref, "Resources")


def _voltar(p, foto):
    d = p.parent
    _conteudo(p, foto[0])
    d.xref_set_key(p.xref, "Resources", foto[1][1])
    return d[p.number]


def _conteudo(p, b: bytes):
    d = p.parent
    x = d.get_new_xref()
    d.update_object(x, "<<>>")
    d.update_stream(x, b or b" ")
    p.set_contents(x)


def _redigir(p, alvos):
    for a in alvos:
        p.add_redact_annot(a, fill=False, cross_out=False)
    p.apply_redactions(images=0, graphics=0, text=0)
    return p.parent[p.number]


def _tirar_texto(p, rs):
    """Apaga as letras sem mexer nas vizinhas.

    Quando a palavra está no meio de uma sequência, o MuPDF esquece a largura da primeira letra
    apagada e puxa o resto da linha. Nesse caso, os trechos vão um a um, com o recuo corrigido.
    """
    trechos = _trechos(p, rs)
    todos = [a for alvos, _ in trechos for a in alvos]
    tipos = {t["type"] for t in p.get_texttrace()}
    if tipos == {3}:  # só o texto invisível do OCR: se uma letra vizinha andar um pouco, nada muda na página
        p = _redigir(p, todos)
        return _tirar_camadas(p, rs, _marcos(p))
    foto, ficam = _foto(p), _sem(_marcos(p), todos)
    p = _redigir(p, todos)
    if not _andou(ficam, _marcos(p)):
        return _tirar_camadas(p, rs, ficam)
    p = _voltar(p, foto)
    for alvos, segue in trechos:
        if segue:
            # só reescreve o conteúdo no formato que será comparado: o número que `_corrigir` pôs no trecho anterior também muda
            p = _redigir(p, [pymupdf.Rect(-9, -9, -8, -8)])
            antes, velho = _sem(_marcos(p), alvos), set(_fluxos(p).values())
            p = _redigir(p, alvos)
            p = _corrigir(p, antes, velho)
    p = _redigir(p, [a for alvos, segue in trechos if not segue for a in alvos])
    if _andou(ficam, _marcos(p)):
        raise _Deslocou
    return _tirar_camadas(p, rs, ficam)


def _tirar_camadas(p, rs, ficam):
    """Texto em camada desligada não aparece na leitura: vai pelo miolo de cada área."""
    if p.parent.xref_get_key(p.parent.pdf_catalog(), "OCProperties")[0] == "null":
        return p
    miolo = []
    for r in rs:
        m = min(max(3, r.height() * .45), 10), min(1, r.width() * .2)
        miolo.append(pymupdf.Rect(r.left() + m[1], r.top() + m[0], r.right() - m[1], r.bottom() - m[0]))
    p = _redigir(p, miolo)
    if _andou(ficam, _marcos(p)):
        raise _Deslocou
    return p


_RECUO = re.compile(rb"[)>]\s*(-?\d*\.?\d+)")


def _corrigir(p, antes, velho):
    """Acerta o recuo que ficou no lugar do trecho apagado, medindo onde as letras foram parar."""
    fora = _andou(antes, _marcos(p))
    if not fora:
        return p
    for ch, b in _fluxos(p).items():
        if b in velho:
            continue
        perto = max(velho, key=lambda v: len(os.path.commonprefix([b, v])))
        ini = len(os.path.commonprefix([b, perto]))
        recuos, eram = list(_RECUO.finditer(b)), [m[1] for m in _RECUO.finditer(perto)]
        # o recuo novo é o primeiro que não havia; se não for ele, o primeiro depois de onde o conteúdo mudou
        novo = next((m for m, n in zip(recuos, [*eram, None]) if m[1] != n), None)
        depois = next((m for m in recuos if m.end() >= ini), None)
        for m in [novo] * (novo is not None) + [depois] * (depois is not None and depois is not novo):
            q = _acertar(p, ch, b, m, antes, fora)
            if q:
                return q
    raise _Deslocou


def _acertar(p, ch, b, m, antes, fora):
    """Troca o recuo `m` até as letras voltarem ao lugar. Devolve a página ou, se não for ele, None, com tudo como estava."""
    d, (s0, tam) = p.parent, fora

    def por(n):
        novo = b[:m.start(1)] + b"%.4f" % n + b[m.end(1):]
        if ch:
            d.update_stream(ch, novo)
        else:
            _conteudo(p, novo)
        q = d[p.number]
        f = _andou(antes, _marcos(q))
        return q, f[0] if f else 0.0
    n0 = float(m.group(1))
    passo = s0 * 1000 / tam
    for _ in range(3):
        q, resto = por(n0 + passo)
        if not resto:
            return q
        if abs(s0 - resto) < 1e-6:
            break
        passo *= s0 / (s0 - resto)
    por(n0)
    return None


# ---------------------------------------------------------------- página
def _fora(p, x):
    """Retira anotação ou campo, com o valor que ele guarda."""
    d = p.parent
    if any(a[0] == x and a[1] == pymupdf.PDF_ANNOT_WIDGET for a in p.annot_xrefs()):
        t, v = d.xref_get_key(x, "Parent")
        pai = int(v.split()[0]) if t == "xref" else 0
        for k in ("V", "DV", "RV", "AP", "MK", "Opt", "TU"):
            d.xref_set_key(x, k, "null")
        p.delete_widget(p.load_widget(x))
        while pai:  # o valor pode estar no campo-pai; sem outro lugar na página, some também
            t, filhos = d.xref_get_key(pai, "Kids")
            if [n for n in re.findall(r"(\d+) 0 R", filhos if t == "array" else "") if int(n) != x]:
                break
            for k in ("V", "DV", "RV", "Opt", "TU"):
                d.xref_set_key(pai, k, "null")
            x = pai
            t, v = d.xref_get_key(pai, "Parent")
            pai = int(v.split()[0]) if t == "xref" else 0
        return
    for k in ("Contents", "RC", "Subj"):
        d.xref_set_key(x, k, "null")
    if any(a[0] == x for a in p.annot_xrefs()):  # pode ter saído junto com o comentário a que respondia
        a = p.load_annot(x)
        if a:
            p.delete_annot(a)


def _numeros(d, x, chave) -> list[float]:
    t, v = d.xref_get_key(x, chave)
    if t == "xref":
        v = d.xref_object(int(v.split()[0]), compressed=True)
    try:
        return [float(n) for n in v.strip("[] ").split()]
    except ValueError:
        return []


def _caixas(p, x) -> list[tuple]:
    """Onde a anotação está, em pontos da página: cada trecho grifado, ou o retângulo dela."""
    d, m = p.parent, p.transformation_matrix
    n = _numeros(d, x, "QuadPoints")
    if n and len(n) % 8 == 0:
        ps = [pymupdf.Point(n[i], n[i + 1]) * m for i in range(0, len(n), 2)]
        return [(min(a.x for a in q), min(a.y for a in q), max(a.x for a in q), max(a.y for a in q))
                for q in (ps[i:i + 4] for i in range(0, len(ps), 4))]
    n = _numeros(d, x, "Rect")
    if len(n) != 4:
        return []
    q = pymupdf.Rect(n) * m
    q.normalize()
    return [tuple(q)]


def _anotacoes_tocadas(p, rs) -> list[int]:
    """Comentários e campos em que as áreas tocam, com as respostas a eles primeiro."""
    d = p.parent
    todas = [x for x, tipo, _ in p.annot_xrefs() if tipo not in (pymupdf.PDF_ANNOT_LINK, pymupdf.PDF_ANNOT_POPUP)]
    alvos = [x for x in todas if any(_toca(r, *cx) for cx in _caixas(p, x) for r in rs)]
    responde = {x: int(v.split()[0]) for x in todas for t, v in [d.xref_get_key(x, "IRT")] if t == "xref"}
    k = 0
    while k < len(alvos):
        alvos += [x for x, a in responde.items() if a == alvos[k] and x not in alvos]
        k += 1
    return alvos[::-1]


def _tirar_anotacoes(p, rs) -> set:
    """Retira comentários, campos e links sob as áreas; devolve o que eles diziam."""
    d = p.parent
    alvos = _anotacoes_tocadas(p, rs)
    textos = {v for x in alvos for k in ("Contents", "V") for t, v in [d.xref_get_key(x, k)] if t == "string"}
    for x in alvos:
        _fora(p, x)
    for k in p.get_links():
        if any(_toca(r, *k["from"]) for r in rs):
            p.delete_link(k)
    return {" ".join(t.split()) for t in textos if len(re.sub(r"\W", "", t)) >= 4}


def _sem_oculto(b: bytes) -> bytes:
    """Tira de um trecho de PDF os textos alternativos (/ActualText, /Alt, /E)."""
    saida, i = [], 0
    for m in _OCULTO.finditer(b):
        if m.start() < i:
            continue
        j = m.end()
        while j < len(b) and b[j:j + 1].isspace():
            j += 1
        if b[j:j + 1] == b"(":
            n, k = 0, j
            while k < len(b):
                c = b[k:k + 1]
                if c == b"\\":
                    k += 1
                elif c == b"(":
                    n += 1
                elif c == b")":
                    n -= 1
                    if not n:
                        break
                k += 1
        elif b[j:j + 1] == b"<" and b[j:j + 2] != b"<<":
            k = b.find(b">", j)
        else:
            continue
        if k < 0 or k >= len(b):
            continue
        saida.append(b[i:m.start()])
        i = k + 1
    saida.append(b[i:])
    return b"".join(saida)


def _tirar_ocultos(d, p):
    """Cópias do texto que servem a leitores de tela e à função copiar."""
    fluxos = [*p.get_contents(), *(x[0] for x in p.get_xobjects())]
    for x in dict.fromkeys(fluxos):
        b = d.xref_stream(x) or b""
        if _OCULTO.search(b):
            n = _sem_oculto(b)
            if n != b:
                d.update_stream(x, n)
    for dono in [p.xref, *(x[0] for x in p.get_xobjects())]:
        t, v = d.xref_get_key(dono, "Resources/Properties")
        if t == "xref":
            v = d.xref_object(int(v.split()[0]), compressed=True)
        for n in re.findall(r"(\d+) 0 R", v if t != "null" else ""):
            for k in ("ActualText", "Alt", "E"):
                if d.xref_get_key(int(n), k)[0] != "null":
                    d.xref_set_key(int(n), k, "null")
        if t == "dict" and _OCULTO.search(v.encode("latin-1", "ignore")):
            _por(d, dono, "Resources/Properties", _sem_oculto(v.encode("latin-1", "ignore")).decode("latin-1"))
    for k in ("Thumb", "PieceInfo", "Metadata"):
        if d.xref_get_key(p.xref, k)[0] != "null":
            d.xref_set_key(p.xref, k, "null")


def _imagens(p) -> dict:
    return {i[0]: (i[7], i[9]) for i in p.get_images(full=True)}


def _formas(p) -> dict:
    return {x[0]: (x[1], x[2]) for x in p.get_xobjects()}


def _usa(d, p, nome, dentro) -> bool:
    fonte = [dentro] if dentro else p.get_contents()
    return any(re.search(rb"/" + re.escape(nome.encode()) + rb"\s+Do\b", d.xref_stream(x) or b"") for x in fonte)


def _esvaziar_antigas(d, trocadas: dict):
    """Imagens e desenhos trocados: a versão antiga só fica se outra página a mostrar de fato."""
    if not trocadas:
        return
    em_uso = set()
    for i in range(d.page_count):
        im = {x[0]: (x[7], x[9]) for x in d.get_page_images(i, full=True)}
        fo = {x[0]: (x[1], x[2]) for x in d.get_page_xobjects(i)}
        citadas = {x: v for x, v in {**im, **fo}.items() if x in trocadas and x not in em_uso}
        if citadas:
            p = d[i]
            em_uso |= {x for x, (nome, dentro) in citadas.items() if _usa(d, p, nome, dentro)}
    for x, tipo in trocadas.items():
        if x in em_uso:
            continue
        if tipo == "imagem":
            d.update_object(x, "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>")
            d.update_stream(x, b"\xff")
        else:
            d.update_object(x, "<</Type/XObject/Subtype/Form/BBox[0 0 1 1]>>")
            d.update_stream(x, b" ")


def _medida(d, x):
    return d.xref_get_key(x, "Width")[1], d.xref_get_key(x, "Height")[1]


def _recomprimir(d, x, antes: str):
    """A imagem limpa volta a ser JPEG, se era; sem perda, uma foto ficaria várias vezes maior."""
    if antes not in ("DCTDecode", "JPXDecode") or d.xref_get_key(x, "BitsPerComponent")[1] != "8":
        return
    pix = pymupdf.Pixmap(d, x)
    if pix.alpha or pix.colorspace is None or pix.colorspace.n not in (1, 3):
        return
    jpg = pix.tobytes("jpeg", jpg_quality=90)
    if len(jpg) >= len(d.xref_stream_raw(x)):
        return
    d.update_stream(x, jpg, compress=False)
    for k, v in (("Filter", "/DCTDecode"), ("DecodeParms", "null"), ("Decode", "null"),
                 ("ColorSpace", "/DeviceGray" if pix.colorspace.n == 1 else "/DeviceRGB")):
        d.xref_set_key(x, k, v)


def _desenho_escapou(p, rs) -> bool:
    """Sobrou sob a tarja um traço que continua fora dela, como letra em curvas ou assinatura vetorial?"""
    for g in p.get_drawings():
        q = g["rect"]
        for r in rs:
            if not (q.x0 < r.right() and q.x1 > r.left() and q.y0 < r.bottom() and q.y1 > r.top()):
                continue
            curvas = retas = 0
            for it in g["items"]:
                pts = [v for v in it[1:] if isinstance(v, pymupdf.Point)]
                n = sum(r.left() < v.x < r.right() and r.top() < v.y < r.bottom() for v in pts)
                if it[0] == "c":
                    curvas += n
                elif it[0] == "l":
                    retas += n
            if curvas or retas > 4:
                return True
    return False


def _palavras(p, rs):
    """O texto que fica, no formato do texto invisível do OCR."""
    linhas = []
    for b in p.get_text("rawdict", flags=_TEXTO)["blocks"]:
        for ln in b.get("lines", ()):
            pal, atual, tam = [], None, 0
            for s in ln["spans"]:
                for c in s["chars"]:
                    cx = _caixa_letra(c, s["size"], *ln["dir"])
                    if c["c"].isspace() or any(_cruza(r, *cx, PEGA) for r in rs):
                        atual = None
                        continue
                    larg = (cx[2] - cx[0]) if abs(ln["dir"][0]) > .5 else cx[3] - cx[1]
                    if atual is None:
                        atual = [c["c"], *c["origin"], larg]
                        pal.append(atual)
                    else:
                        atual[0] += c["c"]
                        atual[3] = math.hypot(c["origin"][0] - atual[1], c["origin"][1] - atual[2]) + larg
                    tam = tam or s["size"]
            if pal:
                linhas.append({"d": ln["dir"], "t": tam, "p": pal})
    return linhas


def _virar_imagem(d, p, rs):
    """Troca a página por uma foto dela mesma, com as tarjas pintadas e o texto restante pesquisável."""
    from . import ocr, pdfio
    linhas, faltava_ler = _palavras(p, rs), pdfio.so_imagem(p)
    fotos = [i["width"] / max(1, i["bbox"][2] - i["bbox"][0]) * 72 for i in p.get_image_info()
             if (i["bbox"][2] - i["bbox"][0]) > p.rect.width * .3]
    dpi = round(min(400, max([220, *fotos])))  # uma digitalização boa não perde qualidade
    pix = p.get_pixmap(dpi=dpi, alpha=False, annots=False)
    k = dpi / 72
    for r in rs:
        x0, y0 = math.floor((r.left() - p.rect.x0) * k) - 1, math.floor((r.top() - p.rect.y0) * k) - 1
        x1, y1 = math.ceil((r.right() - p.rect.x0) * k) + 1, math.ceil((r.bottom() - p.rect.y0) * k) + 1
        pix.set_rect(pymupdf.IRect(x0, y0, x1, y1) & pix.irect, (0, 0, 0))
    jpg = pix.tobytes("jpeg", jpg_quality=88)
    area = p.rect
    d.xref_set_key(p.xref, "Resources", "<<>>")
    _conteudo(p, b" ")
    p = d[p.number]
    if linhas:
        f = pymupdf.Font("helv")
        p.insert_font(fontname="CarameloAnon", fontbuffer=f.buffer)
        x = pymupdf.TOOLS._insert_contents(p, b" ", True)
        glifo = lambda ch: "%04x" % (f.has_glyph(ord(ch)) or f.has_glyph(63))
        d.update_stream(x, ocr.fluxo(linhas, glifo, "CarameloAnon", tuple(~p.transformation_matrix)), compress=True)
        if not faltava_ler:  # todo o texto está aí. Se já era uma digitalização sem leitura, a busca ainda precisa avisar
            d.xref_set_key(p.xref, pdfio.FONTE_OCR, "true")
    p.insert_image(area, stream=jpg, keep_proportion=False)
    return d[p.number]


def pagina(d, i: int, rs, trocadas: dict) -> set:
    """Apaga o que está sob as áreas (em pontos da página sem rotação). Devolve os textos apagados."""
    _tirar_ocultos(d, d[i])  # primeiro: a leitura mostraria o texto alternativo no lugar do que está na página
    p = d[i]
    textos = _textos(p, rs)
    textos |= _tirar_anotacoes(p, rs)
    im0, fo0 = _imagens(p), _formas(p)
    filtros = {x: d.xref_get_key(x, "Filter")[1].strip("[]/ ").split("/")[-1].strip() for x in im0}
    medidas = {_medida(d, x): f for x, f in filtros.items()}  # a imagem limpa troca de nome, mas não de tamanho
    foto = _foto(p)
    try:
        p = _tirar_texto(p, rs)
    except _Deslocou:
        p = _virar_imagem(d, _voltar(d[i], foto), rs)
        trocadas.update({**{x: "imagem" for x in im0}, **{x: "forma" for x in fo0}})
        _limpar_pagina(d, p, rs)
        return textos
    for r in rs:
        p.add_redact_annot(pymupdf.Rect(r.left(), r.top(), r.right(), r.bottom()), fill=False, cross_out=False)
    p.apply_redactions(images=2, graphics=1, text=1)
    p = d[p.number]
    im1, fo1 = _imagens(p), _formas(p)
    for x in im1:
        if x not in im0 or filtros[x] in ("DCTDecode", "JPXDecode") and "FlateDecode" in d.xref_get_key(x, "Filter")[1]:
            _recomprimir(d, x, filtros.get(x) or medidas.get(_medida(d, x), ""))
    trocadas.update({x: "imagem" for x in im0.keys() - im1.keys()})
    trocadas.update({x: "forma" for x in fo0.keys() - fo1.keys()})
    p = _limpar_pagina(d, p, rs)
    escapou = _desenho_escapou(p, rs)
    _pintar(d, p, rs)
    if escapou:
        p = d[p.number]
        antes = {**{x: "imagem" for x in _imagens(p)}, **{x: "forma" for x in _formas(p)}}
        _limpar_pagina(d, _virar_imagem(d, p, rs), rs)
        trocadas.update(antes)
    return textos


def _limpar_pagina(d, p, rs):
    _tirar_ocultos(d, p)
    p = d[p.number]
    if any(not c.isspace() for c, _, _ in _apagadas(p, rs)):
        raise Falhou(tr("Não consegui apagar todo o texto marcado na página {0}. Aumente um pouco a tarja e tente de novo.", p.number + 1))
    if _anotacoes_tocadas(p, rs):
        raise Falhou(tr("Não consegui apagar um comentário ou campo sob a tarja na página {0}.", p.number + 1))
    return p


def _pintar(d, p, rs):
    m = ~p.transformation_matrix
    s = ["q 0 0 0 rg"]
    for r in rs:
        a, b = pymupdf.Point(r.left(), r.bottom()) * m, pymupdf.Point(r.right(), r.top()) * m
        s.append("%.3f %.3f %.3f %.3f re f" % (min(a.x, b.x), min(a.y, b.y), abs(b.x - a.x), abs(b.y - a.y)))
    s.append("Q")
    if not p.is_wrapped:
        p.wrap_contents()
    x = pymupdf.TOOLS._insert_contents(p, b" ", True)
    d.update_stream(x, "\n".join(s).encode())


# ---------------------------------------------------------------- textos apagados e onde mais aparecem
def _textos(p, rs) -> set:
    saida = set()
    for r in rs:
        t, ant = "", None
        for c, cx, tam in _letras(p):
            if _cruza(r, *cx, PEGA):
                if ant and (abs(cx[1] - ant[1]) > tam * .5 or cx[0] - ant[2] > tam * .15):
                    t += " "
                t += c
                ant = cx
        saida.add(" ".join(t.split()))
    return {t for t in saida if len(re.sub(r"\W", "", t)) >= 4}


def simples(t: str) -> str:
    t = unicodedata.normalize("NFD", t or "")
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").lower().split())


def sem_textos(t: str, alvos) -> str:
    """Troca os trechos apagados, sem diferenciar maiúsculas nem acentos."""
    if not any(simples(a) in simples(t) for a in alvos):
        return t
    return SUBSTITUTO


def linhas_sem_textos(t: str, alvos) -> str:
    """O mesmo, linha a linha: em um texto longo, só as que citam o trecho se perdem."""
    return sem_textos("\n".join(sem_textos(x, alvos) for x in t.split("\n")), alvos)  # de novo: o trecho pode ocupar duas linhas


def documento(d, textos: set, trocadas: dict, dados=True):
    """Limpa o que fica fora das páginas."""
    _esvaziar_antigas(d, trocadas)
    cat = d.pdf_catalog()
    for k in ("StructTreeRoot", "MarkInfo"):  # a descrição para leitores de tela repete o texto das páginas
        if d.xref_get_key(cat, k)[0] != "null":
            d.xref_set_key(cat, k, "null")
    if d.xref_get_key(cat, "AcroForm/XFA")[0] != "null":
        _por(d, cat, "AcroForm/XFA", "null")
    if textos:
        for n, linha in enumerate(d.get_toc(simple=False)):
            novo = sem_textos(linha[1], textos)
            if novo != linha[1]:
                d.set_toc_item(n, title=novo)
    if dados:
        d.set_metadata({})
        d.del_xml_metadata()
    elif textos:
        md = d.metadata or {}
        novo = {k: sem_textos(v, textos) if isinstance(v, str) else v for k, v in md.items()}
        if novo != md:
            d.set_metadata({k: v for k, v in novo.items() if k not in ("format", "encryption")})
        d.del_xml_metadata()


def textos_marcados(acervo, e) -> set:
    """O que será apagado, para procurar repetições antes de salvar."""
    from .pdfio import LOCK
    saida = set()
    for pag in e.pags:
        rs = areas(e.da_pagina(pag.uid))
        if rs and pag.src != "branco":
            with LOCK:
                p = acervo._pag(pag.src, pag.idx)
                saida |= _textos(p, rs)
            letras = acervo.texto_lido(pag)
            for ln in letras:
                for r in rs:
                    t = " ".join(w for w, x, y, larg in ln["p"] if _cruza(r, x, y - ln["t"] * .78, x + larg, y + ln["t"] * .24, PEGA, .02))
                    if len(re.sub(r"\W", "", t)) >= 4:
                        saida.add(t)
    return saida


def _ditos(p, src, idx, rs, ocultos) -> tuple[str, str]:
    """(respostas de campos, comentários) de outros programas que vão continuar na página."""
    d, fora = p.parent, set(_anotacoes_tocadas(p, rs)) if rs else set()
    campos, notas = [], []
    for x, tipo, _ in p.annot_xrefs():
        if tipo in (pymupdf.PDF_ANNOT_LINK, pymupdf.PDF_ANNOT_POPUP) or x in fora or (src, idx, x) in ocultos:
            continue
        campo = tipo == pymupdf.PDF_ANNOT_WIDGET
        t, v = d.xref_get_key(x, "V" if campo else "Contents")
        if t == "string":
            (campos if campo else notas).append(v)
    return simples(" ".join(campos)), simples(" ".join(notas))


def _na_parte_cortada(p) -> str:
    """O texto fora do corte da página: o leitor não o mostra, mas ele continua no arquivo."""
    linhas = []
    with pymupdf.open() as d:
        d.insert_pdf(p.parent, from_page=p.number, to_page=p.number, links=False, annots=False, widgets=False)
        d.xref_set_key(d.page_xref(0), "CropBox", "null")
        q = d[0]
        visto = (p.rect * ~p.transformation_matrix * q.transformation_matrix).normalize()
        for b in q.get_text("rawdict", flags=_TEXTO)["blocks"]:
            for ln in b.get("lines", ()):
                linhas.append("".join(c["c"] for s in ln["spans"] for c in s["chars"]
                                      if not visto.contains(pymupdf.Point((c["bbox"][0] + c["bbox"][2]) / 2, (c["bbox"][1] + c["bbox"][3]) / 2))))
        q = None
    return simples(" ".join(linhas))


def repeticoes(acervo, e, segundos=4.0) -> tuple[dict, bool]:
    """{texto: [páginas onde ainda aparece]}, e se deu tempo de olhar todas.
    A página vem por extenso quando o texto só está em um comentário de outro programa, "3 (comentário)", ou fora do corte, "3 (parte cortada)"."""
    from .pdfio import LOCK
    alvos = {t: simples(t) for t in textos_marcados(acervo, e)}
    onde, fim = {}, time.monotonic() + segundos
    if not alvos:
        return onde, True
    for i, pag in enumerate(e.pags):
        if time.monotonic() > fim:
            return onde, False
        if pag.src == "branco":
            continue
        rs = areas(e.da_pagina(pag.uid))
        with LOCK:
            p = acervo._pag(pag.src, pag.idx)
            if rs:
                t = "".join(c for c, cx, _ in _letras(p) if not any(_cruza(r, *cx, PEGA) for r in rs))
            else:
                t = p.get_text()
            respostas, notas = _ditos(p, pag.src, pag.idx, rs, e.ocultos)
            fora = _na_parte_cortada(p) if acervo.cortada(pag) else ""
        t = simples(t) + " " + respostas
        if not rs:
            t += " " + simples(" ".join(w[0] for ln in acervo.texto_lido(pag) for w in ln["p"]))
        t += " " + simples(" ".join(str(o.get(k) or "") for o in separar(e.da_pagina(pag.uid))[1] for k in ("texto", "nota", "valor", "nome")))
        for a, s in alvos.items():
            if s in t:
                onde.setdefault(a, []).append(i + 1)
            elif s in notas:
                onde.setdefault(a, []).append(tr("{0} (comentário)", i + 1))
            elif s in fora:
                onde.setdefault(a, []).append(tr("{0} (parte cortada)", i + 1))
    return onde, True
