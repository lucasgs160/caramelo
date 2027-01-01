"""Digitalizar: páginas da galeria de fotos, da câmera ou do scanner, em um PDF novo."""
from __future__ import annotations

import shutil
from collections import deque
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import aparelhos, folha, ocr, tema
from .dialogos import _texto
from .idioma import tr, trn
from .imagem import FILTRO
from .imagens_pdf import Criacao, Foto, Mesa, PintorFoto, _folhas_grandes, em_ordem, fora_do_pdf, ler_foto, _em_rgb, _paginas as quadros
from .impressao import DialogoImpressao
from .modelo import novo_id
from .pecas import Dialogo, sem_formato
from .pintura import leitor_de_imagem

QUALIDADE = 88  # do JPEG das páginas: um A4 colorido a 300 pontos por polegada fica com menos de 1 MB
VISTA = 1600  # lado maior da imagem que aparece no meio da janela
MODOS = (("clarear", tr("Papel branco")), ("cinza", tr("Tons de cinza")), ("original", tr("Como na foto")))
CORES = {"cor": tr("Colorido"), "cinza": tr("Tons de cinza"), "pb": tr("Preto e branco")}


@dataclass(eq=False)
class Pagina(Foto):
    """Uma página digitalizada. `original` é a foto copiada para a pasta de trabalho; do scanner, não há."""
    rotulo: str = ""
    original: Path | None = None
    cantos: tuple | None = None  # None: ainda não procurados
    achou: bool = True
    modo: str = "clarear"
    vez: int = 0  # muda a cada pedido: o resultado de um pedido antigo não vale

    @property
    def nome(self) -> str:
        return self.rotulo


def _ler(caminho, quadro=0) -> QImage:
    with _folhas_grandes():
        r = leitor_de_imagem(caminho)
        if quadro:
            r.jumpToImage(quadro)
        r.setAutoTransform(True)
        img = r.read()
    if img.isNull():
        raise ValueError(tr("Não foi possível abrir a imagem."))
    img = _em_rgb(img)
    if img.textKeys():  # um comentário gravado na foto iria parar no PDF
        img = QImage(img.constBits(), img.width(), img.height(), img.bytesPerLine(), img.format()).copy()
    img.setDevicePixelRatio(1)
    return img


def _toda_preta(img: QImage) -> bool:
    return not any(img.pixelColor(x * img.width() // 12, y * img.height() // 12).lightness() for x in range(1, 12) for y in range(1, 12))


def _gravar(img: QImage, destino: Path, dpi) -> Foto:
    for f, d in ((img.setDotsPerMeterX, dpi[0]), (img.setDotsPerMeterY, dpi[1])):
        f(round(d / .0254))
    if not img.save(str(destino), None, QUALIDADE if destino.suffix == ".jpg" else 80):
        raise ValueError(tr("Não foi possível gravar em {0}.", destino.parent))
    f = ler_foto(destino)
    f.dpi = tuple(dpi)  # vale também abaixo de 96, que o arquivo não consegue afirmar
    return f


def _motivo(e) -> str:
    if type(e) is ValueError:
        return str(e)
    if isinstance(e, OSError):
        return tr("Não foi possível ler o arquivo.\n{0}", e.strerror or e).replace("\n", " ")
    return tr("Não foi possível abrir a imagem.")


class Preparo(QThread):
    """Copia, acha a folha, endireita e clareia, uma página por vez. A janela continua respondendo."""
    pronta = Signal(object, object, int)  # (página, resultado, vez)
    falhou = Signal(object, str)

    def __init__(self, pasta: Path, pai):
        super().__init__(pai)
        self.pasta, self.fila = pasta, deque()

    def run(self):
        while self.fila and not self.isInterruptionRequested():
            pag, vez, tarefa = self.fila[0]
            try:
                r = tarefa(pag)
                if not self.isInterruptionRequested():
                    self.pronta.emit(pag, r, vez)
            except Exception as e:
                self.falhou.emit(pag, _motivo(e))
            self.fila.popleft()

    def _copiar(self, origem, destino):
        """O celular às vezes ainda mexe na foto que acabou de mostrar."""
        for falta in (2, 1, 0):
            try:
                shutil.copyfile(origem, destino)
                return
            except FileNotFoundError:
                raise
            except OSError:
                if not falta or self.isInterruptionRequested():
                    raise
                self.msleep(700)

    def foto(self, origem, cantos, modo):
        """Para a fila: a foto em `origem` vira uma página."""
        def fazer(pag):
            if Path(origem).suffix.lower() in (".heic", ".heif"):
                raise ValueError(tr("O Caramelo não abre fotos HEIC. Na câmera do celular, escolha salvar em JPEG."))
            original = pag.original
            if not original:  # o celular pode sair de perto: daqui em diante, vale a cópia
                original = self.pasta / f"{novo_id()}{Path(origem).suffix.lower()}"
                self._copiar(origem, original)
            img = _ler(original)
            c = cantos or folha.achar(img)
            reta, tam = folha.endireitar(img, c or folha.INTEIRA)
            dpi = [n * 72 / t for n, t in zip((reta.width(), reta.height()), tam)]
            f = _gravar(folha.tratar(reta, modo), self.pasta / f"{novo_id()}.jpg", dpi)
            return f, original, c or folha.INTEIRA, bool(c)
        return fazer

    def folha_do_scanner(self, origem, quadro, dpi, perda):
        def fazer(_):
            img = _ler(origem, quadro)
            ja = ler_foto(origem, quadro, quadro + 1).dpi or (dpi or 300,) * 2
            return _gravar(img, self.pasta / f"{novo_id()}.{'jpg' if perda else 'png'}", ja), None, None, True
        return fazer


class Quadro(QWidget):
    """O meio da janela: a página pronta, a imagem ao vivo ou a foto com os quatro cantos, que podem ser arrastados."""
    moveu = Signal(tuple)
    PEGA = 18

    def __init__(self):
        super().__init__()
        self.setMinimumSize(170, 240)
        self.setMouseTracking(True)
        self.img, self.cantos, self.vazio, self._pego, self.canto = None, None, "", None, 0

    def mostrar(self, img, cantos=None, vazio=""):
        self.img, self.vazio = img, vazio
        if not self._pego:
            self.cantos = list(cantos) if cantos else None
        self.setFocusPolicy(Qt.StrongFocus if cantos else Qt.NoFocus)
        self.setAccessibleName(tr("Cantos da folha") if cantos else tr("Página"))
        self.setAccessibleDescription(tr("As setas movem o canto escolhido. A barra de espaço passa para o seguinte.") if cantos else "")
        if not cantos:
            self._pego = None
            self.unsetCursor()
        self.update()

    def _onde(self) -> QRectF:
        folga = 16 if self.cantos else 6  # os pegadores não podem ficar cortados na beirada
        r = QRectF(self.rect()).adjusted(folga, folga, -folga, -folga)
        t = QSize(self.img.size()).scaled(r.size().toSize(), Qt.KeepAspectRatio)
        return QRectF(r.center().x() - t.width() / 2, r.center().y() - t.height() / 2, t.width(), t.height())

    def _pontos(self) -> list[QPointF]:
        r = self._onde()
        return [QPointF(r.x() + x * r.width(), r.y() + y * r.height()) for x, y in self.cantos]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(tema.C["fundo"]))
        if self.img is None or self.img.isNull():
            p.setPen(QColor(tema.C["fraco"]))
            p.drawText(self.rect().adjusted(28, 28, -28, -28), Qt.AlignCenter | Qt.TextWordWrap, self.vazio)
            return
        r = self._onde()
        p.drawImage(r, self.img)
        if not self.cantos:
            p.setPen(QPen(QColor(tema.C["borda"]), 1))
            p.drawRect(r)
            return
        q = self._pontos()
        tudo, dentro = QPainterPath(), QPainterPath()
        tudo.addRect(r)
        dentro.addPolygon(QPolygonF([*q, q[0]]))
        p.fillPath(tudo - dentro, QColor(20, 22, 28, 130))
        p.setPen(QPen(QColor(tema.CARAMELO), 2))
        p.drawPolygon(QPolygonF(q))
        for k, c in enumerate(q):
            escolhido = self.hasFocus() and k == self.canto
            p.setPen(QPen(QColor(tema.ORELHA), 3 if escolhido else 1.5))
            p.setBrush(QColor(tema.C["realce"] if escolhido else tema.C["pegador"]))
            p.drawEllipse(c, 7, 7)

    def _perto(self, pos):
        d = [(pos - c).manhattanLength() for c in self._pontos()]
        k = d.index(min(d))
        return k if d[k] <= self.PEGA else None

    def _levar(self, k, x, y) -> bool:
        novo = list(self.cantos)
        novo[k] = min(1.0, max(0.0, x)), min(1.0, max(0.0, y))
        if not folha.valida(novo):  # a folha viraria do avesso
            return False
        self.cantos = novo
        self.update()
        return True

    def mousePressEvent(self, e):
        if self.cantos and e.button() == Qt.LeftButton and (k := self._perto(e.position())) is not None:
            self._pego = True
            self.canto = k
            self.update()

    def mouseMoveEvent(self, e):
        if not self.cantos:
            return
        if self._pego:
            r = self._onde()
            self._levar(self.canto, (e.position().x() - r.x()) / r.width(), (e.position().y() - r.y()) / r.height())
        else:
            self.setCursor(Qt.CrossCursor if self._perto(e.position()) is not None else Qt.ArrowCursor)

    def mouseReleaseEvent(self, _):
        if self._pego:
            self._pego = None
            self.moveu.emit(tuple(self.cantos))

    def keyPressEvent(self, e):
        passo = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}.get(e.key())
        if self.cantos and e.key() == Qt.Key_Space:
            self.canto = (self.canto + 1) % 4
            self.update()
        elif self.cantos and passo:
            k = .05 if e.modifiers() & Qt.ShiftModifier else .004
            x, y = self.cantos[self.canto]
            if self._levar(self.canto, x + passo[0] * k, y + passo[1] * k):
                self.moveu.emit(tuple(self.cantos))
        else:
            super().keyPressEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.update()

    focusOutEvent = focusInEvent


