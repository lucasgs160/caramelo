"""Funções extras: as que precisam de um arquivo grande, fora do instalador comum.

`EXTRAS` é a lista única: a janela daqui, o aviso do primeiro uso e as caixas do instalador (empacotar/gerar.py) partem dela.
O endereço, o tamanho e o SHA-256 de cada arquivo estão em recorte.py.
"""
from __future__ import annotations

from typing import NamedTuple

from PySide6.QtWidgets import QDialog, QFrame, QGridLayout, QMessageBox, QPushButton, QVBoxLayout

from . import recorte
from .dialogos import _botoes, _justa, _texto
from .idioma import tr
from .local import TEM_FORMATOS
from .pecas import Dialogo


class Extra(NamedTuple):
    chave: str  # a que o instalador aceita em /EXTRAS=
    nome: str
    texto: str
    arquivos: tuple[str, ...]


EXTRAS = (
    Extra("fundo", tr("Retirar o fundo de fotos"), tr("Separa a pessoa ou o objeto do fundo, no editor de imagem. Papel, gráfico e outros fundos lisos não precisam deste extra."),
          (recorte.FUNDO,)),
    Extra("elemento", tr("Escolher um elemento da imagem"), tr("Isola o que você clicar, no editor de imagem."), (recorte.OLHO, recorte.MAO)),
    Extra("formatos", tr("Salvar em PDF/A e PDF/X"), tr("Gera uma cópia para arquivar, protocolar ou enviar à gráfica. Usa o Ghostscript."), (recorte.PACOTE,)),
)
FORMATOS = EXTRAS[-1]


def mb(nomes) -> int:
    return round(sum(recorte.ARQUIVOS[n][0] for n in nomes) / 1e6)


def faltam(e: Extra) -> list[str]:
    """Só pelo tamanho, para a janela abrir na hora. O conteúdo é conferido a cada uso."""
    return [n for n in e.arquivos if not _ocupa(n)]


def _ocupa(n) -> int:
    """Os bytes no disco do arquivo baixado, ou do que ficou no lugar dele. Zero se não há nenhum."""
    for nome, tam in ((n, recorte.ARQUIVOS[n][0]), *([recorte.DEPOIS[n]] if n in recorte.DEPOIS else [])):
        for p in recorte.PASTAS:
            try:
                if (p / nome).stat().st_size == tam:
                    return tam
            except OSError:
                pass
    return 0


def ocupa(e: Extra) -> int:
    return round(sum(map(_ocupa, e.arquivos)) / 1e6)


def remover(e: Extra):
    """OSError se algum arquivo não puder ser apagado."""
    recorte.soltar()
    for p in recorte.PASTAS:
        for n in e.arquivos:
            for nome in (n, *recorte.DEPOIS.get(n, ())[:1]):
                (p / nome).unlink(missing_ok=True)


class DialogoExtras(Dialogo):
    """O que cada extra faz, quanto ocupa e se está instalado."""

    def __init__(self, pai=None):
        super().__init__(pai)
        self.setWindowTitle(tr("Funções extras"))
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        v.addWidget(_texto(tr("Estas funções usam arquivos grandes, que não vêm no instalador comum. Depois de baixados, elas funcionam sem internet."), ""))
        self.linhas = []
        for e in EXTRAS if TEM_FORMATOS else [e for e in EXTRAS if e is not FORMATOS]:
            linha = QFrame()
            linha.setObjectName("linhaLado")
            linha.setFixedHeight(1)
            v.addWidget(linha)
            g = QGridLayout()
            g.setHorizontalSpacing(16)
            g.setVerticalSpacing(2)
            g.setColumnStretch(0, 1)
            nome, situacao, b = _texto(e.nome, "titulo"), _texto(""), QPushButton()
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, e=e: self._agir(e))
            g.addWidget(nome, 0, 0)
            g.addWidget(_texto(e.texto), 1, 0)
            g.addWidget(situacao, 2, 0)
            g.addWidget(b, 0, 1, 3, 1)
            v.addLayout(g)
            self.linhas.append((e, situacao, b))
        self.recado = _texto("", "aviso")
        self.recado.hide()
        v.addWidget(self.recado)
        v.addStretch()  # a folga fica aqui, e não entre os textos
        self.b_fechar, = _botoes(self, (tr("Fechar"), self.accept))
        self._situar()

    def showEvent(self, e):
        super().showEvent(e)
        _justa(self)

    def _situar(self):
        for e, situacao, b in self.linhas:
            f = faltam(e)
            situacao.setText(tr("Não instalado") if f else tr("Instalado, ocupa {0} MB", ocupa(e)))
            b.setText(tr("Baixar {0} MB", mb(f)) if f else tr("Remover"))
            b.setAccessibleName(f"{b.text()}: {e.nome}")

    def _agir(self, e: Extra):
        self.recado.hide()
        if f := faltam(e):
            from .baixar import DialogoModelo
            d = DialogoModelo(f, self, tr("O seu PDF não sai do computador.") if e is FORMATOS else None)
            d.setWindowTitle(e.nome)
            d.baixar()  # o botão já disse o tamanho
            d.exec()
        elif self._confirmar(e):
            try:
                remover(e)
            except OSError as erro:
                self.recado.setText(tr("Não foi possível remover. {0}", erro.strerror))
                self.recado.show()
        self._situar()
        _justa(self)

    def _confirmar(self, e: Extra) -> bool:
        m = QMessageBox(QMessageBox.Question, tr("Remover"), tr("Remover “{0}”?", e.nome), parent=self)
        m.setInformativeText(tr("Isso libera {0} MB. Se você usar a função de novo, o Caramelo oferece baixar.", ocupa(e)))
        sim = m.addButton(tr("Remover"), QMessageBox.AcceptRole)
        nao = m.addButton(tr("Cancelar"), QMessageBox.RejectRole)
        m.setDefaultButton(nao)
        m.exec()
        return m.clickedButton() is sim
