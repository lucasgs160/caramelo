"""Área de leitura e edição: páginas, seleção de texto, ferramentas e objetos."""
from __future__ import annotations

import bisect
import math
import threading
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import replace

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QThread, QTimer, Qt, Signal
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
                           QTextCursor, QTextDocument, QTransform)
from PySide6.QtWidgets import QFrame, QGraphicsItem, QGraphicsScene, QGraphicsTextItem, QGraphicsView, QToolTip

from . import anonimizar, assinatura, campos, campos_pdf, fixos, pintura, previa, tema
from .idioma import tr
from .modelo import DE_TEXTO
from .pecas import sem_formato
from .pdfio import Acervo
from .previa import PreviaDeLinks
from .tardio import np
from .vista_base import ajustar_altura
from .vista_campos import CamposNaPagina
from .vista_objetos import EdicaoObjetos
from .vista_texto import TextoELinks


PX = 96 / 72  # 100% de zoom
VAO = 14
MAX_PIXELS = 6e6
MEMORIA = 350e6  # páginas já desenhadas que ficam guardadas
TECLAS = {Qt.Key_V: "selecionar", Qt.Key_G: "grifo", Qt.Key_S: "sublinhado", Qt.Key_R: "riscado",
          Qt.Key_C: "tinta", Qt.Key_B: "borracha", Qt.Key_N: "nota", Qt.Key_T: "texto", Qt.Key_A: "anon"}


def _peso(pm: QPixmap) -> int:
    return pm.width() * pm.height() * 4


def escurecer(img: QImage) -> QImage:
    """Inverte só a luminosidade: fundo escuro, letras claras, cores preservadas."""
    img = img.convertToFormat(QImage.Format_RGB32)
    a = np.frombuffer(img.bits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, : img.width() * 4]
    a = a.reshape(img.height(), img.width(), 4)
    rgb = a[:, :, :3].astype(np.int16)
    base = 255 - rgb.max(axis=2) - rgb.min(axis=2)
    rgb += base[:, :, None]
    a[:, :, :3] = (28 + rgb * (227 / 255)).astype(np.uint8)
    return img


class Desenhista(QThread):
    """Desenha páginas em segundo plano; o pedido mais urgente sai primeiro."""
    pronto = Signal(object, object)

    def __init__(self, acervo: Acervo, pai=None):
        super().__init__(pai)
        self.acervo = acervo
        self._cond = threading.Condition()
        self._fila: dict = {}
        self._fim = False

    def pedir(self, chave, prio, pag, escala, recorte=None, escuro=False):
        with self._cond:
            self._fila[chave] = (prio, pag, escala, recorte, escuro)
            self._cond.notify()

    def descartar(self, manter):
        with self._cond:
            self._fila = {k: v for k, v in self._fila.items() if manter(k)}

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
                _, pag, escala, recorte, escuro = self._fila.pop(chave)
            if chave[0] == "previa":  # aqui, `escala` leva o que a prévia precisa saber do link
                try:
                    img, *resto = previa.desenhar(self.acervo, pag, *escala)
                    feito = (escurecer(img) if escuro else img, *resto)
                except Exception:
                    feito = None  # fica a dica com o número da página
                self.pronto.emit(chave, feito)
                continue
            try:
                img = self.acervo.desenhar(pag, escala, recorte)
                if escuro:
                    img = escurecer(img)
            except Exception:
                img = QImage(8, 8, QImage.Format_RGB32)
                img.fill(QColor(tema.SEM_IMAGEM))
            self.pronto.emit(chave, img)


class PagItem(QGraphicsItem):
    def __init__(self, vista: "Vista", i: int):
        super().__init__()
        self.vista, self.i = vista, i
        self.pag = vista.aba.estado.pags[i]
        self.ultimo: QPixmap | None = None
        self.detalhe = None  # (chave, retângulo exibido, pixmap)
        self.setFlag(QGraphicsItem.ItemUsesExtendedStyleOption)

    @property
    def transf(self) -> QTransform:
        return pintura.exibicao(self.pag.w, self.pag.h, self.pag.rot)

    def boundingRect(self):
        return QRectF(0, 0, *self.pag.tam)

    def paint(self, p, opcao, _w=None):
        v = self.vista
        w, h = self.pag.tam
        area = self.boundingRect()
        escuro = v.pagina_escura
        t = p.worldTransform()
        dpr = p.device().devicePixelRatioF()
        ax, ay = t.map(0.0, 0.0)
        ax, ay = round(ax * dpr) / dpr, round(ay * dpr) / dpr  # alinhado ao pixel: letra nítida
        p.save()
        p.resetTransform()
        alvo = QRectF(ax, ay, w * t.m11(), h * t.m22())
        p.fillRect(alvo, QColor(tema.PAGINA_ESCURA) if escuro else Qt.white)
        pm, exato = v.pixmap_de(self)
        if pm:
            if exato:
                p.drawPixmap(QPointF(ax, ay), pm)
            else:
                p.setRenderHint(QPainter.SmoothPixmapTransform)
                p.drawPixmap(alvo, pm, QRectF(pm.rect()))
        if self.detalhe and self.detalhe[0] == v.chave_detalhe(self):
            _, r, dpm = self.detalhe
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(QRectF(ax + r.x() * t.m11(), ay + r.y() * t.m22(), r.width() * t.m11(),
                                r.height() * t.m22()), dpm, QRectF(dpm.rect()))
        if escuro or tema.C["fundo"] == tema.CLARO["fundo"]:  # fio só onde página e mesa têm tons próximos
            p.setPen(QColor(tema.C["borda"]))
            p.setBrush(Qt.NoBrush)
            p.drawRect(alvo.adjusted(.5, .5, -.5, -.5))
        p.restore()
        p.save()
        p.setClipRect(area)
        fixos.pintar(p, v.aba.estado, self.pag, escuro)
        p.setTransform(self.transf, True)
        for c in v.aba.acervo.campos_da(self.pag):
            if not c["so_leitura"] and c["tipo"] not in ("botao", "assinatura"):
                p.fillRect(c["ret"], QColor(*tema.CAMPO_PDF))
        objs = v.objetos(self.pag.uid)
        for o in anonimizar.por_cima(objs if v.montando else campos.filtrar(v.aba.estado, objs)):
            ed = "digitando" if v.editor and v.editor.obj["id"] == o["id"] else "montar" if v.montando else True
            pintura.pintar(p, o, v.aba.imagens, ed, escuro,
                           o["t"] == "assinatura" and v.tem_conflito(self.pag, o))
        for quads, atual in v.realces(self):
            cam = QPainterPath()
            cam.setFillRule(Qt.WindingFill)
            for q in quads:
                cam.addPolygon(QPolygonF([QPointF(q[k], q[k + 1]) for k in (0, 2, 6, 4)]))
                cam.closeSubpath()
            p.fillPath(cam, QColor(*(tema.ACHADO if atual else tema.TEXTO_MARCADO)))
            if atual:  # contorno, porque um fundo laranja se confundia com o grifo
                p.setPen(QPen(QColor(tema.CARAMELO if escuro else tema.ORELHA), 1.8))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(cam.boundingRect().adjusted(-2, -1.5, 2, 1.5), 2, 2)
        if v.pintar_diferencas:
            v.pintar_diferencas(p, self.pag.uid)
        v.pintar_traco(p, self)
        p.restore()
        if not v.montando:
            for o in objs:
                if o.get("nota") and "quads" in o:
                    self._pintar_sinal(p, self.sinal_de(o))

    def sinal_de(self, o) -> QRectF:
        """Lugar do balão que mostra que o grifo tem comentário: no canto do último trecho, como a página é vista."""
        q = o["quads"][-1]
        r = self.transf.map(QPolygonF([QPointF(q[k], q[k + 1]) for k in (0, 2, 6, 4)])).boundingRect()
        w, h = self.pag.tam
        return QRectF(max(0, min(r.right() - 3, w - 10)), max(0, min(r.top() - 6, h - 9)), 10, 9)

    @staticmethod
    def _pintar_sinal(p, r):
        """Só na tela: não vai para o PDF, a impressão nem as miniaturas."""
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        c = r.adjusted(.5, .5, -.5, -2.5)
        balao, ponta = QPainterPath(), QPainterPath()
        balao.addRoundedRect(c, 1.8, 1.8)
        ponta.addPolygon(QPolygonF([QPointF(c.left() + 1.6, c.bottom() - .5), QPointF(c.left() + 1.6, r.bottom()), QPointF(c.left() + 4.4, c.bottom() - .5)]))
        p.setPen(QPen(QColor(tema.ORELHA), .7))
        p.setBrush(QColor(tema.CARAMELO))
        p.drawPath(balao.united(ponta))
        p.setPen(QPen(QColor(tema.NARIZ), .8))
        for y in (.36, .68):
            p.drawLine(QPointF(c.left() + 2, c.top() + c.height() * y), QPointF(c.right() - 2, c.top() + c.height() * y))
        p.restore()


