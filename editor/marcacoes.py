"""Lista de marcações: marca-texto, sublinhado, riscado e comentários, inclusive os de outros programas."""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate,
                               QToolButton, QVBoxLayout, QWidget)

from . import pintura, tema
from .anonimizar import separar
from .idioma import tr
from .modelo import DE_TEXTO
from .pecas import em_linhas, sem_formato
from .tardio import np

ENTRAM = DE_TEXTO | {"marca", "nota"}  # caneta, formas, imagens e caixas de texto ficam fora
TIPOS = {"grifo": tr("Marca-texto"), "marca": tr("Marca-texto livre"), "sublinhado": tr("Sublinhado"), "riscado": tr("Riscado"), "nota": tr("Comentário")}

CORES = 8  # no filtro
PARECIDAS = 40  # diferença de cor, somando vermelho, verde e azul, que a pessoa não distingue em uma amostra


def _limites(quads) -> QRectF:
    xs, ys = [x for q in quads for x in q[0::2]], [y for q in quads for y in q[1::2]]
    return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def familias(cores) -> dict:
    """{cor: a que a representa no filtro}: o amarelo de um programa e o de outro contam como um só."""
    saida, chefes = {}, []
    for c in cores:
        q = QColor(c)
        igual = next((h for h in chefes if sum(abs(a - b) for a, b in zip(q.getRgb()[:3], QColor(h).getRgb()[:3])) <= PARECIDAS), None)
        if igual is None:
            chefes.append(c)
        saida[c] = igual or c
    return saida


def colher(acervo, pag, objs) -> list[dict]:
    """As marcações de uma página, na ordem de leitura. O que está sob uma tarja de anonimizar não entra."""
    itens = []
    for o in separar(objs)[1]:
        if o["t"] in ENTRAM:
            itens.append({"id": o["id"], "t": o["t"], "cor": o["cor"], "quads": o.get("quads") or [], "ret": _limites(o["quads"]) if o.get("quads") else pintura.caixa(o),
                          "nota": o.get("texto" if o["t"] == "nota" else "nota") or ""})
    itens += acervo.marcacoes(pag, objs)
    if not itens:
        return []
    centros, trechos = acervo.sob_quads(pag, [m["quads"] for m in itens])
    for m, (ini, t) in zip(itens, trechos):
        m["trecho"] = t
        if t and m["nota"].split() == t.split():
            m["nota"] = ""  # há programas que copiam o trecho para o comentário
        if ini is None:  # sem texto embaixo: entra perto da letra mais próxima
            c = m["ret"].topLeft()
            ini = int(np.argmin((centros[:, 0] - c.x()) ** 2 + (centros[:, 1] - c.y()) ** 2)) if len(centros) else 0
        m["ordem"] = (ini, m["ret"].top(), m["ret"].left())
    return sorted(itens, key=lambda m: m["ordem"])


class Colhedor(QThread):
    """Lê as páginas fora da interface, porque um livro pode ter milhares delas."""
    leu = Signal(dict)  # uid -> (chave, marcações)
    PASSO = .4  # segundos entre os avisos

    def __init__(self, acervo):
        super().__init__()
        self.acervo, self.tarefas = acervo, []

    def ler(self, tarefas):
        self.parar()
        self.tarefas = tarefas
        self.start()

    def parar(self):
        self.requestInterruption()
        self.wait()

    def run(self):
        feito, t = {}, time.monotonic()
        for n, (pag, chave) in enumerate(self.tarefas):
            if self.isInterruptionRequested():
                break
            try:
                feito[pag.uid] = chave, colher(self.acervo, pag, chave[0])
            except Exception:  # página danificada: as outras continuam
                feito[pag.uid] = chave, []
            if time.monotonic() - t > self.PASSO:
                self.leu.emit(feito)
                feito, t = {}, time.monotonic()
            if n % 25 == 24:
                self.msleep(1)  # a tela também usa o motor de PDF
        self.leu.emit(feito)


def partes(fm, larg, m) -> tuple[int, int]:
    """(linhas do trecho, linhas do comentário) em uma lista de largura `larg`."""
    def conta(t, w):
        return 0 if not t else 1 if fm.horizontalAdvance(t[:200]) <= w else 2
    return conta(m["texto"], larg - 28), conta(m["dito"], larg - 48)


def altura(fm, larg, m) -> int:
    return fm.lineSpacing() * (sum(partes(fm, larg, m)) + m["primeira"]) + 12 + (6 if m["primeira"] else 0)


