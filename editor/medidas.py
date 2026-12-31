"""Cortar páginas e mudar o tamanho delas.

A mudança fica no `Estado.medidas`, por página do PDF de origem: [k, dx, dy, w, h, recorte]. Um ponto (x, y) da página como está
no arquivo passa a ser (k·x + dx, k·y + dy), em uma página de w por h. Assim ela é aplicada de uma vez, sempre a partir do PDF
original, e desfazer é só trocar de estado. `recorte` é a parte da página original que continua à vista quando a folha aumenta
depois de um corte: sem ele, a margem escondida voltaria a aparecer.

Cortar só muda a janela da página (CropBox). Mudar a escala põe o conteúdo em outra medida e leva junto o que o PDF guarda à
parte: marcações, campos, links, texturas e os destinos que apontam para a página.
"""
from __future__ import annotations

import re
from dataclasses import replace

from PySide6.QtCore import QRectF

from . import pintura
from .modelo import Estado, Pag
from .tardio import pymupdf

PARES = ("Rect", "QuadPoints", "Vertices", "L", "CL")
LISTAS = ("InkList", "Path")
_DESTINO = re.compile(r"\[\s*(\d+) 0 R\s*/(XYZ|FitH|FitBH|FitV|FitBV|FitR)\b([^\[\]]*)\]")
FOLGA = .5  # pontos


def chave(pag: Pag) -> str:
    return f"{pag.src}|{pag.idx}"


def do_pdf(medidas: dict, src: str) -> dict[int, list]:
    """{índice da página: medida} das páginas de um PDF."""
    return {int(i): m for c, m in medidas.items() for s, _, i in [c.rpartition("|")] if s == src}


# ---------------------------------------------------------------- no estado
def levar(o: dict, k: float, dx: float, dy: float) -> dict:
    """O objeto do app na nova posição e escala."""
    if "quads" in o:
        return {**o, "quads": [[round(v * k + (dy if i % 2 else dx), 3) for i, v in enumerate(q)] for q in o["quads"]]}
    if k == 1:
        return {**o, "x": o["x"] + dx, "y": o["y"] + dy}
    if o["t"] in ("nota", "assinatura"):  # o balão e o espaço do selo têm medida fixa
        c = pintura.ret(o).center()
        return {**o, "x": c.x() * k + dx - o["w"] / 2, "y": c.y() * k + dy - o["h"] / 2}
    n = {**o, **{c: o[c] * k for c in ("w", "h", "tam", "esp") if o.get(c)}, "x": o["x"] * k + dx, "y": o["y"] * k + dy}
    if o["t"] == "texto":  # a folga entre a borda e as letras é fixa: sem este acerto, as linhas quebrariam em outro lugar
        f, g = pintura.folga(o), pintura.folga(n)
        n.update(x=(o["x"] + f) * k + dx - g, y=(o["y"] + f) * k + dy - g, w=(o["w"] - 2 * f) * k + 2 * g, h=(o["h"] - 2 * f) * k + 2 * g)
    return n


def levar_linhas(linhas: list[dict], k: float, dx: float, dy: float) -> list[dict]:
    """O texto lido por OCR, que é guardado na posição do PDF original."""
    return [{**ln, "t": ln["t"] * k, "p": [[t, x * k + dx, y * k + dy, w * k] for t, x, y, w in ln["p"]]} for ln in linhas]


def _somada(a, pag: Pag, k, dx, dy, w, h, mostrar) -> list:
    """A medida que resulta de aplicar uma mudança a uma página que já pode ter outra (`a`)."""
    a = a or [1, 0, 0, pag.w, pag.h, None]
    q = a[0]
    vis = [-a[1] / q, -a[2] / q, (a[3] - a[1]) / q, (a[4] - a[2]) / q]
    if a[5]:
        vis = [max(vis[0], a[5][0]), max(vis[1], a[5][1]), min(vis[2], a[5][2]), min(vis[3], a[5][3])]
    n = [q * k, a[1] * k + dx, a[2] * k + dy, w, h, None if mostrar else a[5]]
    nova = [-n[1] / n[0], -n[2] / n[0], (w - n[1]) / n[0], (h - n[2]) / n[0]]
    if not mostrar and (nova[0] < vis[0] - FOLGA or nova[1] < vis[1] - FOLGA or nova[2] > vis[2] + FOLGA or nova[3] > vis[3] + FOLGA):
        n[5] = [round(v, 4) for v in vis]
    n[:3] = [1 if abs(n[0] - 1) < 1e-6 else n[0], round(n[1], 4), round(n[2], 4)]
    return n


def mudar(e: Estado, trocas, mostrar=False) -> Estado:
    """`trocas`: [(página, (k, dx, dy, w, h))], a partir de como cada uma está agora, sem o giro.
    `mostrar`: revela o que estava cortado."""
    medidas, objs, pags = dict(e.medidas), dict(e.objs), {}
    for pag, (k, dx, dy, w, h) in trocas:
        w, h = round(w, 3), round(h, 3)
        if pag.src != "branco":
            medidas[chave(pag)] = _somada(medidas.get(chave(pag)), pag, k, dx, dy, w, h, mostrar)
        if pag.uid in objs:
            objs[pag.uid] = tuple(levar(o, k, dx, dy) for o in objs[pag.uid])
        pags[pag.uid] = replace(pag, w=w, h=h)
    return replace(e, medidas=medidas, objs=objs, pags=tuple(pags.get(p.uid, p) for p in e.pags))


