"""Peças da janela que se ajustam ao espaço: dica que encolhe, barra de opções e barra de ferramentas."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QSize
from PySide6.QtGui import QFont, QPainter, Qt, QTextCharFormat, QTextLayout
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QToolButton, QToolTip,
                               QWidget)

from .idioma import tr


def sem_formato(t: str) -> str:
    """Para dicas e avisos com texto do PDF: o Qt leria "<img src=...>" como formatação e buscaria a imagem, até na rede."""
    return Qt.convertFromPlainText(t) if Qt.mightBeRichText(t) else t


def teclas(t: str) -> str:
    """O nome que cada idioma dá à tecla: "Shift+F5", "Mayús+F5", "Maj+F5"."""
    return t.replace("Shift", tr("Shift"))


def em_linhas(p, fonte, t: str, r, alt: float, linhas: int, negrito=(0, 0)):
    """Escreve `t` em até `linhas` linhas dentro de `r`, com reticências no que não couber. `negrito`: (início, tamanho)."""
    todo, corte = t, None
    for _ in range(8):  # da segunda vez em diante, já com as reticências, que podem não caber na primeira tentativa
        lay = QTextLayout(t, fonte)
        forte = QTextLayout.FormatRange()
        forte.start, forte.length = negrito
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Bold)
        forte.format = fmt
        lay.setFormats([forte])
        lay.beginLayout()
        fim = 0
        for n in range(linhas):
            ln = lay.createLine()
            if not ln.isValid():
                break
            ln.setLineWidth(max(20, r.width()))
            ln.setPosition(QPointF(0, n * alt))
            fim = ln.textStart() + ln.textLength()
        lay.endLayout()
        if fim >= len(t):
            break
        corte = max(1, (fim if corte is None else corte) - 2)
        t = todo[:corte].rstrip() + "…"
    lay.draw(p, r.topLeft())


def _itens(lay) -> list[QWidget]:
    """Os componentes do layout. O recém-criado ainda está escondido e não entraria na conta da largura."""
    ws = [w for i in range(lay.count()) if (w := lay.itemAt(i).widget())]
    for w in ws:
        if not w.testAttribute(Qt.WA_WState_ExplicitShowHide):
            w.show()
    return ws


class Dialogo(QDialog):
    """Janela em que o Enter aciona o botão em foco. No QDialog, ele acionaria o principal, mesmo com o foco em "Cancelar"."""

    def keyPressEvent(self, e):
        b = self.focusWidget()
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and isinstance(b, (QPushButton, QToolButton)):
            if not e.isAutoRepeat():  # a tecla ainda presa de quem abriu a janela
                b.click()
        else:
            super().keyPressEvent(e)


class Dica(QLabel):
    """Texto que encolhe com reticências, em vez de alargar a janela. O texto inteiro aparece ao passar o mouse."""

    def __init__(self, texto="", corte=Qt.ElideRight):
        super().__init__(texto)
        self.setTextFormat(Qt.PlainText)
        self.corte = corte

    def _cortada(self) -> bool:
        return self.width() < super().sizeHint().width()

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            QToolTip.showText(e.globalPos(), sem_formato(self.text()), self) if self._cortada() else QToolTip.hideText()
            return True
        return super().event(e)

    def paintEvent(self, e):
        if not self._cortada():
            super().paintEvent(e)
        elif self.width() >= 60:  # menos que isso não diz nada
            p = QPainter(self)
            p.setPen(self.palette().color(self.foregroundRole()))
            p.drawText(self.contentsRect(), int(self.alignment()), self.fontMetrics().elidedText(self.text(), self.corte, self.width()))


class Opcoes(QWidget):
    """O conteúdo da barra de opções. Quando falta espaço, o que está marcado com "encolhe" fica só com o ícone."""

    def caber(self, larg: int):
        lay = self.layout()
        ws = [w for w in _itens(lay) if w.property("encolhe")]
        for curto in (False, True):
            for w in ws:
                if isinstance(w, QToolButton):
                    w.setToolButtonStyle(Qt.ToolButtonIconOnly if curto else Qt.ToolButtonTextBesideIcon)
                else:
                    w.setVisible(not curto)
            lay.activate()
            if lay.minimumSize().width() <= larg:
                break
        self.updateGeometry()


class FaixaOpcoes(QWidget):
    """Barra de opções da ferramenta. Nunca alarga a janela: o que não cabe é alcançado pelas setas das pontas."""
    ALTURA = 30

    def __init__(self):
        super().__init__()
        self.setObjectName("opcoes")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(self.ALTURA)
        self.dentro = Opcoes()
        self.itens = QHBoxLayout(self.dentro)
        self.itens.setContentsMargins(12, 1, 12, 1)
        self.itens.setSpacing(5)
        self.rolo = QScrollArea()
        self.rolo.setFrameShape(QFrame.NoFrame)
        self.rolo.setWidgetResizable(True)
        self.rolo.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rolo.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rolo.setFocusPolicy(Qt.NoFocus)
        self.rolo.setWidget(self.dentro)
        self.setas = []
        for texto, seta, d in ((tr("Opções anteriores"), Qt.LeftArrow, -1), (tr("Mais opções"), Qt.RightArrow, 1)):
            b = QToolButton()
            b.setArrowType(seta)
            b.setAutoRepeat(True)
            b.setFixedWidth(24)
            b.setToolTip(texto)
            b.setAccessibleName(texto)
            b.clicked.connect(lambda _=False, d=d: self._andar(d))
            b.hide()
            self.setas.append(b)
        self.fim = QHBoxLayout()  # o que fica sempre à vista, à direita
        self.fim.setContentsMargins(0, 0, 8, 0)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 1)  # a linha de baixo fica à vista
        h.setSpacing(0)
        h.addWidget(self.setas[0])
        h.addWidget(self.rolo, 1)
        h.addWidget(self.setas[1])
        h.addLayout(self.fim)
        barra = self.rolo.horizontalScrollBar()
        barra.valueChanged.connect(self._situar)
        barra.rangeChanged.connect(self._situar)

    def _andar(self, d):
        b = self.rolo.horizontalScrollBar()
        b.setValue(b.value() + d * 120)

    def _situar(self, *_):
        b = self.rolo.horizontalScrollBar()
        self.setas[0].setEnabled(b.value() > b.minimum())
        self.setas[1].setEnabled(b.value() < b.maximum())

    def minimumSizeHint(self):
        return QSize(0, self.ALTURA)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.caber()

    def caber(self):
        # a conta não olha as setas: se dependesse delas, mostrá-las e escondê-las poderia não ter fim
        larg = self.width() - self.fim.sizeHint().width()
        self.dentro.caber(larg)
        falta = self.itens.minimumSize().width() > larg
        for b in self.setas:
            b.setVisible(falta)
        self._situar()


class Barra(QWidget):
    """Barra de ferramentas. Sem espaço, os botões perdem o nome e, depois, os menos usados vão para o menu "mais"."""

    def __init__(self):
        super().__init__()
        self.setObjectName("barra")
        self.setAttribute(Qt.WA_StyledBackground)
        self.com_nome: list[QToolButton] = []  # do que perde o nome por último ao que perde primeiro
        self.saem: list[QWidget] = []  # do que sai primeiro ao que sai por último
        self.b_mais: QToolButton | None = None
        self._minimo = 0

    def preparar_mais(self, b: QToolButton):
        self.b_mais = b
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.aboutToShow.connect(lambda: self._encher(m))
        b.setMenu(m)

    def _encher(self, m):
        m.clear()
        for b in self.saem:
            if not isinstance(b, QToolButton) or not b.isHidden():
                continue
            if b.menu():
                a = m.addMenu(b.menu())
            else:
                a = m.addAction("", b.click)
                a.setCheckable(b.isCheckable())
                a.setChecked(b.isChecked())
            a.setText(b.text() or b.accessibleName())
            a.setIcon(b.icon())
            a.setEnabled(b.isEnabled())

    def _largura(self) -> int:
        self.layout().activate()
        return self.layout().minimumSize().width()

    def medir(self):
        """A menor largura possível; muda com a letra e o tema."""
        _itens(self.layout())
        for b in self.com_nome:
            b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        for b in self.saem:
            b.hide()
        self.b_mais.show()
        self._minimo = self._largura()
        self.caber()
        self.updateGeometry()

    def minimumSizeHint(self):
        return QSize(self._minimo, super().minimumSizeHint().height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if e.size().width() != e.oldSize().width():
            self.caber()

    def caber(self):
        if not self.b_mais:
            return
        self.setUpdatesEnabled(False)
        try:
            self.b_mais.hide()
            for b in self.saem:
                b.show()
            for b in self.com_nome:
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            for b in reversed(self.com_nome):
                if self._largura() <= self.width():
                    return
                b.setToolButtonStyle(Qt.ToolButtonIconOnly)
            if self._largura() <= self.width():
                return
            self.b_mais.show()
            for b in self.saem:
                b.hide()
                if self._largura() <= self.width():
                    return
        finally:
            self.setUpdatesEnabled(True)


ATALHOS = (
    (tr("Ler"), ((tr("Próxima página ou anterior"), "Page Down, Page Up"), (tr("Tela cheia"), "F11"), (tr("Buscar"), "Ctrl+F"),
             (tr("Próximo resultado ou anterior"), teclas("F3, Shift+F3")), (tr("Voltar de um link"), "Alt+←"), (tr("Painel lateral"), "F4"),
             (tr("Adicionar ou retirar um favorito"), "Ctrl+B"), (tr("Próxima diferença ou anterior"), teclas("F7, Shift+F7")),
             (tr("Aumentar ou diminuir"), "Ctrl++, Ctrl+-"), (tr("Ajustar à largura ou à página"), "Ctrl+0, Ctrl+9"),
             (tr("Mover a página"), tr("Espaço e arrastar")))),
    (tr("Marcar"), ((tr("Marcar texto"), "G"), (tr("Marcar em uma das cores"), "1 a 9"), (tr("Sublinhar"), "S"), (tr("Riscar"), "R"), (tr("Caneta"), "C"),
                (tr("Borracha"), "B"), (tr("Comentário"), "N"), (tr("Caixa de texto"), "T"), (tr("Anonimizar"), "A"), (tr("Selecionar"), tr("V ou Esc")))),
    (tr("Editar"), ((tr("Desfazer ou refazer"), "Ctrl+Z, Ctrl+Y"), (tr("Copiar, recortar ou colar"), "Ctrl+C, Ctrl+X, Ctrl+V"),
                (tr("Duplicar"), "Ctrl+D"), (tr("Agrupar"), "Ctrl+G"), (tr("Excluir"), tr("Delete")))),
    (tr("Apresentar"), ((tr("Começar na página atual"), teclas("Shift+F5")), (tr("Próxima página ou anterior"), tr("→ ou Espaço, ←")), (tr("Ponteiro"), "L"),
                    (tr("Caneta"), "C"), (tr("Marca-texto (G)").split(" (")[0], "G"), (tr("Desfazer o risco"), "Ctrl+Z"), (tr("Trocar as telas"), "T"), (tr("Mostrar os botões"), tr("Mouse embaixo, à esquerda")), (tr("Sair"), "Esc"))),
    (tr("Arquivo"), ((tr("Abrir"), "Ctrl+O"), (tr("Salvar"), "Ctrl+S"), (tr("Salvar como"), teclas("Ctrl+Shift+S")), (tr("Imprimir"), "Ctrl+P"),
                 (tr("Fechar a aba"), "Ctrl+W"), (tr("Próxima aba"), "Ctrl+Tab"), (tr("Esta lista"), "F1"))),
)


def janela_atalhos(pai):
    from PySide6.QtWidgets import QDialog, QGridLayout, QVBoxLayout

    from .dialogos import _botoes
    d = QDialog(pai)
    d.setWindowTitle(tr("Atalhos do teclado"))
    v = QVBoxLayout(d)
    v.setSpacing(12)
    h = QHBoxLayout()
    h.setSpacing(36)
    v.addLayout(h)
    colunas = [QVBoxLayout(), QVBoxLayout()]
    for c in colunas:
        h.addLayout(c)
    for k, (titulo, itens) in enumerate(ATALHOS):
        g = QGridLayout()
        g.setHorizontalSpacing(24)
        g.setVerticalSpacing(5)
        t = QLabel(titulo)
        t.setObjectName("titulo")
        g.addWidget(t, 0, 0, 1, 2)
        for n, (nome, tecla) in enumerate(itens, 1):
            g.addWidget(QLabel(nome), n, 0)
            r = QLabel(tecla)
            r.setObjectName("dica")
            g.addWidget(r, n, 1, Qt.AlignRight)
        colunas[k % 2].addLayout(g)
    for c in colunas:
        c.addStretch()
    _botoes(d, (tr("Fechar"), d.accept))
    return d
