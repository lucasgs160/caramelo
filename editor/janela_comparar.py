"""Compara os dois PDFs que estão lado a lado: marca as diferenças nas páginas, lista cada uma e leva a ela.

O da esquerda (ou de cima) é o de antes. As contas são feitas em `comparar.py`, fora da interface, e nada é gravado nos PDFs.
"""
from __future__ import annotations

import math
import queue
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QLineF, QObject, QPointF, QRectF, QSize, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from . import medidas, tema
from .idioma import tr, trn
from .janela_lados import LARGURA
from .pecas import Dialogo, Dica, em_linhas, sem_formato

LARGURA_LISTA = 262
POUCO_EM_COMUM = .3
TITULO = Qt.UserRole + 1  # a página, na primeira diferença dela


@dataclass
class Item:
    """Uma diferença, como aparece na lista. `pag_*`: índice da página em cada PDF; `ret_*`: lugar nela."""
    tipo: str  # "texto", "area" ou "pagina"
    pag_a: int | None
    pag_b: int | None
    ret_a: QRectF | None = None
    ret_b: QRectF | None = None
    texto_a: str = ""
    texto_b: str = ""
    paginas: int = 0  # em quantas se repete, no cabeçalho ou no rodapé
    n: int = 0  # qual das áreas da página
    de: int = 0
    mapa: tuple | None = None  # (x, y, largura, altura, proporção da folha): a área em uma miniatura da página

    def titulo(self) -> str:
        a, b = self.pag_a, self.pag_b
        if a is None or b is None or a == b:
            t = tr("Página {0}", (a if b is None else b) + 1)
        elif not self.texto_b and self.texto_a:
            t = tr("Página {0}", a + 1)  # só está no de antes
        else:
            t = tr("Página {0} (antes, {1})", b + 1, a + 1)
        if self.paginas > 1:
            t += trn(self.paginas - 1, " e em mais {0} página", " e em mais {0} páginas")
        return t

    def linhas(self) -> list[tuple]:
        """[(cor, rótulo, texto)]"""
        if self.tipo == "texto":
            return [x for x in (("alerta", tr("Saiu"), self.texto_a), ("novo", tr("Entrou"), self.texto_b)) if x[2]]
        if self.tipo == "pagina":
            return [("alerta", "", tr("Página que saiu"))] if self.pag_b is None else [("novo", "", tr("Página que entrou"))]
        return [("texto", "", tr("Área {0} de {1}", self.n, self.de) if self.de > 1 else tr("Uma área"))]


class _Parou(Exception):
    pass


class Comparador(QThread):
    """Faz a comparação em segundo plano. Só a pintura das edições da pessoa volta à interface, que é dona delas."""
    andou = Signal(int, int, int)  # rodada, feitas, total
    leu = Signal(int, object, int)  # rodada, comparar.Palavras, páginas escaneadas sem texto
    viu = Signal(int, int, object)  # rodada, índice do par, áreas
    pintar = Signal(int, object)  # rodada, (página em a, página em b, imagem de a, imagem de b)
    acabou = Signal(int, int)  # rodada, páginas que não puderam ser lidas

    def __init__(self, rodada, abas, lidas, palavras=None, visual=False, feitas=()):
        super().__init__()
        self.rodada, self.abas, self.lidas, self.palavras, self.visual, self.feitas = rodada, abas, lidas, palavras, visual, set(feitas)
        self.estados = [a.estado for a in abas]
        self.volta: queue.Queue = queue.Queue()
        self.falhas = set()  # (lado, página)

    def parar(self):
        self.requestInterruption()
        self.wait()

    def _vivo(self):
        if self.isInterruptionRequested():
            raise _Parou

    def run(self):
        try:
            if self.palavras is None:
                self._ler()
            if self.visual:
                self._ver()
        except _Parou:
            return
        self.acabou.emit(self.rodada, len(self.falhas))

    def _ler(self):
        from . import comparar
        total, feitas, lados, sem_texto = sum(len(e.pags) for e in self.estados), 0, [], 0
        for lado, (a, e) in enumerate(zip(self.abas, self.estados)):
            paginas = []
            for n, pag in enumerate(e.pags):
                self._vivo()
                ac = a.acervo
                ch = (lado, pag, ac.versao_texto, (pag.src, pag.idx) in ac.lidas, str(e.medidas.get(medidas.chave(pag))))
                try:
                    ps = self.lidas.get(ch)
                    if ps is None:
                        ps = self.lidas[ch] = comparar.palavras_da_pagina(ac._letras_soltas(pag), pag, n)
                    elif ps and ps[0].pag != n:
                        ps = [p.em(n) for p in ps]
                    paginas.append(ps + comparar.palavras_soltas(a, e, pag, n))
                    sem_texto += ac.falta_ler(pag)
                except Exception:  # a página que não abre fica de fora, e a pessoa é avisada
                    self.falhas.add((lado, n))
                    paginas.append([])
                feitas += 1
                if feitas % 8 == 0:
                    self.andou.emit(self.rodada, feitas, total)
                self.msleep(1)  # a tela também usa o motor de PDF
            lados.append(paginas)
        self.palavras = comparar.comparar_palavras(*lados, self._parecidas, self._vivo)
        self.leu.emit(self.rodada, self.palavras, sem_texto)

    def _parecidas(self, ia, ib):
        from . import comparar
        resumos = []
        for a, e, quais in zip(self.abas, self.estados, (ia, ib)):
            r = {}
            for n in quais:
                self._vivo()
                pag = e.pags[n]
                try:
                    r[n] = comparar.resumo_da_pagina(a.acervo.desenhar(pag, 128 / max(1, pag.tam[1])))
                except Exception:
                    continue
            resumos.append(r)
        return comparar.parecidas(*resumos)

    def _ver(self):
        from . import comparar
        pares = self.palavras.pares
        for k, (i, j) in enumerate(pares):
            self._vivo()
            if k in self.feitas:
                continue
            areas = []
            if i is not None and j is not None:
                lado, escala = 0, comparar.escala_para(*(e.pags[n].tam for e, n in zip(self.estados, (i, j))))
                try:
                    ims = []
                    for lado, (a, e, n) in enumerate(zip(self.abas, self.estados, (i, j))):
                        ims.append(a.acervo.desenhar(e.pags[n], escala))
                    if any(e.fixos or e.da_pagina(e.pags[n].uid) for e, n in zip(self.estados, (i, j))):
                        self.pintar.emit(self.rodada, (i, j, *ims))
                        ims = self._esperar()
                    areas = comparar.areas_diferentes(*ims, escala)
                except _Parou:
                    raise
                except Exception:
                    self.falhas.add((lado, (i, j)[lado]))
            self.viu.emit(self.rodada, k, areas)
            self.andou.emit(self.rodada, k + 1, len(pares))
            self.msleep(1)

    def _esperar(self):
        while True:
            self._vivo()
            try:
                return self.volta.get(timeout=.05)
            except queue.Empty:
                continue


