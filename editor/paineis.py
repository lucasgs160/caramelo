"""Painel lateral: miniaturas, sumário com os favoritos, marcações e busca."""
from __future__ import annotations

import json
from dataclasses import replace

from PySide6.QtCore import (QAbstractListModel, QMimeData, QModelIndex, QPoint, QPointF, QRectF, QSize, Qt, QThread,
                            QTimer, Signal)
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget,
                               QListWidgetItem, QPushButton, QStackedWidget, QStyle, QStyledItemDelegate, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import favoritos, fixos, campos, pintura, tema
from .anonimizar import por_cima
from .idioma import tr, trn
from .marcacoes import AbaMarcacoes
from .pecas import em_linhas, sem_formato

MIME = "application/x-editor-pdf-paginas"
ALT = 176


class ModeloPaginas(QAbstractListModel):
    mover = Signal(list, int)

    def __init__(self, vista):
        super().__init__()
        self.vista = vista

    def rowCount(self, _=QModelIndex()):
        return len(self.vista.aba.estado.pags)

    def data(self, i, papel):
        if papel == Qt.SizeHintRole:
            return QSize(150, ALT)
        if papel in (Qt.ToolTipRole, Qt.AccessibleTextRole):
            e = self.vista.aba.estado
            if e.pags[i.row()].uid in e.favoritos:
                return tr("Página {0}, nos favoritos", i.row() + 1)
            return tr("Página {0}", i.row() + 1)
        return None

    def flags(self, i):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        return f | Qt.ItemIsDragEnabled if i.isValid() else f | Qt.ItemIsDropEnabled

    def supportedDropActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, idx):
        m = QMimeData()
        m.setData(MIME, json.dumps(sorted(i.row() for i in idx)).encode())
        return m

    def dropMimeData(self, m, _a, lin, _c, pai):
        if not m.hasFormat(MIME):
            return False
        destino = lin if lin >= 0 else pai.row() if pai.isValid() else self.rowCount()
        self.mover.emit(json.loads(bytes(m.data(MIME)).decode()), destino)
        return False  # a lista é refeita a partir do estado


class PintorMiniatura(QStyledItemDelegate):
    def __init__(self, painel):
        super().__init__(painel)
        self.p = painel

    def sizeHint(self, *_):
        return QSize(150, ALT)

    def paint(self, p, op, idx):
        v = self.p.vista
        pag = v.aba.estado.pags[idx.row()]
        r = QRectF(op.rect)
        sel = bool(op.state & QStyle.State_Selected)
        w, h = pag.tam
        k = min((r.width() - 40) / w, (ALT - 36) / h)
        alvo = QRectF(r.center().x() - w * k / 2, r.top() + 8 + (ALT - 36 - h * k) / 2, w * k, h * k)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if sel:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["marcado"]))
            p.drawRoundedRect(r.adjusted(6, 2, -6, -2), 6, 6)
        p.fillRect(alvo, QColor(tema.PAGINA_ESCURA) if v.pagina_escura else Qt.white)
        pm = self.p.miniatura(pag)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if pm:
            p.drawPixmap(alvo, pm, QRectF(pm.rect()))
        p.save()
        p.setClipRect(alvo)
        p.translate(alvo.topLeft())
        p.scale(k, k)
        fixos.pintar(p, v.aba.estado, pag, v.pagina_escura)
        p.setTransform(pintura.exibicao(pag.w, pag.h, pag.rot), True)
        for o in por_cima(campos.filtrar(v.aba.estado, v.aba.estado.da_pagina(pag.uid))):
            pintura.pintar(p, o, v.aba.imagens, escuro=v.pagina_escura)
        p.restore()
        atual = idx.row() == v.atual
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(tema.C["foco"] if atual else tema.C["borda"]), 2 if atual else 1))
        p.drawRect(alvo)
        if atual:  # página marcada com a orelha dobrada, como no símbolo do app
            _, dobra = tema.pagina_dobrada(alvo, 20)
            x, y = alvo.right(), alvo.top()
            canto = QPolygonF([QPointF(x - 20, y - 2), QPointF(x + 2, y - 2), QPointF(x + 2, y + 20), QPointF(x, y + 20), QPointF(x - 20, y)])
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["marcado"] if sel else tema.C["painel"]))
            p.drawPolygon(canto)
            p.setBrush(Qt.NoBrush)
            p.fillPath(dobra, QColor(tema.ORELHA))
            p.setPen(QPen(QColor(tema.C["foco"]), 2))
            p.drawLine(QPointF(alvo.right() - 20, alvo.top()), QPointF(alvo.right(), alvo.top() + 20))
        if pag.uid in v.aba.estado.favoritos:
            favoritos.fita(p, QRectF(alvo.left() + 7, alvo.top() - 3, 12, 22), tema.C["painel"])
        p.setPen(QColor(tema.C["texto"] if atual else tema.C["fraco"]))
        p.drawText(QRectF(r.left(), r.bottom() - 24, r.width(), 18), Qt.AlignCenter, str(idx.row() + 1))
        p.restore()


