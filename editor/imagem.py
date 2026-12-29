"""Janela de edição de imagem, aberta antes de a imagem entrar na página."""
from __future__ import annotations

import math
import threading
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QImage, QImageIOHandler, QPainter, QPainterPath, QPen,
                           QPixmap, QTransform)
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea, QSlider,
                               QToolButton, QVBoxLayout, QWidget)

from . import recorte, tema
from .idioma import tr
from .pecas import Dialogo
from .pintura import caminho_forma, leitor_de_imagem
from .tardio import np

FILTRO = tr("Imagens (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff)")
CAIXAS = [("retangulo", tr("Retângulo")), ("arredondado", tr("Cantos arredondados")), ("elipse", tr("Elipse")),
          ("triangulo", tr("Triângulo")), ("losango", tr("Losango")), ("estrela", tr("Estrela"))]


def sem_dados(b: bytes) -> bytes:
    """A mesma imagem, sem o que ela conta de quem a fez: local, data, câmera, miniatura e comentários.

    Os pixels não são refeitos. Ficam só os blocos que mudam a aparência, como o perfil de cor.
    ValueError se o arquivo não seguir o formato."""
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        saida, i = [b[:8]], 8
        while i + 12 <= len(b):
            fim = i + 12 + int.from_bytes(b[i:i + 4], "big")
            tipo = b[i + 4:i + 8]
            if fim > len(b):
                break
            if tipo not in (b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"):
                saida.append(b[i:fim])
            if tipo == b"IEND":
                return b"".join(saida)
            i = fim
        raise ValueError("PNG incompleto")
    if b[:2] != b"\xff\xd8":
        raise ValueError("Formato desconhecido")
    saida, i = [b[:2]], 2
    while i + 4 <= len(b):
        if b[i] != 0xFF:
            raise ValueError("JPEG fora do formato")
        m = b[i + 1]
        if m == 0xFF:  # enchimento
            i += 1
            continue
        if m == 0xD9:
            return b"".join(saida) + b"\xff\xd9"
        fim = i + 2 + int.from_bytes(b[i + 2:i + 4], "big")
        if m == 0xDA:  # os pontos da imagem vão até a próxima marca de verdade
            while True:
                fim = b.find(b"\xff", fim)
                if fim < 0 or fim + 1 >= len(b):
                    raise ValueError("JPEG incompleto")
                if b[fim + 1] != 0 and not 0xD0 <= b[fim + 1] <= 0xD7:
                    break
                fim += 2
        corpo = b[i + 4:fim]
        if not (0xE0 <= m <= 0xEF or m == 0xFE) or m == 0xE2 and corpo.startswith(b"ICC_PROFILE"):
            saida.append(b[i:fim])
        elif m == 0xE0 and corpo.startswith(b"JFIF") and len(corpo) >= 12:  # sem a miniatura, que pode mostrar a foto antes de um recorte
            saida.append(b"\xff\xe0\x00\x10" + corpo[:12] + b"\0\0")
        elif m == 0xEE and corpo.startswith(b"Adobe") and len(corpo) >= 12:  # como as cores foram guardadas
            saida.append(b"\xff\xee\x00\x0e" + corpo[:12])
        i = fim
    if b[i:i + 2] == b"\xff\xd9":
        return b"".join(saida) + b"\xff\xd9"
    raise ValueError("JPEG incompleto")


def ler_imagem(caminho) -> tuple[QImage, bytes | None, str]:
    """(imagem, bytes originais se puderem ser usados direto, extensão)"""
    r = leitor_de_imagem(caminho)
    r.setAutoTransform(True)
    fmt = bytes(r.format()).decode().lower()
    girada = r.transformation() != QImageIOHandler.TransformationNone
    img = r.read()
    if img.isNull():
        raise ValueError(tr("Não foi possível abrir a imagem."))
    if fmt in ("jpeg", "jpg", "png") and not girada:
        try:
            return img, sem_dados(Path(caminho).read_bytes()), "jpg" if fmt.startswith("jp") else "png"
        except ValueError:
            pass  # fora do padrão: a imagem é gravada de novo
    return img, None, "png"


def codificar(img: QImage) -> tuple[bytes, str]:
    """PNG em geral; JPEG de alta qualidade para fotos opacas grandes."""
    def como(fmt, q=-1):
        b = QBuffer()
        b.open(QIODevice.WriteOnly)
        img.save(b, fmt, q)
        return bytes(b.data())
    png = sem_dados(como("PNG"))  # o Qt leva junto os textos que vieram no arquivo aberto
    if len(png) > 1_500_000 and not tem_transparencia(img):
        return sem_dados(como("JPG", 95)), "jpg"
    return png, "png"


def _alfa(img: QImage) -> np.ndarray:
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
    return a[:, 3: img.width() * 4: 4]


def tem_transparencia(img: QImage) -> bool:
    if not img.hasAlphaChannel():
        return False
    return bool((_alfa(img.convertToFormat(QImage.Format_ARGB32)) < 255).any())


def ajustar_tons(img: QImage, brilho: int, contraste: int) -> QImage:
    if not brilho and not contraste:
        return img
    img = img.convertToFormat(QImage.Format_ARGB32).copy()
    a = np.frombuffer(img.bits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, : img.width() * 4]
    a = a.reshape(img.height(), img.width(), 4)
    k = (100 + contraste) / 100 if contraste < 0 else 1 + contraste / 50
    tabela = np.clip((np.arange(256) - 128) * k + 128 + brilho * 1.28, 0, 255).astype(np.uint8)
    a[:, :, :3] = tabela[a[:, :, :3]]
    return img


class Tela(QWidget):
    """Mostra a imagem e recebe os recortes. A imagem-base não é destruída: o recorte é uma máscara."""
    mudou = Signal()
    clicou = Signal(QPointF, bool)  # escolha de elemento: ponto e se é para marcar

    def __init__(self, img: QImage):
        super().__init__()
        self.setMinimumSize(520, 420)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.modo = "retangulo"
        self.pincel = 24
        self.brilho = self.contraste = 0
        self.comecar(img)

    def comecar(self, img: QImage):
        base = img.convertToFormat(QImage.Format_ARGB32)
        self.base = base
        self.mascara = self._cheia(base.size())
        self._antes, self._depois = [], []
        self.limpar()
        self._refazer_vista()
        self.escala = None
        self.mudou.emit()
        self.update()

    @staticmethod
    def _cheia(tam: QSize) -> QImage:
        m = QImage(tam, QImage.Format_ARGB32_Premultiplied)
        m.fill(Qt.white)
        return m

    def limpar(self):
        self.caixa: QRectF | None = None
        self.pontos: list[QPointF] = []
        self.fechado = False
        self._arraste = None
        self.elementos: list[dict] = []  # {"pontos": [...], "m": máscara}
        self.marca: np.ndarray | None = None
        self._veu = None
        self.update()

    # ------------------------------------------------------------ histórico
    def _guardar(self):
        self._antes.append((self.base, self.mascara.copy()))
        del self._antes[:-25]
        self._depois.clear()

    def _trocar(self, de, para):
        if de:
            para.append((self.base, self.mascara))
            self.base, self.mascara = de.pop()
            self.limpar()
            self._refazer_vista()
            self.mudou.emit()

    def desfazer(self):
        self._trocar(self._antes, self._depois)

    def refazer(self):
        self._trocar(self._depois, self._antes)

    # ------------------------------------------------------------ resultado
    def _refazer_vista(self):
        img = ajustar_tons(self.base, self.brilho, self.contraste).convertToFormat(QImage.Format_ARGB32_Premultiplied)
        p = QPainter(img)
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        p.drawImage(0, 0, self.mascara)
        p.end()
        self.vista = img
        self._pm = QPixmap.fromImage(img)
        self.update()

    def resultado(self) -> QImage:
        """Imagem final, aparada até onde há conteúdo."""
        img = self.vista.convertToFormat(QImage.Format_ARGB32)
        a = _alfa(img) > 4
        lin, col = np.flatnonzero(a.any(1)), np.flatnonzero(a.any(0))
        if not len(lin):
            return QImage()
        img = img.copy(int(col[0]), int(lin[0]), int(col[-1] - col[0] + 1), int(lin[-1] - lin[0] + 1))
        return img if tem_transparencia(img) else img.convertToFormat(QImage.Format_RGB32)

    def caminho(self) -> QPainterPath | None:
        if self.caixa and self.caixa.width() > 1 and self.caixa.height() > 1:
            return caminho_forma(self.modo, self.caixa)
        if self.fechado and len(self.pontos) > 2:
            p = QPainterPath(self.pontos[0])
            for q in self.pontos[1:]:
                p.lineTo(q)
            p.closeSubpath()
            return p
        return None

    # ------------------------------------------------------------ elementos
    def marcar(self, elementos: list[dict]):
        self.elementos = elementos
        self.marca = self._veu = None
        if elementos:
            self.marca = np.maximum.reduce([e["m"] for e in elementos])
        self.mudou.emit()
        self.update()

    def tem_area(self) -> bool:
        return self.marca is not None or self.caminho() is not None

    def _sombra(self) -> QPixmap:
        """Escurece o que está fora da marca e contorna o elemento."""
        if self._veu is None:
            b = self.marca > 127
            h, w = b.shape
            v = np.zeros((h, w, 4), np.uint8)
            v[..., 3] = (255 - self.marca.astype(np.uint16)) * 120 // 255
            n = max(1, round(1.3 / (self.escala or 1)))
            miolo = b.copy()
            miolo[n:] &= b[:-n]
            miolo[:-n] &= b[n:]
            miolo[:, n:] &= b[:, :-n]
            miolo[:, :-n] &= b[:, n:]
            v[b & ~miolo] = (42, 101, 169, 255)  # contorno castanho, em BGRA
            self._veu = QPixmap.fromImage(QImage(v.tobytes(), w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy())
        return self._veu

    def aplicar_mascara(self, a: np.ndarray, dentro=True):
        """Mantém (ou retira) o que `a` marca, somando aos recortes já feitos."""
        self._guardar()
        a = np.ascontiguousarray(a)
        h, w = a.shape
        corte = QImage(a.tobytes(), w, h, w, QImage.Format_Alpha8).convertToFormat(QImage.Format_ARGB32_Premultiplied)
        m = self.mascara.copy()
        p = QPainter(m)
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn if dentro else QPainter.CompositionMode_DestinationOut)
        p.drawImage(0, 0, corte)
        p.end()
        self.mascara = m
        self.limpar()
        self._refazer_vista()
        self.mudou.emit()

    def recortar(self, dentro=True):
        if self.marca is not None:
            self.aplicar_mascara(self.marca, dentro)
            return
        c = self.caminho()
        if not c:
            return
        self._guardar()
        m = self.mascara.copy()
        p = QPainter(m)
        p.setRenderHint(QPainter.Antialiasing)
        if dentro:
            corte = QImage(m.size(), m.format())
            corte.fill(Qt.transparent)
            q = QPainter(corte)
            q.setRenderHint(QPainter.Antialiasing)
            q.fillPath(c, Qt.white)
            q.end()
            p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            p.drawImage(0, 0, corte)
        else:
            p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
            p.fillPath(c, Qt.black)
        p.end()
        self.mascara = m
        self.limpar()
        self._refazer_vista()
        self.mudou.emit()

    def transformar(self, t: QTransform):
        self._guardar()
        self.base, self.mascara = self.base.transformed(t), self.mascara.transformed(t)
        self.limpar()
        self.escala = None
        self._refazer_vista()
        self.mudou.emit()

    def tons(self, brilho, contraste):
        self.brilho, self.contraste = brilho, contraste
        self._refazer_vista()

    # ------------------------------------------------------------ vista
    def _enquadrar(self):
        w, h = self.base.width(), self.base.height()
        self.escala = min((self.width() - 40) / w, (self.height() - 40) / h, 6)
        self.origem = QPointF((self.width() - w * self.escala) / 2, (self.height() - h * self.escala) / 2)

    def resizeEvent(self, e):
        self.escala = None

    def _img(self, pos) -> QPointF:
        return (QPointF(pos) - self.origem) / self.escala

    def wheelEvent(self, e):
        if self.escala is None:
            self._enquadrar()
        antes = self._img(e.position())
        self.escala = max(.02, min(40, self.escala * 1.0015 ** e.angleDelta().y()))
        self.origem = e.position() - antes * self.escala
        self.update()

    def paintEvent(self, _):
        if self.escala is None:
            self._enquadrar()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(tema.C["fundo"]))
        p.translate(self.origem)
        p.scale(self.escala, self.escala)
        area = QRectF(0, 0, self.base.width(), self.base.height())
        p.save()
        p.setClipRect(area)
        p.scale(1 / self.escala, 1 / self.escala)
        p.fillRect(QRectF(0, 0, area.width() * self.escala, area.height() * self.escala), Qt.white)
        p.fillRect(QRectF(0, 0, area.width() * self.escala, area.height() * self.escala), tema.xadrez())
        p.restore()
        p.setRenderHint(QPainter.SmoothPixmapTransform, self.escala < 3)
        p.drawPixmap(0, 0, self._pm)
        p.setRenderHint(QPainter.Antialiasing)
        k = 1 / self.escala
        if self.marca is not None:
            p.drawPixmap(0, 0, self._sombra())
        c = self.caminho()
        if c:
            fora = QPainterPath()
            fora.addRect(area)
            p.fillPath(fora.subtracted(c), QColor(0, 0, 0, 110))
        aberto = c
        if not c and self.pontos:
            aberto = QPainterPath(self.pontos[0])
            for q in self.pontos[1:]:
                aberto.lineTo(q)
            if self.modo == "laco" and self._mouse is not None:
                aberto.lineTo(self._mouse)
        if aberto:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(Qt.white, 2.4 * k))
            p.drawPath(aberto)
            p.setPen(QPen(QColor(tema.ORELHA), 1.4 * k, Qt.DashLine))
            p.drawPath(aberto)
        p.setPen(QPen(QColor(tema.ORELHA), 1.3 * k))
        p.setBrush(Qt.white)
        if self.caixa and not self._arraste:
            for q in self._alcas().values():
                p.drawRect(QRectF(q.x() - 4 * k, q.y() - 4 * k, 8 * k, 8 * k))
        if self.modo == "laco" and not self.fechado:
            for q in self.pontos:
                p.drawEllipse(q, 3.5 * k, 3.5 * k)
        if self.modo in ("apagar", "restaurar") and self._mouse is not None and self.underMouse():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(Qt.black, k))
            p.drawEllipse(self._mouse, self.pincel / 2, self.pincel / 2)
            p.setPen(QPen(Qt.white, k))
            p.drawEllipse(self._mouse, self.pincel / 2 + k, self.pincel / 2 + k)

    # ------------------------------------------------------------ mouse
    _mouse = None

    def _alcas(self) -> dict:
        r = self.caixa
        c = r.center()
        return {"nw": r.topLeft(), "n": QPointF(c.x(), r.top()), "ne": r.topRight(), "e": QPointF(r.right(), c.y()),
                "se": r.bottomRight(), "s": QPointF(c.x(), r.bottom()), "sw": r.bottomLeft(), "w": QPointF(r.left(), c.y())}

    def _limitar(self, q: QPointF) -> QPointF:
        return QPointF(max(0, min(self.base.width(), q.x())), max(0, min(self.base.height(), q.y())))

    def mousePressEvent(self, e):
        q = self._img(e.position())
        if e.button() == Qt.MiddleButton:
            self._arraste = ("pan", e.position(), self.origem)
            return
        if self.modo == "elemento":
            if QRectF(self.base.rect()).contains(q) and e.button() in (Qt.LeftButton, Qt.RightButton):
                self.clicou.emit(q, e.button() == Qt.LeftButton)
            return
        if e.button() != Qt.LeftButton:
            return
        if self.modo in ("apagar", "restaurar"):
            self._guardar()
            self._arraste = ("pincel", q)
            self._pincelar(q, q)
        elif self.modo == "desenho":
            self.limpar()
            self.pontos = [self._limitar(q)]
            self._arraste = ("desenho",)
        elif self.modo == "laco":
            if self.fechado:
                self.limpar()
            if len(self.pontos) > 2 and self._dist(q, self.pontos[0]) < 10 / self.escala:
                self._fechar()
            else:
                self.pontos.append(self._limitar(q))
        else:
            if self.caixa:
                for nome, a in self._alcas().items():
                    if self._dist(a, q) < 9 / self.escala:
                        self._arraste = ("dim", nome, QRectF(self.caixa))
                        return
                if self.caixa.contains(q):
                    self._arraste = ("mover", q, QRectF(self.caixa))
                    return
            self.caixa = None
            self._arraste = ("caixa", self._limitar(q))
        self.update()

    @staticmethod
    def _dist(a, b):
        return math.hypot(a.x() - b.x(), a.y() - b.y())

    def _fechar(self):
        self.fechado = len(self.pontos) > 2
        self.mudou.emit()
        self.update()

    def mouseMoveEvent(self, e):
        if self.escala is None:
            return
        q = self._mouse = self._img(e.position())
        a = self._arraste
        if a:
            reto = bool(e.modifiers() & Qt.ShiftModifier)
            if a[0] == "pan":
                self.origem = a[2] + e.position() - a[1]
            elif a[0] == "pincel":
                self._pincelar(a[1], q)
                self._arraste = ("pincel", q)
            elif a[0] == "desenho":
                q = self._limitar(q)
                if self._dist(q, self.pontos[-1]) > 1.5 / self.escala:
                    self.pontos.append(q)
            elif a[0] == "caixa":
                r = QRectF(a[1], self._limitar(q))
                if reto:
                    m = min(abs(r.width()), abs(r.height()))
                    r.setWidth(math.copysign(m, r.width()))
                    r.setHeight(math.copysign(m, r.height()))
                self.caixa = r.normalized()
            elif a[0] == "mover":
                r = a[2].translated(q - a[1])
                r.moveLeft(max(0, min(self.base.width() - r.width(), r.left())))
                r.moveTop(max(0, min(self.base.height() - r.height(), r.top())))
                self.caixa = r
            elif a[0] == "dim":
                r, q = QRectF(a[2]), self._limitar(q)
                if "w" in a[1]:
                    r.setLeft(min(q.x(), r.right() - 2))
                if "e" in a[1]:
                    r.setRight(max(q.x(), r.left() + 2))
                if "n" in a[1]:
                    r.setTop(min(q.y(), r.bottom() - 2))
                if "s" in a[1]:
                    r.setBottom(max(q.y(), r.top() + 2))
                self.caixa = r
        self.update()

    def mouseReleaseEvent(self, _):
        a, self._arraste = self._arraste, None
        if a and a[0] == "desenho":
            self._fechar()
        elif a and a[0] == "pincel":
            self._refazer_vista()
        self.mudou.emit()
        self.update()

    def mouseDoubleClickEvent(self, _):
        if self.modo == "laco" and not self.fechado:
            self._fechar()

    def leaveEvent(self, _):
        self._mouse = None
        self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and (self.caixa or self.pontos or self.marca is not None):
            self.limpar()
            self.mudou.emit()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.modo == "laco" and self.pontos and not self.fechado:
            self._fechar()
        elif e.key() == Qt.Key_Backspace and self.modo == "laco" and self.pontos and not self.fechado:
            self.pontos.pop()
            self.update()
        elif e.key() == Qt.Key_Delete and self.tem_area():
            self.recortar(False)
        else:
            super().keyPressEvent(e)

    def _pincelar(self, a, b):
        caneta = QPen(Qt.white, self.pincel, Qt.SolidLine, Qt.RoundCap)
        p = QPainter(self.mascara)
        p.setRenderHint(QPainter.Antialiasing)
        if self.modo == "apagar":
            p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
        p.setPen(caneta)
        p.drawLine(a, b + QPointF(.01, 0))
        p.end()
        # atualização local: redesenha só a faixa do pincel
        r = QRectF(a, b).normalized().adjusted(-self.pincel, -self.pincel, self.pincel, self.pincel).toAlignedRect()
        r = r.intersected(self.base.rect())
        if r.isEmpty():
            return
        trecho = ajustar_tons(self.base.copy(r), self.brilho, self.contraste).convertToFormat(
            QImage.Format_ARGB32_Premultiplied)
        q = QPainter(trecho)
        q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        q.drawImage(0, 0, self.mascara.copy(r))
        q.end()
        for alvo in (self.vista, self._pm):
            q = QPainter(alvo)
            q.setCompositionMode(QPainter.CompositionMode_Source)
            q.drawImage(r.topLeft(), trecho)
            q.end()