class Comparacao(QObject):
    """O que mudou entre os dois PDFs de um par, e em qual diferença a pessoa está."""
    mudou = Signal()  # a lista ou o andamento

    def __init__(self, par, pai):
        super().__init__(pai)
        self.par, self.modo = par, "palavras"
        self._antes = par.juntos
        par.juntos = 0.0  # durante a comparação, quem dá a correspondência é o mapa
        self.abas, self.comparador, self.rodada, self._lidas = [], None, 0, {}
        self._relogio = QTimer(self, singleShot=True, interval=700)
        self._relogio.timeout.connect(self.comecar)
        self._junta = QTimer(self, singleShot=True, interval=300)  # refazer a lista a cada página pesaria em um PDF longo
        self._junta.timeout.connect(self._refazer)
        self._lendo = False  # as palavras estão sendo comparadas de novo
        self._limpar()

    # ------------------------------------------------------------ contas
    def _limpar(self):
        self.palavras, self.pags, self.areas = None, ((), ()), {}
        self.sem_texto = self.falhas = 0
        self.itens, self.atual, self.versao, self.andamento = [], -1, getattr(self, "versao", 0) + 1, None

    @property
    def trabalhando(self) -> bool:
        return self.andamento is not None

    @property
    def pronta(self) -> bool:
        return self.palavras is not None and (self.modo == "palavras" or len(self.areas) == len(self.palavras.pares))

    def religar(self):
        """Um dos PDFs foi aberto agora, ou trocado pela cópia salva."""
        if all(g.vista for g in self.par.guias):
            self._soltar()
            self.comecar()

    def _soltar(self):
        for a in self.abas:
            try:
                a.mudou.disconnect(self._mexeu)
            except RuntimeError:  # já foi fechada
                pass
        self.abas = []

    def comecar(self):
        """Compara de novo. O que já estava na tela fica até o resultado chegar."""
        self._parar()
        if not all(g.vista for g in self.par.guias):
            return
        if not self.abas:
            self.abas = [g.aba for g in self.par.guias]
            for a in self.abas:
                a.mudou.connect(self._mexeu)
        self._novas, self._novas_pags, self._lendo = {}, tuple(a.estado.pags for a in self.abas), True
        self._rodar(None)

    def _rodar(self, palavras):
        self.rodada += 1
        c = self.comparador = Comparador(self.rodada, self.abas, self._lidas, palavras, self.modo == "visual", self._novas)
        c.andou.connect(self._andou)
        c.leu.connect(self._leu)
        c.viu.connect(self._viu)
        c.pintar.connect(self._pintar_edicoes)
        c.acabou.connect(self._acabou)
        self.andamento = (0, 0)
        self.mudou.emit()
        c.start(QThread.LowPriority)

    def _parar(self):
        self._relogio.stop()
        self._junta.stop()
        c, self.comparador, self.andamento = self.comparador, None, None
        self.rodada += 1  # o que ainda estiver a caminho é ignorado
        if c:
            c.parar()
            c.deleteLater()

    def _mexeu(self, uids):
        if uids is None or uids:
            self.mexeu()

    def mexeu(self):
        """Algo mudou em um dos PDFs: compara de novo quando a pessoa parar."""
        self._relogio.start()

    def _andou(self, n, feitas, total):
        if n == self.rodada:
            self.andamento = (feitas, total)
            self.mudou.emit()

    def _leu(self, n, palavras, sem_texto):
        if n != self.rodada:
            return
        self.palavras, self.pags, self.sem_texto, self.areas = palavras, self._novas_pags, sem_texto, self._novas
        self._lendo = False
        self._refazer()

    def _viu(self, n, k, areas):
        if n != self.rodada:
            return
        self.areas[k] = areas
        i, j = self.palavras.pares[k]
        if self.modo == "visual" and (areas or i is None or j is None) and not self._junta.isActive():
            self._junta.start()

    def _acabou(self, n, falhas):
        if n == self.rodada:
            self._junta.stop()
            self.andamento, self.falhas = None, falhas
            self._refazer()

    def _pintar_edicoes(self, n, pedido):
        if n != self.rodada:
            return
        from .pdfio import sobrepor
        i, j, *ims = pedido
        c, prontas = self.comparador, []
        try:
            for a, e, k, img in zip(self.abas, c.estados, (i, j), ims):
                prontas.append(sobrepor(img, e, e.pags[k], a.imagens, "tela"))
        finally:
            c.volta.put(prontas)  # sem as duas, a página conta como não lida; sem resposta, a conta não acabaria

    # ------------------------------------------------------------ o que se vê
    def mostrar(self, modo):
        if modo == self.modo:
            return
        self.modo, self.atual = modo, -1
        if self.palavras is not None:
            self._refazer()
            if self._lendo:  # as páginas mudaram: os pares de antes não servem
                self.comecar()
            elif modo == "visual" and not self.pronta and not self._relogio.isActive():
                self._parar()
                self._novas, self._novas_pags = self.areas, self.pags
                self._rodar(self.palavras)
        elif self.comparador:
            self.comecar()
        self.mudou.emit()

    def _refazer(self):
        """Monta a lista e as marcas com o que já se sabe."""
        if self.palavras is None:
            return
        antes = self.itens[self.atual] if 0 <= self.atual < len(self.itens) else None
        itens = self._de_palavras() if self.modo == "palavras" else self._de_areas()
        if itens != self.itens:
            self.itens = itens
            self.versao += 1
        self.atual = next((k for k, x in enumerate(itens) if x == antes), -1)
        self._marcar()
        self.mudou.emit()

    def _de_palavras(self):
        saida = []
        for m in self.palavras.mudancas:
            (pa, ra), (pb, rb) = m.lugar_a or (None, None), m.lugar_b or (None, None)
            saida.append(Item("texto", pa, pb, ra, rb, m.texto_a, m.texto_b, m.paginas))
        return saida

    def _de_areas(self):
        from .comparar import na_pagina
        saida = []
        for k, (i, j) in enumerate(self.palavras.pares):
            if k not in self.areas:
                break  # a lista cresce na ordem das páginas
            if i is None or j is None:
                w, h = (self.pags[1][j] if i is None else self.pags[0][i]).tam
                saida.append(Item("pagina", i, j, mapa=(0, 0, 1, 1, h / w)))
                continue
            pa, pb = self.pags[0][i], self.pags[1][j]
            w, h = max(pa.tam[0], pb.tam[0]), max(pa.tam[1], pb.tam[1])
            for n, r in enumerate(self.areas[k], 1):
                saida.append(Item("area", i, j, na_pagina(pa, r), na_pagina(pb, r), n=n, de=len(self.areas[k]),
                                  mapa=(r.left() / w, r.top() / h, r.width() / w, r.height() / h, h / w)))
        return saida

    def _marcar(self):
        marcas = [{}, {}]

        def por(lado, pag, tipo, quads, k):
            marcas[lado].setdefault(self.pags[lado][pag].uid, []).append((tipo, quads, k))
        quad = lambda r: [r.left(), r.top(), r.right(), r.top(), r.left(), r.bottom(), r.right(), r.bottom()]
        for k, x in enumerate(self.itens):
            if x.tipo == "texto":
                m = self.palavras.mudancas[k]
                for lado, palavras, tipo, outro, pag, ret in ((0, m.saiu, "saiu", "entrou", x.pag_a, x.ret_a), (1, m.entrou, "entrou", "saiu", x.pag_b, x.ret_b)):
                    por_pagina = {}
                    for p in palavras:
                        _emendar(por_pagina.setdefault(p.pag, []), p.quads)
                    for pag_, quads in por_pagina.items():
                        por(lado, pag_, tipo, quads, k)
                    if not palavras and pag is not None:
                        por(lado, pag, "lugar_" + outro, [quad(ret)], k)
            else:
                for lado, pag, ret in ((0, x.pag_a, x.ret_a), (1, x.pag_b, x.ret_b)):
                    if pag is not None:
                        g = self.pags[lado][pag]
                        por(lado, pag, "area" if ret else ("saiu_pagina", "entrou_pagina")[lado], [quad(ret or QRectF(0, 0, g.w, g.h))], k)
        for g, suas in zip(self.par.guias, marcas):
            if g.vista:
                g.vista.pintar_diferencas = (lambda p, uid, suas=suas: pintar(p, suas.get(uid, ()), self.atual)) if suas else None
                g.vista.viewport().update()

    def ponto(self, t: float, do_primeiro: bool, inteira: bool) -> float | None:
        """Onde o outro lado mostra o mesmo trecho. `inteira`: com uma página por vez, a página não muda no meio."""
        if self.palavras is None:
            return None
        from .comparar import corresponder
        if inteira:
            i = math.floor(t)
            return math.floor(corresponder(self.palavras.mapa, i + .5, not do_primeiro)) + t - i
        return corresponder(self.palavras.mapa, t, not do_primeiro)

    def perto(self, g) -> int:
        """A primeira diferença a partir do que está na tela, para começar por onde a pessoa está."""
        lado = self.par.guias.index(g)
        if g.vista:
            for k, x in enumerate(self.itens):
                if ((x.pag_a, x.pag_b)[lado] or 0) >= g.vista.atual:
                    return k
        return 0

    def ir(self, k):
        """Leva os dois lados à diferença `k`."""
        self.atual = k
        x = self.itens[k]
        lugares = [(x.pag_a, x.ret_a), (x.pag_b, x.ret_b)]
        for lado, g in enumerate(self.par.guias):
            v, (pag, ret) = g.vista, lugares[lado]
            if not v:
                continue
            it = v.item_de(self.pags[lado][pag].uid) if pag is not None else None
            if it:
                v.levar(it.i, ret or QRectF(0, 0, it.pag.w, 1))
            elif self.palavras and lugares[1 - lado][0] is not None:
                v.rolar_ate(self.ponto(lugares[1 - lado][0] + 0.0, lado == 1, v.modo == "unica"))
            v.viewport().update()

    # ------------------------------------------------------------ sair
    def pausar(self):
        """Um dos PDFs vai fechar: a comparação não pode continuar lendo dele."""
        self._parar()
        self._soltar()
        self._apagar_marcas()
        self._lidas.clear()
        self._limpar()

    def trocou(self):
        """Os lados trocaram, e com eles o que é antes e depois."""
        self.pausar()
        self.comecar()

    def _apagar_marcas(self):
        for g in self.par.guias:
            if g.vista:
                g.vista.pintar_diferencas = None
                g.vista.viewport().update()

    def encerrar(self):
        self.pausar()
        if self._antes is None or self.par.juntos is None or not all(g.vista for g in self.par.guias):
            self.par.juntos = None
        else:
            a, b = (g.vista.posicao() for g in self.par.guias)
            self.par.juntos = b - a  # continuam rolando juntos, de onde estão
        self.deleteLater()