class PintorMarca(QStyledItemDelegate):
    """Faixa com a cor, trecho e comentário. A página aparece na primeira marcação dela.
    A altura fica guardada em cada linha: calculada aqui, milhares delas parariam a janela a cada mudança."""

    def paint(self, p, op, idx):
        self.initStyleOption(op, idx)
        m = idx.data(Qt.UserRole)
        r, alt = QRectF(op.rect), op.fontMetrics.lineSpacing()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if m["primeira"]:
            f = op.font
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(tema.C["fraco"]))
            p.drawText(QRectF(r.left() + 6, r.top() + 4, r.width() - 12, alt), Qt.AlignLeft | Qt.AlignVCenter, tr("Página {0}", m["i"] + 1))
            f.setBold(False)
            r.setTop(r.top() + alt + 6)
        if op.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["marcado" if op.state & QStyle.State_Selected else "passa"]))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
        p.setPen(QPen(QColor(tema.C["contorno"]), .6))
        p.setBrush(QColor(m["cor"]))
        p.drawRoundedRect(QRectF(r.left() + 7, r.top() + 6, 5, r.height() - 12), 2, 2)
        a, b = partes(op.fontMetrics, op.rect.width(), m)
        area = r.adjusted(20, 5, -8, 0)
        if a:
            p.setPen(QColor(tema.C["texto"]))
            em_linhas(p, op.font, m["texto"], area, alt, a)
            area.setTop(area.top() + a * alt)
        if b:
            lado = min(14, alt)
            p.drawPixmap(QRectF(area.left(), area.top() + (alt - lado) / 2, lado, lado).toRect(), tema.icone("nota", tema.C["fraco"]).pixmap(28, 28))
            p.setPen(QColor(tema.C["fraco"]))
            em_linhas(p, op.font, m["dito"], area.adjusted(20, 0, 0, 0), alt, b)
        p.restore()


