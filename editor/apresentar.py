"""Modo apresentação: a tela da plateia, com uma página inteira por vez, e a de quem apresenta.

As duas telas mostram a mesma `Apresentacao`, que sabe a página, o ponteiro e os riscos. O PDF não muda enquanto ela dura,
a não ser pelas anotações: os riscos só entram nele na saída, se a pessoa quiser.
"""
from __future__ import annotations

import sys
import threading
import time
from collections import OrderedDict
from dataclasses import replace
from functools import lru_cache

from PySide6.QtCore import (QAbstractListModel, QElapsedTimer, QEvent, QLocale, QModelIndex, QObject, QPointF, QRect, QRectF, QSize, Qt, QThread,
                            QTime, QTimer, Signal)
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QInputDevice, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QStyle,
                               QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from . import campos, fixos, pintura, tema
from .anonimizar import por_cima
from .favoritos import MAXIMO_FALA, limpa_fala
from .idioma import tr
from .marcacoes import colher
from .modelo import novo_id
from .pecas import Dica

CORES = {"caneta": ("#e53935", "#1f5fd6", "#ffd400", "#111111"), "marca": ("#ffe45c", "#a5ec8f", "#8fdcf5", "#ffb3d1")}
PONTEIRO = "#ff1f1f"
RASTRO = .12  # em segundos. Sem ele, no movimento rápido o ponto pula tanto de um quadro para outro que parece sumir
ALT_MINI = 74  # altura da página na tira de miniaturas
PARADO = 2500  # em milissegundos, até o cursor e os botões sumirem da tela
PERTO = 80  # distância do mouse em que os botões aparecem


# ==================================================================== desenho
class Oficina(QThread):
    """Desenha as páginas e lê os comentários fora da interface. Trocar de página não pode esperar o motor de PDF."""
    pronto = Signal(object, object)

    def __init__(self, acervo, pai):
        super().__init__(pai)
        self.acervo = acervo
        self._cond = threading.Condition()
        self._fila: dict = {}
        self._fim = False

    def pedir(self, trabalhos: dict):
        """`trabalhos`: chave -> (prioridade, função). Substitui o que ainda não começou."""
        with self._cond:
            self._fila = dict(trabalhos)
            self._cond.notify()

    def parar(self):
        with self._cond:
            self._fim = True
            self._cond.notify()
        self.wait()

    def run(self):
        while True:
            with self._cond:
                while not self._fila and not self._fim:
                    self._cond.wait()
                if self._fim:
                    return
                chave = min(self._fila, key=lambda k: self._fila[k][0])
                _, fn = self._fila.pop(chave)
            try:
                feito = fn()
            except Exception:  # página danificada: aparece em branco, e as outras continuam
                feito = None
            self.pronto.emit(chave, feito)


