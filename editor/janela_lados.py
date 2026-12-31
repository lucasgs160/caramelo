"""Dois PDFs lado a lado na mesma janela, ou o mesmo PDF nos dois lados.

O lado em uso é sempre o da aba escolhida: `guia`, `vista` e `aba` da janela continuam sendo um PDF só, e tudo o que
age sobre "o PDF" segue igual. O outro lado apenas aparece junto, e passa a ser o escolhido ao receber um clique.

Com o mesmo PDF nos dois lados, há duas abas na faixa e um documento só: as duas guias têm a mesma `aba`, com um histórico
e um arquivo, e cada uma tem a sua vista.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QMenu, QSplitter, QSplitterHandle, QVBoxLayout, QWidget

from . import tema
from .faixa_abas import Sombra
from .idioma import tr
from .janela_base import Guia

LARGURA = 900  # da janela, em pontos: com menos que isso, cada página fica ilegível e aparece só o lado em uso
MENOR_LADO, MENOR_ALTURA = 200, 120


class Par:
    """`guias`: a da esquerda (ou de cima) e a outra, na ordem das abas. `fracao`: a parte do espaço que fica com a primeira.

    `juntos`: se rolam juntos, quantas páginas a segunda está à frente da primeira."""

    def __init__(self, primeira, segunda, fracao=.5, empilhado=False):
        self.guias, self.fracao, self.empilhado = [primeira, segunda], min(.9, max(.1, fracao)), empilhado
        self.juntos: float | None = None
        self.comparacao = None  # janela_comparar.Comparacao, enquanto as diferenças estão à mostra
        primeira.par = segunda.par = self

    @property
    def mesmo(self) -> bool:
        """O mesmo PDF nos dois lados?"""
        return self.guias[0].pasta == self.guias[1].pasta

    def outra(self, g):
        return self.guias[self.guias[0] is g]

    def trocar(self):
        self.guias.reverse()
        self.fracao = 1 - self.fracao  # cada PDF leva o seu espaço
        if self.juntos is not None:
            self.juntos = -self.juntos
        if self.comparacao:
            self.comparacao.trocou()

    def desfazer(self):
        if self.comparacao:
            c, self.comparacao = self.comparacao, None
            c.encerrar()
        for g in self.guias:
            g.par = None


class Lado(QWidget):
    """Um dos lados: a linha que mostra se ele está em uso e o PDF."""

    def __init__(self, pilha):
        super().__init__()
        self.pilha, self.atual = pilha, None
        self.setMinimumSize(MENOR_LADO, MENOR_ALTURA)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.linha = QFrame()
        self.linha.setObjectName("linhaLado")
        self.linha.setFixedHeight(3)
        v.addWidget(self.linha)
        self.abrindo = QLabel(alignment=Qt.AlignCenter)
        self.abrindo.setObjectName("abrindo")
        self.abrindo.setWordWrap(True)
        self.abrindo.hide()
        v.addWidget(self.abrindo, 1)

    def por(self, g):
        w = g.widget
        if w is not self.atual or not w or w.parentWidget() is not self:
            self.tirar()
            if w:
                self.layout().addWidget(w, 1)
                w.show()
            self.atual = w
        self.abrindo.setText("" if w else tr("Abrindo “{0}”…", g.nome))
        self.abrindo.setVisible(not w)

    def tirar(self):
        """Devolve o PDF à pilha, onde ficam os que não estão à mostra."""
        w, self.atual = self.atual, None
        if w and w.parentWidget() is self:
            self.pilha.addWidget(w)

    def usar(self, sim):
        if self.linha.property("uso") != sim:
            self.linha.setProperty("uso", sim)
            self.linha.style().unpolish(self.linha)
            self.linha.style().polish(self.linha)


class Barra(QSplitterHandle):
    """A barra entre os dois lados. Dois cliques dividem o espaço ao meio."""

    def __init__(self, orientacao, pai):
        super().__init__(orientacao, pai)
        self._parada = False
        self.setToolTip(tr("Arraste para mudar a divisão. Dois cliques dividem ao meio."))

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._parada = True  # a mão pode tremer antes de soltar o botão
            self.splitter().ao_meio()

    def mouseMoveEvent(self, e):
        if not self._parada:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._parada = False
        super().mouseReleaseEvent(e)


class Divisao(QSplitter):
    def __init__(self, ao_meio):
        super().__init__()
        self.ao_meio = ao_meio

    def createHandle(self):
        return Barra(self.orientation(), self)


class Lados:
    def _montar_lados(self):
        s = self.lados = Divisao(self._ao_meio)
        s.setHandleWidth(5)
        s.setChildrenCollapsible(False)
        self._lado = [Lado(self.pilha), Lado(self.pilha)]
        for x in self._lado:
            s.addWidget(x)
        s.splitterMoved.connect(self._moveu_divisoria)
        self.pilha.addWidget(s)
        self._em_uso = None
        self._gesto = False  # verdadeiro enquanto o clique que troca de lado é tratado
        self._rolando = False
        self._ultima = None  # a que estava em uso antes: é com ela que a aba arrastada divide a tela
        self.sombra = Sombra(self)
        self._guarda_divisoria = QTimer(self, singleShot=True, interval=500)
        self._guarda_divisoria.timeout.connect(self._gravar_sessao)
        # o painel e a faixa do OCR mudam o lugar das páginas: esperam o clique que trocou de lado terminar
        self._assenta = QTimer(self, singleShot=True, interval=QApplication.doubleClickInterval())
        self._assenta.timeout.connect(self._assentar_lados)
        self.abas.installEventFilter(self)
        self.abas.setContextMenuPolicy(Qt.CustomContextMenu)
        self.abas.customContextMenuRequested.connect(self._menu_abas)

    # ------------------------------------------------------------ mostrar
    def _cabem(self, empilhado: bool) -> bool:
        return empilhado or self.width() >= LARGURA  # na altura mínima da janela, cada um ainda fica com uns 240 pontos

    def _dividida(self) -> bool:
        return self.pilha.currentWidget() is self.lados

    def _mostrar(self):
        """Põe na tela a aba escolhida, sozinha ou com o seu par."""
        g = self.guia
        if not g.par or not self._cabem(g.par.empilhado):
            for x in self._lado:
                x.tirar()
            self.pilha.setCurrentWidget(g.widget)
            self._situar_comparacao()
            return
        for lado, x in zip(self._lado, g.par.guias):
            lado.por(x)
            lado.usar(x is g)
        antes = self._dividida()
        self.lados.setOrientation(Qt.Vertical if g.par.empilhado else Qt.Horizontal)
        self.pilha.setCurrentWidget(self.lados)
        if not antes or self.lados.property("par") is not g.par:
            self._dividir_tela(g.par)
        o = g.par.outra(g)
        if not o.widget and not o.abrindo:
            o.abrindo = True
            QTimer.singleShot(0, lambda: self._abrir_outro(o))  # o PDF escolhido aparece antes
        self._situar_comparacao()

    def _dividir_tela(self, par):
        """Segue a fração escolhida, mas o lado em uso cresce se os painéis não deixarem lugar para a página."""
        self.lados.setProperty("par", par)
        n = max(2, (self.lados.height() if par.empilhado else self.lados.width()) - self.lados.handleWidth())
        g = self.guia
        i, a = par.guias.index(g), round(n * par.fracao)
        uso = a if i == 0 else n - a
        if not par.empilhado:
            falta = MENOR_LADO + sum(max(w.minimumWidth(), w.minimumSizeHint().width()) for w in (g.painel, g.campos) if w and w.isVisibleTo(g.widget))
            uso = max(uso, min(falta, n - MENOR_LADO))
        a = uso if i == 0 else n - uso
        if abs(self.lados.sizes()[0] - a) > 1:
            self.lados.setSizes([a, n - a])

    def _abrir_outro(self, o):
        try:
            if o not in self.guias or not o.par or o.widget or not self._dividida() or self.guia.par is not o.par:
                return  # saiu do par antes da vez dele: será lido quando o par voltar
            if not self._carregar(o) and o.par:  # sem a senha, por exemplo
                self._separar(o.par)
                return
        finally:
            o.abrindo = False
        if self.guia and self.guia.par is o.par:
            self._mostrar()
            self._situar_painel()

    def _moveu_divisoria(self, *_):
        a, b = self.lados.sizes()
        if self.guia and self.guia.par and a + b:
            self.guia.par.fracao = min(.9, max(.1, a / (a + b)))
            self._dividir_tela(self.guia.par)
            self._guarda_divisoria.start()

    def _situar_separar(self):
        """Em janela estreita, o rodapé não comporta também o botão que volta do link: fica o "Separar" do menu da aba."""
        self.b_separar.setVisible(self._dividida() and (self.width() >= LARGURA or self.b_voltar.isHidden()))

    def _ao_meio(self):
        if self.guia and self.guia.par:
            self.guia.par.fracao = .5
            self._dividir_tela(self.guia.par)
            self._guarda_divisoria.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._situar_separar()
        g = self.guia
        cabem = bool(g and g.par and self._cabem(g.par.empilhado))
        if g and g.par and g.widget and cabem != self._dividida():
            self._mostrar()
            self._situar_painel()
        elif self._comparacao():
            self._situar_comparacao()

    # ------------------------------------------------------------ lado em uso
    def _usar(self, g):
        if g is not self.guia and g in self.guias:
            self.abas.setCurrentIndex(self.guias.index(g))

    def _lado_em(self, pos):
        """A aba do lado que está neste ponto da janela, se a tela estiver dividida."""
        if self._dividida():
            for lado, g in zip(self._lado, self.guia.par.guias):
                if lado.rect().contains(lado.mapFrom(self, pos)):
                    return g
        return None

    def _vigiar(self, g):
        """Um clique em qualquer ponto do PDF, inclusive na barra de rolagem, faz dele o lado em uso."""
        v = g.vista
        for w in (g.widget, v, v.viewport(), v.verticalScrollBar(), v.horizontalScrollBar()):
            w.setProperty("lado", True)
            w.installEventFilter(self)

    def eventFilter(self, w, e):
        t = e.type()
        if w is self.abas:
            if t == QEvent.MouseButtonRelease:
                QTimer.singleShot(0, lambda: self._alinhar(self.guia))  # apertar uma aba a escolhe: é a arrastada
            elif t == QEvent.ContextMenu and e.reason() == QContextMenuEvent.Keyboard:  # o ponto que vem é o meio da faixa
                self._menu_abas(self.abas.tabRect(self.abas.currentIndex()).center())
                return True
        elif t == QEvent.KeyPress and e.key() == Qt.Key_Escape and self._dividida() and w is self.vista:
            o = self.guia.par.outra(self.guia)
            if o.vista and o.vista.dispensar_previa():  # a prévia pode estar no lado em que só o mouse está
                return True
        elif t == QEvent.MouseButtonPress or t == QEvent.FocusIn and e.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason):
            if self._assenta.isActive():
                self._assenta.start()
            g = next((g for g in self.guias if g.widget and (g.widget is w or g.widget.isAncestorOf(w))), None) if self._dividida() and w.property("lado") else None
            if g and g is not self.guia and g.par is self.guia.par:
                self._gesto = t == QEvent.MouseButtonPress
                try:
                    self._usar(g)
                finally:
                    self._gesto = False
        return super().eventFilter(w, e)

    def _trocar_uso(self):
        """O que se escrevia no lado de antes fica guardado nele."""
        antes, self._em_uso = self._em_uso, self.guia
        if antes is not self.guia:
            self._ultima = antes
        if antes and antes is not self.guia and antes in self.guias and antes.vista:
            antes.vista.terminar_texto()
            antes.vista.terminar_campo()
        if self._gesto:
            self.faixa_ocr.setEnabled(False)
            for g in (antes, self.guia):  # o painel que ainda está na tela é do lado de antes, e agiria no PDF errado
                for w in (g.painel, g.campos):
                    w.setAttribute(Qt.WA_TransparentForMouseEvents, g is antes)
            self._assenta.start()

    def _assentar_lados(self):
        if QApplication.mouseButtons():
            self._assenta.start()
            return
        self._situar_painel()
        self._situar_ocr()

    # ------------------------------------------------------------ par
    def irmas(self, g):
        """As outras abas do mesmo PDF."""
        return [x for x in self.guias if x is not g and Path(x.pasta) == Path(g.pasta)]

    def _abrir_lado_a_lado(self, g):
        """Junta `g` com a aba em uso, à direita dela."""
        b = self.guia
        if b and b.widget and g is not b and g in self.guias:
            self._formar_par(b, g, False, g)

    def _formar_par(self, primeira, segunda, empilhado, movida):
        """Junta as duas abas nesta ordem. `movida` é a que sai do lugar na faixa."""
        par = primeira.par
        if not par or par is not segunda.par:
            for x in (primeira, segunda):
                if x.par:
                    self._desfazer_par(x.par, x)
            par = Par(primeira, segunda, empilhado=empilhado)
        else:
            if par.guias[0] is not primeira:
                par.trocar()
            if par.empilhado != empilhado:
                par.empilhado, par.fracao = empilhado, .5
        de, base = self.guias.index(movida), self.guias.index(segunda if movida is primeira else primeira)
        para = base if (movida is primeira) == (de > base) else base - 1 if de < base else base + 1
        if de != para:
            self.abas.moveTab(de, para)
        self._mudou_par()
        self._avisar_se_nao_cabe(par)

    def _avisar_se_nao_cabe(self, par):
        if not self._cabem(par.empilhado):
            self.avisar(tr("Alargue a janela para ver os dois lados."))

    def _nos_dois_lados(self, g, empilhado=False, atual_primeiro=True):
        """Abre outra vista do mesmo PDF, na página em que ele está."""
        self._usar(g)
        if self.guia is not g or not g.widget:  # sem a senha, por exemplo
            return
        if g.par:
            self._desfazer_par(g.par, g)
        n = Guia(aba=g.aba)
        n.visao = g.guardar_posicao()
        i = self.guias.index(g) + 1
        self.guias.insert(i, n)
        self.abas.blockSignals(True)
        self.abas.insertTab(i, n.nome)
        self.abas.blockSignals(False)
        self._formar_par(*((g, n) if atual_primeiro else (n, g)), empilhado, n)

    def _desfazer_par(self, par, fica):
        """Com o mesmo PDF nos dois lados, a outra vista dele se fecha."""
        sai = par.outra(fica) if par.mesmo else None
        par.desfazer()
        if sai:
            self.fechar_guia(self.guias.index(sai))

    def _separar(self, par):
        self._desfazer_par(par, self.guia if self.guia in par.guias else par.guias[0])
        self._mudou_par()

    def _trocar_lados(self, par):
        i, j = (self.guias.index(g) for g in par.guias)
        self.abas.moveTab(j, i)
        self._alinhar()

    def _empilhar(self, par, sim):
        par.empilhado, par.fracao = sim, .5
        self._mudou_par()
        self._avisar_se_nao_cabe(par)

    def _mudou_par(self):
        for i in range(len(self.guias)):
            self._rotular(i)
        self.lados.setProperty("par", None)  # refaz a divisão com a fração de agora
        if self.guia and self.guia.widget:
            self._mostrar()
            self._situar_painel()
            self.vista.setFocus()
        self._gravar_sessao()

    def _alinhar(self, arrastada=None):
        """As abas de um par ficam juntas, e a ordem delas é a dos lados."""
        mudou = False
        for _ in range(len(self.guias)):
            for par in dict.fromkeys(g.par for g in self.guias if g.par):
                i, j = (self.guias.index(g) for g in par.guias)
                if j == i + 1:
                    continue
                mudou = True
                if j == i - 1:
                    par.trocar()
                elif arrastada is par.guias[1]:  # a outra acompanha a que foi arrastada
                    self.abas.moveTab(i, j - 1 if i < j else j)
                else:
                    self.abas.moveTab(j, i if j < i else i + 1)
                break
            else:
                break
        if mudou:
            self._mudou_par()

    # ------------------------------------------------------------ rolar juntos
    def _rolar_juntos(self, par, sim):
        a, b = (g.vista for g in par.guias)
        par.juntos = b.posicao() - a.posicao() if sim else None

    def _rolar_junto(self, g):
        """`g` rolou: o outro lado vai para o ponto que mantém a diferença. No fim do PDF mais curto, ele espera."""
        par = g.par
        if self._rolando or not par or par.juntos is None:
            return
        o = par.outra(g)
        if o.vista:
            unica, t = g.vista.modo == "unica", g.vista.posicao()
            d = round(par.juntos) if unica else par.juntos
            alvo = par.comparacao.ponto(t, g is par.guias[0], unica) if par.comparacao else None  # o mesmo trecho, com páginas a mais ou a menos
            self._rolando = True
            try:
                o.vista.rolar_ate(t + (d if g is par.guias[0] else -d) if alvo is None else alvo)
            finally:
                self._rolando = False

    def _deslocou(self, g, d):
        """O ponto de `g` mudou sem a pessoa rolar, como no zoom: a diferença se ajusta, e ninguém pula na próxima rolagem."""
        par = g.par
        if self._rolando or not par or par.juntos is None or not all(x.vista for x in par.guias):
            return
        a, b = (x.vista.posicao() for x in par.guias)
        d = -d if g is par.guias[0] else d
        if abs(b - a - d - par.juntos) < .02:  # diferente disso, um dos dois está parado na ponta do PDF
            par.juntos += d

    # ------------------------------------------------------------ arrastar a aba
    def _parceira(self, g):
        """Com quem a aba arrastada divide a tela. None: com ela mesma, por ser a única."""
        if g.par:
            return g.par.outra(g)
        if self._ultima in self.guias and self._ultima is not g:
            return self._ultima
        i = self.guias.index(g)
        return self.guias[i + 1] if i + 1 < len(self.guias) else self.guias[i - 1] if i else None

    def zona_do_arraste(self, pos: QPoint):
        """(um em cima do outro?, a arrastada fica primeiro?) pela borda mais próxima, só com as divisões que cabem na janela."""
        r = QRect(self.pilha.mapToGlobal(QPoint()), self.pilha.size())
        g = self.guia
        if not g or not g.widget or not r.contains(pos):
            return None
        x, y = (pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height()
        zonas = [(min(y, 1 - y), (True, y < .5))]
        if self._cabem(False):
            zonas.append((min(x, 1 - x), (False, x < .5)))
        return min(zonas)[1]

    def mostrar_sombra(self, zona):
        o = self._parceira(self.guia)
        self.sombra.mostrar(QRect(self.pilha.mapTo(self, QPoint()), self.pilha.size()), zona, self.guia.nome, (o or self.guia).nome)

    def soltou_aba(self, zona):
        g, (empilhado, primeira) = self.guia, zona
        o = self._parceira(g)

        def dividir():  # depois que a faixa terminar de pôr as abas no lugar
            if g not in self.guias or o and o not in self.guias:
                return
            if o:
                self._formar_par(*((g, o) if primeira else (o, g)), empilhado, g)
            else:
                self._nos_dois_lados(g, empilhado, primeira)
        QTimer.singleShot(0, dividir)

    # ------------------------------------------------------------ guardar e refazer
    def _pares_a_guardar(self) -> list:
        saida = []
        for p in dict.fromkeys(g.par for g in self.guias if g.par):
            resto = {"empilhado": True} if p.empilhado else {}
            if p.mesmo:
                resto["uso"] = int(self.guia is p.guias[1])
                resto["visoes"] = [g.guardar_posicao() for g in p.guias]
            saida.append([*(Path(g.pasta).name for g in p.guias), round(p.fracao, 4), *([resto] if resto else [])])
        return saida

    def _refazer_pares(self):
        """Ao abrir o app, com as abas já na faixa e nenhum PDF lido."""
        achar = {Path(g.pasta).name: g for g in self.guias}
        for a, b, fracao, resto in self.sessao.pares_salvos():
            if a not in achar or b not in achar or achar[a].par or achar[b].par:
                continue
            g, o = achar[a], achar[b]
            if g is o:
                i, atual = self.guias.index(g), self.guia
                o = Guia(g.info)
                v = resto.get("visoes")
                g.visao, o.visao = (x if isinstance(x, dict) else None for x in v) if isinstance(v, list) and len(v) == 2 else (None, None)
                self.guias.insert(i + 1, o)
                self.abas.blockSignals(True)
                self.abas.insertTab(i + 1, o.nome)
                if atual is g and resto.get("uso") == 1:
                    self.abas.setCurrentIndex(i + 1)
                self.abas.blockSignals(False)
            Par(g, o, fracao, resto.get("empilhado") is True)
        self._alinhar()

    # ------------------------------------------------------------ menu da aba
    def _menu_abas(self, pos):
        i = self.abas.tabAt(pos)
        if i >= 0:
            m = QMenu(self)
            self._itens_aba(m, self.guias[i])
            m.exec(self.abas.mapToGlobal(pos))

    def _itens_aba(self, m, g):
        def marcavel(texto, sim, fn):
            a = m.addAction(texto)
            a.setCheckable(True)
            a.setChecked(sim)
            a.toggled.connect(fn)
            return a
        par = g.par
        if par:
            marcavel(tr("Rolar juntos"), par.juntos is not None, lambda sim: self._rolar_juntos(par, sim)).setEnabled(all(x.vista for x in par.guias))
            if not par.mesmo:
                marcavel(tr("Comparar"), bool(par.comparacao), lambda sim: self._comparar(par, sim))
            m.addSeparator()
            m.addAction(tema.icone("separar"), tr("Separar"), lambda: self._separar(par))
            m.addAction(tema.icone("trocar_lados"), tr("Trocar os lados"), lambda: self._trocar_lados(par))
            if par.empilhado:
                m.addAction(tema.icone("lado_a_lado"), tr("Pôr lado a lado"), lambda: self._empilhar(par, False))
            else:
                m.addAction(tema.icone("empilhar"), tr("Pôr um em cima do outro"), lambda: self._empilhar(par, True))
        else:
            outras = list({x.pasta: x for x in reversed(self.guias) if x is not g}.values())[::-1]  # um PDF nos dois lados conta uma vez
            if g is self.guia and outras and g.widget:
                s = m.addMenu(tema.icone("lado_a_lado"), tr("Abrir lado a lado com"))
                for x in outras:
                    s.addAction(x.nome.replace("&", "&&"), lambda x=x: self._abrir_lado_a_lado(x))
                s = m.addMenu(tr("Comparar com"))
                for x in outras:
                    s.addAction(x.nome.replace("&", "&&"), lambda x=x: self._comparar_abas(g, x))
            elif g is not self.guia and self.vista:
                m.addAction(tema.icone("lado_a_lado"), tr("Abrir lado a lado"), lambda: self._abrir_lado_a_lado(g))
                m.addAction(tr("Comparar com a aba atual"), lambda: self._comparar_abas(self.guia, g))
            m.addAction(tr("Este PDF nos dois lados"), lambda: self._nos_dois_lados(g))
        m.addSeparator()
        m.addAction(tema.icone("fechar"), tr("Fechar"), lambda: g in self.guias and self.fechar_guia(self.guias.index(g)))