class EditorImagem(Dialogo):
    terminou = Signal(int, object, str)  # tarefa, resultado, erro

    def __init__(self, img: QImage, pai=None, original: QImage | None = None, editando=False):
        super().__init__(pai)
        self.setWindowTitle(tr("Editar imagem"))
        livre = self.screen().availableGeometry()
        self.resize(min(1040, livre.width() - 60), min(820, livre.height() - 60))
        self.original = original or img
        self.entrada = img
        self.tocada = False
        self.tela = Tela(img)
        raiz = QHBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)
        lado = QWidget()
        lado.setObjectName("lateral")
        lado.setFixedWidth(278)
        coluna = QVBoxLayout(lado)
        coluna.setContentsMargins(0, 0, 0, 0)
        coluna.setSpacing(0)
        rolo = QScrollArea()  # em telas baixas, as ferramentas rolam e os botões finais ficam à vista
        rolo.setWidgetResizable(True)
        rolo.setFrameShape(QScrollArea.NoFrame)
        rolo.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        miolo = QWidget()
        miolo.setObjectName("lateral")
        miolo.setStyleSheet("#lateral { border: none; }")
        rolo.setWidget(miolo)
        pe = QWidget()
        coluna.addWidget(rolo, 1)
        coluna.addWidget(pe)
        v = QVBoxLayout(miolo)
        v.setContentsMargins(16, 14, 14, 8)
        v.setSpacing(8)
        raiz.addWidget(lado)
        raiz.addWidget(self.tela, 1)
        self.grupo = QButtonGroup(self)

        def titulo(t):
            r = QLabel(t)
            r.setObjectName("titulo")
            v.addWidget(r)

        def fileira(itens):
            h = QHBoxLayout()
            h.setSpacing(4)
            for icone, dica, fn in itens:
                b = QToolButton()
                b.setIcon(tema.icone(icone))
                b.setIconSize(QSize(20, 20))
                b.setToolTip(dica)
                if isinstance(fn, str):
                    b.setCheckable(True)
                    b.setChecked(fn == "retangulo")
                    self.grupo.addButton(b)
                    b.clicked.connect(lambda _=False, m=fn: self._modo(m))
                else:
                    b.clicked.connect(lambda _=False, f=fn: f())
                h.addWidget(b)
            h.addStretch()
            v.addLayout(h)
            return h

        titulo(tr("Automático"))
        self.b_fundo = QPushButton(tema.icone("sem_fundo"), tr(" Retirar o fundo"))
        self.b_fundo.clicked.connect(lambda: self.tirar_fundo())
        self.b_dentro = QPushButton(tr("Também nas áreas fechadas"))
        self.b_dentro.setToolTip(tr("Tira a cor do fundo de dentro do desenho, como o miolo das letras"))
        self.b_dentro.clicked.connect(lambda: self.tirar_fundo(True))
        self.b_dentro.hide()
        self.b_elem = QPushButton(tema.icone("elemento"), tr(" Escolher elemento"))
        self.b_elem.setCheckable(True)
        self.b_elem.clicked.connect(lambda: self._modo("elemento"))
        self.grupo.addButton(self.b_elem)
        for b in (self.b_fundo, self.b_dentro, self.b_elem):
            v.addWidget(b)
        v.addSpacing(4)
        titulo(tr("Recortar"))
        fileira([(n, t, n) for n, t in CAIXAS])
        fileira([("desenho", tr("Desenho livre: contorne com o mouse"), "desenho"),
                 ("laco", tr("Laço: clique ponto a ponto e feche com duplo clique"), "laco")])
        self.dica = QLabel()
        self.dica.setObjectName("dica")
        self.dica.setWordWrap(True)
        self.dica.setMinimumHeight(34)
        self.dica.setAlignment(Qt.AlignTop)
        v.addWidget(self.dica)
        self.andamento = QProgressBar()
        self.andamento.setRange(0, 0)
        self.andamento.setTextVisible(False)
        self.andamento.setFixedHeight(6)
        lugar = self.andamento.sizePolicy()
        lugar.setRetainSizeWhenHidden(True)
        self.andamento.setSizePolicy(lugar)
        self.andamento.hide()
        v.addWidget(self.andamento)
        self.manter = QPushButton(tr("Manter a área marcada"))
        self.remover = QPushButton(tr("Remover a área marcada"))
        self.manter.clicked.connect(lambda: self.tela.recortar(True))
        self.remover.clicked.connect(lambda: self.tela.recortar(False))
        v.addWidget(self.manter)
        v.addWidget(self.remover)
        v.addSpacing(8)
        titulo(tr("Pincel"))
        fileira([("borracha", tr("Apagar partes da imagem"), "apagar"),
                 ("tinta", tr("Trazer de volta partes apagadas"), "restaurar")])
        self.tam = self._regua(v, tr("Tamanho"), 2, 300, 24, lambda x: setattr(self.tela, "pincel", x))
        v.addSpacing(8)
        titulo(tr("Ajustes"))
        fileira([("girar_e", tr("Girar para a esquerda"), lambda: self.tela.transformar(QTransform().rotate(-90))),
                 ("girar_d", tr("Girar para a direita"), lambda: self.tela.transformar(QTransform().rotate(90))),
                 ("espelhar_h", tr("Espelhar na horizontal"), lambda: self.tela.transformar(QTransform().scale(-1, 1))),
                 ("espelhar_v", tr("Espelhar na vertical"), lambda: self.tela.transformar(QTransform().scale(1, -1)))])
        self.brilho = self._regua(v, tr("Brilho"), -100, 100, 0, lambda _: self._tons())
        self.contraste = self._regua(v, tr("Contraste"), -100, 100, 0, lambda _: self._tons())
        v.addStretch()
        v = QVBoxLayout(pe)
        v.setContentsMargins(16, 8, 16, 16)
        v.setSpacing(8)
        linha = fileira([("desfazer", tr("Desfazer (Ctrl+Z)"), self.tela.desfazer), ("refazer", tr("Refazer (Ctrl+Y)"), self.tela.refazer)])
        volta = QPushButton(tr("Voltar à original"))
        volta.clicked.connect(self._original)
        linha.addWidget(volta)
        ok = self.b_ok = QPushButton(tr("Salvar edição") if editando else tr("Inserir na página"))
        ok.setObjectName("principal")
        ok.setDefault(True)
        ok.setAutoDefault(False)
        ok.clicked.connect(self.accept)
        v.addWidget(ok)
        sem = QPushButton(tr("Cancelar") if editando else tr("Inserir sem editar"))
        sem.clicked.connect(self.reject if editando else self._sem_editar)
        v.addWidget(sem)
        for b in lado.findChildren(QPushButton):
            b.setAutoDefault(False)
        tema.atalho(self, "Ctrl+Z", self.tela.desfazer)
        tema.atalho(self, "Ctrl+Y", self.tela.refazer)
        self.tela.mudou.connect(self._estado)
        self.tela.clicou.connect(self._clicou)
        self.terminou.connect(self._terminou)
        self._tarefa, self._fim = 0, None
        self._lido, self._lido_base, self._cliques = None, None, []
        self._modo("retangulo")

    def _regua(self, v, nome, a, b, val, fn):
        h = QHBoxLayout()
        r = QLabel(nome)
        r.ensurePolished()
        nomes = (tr("Tamanho"), tr("Brilho"), tr("Contraste"))  # a mesma largura para as três réguas ficarem alinhadas
        r.setFixedWidth(max(62, *(r.fontMetrics().horizontalAdvance(x) + 2 for x in nomes)))
        s = QSlider(Qt.Horizontal)
        s.setRange(a, b)
        s.setValue(val)
        s.valueChanged.connect(fn)
        h.addWidget(r)
        h.addWidget(s)
        v.addLayout(h)
        return s

    # ------------------------------------------------------------ recortes automáticos
    def _rodar(self, texto, fn, fim):
        """Faz a conta em segundo plano; só o resultado da última tarefa vale."""
        self._tarefa += 1
        n, self._fim, self._pedido = self._tarefa, fim, (texto, fn, fim)
        self.dica.setText(texto)
        self.andamento.show()

        def fio():
            r, erro = None, ""
            try:
                r = fn()
            except recorte.FaltaModelo as e:
                r, erro = e, str(e)
            except MemoryError:
                erro = tr("Faltou memória. Feche outros programas ou use uma imagem menor.")
            except Exception as e:
                erro = str(e) or type(e).__name__
            try:
                self.terminou.emit(n, r, erro)
            except RuntimeError:
                pass  # a janela já foi fechada
        threading.Thread(target=fio, daemon=True).start()

    def _terminou(self, n, r, erro):
        if n != self._tarefa:
            return
        self.andamento.hide()
        ocupado = not self.tela.isEnabled()
        self._ocupar(False)
        fim, self._fim = self._fim, None
        if isinstance(r, recorte.FaltaModelo) and self._baixar(r.nomes):
            self._ocupar(ocupado)
            self._rodar(*self._pedido)  # agora com o modelo; os cliques feitos na espera continuam na fila
        elif erro:
            self._cliques = []
            self.dica.setText(tr("Não foi possível fazer o recorte automático. {0}", erro))
        else:
            fim(r)

    def _baixar(self, nomes) -> bool:
        from .baixar import DialogoModelo
        return DialogoModelo(nomes, self).exec() == QDialog.Accepted

    def _ocupar(self, sim):
        for w in (self.tela, self.b_fundo, self.b_dentro, self.b_elem, self.b_ok):
            w.setEnabled(not sim)

    def tirar_fundo(self, dentro=False):
        t = self.tela
        if dentro:
            t.desfazer()  # refaz a retirada anterior, agora com as áreas fechadas
        self.b_dentro.hide()
        t.limpar()
        a = _alfa(t.mascara) > 4
        lin, col = np.flatnonzero(a.any(1)), np.flatnonzero(a.any(0))
        if not len(lin):
            return
        y0, y1, x0, x1 = lin[0], lin[-1] + 1, col[0], col[-1] + 1
        rgb = recorte.matriz(t.base)[y0:y1, x0:x1]
        tam = a.shape

        def pronto(r):
            m, liso = r
            if (m > 127).mean() < .003:
                self.dica.setText(tr("Não encontrei um elemento principal nesta imagem. Use “Escolher elemento” ou o laço."))
                return
            cheia = np.zeros(tam, np.uint8)
            cheia[y0:y1, x0:x1] = m
            t.aplicar_mascara(cheia)
            self.b_dentro.setVisible(liso and not dentro)
            self.dica.setText(tr("Fundo retirado. Se faltar ou sobrar algo, corrija com o pincel."))
        self._ocupar(True)
        self._rodar(tr("Retirando o fundo…"), lambda: recorte.sem_fundo(rgb, dentro), pronto)

    def _preparar_elementos(self):
        """Lê a imagem para os cliques. Quem clicar antes de terminar não perde o clique."""
        base = self.tela.base
        if self._lido is not None and self._lido_base is base:
            return True
        if self._fim is None:
            rgb = recorte.matriz(base)

            def pronto(r):
                self._lido, self._lido_base = r, base
                if self.tela.modo == "elemento":
                    self.dica.setText(self._DICA_ELEMENTO)
                    fila, self._cliques = self._cliques, []
                    for q, marcar in fila:
                        self._clicou(q, marcar)
            self._rodar(tr("Lendo a imagem…"), lambda: recorte.Elementos(rgb), pronto)
        return False

    def _clicou(self, q, marcar):
        if not self._preparar_elementos():
            self._cliques.append((q, marcar))
            return
        t = self.tela
        x, y = q.x(), q.y()
        cx, cy = min(int(x), t.base.width() - 1), min(int(y), t.base.height() - 1)
        if marcar:
            if t.marca is None or t.marca[cy, cx] < 128:
                p = [(x, y, True)]
                t.marcar([*t.elementos, {"pontos": p, "m": self._lido.em(p)}])
            return
        novos = []
        for e in t.elementos:
            if e["m"][cy, cx] > 127:  # tira só a parte clicada; se não der para separar, tira o elemento
                p = [*e["pontos"], (x, y, False)]
                m = self._lido.em(p)
                if m[cy, cx] > 127 or not (m > 127).any():
                    continue
                e = {"pontos": p, "m": m}
            novos.append(e)
        t.marcar(novos)

    def done(self, r):
        self._tarefa += 1  # o que ainda estiver rodando será ignorado
        self._lido = None
        recorte.soltar()
        super().done(r)

    _DICA_ELEMENTO = tr("Clique no que quer marcar; pode ser mais de um. O botão direito desmarca.")

    def _modo(self, m):
        self.tela.modo = m
        self.tela.limpar()
        self._cliques = []
        self.b_dentro.hide()
        if m == "elemento":
            self.dica.setText(self._DICA_ELEMENTO)
            self._preparar_elementos()
            self._estado()
            return
        self.dica.setText({
            "desenho": tr("Contorne a área com o botão do mouse pressionado."),
            "laco": tr("Clique em cada ponto do contorno. Feche com duplo clique ou no primeiro ponto."),
            "apagar": tr("Pinte o que deve sumir."), "restaurar": tr("Pinte o que deve voltar."),
        }.get(m, tr("Arraste sobre a imagem. Segure Shift para proporção igual.")))
        self._estado()

    def _tons(self):
        self.tela.tons(self.brilho.value(), self.contraste.value())

    def _estado(self):
        tem = self.tela.tem_area()
        self.manter.setEnabled(tem)
        self.remover.setEnabled(tem)

    def _original(self):
        self.brilho.setValue(0)
        self.contraste.setValue(0)
        self.tela.comecar(self.original)
        self.entrada = self.original

    def _sem_editar(self):
        self.tela.comecar(self.entrada)
        self.brilho.setValue(0)
        self.contraste.setValue(0)
        self.accept()

    def accept(self):
        if self.tela.tem_area():  # área marcada e não aplicada: é o recorte que a pessoa quer
            self.tela.recortar(True)
        self.imagem = self.tela.resultado()
        if self.imagem.isNull():
            self.dica.setText(tr("Não sobrou nada da imagem. Desfaça o último recorte."))
            return
        self.tocada = bool(self.tela._antes or self.brilho.value() or self.contraste.value()
                           or self.entrada is self.original and self.tela.base.size() != self.original.size())
        super().accept()