def pintar_pagina(p, aba, pag, pm, alvo: QRectF, plateia=True):
    """A página em `alvo`, como a plateia a vê: sem comentários e com as tarjas ainda não salvas."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.fillRect(alvo, Qt.white)
    if pm:
        p.drawPixmap(alvo, pm, QRectF(pm.rect()))
    p.setClipRect(alvo)
    p.translate(alvo.topLeft())
    p.scale(alvo.width() / pag.tam[0], alvo.height() / pag.tam[1])
    fixos.pintar(p, aba.estado, pag, False)
    p.setTransform(pintura.exibicao(pag.w, pag.h, pag.rot), True)
    for o in por_cima(campos.filtrar(aba.estado, aba.estado.da_pagina(pag.uid))):
        if o["t"] != "nota":
            pintura.pintar(p, o, aba.imagens)
    p.restore()


# ==================================================================== o que está sendo apresentado
class Apresentacao(QObject):
    mudouPagina = Signal()
    mudouPonteiro = Signal()
    mudouRiscos = Signal()
    mudouFerramenta = Signal()
    chegou = Signal()  # uma página pedida ficou pronta
    acabou = Signal()

    def __init__(self, janela, guia, preparar=False):
        super().__init__(janela)
        self.janela, self.guia, self.aba = janela, guia, guia.aba
        self.i = guia.vista.atual
        self.uid = self.pags[self.i].uid
        self.ferramenta = ""  # "ponteiro", "caneta" ou "marca"
        self.cores = {f: cs[0] for f, cs in CORES.items()}  # a escolhida para cada uma
        self.duas = False  # telas
        self.ponteiro: QPointF | None = None  # em pontos da página como é vista
        self.rastro: list = []  # (hora, ponto), do mais antigo ao atual
        self._encurtar = QTimer(self, interval=15)
        self._encurtar.timeout.connect(self._encurtou)
        self.riscos: dict = {}  # uid da página -> desenhos
        self.traco: list | None = None  # pontos do risco que está sendo feito
        self._antes: dict = {}  # uid da página -> como os riscos dela estavam antes de cada passo, para desfazer
        self._escuro = False  # o marca-texto em uso começou em fundo escuro
        self.falas = dict(self.aba.estado.falas)
        self.comentarios: dict = {}
        self.trocada = False  # com duas telas
        self.so_apresentador = preparar  # com uma tela só. Não vale para duas: poria as anotações diante da plateia
        self.fim = False
        self._paginas: OrderedDict = OrderedDict()
        self._minis: dict = {}
        self.oficina = Oficina(self.aba.acervo, self)
        self.oficina.pronto.connect(self._pronto)
        self.oficina.start()
        self.tempo = QElapsedTimer()
        self.tempo.start()
        self._somado, self.pausada = 0, False
        self.plateia = Plateia(self)
        self.apresentador = Apresentador(self)
        self.aba.mudou.connect(self._mudou)
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._telas_mudaram)
        app.screenRemoved.connect(self._telas_mudaram)
        manter_acesa(True)
        self.situar_telas()

    @property
    def pags(self):
        return self.aba.estado.pags

    @property
    def pag(self):
        return self.pags[self.i]

    # ------------------------------------------------------------ telas
    def situar_telas(self):
        """Com duas telas, a de quem apresenta fica onde estava o app."""
        self.apresentador.guardar_fala()
        ts, aqui = telas(), self.janela.screen()
        a = next((t for t in ts if t is aqui), ts[0])
        o = next((t for t in ts if t is not a), None)
        self.duas = o is not None
        if self.duas:
            if self.trocada:
                a, o = o, a
            abrir_em(self.plateia, o, True)
            abrir_em(self.apresentador, a)
            self.apresentador.activateWindow()
            self.apresentador.folha.setFocus()
        else:
            na_frente, atras = (self.apresentador, self.plateia) if self.so_apresentador else (self.plateia, self.apresentador)
            abrir_em(na_frente, a)
            atras.hide()
            na_frente.activateWindow()
            na_frente.folha.setFocus()
        self.apresentador.situar()
        self.plateia.botoes.hide()
        self.pedir()

    def trocar_telas(self):
        if self.duas:
            self.trocada = not self.trocada
        else:
            self.so_apresentador = not self.so_apresentador
        self.apontar(None)
        self.situar_telas()

    def _telas_mudaram(self, _):
        QTimer.singleShot(0, self, lambda: self.fim or self.situar_telas())  # o Qt avisa antes de atualizar a lista

    # ------------------------------------------------------------ páginas
    def ir(self, i):
        i = max(0, min(i, len(self.pags) - 1))
        if i != self.i:
            self.terminar_traco()
            self.apresentador.guardar_fala()
            self.i, self.uid = i, self.pags[i].uid
            self.apontar(None)
            self.mudouPagina.emit()
            self.pedir()

    def andar(self, d):
        self.ir(self.i + d)

    def _mudou(self, _=None):
        """O PDF mudou por fora: uma anotação guardada ou o texto reconhecido, por exemplo."""
        self.i = next((i for i, p in enumerate(self.pags) if p.uid == self.uid), min(self.i, len(self.pags) - 1))
        self.uid = self.pag.uid
        self.mudouPagina.emit()
        self.pedir()

    # ------------------------------------------------------------ imagens
    def _chave(self, pag, larg_px):
        return pag.src, pag.idx, pag.rot, pag.w, pag.h, larg_px, self.aba.acervo.versao

    def pixmap(self, pag, larg_px):
        """(imagem, é do tamanho pedido?). Enquanto a certa não chega, serve a mesma página em outro tamanho."""
        ch = self._chave(pag, larg_px)
        pm = self._paginas.get(ch)
        if pm:
            self._paginas.move_to_end(ch)
            return pm, True
        outras = [k for k in self._paginas if k[:5] == ch[:5] and k[6] == ch[6]]
        return (self._paginas[max(outras, key=lambda k: k[5])] if outras else self.miniatura(pag)), False

    def miniatura(self, pag):
        return self._minis.get(self._chave(pag, 0))

    def pedir(self):
        """Primeiro o que está na tela, depois as páginas vizinhas e as miniaturas à vista."""
        if self.fim:
            return
        fila, acervo = {}, self.aba.acervo

        def pagina(i, folha, prio):
            if 0 <= i < len(self.pags) and folha.isVisible():
                pag = self.pags[i]
                r = folha.lugar(pag)
                larg = round(r.width() * folha.devicePixelRatioF())
                ch = self._chave(pag, larg)
                if larg and ch not in self._paginas:
                    fila[("pagina", ch)] = prio, lambda: acervo.desenhar(pag, larg / pag.tam[0], None, "plateia")
        for d, prio in ((0, 0), (1, 2), (-1, 4), (2, 6)):
            pagina(self.i + d, self.plateia.folha, prio)
            pagina(self.i + d, self.apresentador.folha, prio + 1)
        for d, prio in ((1, 1), (2, 3), (3, 6)):
            pagina(self.i + d, self.apresentador.proxima, prio)
        if self.apresentador.isVisible():
            pag, objs = self.pag, self.aba.estado.da_pagina(self.uid)
            if self.comentarios.get(self.uid, (None,))[0] is not objs:
                fila[("notas", self.uid)] = 1.5, lambda pag=pag: (objs, [(m["trecho"], m["nota"]) for m in colher(acervo, pag, objs) if m["nota"].strip()])
            for n, i in enumerate(self.apresentador.tira.a_vista()):
                pag = self.pags[i]
                ch = self._chave(pag, 0)
                if ch not in self._minis:
                    fila[("mini", ch)] = 10 + n, lambda pag=pag: acervo.desenhar(pag, min(2 * ALT_MINI / pag.tam[1], 4 * ALT_MINI / pag.tam[0]), None, "plateia")
        self.oficina.pedir(fila)

    def _pronto(self, chave, feito):
        if self.fim:
            return
        tipo, ch = chave
        if tipo == "notas":
            self.comentarios[ch] = feito or (self.aba.estado.da_pagina(ch), [])
        else:
            if feito is None:
                pm = QPixmap(1, 1)
                pm.fill(Qt.white)
            else:
                pm = QPixmap.fromImage(feito)
            onde, teto = (self._minis, 600) if tipo == "mini" else (self._paginas, 14)
            onde[ch] = pm
            while len(onde) > teto:
                onde.pop(next(iter(onde)))
        self.chegou.emit()

    # ------------------------------------------------------------ ponteiro e riscos
    def usar(self, f):
        self.terminar_traco()
        self.ferramenta = "" if f == self.ferramenta else f
        self.apontar(None)
        self.mudouFerramenta.emit()

    def usar_cor(self, cor):
        self.cores[self.ferramenta] = cor
        self.mudouFerramenta.emit()

    def apontar(self, p):
        if p != self.ponteiro:
            self.ponteiro = p
            if p is None:
                self.rastro = []
                self._encurtar.stop()
            else:
                self.rastro.append((time.monotonic(), p))
                self._aparar()
                self._encurtar.start()
            self.mudouPonteiro.emit()

    def _aparar(self):
        limite = time.monotonic() - RASTRO
        self.rastro = [x for x in self.rastro[:-1] if x[0] > limite] + self.rastro[-1:]

    def _encurtou(self):
        """O mouse parou: o rastro alcança o ponto."""
        self._aparar()
        if len(self.rastro) < 2:
            self._encurtar.stop()
        self.mudouPonteiro.emit()

    def riscar(self, p: QPointF, reto=False):
        """`p` em pontos da página como é vista. Os riscos são guardados como os do app, na página sem rotação."""
        pag = self.pag
        inv, _ = pintura.exibicao(pag.w, pag.h, pag.rot).inverted()
        q = inv.map(QPointF(max(0, min(p.x(), pag.tam[0])), max(0, min(p.y(), pag.tam[1])))).toTuple()
        if self.traco is None:
            self._escuro = self.ferramenta == "marca" and self._fundo_escuro(p)
            self.traco = [q]
        elif reto:
            self.traco = [self.traco[0], q]
        elif q != self.traco[-1]:
            self.traco.append(q)
        self.mudouRiscos.emit()

    def _fundo_escuro(self, p) -> bool:
        """`p` em pontos da página como é vista. Vale o que mais aparece em volta, e não a letra que está embaixo."""
        pag = self.pag
        pm, _ = self.pixmap(pag, 0)
        if not pm or pm.width() < 2:
            return False
        k, lado = pm.width() / pag.tam[0], min(pag.tam) / 12
        area = QRectF((p.x() - lado / 2) * k, (p.y() - lado / 2) * k, lado * k, lado * k).toAlignedRect().intersected(pm.rect())
        if area.isEmpty():
            return False
        im = pm.copy(area).toImage().scaled(16, 16)
        return sorted(im.pixelColor(x, y).lightness() for x in range(16) for y in range(16))[128] < 100

    def _risco(self):
        """Em fundo escuro, o marca-texto comum não aparece, porque só escurece: vira um traço largo e transparente."""
        menor, marca = min(self.pag.w, self.pag.h), self.ferramenta == "marca"
        esp = round(menor / 25 if marca else max(2.0, menor / 250), 2)  # visto de longe, em página de qualquer tamanho
        claro = marca and self._escuro
        return {"id": novo_id(), "t": "marca" if marca and not claro else "tinta", "cor": self.cores[self.ferramenta], "esp": esp,
                "opac": .4 if claro else 1.0, **pintura.tracos_rel([self.traco])}

    def _lembrar(self):
        self._antes.setdefault(self.uid, []).append(list(self.riscos.get(self.uid, [])))

    def terminar_traco(self):
        if self.traco:
            self._lembrar()
            self.riscos.setdefault(self.uid, []).append(self._risco())
        self.traco = None
        self.mudouRiscos.emit()

    def riscos_da_pagina(self) -> list:
        return self.riscos.get(self.uid, []) + ([self._risco()] if self.traco else [])

    def desfazer_risco(self):
        if self.traco:
            self.traco = None
        elif self._antes.get(self.uid):  # só o que está à vista
            self.riscos[self.uid] = self._antes[self.uid].pop()
        self.mudouRiscos.emit()

    def limpar_riscos(self):
        self.traco = None
        if self.riscos.get(self.uid):
            self._lembrar()
            self.riscos[self.uid] = []
        self.mudouRiscos.emit()

    # ------------------------------------------------------------ tempo
    def segundos(self) -> int:
        return (self._somado + (0 if self.pausada else self.tempo.elapsed())) // 1000

    def pausar(self):
        if self.pausada:
            self.tempo.restart()
        else:
            self._somado += self.tempo.elapsed()
        self.pausada = not self.pausada

    def zerar(self):
        self._somado = 0
        self.tempo.restart()

    # ------------------------------------------------------------ anotações
    def anotar(self, uid, texto):
        texto = limpa_fala(texto)
        if texto == self.falas.get(uid, ""):
            return
        self.falas.pop(uid, None)
        if texto:
            self.falas[uid] = texto
        if not self.aba.assinado:  # no PDF assinado, a pergunta sobre a cópia espera a apresentação acabar
            self.aba.aplicar(replace(self.aba.estado, falas=dict(self.falas)), set())

    # ------------------------------------------------------------ teclado
    def tecla(self, e) -> bool:
        k, ctrl = e.key(), bool(e.modifiers() & Qt.ControlModifier)
        if ctrl:
            if k == Qt.Key_Z:
                self.desfazer_risco()
                return True
            return False
        if k == Qt.Key_Escape:
            self.sair()
        elif k in (Qt.Key_Left, Qt.Key_Up, Qt.Key_PageUp, Qt.Key_Backspace) or k == Qt.Key_Space and e.modifiers() & Qt.ShiftModifier:
            self.andar(-1)
        elif k in (Qt.Key_Right, Qt.Key_Down, Qt.Key_PageDown, Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.andar(1)
        elif k == Qt.Key_Home:
            self.ir(0)
        elif k == Qt.Key_End:
            self.ir(len(self.pags) - 1)
        elif k == Qt.Key_L:
            self.usar("ponteiro")
        elif k == Qt.Key_C:
            self.usar("caneta")
        elif k == Qt.Key_G:
            self.usar("marca")
        elif k == Qt.Key_T:
            self.trocar_telas()
        else:
            return False
        return True

    # ------------------------------------------------------------ saída
    def sair(self, perguntar=True):
        """Sem perguntar, os riscos ficam: Ctrl+Z os tira depois. Em PDF assinado, a pergunta sobre a cópia aparece sempre."""
        if self.fim:
            return
        self.terminar_traco()
        self.apresentador.guardar_fala()
        self.fim = True
        manter_acesa(False)
        self.aba.mudou.disconnect(self._mudou)
        app = QGuiApplication.instance()
        app.screenAdded.disconnect(self._telas_mudaram)
        app.screenRemoved.disconnect(self._telas_mudaram)
        j, g = self.janela, self.guia
        j.setEnabled(True)
        for w in (self.plateia, self.apresentador):
            w.hide()
        self.oficina.parar()
        j.apresentacao = None
        if g in j.guias and g.vista:
            j._usar(g)
            g.vista.ir_para(self.i)
            g.vista.setFocus()
        j.activateWindow()
        self._guardar(perguntar)
        self._paginas.clear()  # as imagens saem já, e não quando o Python resolver, talvez em outra thread
        self._minis.clear()
        for f in (self.plateia.folha, self.apresentador.folha, self.apresentador.proxima):
            f._fundo = None
        for w in (self.plateia, self.apresentador):
            w.deleteLater()
        self.acabou.emit()
        self.deleteLater()

    def _guardar(self, perguntar):
        e = novo = self.aba.estado
        vivos = {p.uid for p in e.pags}
        riscos = {u: r for u, r in self.riscos.items() if r and u in vivos}
        if riscos and perguntar and not self._quer_guardar(len(riscos)):
            riscos = {}
        for u, r in riscos.items():
            novo = novo.com_objs(u, novo.da_pagina(u) + tuple(r))
        falas = {k: v for k, v in self.falas.items() if k in vivos}
        if falas != novo.falas:
            novo = replace(novo, falas=falas)
        if novo is not e:
            self.aba.aplicar(novo, set(riscos))

    def _quer_guardar(self, n) -> bool:
        m = QMessageBox(QMessageBox.Question, tr("Apresentação"), tr("Guardar no PDF os riscos feitos na apresentação?"), parent=self.janela)
        m.setInformativeText(tr("Os traços da caneta e do marca-texto ficam na página como as marcações feitas no app, e você pode mudar ou apagar."))
        sim = m.addButton(tr("Guardar"), QMessageBox.AcceptRole)
        nao = m.addButton(tr("Descartar"), QMessageBox.DestructiveRole)
        m.setDefaultButton(sim)
        m.setEscapeButton(sim)  # fechar a janela sem escolher não pode perder o que foi feito
        m.exec()
        descartou = m.clickedButton() is nao
        m.deleteLater()
        return not descartou


def telas() -> list:
    return QGuiApplication.screens()


def abrir_em(w, tela, por_cima=False):
    """Ocupa a tela inteira. `por_cima`: na segunda tela, a barra de tarefas cobriria a página."""
    if bool(w.windowFlags() & Qt.WindowStaysOnTopHint) != por_cima:
        w.setWindowFlag(Qt.WindowStaysOnTopHint, por_cima)
    if w.isVisible() and w.screen() is not tela:
        w.hide()
    w.setScreen(tela)
    w.setGeometry(tela.geometry())
    w.showFullScreen()


def manter_acesa(sim):
    """A tela não apaga enquanto alguém fala sobre a mesma página."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x3 if sim else 0))