class PintorAchado(QStyledItemDelegate):
    """O trecho em volta de cada resultado, com o termo em negrito. A página aparece no primeiro dela."""
    LINHAS = 2

    def sizeHint(self, op, idx):
        alt = op.fontMetrics.lineSpacing()
        return QSize(100, alt * (self.LINHAS + (idx.data(Qt.UserRole)[2] == 0)) + 14)

    def paint(self, p, op, idx):
        i, _uid, k = idx.data(Qt.UserRole)
        r, alt = QRectF(op.rect), op.fontMetrics.lineSpacing()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(op.font)
        if k == 0:
            f = p.font()
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(tema.C["fraco"]))
            p.drawText(QRectF(r.left() + 6, r.top() + 5, r.width() - 12, alt), Qt.AlignLeft | Qt.AlignVCenter, tr("Página {0}", i + 1))
            p.setFont(op.font)
            r.setTop(r.top() + alt + 4)
        if op.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["marcado" if op.state & QStyle.State_Selected else "passa"]))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
        antes, achado, depois = idx.data(Qt.UserRole + 1) or ("", tr("Resultado {0}", k + 1), "")
        p.setPen(QColor(tema.C["texto"]))
        em_linhas(p, op.font, antes + achado + depois, r.adjusted(6, 4, -6, 0), alt, self.LINHAS, (len(antes), len(achado)))
        p.restore()


class Buscador(QThread):
    achou = Signal(int, int, list)  # rodada, página, quads
    andou = Signal(int, int)
    acabou = Signal(int, int)  # rodada, páginas escaneadas sem texto
    leu = Signal(int, int, list)  # rodada, página, trechos
    MAXIMO = 5000  # resultados na lista

    def __init__(self, acervo):
        super().__init__()
        self.acervo = acervo
        self.rodada = 0

    def procurar(self, texto, pags):
        self.parar()
        self.rodada += 1
        self.texto, self.pags = texto, pags
        self.start()

    def parar(self):
        self.requestInterruption()
        self.wait()

    def run(self):
        n, sem_texto, achadas, total = self.rodada, 0, [], 0
        for i, pag in enumerate(self.pags):
            if self.isInterruptionRequested():
                return
            try:
                q = self.acervo.buscar(pag, self.texto)
            except Exception:
                continue
            if q:
                self.achou.emit(n, i, q)
                if total < self.MAXIMO:
                    achadas.append((i, pag, q))
                total += len(q)
            elif self.acervo.falta_ler(pag):
                sem_texto += 1
            if i % 25 == 0:
                self.andou.emit(n, i)
                self.msleep(1)
        self.acabou.emit(n, sem_texto)
        for i, pag, q in achadas:  # os trechos vêm depois, para a contagem não esperar por eles
            if self.isInterruptionRequested():
                return
            try:
                self.leu.emit(n, i, self.acervo.trechos(pag, q))
            except Exception:
                continue
            self.msleep(1)  # a tela também usa o motor de PDF