def _emendar(linha, quads):
    """Acrescenta os quads, juntando os de palavras vizinhas: o risco e o sublinhado não se interrompem nos espaços."""
    for q in quads:
        u = linha[-1] if linha else None
        alt = q[5] - q[1]
        if u and max(abs(u[1] - u[3]), abs(u[3] - q[1]), abs(u[7] - q[5]), abs(q[1] - q[3])) < .5 and 0 <= q[0] - u[2] < .5 * alt:
            linha[-1] = [u[0], u[1], q[2], q[3], u[4], u[5], q[6], q[7]]
        else:
            linha.append(list(q))


def pintar(p, marcas, atual):
    """Marca as diferenças sobre a página. Além da cor, o risco e o sublinhado dizem o que saiu e o que entrou."""
    for tipo, quads, k in marcas:
        cor = QColor(*(tema.SAIU if "saiu" in tipo else tema.ENTROU if "entrou" in tipo else tema.MUDOU))
        claro = QColor(cor)
        claro.setAlpha(26 if tipo == "area" else 46)
        contorno = QRectF()
        for q in quads:
            pts = [QPointF(q[n], q[n + 1]) for n in (0, 2, 6, 4)]
            ul, ur, lr, ll = pts
            r = QPolygonF(pts).boundingRect()
            contorno = contorno.united(r)
            if tipo.startswith("lugar"):
                p.setPen(QPen(cor, 1.6))
                p.drawLine(QLineF((ul + ur) / 2, (ll + lr) / 2))
            elif tipo.endswith("pagina"):
                p.setPen(QPen(cor, 4))
                p.setBrush(Qt.NoBrush)
                p.drawRect(r.adjusted(2, 2, -2, -2))
            elif tipo == "area":
                p.setPen(QPen(cor, 1.2))
                p.setBrush(claro)
                p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 2, 2)
            else:
                caminho = QPainterPath()
                caminho.addPolygon(QPolygonF(pts))
                caminho.closeSubpath()
                p.fillPath(caminho, claro)
                p.setPen(QPen(cor, 1))
                p.drawLine(QLineF(ul * .42 + ll * .58, ur * .42 + lr * .58) if tipo == "saiu" else QLineF(ll, lr))
        if k == atual and not tipo.endswith("pagina"):
            p.setPen(QPen(cor, 1.8))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(contorno.adjusted(-2, -2.5, 2, 2.5), 3, 3)


