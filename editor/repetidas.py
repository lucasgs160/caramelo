"""Acha páginas vazias e páginas iguais a outra. A pessoa confere e escolhe quais excluir."""
from __future__ import annotations

import json
import time
from dataclasses import replace

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QProgressBar, QPushButton,
                               QVBoxLayout)

from . import tema
from .dialogos import _botoes, _justa, _texto
from .extrair import MINI, PintorImagem
from .idioma import tr, trn
from .pecas import Dialogo
from .pdfio import compor
from .tardio import np

ESCALA = 100 / 72  # 100 pontos por polegada: a menor letra ainda deixa marca
FALHO = 6  # de 255: diferença que a compressão de uma foto deixa e ninguém vê


def _cinza(img: QImage):
    img = img.convertToFormat(QImage.Format_Grayscale8)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width()].astype(np.int16)


def _blocos(a, n: int):
    h, w = a.shape[0] // n * n, a.shape[1] // n * n
    return a[:h, :w].reshape(h // n, n, w // n, n)


def sem_tinta(a, escaneada: bool) -> bool:
    """`a`: a página em tons de cinza. Na escaneada, sombra da borda, poeira e o verso que transparece não contam."""
    if not escaneada:
        return int(a.max()) - int(a.min()) <= 2
    m, n = max(1, round(a.shape[0] * .04)), max(1, round(a.shape[1] * .04))
    a = a[m:-m, n:-n]
    escuro = np.abs(a - int(np.median(a))) > 60
    return not (_blocos(escuro, 6).sum((1, 3)) >= 6).any()


class Busca:
    """Olha uma página por vez, na ordem. Guarda de cada uma o bastante para comparar com as seguintes."""

    def __init__(self, aba):
        self.aba, self.e = aba, replace(aba.estado, fixos={})  # número de página e marca-d'água não contam
        self.vistas: dict[tuple, list] = {}  # medida e textos -> [(índice, resumo, página)]

    def _textos(self, pag) -> tuple:
        """O que a imagem não mostra por inteiro: letras, comentários, campos e anotações da apresentação."""
        a, e = self.aba.acervo, self.e
        objs = [{k: v for k, v in o.items() if k not in ("id", "data", "autor")} for o in e.da_pagina(pag.uid)]
        return ("".join(l.c for l in a.letras(pag) if not l.c.isspace()), tuple(x["nota"] for x in a.anotacoes(pag)),
                tuple((c["nome"], str(a.valor(c))) for c in a.campos_da(pag)), json.dumps(objs, sort_keys=True, default=str) if objs else "", e.falas.get(pag.uid, ""))

    def ver(self, i: int):
        """"vazia", o índice da primeira página igual a esta, ou None."""
        a, pag = self.aba.acervo, self.e.pags[i]
        textos = self._textos(pag)
        img = _cinza(compor(a, self.e, i, ESCALA, self.aba.imagens, "tela"))
        if not any(textos) and sem_tinta(img, a.escaneada(pag)):
            return "vazia"
        fino = _blocos(img, 4).mean((1, 3)).astype(np.uint8)
        k = max(1, min(fino.shape) // 10)
        grosso = _blocos(fino.astype(np.float32), k).mean((1, 3)).ravel()
        iguais = self.vistas.setdefault((tuple(round(v) for v in pag.tam), img.shape, textos), [])
        if iguais:
            perto = np.abs(np.stack([g for _, g, _ in iguais]) - grosso).max(1) <= FALHO
            for n in np.flatnonzero(perto):
                if int(np.abs(iguais[n][2].astype(np.int16) - fino).max()) <= FALHO:
                    return iguais[n][0]
        iguais.append((i, grosso, fino))
        return None


class DialogoRepetidas(Dialogo):
    """`marcadas()`: os índices das páginas a excluir."""

    def __init__(self, aba, pai=None):
        super().__init__(pai)
        self.aba, self.busca, self._i, self.falhas = aba, Busca(aba), 0, 0
        self.setWindowTitle(tr("Páginas vazias ou repetidas"))
        self.resize(820, 580)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        self.explica = _texto(tr("Confira antes de excluir: saem só as páginas marcadas."), "")
        v.addWidget(self.explica)
        h = QHBoxLayout()
        h.setSpacing(16)
        v.addLayout(h, 1)
        self.lista = QListWidget()
        self.lista.setObjectName("capas")
        self.lista.setAccessibleName(tr("Páginas encontradas"))
        self.lista.setViewMode(QListWidget.IconMode)
        self.lista.setMovement(QListWidget.Static)
        self.lista.setResizeMode(QListWidget.Adjust)
        self.lista.setSelectionMode(QAbstractItemView.SingleSelection)
        self.lista.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.lista.setItemDelegate(PintorImagem(self.lista, apagar=False))
        self.lista.setGridSize(PintorImagem.TAM)
        self.lista.setMouseTracking(True)
        self.lista.itemChanged.connect(lambda _: self._contar())
        self.lista.itemClicked.connect(lambda i: i.setCheckState(Qt.Unchecked if i.checkState() == Qt.Checked else Qt.Checked))
        self.lista.currentItemChanged.connect(lambda i, _: self._ver(i))
        h.addWidget(self.lista, 1)
        lado = QVBoxLayout()
        self.grande = QLabel()
        self.grande.setFixedSize(300, 380)
        self.grande.setAlignment(Qt.AlignCenter)
        self.legenda = _texto("")
        self.legenda.setAlignment(Qt.AlignHCenter)
        self.legenda.setFixedWidth(300)
        lado.addWidget(self.grande)
        lado.addWidget(self.legenda)
        lado.addStretch()
        h.addLayout(lado)
        self.barra = QProgressBar()
        self.barra.setRange(0, len(aba.estado.pags))
        self.barra.setTextVisible(False)
        v.addWidget(self.barra)
        b = QHBoxLayout()
        self.b_vazias, self.b_repetidas, self.b_nenhuma = QPushButton(tr("Marcar as vazias")), QPushButton(tr("Marcar as repetidas")), QPushButton(tr("Desmarcar todas"))
        for x, quais in ((self.b_vazias, "vazia"), (self.b_repetidas, "igual"), (self.b_nenhuma, "")):
            x.setAutoDefault(False)
            x.setEnabled(False)
            x.clicked.connect(lambda _=False, q=quais: self._marcar(q))
            b.addWidget(x)
        b.addStretch()
        v.addLayout(b)
        self.recado = _texto(tr("Procurando…"))
        v.addWidget(self.recado)
        self.b_nao, self.b_ir = _botoes(self, (tr("Cancelar"), self.reject), (tr("Excluir"), self.accept))
        self.b_ir.setEnabled(False)
        self._relogio = QTimer(self)
        self._relogio.timeout.connect(self._passo)
        self._relogio.start(0)
        self.finished.connect(self._relogio.stop)

    def _passo(self):
        fim, n = time.monotonic() + .03, len(self.aba.estado.pags)
        while self._i < n and time.monotonic() < fim:
            i = self._i
            self._i += 1
            try:
                r = self.busca.ver(i)
            except Exception:  # uma página que não abre não é vazia nem repetida
                self.falhas += 1
                continue
            if r is not None:
                self._por(i, r)
        self.barra.setValue(self._i)
        if self._i >= n:
            self._relogio.stop()
            self.barra.hide()
            self._contar()
            if not self.lista.count():
                self._nada()

    def _nada(self):
        """Sem o que conferir, fica só a resposta."""
        for w in (self.explica, self.lista, self.grande, self.legenda, self.b_vazias, self.b_repetidas, self.b_nenhuma, self.b_ir):
            w.hide()
        self.b_nao.setText(tr("Fechar"))
        self.b_nao.setFocus()
        self.resize(420, 0)
        _justa(self)

    def _imagem(self, i, w, h) -> QImage:
        pw, ph = self.aba.estado.pags[i].tam
        dpr = self.devicePixelRatioF()
        img = compor(self.aba.acervo, self.aba.estado, i, min(w / pw, h / ph) * dpr, self.aba.imagens, "tela")
        img.setDevicePixelRatio(dpr)
        return img

    def _por(self, i, r):
        t = tr("Vazia") if r == "vazia" else tr("Igual à página {0}", r + 1)
        item = QListWidgetItem(f"{tr('Página {0}', i + 1)}\n{t}")
        item.setData(Qt.UserRole, i)
        item.setData(Qt.UserRole + 1, self._imagem(i, MINI, MINI))
        item.setData(Qt.UserRole + 2, r)
        item.setData(Qt.AccessibleTextRole, f"{tr('Página {0}', i + 1)}, {t}")
        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked)
        self.lista.blockSignals(True)
        self.lista.addItem(item)
        self.lista.blockSignals(False)
        if self.lista.count() == 1:
            self.lista.setCurrentRow(0)

    def _ver(self, item):
        if item:
            img = self._imagem(item.data(Qt.UserRole), 296, 376)
            p = QPainter(img)
            p.setPen(QColor(tema.C["fraco"]))  # sem a borda, a página branca some no tema claro
            p.drawRect(QRectF(0, 0, img.width() / img.devicePixelRatio() - 1, img.height() / img.devicePixelRatio() - 1))
            p.end()
            self.grande.setPixmap(QPixmap.fromImage(img))
            self.legenda.setText(item.text().replace("\n", ". "))

    def _itens(self):
        return [self.lista.item(k) for k in range(self.lista.count())]

    def marcadas(self) -> list[int]:
        return [i.data(Qt.UserRole) for i in self._itens() if i.checkState() == Qt.Checked]

    def _marcar(self, quais: str):
        self.lista.blockSignals(True)
        for i in self._itens():
            if not quais:
                i.setCheckState(Qt.Unchecked)
            elif (i.data(Qt.UserRole + 2) == "vazia") == (quais == "vazia"):
                i.setCheckState(Qt.Checked)
        self.lista.blockSignals(False)
        self.lista.viewport().update()
        self._contar()

    def _contar(self):
        if self._i < len(self.aba.estado.pags):
            return
        itens, n = self._itens(), len(self.marcadas())
        vazias = sum(i.data(Qt.UserRole + 2) == "vazia" for i in itens)
        self.b_vazias.setEnabled(vazias > 0)
        self.b_repetidas.setEnabled(len(itens) > vazias)
        self.b_nenhuma.setEnabled(n > 0)
        todas = n == len(self.aba.estado.pags)
        self.b_ir.setEnabled(n > 0 and not todas)
        self.b_ir.setText(trn(n, "Excluir {0} página", "Excluir {0} páginas") if n else tr("Excluir"))
        if not itens:
            t = tr("Nenhuma página vazia ou repetida.")
        elif todas:
            t = tr("O PDF precisa ficar com ao menos uma página. Desmarque uma delas.")
        else:
            t = trn(vazias, "{0} página vazia", "{0} páginas vazias") + ", " + trn(len(itens) - vazias, "{0} repetida.", "{0} repetidas.")
        if self.falhas:
            t += " " + trn(self.falhas, "{0} página não pôde ser lida e ficou de fora.", "{0} páginas não puderam ser lidas e ficaram de fora.")
        self.recado.setText(t)
