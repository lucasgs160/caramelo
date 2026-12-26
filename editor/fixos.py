"""Numeração de páginas e marca-d'água.

São uma configuração do documento (`Estado.fixos`), e não objetos soltos: acompanham páginas novas,
movidas e excluídas. No PDF viram texto comum da página, com uma referência que permite mudá-las depois.
"""
from __future__ import annotations

import json
import math
import re

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter

from . import pintura
from .anonimizar import recurso
from .idioma import tr
from .tardio import pymupdf

CHAVE, CHAVE_PAG = "EditorPDFFixos", "EditorPDFFixo"
FORMATOS = [("1", "{n}"), ("1 / 10", "{n} / {t}"), (tr("Página 1"), tr("Página {n}")), (tr("Página 1 de 10"), tr("Página {n} de {t}")),
            ("– 1 –", "– {n} –"), ("i, ii, iii", "{r}")]
POSICOES = [(tr("Embaixo, no centro"), "base_centro"), (tr("Embaixo, à direita"), "base_dir"), (tr("Embaixo, à esquerda"), "base_esq"),
            (tr("Em cima, no centro"), "topo_centro"), (tr("Em cima, à direita"), "topo_dir"), (tr("Em cima, à esquerda"), "topo_esq")]
NUM = {"formato": "{n}", "pos": "base_centro", "da": 1, "primeiro": 1, "tam": 10.0, "cor": "#1d2430"}
MARCA = {"texto": tr("RASCUNHO"), "opac": .18, "giro": True, "cor": "#6b7280", "tam": 0}
MARGEM = 28