class _SemArquivos(QTextDocument):
    """Texto que nunca carrega imagens: o que foi copiado de um site poderia mandar buscar um arquivo, até na rede."""

    def loadResource(self, tipo, endereco):
        i = QImage(1, 1, QImage.Format_ARGB32_Premultiplied)  # com uma resposta vazia, o Qt leria o arquivo por conta própria
        i.fill(0)
        return i


class EditorTexto(QGraphicsTextItem):
    """Digitação direta na página, com a mesma composição usada no PDF."""

    def __init__(self, vista, item, obj, novo):
        super().__init__(item)
        self.vista, self.item, self.obj, self.novo = vista, item, dict(obj), novo
        self.pronto = False
        self._doc = _SemArquivos()
        self.setDocument(self._doc)
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.setAcceptDrops(False)
        self.document().setPlainText(obj["texto"])
        self.estilo()
        self.document().contentsChanged.connect(self._cresceu)
        self.pronto = True

    def estilo(self):
        o = self.obj
        cor = pintura.cor_na_tela(o["cor"], self.vista.pagina_escura and not o.get("fundo"))
        pintura.configurar_documento(self.document(), o["fonte"], o["negrito"], o["italico"], cor,
                                     o["alinhar"], pintura.largura_texto(o) * pintura.FONTE_BASE / o["tam"])
        self.setDefaultTextColor(cor)
        f = pintura.folga(o)
        k = o["tam"] / pintura.FONTE_BASE
        r = pintura.ret(o)
        t = QTransform().scale(k, k) * QTransform.fromTranslate(r.x() + f, r.y() + f)
        self.setTransform(t * pintura.giro(o) * self.item.transf)

    def _cresceu(self):
        if not self.pronto:
            return
        self.pronto = False
        o = self.obj
        o["texto"] = self.toPlainText()
        alt = max(o["tam"] * 1.4, self.document().size().height() * o["tam"] / pintura.FONTE_BASE
                  + 2 * pintura.folga(o))
        ajustar_altura(o, alt)
        self.estilo()
        self.pronto = True
        self.vista.viewport().update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if e.reason() != Qt.PopupFocusReason:
            QTimer.singleShot(0, self.vista.terminar_texto)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape or (e.key() in (Qt.Key_Return, Qt.Key_Enter) and e.modifiers() & Qt.ControlModifier):
            self.vista.terminar_texto()
            return
        if e.matches(QKeySequence.Paste):  # só o texto: a formatação é a da caixa
            self.textCursor().insertText(QGuiApplication.clipboard().mimeData().text())
            return
        super().keyPressEvent(e)

    def paint(self, p, op, w=None):
        op.state = op.state & ~op.state.State_HasFocus
        super().paint(p, op, w)