class PintorDiferenca(QStyledItemDelegate):
    """O que saiu e o que entrou, em até duas linhas cada, ou uma miniatura da folha com a área que mudou.

    A página é escrita só na primeira diferença dela."""
    LINHAS = 2
    FOLHA = 24

    def _quantas(self, fm, t, larg) -> int:
        return 1 if fm.horizontalAdvance(t[:200]) < larg else self.LINHAS

    def sizeHint(self, op, idx):
        x, larg, alt = idx.data(Qt.UserRole), LARGURA_LISTA - 40, op.fontMetrics.lineSpacing()
        titulo = alt + 4 if idx.data(TITULO) else 0
        if x.mapa:
            return QSize(100, titulo + round(self._folha(x).height()) + 12)
        return QSize(100, titulo + alt * sum(self._quantas(op.fontMetrics, f"{r}  {t}", larg) for _, r, t in x.linhas()) + 12)

    def _folha(self, x) -> QRectF:
        prop = min(1.6, max(.5, x.mapa[4]))
        return QRectF(0, 0, self.FOLHA, self.FOLHA * prop)

    def _pintar_folha(self, p, x, f):
        cor = QColor(tema.C["alerta" if x.pag_b is None else "novo"] if x.tipo == "pagina" else QColor(*tema.MUDOU))
        p.setPen(QPen(QColor(tema.C["fraco"]), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawRect(f)
        mx, my, mw, mh, _ = x.mapa
        a = QRectF(f.left() + mx * f.width(), f.top() + my * f.height(), max(3, mw * f.width()), max(3, mh * f.height())).intersected(f)
        p.setPen(Qt.NoPen)
        p.setBrush(cor)
        p.drawRect(a)

    def paint(self, p, op, idx):
        x, r, alt = idx.data(Qt.UserRole), QRectF(op.rect), op.fontMetrics.lineSpacing()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(op.font)
        if titulo := idx.data(TITULO):
            p.setPen(QColor(tema.C["fraco"]))
            p.drawText(QRectF(r.left() + 10, r.top() + 4, r.width() - 20, alt), Qt.AlignLeft | Qt.AlignVCenter,
                       op.fontMetrics.elidedText(titulo, Qt.ElideRight, int(r.width() - 20)))
            r.setTop(r.top() + alt + 4)
        if op.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["marcado" if op.state & QStyle.State_Selected else "passa"]))
            p.drawRoundedRect(r.adjusted(3, 1, -3, -1), 5, 5)
        r.adjust(10, 6, -10, -6)
        if x.mapa:
            f = self._folha(x).translated(r.left() + .5, r.top() + .5)
            self._pintar_folha(p, x, f)
            cor, _, texto = x.linhas()[0]
            p.setPen(QColor(tema.C[cor]))
            p.drawText(QRectF(f.right() + 10, r.top(), r.right() - f.right() - 10, r.height()), Qt.AlignLeft | Qt.AlignVCenter, texto)
            p.restore()
            return
        y = r.top()
        for cor, rotulo, texto in x.linhas():
            t = f"{rotulo}  {texto}" if rotulo else texto
            n = self._quantas(op.fontMetrics, t, LARGURA_LISTA - 40)
            p.setPen(QColor(tema.C[cor]))
            em_linhas(p, op.font, t[:400], QRectF(r.left(), y, r.width(), alt * n), alt, n, (0, len(rotulo)))
            y += alt * n
        p.restore()