PAGINAS, SUMARIO, MARCACOES, BUSCA = range(4)


class Painel(QWidget):
    menuPaginas = Signal(QPoint)
    moverPaginas = Signal(list, int)
    pediuOcr = Signal()
    pediuAnon = Signal()

    def __init__(self, vista):
        super().__init__()
        self.vista = vista
        self.setObjectName("lateral")
        self.setAttribute(Qt.WA_StyledBackground)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(4)
        topo = QHBoxLayout()
        topo.setContentsMargins(8, 0, 8, 0)
        topo.setSpacing(2)
        self.grupo = QButtonGroup(self)
        self.pilha = QStackedWidget()
        self.abas = []
        for k, (ic, t) in enumerate((("paginas", tr("Páginas")), ("sumario", tr("Sumário")), ("grifo", tr("Marcações")), ("buscar", tr("Busca")))):
            b = QToolButton()
            b.setText(t)
            b.setToolTip(t)
            b.setAccessibleName(t)
            b.setIcon(tema.icone(ic))
            b.setIconSize(QSize(20, 20))
            self.abas.append((b, ic))
            b.setProperty("quieto", True)
            b.setCheckable(True)
            b.setChecked(k == 0)
            self.grupo.addButton(b, k)
            topo.addWidget(b)
        topo.addStretch()
        self.grupo.idClicked.connect(self.mostrar)
        v.addLayout(topo)
        v.addWidget(self.pilha, 1)
        self._minis: dict = {}
        self._paginas()
        self._sumario()
        self.marcas = AbaMarcacoes(vista)
        self.pilha.addWidget(self.marcas)
        self._busca()
        self._nomear(PAGINAS)
        vista.desenhista.pronto.connect(self._chegou)
        vista.aba.mudou.connect(self._mudou)
        vista.paginaMudou.connect(self._pagina)

    def mostrar(self, k):
        self.grupo.button(k).setChecked(True)
        self._nomear(k)
        self.pilha.setCurrentIndex(k)
        if k == BUSCA:
            self.campo.setFocus()
            self.campo.selectAll()

    def _nomear(self, k):
        """Só a aba aberta mostra o nome: os quatro não cabem na largura do painel."""
        for n, (b, _) in enumerate(self.abas):
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if n == k else Qt.ToolButtonIconOnly)

    def showEvent(self, e):
        """A menor largura é a da aba de nome mais comprido, para o painel não mudar de tamanho ao trocar de aba."""
        super().showEvent(e)
        maior = 0
        for k in range(len(self.abas)):
            self._nomear(k)
            maior = max(maior, sum(b.sizeHint().width() + 2 for b, _ in self.abas))
        self._nomear(self.grupo.checkedId())
        self.setMinimumWidth(maior + 16)

    def encerrar(self):
        self.buscador.parar()
        self.marcas.encerrar()

    # ------------------------------------------------------------ miniaturas
    def _paginas(self):
        self.modelo = ModeloPaginas(self.vista)
        self.modelo.mover.connect(self.moverPaginas)
        l = self.lista = QListView()
        l.setModel(self.modelo)
        l.setItemDelegate(PintorMiniatura(self))
        l.setUniformItemSizes(True)
        l.setSelectionMode(QAbstractItemView.ExtendedSelection)
        l.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        l.setDragDropMode(QAbstractItemView.DragDrop)
        l.setDefaultDropAction(Qt.MoveAction)
        l.setDragDropOverwriteMode(False)
        l.setContextMenuPolicy(Qt.CustomContextMenu)
        l.customContextMenuRequested.connect(lambda p: self.menuPaginas.emit(l.viewport().mapToGlobal(p)))
        l.clicked.connect(lambda i: self.vista.ir_para(i.row()))
        self.pilha.addWidget(l)

    def miniatura(self, pag):
        escuro = self.vista.pagina_escura
        ch = ("mini", pag.src, pag.idx, pag.rot, pag.w, pag.h, escuro, self.vista.aba.acervo.versao)
        pm = self._minis.get(ch[:-1])
        if not pm or pm[0] != ch[-1]:
            self.vista.desenhista.pedir(ch, 9, pag, 230 / max(pag.w, pag.h), None, escuro)
        return pm[1] if pm else None

    def _chegou(self, ch, img):
        if ch[0] == "mini":
            if len(self._minis) > 600:
                self._minis.clear()
            self._minis[ch[:-1]] = (ch[-1], QPixmap.fromImage(img))
            self.lista.viewport().update()

    def _mudou(self, uids):
        if uids is None:
            sel = self.paginas_marcadas()
            self.modelo.beginResetModel()
            self.modelo.endResetModel()
            if len(sel) == 1:
                self._pagina(self.vista.atual)
            self._encher_sumario()
            self._limpar_busca()
        if uids is None or self.vista.aba.estado.favoritos is not self._favoritos:
            self._encher_favoritos()
        self.marcas.mudou()
        self.lista.viewport().update()

    def _pagina(self, i):
        idx = self.modelo.index(i)
        if len(self.paginas_marcadas()) <= 1:
            self.lista.setCurrentIndex(idx)
        self.lista.scrollTo(idx)
        self.lista.viewport().update()

    def paginas_marcadas(self) -> list[int]:
        return sorted(i.row() for i in self.lista.selectionModel().selectedIndexes())

    def marcar(self, linhas):
        s = self.lista.selectionModel()
        s.clearSelection()
        for k in linhas:
            s.select(self.modelo.index(k), s.SelectionFlag.Select)

    # ------------------------------------------------------------ sumário
    def _sumario(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 2, 4, 0)
        v.setSpacing(2)

        def rotulo(t, topo):
            r = QLabel(t)
            r.setObjectName("rotulo")
            r.setContentsMargins(6, topo, 6, 3)
            v.addWidget(r)
        rotulo(tr("Favoritos"), 6)
        self.sem_fav = QLabel(tr("Ctrl+B adiciona a página atual."))
        self.sem_fav.setObjectName("dica")
        self.sem_fav.setWordWrap(True)
        self.sem_fav.setContentsMargins(6, 0, 6, 0)
        v.addWidget(self.sem_fav)
        f = self.favoritas = favoritos.ListaFavoritos()
        f.escolheu.connect(self.vista.ir_para)
        f.renomeou.connect(self._renomear)
        f.retirou.connect(lambda uid: self.vista.favoritar([uid], False))
        v.addWidget(f)
        rotulo(tr("Sumário do PDF"), 14)
        self.arvore = QTreeWidget()
        self.arvore.setHeaderHidden(True)
        self.arvore.itemClicked.connect(lambda it, _: self._ir_base(it.data(0, Qt.UserRole)))
        self.sem = QLabel(tr("Este PDF não tem sumário."))
        self.sem.setObjectName("dica")
        self.sem.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.sem.setContentsMargins(6, 0, 6, 0)
        self.sem.setWordWrap(True)
        self.toc = QStackedWidget()
        self.toc.addWidget(self.arvore)
        self.toc.addWidget(self.sem)
        v.addWidget(self.toc, 1)
        self.pilha.addWidget(w)
        self._itens = self.vista.aba.acervo.sumario()
        self._encher_sumario()
        self._encher_favoritos()

    def _encher_favoritos(self):
        e = self.vista.aba.estado
        self._favoritos = e.favoritos
        self.favoritas.encher(e)
        self.favoritas.setVisible(bool(e.favoritos))
        self.sem_fav.setVisible(not e.favoritos)

    def _renomear(self, uid, nome):
        e = self.vista.aba.estado
        i = next((i for i, p in enumerate(e.pags) if p.uid == uid), None)
        nome = favoritos.limpo(nome)
        if nome == tr("Página {0}", (i or 0) + 1):
            nome = ""  # continua acompanhando a posição da página
        if uid in e.favoritos and e.favoritos[uid] != nome:  # depois que a lista fecha o campo de edição
            QTimer.singleShot(0, lambda: self.vista.renomear_favorito(uid, nome))

    def _encher_sumario(self):
        self.arvore.clear()
        self.toc.setCurrentIndex(0 if self._itens else 1)
        onde = {p.idx: i for i, p in enumerate(self.vista.aba.estado.pags) if p.src == "base"}
        pais = []
        for nivel, titulo, pg, *_ in self._itens:
            it = QTreeWidgetItem([titulo.strip()])
            it.setData(0, Qt.UserRole, pg - 1)
            it.setToolTip(0, sem_formato(tr("{0}\nPágina {1}", titulo.strip(), onde[pg - 1] + 1) if pg - 1 in onde else titulo.strip()))
            it.setDisabled(pg - 1 not in onde)
            del pais[nivel - 1:]
            (pais[-1].addChild if pais else self.arvore.addTopLevelItem)(it)
            pais.append(it)

    def _ir_base(self, idx):
        for i, p in enumerate(self.vista.aba.estado.pags):
            if p.src == "base" and p.idx == idx:
                self.vista.ir_para(i)
                return

    # ------------------------------------------------------------ busca
    def _busca(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 4, 8, 0)
        h = QHBoxLayout()
        h.setSpacing(2)
        self.campo = QLineEdit()
        self.campo.setPlaceholderText(tr("Buscar no documento"))
        self.campo.setAccessibleName(tr("Buscar no documento"))
        self.campo.setClearButtonEnabled(True)
        ant, prox = QToolButton(), QToolButton()
        self.nav = [(ant, "anterior", tr("Resultado anterior (Shift+F3)"), -1), (prox, "proximo", tr("Próximo resultado (F3)"), 1)]
        v.addWidget(self.campo)
        self.situacao = QLabel()
        self.situacao.setObjectName("dica")
        self.situacao.setWordWrap(True)
        h.addWidget(self.situacao, 1)
        for b, ic, dica, d in self.nav:
            b.setIcon(tema.icone(ic))
            b.setToolTip(dica)
            b.setAccessibleName(dica.split(" (")[0])
            b.clicked.connect(lambda _=False, d=d: self.andar(d))
            h.addWidget(b, 0, Qt.AlignTop)
        v.addLayout(h)
        self.b_ocr = QPushButton(tr("Reconhecer o texto delas"))
        self.b_ocr.clicked.connect(self.pediuOcr)
        self.b_ocr.hide()
        v.addWidget(self.b_ocr)
        self.b_anon = QPushButton()
        self.b_anon.setToolTip(tr("Marca todos os resultados. O conteúdo é apagado para sempre quando você salvar."))
        self.b_anon.clicked.connect(self.pediuAnon)
        self.b_anon.hide()
        self.anonimizando = False  # a busca foi aberta para achar o que apagar
        v.addWidget(self.b_anon)
        self.resultados = QListWidget()
        self.resultados.setItemDelegate(PintorAchado(self.resultados))
        self.resultados.setMouseTracking(True)
        self.resultados.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._linha: dict = {}  # página -> linha do primeiro resultado dela
        self.resultados.currentRowChanged.connect(self._escolheu)
        v.addWidget(self.resultados, 1)
        self.pilha.addWidget(w)
        self.buscador = Buscador(self.vista.aba.acervo)
        self.buscador.achou.connect(self._achou)
        self.buscador.andou.connect(self._andou)
        self.buscador.leu.connect(self._leu)
        self.buscador.acabou.connect(self._acabou)
        self._pausa = QTimer(self, singleShot=True, interval=350)
        self._pausa.timeout.connect(self.procurar)
        self.campo.textChanged.connect(lambda _: self._pausa.start())
        self.campo.returnPressed.connect(self._enter)
        self._feita = None

    def tema_mudou(self):
        self.marcas.tema_mudou()
        for b, ic in self.abas:
            b.setIcon(tema.icone(ic))
        for b, ic, *_ in self.nav:
            b.setIcon(tema.icone(ic))

    def _enter(self):
        if self._pausa.isActive() or self._feita != self.campo.text().strip():
            self.procurar()
        else:
            self.andar(1)

    def _limpar_busca(self):
        self.b_anon.hide()
        self.buscador.parar()
        self.buscador.rodada += 1  # avisos atrasados da busca anterior são ignorados
        self._feita = None
        self.resultados.blockSignals(True)
        self.resultados.clear()
        self.resultados.blockSignals(False)
        self.vista.achados, self.vista.achado_atual, self._linha = {}, None, {}
        self.vista.viewport().update()
        self.situacao.setText("")

    def procurar(self):
        self._pausa.stop()
        t = self.campo.text().strip()
        self._limpar_busca()
        self.b_ocr.hide()
        self._feita = t
        if len(t) >= 2:
            self.situacao.setText(tr("Buscando…"))
            self.buscador.procurar(t, self.vista.aba.estado.pags)

    def _achou(self, n, i, quads):
        if n != self.buscador.rodada:
            return
        pag = self.vista.aba.estado.pags[i]
        self.vista.achados[pag.uid] = quads
        self._linha[i] = self.resultados.count()
        for k in range(len(quads)):
            if self.resultados.count() >= self.buscador.MAXIMO:
                break
            it = QListWidgetItem(tr("Página {0}", i + 1) + (tr("  ({0} de {1})", k + 1, len(quads)) if len(quads) > 1 else ""))
            it.setData(Qt.UserRole, (i, pag.uid, k))
            self.resultados.addItem(it)
        if self.resultados.currentRow() < 0 and i >= self.vista.atual:
            self.resultados.setCurrentRow(self.resultados.count() - len(quads))
        self.vista.viewport().update()

    def _leu(self, n, i, trechos):
        if n != self.buscador.rodada:
            return
        for k, t in enumerate(trechos, self._linha[i]):
            it = self.resultados.item(k)
            if it and any(t):
                it.setData(Qt.UserRole + 1, t)
                it.setToolTip("".join(t).replace("<", "‹"))  # texto do PDF não é formatação
                it.setData(Qt.AccessibleTextRole, tr("Página {0}: {1}", i + 1, ''.join(t)))

    def _andou(self, n, i):
        if n == self.buscador.rodada:
            self.situacao.setText(tr("Buscando… página {0} de {1}", i + 1, len(self.buscador.pags)))

    def _acabou(self, n, sem_texto=0):
        if n != self.buscador.rodada:
            return
        total = sum(map(len, self.vista.achados.values()))
        mostra = trn(total, "{0} resultado", "{0} resultados")
        if total > self.resultados.count():
            mostra += tr(" (lista com os primeiros {0})", self.resultados.count())
        t = mostra if total else tr("Nada encontrado.")
        if sem_texto:
            t += " " + trn(sem_texto, "Uma página escaneada ficou fora da busca.", "{0} páginas escaneadas ficaram fora da busca.")
        self.situacao.setText(t)
        self.b_ocr.setVisible(bool(sem_texto))
        self.oferecer_anon()
        if total and self.resultados.currentRow() < 0:
            self.resultados.setCurrentRow(0)

    def oferecer_anon(self):
        """Só aparece quando a pessoa está anonimizando, para não pesar na busca comum."""
        n = sum(map(len, self.vista.achados.values()))
        self.b_anon.setText(trn(n, "Anonimizar o resultado", "Anonimizar os {0} resultados"))
        self.b_anon.setVisible(bool(n) and (self.anonimizando or self.vista.ferramenta in ("anon", "tarja")))

    def _escolheu(self, linha):
        if linha < 0:
            return
        i, uid, k = self.resultados.item(linha).data(Qt.UserRole)
        self.vista.achado_atual = (uid, k)
        q = self.vista.achados[uid][k]
        xs, ys = q[0::2], q[1::2]
        self.vista.mostrar(i, QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
        self.vista.viewport().update()

    def andar(self, d):
        n = self.resultados.count()
        if n:
            self.resultados.setCurrentRow((self.resultados.currentRow() + d) % n)