class Vista(EdicaoObjetos, TextoELinks, PreviaDeLinks, CamposNaPagina, QGraphicsView):
    selecaoMudou = Signal()
    ferramentaMudou = Signal(str)
    paginaMudou = Signal(int)
    zoomMudou = Signal(float)
    recebeuImagem = Signal(QImage, object)
    pediuEditar = Signal(str, dict)  # uid, objeto (imagem, nota ou assinatura)
    pediuNota = Signal(str, dict)
    teclouCor = Signal(int)
    aviso = Signal(str)
    montagemMudou = Signal(bool)
    pediuImprimir = Signal()
    saltou = Signal()  # seguiu um link ou voltou dele
    escapou = Signal()  # Esc sem nada para cancelar
    rolou = Signal()  # a pessoa foi para outro ponto do PDF
    deslocou = Signal(float)  # em páginas: o ponto mudou por outro motivo, como o zoom, a largura ou páginas novas

    def __init__(self, aba, config, pai=None):
        super().__init__(pai)
        self.aba, self.config = aba, config
        self.setScene(QGraphicsScene(self))
        self.setFrameShape(QFrame.NoFrame)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.NoAnchor)
        self.setRenderHint(QPainter.Antialiasing)
        self.setMouseTracking(True)
        self.setAcceptDrops(False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.itens: list[PagItem] = []
        self._topos: list[float] = []
        self.ferramenta = "selecionar"
        self.forma = "retangulo"
        self.pagina_escura = False
        self.modo = "continuo"
        self.ajuste = "largura"
        self.zoom = 1.0
        self.atual = 0
        self.sel_uid, self.sel = "", []
        self.sel_ext = None  # anotação de outro programa
        self.editor: EditorTexto | None = None
        self.campo = None
        self.montando = False  # montagem de formulário: só os campos são editáveis
        self.tipo_campo = "texto"
        self._grupo_opcao = ""
        self._ordem: list = []
        self._previa: dict = {}
        self._acao: dict | None = None
        self._tsel = None  # ((página, letra), (página, letra))
        self.achados: dict = {}
        self.achado_atual = None
        self.pintar_diferencas = None  # função (pintor, uid da página), durante uma comparação
        self._conflitos: dict = {}
        self._avisadas: set = set()
        self._np: OrderedDict = OrderedDict()
        self._vt = aba.acervo.versao_texto
        self._cache: OrderedDict = OrderedDict()
        self._bytes = 0
        self._espaco = False
        self._quieta = False
        self._voltas: list[tuple] = []  # de onde se saiu por um link: (página, deslocamento)
        self.desenhista = Desenhista(aba.acervo, self)
        self.desenhista.pronto.connect(self._chegou)
        self.desenhista.start(QThread.LowPriority)
        self._preparar_previa()
        self._parado = QTimer(self, singleShot=True, interval=130)
        self._parado.timeout.connect(self._assentar)
        aba.mudou.connect(self._mudou)
        self.verticalScrollBar().valueChanged.connect(self._rolou)
        self.horizontalScrollBar().valueChanged.connect(self._rolou_de_lado)
        self.montar()

    def encerrar(self):
        self.fechar_previa()
        self.terminar_texto()
        self.terminar_campo()
        self.desenhista.parar()

    # ================================================================ layout
    def montar(self):
        self.scene().clear()
        self.itens = []
        for i in range(len(self.aba.estado.pags)):
            it = PagItem(self, i)
            self.scene().addItem(it)
            self.itens.append(it)
        self.atual = min(self.atual, len(self.itens) - 1)
        self._posicionar()

    def _posicionar(self):
        y, larg = VAO, max(it.pag.tam[0] for it in self.itens)
        self._topos = []
        for it in self.itens:
            w, h = it.pag.tam
            vis = self.modo == "continuo" or it.i == self.atual
            it.setVisible(vis)
            if self.modo == "unica":
                it.setPos(-w / 2, VAO)
                self._topos.append(VAO)
            else:
                it.setPos(-w / 2, y)
                self._topos.append(y)
                y += h + VAO
        if self.modo == "unica":
            w, h = self.itens[self.atual].pag.tam
            larg, y = w, h + 2 * VAO
        self.setSceneRect(-larg / 2 - VAO, 0, larg + 2 * VAO, y)
        self._aplicar_ajuste()

    def _mudou(self, uids):
        self.fechar_previa()
        if self._tsel and uids is None:
            self._tsel = None
        if uids is None:
            with self._sem_rolar():
                pos = self.guardar_posicao()
                antigos = {it.pag.uid: it.ultimo for it in self.itens}
                uid = self.itens[self.atual].pag.uid if self.itens else ""
                self.editor = None
                self.montar()
                for it in self.itens:
                    it.ultimo = antigos.get(it.pag.uid)
                novo = next((it.i for it in self.itens if it.pag.uid == uid), min(pos["pag"], len(self.itens) - 1))
                self.ir_para(novo, pos["dy"])
        vivos = {o["id"] for o in self.aba.estado.da_pagina(self.sel_uid)}
        if self.sel and not set(self.sel) <= vivos:
            self.sel = [s for s in self.sel if s in vivos]
        self.sel_ext = None
        self._conflitos.clear()
        self._vigiar_assinaturas(uids)
        self.selecaoMudou.emit()
        self.viewport().update()

    # ================================================================ zoom e rolagem
    @property
    def escala(self):
        return self.zoom * PX

    def posicao(self) -> float:
        """O ponto no alto da tela, em páginas: 2.5 é o meio da terceira."""
        if not self.itens:
            return 0.0
        y = self.mapToScene(0, 0).y()
        if self.modo == "unica":
            i, y = self.atual, max(0.0, y)
        else:
            i = max(0, bisect.bisect_right(self._topos, y + VAO / 2) - 1)
            y -= self._topos[i] - VAO / 2
        return i + min(.999, y / (self.itens[i].pag.tam[1] + VAO))

    def rolar_ate(self, t: float):
        """O contrário de `posicao`. Fora do PDF, para na ponta mais próxima."""
        if not self.itens:
            return
        i = max(0, min(len(self.itens) - 1, math.floor(t + 1e-6)))
        dy = min(1.0, t - i) * (self.itens[i].pag.tam[1] + VAO)
        self.ir_para(i, dy - (VAO if self.modo == "unica" else VAO / 2))

    @contextmanager
    def _sem_rolar(self):
        """O que muda aqui dentro não é a pessoa rolando: o outro lado, se rola junto, fica onde está."""
        if self._quieta:
            yield
            return
        antes, self._quieta = self.posicao(), True
        try:
            yield
        finally:
            self._quieta = False
            d = self.posicao() - antes
            if d:
                self.deslocou.emit(d)

    def _avisar_rolagem(self):
        if not self._quieta:
            self.rolou.emit()

    def _aplicar_ajuste(self):
        if self.ajuste in ("largura", "pagina") and self.itens:
            w, h = self.itens[self.atual].pag.tam
            if self.modo == "continuo":
                w = max(it.pag.tam[0] for it in self.itens)
            vw = self.viewport().width() - 2
            z = vw / (w + 2 * VAO) / PX
            if self.ajuste == "pagina":
                z = min(z, (self.viewport().height() - 2) / (h + 1.4 * VAO) / PX)
            self._zoom(z)
        else:
            self._zoom(self.zoom)

    def _zoom(self, z):
        self.fechar_previa()
        self.zoom = max(.08, min(16.0, z))
        # ajustada, a página cabe na largura; o arredondamento faria a barra aparecer sem ter o que rolar
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded if self.ajuste == "livre" else Qt.ScrollBarAlwaysOff)
        self.setTransform(QTransform.fromScale(self.escala, self.escala))
        self.zoomMudou.emit(self.zoom)
        self._parado.start()

    def ajustar(self, modo):
        with self._sem_rolar():
            pos = self.guardar_posicao()
            self.ajuste = modo
            self._aplicar_ajuste()
            self.ir_para(pos["pag"], 0 if modo == "pagina" else pos["dy"])

    def definir_zoom(self, z, ancora=None):
        self.terminar_campo()
        ancora = QPointF(ancora) if ancora is not None else QPointF(self.viewport().rect().center())
        antes = self.viewportTransform().inverted()[0].map(ancora)
        with self._sem_rolar():
            self.ajuste = "livre"
            self._zoom(z)
            d = self.viewportTransform().map(antes) - ancora
            h, v = self.horizontalScrollBar(), self.verticalScrollBar()
            h.setValue(h.value() + round(d.x()))
            v.setValue(v.value() + round(d.y()))

    def definir_modo(self, modo):
        with self._sem_rolar():
            i = self.atual
            self.modo = modo
            self._posicionar()
            self.ir_para(i)

    def resizeEvent(self, e):
        with self._sem_rolar():
            super().resizeEvent(e)
            self.fechar_previa()
            if self.itens and self.ajuste != "livre":
                pos = self.guardar_posicao()
                self._aplicar_ajuste()
                self.ir_para(pos["pag"], pos["dy"])
        self._parado.start()

    def guardar_posicao(self) -> dict:
        y = self.mapToScene(0, 0).y()
        i = self.atual if self.modo == "unica" else max(0, bisect.bisect_right(self._topos, y + VAO) - 1)
        return {"pag": i, "dy": y - (self._topos[i] if self._topos else 0), "zoom": self.zoom,
                "ajuste": self.ajuste, "x": self.horizontalScrollBar().value()}

    def restaurar_posicao(self, d: dict):
        if d:
            with self._sem_rolar():
                self.ajuste, self.zoom = d.get("ajuste", "largura"), d.get("zoom", 1.0)
                self._aplicar_ajuste()
                self.ir_para(d.get("pag", 0), d.get("dy"))
                self.horizontalScrollBar().setValue(d.get("x", 0))

    def ir_para(self, i: int, dy=None):
        i = max(0, min(i, len(self.itens) - 1))
        if self.modo == "unica" and i != self.atual:
            self.atual = i
            self._posicionar()
        y = self._topos[i] + (-VAO / 2 if dy is None else dy)
        v = self.verticalScrollBar()
        atual = self.mapToScene(0, 0).y()
        v.setValue(v.value() + round((y - atual) * self.escala))
        self._definir_atual(i if dy is None else None)
        self._avisar_rolagem()

    def mostrar(self, i: int, r: QRectF):
        """Rola só se o trecho não estiver visível."""
        if self.modo == "unica":
            self.ir_para(i)
        it = self.itens[i]
        alvo = it.mapRectToScene(it.transf.mapRect(r))
        vis = self.mapToScene(self.viewport().rect()).boundingRect()
        if not vis.adjusted(0, 20, 0, -20).contains(alvo.center()):
            v = self.verticalScrollBar()
            v.setValue(v.value() + round((alvo.center().y() - vis.center().y()) * self.escala))
            h = self.horizontalScrollBar()
            h.setValue(h.value() + round((alvo.center().x() - vis.center().x()) * self.escala))
        self._definir_atual(i)

    def levar(self, i: int, r: QRectF):
        """Põe o trecho na parte de cima da tela, na mesma altura em qualquer PDF."""
        if self.modo == "unica":
            self.ir_para(i)
        alvo = self.itens[i].mapRectToScene(self.itens[i].transf.mapRect(r))
        vis = self.mapToScene(self.viewport().rect()).boundingRect()
        self.ir_para(i, alvo.top() - .3 * vis.height() - self._topos[i])
        if alvo.left() < vis.left() or alvo.right() > vis.right():
            h = self.horizontalScrollBar()
            h.setValue(h.value() + round((alvo.center().x() - vis.center().x()) * self.escala))
        self._definir_atual(i)

    def _definir_atual(self, i=None):
        if i is None:
            if self.modo == "unica":
                i = self.atual
            else:
                y = self.mapToScene(0, self.viewport().height() // 3).y()
                i = max(0, bisect.bisect_right(self._topos, y) - 1)
        if i != self.atual:
            self.atual = i
            self.paginaMudou.emit(i)

    def _rolou(self, _):
        self.fechar_previa()
        self.terminar_campo()
        self._definir_atual()
        self._avisar_rolagem()
        self._parado.start()

    def _rolou_de_lado(self, _):
        self.fechar_previa()
        self._parado.start()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.definir_zoom(self.zoom * 1.0015 ** e.angleDelta().y(), e.position())
            return
        if self.modo == "unica":
            v, d = self.verticalScrollBar(), e.angleDelta().y()
            if d < 0 and v.value() >= v.maximum() and self.atual + 1 < len(self.itens):
                self.ir_para(self.atual + 1)
                self.paginaMudou.emit(self.atual)
                return
            if d > 0 and v.value() <= v.minimum() and self.atual > 0:
                self.ir_para(self.atual - 1)
                v.setValue(v.maximum())
                self.paginaMudou.emit(self.atual)
                return
        super().wheelEvent(e)

    # ================================================================ imagens das páginas
    def _escala_px(self, pag):
        """Escala em pixels reais, limitada para não estourar a memória."""
        e = self.escala * self.viewport().devicePixelRatioF()
        lim = math.sqrt(MAX_PIXELS / (pag.w * pag.h))
        return min(e, lim), e > lim

    def _chave(self, pag, escala):
        return (pag.src, pag.idx, pag.rot, pag.w, pag.h, round(escala, 4), self.aba.acervo.versao, self.pagina_escura)

    def pixmap_de(self, it: PagItem):
        escala, _ = self._escala_px(it.pag)
        ch = self._chave(it.pag, escala)
        pm = self._cache.get(ch)
        if pm:
            self._cache.move_to_end(ch)
            it.ultimo = pm
            return pm, not self._escala_px(it.pag)[1]
        self.desenhista.pedir(ch, 0, it.pag, escala, None, self.pagina_escura)
        return it.ultimo, False

    def chave_detalhe(self, it):
        _, passou = self._escala_px(it.pag)
        return (it.pag.uid, round(self.escala, 4), self.aba.acervo.versao, self.pagina_escura) if passou else None

    def visiveis(self):
        r = self.mapToScene(self.viewport().rect()).boundingRect()
        if self.modo == "unica":
            return [self.itens[self.atual]] if self.itens else []
        a = max(0, bisect.bisect_right(self._topos, r.top()) - 1)
        b = bisect.bisect_left(self._topos, r.bottom())
        return self.itens[a:b]

    def _assentar(self):
        """Rolagem parou: descarta pedidos velhos, adianta vizinhas e refina zoom alto."""
        vis = self.visiveis()
        if not vis:
            return
        viz = vis + self.itens[max(0, vis[0].i - 1): vis[0].i] + self.itens[vis[-1].i + 1: vis[-1].i + 3]
        chaves = {self._chave(it.pag, self._escala_px(it.pag)[0]): it for it in viz}
        self.desenhista.descartar(lambda k: k[0] in ("mini", "previa") or k in chaves)
        for ch, it in chaves.items():
            if ch not in self._cache:
                self.desenhista.pedir(ch, 0 if it in vis else 5, it.pag, ch[5], None, self.pagina_escura)
        for it in vis:
            cd = self.chave_detalhe(it)
            if cd:
                r = it.mapRectFromScene(self.mapToScene(self.viewport().rect()).boundingRect())
                r = r.intersected(it.boundingRect())
                if not r.isEmpty():
                    self.desenhista.pedir(("detalhe", it.i, cd, r.getRect()), -1, it.pag,
                                          self.escala * self.viewport().devicePixelRatioF(), r, self.pagina_escura)

    def _chegou(self, ch, img):
        if ch[0] == "mini":  # miniatura: quem usa é o painel
            return
        if ch[0] == "previa":
            self._chegou_previa(ch, img)
            return
        dpr = self.viewport().devicePixelRatioF()
        pm = QPixmap.fromImage(img)
        if ch[0] == "detalhe":
            if ch[1] < len(self.itens):
                self.itens[ch[1]].detalhe = (ch[2], QRectF(*ch[3]), pm)
        else:
            pm.setDevicePixelRatio(dpr)
            if ch[6] != self.aba.acervo.versao:
                return
            velho = self._cache.pop(ch, None)
            self._bytes += _peso(pm) - (_peso(velho) if velho else 0)
            self._cache[ch] = pm
            while self._bytes > MEMORIA and len(self._cache) > 3:
                self._bytes -= _peso(self._cache.popitem(last=False)[1])
        self.viewport().update()

    def definir_pagina_escura(self, sim):
        self.fechar_previa()
        self.pagina_escura = sim
        self._cache.clear()
        self._bytes = 0
        self._parado.start()
        self.viewport().update()

    # ================================================================ coordenadas
    def pagina_em(self, pos, perto=False):
        """(item, ponto na página sem rotação) sob a posição na janela."""
        c = self.viewportTransform().inverted()[0].map(QPointF(pos))
        if self.modo == "unica":
            it = self.itens[self.atual]
        else:
            it = self.itens[max(0, bisect.bisect_right(self._topos, c.y()) - 1)]
        local = c - it.pos()
        if not perto and not it.boundingRect().contains(local):
            return None, None
        return it, it.transf.inverted()[0].map(local)

    def ponto_em(self, it, pos) -> QPointF:
        c = self.viewportTransform().inverted()[0].map(QPointF(pos))
        return it.transf.inverted()[0].map(c - it.pos())

    def item_de(self, uid) -> PagItem | None:
        return next((it for it in self.itens if it.pag.uid == uid), None)

    def na_tela(self, it, r: QRectF) -> QRect:
        return self.viewportTransform().mapRect(it.mapRectToScene(it.transf.mapRect(r))).toRect()

    @staticmethod
    def caixa_vista(pag, r: QRectF) -> dict:
        return assinatura.caixa_vista(pag, r)

    # ================================================================ objetos
    def objetos(self, uid):
        lista = self.aba.estado.da_pagina(uid)
        if uid == self.sel_uid or self._previa:
            lista = [self._previa.get(o["id"], o) for o in lista]
            lista = [o for o in lista if o is not None]
        if self.editor and self.editor.item.pag.uid == uid:
            if self.editor.novo:
                lista = [*lista, self.editor.obj]
            else:
                lista = [self.editor.obj if o["id"] == self.editor.obj["id"] else o for o in lista]
        return lista

    def objeto_em(self, it, p: QPointF):
        tol = (1 if self.montando else 4) / self.escala
        for o in reversed(self.editaveis(it.pag.uid)):
            if self._toca(o, p, tol):
                return o
        return None

    def sinal_em(self, it, p: QPointF):
        """O grifo comentado cujo balão está sob o ponto."""
        if self.montando:
            return None
        q, tol = it.transf.map(p), 2 / self.escala
        return next((o for o in reversed(self.aba.estado.da_pagina(it.pag.uid)) if o.get("nota") and "quads" in o
                     and it.sinal_de(o).adjusted(-tol, -tol, tol, tol).contains(q)), None)

    @staticmethod
    def _toca(o, p, tol):
        if not pintura.caixa(o).adjusted(-tol, -tol, tol, tol).contains(p):
            return False
        if "quads" in o:
            return any(QPolygonF(q).containsPoint(p, Qt.WindingFill) for q in pintura.pontos_quads(o))
        q = pintura.giro(o).inverted()[0].map(p)
        if o["t"] in ("tinta", "marca"):
            return Vista._perto(pintura.tracos_abs(o), q, o["esp"] / 2 + tol)
        if o["t"] == "forma" and o["forma"] in pintura.LINHAS:
            return Vista._perto([[(o["x"], o["y"]), (o["x"] + o["w"], o["y"] + o["h"])]], q, o["esp"] / 2 + tol)
        return pintura.ret(o).adjusted(-tol, -tol, tol, tol).contains(q)

    @staticmethod
    def _perto(tracos, p, d):
        for t in tracos:
            for a, b in zip(t, t[1:] or t):
                vx, vy = b[0] - a[0], b[1] - a[1]
                k = max(0, min(1, ((p.x() - a[0]) * vx + (p.y() - a[1]) * vy) / ((vx * vx + vy * vy) or 1)))
                if math.hypot(p.x() - a[0] - vx * k, p.y() - a[1] - vy * k) <= d:
                    return True
        return False

    def tem_conflito(self, pag, o) -> str:
        """Motivo pelo qual o selo não caberia, ou "" se a área está garantida."""
        ch = (pag.uid, pag.rot, o["id"], o["x"], o["y"], o["w"], o["reserva"], o["rot"])
        if self._acao:  # durante o arraste, evita redesenhar a página a cada movimento
            return self._conflitos.get(o["id"], "")
        if ch not in self._conflitos:
            self._conflitos[ch] = self._conflitos[o["id"]] = assinatura.problema(
                self.aba, pag, o, self.aba.estado.da_pagina(pag.uid))
        return self._conflitos[ch]

    def assinaturas_com_problema(self, uids=None) -> list:
        """[(item da página, objeto, motivo)]"""
        saida = []
        for it in self.itens:
            if uids is None or it.pag.uid in uids:
                for o in self.aba.estado.da_pagina(it.pag.uid):
                    if o["t"] == "assinatura":
                        m = assinatura.problema(self.aba, it.pag, o, self.aba.estado.da_pagina(it.pag.uid))
                        if m:
                            saida.append((it, o, m))
        return saida

    def _vigiar_assinaturas(self, uids):
        """Avisa na hora em que uma edição tira o espaço do selo."""
        ruins = self.assinaturas_com_problema(uids)
        novos = [o for _, o, _ in ruins if o["id"] not in self._avisadas]
        self._avisadas = {o["id"] for _, o, _ in ruins}
        if novos:
            self.aviso.emit(tr("O selo do gov.br não cabe mais no espaço de {0}. Desfaça ou libere a área.", novos[0]['nome']))

    # ================================================================ ferramentas
    def favoritar(self, uids, sim) -> bool:
        """Põe páginas nos favoritos ou tira. Falso se nada mudou, como em um PDF assinado que a pessoa preferiu não mexer."""
        e = self.aba.estado
        novo = {**e.favoritos, **{u: "" for u in uids if u not in e.favoritos}} if sim else {k: v for k, v in e.favoritos.items() if k not in uids}
        if novo != e.favoritos:
            self.aba.aplicar(replace(e, favoritos=novo), set())
        return self.aba.estado is not e

    def renomear_favorito(self, uid, nome):
        e = self.aba.estado
        if uid in e.favoritos:
            self.aba.aplicar(replace(e, favoritos={**e.favoritos, uid: nome}), set())

    def definir_ferramenta(self, f, forma=None):
        self.fechar_previa()
        self.terminar_texto()
        self.terminar_campo()
        if self.montando and f not in ("selecionar", "mao", "campo", "ordem"):
            self.definir_montagem(False)
        self._grupo_opcao, self._ordem = "", []
        if forma:
            self.forma = forma
        if f != "selecionar":
            self.limpar_selecao()
        self.ferramenta = f
        self._cursor()
        self.ferramentaMudou.emit(f)

    def _cursor(self, pos=None):
        f = "mao" if self._espaco else self.ferramenta
        c = {"mao": Qt.OpenHandCursor, "texto": Qt.IBeamCursor, "grifo": Qt.IBeamCursor,
             "anon": Qt.IBeamCursor, "sublinhado": Qt.IBeamCursor, "riscado": Qt.IBeamCursor, "selecionar": Qt.ArrowCursor,
             "borracha": Qt.PointingHandCursor, "ordem": Qt.PointingHandCursor}.get(f, Qt.CrossCursor)
        if f in ("selecionar", "mao") and pos is not None:
            alca = self._alca_em(pos) if f == "selecionar" else None
            it, p = self.pagina_em(pos)
            if alca:
                c = self._cursor_alca(alca)
            elif it:
                if self._campo_em(it, p) or self._meu_campo_em(it, p) or self.sinal_em(it, p):
                    c = Qt.PointingHandCursor
                elif f == "selecionar" and self.objeto_em(it, p):
                    c = Qt.SizeAllCursor
                elif self.link_em(it, p):
                    c = Qt.PointingHandCursor
                elif f == "selecionar" and not self.montando and self._letra_em(it, p, 3) is not None:
                    c = Qt.IBeamCursor
        self.viewport().setCursor(c)

    def _cursor_alca(self, alca):
        if alca == "giro":
            return Qt.CrossCursor
        if alca in ("p1", "p2"):
            return Qt.SizeAllCursor
        o = self.selecionados()[0]
        it = self.item_de(self.sel_uid)
        ang = {"e": 0, "w": 0, "se": 45, "nw": 45, "s": 90, "n": 90, "ne": 135, "sw": 135}[alca]
        ang = (ang + o["rot"] + it.pag.rot) % 180
        return [Qt.SizeHorCursor, Qt.SizeFDiagCursor, Qt.SizeVerCursor, Qt.SizeBDiagCursor][round(ang / 45) % 4]

    # ---------------------------------------------------------------- alças
    def alcas(self) -> dict:
        """Nome -> ponto na página, para o único objeto selecionado."""
        s = self.selecionados()
        if len(s) != 1 or "quads" in s[0] or s[0]["t"] in ("nota", "assinatura") or self.editor:
            return {}
        o = s[0]
        if o["t"] == "forma" and o["forma"] in pintura.LINHAS:
            return {"p1": QPointF(o["x"], o["y"]), "p2": QPointF(o["x"] + o["w"], o["y"] + o["h"])}
        r, g = pintura.ret(o), pintura.giro(o)
        c = r.center()
        pts = {"nw": r.topLeft(), "n": QPointF(c.x(), r.top()), "ne": r.topRight(), "e": QPointF(r.right(), c.y()),
               "se": r.bottomRight(), "s": QPointF(c.x(), r.bottom()), "sw": r.bottomLeft(),
               "w": QPointF(r.left(), c.y()), "giro": QPointF(c.x(), r.top() - 24 / self.escala)}
        if o["t"] == "anon":  # a área apagada é sempre reta com a página
            del pts["giro"]
        return {k: g.map(v) for k, v in pts.items()}

    def _alca_em(self, pos):
        it = self.item_de(self.sel_uid) if self.sel else None
        if not it:
            return None
        t = self.viewportTransform()
        for nome, p in reversed(list(self.alcas().items())):
            q = t.map(it.mapToScene(it.transf.map(p)))
            if math.hypot(q.x() - pos.x(), q.y() - pos.y()) <= 8:
                return nome
        return None

    def drawForeground(self, p, rect):
        k = 1 / self.escala
        realce = QColor(tema.ORELHA)
        it = self.item_de(self.sel_uid) if self.sel else None
        if it and not self.editor:
            p.save()
            p.setTransform(it.transf * QTransform.fromTranslate(it.pos().x(), it.pos().y()), True)
            p.setPen(QPen(realce, 1.3 * k))
            p.setBrush(Qt.NoBrush)
            for o in self.selecionados():
                if "quads" in o:
                    p.drawRect(pintura.caixa(o))
                elif not (o["t"] == "forma" and o["forma"] in pintura.LINHAS):
                    p.drawPolygon(pintura.giro(o).map(QPolygonF(pintura.ret(o))))
            al = self.alcas()
            if "giro" in al:
                p.drawLine(al["n"], al["giro"])
            p.setBrush(Qt.white)
            for nome, q in al.items():
                if nome in ("giro", "p1", "p2"):
                    p.drawEllipse(q, 5 * k, 5 * k)
                else:
                    p.drawRect(QRectF(q.x() - 4 * k, q.y() - 4 * k, 8 * k, 8 * k))
            p.restore()
        if self.sel_ext:
            it, a = self.sel_ext
            p.setPen(QPen(realce, 1.3 * k, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(it.mapRectToScene(it.transf.mapRect(a["ret"])))
        if self.montando and self.ferramenta == "ordem":
            self._pintar_ordem(p, k)
        a = self._acao
        if a and a["tipo"] == "laco" and "b" in a:
            c = QColor(realce)
            p.setPen(QPen(c, k))
            c.setAlpha(35)
            p.setBrush(c)
            p.drawRect(QRectF(a["a"], a["b"]).normalized())

    def _pintar_ordem(self, p, k):
        f = p.font()
        f.setPixelSize(100)
        f.setBold(True)
        for it in self.visiveis():
            feitos = [x for u, x in self._ordem if u == it.pag.uid]
            for n, o in enumerate(campos.na_ordem(self.aba.estado, it.pag), 1):
                r = it.mapRectToScene(it.transf.mapRect(campos_pdf.retangulo(o)))
                m = 20 * k
                alvo = QRectF(r.left() - m * .35, r.top() - m * .35, m if n < 100 else m * 1.4, m)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(tema.ORELHA if o["id"] in feitos or not feitos else tema.NEUTRO))
                p.drawRoundedRect(alvo, m / 2, m / 2)
                p.save()
                p.translate(alvo.topLeft())
                p.scale(m / 190, m / 190)
                p.setFont(f)
                p.setPen(Qt.white)
                p.drawText(QRectF(0, 0, alvo.width() * 190 / m, 190), Qt.AlignCenter, str(n))
                p.restore()

    def pintar_traco(self, p, it):
        a = self._acao
        if a and a.get("obj") and a.get("it") is it:
            pintura.pintar(p, a["obj"], self.aba.imagens, "montar" if self.montando else True, self.pagina_escura)

    # ================================================================ mouse
    def mousePressEvent(self, e):
        self.fechar_previa()
        self.setFocus()
        pos = e.position()
        if self.editor and self.editor.contains(self.editor.mapFromScene(self.mapToScene(pos.toPoint()))):
            super().mousePressEvent(e)
            return
        editando = bool(self.editor)
        self.terminar_texto()
        self.terminar_campo()
        f = self.ferramenta
        if e.button() == Qt.BackButton:
            self.voltar()
            return
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and (self._espaco or f == "mao")):
            it, p = self.pagina_em(pos)
            c = self._campo_em(it, p) if it and f == "mao" and not self._espaco else None
            if c:
                self._usar_campo(it, c)
                return
            o = self._meu_campo_em(it, p) if it and f == "mao" and not self._espaco else None
            if o:
                self._usar_meu_campo(it, o, p)
                return
            clique = it and e.button() == Qt.LeftButton and not self._espaco
            o = self.sinal_em(it, p) if clique else None
            if o:
                self.pediuNota.emit(it.pag.uid, o)
                return
            self._acao = {"tipo": "pan", "a": pos, "ini": pos, "link": (it, self.link_em(it, p)) if clique else None}
            self.viewport().setCursor(Qt.ClosedHandCursor)
            return
        if e.button() != Qt.LeftButton:
            return
        it, p = self.pagina_em(pos)
        if f == "selecionar":
            self._apertou_selecao(it, p, pos, e.modifiers())
            return
        if not it:
            return
        if f in DE_TEXTO or f == "anon":
            k = self._letra_em(it, p)
            if k is None and f == "anon":
                self.aviso.emit(tr("Esta página não tem texto para seguir. Use a tarja livre e cubra a área com o mouse."))
                return
            if k is None:
                self.aviso.emit(tr("Esta página não tem texto para marcar. Reconheça o texto dela ou use o marca-texto livre."))
                return
            self._tsel = ((it.i, k), (it.i, k))
            self._acao = {"tipo": "texto", "marcar": f}
        elif f in ("tinta", "marca"):
            self._acao = {"tipo": "traco", "it": it, "pts": [p.toTuple()], "obj": None}
            self._mover_traco(p, False)
        elif f == "borracha":
            self._acao = {"tipo": "borracha", "uids": set()}
            self._apagar_em(pos)
        elif f == "nota":
            r = QRectF(it.transf.map(p) - QPointF(10, 10), QRectF(0, 0, 20, 20).size())
            o = self.novo_objeto("nota", texto="", **self.caixa_vista(it.pag, r))
            self.definir_ferramenta("selecionar")
            self.pediuNota.emit(it.pag.uid, o)
        elif f == "texto":
            if editando:
                return
            alvo = self.objeto_em(it, p)
            if alvo and alvo["t"] == "texto":
                self.editar_texto(it, alvo)
                return
            self._acao = {"tipo": "criar", "it": it, "a": p, "obj": None}
        elif f in ("forma", "campo", "tarja"):
            self._acao = {"tipo": "criar", "it": it, "a": p, "obj": None}
        elif f == "ordem":
            self._numerar(it, p)

    def _apertou_selecao(self, it, p, pos, mods):
        alca = self._alca_em(pos)
        if alca:
            o = self.selecionados()[0]
            self._acao = {"tipo": "girar" if alca == "giro" else "dim", "alca": alca, "orig": o,
                          "pag": self.item_de(self.sel_uid)}
            return
        if not it:
            self.limpar_selecao()
            self._acao = {"tipo": "laco", "a": self.mapToScene(pos.toPoint())}
            return
        c = self._meu_campo_em(it, p)
        if c:
            self.limpar_selecao()
            self._usar_meu_campo(it, c, p)
            return
        o = self.sinal_em(it, p) if not mods else None
        if o:
            self.selecionar(it.pag.uid, [o["id"]])
            self.pediuNota.emit(it.pag.uid, o)
            return
        o = self.objeto_em(it, p)
        if o:
            if mods & (Qt.ShiftModifier | Qt.ControlModifier) and it.pag.uid == self.sel_uid:
                ids = set(self.sel)
                alvo = {x["id"] for x in self.aba.estado.da_pagina(self.sel_uid)
                        if x["id"] == o["id"] or (o.get("grupo") and x.get("grupo") == o["grupo"])}
                self.selecionar(it.pag.uid, ids - alvo if o["id"] in ids else ids | alvo)
            elif o["id"] not in self.sel:
                self.selecionar(it.pag.uid, [o["id"]])
            self._acao = {"tipo": "mover", "pag": it, "a": p, "origs": self.selecionados(), "pos": pos}
            return
        if self.montando:
            self.limpar_selecao()
            self._acao = {"tipo": "laco", "a": self.mapToScene(pos.toPoint())}
            return
        c = self._campo_em(it, p)
        if c:
            self.limpar_selecao()
            self._usar_campo(it, c)
            return
        self.limpar_selecao()
        for a in reversed(self.aba.acervo.anotacoes(it.pag)):
            if a["ret"].contains(p):
                self.sel_ext = (it, a)
                self.selecaoMudou.emit()
                break
        k = self._letra_em(it, p, 6)
        if k is not None:
            self._tsel = ((it.i, k), (it.i, k))
            self._acao = {"tipo": "texto"}
        else:
            self._acao = {"tipo": "laco", "a": self.mapToScene(pos.toPoint())}
        if not mods:
            self._acao.update(ini=pos, link=(it, self.link_em(it, p)))  # abre ao soltar, se não arrastar

    def mouseMoveEvent(self, e):
        pos, a = e.position(), self._acao
        if not a:
            if e.buttons() == Qt.NoButton:
                self._cursor(pos)
                self._espiar(pos)
            super().mouseMoveEvent(e)
            return
        t, reto = a["tipo"], bool(e.modifiers() & Qt.ShiftModifier)
        if a.get("link") and (pos - a["ini"]).manhattanLength() >= 4:
            a["link"] = None
        if t == "pan":
            d = pos - a["a"]
            a["a"] = pos
            h, v = self.horizontalScrollBar(), self.verticalScrollBar()
            h.setValue(h.value() - round(d.x()))
            v.setValue(v.value() - round(d.y()))
            return
        if t == "texto":
            it, p = self.pagina_em(pos, True)
            k = self._letra_em(it, p)
            if k is not None:
                self._tsel = (self._tsel[0], (it.i, k))
            self._rolar_na_borda(pos)
        elif t == "traco":
            self._mover_traco(self.ponto_em(a["it"], pos), reto)
        elif t == "borracha":
            self._apagar_em(pos)
        elif t == "criar":
            self._mover_criacao(self.ponto_em(a["it"], pos), reto)
        elif t == "laco":
            a["b"] = self.viewportTransform().inverted()[0].map(pos)
        elif t == "mover":
            if not a.get("moveu") and (pos - a["pos"]).manhattanLength() < 4:
                return
            a["moveu"] = True
            d = self.ponto_em(a["pag"], pos) - a["a"]
            if reto:
                d = QPointF(d.x(), 0) if abs(d.x()) > abs(d.y()) else QPointF(0, d.y())
            self._previa = {o["id"]: {**o, "x": o["x"] + d.x(), "y": o["y"] + d.y()}
                            for o in a["origs"] if "quads" not in o}
        elif t == "dim":
            o = self._dimensionar(a["orig"], a["alca"], self.ponto_em(a["pag"], pos), reto)
            self._previa = {o["id"]: o}
        elif t == "girar":
            o = a["orig"]
            c = pintura.ret(o).center()
            p = self.ponto_em(a["pag"], pos)
            ang = math.degrees(math.atan2(p.y() - c.y(), p.x() - c.x())) + 90
            passo = 15 if reto else 90
            perto = round(ang / passo) * passo
            if o["t"] == "campo":  # o PDF só aceita campos em pé, deitados ou de cabeça para baixo
                ang = round(ang / 90) * 90
            else:
                ang = perto if reto or abs(ang - perto) < 3 else ang
            self._previa = {o["id"]: {**o, "rot": round(ang % 360, 2)}}
        self.viewport().update()

    def _rolar_na_borda(self, pos):
        v = self.verticalScrollBar()
        if pos.y() < 20:
            v.setValue(v.value() - 24)
        elif pos.y() > self.viewport().height() - 20:
            v.setValue(v.value() + 24)

    def _mover_traco(self, p, reto):
        a = self._acao
        if reto:
            a["pts"] = [a["pts"][0], p.toTuple()]
        else:
            u = a["pts"][-1]
            if len(a["pts"]) == 1 or math.hypot(p.x() - u[0], p.y() - u[1]) > 1.2 / self.escala:
                a["pts"].append(p.toTuple())
        a["obj"] = self.novo_objeto(self.ferramenta, **pintura.tracos_rel([a["pts"]]))

    def _mover_criacao(self, p, reto):
        a = self._acao
        it, ini = a["it"], a["a"]
        if self.ferramenta == "forma" and self.forma in pintura.LINHAS:
            dx, dy = p.x() - ini.x(), p.y() - ini.y()
            if reto:
                ang = round(math.atan2(dy, dx) / (math.pi / 4)) * math.pi / 4
                c = math.hypot(dx, dy)
                dx, dy = c * math.cos(ang), c * math.sin(ang)
            a["obj"] = self.novo_objeto("forma", forma=self.forma, x=ini.x(), y=ini.y(), w=dx, h=dy)
            return
        r = QRectF(it.transf.map(ini), it.transf.map(p))
        if reto:
            m = max(abs(r.width()), abs(r.height()))
            r.setWidth(math.copysign(m, r.width()))
            r.setHeight(math.copysign(m, r.height()))
        cx = self.caixa_vista(it.pag, r.normalized())
        if self.ferramenta == "campo":
            a["obj"] = campos.novo(self.tipo_campo, "", cx)
        elif self.ferramenta == "tarja":
            a["obj"] = self.novo_objeto("anon", **cx)
        elif self.ferramenta == "texto":
            a["obj"] = {**self.novo_objeto("texto", texto="", **cx), "traco": tema.ORELHA, "esp": .8}
        else:
            a["obj"] = self.novo_objeto("forma", forma=self.forma, **cx)

    def _dimensionar(self, o, alca, p, reto):
        if alca == "p1":
            return {**o, "x": p.x(), "y": p.y(), "w": o["x"] + o["w"] - p.x(), "h": o["y"] + o["h"] - p.y()}
        if alca == "p2":
            return {**o, "w": p.x() - o["x"], "h": p.y() - o["y"]}
        r, g = pintura.ret(o), pintura.giro(o)
        q = g.inverted()[0].map(p)
        n = QRectF(r)
        minimo = 6.0
        if "e" in alca:
            n.setRight(max(q.x(), r.left() + minimo))
        if "w" in alca:
            n.setLeft(min(q.x(), r.right() - minimo))
        if "s" in alca:
            n.setBottom(max(q.y(), r.top() + minimo))
        if "n" in alca:
            n.setTop(min(q.y(), r.bottom() - minimo))
        canto = len(alca) == 2
        fixo = o["t"] == "imagem" or o.get("tipo") in campos.MARCAVEIS
        if canto and fixo != reto and o["t"] != "texto":
            k = max(n.width() / r.width(), n.height() / r.height())
            w, h = r.width() * k, r.height() * k
            n = QRectF(r.right() - w if "w" in alca else r.left(), r.bottom() - h if "n" in alca else r.top(), w, h)
        d = {**o}
        if o["t"] == "texto":
            alt = max(n.height() if "s" in alca or "n" in alca else r.height(),
                      pintura.altura_texto({**o, "w": n.width()}))
            if "n" in alca:
                n.setTop(n.bottom() - alt)
            else:
                n.setHeight(alt)
        # recoloca o centro para o lado oposto não sair do lugar
        c = g.map(n.center())
        d.update(x=c.x() - n.width() / 2, y=c.y() - n.height() / 2, w=n.width(), h=n.height())
        return d

    def _apagar_em(self, pos):
        it, p = self.pagina_em(pos)
        if not it:
            return
        for o in self.aba.estado.da_pagina(it.pag.uid):
            if o["t"] in ("tinta", "marca", "grifo", "sublinhado", "riscado") and self._toca(o, p, 5 / self.escala):
                self._previa[o["id"]] = None
                self._acao["uids"].add(it.pag.uid)

    def mouseReleaseEvent(self, e):
        a = self._acao
        if not a:
            super().mouseReleaseEvent(e)
            return
        self._acao = None
        previa, self._previa = self._previa, {}
        t = a["tipo"]
        if t == "pan":
            pass
        elif t == "texto":
            if self._tsel and self._tsel[0] == self._tsel[1]:
                self._tsel = None
            elif a.get("marcar"):
                self.marcar_texto(a["marcar"])
            self.selecaoMudou.emit()
        elif t == "traco":
            self.aba.somar_objs(a["it"].pag.uid, [a["obj"]])
        elif t == "borracha" and a["uids"]:
            est = self.aba.estado
            for u in a["uids"]:
                est = est.trocar(u, previa)
            self.aba.aplicar(est, a["uids"])
        elif t == "criar":
            self._terminar_criacao(a)
        elif t == "laco" and "b" in a:
            self._terminar_laco(QRectF(a["a"], a["b"]).normalized())
        elif t == "mover" and a.get("moveu") and previa:
            self._terminar_movimento(a["pag"], previa, e.position())
        elif t in ("dim", "girar") and previa:
            self.aba.mudar_objs(self.sel_uid, previa)
        if a.get("link") and a["link"][1] and (e.position() - a["ini"]).manhattanLength() < 4:
            self._tsel = None
            self.selecaoMudou.emit()
            self.abrir_link(*a["link"])
        self._cursor(e.position())
        self.viewport().update()

    def _terminar_criacao(self, a):
        it, o = a["it"], a["obj"]
        pequeno = o is None or math.hypot(o["w"], o["h"]) < 6
        ini = it.transf.map(a["a"])
        if self.ferramenta == "campo":
            self._criar_campo(it, ini, None if pequeno else it.transf.mapRect(campos_pdf.retangulo(o)))
            return
        if self.ferramenta == "tarja":  # continua na ferramenta, para cobrir várias áreas
            if not pequeno and min(o["w"], o["h"]) >= 2:
                self.aba.somar_objs(it.pag.uid, [o])
            return
        if self.ferramenta == "texto":
            if pequeno:
                larg = max(60, min(220, it.pag.tam[0] - ini.x() - 10))
                o = self.novo_objeto("texto", texto="")
                r = QRectF(ini.x(), ini.y() - o["tam"] * .8, larg, o["tam"] * 1.4 + 6)
            else:
                r = it.transf.mapRect(pintura.giro(o).mapRect(pintura.ret(o)))
                o = self.novo_objeto("texto", texto="")
            o.update(self.caixa_vista(it.pag, r))
            self.definir_ferramenta("selecionar")
            self.editar_texto(it, o, novo=True)
            return
        if pequeno:
            if self.forma in pintura.LINHAS:
                o = self.novo_objeto("forma", forma=self.forma, x=a["a"].x(), y=a["a"].y(), w=100, h=0)
            else:
                w, h = (13, 13) if self.forma in ("visto", "xis") else (110, 75)
                r = QRectF(ini.x() - w / 2, ini.y() - h / 2, w, h)
                o = self.novo_objeto("forma", forma=self.forma, **self.caixa_vista(it.pag, r))
        self.aba.somar_objs(it.pag.uid, [o])
        if self.forma not in ("visto", "xis"):  # marcar vários quadrinhos em sequência
            self.definir_ferramenta("selecionar")
            self.selecionar(it.pag.uid, [o["id"]])

    def _terminar_laco(self, r):
        for it in self.visiveis():
            local = it.transf.inverted()[0].mapRect(r.translated(-it.pos()))
            ids = [o["id"] for o in self.editaveis(it.pag.uid) if local.contains(pintura.caixa(o))]
            if ids:
                self.selecionar(it.pag.uid, ids)
                return

    def _terminar_movimento(self, it, previa, pos):
        destino, _ = self.pagina_em(pos)
        if destino is None or destino is it:
            self._soltar(self.aba.estado.trocar(it.pag.uid, previa), it, set(previa), {it.pag.uid})
            return
        # soltou em outra página: leva junto
        t = (it.transf * QTransform.fromTranslate(*(it.pos() - destino.pos()).toTuple())
             * destino.transf.inverted()[0])
        novos = []
        for o in previa.values():
            if o["t"] == "forma" and o["forma"] in pintura.LINHAS:
                a, b = t.map(QPointF(o["x"], o["y"])), t.map(QPointF(o["x"] + o["w"], o["y"] + o["h"]))
                novos.append({**o, "x": a.x(), "y": a.y(), "w": b.x() - a.x(), "h": b.y() - a.y()})
            else:
                c = t.map(pintura.ret(o).center())
                novos.append({**o, "x": c.x() - o["w"] / 2, "y": c.y() - o["h"] / 2,
                              "rot": (o["rot"] + it.pag.rot - destino.pag.rot) % 360})
        e = self.aba.estado.trocar(it.pag.uid, {k: None for k in previa})
        e = e.com_objs(destino.pag.uid, e.da_pagina(destino.pag.uid) + tuple(novos))
        antes, self.sel = self.sel, []
        if self._soltar(e, destino, set(previa), {it.pag.uid, destino.pag.uid}):
            self.selecionar(destino.pag.uid, [o["id"] for o in novos])
        else:
            self.sel = antes

    def _soltar(self, e, it, ids, uids) -> bool:
        """Assinatura solta sobre conteúdo vai para o espaço livre mais próximo; sem espaço, volta."""
        n = assinatura.acomodar(self.aba, e, it.pag, ids)
        if n is None:
            self.aviso.emit(tr("A página {0} não tem espaço livre para o selo do gov.br. A assinatura voltou ao lugar.", it.i + 1))
            self.viewport().update()
            return False
        self.aba.aplicar(n, uids)
        if n is not e:
            self.aviso.emit(tr("Havia conteúdo na área do selo. A assinatura foi para o espaço livre mais próximo."))
        return True

    def mouseDoubleClickEvent(self, e):
        if self.editor:
            super().mouseDoubleClickEvent(e)
            return
        self._acao = None
        it, p = self.pagina_em(e.position())
        if not it or e.button() != Qt.LeftButton or self.ferramenta != "selecionar":
            return
        o = self.objeto_em(it, p)
        if o:
            if o["t"] == "texto":
                self.editar_texto(it, o)
            elif o["t"] == "nota" or "quads" in o:
                self.pediuNota.emit(it.pag.uid, o)
            elif o["t"] in ("imagem", "assinatura", "campo"):
                self.pediuEditar.emit(it.pag.uid, o)
            return
        if self.montando or self._meu_campo_em(it, p) or self._campo_em(it, p):
            return
        k = self._letra_em(it, p, 4)
        if k is not None:
            letras = self.aba.acervo.letras(it.pag)
            k = min(k, len(letras) - 1)
            if not letras[k].c.isalnum() and k:
                k -= 1

            def palavra(j):
                return (letras[j].c.isalnum() or letras[j].c in "-_") and letras[j].linha == letras[k].linha
            a = b = k
            while a > 0 and palavra(a - 1):
                a -= 1
            while b < len(letras) and palavra(b):
                b += 1
            if b > a:
                self._tsel = ((it.i, a), (it.i, b))
                self.selecaoMudou.emit()
                self.viewport().update()

    def viewportEvent(self, e):
        if e.type() == QEvent.ToolTip:
            it, p = self.pagina_em(e.pos())
            texto = self._dica_objeto(it, p) if it else ""
            k = self.link_em(it, p) if it and not texto else None
            if k and not (self._espia and self._espia["k"] is k and "chave" in self._espia):  # a prévia já diz a página
                texto = self._dica_link(it, k)
            QToolTip.showText(e.globalPos(), sem_formato(texto), self) if texto else QToolTip.hideText()
            return True
        if e.type() in (QEvent.Leave, QEvent.Hide, QEvent.WindowDeactivate, QEvent.WindowBlocked):
            self.fechar_previa()
        return super().viewportEvent(e)

    def _dica_objeto(self, it, p) -> str:
        """O que dizem o comentário ou o campo sob o ponto. Vem antes do link."""
        o = self.sinal_em(it, p) or self.objeto_em(it, p)
        texto = (o.get("nota") or (o["texto"] if o["t"] == "nota" else "")) if o else ""
        texto = texto or next((a["nota"] for a in self.aba.acervo.anotacoes(it.pag) if a["ret"].contains(p)), "")
        if not texto:
            c, o = self._campo_em(it, p), self._meu_campo_em(it, p)
            texto = c["rotulo"] if c else (campos.erro(o) or o["ajuda"]) if o else ""
        return texto

    # ================================================================ teclado
    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.dispensar_previa():
            return
        self.fechar_previa()
        if self.editor:
            super().keyPressEvent(e)
            return
        k = e.key()
        if k == Qt.Key_Space and not e.isAutoRepeat():
            self._espaco = True
            self._cursor()
        elif k == Qt.Key_Escape:
            if not (self._acao or self.sel or self.sel_ext or self._tsel or self.montando) and self.ferramenta == "selecionar":
                self.escapou.emit()
            self._acao, self._previa = None, {}
            if self.ferramenta != "selecionar":
                self.definir_ferramenta("selecionar")
            self.limpar_selecao()
        elif k in (Qt.Key_Delete, Qt.Key_Backspace) and (self.sel or self.sel_ext):
            self.apagar_selecao()
        elif k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and self.sel:
            it = self.item_de(self.sel_uid)
            passo = 10 if e.modifiers() & Qt.ShiftModifier else 1
            dx = {Qt.Key_Left: -passo, Qt.Key_Right: passo}.get(k, 0)
            dy = {Qt.Key_Up: -passo, Qt.Key_Down: passo}.get(k, 0)
            inv = it.transf.inverted()[0]
            d = inv.map(QPointF(dx, dy)) - inv.map(QPointF(0, 0))
            self.aba.mudar_objs(self.sel_uid, {o["id"]: {**o, "x": o["x"] + d.x(), "y": o["y"] + d.y()}
                                               for o in self.selecionados() if "quads" not in o})
        elif k in (Qt.Key_PageDown, Qt.Key_PageUp) and self.modo == "unica":
            self.ir_para(self.atual + (1 if k == Qt.Key_PageDown else -1))
            self.paginaMudou.emit(self.atual)
        elif Qt.Key_1 <= k <= Qt.Key_9 and not self.montando and not e.modifiers() & ~Qt.KeypadModifier:
            self.teclouCor.emit(int(k) - int(Qt.Key_1))
        elif k in TECLAS and not e.modifiers() and (not self.montando or TECLAS[k] == "selecionar"):
            if self._tsel and TECLAS[k] in ("grifo", "sublinhado", "riscado"):
                self.marcar_texto(TECLAS[k])
                self.selecaoMudou.emit()
            else:
                self.definir_ferramenta(TECLAS[k])
        elif k == Qt.Key_Home:
            self.ir_para(0)
        elif k == Qt.Key_End:
            self.ir_para(len(self.itens) - 1)
        elif e.matches(QKeySequence.SelectAll):
            it = self.itens[self.atual]
            objs = self.editaveis(it.pag.uid)
            n = 0 if self.montando else len(self.aba.acervo.letras(it.pag))
            if objs and (self.sel or self.montando):
                self.selecionar(it.pag.uid, [o["id"] for o in objs])
            elif n:
                self._tsel = ((it.i, 0), (it.i, n))
                self.viewport().update()
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._espaco = False
            self._cursor()
        super().keyReleaseEvent(e)

    # ================================================================ digitação de texto
    def editar_texto(self, it, o, novo=False):
        self.terminar_texto()
        self.sel_uid, self.sel, self._tsel = it.pag.uid, [] if novo else [o["id"]], None
        ed = self.editor = EditorTexto(self, it, o, novo)
        ed._cresceu()
        ed.setFocus()
        c = ed.textCursor()
        c.movePosition(QTextCursor.End)
        ed.setTextCursor(c)
        self.viewport().update()

    def terminar_texto(self):
        ed, self.editor = self.editor, None
        if not ed:
            return
        o, uid = ed.obj, ed.item.pag.uid
        o["texto"] = ed.toPlainText()
        ed.pronto = False
        if ed.scene():
            self.scene().removeItem(ed)
        vazio = not o["texto"].strip()
        if ed.novo:
            if not vazio:
                self.aba.somar_objs(uid, [o])
                self.selecionar(uid, [o["id"]])
        elif vazio:
            self.aba.mudar_objs(uid, {o["id"]: None})
        else:
            atual = next((x for x in self.aba.estado.da_pagina(uid) if x["id"] == o["id"]), None)
            if atual and atual["texto"] != o["texto"]:
                self.aba.mudar_objs(uid, {o["id"]: o})
        self.viewport().update()
