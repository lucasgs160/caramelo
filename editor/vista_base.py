"""Estilos e medidas que as partes da área de leitura compartilham."""
from __future__ import annotations

from PySide6.QtCore import QPointF

from . import pintura

MIME = "application/x-editor-pdf"
ESTILOS = {
    "grifo": {"cor": "#ffe45c", "opac": 1.0}, "marca": {"cor": "#ffe45c", "esp": 14.0, "opac": 1.0},
    "sublinhado": {"cor": "#d62f2f", "opac": 1.0}, "riscado": {"cor": "#d62f2f", "opac": 1.0},
    "tinta": {"cor": "#1f5fd6", "esp": 2.0, "opac": 1.0}, "nota": {"cor": "#ffe45c", "opac": 1.0},
    "forma": {"cor": "#d62f2f", "esp": 2.0, "opac": 1.0, "fundo": ""},
    "texto": {"cor": "#1d2430", "fonte": "Arial", "tam": 12.0, "alinhar": "esq", "negrito": False,
              "italico": False, "fundo": "", "traco": "", "esp": 1.0, "opac": 1.0},
    "imagem": {"opac": 1.0}, "assinatura": {"opac": 1.0, "tam": 10.0}, "anon": {},
}


def ajustar_altura(o: dict, alt: float):
    """Muda a altura mantendo o topo no lugar, mesmo com o objeto girado."""
    g = pintura.giro(o)
    topo = g.map(QPointF(o["x"], o["y"]))
    o["h"] = alt
    depois = pintura.giro(o).map(QPointF(o["x"], o["y"]))
    o["x"] += topo.x() - depois.x()
    o["y"] += topo.y() - depois.y()
