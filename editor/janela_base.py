"""Nomes e a aba, que as partes da janela compartilham."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QSplitter

from . import ocr
from .idioma import tr
from .paineis import Painel
from .painel_campos import PainelCampos
from .vista import Vista

NOMES = {"grifo": tr("Marca-texto"), "marca": tr("Marca-texto livre"), "sublinhado": tr("Sublinhado"), "riscado": tr("Riscado"), "tinta": tr("Caneta"),
         "nota": tr("Comentário"), "texto": tr("Texto"), "imagem": tr("Imagem"), "forma": tr("Forma"), "assinatura": tr("Assinatura"), "anon": tr("Anonimizar")}
DE_GRIFO = {"grifo", "marca", "nota"}


class Guia:
    def __init__(self, info=None, aba=None):
        self.info, self.aba = info, aba
        self.vista: Vista | None = None
        self.painel: Painel | None = None
        self.campos: PainelCampos | None = None
        self.widget: QSplitter | None = None
        self.leitor: ocr.Leitor | None = None

    @property
    def nome(self):
        return self.aba.nome if self.aba else self.info["nome"]

    @property
    def sujo(self):
        return self.aba.sujo if self.aba else self.info["sujo"]

    @property
    def caminho(self):
        return self.aba.caminho if self.aba else Path(self.info["caminho"]) if self.info["caminho"] else None

    @property
    def pasta(self):
        return self.aba.pasta if self.aba else self.info["pasta"]