def corte(pag: Pag, r: QRectF) -> tuple:
    """Deixa à vista só `r`, em pontos da página como a pessoa vê."""
    r = pintura.exibicao(pag.w, pag.h, pag.rot).inverted()[0].mapRect(r)
    return 1, -r.x(), -r.y(), r.width(), r.height()


def folha_nova(pag: Pag, w: float, h: float, escalar=True) -> tuple:
    """Folha de w por h, como a pessoa vê, com a página no centro. `escalar`: aumenta ou diminui o conteúdo para caber."""
    if pag.rot % 180:
        w, h = h, w
    k = min(w / pag.w, h / pag.h) if escalar else 1
    k = 1 if abs(k - 1) < 1e-3 else k
    return k, (w - pag.w * k) / 2, (h - pag.h * k) / 2, w, h


# ---------------------------------------------------------------- no PDF
def _mu():
    return pymupdf.mupdf


def _numeros(o) -> list[float]:
    mu = _mu()
    return [mu.pdf_to_real(mu.pdf_array_get(o, i)) for i in range(mu.pdf_array_len(o))]


def _lista(doc, valores):
    mu = _mu()
    n = mu.pdf_new_array(doc, len(valores))
    for v in valores:
        mu.pdf_array_push(n, mu.pdf_new_real(v))
    return n


def _pares(doc, o, m):
    """Uma lista nova de pontos x, y: a antiga pode servir também a outra página ou anotação."""
    v = _numeros(o)
    return _lista(doc, [c for i in range(0, len(v) - 1, 2) for c in pymupdf.Point(v[i], v[i + 1]) * m])


def _anotacoes(d, pagina, m, k: float):
    mu, doc, vistos = _mu(), pymupdf._as_pdf_document(d), set()
    lista = mu.pdf_dict_gets(pagina, "Annots")
    for i in range(mu.pdf_array_len(lista)):
        a = mu.pdf_array_get(lista, i)
        if not mu.pdf_is_dict(a) or (n := mu.pdf_to_num(a)) and n in vistos:
            continue
        vistos.add(n)
        for c in PARES:
            if mu.pdf_is_array(o := mu.pdf_dict_gets(a, c)):
                mu.pdf_dict_puts(a, c, _pares(doc, o, m))
        for c in LISTAS:
            if mu.pdf_is_array(o := mu.pdf_dict_gets(a, c)):
                n = mu.pdf_new_array(doc, mu.pdf_array_len(o))
                for j in range(mu.pdf_array_len(o)):
                    mu.pdf_array_push(n, _pares(doc, mu.pdf_array_get(o, j), m))
                mu.pdf_dict_puts(a, c, n)
        if mu.pdf_is_array(o := mu.pdf_dict_gets(a, "RD")):
            mu.pdf_dict_puts(a, "RD", _lista(doc, [x * k for x in _numeros(o)]))
        bs = mu.pdf_dict_gets(a, "BS")
        if mu.pdf_is_dict(bs) and mu.pdf_is_number(x := mu.pdf_dict_gets(bs, "W")):
            bs = mu.pdf_copy_dict(bs)
            mu.pdf_dict_puts(bs, "W", mu.pdf_new_real(mu.pdf_to_real(x) * k))
            mu.pdf_dict_puts(a, "BS", bs)
        da = mu.pdf_dict_get_inheritable(a, mu.pdf_new_name("DA"))
        if mu.pdf_is_string(da):  # o tamanho da letra, que o leitor usa ao preencher o campo de novo
            t = re.sub(r"([\d.]+)(\s+Tf)", lambda x: f"{float(x[1]) * k:g}{x[2]}", mu.pdf_to_text_string(da))
            mu.pdf_dict_puts(a, "DA", mu.pdf_new_text_string(t))


def _texturas(d, pagina, m):
    """Degradês e texturas se medem pela página, e não pelo conteúdo: cada um precisa da sua cópia na nova escala."""
    mu, doc = _mu(), pymupdf._as_pdf_document(d)
    rec = mu.pdf_dict_get_inheritable(pagina, mu.pdf_new_name("Resources"))
    tem = mu.pdf_dict_gets(rec, "Pattern")
    if not mu.pdf_dict_len(tem):
        return
    novas = mu.pdf_new_dict(doc, 4)
    for i in range(mu.pdf_dict_len(tem)):
        nome, x = mu.pdf_dict_get_key(tem, i), mu.pdf_dict_get_val(tem, i)
        if not mu.pdf_is_dict(x):
            continue
        antes = mu.pdf_dict_gets(x, "Matrix")
        q = (pymupdf.Matrix(*_numeros(antes)) if mu.pdf_array_len(antes) == 6 else pymupdf.Matrix(1, 1)) * m
        n = mu.pdf_copy_dict(x)
        mu.pdf_dict_puts(n, "Matrix", _lista(doc, list(q)))
        n = mu.pdf_add_stream(doc, mu.pdf_load_raw_stream(x), n, 1) if mu.pdf_is_stream(x) else mu.pdf_add_object(doc, n)
        mu.pdf_dict_put(novas, nome, n)
    rec = mu.pdf_copy_dict(rec)
    mu.pdf_dict_puts(rec, "Pattern", novas)
    mu.pdf_dict_puts(pagina, "Resources", rec)