def aceita(texto: str) -> bool:
    """A letra usada nestes textos cobre o português e as línguas da Europa ocidental."""
    try:
        texto.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def romano(n: int) -> str:
    s = ""
    for v, r in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
                 (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        s, n = s + r * (n // v), n % v
    return s


def itens(fixos: dict, pag, i: int, total: int) -> list[dict]:
    """Textos da página i, em pontos da página como a pessoa a vê (com a rotação)."""
    w, h = pag.tam
    saida = []
    m = fixos.get("marca")
    if m and m["texto"].strip():
        t = " ".join(m["texto"].split())
        ang = math.degrees(math.atan2(h, w)) if m["giro"] else 0
        diag = math.hypot(w, h) * .74 if m["giro"] else w * .8
        tam = m["tam"] or min(120, diag / max(.1, pymupdf.get_text_length(t, "hebo", 1)))
        larg = pymupdf.get_text_length(t, "hebo", tam)
        a = math.radians(ang)
        dx, dy = -larg / 2, tam * .36
        saida.append({"texto": t, "x": w / 2 + dx * math.cos(a) + dy * math.sin(a),
                      "y": h / 2 - dx * math.sin(a) + dy * math.cos(a), "tam": tam, "ang": ang, "cor": m["cor"],
                      "opac": m["opac"], "negrito": True})
    c = fixos.get("num")
    if c and i + 1 >= c["da"]:
        n = i + 1 - c["da"] + c["primeiro"]
        t = c["formato"].format(n=n, t=total - c["da"] + c["primeiro"], r=romano(n))
        larg = pymupdf.get_text_length(t, "helv", c["tam"])
        lado = c["pos"].split("_")[1]
        x = {"esq": MARGEM + 8, "dir": w - MARGEM - 8 - larg, "centro": (w - larg) / 2}[lado]
        y = h - MARGEM if c["pos"].startswith("base") else MARGEM + c["tam"] * .72
        saida.append({"texto": t, "x": x, "y": y, "tam": c["tam"], "ang": 0, "cor": c["cor"], "opac": 1, "negrito": False})
    return saida


_ordem = (None, {})


def indice(pags, uid: str) -> int:
    """Posição da página, sem percorrer o livro a cada desenho."""
    global _ordem
    if _ordem[0] is not pags:
        _ordem = (pags, {p.uid: k for k, p in enumerate(pags)})
    return _ordem[1].get(uid, 0)


def pintar(p: QPainter, e, pag, escuro=False):
    """Desenha na tela ou no papel; o pintor está nas coordenadas da página como vista."""
    if not e.fixos:
        return
    for t in itens(e.fixos, pag, indice(e.pags, pag.uid), len(e.pags)):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(t["opac"])
        p.translate(t["x"], t["y"])
        p.rotate(-t["ang"])
        f = QFont("Arial")
        f.setPixelSize(100)
        f.setBold(t["negrito"])
        f.setHintingPreference(QFont.PreferNoHinting)
        p.setFont(f)
        p.setPen(pintura.cor_na_tela(t["cor"], escuro))
        p.scale(t["tam"] / 100, t["tam"] / 100)
        p.drawText(QPointF(0, 0), t["texto"])
        p.restore()


# ---------------------------------------------------------------- PDF
class Gravador:
    def __init__(self, d, e, soltos: bool):
        self.d, self.e, self.soltos = d, e, soltos
        self.fontes, self.gs = {}, {}

    def _novo(self, texto):
        x = self.d.get_new_xref()
        self.d.update_object(x, texto)
        return x

    def pagina(self, p, pag):
        d = self.d
        inv = pintura.exibicao(pag.w, pag.h, pag.rot).inverted()[0]
        tm = ~p.transformation_matrix

        def ponto(x, y):
            q = inv.map(QPointF(x, y))
            return pymupdf.Point(q.x(), q.y()) * tm
        s, fontes, gs = [], {}, {}
        for t in itens(self.e.fixos, pag, indice(self.e.pags, pag.uid), len(self.e.pags)):
            a = math.radians(t["ang"])
            o = ponto(t["x"], t["y"])
            u = ponto(t["x"] + math.cos(a), t["y"] - math.sin(a)) - o
            v = ponto(t["x"] - math.sin(a), t["y"] - math.cos(a)) - o
            nome = "CarFb" if t["negrito"] else "CarF"
            if nome not in self.fontes:
                self.fontes[nome] = self._novo("<</Type/Font/Subtype/Type1/BaseFont/Helvetica%s/Encoding/WinAnsiEncoding>>"
                                               % ("-Bold" if t["negrito"] else ""))
            fontes[nome] = self.fontes[nome]
            k = f"CarG{round(t['opac'] * 100)}"
            if k not in self.gs:
                self.gs[k] = self._novo(f"<</Type/ExtGState/ca {t['opac']:.2f}/CA {t['opac']:.2f}>>")
            gs[k] = self.gs[k]
            cor = QColor(t["cor"])
            s.append("q /%s gs %.3f %.3f %.3f rg BT /%s %.3f Tf %.5f %.5f %.5f %.5f %.3f %.3f Tm <%s> Tj ET Q" % (
                k, cor.redF(), cor.greenF(), cor.blueF(), nome, t["tam"], u.x, u.y, v.x, v.y, o.x, o.y,
                t["texto"].encode("cp1252", "replace").hex()))
        if not s:
            return
        if not p.is_wrapped:
            p.wrap_contents()
        x = pymupdf.TOOLS._insert_contents(p, b" ", True)
        d.update_stream(x, "\n".join(s).encode())
        recurso(d, p, "Font", fontes)
        recurso(d, p, "ExtGState", gs)
        if not self.soltos:
            d.xref_set_key(p.xref, CHAVE_PAG, f"{x} 0 R")

    def fim(self):
        self.d.xref_set_key(self.d.pdf_catalog(), CHAVE,
                            "null" if self.soltos else pymupdf.get_pdf_str(json.dumps(self.e.fixos)))


def extrair(d) -> dict:
    """Tira das páginas a numeração e a marca feitas aqui, para voltarem editáveis."""
    cat = d.pdf_catalog()
    t, v = d.xref_get_key(cat, CHAVE)
    if t != "string":
        return {}
    d.xref_set_key(cat, CHAVE, "null")
    try:
        lido = json.loads(v)
        fixos = {k: {**base, **lido[k]} for k, base in (("num", NUM), ("marca", MARCA)) if k in lido}
        itens(fixos, _Folha, 0, 1)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}
    onde = {}
    for i in range(d.page_count):
        x = d.page_xref(i)
        t, v = d.xref_get_key(x, CHAVE_PAG)
        if t != "xref":
            continue
        n = int(v.split()[0])
        t, cs = d.xref_get_key(x, "Contents")
        cs = [int(c) for c in re.findall(r"(\d+) 0 R", cs)]
        if t != "array" or n not in cs:
            return {}  # outro programa juntou os textos à página: ficam como parte dela
        onde[x] = [c for c in cs if c != n]
    for x, cs in onde.items():
        d.xref_set_key(x, "Contents", "[" + " ".join(f"{c} 0 R" for c in cs) + "]")
        d.xref_set_key(x, CHAVE_PAG, "null")
    return fixos


class _Folha:
    tam = (595, 842)