def _amostra(cor) -> QPixmap:
    pm = QPixmap(24, 24)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(cor))
    p.drawRoundedRect(QRectF(1, 1, 10, 10), 3, 3)
    p.end()
    return pm


class Comparacoes:
    """Parte da janela: a faixa e a lista da comparação."""

    def _faixa_comparar(self):
        f = self.faixa_comparar = QFrame()
        f.setObjectName("faixaOcr")
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 5, 8, 5)
        h.setSpacing(6)
        self.b_palavras, self.b_visual = QPushButton(tr("Palavras")), QPushButton(tr("Visual"))
        self.b_palavras.setToolTip(tr("Marca as palavras que saíram e as que entraram"))
        self.b_visual.setToolTip(tr("Marca o que tem outra aparência: imagens, desenhos, cores e posição"))
        grupo = QButtonGroup(f)
        for b, modo in ((self.b_palavras, "palavras"), (self.b_visual, "visual")):
            b.setCheckable(True)
            b.setFocusPolicy(Qt.TabFocus)
            b.clicked.connect(lambda _=False, m=modo: self._comparacao() and self._comparacao().mostrar(m))
            grupo.addButton(b)
            h.addWidget(b)
        h.addSpacing(8)
        self.t_comparar = Dica()
        h.addWidget(self.t_comparar, 1)
        self.b_dif_ant = self._botao("anterior", tr("Diferença anterior (Shift+F7)"), lambda: self._andar_diferenca(-1))
        self.t_dif = QLabel()
        self.b_dif_prox = self._botao("proximo", tr("Próxima diferença (F7)"), lambda: self._andar_diferenca(1))
        self.b_dif_lista = self._botao("sumario", tr("Mostrar ou ocultar a lista de diferenças"), self._lista_diferencas, True)
        fim = QPushButton(tr("Encerrar"))
        fim.setToolTip(tr("Encerra a comparação. Os PDFs continuam lado a lado."))
        fim.setAccessibleName(tr("Encerrar a comparação"))
        fim.setFocusPolicy(Qt.TabFocus)
        fim.clicked.connect(lambda: self._comparacao() and self._comparar(self.guia.par, False))
        for w in (self.b_dif_ant, self.t_dif, self.b_dif_prox, self.b_dif_lista, fim):
            h.addWidget(w)
        f.hide()
        return f

    def _painel_diferencas(self):
        w = self.painel_dif = QWidget()
        w.setObjectName("propriedades")
        w.setAttribute(Qt.WA_StyledBackground)
        w.setFixedWidth(LARGURA_LISTA)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(8)
        g = QGridLayout()
        g.setContentsMargins(12, 0, 8, 0)
        g.setHorizontalSpacing(7)
        g.setVerticalSpacing(2)
        self.cor_antes, self.cor_depois, self.n_antes, self.n_depois = QLabel(), QLabel(), Dica(corte=Qt.ElideMiddle), Dica(corte=Qt.ElideMiddle)
        for lin, (cor, nome) in enumerate(((self.cor_antes, self.n_antes), (self.cor_depois, self.n_depois))):
            g.addWidget(cor, lin, 0)
            g.addWidget(nome, lin, 1)
        g.setColumnStretch(1, 1)
        self.b_inverter = self._botao("trocar_lados", tr("Trocar o antes e o depois"), lambda: self._comparacao() and self._trocar_lados(self.guia.par))
        g.addWidget(self.b_inverter, 0, 2, 2, 1, Qt.AlignVCenter)
        v.addLayout(g)
        self.nota_dif = QLabel()
        self.nota_dif.setObjectName("dica")
        self.nota_dif.setTextFormat(Qt.PlainText)
        self.nota_dif.setWordWrap(True)
        self.nota_dif.setContentsMargins(12, 0, 12, 4)
        v.addWidget(self.nota_dif)
        self.lista_dif = QListWidget()
        self.lista_dif.setAccessibleName(tr("Diferenças"))
        self.lista_dif.setItemDelegate(PintorDiferenca(self.lista_dif))
        self.lista_dif.setMouseTracking(True)
        self.lista_dif.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lista_dif.currentRowChanged.connect(self._escolheu_diferenca)
        self.lista_dif.itemClicked.connect(lambda i: self._escolheu_diferenca(self.lista_dif.row(i)))  # clicar de novo volta a ela
        v.addWidget(self.lista_dif, 1)
        w.hide()
        self._dif_na_lista = None
        return w

    # ------------------------------------------------------------ começar e encerrar
    def _comparacao(self):
        g = self.guia
        return g.par.comparacao if g and g.par else None

    def _comparar(self, par, sim=True):
        if not sim:
            if par.comparacao:
                c, par.comparacao = par.comparacao, None
                c.encerrar()
            self._situar_comparacao()
            if self.vista:
                self.vista.setFocus()
            return
        if par.mesmo or par.comparacao:
            return
        for g in par.guias:
            if not g.widget and not self._carregar(g):  # sem a senha, por exemplo
                self._separar(par)
                return
        c = par.comparacao = Comparacao(par, self)
        c.mudou.connect(self._situar_comparacao)
        if self.guia not in par.guias:
            self._usar(par.guias[1])
        self._mostrar()
        c.comecar()
        self._situar_comparacao()

    def _comparar_com(self, antes, depois):
        """Junta as duas abas, com `antes` à esquerda, e compara."""
        if antes not in self.guias or depois not in self.guias or Path(antes.pasta) == Path(depois.pasta):
            return
        if self.guia not in (antes, depois):
            self._usar(depois)
        if self.guia in (antes, depois) and self.guia.widget:
            par = antes.par
            self._formar_par(antes, depois, par.empilhado if par and par is depois.par else False, depois)
            if antes.par and antes.par is depois.par:
                self._comparar(antes.par)

    def _comparar_abas(self, a, b):
        """Na ordem das abas: quem abre a versão antiga e depois a nova está com a nova na tela."""
        self._comparar_com(*sorted((a, b), key=self.guias.index))

    def comparar_dois(self):
        d = DialogoComparar(self)
        if d.exec() != Dialogo.Accepted:
            return
        guias = [self._guia_de(x) for x in d.escolhidos()]
        if all(guias):
            self._comparar_com(*guias)

    def _guia_de(self, x):
        """A aba, ou o arquivo que ainda vai abrir. None se ele não abrir."""
        if not isinstance(x, Path):
            return x if x in self.guias else None
        self.abrir_arquivo(x)
        return next((g for g in self.guias if g.caminho == x.resolve()), None)

    # ------------------------------------------------------------ mostrar
    def _situar_comparacao(self):
        c = self._comparacao()
        self.faixa_comparar.setVisible(bool(c))
        cabe = self.width() >= LARGURA  # mais estreita que isso, a lista tomaria o lugar da página
        self.painel_dif.setVisible(bool(c) and cabe and self.cfg["lista_diferencas"])
        self.b_dif_lista.setEnabled(cabe)
        self.b_dif_lista.setChecked(cabe and self.cfg["lista_diferencas"])
        if not c:
            if self._dif_na_lista:
                self._dif_na_lista = None
                self._encher_diferencas([])
            return
        (self.b_palavras if c.modo == "palavras" else self.b_visual).setChecked(True)
        nova = self._dif_na_lista != (c, c.versao)
        rolagem = self.lista_dif.verticalScrollBar().value() if self._dif_na_lista and self._dif_na_lista[0] is c else 0
        if nova:
            self._dif_na_lista = (c, c.versao)
            self._encher_diferencas(c.itens)
        self.lista_dif.blockSignals(True)
        self.lista_dif.setCurrentRow(c.atual)
        self.lista_dif.blockSignals(False)
        if nova:
            self.lista_dif.verticalScrollBar().setValue(rolagem)  # a lista cresce sem sair de onde a pessoa está
        for w in (self.cor_antes, self.cor_depois):
            w.setVisible(c.modo == "palavras")  # no visual, a mesma cor marca os dois
        self.cor_antes.setPixmap(_amostra(tema.C["alerta"]))
        self.cor_depois.setPixmap(_amostra(tema.C["novo"]))
        a, b = c.par.guias
        self.n_antes.setText(tr("Antes: {0}", a.nome))
        self.n_depois.setText(tr("Depois: {0}", b.nome))
        n = len(c.itens)
        self.t_dif.setText(tr("{0} de {1}", c.atual + 1, n) if n and c.atual >= 0 else str(n) if n else "")
        for w in (self.b_dif_ant, self.b_dif_prox):
            w.setEnabled(n > 0)
        self.t_comparar.setText(self._resumo_da_comparacao(c))
        nota = self._nota_da_comparacao(c)
        self.nota_dif.setText(nota)
        self.nota_dif.setVisible(bool(nota))

    @staticmethod
    def _resumo_da_comparacao(c) -> str:
        if c.trabalhando and not c.pronta:
            feitas, total = c.andamento
            return tr("Comparando… {0}%", 100 * feitas // total) if feitas else tr("Comparando…")
        if c.palavras is None:
            return ""
        n = len(c.itens)
        if c.modo == "visual":
            so = sum(x.tipo == "pagina" for x in c.itens)
            partes = [trn(n - so, "{0} área diferente", "{0} áreas diferentes")] if n > so else []
            partes += [trn(so, "{0} página só em um dos PDFs", "{0} páginas só em um dos PDFs")] if so else []
            return ", ".join(partes) or tr("As páginas têm a mesma aparência.")
        p = c.palavras
        if not any(p.total):
            return tr("Nenhum dos dois PDFs tem texto.")
        if not n:
            return tr("Nenhuma palavra mudou.")
        partes = [trn(p.sairam, "{0} palavra saiu", "{0} palavras saíram")] if p.sairam else []
        if p.entraram:
            partes.append(trn(p.entraram, "{0} entrou", "{0} entraram") if partes else trn(p.entraram, "{0} palavra entrou", "{0} palavras entraram"))
        return tr("{0}: {1}", trn(n, "{0} diferença", "{0} diferenças"), ", ".join(partes))

    @staticmethod
    def _nota_da_comparacao(c) -> str:
        if c.palavras is None:
            return ""
        notas = []
        if c.modo == "palavras":
            if c.itens and min(c.palavras.total) and c.palavras.parecidos < POUCO_EM_COMUM:
                notas.append(tr("Quase todo o texto é diferente. Confira se são duas versões do mesmo PDF."))
            if c.sem_texto:
                notas.append(trn(c.sem_texto, "{0} página escaneada ficou de fora, por não ter texto. Reconheça o texto dela ou mude para Visual.",
                                 "{0} páginas escaneadas ficaram de fora, por não terem texto. Reconheça o texto delas ou mude para Visual."))
            if not c.itens and not c.trabalhando and not c.sem_texto:
                notas.append(tr("Para ver mudanças em imagens, desenhos e cores, mude para Visual."))
        if c.falhas:
            notas.append(trn(c.falhas, "{0} página não pôde ser lida e ficou de fora.", "{0} páginas não puderam ser lidas e ficaram de fora."))
        return "\n\n".join(notas)

    def _encher_diferencas(self, itens):
        lista = self.lista_dif
        lista.blockSignals(True)
        lista.setUpdatesEnabled(False)
        lista.clear()
        titulo = None
        for x in itens:
            i = QListWidgetItem()
            i.setData(Qt.UserRole, x)
            i.setData(TITULO, x.titulo() if x.titulo() != titulo else None)
            titulo = x.titulo()
            falado = ". ".join([x.titulo(), *(f"{r}: {t}" if r else t for _, r, t in x.linhas())])
            i.setData(Qt.AccessibleTextRole, falado)
            if x.tipo == "texto":
                i.setToolTip(sem_formato("\n".join(f"{r}: {t[:600]}" for _, r, t in x.linhas())))
            lista.addItem(i)
        lista.setUpdatesEnabled(True)
        lista.blockSignals(False)

    def _lista_diferencas(self):
        self.cfg["lista_diferencas"] = not self.cfg["lista_diferencas"]
        self.sessao.salvar_config()
        self._situar_comparacao()

    # ------------------------------------------------------------ andar
    def _escolheu_diferenca(self, k):
        c = self._comparacao()
        if not c or not 0 <= k < len(c.itens):
            return
        self._rolando = True  # cada lado vai para o seu lugar, e um não puxa o outro
        try:
            c.ir(k)
        finally:
            self._rolando = False
        self._situar_comparacao()

    def _andar_diferenca(self, d):
        c = self._comparacao()
        if c and c.itens:
            self._escolheu_diferenca((c.atual + d) % len(c.itens) if c.atual >= 0 else c.perto(self.guia) if d > 0 else (c.perto(self.guia) - 1) % len(c.itens))


class DialogoComparar(Dialogo):
    """Escolhe os dois PDFs, entre os abertos ou no computador."""

    def __init__(self, janela):
        from .dialogos import _botoes, _justa, _texto
        super().__init__(janela)
        self.janela = janela
        self.setWindowTitle(tr("Comparar dois PDFs"))
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        v.addWidget(_texto(tr("Os dois ficam lado a lado, com as diferenças marcadas. Nada muda nos arquivos."), ""))
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(8)
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        self.opcoes = list({x.pasta: x for x in janela.guias}.values())  # um PDF nos dois lados conta uma vez
        self.caixas = []
        for lin, nome in enumerate((tr("Antes"), tr("Depois"))):
            r, c, b = QLabel(nome), QComboBox(), QPushButton(tr("Escolher arquivo…"))
            c.setAccessibleName(nome)
            c.setPlaceholderText(tr("Nenhum PDF escolhido"))
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            r.setBuddy(c)
            b.setAutoDefault(False)
            b.setAccessibleName(f"{nome}: {tr('Escolher arquivo…')}")
            b.clicked.connect(lambda _=False, k=lin: self._procurar(k))
            c.currentIndexChanged.connect(lambda _: self._conferir())
            for col, w in enumerate((r, c, b)):
                g.addWidget(w, lin, col)
            self.caixas.append(c)
        self.recado = _texto("")
        v.addWidget(self.recado)
        _, self.b_ir = _botoes(self, (tr("Cancelar"), self.reject), (tr("Comparar"), self.accept))
        self._encher()
        atual = janela.guia
        if atual:
            outra = atual.par.outra(atual) if atual.par and not atual.par.mesmo else None
            if outra:
                antes, depois = atual.par.guias
            else:
                antes, depois = atual, next((x for x in self.opcoes if x.pasta != atual.pasta), None)
                if depois and janela.guias.index(depois) < janela.guias.index(atual):  # a ordem das abas, como em _comparar_abas
                    antes, depois = depois, atual
            for c, x in zip(self.caixas, (antes, depois)):
                c.setCurrentIndex(next((k for k, y in enumerate(self.opcoes) if x and not isinstance(y, Path) and y.pasta == x.pasta), -1))
        self._conferir()
        _justa(self)

    def _encher(self):
        nomes = [x.name if isinstance(x, Path) else x.nome for x in self.opcoes]
        for c in self.caixas:
            k = c.currentIndex()
            c.blockSignals(True)
            c.clear()
            for x, n in zip(self.opcoes, nomes):
                caminho = x if isinstance(x, Path) else x.caminho
                c.addItem(f"{n} ({caminho.parent.name})" if nomes.count(n) > 1 and caminho else n)
                c.setItemData(c.count() - 1, sem_formato(str(caminho or "")), Qt.ToolTipRole)
            c.setCurrentIndex(k)
            c.blockSignals(False)

    def _procurar(self, k):
        x = next((self.opcoes[c.currentIndex()] for c in (self.caixas[k], self.caixas[1 - k]) if c.currentIndex() >= 0), None)
        caminho = x if isinstance(x, Path) else x.caminho if x else None
        n, _ = QFileDialog.getOpenFileName(self, tr("Escolher PDF"), str(caminho.parent) if caminho else "", "PDF (*.pdf)")
        if n:
            self.escolher(k, Path(n).resolve())

    def escolher(self, k, arquivo: Path):
        i = next((i for i, x in enumerate(self.opcoes) if (x if isinstance(x, Path) else x.caminho) == arquivo), None)
        if i is None:
            self.opcoes.append(arquivo)
            i = len(self.opcoes) - 1
            self._encher()
        self.caixas[k].setCurrentIndex(i)
        self._conferir()

    def _conferir(self):
        a, b = (c.currentIndex() for c in self.caixas)
        self.b_ir.setEnabled(a >= 0 and b >= 0 and a != b)
        self.recado.setText(tr("Escolha dois PDFs diferentes.") if a == b >= 0 else "")

    def escolhidos(self) -> list:
        return [self.opcoes[c.currentIndex()] for c in self.caixas]