def _caixa(d, x, nome, r):
    d.xref_set_key(x, nome, "[" + " ".join(f"{v:.4f}".rstrip("0").rstrip(".") for v in (r.x0, r.y0, r.x1, r.y1)) + "]")


def _pagina(d, idx: int, medida: list):
    """Aplica a medida. Devolve (xref, matriz) se a escala mudou: os destinos que apontam para ela precisam ir junto."""
    k, dx, dy, w, h, recorte = medida
    p = d[idx]
    x, giro = p.xref, p.rotation
    if giro:
        p.set_rotation(0)
    tm = pymupdf.Matrix(p.transformation_matrix)
    media, inv = pymupdf.Rect(p.mediabox), ~tm
    antes = depois = ""
    if recorte:
        r = (pymupdf.Rect(recorte) * inv).normalize()
        antes, depois = f"{r.x0:.4f} {r.y0:.4f} {r.width:.4f} {r.height:.4f} re W n\n", "Q"
    m = None
    if k == 1:
        r = (pymupdf.Rect(-dx, -dy, w - dx, h - dy) * inv).normalize()
        media |= r
    else:
        m = tm * pymupdf.Matrix(k, 0, 0, k, dx, dy) * pymupdf.Matrix(1, 0, 0, -1, 0, h)
        antes, depois = " ".join(f"{v:.6f}" for v in m) + " cm\n" + antes, "Q"
        r = pymupdf.Rect(0, 0, w, h)
        media = (media * m).normalize() | r
    if depois:
        p.wrap_contents()
        pymupdf.TOOLS._insert_contents(p, b"q " + antes.encode(), False)
        pymupdf.TOOLS._insert_contents(p, b"\nQ", True)
    if m:
        o = _mu().pdf_load_object(pymupdf._as_pdf_document(d), x)
        _anotacoes(d, o, m, m.a)
        _texturas(d, o, m)
        for nome in ("BleedBox", "TrimBox", "ArtBox"):
            if _mu().pdf_is_array(v := _mu().pdf_dict_gets(o, nome)):
                _mu().pdf_dict_puts(o, nome, _pares(pymupdf._as_pdf_document(d), v, m))
        if d.xref_get_key(x, "UserUnit")[0] != "null":
            d.xref_set_key(x, "UserUnit", "null")
    p = None  # a página já lida ainda tem a medida antiga
    _caixa(d, x, "MediaBox", media)
    _caixa(d, x, "CropBox", r)
    if giro:
        d.xref_set_key(x, "Rotate", str(giro))
    if d.xref_get_key(x, "Thumb")[0] != "null":
        d.xref_set_key(x, "Thumb", "null")
    return (x, m) if m else None


def _destinos(d, mudadas: dict):
    """Links, sumário e nomes que levam a um ponto de uma página que mudou de escala."""
    def troca(a):
        m = mudadas.get(int(a[1]))
        if not m:
            return a[0]
        v = a[3].split()

        def num(i, eixo):
            try:
                c = float(v[i])
            except (IndexError, ValueError):  # null: o leitor mantém a posição em que está
                return
            v[i] = f"{(pymupdf.Point(c, 0) * m).x if eixo == 'x' else (pymupdf.Point(0, c) * m).y:.3f}"
        for i, eixo in enumerate({"XYZ": "xy", "FitH": "y", "FitBH": "y", "FitV": "x", "FitBV": "x", "FitR": "xyxy"}[a[2]]):
            num(i, eixo)
        return f"[{a[1]} 0 R/{a[2]} {' '.join(v)}]"
    for x in range(1, d.xref_length()):
        try:
            s = d.xref_object(x, compressed=True, ascii=True)
        except Exception:
            continue
        if "/XYZ" in s or "/Fit" in s:
            n = _DESTINO.sub(troca, s)
            if n != s and not d.xref_is_stream(x):
                d.update_object(x, n)


def aplicar(d, medidas: dict[int, list]):
    """Leva as medidas ao PDF, que tem de estar como no arquivo de origem."""
    mudadas, feitas = {}, set()
    for i, m in sorted(medidas.items()):
        if 0 <= i < d.page_count and (x := d.page_xref(i)) not in feitas:
            feitas.add(x)
            if r := _pagina(d, i, m):
                mudadas[r[0]] = r[1]
    if mudadas:
        _destinos(d, mudadas)