@lru_cache(64)
def cursor_de(ferramenta, cor, dpr) -> QCursor:
    """Uma caneta ou um marca-texto, com a ponta na cor em uso. É a ponta que risca."""
    lado = 40
    pm = QPixmap(round(lado * dpr), round(lado * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    # em pé, com a ponta em (0, 0) e o corpo para cima
    if ferramenta == "caneta":
        ponta = [(0, 0), (-3.6, -9), (3.6, -9)]
        corpo = [(-3.6, -9), (-3.6, -31), (3.6, -31), (3.6, -9)]
        faixa = [(-3.6, -25), (-3.6, -27.5), (3.6, -27.5), (3.6, -25)]
    else:
        ponta = [(-3.4, 1.8), (-3.4, -6), (3.4, -6), (3.4, -1.8)]
        corpo = [(-3.4, -6), (-6, -12), (-6, -31), (6, -31), (6, -12), (3.4, -6)]
        faixa = [(-6, -15), (-6, -21), (6, -21), (6, -15)]
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(6, lado - 6)
    p.rotate(42)
    formas = [QPolygonF([QPointF(*q) for q in f]) for f in (corpo, ponta, faixa)]
    p.setPen(QPen(Qt.white, 4.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))  # contorno claro, para aparecer em página escura
    for f in formas[:2]:
        p.drawPolygon(f)
    p.setPen(QPen(QColor("#1b1b1d"), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for f, c in zip(formas, ("#f4f4f5", cor, cor)):
        p.setBrush(QColor(c))
        p.drawPolygon(f)
    p.end()
    return QCursor(pm, 6, lado - 6)


# ==================================================================== a página
class Folha(QWidget):
    """Uma página inteira, do maior tamanho que couber. `adiante`: quantas páginas depois da atual."""

    def __init__(self, ap, adiante=0, margem=0):
        super().__init__()
        self.ap, self.adiante, self.margem = ap, adiante, margem
        self._fundo = None  # (de que é feito, imagem): só o ponteiro e os riscos mudam a cada movimento
        self._ponto = QRect()
        self._pintou = 0.0
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        if not adiante:
            self.setMouseTracking(True)
            self.setFocusPolicy(Qt.StrongFocus)
            ap.mudouPonteiro.connect(self._andou_ponteiro)
            ap.mudouRiscos.connect(self.update)
            ap.mudouFerramenta.connect(self._cursor)
            ap.mudouFerramenta.connect(self._reapontar)
            ap.mudouPagina.connect(self._reapontar)
        ap.mudouPagina.connect(self._trocou)
        ap.chegou.connect(self.update)
        self._trocou()

    @property
    def pag(self):
        i = self.ap.i + self.adiante
        return self.ap.pags[i] if i < len(self.ap.pags) else None

    def _trocou(self):
        n = self.ap.i + self.adiante + 1
        self.setAccessibleName(tr("Página {0} de {1}", n, len(self.ap.pags)) if self.pag else tr("Fim da apresentação"))
        self._fundo = None
        self.update()

    def lugar(self, pag) -> QRectF:
        larg, alt = self.width() - 2 * self.margem, self.height() - 2 * self.margem
        w, h = pag.tam
        k = max(0.0, min(larg / w, alt / h))
        dpr = self.devicePixelRatioF()
        x, y = (round((self.width() - w * k) / 2 * dpr) / dpr, round((self.height() - h * k) / 2 * dpr) / dpr)  # alinhada ao pixel
        return QRectF(x, y, round(w * k * dpr) / dpr, round(h * k * dpr) / dpr)

    def na_pagina(self, pos: QPointF) -> QPointF:
        r, (w, h) = self.lugar(self.pag), self.pag.tam
        return QPointF((pos.x() - r.x()) * w / max(1e-6, r.width()), (pos.y() - r.y()) * h / max(1e-6, r.height()))

    def _onde(self, p) -> QPointF:
        r, (w, h) = self.lugar(self.pag), self.pag.tam
        return QPointF(r.x() + p.x() * r.width() / w, r.y() + p.y() * r.height() / h)

    def _raio(self) -> float:
        r = self.lugar(self.pag)
        return max(4.0, min(r.width(), r.height()) / 70)

    def _andou_ponteiro(self):
        antes, self._ponto = self._ponto, QRect()
        if self.ap.ponteiro is not None and self.pag:
            a = self._raio() * 2 + 2
            for _, p in self.ap.rastro:
                c = self._onde(p)
                self._ponto = self._ponto.united(QRectF(c.x() - a, c.y() - a, 2 * a, 2 * a).toAlignedRect())
        self.update(antes)
        self.update(self._ponto)
        if time.monotonic() - self._pintou > .03:  # o Windows entrega o mouse antes dos desenhos, que podem se atrasar
            self.repaint(self._ponto)

    def _reapontar(self):
        """O ponto aparece onde o mouse está, sem esperar que ele se mexa: o cursor está escondido."""
        if self.ap.ferramenta == "ponteiro" and self.underMouse():
            self._apontar(self.mapFromGlobal(QPointF(QCursor.pos())))

    def _apontar(self, pos):
        """Fora da página, o ponto fica na borda dela: sumir deixaria a pessoa sem ponto e sem cursor."""
        p, (w, h) = self.na_pagina(pos), self.pag.tam
        self.ap.apontar(QPointF(max(0.0, min(p.x(), w)), max(0.0, min(p.y(), h))))

    def _rastro(self, a) -> QPainterPath:
        """Fina no ponto mais antigo e da largura do ponto no atual. Uma forma só, para a transparência não se somar."""
        forma = QPainterPath()
        forma.setFillRule(Qt.WindingFill)
        pts = [self._onde(p) for _, p in self.ap.rastro]
        n = len(pts) - 1
        for k, (p, q) in enumerate(zip(pts, pts[1:])):
            d = q - p
            c = (d.x() ** 2 + d.y() ** 2) ** .5
            if c < .5:
                continue
            u, e, f = QPointF(-d.y() / c, d.x() / c), a * k / n, a * (k + 1) / n
            forma.addPolygon([p - u * e, q - u * f, q + u * f, p + u * e, p - u * e])
            forma.addEllipse(q, f, f)
        return forma

    # ------------------------------------------------------------ pintar
    def paintEvent(self, _):
        self._pintou = time.monotonic()
        p = QPainter(self)
        pag = self.pag
        if not pag:
            p.fillRect(self.rect(), QColor(tema.C["fundo"]))
            p.setPen(QColor(tema.C["fraco"]))
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, tr("Fim da apresentação"))
            return
        r, dpr = self.lugar(pag), self.devicePixelRatioF()
        pm, _ = self.ap.pixmap(pag, round(r.width() * dpr))
        feito = (pm.cacheKey() if pm else 0, self.size().toTuple(), dpr, tema.C["fundo"])
        if not self._fundo or self._fundo[0] != feito:
            f = QPixmap(round(self.width() * dpr), round(self.height() * dpr))
            f.setDevicePixelRatio(dpr)
            f.fill(QColor(tema.C["fundo"]) if self.margem or self.adiante else Qt.black)
            q = QPainter(f)
            pintar_pagina(q, self.ap.aba, pag, pm, r)
            q.end()
            self._fundo = feito, f
        p.drawPixmap(0, 0, self._fundo[1])
        if self.adiante:
            return
        riscos = self.ap.riscos_da_pagina()
        if riscos:
            p.save()
            p.setClipRect(r)
            p.translate(r.topLeft())
            p.scale(r.width() / pag.tam[0], r.height() / pag.tam[1])
            p.setTransform(pintura.exibicao(pag.w, pag.h, pag.rot), True)
            for o in riscos:
                pintura.pintar(p, o)
            p.restore()
        if self.ap.ponteiro is not None:
            p.setRenderHint(QPainter.Antialiasing)
            c, a, cor = self._onde(self.ap.ponteiro), self._raio(), QColor(PONTEIRO)
            p.setPen(Qt.NoPen)
            if len(self.ap.rastro) > 1:
                cor.setAlpha(120)
                p.fillPath(self._rastro(a), cor)
            cor.setAlpha(70)
            p.setBrush(cor)
            p.drawEllipse(c, a * 2, a * 2)
            p.setBrush(QColor(PONTEIRO))
            p.setPen(QPen(Qt.white, max(1.0, a / 6)))
            p.drawEllipse(c, a, a)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.ap.pedir()

    def showEvent(self, e):
        super().showEvent(e)
        self.ap.pedir()

    # ------------------------------------------------------------ mouse
    def _cursor(self):
        f = self.ap.ferramenta
        self.setCursor(cursor_de(f, self.ap.cores[f], self.devicePixelRatioF()) if f in CORES else Qt.BlankCursor if f == "ponteiro" else Qt.ArrowCursor)

    def mousePressEvent(self, e):
        self.setFocus()  # quem escrevia uma anotação volta a passar páginas pelo teclado
        if self.adiante:
            self.ap.andar(self.adiante)
        elif e.button() == Qt.LeftButton:
            if self.ap.ferramenta in CORES:
                if self.lugar(self.pag).contains(e.position()):
                    self.ap.riscar(self.na_pagina(e.position()))
            else:
                self.ap.andar(1)

    mouseDoubleClickEvent = mousePressEvent  # dois cliques rápidos são duas páginas

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        if self.adiante:
            return
        if self.ap.ferramenta == "ponteiro":
            self._apontar(e.position())
        elif self.ap.traco is not None:
            if e.buttons() & Qt.LeftButton:
                self.ap.riscar(self.na_pagina(e.position()), bool(e.modifiers() & Qt.ShiftModifier))
            else:
                self.ap.terminar_traco()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.ap.traco is not None:
            self.ap.terminar_traco()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        if not self.adiante:
            self.ap.apontar(None)


# ==================================================================== botões
def botao(icone, nome, fn, marcavel=False, cor=None):
    b = QToolButton()
    b.setIcon(tema.icone(icone, cor, "#9d9da1" if cor else None))
    b.setIconSize(QSize(21, 21))
    b.setToolTip(nome)
    b.setAccessibleName(nome.split(" (")[0])
    b.setCheckable(marcavel)
    b.setFocusPolicy(Qt.TabFocus)
    b.clicked.connect(lambda _=False: fn())
    return b


class Ferramentas(QWidget):
    """Ponteiro, caneta e marca-texto, com as cores de quem está em uso. Iguais nas duas telas."""

    def __init__(self, ap, cor=None):
        super().__init__()
        self.ap = ap
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.modos = {"ponteiro": botao("ponteiro", tr("Ponteiro (L)"), lambda: ap.usar("ponteiro"), True, cor),
                      "caneta": botao("tinta", tr("Caneta (C)"), lambda: ap.usar("caneta"), True, cor),
                      "marca": botao("grifo", tr("Marca-texto (G)"), lambda: ap.usar("marca"), True, cor)}
        for b in self.modos.values():
            h.addWidget(b)
        self.cores = []
        for f, cs in CORES.items():
            for c in cs:
                b = botao("tinta", tr("Cor: {0}", tema.nome_cor(c)), lambda c=c: ap.usar_cor(c), True)
                b.setIcon(_bolinha(c, cor))
                self.cores.append((f, c, b))
                h.addWidget(b)
        self.b_desf = botao("desfazer", tr("Desfazer o risco (Ctrl+Z)"), ap.desfazer_risco, cor=cor)
        self.b_limpar = botao("borracha", tr("Apagar os riscos desta página"), ap.limpar_riscos, cor=cor)
        h.addWidget(self.b_desf)
        h.addWidget(self.b_limpar)
        for s in (ap.mudouFerramenta, ap.mudouRiscos, ap.mudouPagina):
            s.connect(self.situar)
        self.situar()

    def situar(self):
        for f, b in self.modos.items():
            b.setChecked(f == self.ap.ferramenta)
        for f, c, b in self.cores:
            b.setVisible(f == self.ap.ferramenta)
            b.setChecked(c == self.ap.cores[f])
        self.b_desf.setEnabled(bool(self.ap._antes.get(self.ap.uid)))
        self.b_limpar.setEnabled(bool(self.ap.riscos.get(self.ap.uid)))


class Flutuante(QFrame):
    """Com uma tela só, quem não sabe os atalhos precisa dos botões sobre a página.
    Só aparecem com o mouse perto deles, para nada distrair. Com duas telas, ficam só na de quem apresenta."""

    def __init__(self, plateia):
        super().__init__(plateia)
        ap = plateia.ap
        self.ap = ap
        self.setObjectName("flutuante")
        self.setCursor(Qt.ArrowCursor)
        self.setAccessibleName(tr("Ferramentas da apresentação"))
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 4, 6, 4)
        h.setSpacing(4)
        self.b_antes = botao("antes", tr("Página anterior (←)"), lambda: ap.andar(-1), cor="#ffffff")
        self.b_depois = botao("depois", tr("Próxima página (→)"), lambda: ap.andar(1), cor="#ffffff")
        self.fer = Ferramentas(ap, "#ffffff")
        self.b_trocar = botao("nota", tr("Ver a tela do apresentador (T)"), ap.trocar_telas, cor="#ffffff")
        self.b_sair = botao("fechar", tr("Sair da apresentação (Esc)"), ap.sair, cor="#ffffff")
        for w in (self.b_antes, self.b_depois, None, self.fer, None, self.b_trocar, self.b_sair):
            if w is None:
                w = QFrame(objectName="risca")
                w.setFixedSize(1, 20)
            h.addWidget(w)
        for b in self.findChildren(QToolButton):
            b.setFocusPolicy(Qt.NoFocus)  # o teclado continua passando as páginas
        self.fundo = 0
        self._clarear(False)
        self.hide()
        for s in (ap.mudouFerramenta, ap.mudouPagina, ap.mudouRiscos):
            s.connect(self.situar)

    def _clarear(self, usando):
        """Mais transparente enquanto o mouse está só perto, para a página continuar legível embaixo."""
        fundo = 215 if usando else 145
        if fundo != self.fundo:
            self.fundo = fundo
            self.setStyleSheet(f"#flutuante {{ background: rgba(20, 20, 22, {fundo}); border: 1px solid rgba(255, 255, 255, 60); border-radius: 10px; }}"
                               "#flutuante QWidget { background: transparent; }"
                               "#flutuante #risca { background: rgba(255, 255, 255, 70); }"
                               "#flutuante QToolButton { background: transparent; border: none; border-bottom: 2px solid transparent; border-radius: 6px; padding: 6px 6px 4px 6px; }"
                               "#flutuante QToolButton:hover { background: rgba(255, 255, 255, 50); }"
                               "#flutuante QToolButton:checked { background: rgba(255, 255, 255, 40); border-bottom-color: #E8AE68; }")

    def situar(self):
        self.b_antes.setEnabled(self.ap.i > 0)
        self.b_depois.setEnabled(self.ap.i < len(self.ap.pags) - 1)
        self.layout().activate()
        self.adjustSize()
        self.move(16, self.parent().height() - self.height() - 16)

    def mostrar(self, pos: QPointF):
        """`pos`: onde o mouse está."""
        perto = QRectF(self.geometry()).adjusted(-PERTO, -PERTO, PERTO, PERTO).contains(pos)
        if not perto or self.ap.duas or self.ap.traco:  # no meio de um risco, atrapalhariam
            self.hide()
        elif not self.isVisible():
            self.situar()
            self.show()
            self.raise_()

    def enterEvent(self, e):
        super().enterEvent(e)
        self._clarear(True)

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._clarear(False)


# ==================================================================== a tela da plateia
class Plateia(QWidget):
    def __init__(self, ap):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.ap = ap
        self.setWindowTitle(tr("Apresentação") + " - " + tema.NOME)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setObjectName("plateia")
        self.setStyleSheet("#plateia { background: black; }")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.folha = Folha(ap)
        v.addWidget(self.folha)
        self._parado = QTimer(self, singleShot=True, interval=PARADO)
        self._parado.timeout.connect(self._esconder_cursor)
        self.folha.installEventFilter(self)
        self.botoes = Flutuante(self)

    def _esconder_cursor(self):
        if self.botoes.isVisible() and self.botoes.underMouse():
            self._parado.start()
            return
        self.botoes.hide()
        if self.ap.ferramenta not in CORES:
            self.folha.setCursor(Qt.BlankCursor)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.botoes.situar()

    def eventFilter(self, w, e):
        if e.type() in (QEvent.MouseMove, QEvent.Enter):
            self.folha._cursor()
            self.botoes.mostrar(e.position())
            self._parado.start()
        elif e.type() == QEvent.MouseButtonPress and e.device() and e.device().type() == QInputDevice.DeviceType.TouchScreen and not self.botoes.isVisible():
            self.botoes.mostrar(e.position())  # o dedo não passa perto antes de tocar: o primeiro toque só mostra os botões
            if self.botoes.isVisible():
                self._parado.start()
                return True
        return super().eventFilter(w, e)

    def showEvent(self, e):
        super().showEvent(e)
        self._parado.start()

    def keyPressEvent(self, e):
        if not self.ap.tecla(e):
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self.ap.sair()
        e.accept()


# ==================================================================== a tela de quem apresenta
class _Paginas(QAbstractListModel):
    def __init__(self, ap, pai):
        super().__init__(pai)
        self.ap = ap

    def rowCount(self, _=QModelIndex()):
        return len(self.ap.pags)

    def data(self, i, papel):
        return tr("Página {0}", i.row() + 1) if papel in (Qt.ToolTipRole, Qt.AccessibleTextRole) else None


class _PintorMini(QStyledItemDelegate):
    def __init__(self, tira):
        super().__init__(tira)
        self.ap = tira.ap

    def sizeHint(self, _op, idx):
        w, h = self.ap.pags[idx.row()].tam
        return QSize(round(max(40, min(2 * ALT_MINI, w * ALT_MINI / h))) + 14, ALT_MINI + 30)

    def paint(self, p, op, idx):
        pag, r, atual = self.ap.pags[idx.row()], QRectF(op.rect), idx.row() == self.ap.i
        w, h = pag.tam
        k = min((r.width() - 14) / w, ALT_MINI / h)
        alvo = QRectF(r.center().x() - w * k / 2, r.top() + 6 + (ALT_MINI - h * k) / 2, w * k, h * k)
        p.save()
        if atual or op.state & QStyle.State_MouseOver:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["marcado" if atual else "passa"]))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 5, 5)
        pintar_pagina(p, self.ap.aba, pag, self.ap.miniatura(pag), alvo)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(tema.C["foco" if atual else "borda"]), 2 if atual else 1))
        p.drawRect(alvo)
        p.setPen(QColor(tema.C["texto" if atual else "fraco"]))
        t = str(idx.row() + 1)
        p.drawText(QRectF(r.left(), r.bottom() - 20, r.width(), 18), Qt.AlignCenter, t)
        if pag.uid in self.ap.falas:
            x = r.center().x() + op.fontMetrics.horizontalAdvance(t) / 2 + 5
            tema.icone("tinta").paint(p, QRectF(x, r.bottom() - 18, 13, 13).toRect())
        p.restore()