class Amostra(QToolButton):
    """Uma cor do filtro. Apagada, as marcações dela não aparecem na lista."""

    def __init__(self, cor):
        super().__init__()
        self.cor = cor
        self.setFixedSize(24, 24)
        self.setCheckable(True)
        self.setChecked(True)
        nome = tema.nome_cor(cor)
        self.setToolTip(tr("Mostrar ou esconder a cor {0}", nome))
        self.setAccessibleName(tr("Cor {0}", nome))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self.cor)
        if not self.isChecked():
            c.setAlpha(50)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        p.setPen(QPen(QColor(tema.C["contorno"]), 1, Qt.SolidLine if self.isChecked() else Qt.DotLine))
        p.setBrush(c)
        p.drawRoundedRect(r, 4, 4)
        if self.hasFocus():
            p.setPen(QPen(QColor(tema.C["foco"]), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 5, 5)


class ListaMarcacoes(QListWidget):
    apagar = Signal()

    def focusInEvent(self, e):
        """Chegar pela tecla Tab destaca a primeira linha, mas não pode levar a página até ela."""
        self.blockSignals(True)
        super().focusInEvent(e)
        self.blockSignals(False)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete:
            self.apagar.emit()
        else:
            super().keyPressEvent(e)


class AbaMarcacoes(QWidget):
    def __init__(self, vista):
        super().__init__()
        self.vista = vista
        self._feito: dict = {}  # uid -> (chave, marcações)
        self._fora: set = set()  # cores desligadas no filtro
        self._velha, self._fim = True, False
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 2, 4, 0)
        v.setSpacing(4)
        self.filtro = QFrame()
        f = QVBoxLayout(self.filtro)
        f.setContentsMargins(4, 0, 4, 2)
        f.setSpacing(4)
        self.linha = QHBoxLayout()
        self.linha.setSpacing(1)
        self.linha.addStretch()
        f.addLayout(self.linha)
        self.b_nota = QToolButton()
        self.b_nota.setText(tr("Só com comentário"))
        self.b_nota.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.b_nota.setIconSize(QSize(17, 17))
        self.b_nota.setCheckable(True)
        self.b_nota.setProperty("quieto", True)
        self.b_nota.toggled.connect(lambda _: self.encher())
        f.addWidget(self.b_nota, 0, Qt.AlignLeft)
        v.addWidget(self.filtro)
        self.recado = QLabel()
        self.recado.setObjectName("dica")
        self.recado.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.recado.setContentsMargins(10, 24, 10, 10)
        self.recado.setWordWrap(True)
        v.addWidget(self.recado)
        self.lista = ListaMarcacoes()
        self.lista.setItemDelegate(PintorMarca(self.lista))
        self.lista.setMouseTracking(True)
        self.lista.setResizeMode(QListView.Adjust)
        self.lista.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lista.setAccessibleName(tr("Marcações"))
        self.lista.currentItemChanged.connect(lambda it, _: self._ir(it))
        self.lista.itemClicked.connect(self._ir)
        self.lista.itemActivated.connect(self._ir)
        self.lista.apagar.connect(self._apagar)
        v.addWidget(self.lista, 1)
        self.lista.viewport().installEventFilter(self)
        self._linhas: list = []  # o que cada linha da lista mostra
        self._largura = 0
        self._medida = QTimer(self, singleShot=True, interval=30)
        self._medida.timeout.connect(self._medir)
        self.colhedor = Colhedor(vista.aba.acervo)
        self.colhedor.leu.connect(self._leu)
        self.colhedor.finished.connect(self._acabou)
        self._pausa = QTimer(self, singleShot=True, interval=80)
        self._pausa.timeout.connect(self.atualizar)
        self._amostras: list = []
        self._ido = None
        self.filtro.hide()
        self.lista.hide()
        self.tema_mudou()

    def tema_mudou(self):
        self.b_nota.setIcon(tema.icone("nota"))

    def encerrar(self):
        self._fim = True
        self._pausa.stop()
        self.colhedor.parar()

    # ------------------------------------------------------------ leitura
    def showEvent(self, e):
        super().showEvent(e)
        if self._velha:
            self.atualizar()

    def mudou(self):
        """O documento mudou. Com a aba fechada, a leitura espera ela abrir."""
        self._velha = True
        if self.isVisible():
            self._pausa.start()

    def _chaves(self):
        """[(página, tudo de que as marcações dela dependem)]"""
        a = self.vista.aba
        apagadas: dict = {}
        for src, idx, x in a.estado.ocultos:
            apagadas.setdefault((src, idx), set()).add(x)
        return [(p, (a.estado.da_pagina(p.uid), a.acervo.versao_texto, (p.src, p.idx) in a.acervo.lidas, apagadas.get((p.src, p.idx))))
                for p in a.estado.pags]

    def atualizar(self):
        if self._fim:
            return
        self._velha = False
        chaves = self._chaves()
        falta = [(p, ch) for p, ch in chaves if p.uid not in self._feito or self._feito[p.uid][0] != ch]
        vivas = {p.uid for p, _ in chaves}
        self._feito = {k: x for k, x in self._feito.items() if k in vivas}
        if falta:
            if not self.lista.count():
                self._dizer(tr("Lendo as marcações…"))
            self.colhedor.ler(falta)
        else:
            self.encher()

    def _leu(self, feito):
        if not self._fim:
            self._feito.update(feito)
            if self.colhedor.isRunning() and not self.lista.count() and any(x[1] for x in feito.values()):
                self.encher()  # as primeiras aparecem logo; o resto, no fim, de uma vez

    def _acabou(self):
        if not self._fim and not self.colhedor.isRunning():
            self.encher()

    # ------------------------------------------------------------ lista
    def _dizer(self, t):
        self.recado.setText(t)
        self.recado.setVisible(bool(t))
        self.lista.setVisible(not t)

    def encher(self):
        """Refaz só as linhas que mudaram, para uma marcação nova não parar um livro com milhares delas."""
        l, pags = self.lista, self.vista.aba.estado.pags
        todas = [(i, p.uid, m) for i, p in enumerate(pags) for m in self._feito.get(p.uid, (None, ()))[1]]
        familia = self._filtros([m for *_, m in todas])
        linhas, antes = [], None
        for i, uid, m in todas:
            if familia[m["cor"]] in self._fora or self.b_nota.isChecked() and not m["nota"].strip():
                continue
            linhas.append((i, uid, uid != antes, m))
            antes = uid
        velhas, self._linhas = self._linhas, linhas
        a, menor = 0, min(len(velhas), len(linhas))
        while a < menor and velhas[a] == linhas[a]:
            a += 1
        z = 0
        while z < menor - a and velhas[-1 - z] == linhas[-1 - z]:
            z += 1
        atual = l.currentItem().data(Qt.UserRole)["chave"] if l.currentItem() else None
        rolagem = l.verticalScrollBar().value()
        l.blockSignals(True)
        l.setUpdatesEnabled(False)
        if a or z:
            for _ in range(len(velhas) - a - z):
                l.takeItem(a)
        else:
            l.clear()
        fm, self._largura = l.fontMetrics(), l.viewport().width()
        for n, (i, uid, primeira, m) in enumerate(linhas[a:len(linhas) - z], a):
            texto, dito = m["trecho"] or TIPOS[m["t"]], " ".join(m["nota"].split())
            if m["t"] == "nota" and dito:
                texto = ""  # o ícone ao lado já diz que é um comentário
            it = QListWidgetItem()
            dados = {**m, "i": i, "uid": uid, "chave": (uid, m["id"]), "primeira": primeira, "texto": texto, "dito": dito}
            it.setData(Qt.UserRole, dados)
            it.setSizeHint(QSize(80, altura(fm, self._largura, dados)))
            it.setData(Qt.AccessibleTextRole, tr("Página {0}: {1}", i + 1, ". ".join(dict.fromkeys(x for x in (TIPOS[m["t"]], texto, dito) if x))))
            it.setToolTip(sem_formato("\n\n".join(x for x in (texto[:600], m["nota"].strip()[:600]) if x)))
            l.insertItem(n, it)
            if (uid, m["id"]) == atual:
                l.setCurrentItem(it)
        if l.currentItem() and l.currentItem().data(Qt.UserRole)["chave"] != atual:
            l.clearSelection()  # a marcação saiu da lista: a vizinha fica pronta para as setas, mas não está selecionada
        l.setUpdatesEnabled(True)
        l.blockSignals(False)
        l.verticalScrollBar().setValue(rolagem)
        lendo = self.colhedor.isRunning()
        self._dizer("" if l.count() else tr("Lendo as marcações…") if lendo and not todas else tr("Nenhuma marcação com esse filtro.") if todas else
                    tr("Nada marcado neste PDF. Escolha o marca-texto na barra e passe sobre o texto."))

    def eventFilter(self, alvo, e):
        if e.type() == QEvent.Resize and e.size().width() != self._largura:
            self._medida.start()
        return super().eventFilter(alvo, e)

    def _medir(self):
        fm, self._largura = self.lista.fontMetrics(), self.lista.viewport().width()
        for n in range(self.lista.count()):
            it = self.lista.item(n)
            tam = QSize(80, altura(fm, self._largura, it.data(Qt.UserRole)))
            if tam != it.sizeHint():
                it.setSizeHint(tam)

    def _filtros(self, todas) -> dict:
        familia, conta = familias(dict.fromkeys(m["cor"] for m in todas)), {}
        for m in todas:
            c = familia[m["cor"]]
            conta[c] = conta.get(c, 0) + 1
        cabem = sorted(conta, key=conta.get, reverse=True)[:CORES]
        cores = [c for c in conta if c in cabem]
        if len(cores) < 2:
            cores = []
        self._fora = {familia.get(c, c) for c in self._fora} & set(cores)  # outro tom pode ter passado a representar a cor; uma cor que saiu do filtro não pode continuar escondida
        if cores != [b.cor for b in self._amostras]:
            for b in self._amostras:
                b.hide()
                b.deleteLater()
            self._amostras = [Amostra(c) for c in cores]
            for n, b in enumerate(self._amostras):
                b.setChecked(b.cor not in self._fora)
                b.toggled.connect(lambda sim, c=b.cor: self._trocar_cor(c, sim))
                self.linha.insertWidget(n, b)
        notas = any(m["nota"].strip() for m in todas)
        if not notas and self.b_nota.isChecked():
            self.b_nota.blockSignals(True)
            self.b_nota.setChecked(False)
            self.b_nota.blockSignals(False)
        self.b_nota.setVisible(notas)
        self.filtro.setVisible(bool(cores) or notas)
        return familia

    def _trocar_cor(self, cor, mostrar):
        (self._fora.discard if mostrar else self._fora.add)(cor)
        self.encher()

    # ------------------------------------------------------------ clique
    def _apagar(self):
        """Só a marcação que a linha destacada mostra selecionada na página."""
        it, v = self.lista.currentItem(), self.vista
        m = it and it.isSelected() and it.data(Qt.UserRole)
        if m and (v.sel == [m["id"]] or v.sel_ext and v.sel_ext[1]["xref"] == m["id"] and v.sel_ext[0].pag.uid == m["uid"]):
            v.apagar_selecao()

    def _ir(self, it):
        m, v = it and it.data(Qt.UserRole), self.vista
        if not m or m["i"] >= len(v.itens) or v.itens[m["i"]].pag.uid != m["uid"]:
            return  # a lista está para ser refeita
        v.terminar_texto()
        v.mostrar(m["i"], m["ret"])
        if v.montando:
            return
        if v.ferramenta not in ("selecionar", "mao"):
            v.definir_ferramenta("selecionar")
        if isinstance(m["id"], str):
            v.selecionar(m["uid"], [m["id"]])
        else:
            v.selecionar_externa(v.itens[m["i"]], m["id"])