class Origem(QPushButton):
    """Um dos três botões da abertura: o desenho, o nome e o que ele faz."""

    def __init__(self, desenho, nome, explica):
        super().__init__()
        self.setObjectName("origem")
        self.setAccessibleName(nome)
        self.setAccessibleDescription(explica)
        self.setAutoDefault(False)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # os três com a mesma largura
        self.setMinimumWidth(150)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 22, 14, 22)
        v.setSpacing(6)
        d, n, e = QLabel(), QLabel(nome), _texto(explica)
        d.setPixmap(tema.icone(desenho).pixmap(QSize(36, 36)))
        n.setObjectName("titulo")
        for w in (d, n, e):
            w.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(w)
        v.addStretch()

    def altura(self) -> int:
        return self.layout().heightForWidth(self.width())


class DialogoDigitalizar(Dialogo):
    """Depois de aceita, `pasta` tem o PDF, em base.pdf, `nome` é o que a aba vai mostrar, e `reconhecer` diz se é para ler o texto."""

    def __init__(self, raiz: Path, pai=None):
        super().__init__(pai)
        self.raiz, self.pasta, self.nome, self.reconhecer = Path(raiz), None, "", False
        self.trabalho = self.raiz / f"digitalizar-{novo_id()}"  # se o app cair, a próxima abertura apaga
        self.setWindowTitle(tr("Digitalizar"))
        self._velhos, self._examinando = [], set()
        self.fonte = ""  # "galeria", "camera" ou "scanner"; vazia na abertura
        self.celulares, self.cameras, self.scanners, self.do_celular = [], [], [], {}
        self.mudo = False  # o celular escolhido não responde
        self.camera, self.viva, self.ao_vivo, self.passada, self.chegada, self.exames, self.recursos = None, None, None, None, None, [], {}
        self.criacao, self.parou, self.fora, self._vista = None, False, [], (None, None)
        self._fim, self.procurando = False, False
        v = QVBoxLayout(self)
        v.setSpacing(10)
        self.telas = QStackedWidget()
        v.addWidget(self.telas, 1)
        self.telas.addWidget(self._abertura())
        trabalho = QWidget()
        meio = QHBoxLayout(trabalho)
        meio.setContentsMargins(0, 0, 0, 0)
        meio.setSpacing(14)
        self.telas.addWidget(trabalho)
        self.lista = Mesa(self)
        self.lista.setAccessibleName(tr("Páginas digitalizadas, na ordem"))
        coluna = PintorFoto.TAM.width() + 30
        self.lista.setMinimumWidth(coluna)
        self.lista.setFixedWidth(coluna if pai and pai.width() < 980 else coluna + PintorFoto.TAM.width())  # uma coluna só, na janela pequena
        meio.addWidget(self.lista)
        centro = QVBoxLayout()
        centro.setSpacing(6)
        meio.addLayout(centro, 1)
        self.quadro = Quadro()
        self.quadro.moveu.connect(self._cantos)
        centro.addWidget(self.quadro, 1)
        self.nota_pagina = _texto("")
        centro.addWidget(self.nota_pagina)
        coluna = QWidget()
        coluna.setFixedWidth(272)  # os textos mudam com o aparelho, e o meio não pode dançar
        lado = QVBoxLayout(coluna)
        lado.setContentsMargins(0, 0, 0, 0)
        lado.setSpacing(6)
        meio.addWidget(coluna)
        self._lado(lado)
        self.aviso = _texto("", "aviso")
        v.addWidget(self.aviso)
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.setFixedHeight(8)
        v.addWidget(self.barra)
        h = QHBoxLayout()
        self.c_ocr = QCheckBox(tr("Reconhecer o texto depois de criar (OCR)"))
        sem = ocr.motivo_indisponivel()
        self.c_ocr.setChecked(not sem)
        self.c_ocr.setEnabled(not sem)
        self.c_ocr.setToolTip(sem_formato(sem))
        h.addWidget(self.c_ocr)
        h.addStretch()
        self.b_nao, self.b_criar = QPushButton(tr("Cancelar")), QPushButton(tr("Criar PDF"))
        for b, fn in ((self.b_nao, self.reject), (self.b_criar, self._criar)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            h.addWidget(b)
        self.b_criar.setObjectName("principal")
        v.addLayout(h)
        self.preparo = Preparo(self.trabalho, self)
        self.preparo.pronta.connect(self._pronta)
        self.preparo.falhou.connect(self._sem_pagina)
        self.preparo.finished.connect(self._preparou)
        self.lista.soltou.connect(lambda cs: self.adicionar(em_ordem(cs)))
        self.lista.mudou.connect(self._situar)
        self.lista.itemSelectionChanged.connect(self._escolheu)
        self.setAcceptDrops(True)
        self.telas.widget(0).setFocus()  # nenhum dos três começa em destaque; o Tab vai ao primeiro
        self.resize(min(1060, pai.width() - 24) if pai else 1060, min(660, pai.height() - 24) if pai else 660)
        self.procurar()
        if len(aparelhos.FONTES) == 1:  # não há o que escolher
            self.entrar(aparelhos.FONTES[0])
            self.b_imagens.setFocus()

    # ------------------------------------------------------------ a coluna da direita
    def _quais(self, fn):
        """A lista de aparelhos do mesmo tipo. Só aparece com mais de um."""
        c = DialogoImpressao._combo([])
        c.setMinimumContentsLength(24)
        c.setSizeAdjustPolicy(c.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        c.currentIndexChanged.connect(lambda _: fn())
        return c

    def _titulo(self, t, buddy=None):
        r = QLabel(t)
        r.setTextFormat(Qt.PlainText)
        r.setWordWrap(True)
        r.setObjectName("titulo")
        if buddy:
            r.setBuddy(buddy)
            buddy.setAccessibleName(t)
        return r

    def _abertura(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 0, 6, 0)
        v.addStretch(2)
        t = QLabel(tr("De onde vêm as páginas?"))
        t.setStyleSheet("font-size: 18px; font-weight: 700;")
        t.setAlignment(Qt.AlignHCenter)
        v.addWidget(t)
        v.addSpacing(14)
        h = QHBoxLayout()
        h.setSpacing(12)
        v.addLayout(h)
        self.b_origens = {}
        for f, d, n, e in (("galeria", "imagem", tr("Galeria de fotos"), tr("Fotos que já existem, no celular ou no computador")),
                           ("camera", "camera", tr("Câmera"), tr("Fotografar agora, com o celular ou a webcam")),
                           ("scanner", "digitalizar", tr("Scanner"), tr("Digitalizar no scanner ou na multifuncional"))):
            b = self.b_origens[f] = Origem(d, n, e)
            b.clicked.connect(lambda _=False, f=f: self.entrar(f))
            h.addWidget(b, 1)
            if f not in aparelhos.FONTES:
                b.hide()
        v.addStretch(3)
        return w

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.telas.widget(0).layout().activate()
        alto = max(b.altura() for b in self.b_origens.values())
        for b in self.b_origens.values():
            b.setFixedHeight(alto)

    def _botao(self, t, fn, nome="") -> QPushButton:
        """O nome do aparelho vem de fora: pode ser comprido e ter "&"."""
        b = QPushButton(self)
        b.ensurePolished()
        curto = b.fontMetrics().elidedText(t, Qt.ElideRight, 224)
        b.setText(curto.replace("&", "&&"))
        if nome or curto != t:
            b.setToolTip(sem_formato(nome or t))
        b.setAccessibleName(nome or t)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: fn())
        return b

    def _lado(self, lado):
        h = QHBoxLayout()
        h.setSpacing(6)
        self.b_fontes = {}
        for f, d, n in (("galeria", "imagem", tr("Galeria")), ("camera", "camera", tr("Câmera")), ("scanner", "digitalizar", tr("Scanner"))):
            b = self.b_fontes[f] = QToolButton()
            b.setObjectName("fonte")
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIcon(tema.icone(d))
            b.setIconSize(QSize(20, 20))
            b.setText(n)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setFocusPolicy(Qt.StrongFocus)
            b.clicked.connect(lambda _=False, f=f: self._situar() if f == self.fonte else self.entrar(f))  # recomeçar perderia a foto que está chegando
            h.addWidget(b, 1)
            if len(aparelhos.FONTES) == 1:
                b.hide()
        self.b_procurar = QToolButton()
        self.b_procurar.setIcon(tema.icone("recarregar"))
        self.b_procurar.setIconSize(QSize(20, 20))
        self.b_procurar.setToolTip(tr("Procurar aparelhos de novo"))
        self.b_procurar.setAccessibleName(tr("Procurar aparelhos de novo"))
        self.b_procurar.clicked.connect(self.procurar)
        h.addWidget(self.b_procurar)
        if len(aparelhos.FONTES) == 1:
            self.b_procurar.hide()
        lado.addLayout(h)
        self.rolagem = QScrollArea()  # em uma janela baixa, ou com muitas webcams, esta parte rola
        self.rolagem.setFrameShape(QScrollArea.NoFrame)
        self.rolagem.setWidgetResizable(True)
        self.rolagem.setFocusPolicy(Qt.NoFocus)
        self.rolagem.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rolagem.setMinimumHeight(120)
        parte = QWidget()
        self.rolagem.setWidget(parte)
        lado.addWidget(self.rolagem, 1)
        alto = QVBoxLayout(parte)
        alto.setContentsMargins(0, 4, 0, 0)
        alto.setSpacing(6)
        self.t_busca = _texto(tr("Procurando scanners, celulares e câmeras…"))
        alto.addWidget(self.t_busca)
        self.paineis = {}

        def nova(nome, dentro=alto):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(6)
            dentro.addWidget(w)
            self.paineis[nome] = w
            return v
        # galeria
        v = nova("galeria")
        self.fotos_dos_celulares = QVBoxLayout()
        self.fotos_dos_celulares.setSpacing(6)
        v.addLayout(self.fotos_dos_celulares)
        self.b_imagens = self._botao(tr("Fotos deste computador…"), lambda: self._escolher_fotos(""))
        v.addWidget(self.b_imagens)
        v.addWidget(_texto(tr("Ou arraste as fotos para esta janela.")))
        # câmera ligada, ou o que deu errado com ela
        v = nova("camera")
        self.t_viva = self._titulo("")
        self.b_capturar = self._botao(tr("Capturar página"), self._capturar)
        self.b_capturar.setObjectName("principal")
        self.b_desligar = self._botao(tr("Desligar a câmera"), self._desligou)
        self.t_camera = _texto("")
        for w in (self.t_viva, self.b_capturar, self.b_desligar, self.t_camera):
            v.addWidget(w)
        # câmera do celular
        dentro = nova("celular", v)
        self.t_qual_celular = self._titulo("")
        self.qual_celular = self._quais(self._esperar_celular)
        self.t_como = _texto("")
        self.t_celular = _texto("")
        self.b_vivo = self._botao(tr("Ver a câmera do celular ao vivo"), lambda: self._ligar(self._camera_do_celular()))
        for w in (self.t_qual_celular, self.qual_celular, self.t_como, self.t_celular, self.b_vivo):
            dentro.addWidget(w)
        # webcams
        dentro = nova("webcams", v)
        dentro.setContentsMargins(0, 6, 0, 0)
        self.b_webcams = QToolButton()
        self.b_webcams.setCheckable(True)
        self.b_webcams.setProperty("quieto", True)
        self.b_webcams.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.b_webcams.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.b_webcams.setFocusPolicy(Qt.StrongFocus)
        self.b_webcams.clicked.connect(self._situar)
        dentro.addWidget(self.b_webcams)
        self.webcams = nova("lista", dentro)
        # scanner
        v = nova("scanner")
        self.t_qual_scanner = self._titulo("")
        self.qual_scanner = self._quais(self._trocou_scanner)
        v.addWidget(self.t_qual_scanner)
        v.addWidget(self.qual_scanner)
        self.origem, self.cor, self.dpi = (DialogoImpressao._combo([]) for _ in range(3))
        self.duplex = QCheckBox(tr("Frente e verso"))
        self.rotulos_scanner = []
        for t, c in ((tr("Papel"), self.origem), (tr("Cores"), self.cor), (tr("Resolução"), self.dpi)):
            r = self._titulo(t, c)
            self.rotulos_scanner.append(r)
            v.addWidget(r)
            v.addWidget(c)
            if c is self.origem:
                v.addWidget(self.duplex)
        self.origem.currentIndexChanged.connect(self._situar)
        self.b_digitalizar = self._botao(tr("Digitalizar"), self._digitalizar)
        self.b_digitalizar.setObjectName("principal")
        v.addSpacing(4)
        v.addWidget(self.b_digitalizar)
        self.t_scanner = _texto("")
        v.addWidget(self.t_scanner)
        self._dito = ""
        self.t_sem = _texto("")
        alto.addWidget(self.t_sem)
        self.b_de_novo = self._botao(tr("Procurar de novo"), self.procurar)
        alto.addWidget(self.b_de_novo)
        alto.addStretch()
        # a página escolhida: só com páginas na lista
        self.da_pagina = QWidget()
        lado.addWidget(self.da_pagina)
        v = QVBoxLayout(self.da_pagina)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(6)
        v.addWidget(self._titulo(tr("Página escolhida")))
        h = QHBoxLayout()
        h.setSpacing(4)
        self.acoes = []
        for ic, dica, seq, fn in (("antes", tr("Mover para antes (Alt+←)"), "Alt+Left", lambda: self.lista.passo(-1)),
                                  ("depois", tr("Mover para depois (Alt+→)"), "Alt+Right", lambda: self.lista.passo(1)),
                                  ("girar_d", tr("Girar para a direita (Ctrl+R)"), "Ctrl+R", self._girar),
                                  ("lixeira", tr("Retirar da lista (Delete)"), "Delete", self.lista.retirar)):
            b = QToolButton()
            b.setIcon(tema.icone(ic))
            b.setIconSize(QSize(20, 20))
            b.setToolTip(dica)
            b.setAccessibleName(dica.split(" (")[0])
            b.clicked.connect(lambda _=False, fn=fn: fn())
            tema.atalho(self.lista, seq, fn).setContext(Qt.WidgetShortcut)
            h.addWidget(b)
            self.acoes.append(b)
        h.addStretch()
        v.addLayout(h)
        self.modo = DialogoImpressao._combo([t for _, t in MODOS])
        self.t_modo = self._titulo(tr("Aparência"), self.modo)
        self.modo.activated.connect(self._mudou_modo)
        v.addWidget(self.t_modo)
        v.addWidget(self.modo)
        self.b_cantos = QPushButton(tr("Ajustar os cantos"))
        self.b_cantos.setCheckable(True)
        self.b_cantos.toggled.connect(self._ajustar)
        v.addWidget(self.b_cantos)

    def escolha(self) -> tuple:
        """Para a lista: cada página do tamanho do papel, sem margem."""
        return "imagem", 0

    # ------------------------------------------------------------ aparelhos
    def procurar(self):
        self._desligar()
        self.procurando = True
        self.busca = aparelhos.Busca(self)
        self.exames.append(self.busca)
        self.busca.achou.connect(self._achou)
        self.busca.start()
        self._situar()

    def _achou(self, achados):
        if self._fim:
            return
        self.procurando = False
        self.celulares, cameras, self.scanners = ([a for a in achados if a.tipo == t] for t in ("celular", "camera", "scanner"))
        self.cameras = [c for c in cameras if not any(aparelhos.ao_vivo(x, [c]) for x in self.celulares)]
        self.do_celular = {x.id: c for x in self.celulares if (c := aparelhos.ao_vivo(x, cameras))}
        for c, lista in ((self.qual_celular, self.celulares), (self.qual_scanner, self.scanners)):
            antes = c.currentData()
            c.blockSignals(True)
            c.clear()
            for a in lista:
                c.addItem(a.nome, a.id)
            c.setCurrentIndex(max(0, c.findData(antes)) if lista else -1)
            c.blockSignals(False)
        self._botoes_da_galeria()
        self._refazer_botoes(self.webcams, [(c.nome, lambda c=c: self._ligar(c), tr("Ligar a câmera {0}", c.nome)) for c in self.cameras])
        self.b_webcams.setText(tr("Câmeras do computador ({0})", len(self.cameras)))
        self.b_webcams.setChecked(not any(a.responde for a in self.celulares))  # sem celular, são o que há para usar
        if self.fonte:
            self.entrar(self.fonte)

    def _botoes_da_galeria(self):
        self._refazer_botoes(self.fotos_dos_celulares, [(tr("Fotos do celular: {0}…", a.nome), lambda a=a: self._escolher_fotos(a.id), "") for a in self.celulares if a.responde])

    def _refazer_botoes(self, caixa, quais):
        while caixa.count():
            w = caixa.takeAt(0).widget()
            w.hide()
            self._velhos.append(w)  # só saem com a janela: um deles pode ser o que abriu a escolha de fotos, ainda na tela
        for t, fn, nome in quais:
            caixa.addWidget(self._botao(t, fn, nome))

    def _um(self, lista, c):
        return next((a for a in lista if a.id == c.currentData()), None)

    def _celular(self):
        return self._um(self.celulares, self.qual_celular)

    def _camera_do_celular(self):
        a = self._celular()
        return a and self.do_celular.get(a.id)

    def _scanner(self):
        return self._um(self.scanners, self.qual_scanner)

    def entrar(self, fonte):
        """Mostra a galeria, a câmera ou o scanner. Nenhuma câmera liga aqui."""
        if self._fim or self.criacao or self.passada:
            return self._situar()
        abertura = not self.fonte
        self.fonte = fonte
        self._desligar()
        self.t_camera.setText("")
        if abertura:
            self.telas.setCurrentIndex(1)
            self.b_fontes[fonte].setFocus()
        if fonte == "camera" and not self.procurando:
            self._esperar_celular()
        elif fonte == "scanner" and not self.procurando:
            self._trocou_scanner()
        self._situar()

    def _esperar_celular(self):
        """As fotos tiradas daqui em diante entram sozinhas, com ou sem uma câmera ligada."""
        self._nao_esperar()
        self.mudo = False
        a = self._celular()
        if a and self.fonte == "camera":
            self.t_celular.setText(tr("Procurando o celular…"))
            self.chegada = aparelhos.Chegada(a.id, self)
            self.chegada.chegou.connect(lambda c: self.adicionar([c]))
            self.chegada.alcance.connect(self._alcance)
            self.chegada.start()
        self._situar()

    def _alcance(self, ligado):
        if self.sender() is not self.chegada:
            return
        self.mudo = not ligado
        self.t_celular.setText(tr("Celular conectado. Esperando a foto…") if ligado else
                               tr("O celular não responde. Veja se ele está ligado, desbloqueado e na mesma rede deste computador."))
        a = self._celular()
        if ligado and a and not a.responde:  # demorou, mas respondeu: as fotos dele também servem à galeria
            self.celulares = [replace(x, responde=True) if x is a else x for x in self.celulares]
            self._botoes_da_galeria()
        if not ligado:
            self.b_webcams.setChecked(True)
        self._situar()

    def _trocou_scanner(self):
        a = self._scanner()
        if a and a.id in self.recursos:
            self._mostrar_recursos()
        elif a:
            for c in (self.origem, self.cor, self.dpi):  # as opções eram de outro aparelho
                c.blockSignals(True)
                c.clear()
                c.blockSignals(False)
            self._examinar(a.id)
        self._situar()

    def _nao_esperar(self):
        if self.chegada:
            c, self.chegada = self.chegada, None
            c.requestInterruption()
            self.exames.append(c)  # uma leitura do celular pode demorar: ela acaba sozinha

    def _desligar_camera(self):
        if self.camera:
            c, self.camera, self.viva, self.ao_vivo = self.camera, None, None, None
            aparelhos.encerrar(c)
        self._vista = (None, None)

    def _desligar(self):
        """Uma câmera ligada sem aparecer na tela não pode acontecer."""
        self._desligar_camera()
        self._nao_esperar()

    # ------------------------------------------------------------ câmera
    def _ligar(self, a):
        if not a or self.criacao:
            return
        self._desligar_camera()
        self.b_cantos.setChecked(False)
        self.t_camera.setText(tr("Ligando a câmera…"))
        self.viva, self._medida = a, None
        self.camera = aparelhos.Camera(a.id, self)
        self.camera.quadro.connect(self._chegou_quadro)
        self.camera.falhou.connect(self._sem_camera)
        self.camera.start()
        self._situar()
        self.b_desligar.setFocus()

    def _desligou(self, motivo=""):
        self._desligar_camera()
        self.t_camera.setText(motivo)
        self._situar()
        (self.b_vivo if self.b_vivo.isVisible() else self.b_webcams).setFocus()

    def _chegou_quadro(self, img):
        c = self.sender()
        if c is not self.camera or c is None:
            return
        c.livre = True
        if self.ao_vivo is None and _toda_preta(img):  # o Windows manda isto enquanto o celular não liga a câmera dele
            self.t_camera.setText(tr("Esperando a imagem. Se o celular mostrar um aviso, aceite. Veja também se a câmera não está tampada."))
            return
        self.ao_vivo = img
        self.quadro.mostrar(img)
        if self._medida != img.size():
            self._medida = img.size()
            t = tr("Encha o quadro com a folha.")
            if max(img.width(), img.height()) < 2300:  # menos de 200 pontos por polegada em um A4
                t += " " + tr("A imagem tem {0} × {1} pontos: letras pequenas podem ficar ilegíveis, e o reconhecimento de texto pode falhar. Para documentos, fotografe com o próprio celular ou use o scanner.", img.width(), img.height())
            self.t_camera.setText(t)
            self._situar()
            if self.b_desligar.hasFocus():  # dali em diante, Enter captura
                self.b_capturar.setFocus()

    def _sem_camera(self, motivo):
        if self.sender() is self.camera:
            self._desligou(motivo)

    def _capturar(self):
        if not self.camera or self.ao_vivo is None:
            return
        try:
            self.trabalho.mkdir(parents=True, exist_ok=True)
            c = self.trabalho / f"{novo_id()}.png"
            if not self.ao_vivo.save(str(c), None, 80):
                raise OSError(tr("Não foi possível gravar em {0}.", c.parent))
        except OSError as e:
            self._ficou_fora(tr("Câmera"), str(e))
            return
        self._por_foto(c, tr("Câmera"), copiada=True)

    # ------------------------------------------------------------ scanner
    def _examinar(self, id):
        self.t_scanner.setText(tr("Conectando ao scanner…"))
        if id in self._examinando:
            return
        self._examinando.add(id)
        e = aparelhos.Exame(id, self)
        e.pronto.connect(self._examinou)
        e.falhou.connect(self._sem_exame)
        self.exames.append(e)
        e.start()

    def _examinou(self, id, r):
        self.recursos[id] = r
        self._examinando.discard(id)
        a = self._scanner()
        if a and a.id == id and not self._fim:
            self._mostrar_recursos()
            self._situar()

    def _sem_exame(self, id, motivo):
        self._examinando.discard(id)
        a = self._scanner()
        if a and a.id == id and not self._fim:
            self.t_scanner.setText(motivo)
            self._situar()

    def _mostrar_recursos(self):
        r = self.recursos[self._scanner().id]
        self.t_scanner.setText("")
        for c, itens, padrao in ((self.origem, [(k, t) for k, t, tem in (("vidro", tr("No vidro"), r.vidro), ("alimentador", tr("No alimentador"), r.alimentador)) if tem], None),
                                 (self.cor, [(k, CORES[k]) for k in r.cores], None), (self.dpi, [(d, tr("{0} pontos por polegada", d)) for d in r.dpis], 300)):
            antes = c.currentData()
            c.blockSignals(True)
            c.clear()
            for k, t in itens:
                c.addItem(t, k)
            if c.findData(antes) >= 0 and antes is not None:  # quem foi à câmera e voltou não perde o que escolheu
                c.setCurrentIndex(c.findData(antes))
            elif padrao is not None and itens:
                c.setCurrentIndex(max(0, c.findData(min((k for k, _ in itens), key=lambda k: abs(k - padrao)))))
            c.blockSignals(False)

    def _digitalizar(self):
        a = self._scanner()
        if self.passada:
            self.passada.requestInterruption()
            self.t_scanner.setText(tr("Parando…"))
            self.b_digitalizar.setEnabled(False)
            return
        if a.id not in self.recursos:
            self._examinar(a.id)
            return
        if not self.preparo.fila:
            self.fora = []
        origem = self.origem.currentData() or "automatico"
        self._perda, self._dpi = self.cor.currentData() != "pb", self.dpi.currentData()
        self.passada = aparelhos.Digitalizacao(a.id, self.trabalho / f"scanner-{novo_id()}", origem, self.duplex.isChecked() and not self.duplex.isHidden(),
                                               self.cor.currentData(), self._dpi, self)
        self.passada.andou.connect(lambda n: self.t_scanner.setText(trn(n, "{0} folha digitalizada…", "{0} folhas digitalizadas…")) if self.passada else None)
        self.passada.finished.connect(self._digitalizou)
        self.t_scanner.setText(tr("Digitalizando…"))
        self._situar()
        self.passada.start()

    def _digitalizou(self):
        p, self.passada = self.passada, None
        if self._fim or not p:
            return
        for c in p.feitas:
            try:
                n = quadros(c)
            except Exception as e:
                self._ficou_fora(tr("Scanner"), _motivo(e))
                continue
            for k in range(n):
                self._pedir(self._pagina_vazia(tr("Scanner")), self.preparo.folha_do_scanner(c, k, self._dpi, self._perda))
        t = p.erro or (tr("Digitalização interrompida.") if p.parada else "" if p.feitas else tr("O scanner não enviou nenhuma página."))
        self.t_scanner.setText(f"{t} {tr('As folhas já digitalizadas estão na lista.')}" if t and p.feitas else t)
        self._situar()

    # ------------------------------------------------------------ páginas
    @staticmethod
    def _pagina_vazia(rotulo, modo="clarear") -> Pagina:
        return Pagina(Path(), 0, 1, (1, 1), None, 0, QImage(), rotulo=rotulo, modo=modo)

    def _escolher_fotos(self, pasta):
        nomes, _ = QFileDialog.getOpenFileNames(self, tr("Escolher fotos"), pasta, FILTRO)
        self.adicionar(em_ordem(nomes))

    def dragEnterEvent(self, e):
        if not self.criacao and any(u.isLocalFile() for u in e.mimeData().urls()):
            Mesa._aceitar(e)

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, e):
        self.adicionar(em_ordem([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]))
        Mesa._aceitar(e)

    def adicionar(self, caminhos):
        if self.criacao or self._fim:
            return
        if caminhos and not self.fonte:
            self.entrar("galeria")
        for c in caminhos:
            self._por_foto(c, Path(c).name)

    def _por_foto(self, caminho, rotulo, copiada=False):
        if not self.preparo.fila:
            self.fora = []
        pag = self._pagina_vazia(rotulo, MODOS[max(0, self.modo.currentIndex())][0] if not self.modo.isHidden() else "clarear")
        if copiada:
            pag.original = Path(caminho)
        self._pedir(pag, self.preparo.foto(caminho, None, pag.modo))

    def _pedir(self, pag, tarefa):
        self.trabalho.mkdir(parents=True, exist_ok=True)
        pag.vez += 1
        self.preparo.fila.append((pag, pag.vez, tarefa))
        if not self.preparo.isRunning():
            self.preparo.start()
        self._situar()

    def _refazer(self, pag):
        self._pedir(pag, self.preparo.foto(pag.original, pag.cantos, pag.modo))

    def _pronta(self, pag, r, vez):
        if self._fim:
            return
        f, original, cantos, achou = r
        if vez != pag.vez:  # a pessoa já pediu outra coisa
            f.caminho.unlink(missing_ok=True)
            return
        nova = not pag.caminho.name
        if not nova:
            pag.caminho.unlink(missing_ok=True)
        pag.caminho, pag.pontos, pag.dpi, pag.mini, pag.original = f.caminho, f.pontos, f.dpi, f.mini, original
        if nova or pag.cantos is None:
            pag.cantos, pag.achou = cantos, achou
        self._vista = (None, None)
        if nova:
            self.lista.por(pag)
            self.lista.clearSelection()
            self.lista.setCurrentRow(self.lista.count() - 1)
            self.lista.scrollToBottom()
        self.lista.viewport().update()
        self._escolheu()

    def _sem_pagina(self, pag, motivo):
        self._ficou_fora(pag.rotulo, motivo)

    def _ficou_fora(self, nome, motivo):
        self.fora.append((nome, motivo))
        self._situar()

    def _preparou(self):
        if self.preparo.fila and not self._fim:
            self.preparo.start()
        self._situar()

    def _escolhida(self) -> Pagina | None:
        ls = self.lista.linhas()
        return self.lista.item(ls[0]).data(Qt.UserRole) if len(ls) == 1 else None

    def _escolheu(self):
        if (p := self._escolhida()) and p.original:
            self.modo.setCurrentIndex([k for k, _ in MODOS].index(p.modo))
        self._situar()

    def _girar(self):
        for i in self.lista.selectedItems():
            f = i.data(Qt.UserRole)
            f.giro = (f.giro + 90) % 360
        self._vista = (None, None)
        self.lista.viewport().update()
        self._situar()

    def _mudou_modo(self, k):
        for i in self.lista.selectedItems():
            p = i.data(Qt.UserRole)
            if p.original and p.modo != MODOS[k][0]:
                p.modo = MODOS[k][0]
                self._refazer(p)

    def _ajustar(self, sim):
        self._vista = (None, None)
        self._situar()
        if sim:
            self.quadro.setFocus()

    def _cantos(self, cantos):
        p = self._escolhida()
        if p and p.original:
            p.cantos, p.achou = cantos, True
            self._refazer(p)

    # ------------------------------------------------------------ a tela
    def _mostrar(self):
        """O meio da janela. A câmera ligada tem a vez."""
        if self.camera:
            if self.ao_vivo is None:
                self.quadro.mostrar(None, vazio=self.t_camera.text())
            return
        p = self._escolhida()
        ajuste = bool(p and p.original and self.b_cantos.isChecked())
        chave = (p, ajuste)
        if p and self._vista != chave:
            try:
                img = _ler(p.original if ajuste else p.caminho)
                if max(img.width(), img.height()) > VISTA:
                    img = img.scaled(VISTA, VISTA, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                if p.giro and not ajuste:
                    img = img.transformed(QTransform().rotate(p.giro))
            except Exception as e:
                self.quadro.mostrar(None, vazio=_motivo(e))
                return
            self._vista = chave
            self.quadro.mostrar(img, p.cantos if ajuste else None)
        elif not p:
            self._vista = (None, None)
            n = len(self.lista.linhas())
            self.quadro.mostrar(None, vazio=trn(n, "{0} página escolhida", "{0} páginas escolhidas") if n else tr("Escolha uma página na lista.") if self.lista.count() else
                                tr("Preparando a página…") if self.preparo.fila else self._convite())

    def _convite(self) -> str:
        if self.fonte == "galeria":
            return tr("As fotos escolhidas aparecem aqui.")
        if self.fonte == "camera" and self.celulares and not self.mudo:
            return tr("A foto tirada com o celular aparece aqui.")
        if self.fonte == "scanner" and self.scanners:
            return tr("Coloque a folha no scanner e clique em “Digitalizar”.")
        return tr("Nenhuma página ainda.")

    def _situar_fonte(self, criando):
        """O que a coluna da direita mostra para a galeria, a câmera ou o scanner."""
        f, livre = self.fonte, not self.procurando
        a, s = self._celular(), self._scanner()
        for k, b in self.b_fontes.items():
            b.setChecked(k == f)
            b.setEnabled(not criando and not self.passada)
        self.b_procurar.setEnabled(livre and not self.passada and not self.camera and not criando)
        self.t_busca.setVisible(not livre and len(aparelhos.FONTES) > 1)
        mostra = {"galeria": f == "galeria", "camera": f == "camera" and livre, "celular": not self.camera, "webcams": bool(self.cameras) and not self.camera,
                  "lista": self.b_webcams.isChecked(), "scanner": f == "scanner" and livre and bool(s)}
        for k, w in self.paineis.items():
            w.setVisible(mostra[k])
            w.setEnabled(not criando)
        for w in (self.t_viva, self.b_capturar, self.b_desligar):
            w.setVisible(bool(self.camera))
        do_celular = self.viva and self.viva is self._camera_do_celular()
        self.t_viva.setText(tr("Câmera do celular: {0}", a.nome) if do_celular else self.viva.nome if self.viva else "")
        self.t_camera.setVisible(bool(self.t_camera.text()))
        varios = len(self.celulares) > 1
        self.t_qual_celular.setText(tr("Câmera do celular") if not a or varios else tr("Câmera do celular: {0}", a.nome))
        self.qual_celular.setVisible(varios)
        self.qual_celular.setAccessibleName(tr("Câmera do celular"))
        self.t_como.setVisible(not self.mudo)
        self.t_como.setText(tr("Fotografe a folha com a câmera do celular. A foto aparece aqui em alguns segundos.") if a else
                            tr("Nenhum celular vinculado. No Windows 11, vincule um Android em Configurações, Bluetooth e dispositivos, Dispositivos móveis, e ligue a opção de mostrá-lo no Explorador de Arquivos. No iPhone, passe as fotos para o computador e use a Galeria."))
        self.t_celular.setVisible(bool(a))
        self.b_vivo.setVisible(bool(self._camera_do_celular()))
        self.b_webcams.setIcon(tema.icone("seta_baixo" if self.b_webcams.isChecked() else "depois"))
        self.t_qual_scanner.setText(tr("Scanner") if len(self.scanners) > 1 else s.nome if s else "")
        self.qual_scanner.setVisible(len(self.scanners) > 1)
        self.qual_scanner.setAccessibleName(tr("Scanner"))
        self.qual_scanner.setEnabled(not self.passada)
        self.t_sem.setText(tr("Nenhum scanner encontrado. Ligue o aparelho e confira se o programa do fabricante está instalado."))
        self.t_sem.setVisible(f == "scanner" and livre and not s)
        dito = self.t_scanner.text() if mostra["scanner"] else self.t_camera.text() if mostra["camera"] else ""
        if dito != self._dito:  # em uma janela baixa, o aviso do aparelho pode estar fora da vista
            self._dito = dito
            if dito:
                QTimer.singleShot(0, self, lambda w=self.t_scanner if mostra["scanner"] else self.t_camera: self.rolagem.ensureWidgetVisible(w, 0, 4))
        self.b_de_novo.setVisible(livre and (f == "scanner" and not s or f == "camera" and not a and not self.cameras))

    def _situar(self, *_):
        if self._fim:
            return
        ls, n, criando, preparando = self.lista.linhas(), self.lista.count(), bool(self.criacao), bool(self.preparo.fila)
        foco = self.focusWidget()
        for b, pode in zip(self.acoes, (ls and ls != [*range(len(ls))], ls and ls != [*range(n - len(ls), n)], ls, ls)):
            b.setEnabled(bool(pode) and not criando)
        if foco in self.acoes and not foco.isEnabled():
            self.lista.setFocus()
        a, p = self._scanner(), self._escolhida()
        fotos = [x for i in self.lista.selectedItems() if (x := i.data(Qt.UserRole)).original]
        for w in (self.t_modo, self.modo):
            w.setEnabled(bool(fotos) and not criando)
        self.b_cantos.setText(tr("Concluir o ajuste") if self.b_cantos.isChecked() else tr("Ajustar os cantos"))
        self._situar_fonte(criando)
        for b in (self.b_digitalizar, self.b_capturar):  # um botão em destaque por vez: com páginas na lista, é o de criar o PDF
            if b.objectName() != (nome := "" if n else "principal"):
                b.setObjectName(nome)
                b.style().unpolish(b)
                b.style().polish(b)
        self.b_cantos.setEnabled(bool(p and p.original) and not criando and not self.camera)
        self.b_capturar.setEnabled(bool(self.camera) and self.ao_vivo is not None and not criando)
        if a:
            r = self.recursos.get(a.id)
            for w, c in zip(self.rotulos_scanner, (self.origem, self.cor, self.dpi)):
                w.setVisible(c.count() > 1)  # sem o que escolher, a pergunta só ocuparia espaço
                c.setVisible(c.count() > 1)
                c.setEnabled(not self.passada)
            self.duplex.setVisible(bool(r and r.duplex and self.origem.currentData() == "alimentador"))
            self.duplex.setEnabled(not self.passada)
            self.b_digitalizar.setText(tr("Parar") if self.passada else tr("Digitalizar") if r else tr("Tentar de novo"))
            self.b_digitalizar.setEnabled(not criando and (bool(r) or self.t_scanner.text() != tr("Conectando ao scanner…")))
        self.lista.setEnabled(not criando)
        for w in (self.c_ocr, self.b_criar):
            w.setVisible(bool(self.fonte))
        self.b_criar.setEnabled(n > 0 and not preparando and not criando and not self.passada)
        self.barra.setVisible(preparando or criando or bool(self.passada))
        if not criando:
            self.barra.setRange(0, 0)
        self.lista.viewport().update()
        self.aviso.setText(fora_do_pdf(self.fora))
        self.aviso.setVisible(bool(self.fora))
        nota = ""
        if p and not self.camera:
            if self.b_cantos.isChecked() and p.original:
                nota = tr("Arraste os quatro cantos até os da folha.")
            elif not p.achou:
                nota = tr("O contorno da folha não foi achado, e a foto entrou inteira. Use “Ajustar os cantos” para cortar.")
        self.nota_pagina.setText(nota)
        self.nota_pagina.setVisible(bool(nota))
        self.da_pagina.setVisible(n > 0)
        self._mostrar()

    # ------------------------------------------------------------ criar
    def _criar(self):
        self._desligar()
        self.nome = f"{tr('Digitalização')} {datetime.now():%Y-%m-%d %Hh%M}.pdf"
        self.pasta = self.raiz / novo_id()
        try:
            self.pasta.mkdir(parents=True)
        except OSError as e:
            self._deu_errado(str(e))
            self.entrar(self.fonte)  # volta a esperar as fotos do celular
            return
        fotos = self.lista.fotos()
        self.criacao = Criacao(fotos, self.pasta / "base.pdf", "imagem", 0, self)
        self.criacao.andou.connect(self.barra.setValue)
        self.criacao.finished.connect(self._criou)
        self.parou = False
        self.barra.setRange(0, len(fotos))
        self._situar()
        self.criacao.start()

    def _criou(self):
        c, self.criacao = self.criacao, None
        if self.parou:
            self._descartar()
        elif c.erro or c.fora or not (self.pasta / "base.pdf").exists():  # uma página que falta não pode passar despercebida
            self._descartar()
            self._deu_errado(c.erro or fora_do_pdf(c.fora))
        else:
            self.reconhecer = self.c_ocr.isChecked()
            self.accept()
            return
        self.entrar(self.fonte)

    def _deu_errado(self, motivo):
        QMessageBox.warning(self, self.windowTitle(), sem_formato(tr("Não foi possível criar o PDF.\n{0}", motivo)))

    def _descartar(self):
        shutil.rmtree(self.pasta, ignore_errors=True)
        self.pasta = None

    def reject(self):
        """Parar o que está em andamento vem antes de fechar, e páginas prontas não se perdem sem perguntar."""
        if self.criacao:
            self.parou = True
            self.criacao.requestInterruption()
        elif self.passada and not self.passada.isInterruptionRequested():
            self._digitalizar()
        elif not self.lista.count() or self._pode_descartar():
            if self.passada:  # já se pediu para parar, e o scanner não responde
                p, self.passada = self.passada, None
                aparelhos.encerrar(p, espera=100)
            super().reject()

    def _pode_descartar(self) -> bool:
        n = self.lista.count()
        m = QMessageBox(QMessageBox.Question, self.windowTitle(), trn(n, "Descartar a página digitalizada?", "Descartar as {0} páginas digitalizadas?"), parent=self)
        m.setInformativeText(tr("O PDF ainda não foi criado."))
        s = m.addButton(tr("Descartar"), QMessageBox.DestructiveRole)
        volta = m.addButton(tr("Voltar"), QMessageBox.RejectRole)
        m.setDefaultButton(volta)
        m.setEscapeButton(volta)
        m.exec()
        return m.clickedButton() is s

    def done(self, r):
        self._fim = True
        self._desligar()
        aparelhos.encerrar(self.preparo, self.busca, *self.exames)
        shutil.rmtree(self.trabalho, ignore_errors=True)
        super().done(r)