class Tira(QListView):
    """As miniaturas, para pular de página."""

    def __init__(self, ap):
        super().__init__()
        self.ap = ap
        self.setObjectName("tira")
        self.setModel(_Paginas(ap, self))
        self.setItemDelegate(_PintorMini(self))
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(False)
        self.setHorizontalScrollMode(QListView.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSelectionMode(QListView.NoSelection)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus)  # as setas passam as páginas
        self.setAccessibleName(tr("Páginas"))
        self.setFixedHeight(ALT_MINI + 30 + 14)
        self.clicked.connect(lambda i: ap.ir(i.row()))
        self.horizontalScrollBar().valueChanged.connect(lambda _: ap.pedir())
        ap.chegou.connect(self.viewport().update)
        ap.mudouPagina.connect(self._seguir)

    def _seguir(self):
        if self.model().rowCount():
            self.scrollTo(self.model().index(self.ap.i, 0), QListView.PositionAtCenter)
        self.viewport().update()

    def a_vista(self):
        """As miniaturas que aparecem, a atual primeiro."""
        area, n = self.viewport().rect(), len(self.ap.pags)
        a = self.indexAt(QRect(area).center())
        meio = a.row() if a.isValid() else min(self.ap.i, n - 1)
        saida = []
        for passo in (1, -1):
            i = meio if passo == 1 else meio - 1
            while 0 <= i < n and self.visualRect(self.model().index(i, 0)).intersects(area):
                saida.append(i)
                i += passo
        return sorted(saida, key=lambda i: abs(i - self.ap.i))

    def wheelEvent(self, e):
        b = self.horizontalScrollBar()
        b.setValue(b.value() - (e.angleDelta().y() or e.angleDelta().x()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self, self._chegar)  # só depois disso a lista sabe o que está à vista

    def _chegar(self):
        self._seguir()
        self.ap.pedir()


class Campo(QPlainTextEdit):
    def keyPressEvent(self, e):
        super().keyPressEvent(e)
        e.accept()  # uma seta no fim do texto subiria para a janela e passaria a página


class Apresentador(QWidget):
    def __init__(self, ap):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.ap = ap
        self.setObjectName("apresentador")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowTitle(tr("Tela do apresentador") + " - " + tema.NOME)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 6)
        v.setSpacing(8)
        v.addLayout(self._barra())
        meio = QHBoxLayout()
        meio.setSpacing(12)
        v.addLayout(meio, 1)
        esq = QVBoxLayout()
        esq.setSpacing(4)
        self.folha = Folha(ap, margem=2)
        self.folha.setMinimumSize(200, 150)
        esq.addWidget(self.folha, 1)
        pe = QHBoxLayout()
        pe.addStretch()
        self.b_antes = botao("antes", tr("Página anterior (←)"), lambda: ap.andar(-1))
        self.numero = QLabel(alignment=Qt.AlignCenter)
        self.b_depois = botao("depois", tr("Próxima página (→)"), lambda: ap.andar(1))
        for w in (self.b_antes, self.numero, self.b_depois):
            pe.addWidget(w)
        pe.addStretch()
        esq.addLayout(pe)
        meio.addLayout(esq, 5)
        meio.addLayout(self._lado(), 2)
        self.tira = Tira(ap)
        esq.addWidget(self.tira)  # só embaixo da página: em tela baixa, as anotações precisam da altura toda
        self._relogio = QTimer(self, interval=250)
        self._relogio.timeout.connect(self._horas)
        self._relogio.start()
        self._uid = ap.uid  # de que página é o texto que está no campo
        ap.mudouPagina.connect(self._mudou_pagina)
        ap.chegou.connect(self._comentarios)
        self._mudou_pagina()
        self.situar()

    # ------------------------------------------------------------ montar
    def _barra(self):
        ap, h = self.ap, QHBoxLayout()
        h.setSpacing(4)
        self.passou = QLabel()
        self.passou.setObjectName("cronometro")
        h.addWidget(self.passou)
        self.b_pausa = botao("pausa", tr("Pausar o tempo"), self._pausar)
        h.addWidget(self.b_pausa)
        h.addWidget(botao("zerar", tr("Zerar o tempo"), lambda: (ap.zerar(), self._horas())))
        h.addSpacing(14)
        self.hora = QLabel()
        self.hora.setObjectName("fraco")
        h.addWidget(self.hora)
        h.addSpacing(14)
        self.nome = Dica(ap.aba.nome, Qt.ElideMiddle)
        self.nome.setObjectName("fraco")
        h.addWidget(self.nome, 1)
        self.fer = Ferramentas(ap)
        h.addWidget(self.fer)
        h.addSpacing(14)
        self.b_trocar = botao("trocar_lados", tr("Trocar as telas (T)"), ap.trocar_telas)
        h.addWidget(self.b_trocar)
        self.b_sair = botao("fechar", tr("Sair da apresentação (Esc)"), ap.sair)
        h.addWidget(self.b_sair)
        return h

    def _lado(self):
        v = QVBoxLayout()
        v.setSpacing(5)

        def titulo(t):
            x = QLabel(t)
            x.setObjectName("titulo")
            v.addWidget(x)
            return x
        titulo(tr("Próxima página"))
        self.proxima = Folha(self.ap, 1)
        self.proxima.setMinimumSize(180, 90)
        v.addWidget(self.proxima, 3)
        t = titulo(tr("Anotações"))
        self.campo = Campo()
        self.campo.setPlaceholderText(tr("O que falar nesta página. A plateia não vê."))
        self.campo.setAccessibleName(tr("Anotações desta página"))
        self.campo.setTabChangesFocus(True)
        self.campo.setMinimumHeight(48)
        self.campo.installEventFilter(self)
        self.campo.textChanged.connect(self._avisar)
        t.setBuddy(self.campo)
        v.addWidget(self.campo, 4)
        self.aviso = QLabel(tr("Quem receber o PDF pode ler estas anotações. Para enviar sem elas, use “Cópia sem as anotações da apresentação”, no menu Salvar."))
        self.aviso.setObjectName("fraco")
        self.aviso.setWordWrap(True)
        self.aviso.hide()
        v.addWidget(self.aviso)
        self.t_com = titulo(tr("Comentários do PDF"))
        self.lista = QListWidget()
        self.lista.setWordWrap(True)
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lista.setSelectionMode(QListWidget.NoSelection)
        self.lista.setFocusPolicy(Qt.NoFocus)
        self.lista.setAccessibleName(tr("Comentários do PDF"))
        self.lista.setMinimumHeight(48)
        v.addWidget(self.lista, 3)
        return v

    # ------------------------------------------------------------ situação
    def situar(self):
        dica = tr("Trocar as telas (T)") if self.ap.duas else tr("Ver a tela da plateia (T)")
        self.b_trocar.setToolTip(dica)
        self.b_trocar.setAccessibleName(dica.split(" (")[0])
        self._horas()

    def _horas(self):
        s = self.ap.segundos()
        t = f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"
        if t != self.passou.text():
            self.passou.setText(t)
            self.passou.setAccessibleName(tr("Tempo de apresentação: {0}", t))
        self.hora.setText(QLocale.system().toString(QTime.currentTime(), QLocale.ShortFormat))

    def _pausar(self):
        self.ap.pausar()
        self.b_pausa.setIcon(tema.icone("seguir" if self.ap.pausada else "pausa"))
        nome = tr("Continuar o tempo") if self.ap.pausada else tr("Pausar o tempo")
        self.b_pausa.setToolTip(nome)
        self.b_pausa.setAccessibleName(nome)
        self._horas()

    def _mudou_pagina(self):
        ap = self.ap
        self.numero.setText(tr("Página {0} de {1}", ap.i + 1, len(ap.pags)))
        self.b_antes.setEnabled(ap.i > 0)
        self.b_depois.setEnabled(ap.i < len(ap.pags) - 1)
        if self._uid != ap.uid or not self.campo.hasFocus():  # guardar o que se escreve não pode mexer no cursor
            self._uid = ap.uid
            t = ap.falas.get(ap.uid, "")
            if t != self.campo.toPlainText():
                self.campo.setPlainText(t)
        self._avisar()
        self._comentarios()

    def _avisar(self):
        self.aviso.setVisible(bool(self.ap.falas or self.campo.toPlainText().strip()))

    def _comentarios(self):
        notas = self.ap.comentarios.get(self.ap.uid, (None, []))[1]
        textos = [(f"“{t[:80]}{'…' if len(t) > 80 else ''}”\n" if t else "") + n for t, n in notas]
        if textos != [self.lista.item(k).text() for k in range(self.lista.count())]:
            self.lista.clear()
            for t in textos:
                self.lista.addItem(QListWidgetItem(t))
        for w in (self.t_com, self.lista):
            w.setVisible(bool(textos))

    def guardar_fala(self):
        t = self.campo.toPlainText()
        if len(t) > MAXIMO_FALA:
            t = t[:MAXIMO_FALA]
        self.ap.anotar(self._uid, t)

    # ------------------------------------------------------------ eventos
    def eventFilter(self, w, e):
        if w is self.campo:
            if e.type() == QEvent.KeyPress:
                if e.key() == Qt.Key_Escape:  # sai do texto, e não da apresentação
                    self.folha.setFocus()
                    return True
                if e.key() in (Qt.Key_PageUp, Qt.Key_PageDown):  # é o que os controles de apresentação enviam
                    return self.ap.tecla(e)
            elif e.type() == QEvent.FocusOut:
                self.guardar_fala()
        return super().eventFilter(w, e)

    def keyPressEvent(self, e):
        if not self.ap.tecla(e):
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self.ap.sair()
        e.accept()


def _bolinha(cor, borda=None):
    from PySide6.QtGui import QIcon
    pm = QPixmap(42, 42)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(borda or tema.C["contorno"]), 2))
    p.setBrush(QColor(cor))
    p.drawEllipse(7, 7, 28, 28)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)
