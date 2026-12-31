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
        self.par = None  # janela_lados.Par, quando está lado a lado com outra
        self.visao: dict | None = None  # posição a restaurar, se não for a guardada no PDF: com ele nos dois lados, cada um tem a sua
        self.posicionada = False  # a página só vai para o lugar depois que a janela aparece
        self.abrindo = False

    def guardar_posicao(self) -> dict:
        """Onde a leitura está. Se ainda não chegou lá, onde deveria estar: fechar o app logo ao abrir não perde a página."""
        if self.vista and self.posicionada:
            return self.vista.guardar_posicao()
        return self.visao or (self.aba.visao if self.aba else {})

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
