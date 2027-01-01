"""Imagens para PDF: a janela em que se ordenam as imagens e a gravação, uma por página."""
from __future__ import annotations

import os
import re
import shutil
import unicodedata
import zlib
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QFile, QFileInfo, QIODevice, QMimeData, QMimeDatabase, QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QColorSpace, QDrag, QImage, QImageIOHandler, QImageReader, QPainter, QPen, QTransform
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QProgressBar, QPushButton, QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout)

from . import tema
from .dialogos import _texto
from .idioma import tr, trn
from .imagem import FILTRO, sem_dados
from .impressao import DialogoImpressao
from .modelo import novo_id
from .pdfio import LOCK
from .pecas import Dialogo, sem_formato
from .pintura import leitor_de_imagem
from .tardio import pymupdf

CM = 72 / 2.54
LADO = 841.89  # sem resolução informada, a imagem não diz quantos centímetros tem: o lado maior vai até o do A4
MAXIMO = 14400  # o maior lado que os leitores de PDF aceitam
PAPEIS = [("imagem", tr("Igual ao da imagem"), None), ("a4", tr("A4 (21 × 29,7 cm)"), (595.276, 841.89)),
          ("carta", tr("Carta (21,6 × 27,9 cm)"), (612, 792)), ("oficio", tr("Ofício (21,6 × 35,6 cm)"), (612, 1008))]
MARGENS = [(0, tr("Sem margem")), (1, "1 cm"), (2, "2 cm")]
MAIOR_DPI = 9600  # acima disso não é papel: é imagem de microscópio ou número errado
DE_TELA = {144, 192, 216, 288}  # capturas de tela gravam isto, que não é o tamanho de um papel
MINI = 208  # lado das miniaturas, no dobro do que aparece
MIME = "application/x-caramelo-imagens"
_ESPELHA, _INVERTE, _GIRA = (x.value for x in (QImageIOHandler.TransformationMirror, QImageIOHandler.TransformationFlip, QImageIOHandler.TransformationRotate90))


@dataclass(eq=False)
class Foto:
    """Uma página do PDF que será criado."""
    caminho: Path
    quadro: int  # um TIFF pode ter várias páginas
    total: int
    pontos: tuple  # largura e altura, como estão no arquivo
    dpi: tuple | None  # só quando o arquivo diz o tamanho real, como os de scanner
    aviso: int  # o giro que a câmera pediu, nos sinais do Qt
    mini: QImage  # já com esse giro
    giro: int = 0  # o que a pessoa escolheu, em graus, no sentido do relógio

    @property
    def nome(self) -> str:
        return _nome(self.caminho, self.quadro, self.total)


def _nome(caminho, quadro, total) -> str:
    return Path(caminho).name + (f" ({quadro + 1})" if total > 1 else "")


def e_imagem(caminho) -> bool:
    """Vale também para tipos que o app não abre, como HEIC: a janela diz que eles não são aceitos."""
    return QFileInfo(str(caminho)).isFile() and QMimeDatabase().mimeTypeForFile(str(caminho)).name().startswith("image/")


def em_ordem(caminhos) -> list:
    """Pelo nome, com os números na ordem deles. O Windows entrega a seleção começando pela última clicada."""
    def chave(c):  # sem a extensão, "foto.jpg" vem antes de "foto (1).jpg"; sem os acentos, "éter" fica no E
        nome = "".join(x for x in unicodedata.normalize("NFD", Path(c).stem.casefold()) if not unicodedata.combining(x))
        return [(int(t), "") if k % 2 else (0, t) for k, t in enumerate(re.split(r"([0-9]+)", nome))], Path(c).name
    return sorted(caminhos, key=chave)


# ---------------------------------------------------------------- leitura
@contextmanager
def _folhas_grandes():
    """O Qt recusa imagens de mais de 256 MB abertas, e uma folha A3 a 600 dpi já passa disso."""
    antes = QImageReader.allocationLimit()
    QImageReader.setAllocationLimit(1024)
    try:
        yield
    finally:
        QImageReader.setAllocationLimit(antes)


def _bytes(caminho) -> bytes:
    f = QFile(str(caminho))  # o Python não abre caminhos com mais de 260 letras, e o Qt abre
    if not f.open(QIODevice.ReadOnly):
        raise OSError(f.errorString())
    try:
        return bytes(f.readAll())
    finally:
        f.close()


def _tiff_cortado(caminho, n) -> bool:
    """O arquivo diz que há outra página depois das `n` que o Qt encontrou."""
    f = QFile(str(caminho))
    if not f.open(QIODevice.ReadOnly):
        return False
    try:
        b = bytes(f.read(16))
        ordem, novo = "little" if b[:2] == b"II" else "big", b[2:3] == b"+" or b[3:4] == b"+"  # "+" é o BigTIFF, para mais de 4 GB
        num = lambda x: int.from_bytes(x, ordem)  # noqa: E731
        onde = num(b[8:16] if novo else b[4:8])
        for _ in range(n):
            f.seek(onde)
            f.seek(onde + (8 + 20 * num(bytes(f.read(8))) if novo else 2 + 12 * num(bytes(f.read(2)))))
            onde = num(bytes(f.read(8 if novo else 4)))
        return onde > 0
    finally:
        f.close()


def _paginas(caminho) -> int:
    """Se o TIFF estiver cortado, conta uma a mais: ela não abre, e o aviso diz que o resto faltou."""
    r = leitor_de_imagem(caminho)
    if not bytes(r.format()).startswith(b"tif"):
        return 1  # em um GIF, a conta seria a dos quadros da animação
    n = max(1, r.imageCount())
    return n + _tiff_cortado(caminho, n)


def _leitor(caminho, quadro):
    r = leitor_de_imagem(caminho)
    if quadro and not r.jumpToImage(quadro):
        raise ValueError(tr("Não foi possível abrir a imagem."))
    return r


def _resolucao(img: QImage) -> tuple | None:
    x, y = (round(v * .0254) for v in (img.dotsPerMeterX(), img.dotsPerMeterY()))
    comum = round(QImage(1, 1, QImage.Format_RGB32).dotsPerMeterX() * .0254)  # o que o Qt põe quando o arquivo não informa
    return (x, y) if min(x, y) > 96 and max(x, y) <= MAIOR_DPI and not {x, y} & {*DE_TELA, comum} else None


def _em_rgb(img: QImage) -> QImage:
    """O TIFF das gráficas vem em CMYK. Sem o perfil de cor dele, os verdes sairiam fosforescentes."""
    if img.format() != QImage.Format_CMYK8888:
        return img
    certa = img.convertedToColorSpace(QColorSpace(QColorSpace.SRgb), QImage.Format_RGB32) if img.colorSpace().isValid() else QImage()
    return img.convertToFormat(QImage.Format_RGB32) if certa.isNull() else certa


@_folhas_grandes()
def ler_foto(caminho, quadro=0, total=1) -> Foto:
    r = _leitor(caminho, quadro)
    tam, aviso = r.size(), r.transformation().value
    if max(tam.width(), tam.height()) > MINI:  # o JPEG é lido já reduzido: uma foto de 200 megapixels não ocupa a memória
        r.setScaledSize(tam.scaled(MINI, MINI, Qt.KeepAspectRatio).expandedTo(QSize(1, 1)))
    img = r.read()
    if img.isNull():
        raise ValueError(tr("Não foi possível abrir a imagem."))
    dpi = _resolucao(img)
    img = _em_rgb(img)
    img.setDevicePixelRatio(1)
    if aviso:  # espelhar e inverter vêm antes de girar
        t = QTransform().rotate(90 if aviso & _GIRA else 0)
        img = img.transformed(t.scale(-1 if aviso & _ESPELHA else 1, -1 if aviso & _INVERTE else 1))
    return Foto(Path(caminho), quadro, total, (tam if tam.isValid() else img.size()).toTuple(), dpi, aviso, img)


# ---------------------------------------------------------------- página
def medidas(f: Foto, papel="imagem", margem=0.0) -> tuple[float, float, QRectF]:
    """(largura, altura, lugar da imagem), em pontos, com a origem no alto. `margem` em centímetros."""
    w, h = (n * 72 / d for n, d in zip(f.pontos, f.dpi or (96, 96)))
    if bool(f.aviso & _GIRA) != bool(f.giro % 180):
        w, h = h, w
    folha = next(t for k, _, t in PAPEIS if k == papel)
    if not folha:
        k = min(1, (LADO if not f.dpi or max(w, h) > MAXIMO else MAXIMO) / max(w, h))
        w, h = max(3, w * k), max(3, h * k)
        return w, h, QRectF(0, 0, w, h)
    lw, lh = folha if w <= h else folha[::-1]
    k = min((lw - 2 * margem * CM) / w, (lh - 2 * margem * CM) / h)
    if f.dpi:
        k = min(1, k)  # o tamanho real só diminui se não couber
    return lw, lh, QRectF((lw - w * k) / 2, (lh - h * k) / 2, w * k, h * k)


def _matriz(aviso, giro, r: QRectF, altura) -> tuple:
    """Os seis números que põem a imagem no lugar, já girada. Assim, os dados dela não são refeitos."""
    def ponto(x, y):  # do canto da imagem, como está no arquivo, para a página
        if aviso & _ESPELHA:
            x = 1 - x
        if aviso & _INVERTE:
            y = 1 - y
        for _ in range(bool(aviso & _GIRA) + giro // 90):
            x, y = 1 - y, x
        return r.x() + x * r.width(), altura - r.y() - y * r.height()
    (ox, oy), (ax, ay), (bx, by) = ponto(0, 1), ponto(1, 1), ponto(0, 0)
    return ax - ox, ay - oy, bx - ox, by - oy, ox, oy


# ---------------------------------------------------------------- gravação
def _perfil(d, icc: bytes, cores: int) -> str:
    """O perfil de cor da imagem, para as cores não mudarem no PDF. Vazio se não servir."""
    sinal, base = {1: (b"GRAY", "DeviceGray"), 3: (b"RGB ", "DeviceRGB"), 4: (b"CMYK", "DeviceCMYK")}[cores]
    if icc[36:40] != b"acsp" or icc[16:20] != sinal:
        return ""
    x = d.get_new_xref()
    d.update_object(x, f"<</N {cores}/Alternate/{base}>>")
    d.update_stream(x, icc)
    return f"[/ICCBased {x} 0 R]"


def _perfil_em_partes(b: bytes) -> tuple[bytes, int]:
    """(perfil, cores) de um JPEG com mais de 64 KB de perfil, que vem dividido: a biblioteca perde o último pedaço. `b` já passou por sem_dados."""
    partes, cores, i = {}, 3, 2
    while b[i] == 0xFF and b[i + 1] != 0xDA:
        m, n = b[i + 1], int.from_bytes(b[i + 2:i + 4], "big")
        if m == 0xE2:
            partes[b[i + 16]] = b[i + 18:i + 2 + n]
        elif 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):  # o bloco que descreve a imagem
            cores = b[i + 9]
        i += 2 + n
    return b"".join(partes[k] for k in sorted(partes)) if len(partes) > 1 else b"", cores


def _por_png(d, b: bytes) -> int | None:
    """Passa os dados do PNG para o PDF como estão: os dois usam a mesma compressão. None se tiver transparência ou vier entrelaçado."""
    w, dados, paleta, icc, i = 0, [], b"", b"", 8
    while i + 12 <= len(b):
        n, tipo = int.from_bytes(b[i:i + 4], "big"), b[i + 4:i + 8]
        corpo = b[i + 8:i + 8 + n]
        if tipo == b"IHDR":
            w, h, bits, cor, entrelacado = int.from_bytes(corpo[:4], "big"), int.from_bytes(corpo[4:8], "big"), corpo[8], corpo[9], corpo[12]
            if entrelacado or cor not in (0, 2, 3):
                return None
        elif tipo == b"tRNS":
            return None
        elif tipo == b"PLTE":
            paleta = corpo
        elif tipo == b"iCCP":
            try:
                icc = zlib.decompressobj().decompress(corpo[corpo.index(0) + 2:], 4_000_000)
            except (ValueError, zlib.error):
                pass
        elif tipo == b"IDAT":
            dados.append(corpo)
        i += 12 + n
    if not w or not dados or cor == 3 and (not paleta or len(paleta) % 3):
        return None
    cores = 1 if cor == 0 else 3
    espaco = icc and _perfil(d, icc, cores) or ("/DeviceGray" if cor == 0 else "/DeviceRGB")
    if cor == 3:
        espaco = f"[/Indexed {espaco} {len(paleta) // 3 - 1} <{paleta.hex()}>]"
    x = d.get_new_xref()
    d.update_object(x, f"<</Type/XObject/Subtype/Image/Width {w}/Height {h}/BitsPerComponent {bits}/ColorSpace {espaco}>>")
    d.update_stream(x, b"".join(dados), compress=False)
    d.xref_set_key(x, "Filter", "/FlateDecode")
    d.xref_set_key(x, "DecodeParms", f"<</Predictor 15/Colors {3 if cor == 2 else 1}/BitsPerComponent {bits}/Columns {w}>>")
    return x


@_folhas_grandes()
def _refeita(f: Foto) -> bytes:
    """A imagem lida e gravada em PNG, sem perda, com fundo branco no lugar da transparência."""
    r = _leitor(f.caminho, f.quadro)
    r.setAutoTransform(True)
    img = r.read()
    if img.isNull():
        raise ValueError(tr("Não foi possível abrir a imagem."))
    img = _em_rgb(img)
    img.setDevicePixelRatio(1)  # com "@2x" no nome do arquivo, o Qt a desenharia pela metade
    if img.hasAlphaChannel():
        folha = QImage(img.size(), QImage.Format_RGB32)
        folha.fill(Qt.white)
        folha.setColorSpace(img.colorSpace())
        p = QPainter(folha)
        p.drawImage(0, 0, img)
        p.end()
        img = folha
    b = QBuffer()
    b.open(QIODevice.WriteOnly)
    if not img.save(b, "PNG", 80):  # a compressão mais rápida: em uma folha a 600 dpi, metade do tempo
        raise ValueError(tr("Não foi possível abrir a imagem."))
    return sem_dados(bytes(b.data()))


def _pagina(d, b: bytes, W, H, r: QRectF, aviso, giro) -> bool:
    """Uma página com a imagem, sem refazer os dados dela. False se o PNG não puder ir como está."""
    with LOCK:
        png = b[:2] != b"\xff\xd8"
        x = _por_png(d, b) if png else None
        if png and x is None:
            return False
        p = d.new_page(width=W, height=H)
        try:
            p.insert_image(p.rect, **({"xref": x} if png else {"stream": b}))
            icc, cores = (b"", 3) if png else _perfil_em_partes(b)
            if icc and (espaco := _perfil(d, icc, cores)):
                d.xref_set_key(p.get_images()[0][0], "ColorSpace", espaco)
            nome, m = p.get_images()[0][7], " ".join(f"{n:.4f}" for n in _matriz(aviso, giro, r, H))
            d.update_stream(p.get_contents()[-1], f"q {m} cm /{nome} Do Q".encode())
        except BaseException:
            d.delete_page(-1)
            raise
    return True


def _por_foto(d, f: Foto, papel, margem):
    lugar = medidas(f, papel, margem)
    if not f.quadro:
        try:  # sem local, data nem câmera; os pontos não mudam
            if _pagina(d, sem_dados(_bytes(f.caminho)), *lugar, f.aviso, f.giro):
                return
        except Exception:
            pass  # outro formato, ou fora do padrão: a imagem é lida e gravada de novo
    _pagina(d, _refeita(f), *lugar, 0, f.giro)


def _motivo(e) -> str:
    return str(e) if type(e) is ValueError else tr("Não foi possível abrir a imagem.")


def criar_pdf(fotos, destino, papel="imagem", margem=0.0, andou=lambda n: None, parou=lambda: False) -> list[tuple[str, str]]:
    """Grava o PDF e devolve o que ficou de fora: [(nome, motivo)]. Sem nenhuma imagem que sirva, não grava nada."""
    fora = []
    with LOCK:
        d = pymupdf.open()
    try:
        for n, f in enumerate(fotos):
            if parou():
                return fora
            andou(n)
            try:
                _por_foto(d, f, papel, margem)
            except Exception as e:  # o que quer que uma tenha, as outras entram
                fora.append((f.nome, _motivo(e)))
        with LOCK:
            if d.page_count and not parou():
                d.save(str(destino), garbage=1)
    finally:
        with LOCK:
            d.close()
    return fora


class Leitura(QThread):
    """Lê as imagens em segundo plano, na ordem em que foram pedidas."""
    leu = Signal(object)
    falhou = Signal(str, str)

    def __init__(self, pai):
        super().__init__(pai)
        self.fila = deque()

    def run(self):
        while self.fila and not self.isInterruptionRequested():
            c, k, n = self.fila[0], 0, 1
            try:
                n = _paginas(c)
            except Exception as e:
                self.falhou.emit(Path(c).name, _motivo(e))
                n = 0
            for k in range(n):
                if self.isInterruptionRequested():
                    return
                try:
                    self.leu.emit(ler_foto(c, k, n))
                except Exception as e:
                    self.falhou.emit(_nome(c, k, n), _motivo(e))
            self.fila.popleft()


class Criacao(QThread):
    andou = Signal(int)

    def __init__(self, fotos, destino, papel, margem, pai):
        super().__init__(pai)
        self.args, self.fora, self.erro = (fotos, destino, papel, margem), [], ""

    def run(self):
        try:
            self.fora = criar_pdf(*self.args, self.andou.emit, self.isInterruptionRequested)
        except Exception as e:  # disco cheio ou pasta sem permissão
            self.erro = str(e) or type(e).__name__


# ---------------------------------------------------------------- janela
class PintorFoto(QStyledItemDelegate):
    """A página como vai ficar, com o número e o nome da imagem."""
    LADO, TAM = 104, QSize(132, 160)

    def __init__(self, janela):
        super().__init__(janela)
        self.j = janela

    def sizeHint(self, *_):
        return self.TAM

    def paint(self, p, op, idx):
        f = idx.data(Qt.UserRole)
        W, H, r = medidas(f, *self.j.escolha())
        k = self.LADO / max(W, H)
        c = QRectF(op.rect).adjusted(4, 3, -4, -3)
        folha = QRectF(c.center().x() - W * k / 2, c.top() + 6 + (self.LADO - H * k) / 2, W * k, H * k)
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        sel = bool(op.state & QStyle.State_Selected)
        if sel or op.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["marcado" if sel else "passa"]))
            p.drawRoundedRect(c, 6, 6)
        if op.state & QStyle.State_HasFocus and self.j.lista.hasFocus():
            p.setPen(QPen(QColor(tema.C["foco"]), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(c, 6, 6)
        p.fillRect(folha, Qt.white)
        p.save()
        onde = QRectF(folha.x() + r.x() * k, folha.y() + r.y() * k, r.width() * k, r.height() * k)
        p.translate(onde.center())
        p.rotate(f.giro)
        w, h = (onde.height(), onde.width()) if f.giro % 180 else (onde.width(), onde.height())
        p.drawImage(QRectF(-w / 2, -h / 2, w, h), f.mini)
        p.restore()
        p.setPen(QPen(QColor(tema.C["foco" if sel else "borda"]), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(folha)
        alt = op.fontMetrics.height()
        linha = QRectF(c.left() + 4, c.top() + self.LADO + 10, c.width() - 8, alt)
        fonte = p.font()
        fonte.setBold(True)
        p.setFont(fonte)
        p.setPen(QColor(tema.C["texto"]))
        p.drawText(linha, Qt.AlignCenter, str(idx.row() + 1))
        fonte.setBold(False)
        p.setFont(fonte)
        p.setPen(QColor(tema.C["fraco"]))
        p.drawText(linha.translated(0, alt), Qt.AlignCenter, op.fontMetrics.elidedText(f.nome, Qt.ElideMiddle, int(linha.width())))
        p.restore()


class Mesa(QListWidget):
    """As miniaturas. Arrastar muda a ordem; arquivos soltos aqui entram no fim."""
    soltou = Signal(list)
    mudou = Signal()

    def __init__(self, janela):
        super().__init__(janela)
        self.setAccessibleName(tr("Imagens, na ordem das páginas"))
        self.setViewMode(QListWidget.IconMode)
        self.setMovement(QListWidget.Static)
        self.setResizeMode(QListWidget.Adjust)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setItemDelegate(PintorFoto(janela))
        self.setGridSize(PintorFoto.TAM)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setDragEnabled(True)
        self.viewport().setAcceptDrops(True)  # setMovement(Static) desligou aqui, e a lista em si já aceita
        self.setMinimumSize(PintorFoto.TAM.width() * 2 + 16, PintorFoto.TAM.height() + 40)
        self.vazia = ""
        self._alvo = None  # onde o que se arrasta vai entrar

    def linhas(self) -> list[int]:
        return sorted(i.row() for i in self.selectedIndexes())

    def fotos(self) -> list[Foto]:
        return [self.item(k).data(Qt.UserRole) for k in range(self.count())]

    def por(self, f: Foto):
        i = QListWidgetItem(f.nome)
        i.setData(Qt.UserRole, f)
        i.setToolTip(sem_formato(f.nome))
        self.addItem(i)
        self._numerar(self.count() - 1)

    def _numerar(self, desde=0):
        for k in range(desde, self.count()):
            self.item(k).setData(Qt.AccessibleTextRole, tr("Página {0}: {1}", k + 1, self.item(k).text()))
        self.mudou.emit()

    def mover(self, linhas, destino):
        """Leva as linhas para antes da que hoje está em `destino`."""
        if not linhas:
            return
        self.blockSignals(True)  # sem nada escolhido no meio do caminho, os botões se desligariam e perderiam o foco
        itens = [self.takeItem(k) for k in reversed(linhas)][::-1]
        destino -= sum(k < destino for k in linhas)
        self.clearSelection()
        for n, i in enumerate(itens):
            self.insertItem(destino + n, i)
        self.setCurrentItem(itens[0])
        for i in itens:
            i.setSelected(True)
        self.blockSignals(False)
        self.scrollToItem(itens[0])
        self._numerar()

    def passo(self, d):
        ls = self.linhas()
        if ls:
            self.mover(ls, max(0, ls[0] - 1) if d < 0 else min(self.count(), ls[-1] + 2))

    def retirar(self):
        ls = self.linhas()
        self.blockSignals(True)
        for k in reversed(ls):
            self.takeItem(k)
        if ls and self.count():
            self.setCurrentRow(min(ls[0], self.count() - 1))
        self.blockSignals(False)
        self._numerar()

    # ------------------------------------------------------------ arrastar
    def _destino(self, pos) -> int:
        for k in range(self.count()):
            r = self.visualItemRect(self.item(k))
            if pos.y() < r.top() or pos.y() <= r.bottom() and pos.x() < r.center().x():
                return k
        return self.count()

    def startDrag(self, _):
        if self.linhas():
            d, m = QDrag(self), QMimeData()
            m.setData(MIME, b"1")
            d.setMimeData(m)
            d.setPixmap(self.viewport().grab(self.visualItemRect(self.currentItem())))
            d.exec(Qt.MoveAction)

    def dragEnterEvent(self, e):
        self.dragMoveEvent(e)

    def dragMoveEvent(self, e):
        m = e.mimeData()
        if not m.hasFormat(MIME) and not m.hasUrls():
            e.ignore()
            return
        y, b = e.position().y(), self.verticalScrollBar()
        b.setValue(b.value() + (14 if y > self.viewport().height() - 26 else -14 if y < 26 else 0))
        self._alvo = self._destino(e.position().toPoint()) if m.hasFormat(MIME) else None
        self.viewport().update()
        self._aceitar(e)

    @staticmethod
    def _aceitar(e):
        """Arquivos são sempre copiados: se a resposta fosse "mover", o Windows apagaria o original."""
        e.setDropAction(Qt.MoveAction if e.mimeData().hasFormat(MIME) else Qt.CopyAction)
        e.accept()

    def dragLeaveEvent(self, e):
        self._alvo = None
        self.viewport().update()

    def dropEvent(self, e):
        self._alvo = None
        self.viewport().update()
        if e.mimeData().hasFormat(MIME):
            self.mover(self.linhas(), self._destino(e.position().toPoint()))
        else:
            self.soltou.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        self._aceitar(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self.viewport())
        if not self.count():
            p.setPen(QColor(tema.C["fraco"]))
            p.drawText(self.viewport().rect().adjusted(24, 24, -24, -24), Qt.AlignCenter | Qt.TextWordWrap, self.vazia)
        elif self._alvo is not None:
            fim = self._alvo == self.count()
            r = self.visualItemRect(self.item(self._alvo - fim))
            x = r.right() if fim else r.left()
            p.fillRect(QRectF(x - 1.5, r.top() + 4, 3, r.height() - 8), QColor(tema.C["foco"]))


class DialogoImagens(Dialogo):
    """Depois de aceita, `pasta` tem o PDF criado, em base.pdf, e `nome` é o que a aba vai mostrar."""

    def __init__(self, caminhos, raiz: Path, pai=None):
        super().__init__(pai)
        self.raiz, self.pasta, self.nome = Path(raiz), None, ""
        self.setWindowTitle(tr("Imagens para PDF"))
        v = QVBoxLayout(self)
        v.setSpacing(10)
        meio = QHBoxLayout()
        meio.setSpacing(14)
        v.addLayout(meio, 1)
        self.papel, self.margem = DialogoImpressao._combo([t for _, t, _ in PAPEIS]), DialogoImpressao._combo([t for _, t in MARGENS])
        self.margem.setCurrentIndex(1)
        self.lista = Mesa(self)
        meio.addWidget(self.lista, 1)
        lado = self.lado = QVBoxLayout()
        lado.setSpacing(6)
        meio.addLayout(lado)
        self.t_margem = QLabel(tr("Margem"))
        for t, c in ((QLabel(tr("Tamanho da página")), self.papel), (self.t_margem, self.margem)):
            t.setObjectName("titulo")
            t.setBuddy(c)
            c.setAccessibleName(t.text())
            c.currentIndexChanged.connect(self._situar)
            lado.addWidget(t)
            lado.addWidget(c)
        lado.addSpacing(10)
        t = QLabel(tr("Imagem escolhida"))
        t.setObjectName("titulo")
        lado.addWidget(t)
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
            tema.atalho(self.lista, seq, fn).setContext(Qt.WidgetShortcut)  # com o foco em outro lugar, Delete não retira nada
            h.addWidget(b)
            self.acoes.append(b)
        h.addStretch()
        lado.addLayout(h)
        lado.addWidget(_texto(tr("Arraste para mudar a ordem.")))
        lado.addStretch()
        self.aviso = _texto("", "aviso")
        v.addWidget(self.aviso)
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.setFixedHeight(8)
        self.barra.hide()
        v.addWidget(self.barra)
        h = QHBoxLayout()
        self.b_mais, self.b_nao, self.b_ir = QPushButton(tema.icone("mais"), tr("Adicionar imagens")), QPushButton(tr("Cancelar")), QPushButton(tr("Criar PDF"))
        for b, fn in ((self.b_mais, self._escolher), (self.b_nao, self.reject), (self.b_ir, self._criar)):
            b.clicked.connect(lambda _=False, fn=fn: fn())
            h.addWidget(b)
        h.insertStretch(1)
        self.b_ir.setObjectName("principal")
        self.b_ir.setDefault(True)
        v.addLayout(h)
        self.fora: list = []
        self.criacao: Criacao | None = None
        self.parou = False
        self.lendo = False  # até a última imagem lida chegar à lista, um instante depois de a leitura acabar
        self.leitura = Leitura(self)
        self.leitura.leu.connect(self.lista.por)
        self.leitura.falhou.connect(self._ficou_fora)
        self.leitura.finished.connect(self._leu_tudo)
        self.lista.soltou.connect(self.adicionar)
        self.lista.mudou.connect(self._situar)
        self.lista.itemSelectionChanged.connect(self._situar)
        self.resize(min(860, pai.width() - 24) if pai else 860, min(580, pai.height() - 24) if pai else 580)
        self.lista.setFocus()
        self.adicionar(caminhos)

    def escolha(self) -> tuple:
        """(papel, margem em centímetros)"""
        return PAPEIS[self.papel.currentIndex()][0], MARGENS[self.margem.currentIndex()][0]

    # ------------------------------------------------------------ imagens
    def _escolher(self):
        nomes, _ = QFileDialog.getOpenFileNames(self, tr("Adicionar imagens"), "", FILTRO)
        self.adicionar(nomes)

    def adicionar(self, caminhos):
        if not self.criacao and caminhos:
            if not self.lendo:  # o que esta leitura já recusou continua no aviso
                self.fora = []
            self.leitura.fila.extend(em_ordem(caminhos))
            if not self.lendo:
                self.lendo = True
                self.leitura.start()
        self._situar()

    def faltam(self, caminhos) -> list:
        """As que ainda não estão na lista nem a caminho dela."""
        ja = {os.path.normcase(f.caminho) for f in self.lista.fotos()} | {os.path.normcase(c) for c in self.leitura.fila}
        return [c for c in caminhos if os.path.normcase(c) not in ja]

    def _leu_tudo(self):
        if self.leitura.fila:
            self.leitura.start()  # chegaram outras quando ela já estava terminando
        else:
            self.lendo = False
        self._situar()

    def _ficou_fora(self, nome, motivo):
        self.fora.append((nome, motivo))
        self._situar()

    def _girar(self):
        for i in self.lista.selectedItems():
            f = i.data(Qt.UserRole)
            f.giro = (f.giro + 90) % 360
        self.lista.viewport().update()

    def _situar(self, *_):
        lendo, criando, tem = self.lendo, bool(self.criacao), self.lista.count() > 0
        for w in (self.t_margem, self.margem):
            w.setVisible(self.papel.currentIndex() > 0)
        ls, foco = self.lista.linhas(), self.focusWidget()
        n = len(ls)
        for b, pode in zip(self.acoes, (n and ls != [*range(n)], n and ls != [*range(self.lista.count() - n, self.lista.count())], n, n)):
            b.setEnabled(bool(pode) and not criando)
        if foco in self.acoes and not foco.isEnabled():  # senão o foco iria para o botão ao lado, que faz o contrário
            self.lista.setFocus()
        for w in (self.lista, self.papel, self.margem, self.b_mais):
            w.setEnabled(not criando)
        self.b_ir.setEnabled(tem and not lendo and not criando)
        self.barra.setVisible(lendo or criando)
        if not criando:
            self.barra.setRange(0, 0)
        self.lista.vazia = tr("Lendo as imagens…") if lendo else tr("Nenhuma imagem. Clique em “Adicionar imagens” ou arraste os arquivos para cá.")
        self.aviso.setText(fora_do_pdf(self.fora))
        self.lista.viewport().update()

    # ------------------------------------------------------------ criar
    def _criar(self):
        fotos = self.lista.fotos()
        arquivos = {f.caminho for f in fotos}
        self.nome = (fotos[0].caminho.stem if len(arquivos) == 1 else tr("Imagens")) + ".pdf"
        self.pasta = self.raiz / novo_id()
        try:
            self.pasta.mkdir(parents=True)
        except OSError as e:
            self._deu_errado(str(e))
            return
        self.criacao = Criacao(fotos, self.pasta / "base.pdf", *self.escolha(), self)
        self.criacao.andou.connect(self.barra.setValue)
        self.criacao.finished.connect(self._criou)
        self.parou = False
        self.barra.setRange(0, len(fotos))
        self._situar()
        self.criacao.start()

    def _criou(self):
        c, self.criacao = self.criacao, None
        self._situar()
        self.lista.setFocus()
        if self.parou:
            self._descartar()
        elif c.erro or not (self.pasta / "base.pdf").exists():
            self._descartar()
            self._deu_errado(c.erro or fora_do_pdf(c.fora))
        else:
            if c.fora:
                QMessageBox.warning(self, tr("Imagens para PDF"), sem_formato(fora_do_pdf(c.fora)))
            self.accept()

    def _deu_errado(self, motivo):
        QMessageBox.warning(self, tr("Imagens para PDF"), sem_formato(tr("Não foi possível criar o PDF.\n{0}", motivo)))

    def _descartar(self):
        shutil.rmtree(self.pasta, ignore_errors=True)
        self.pasta = None

    def reject(self):
        """O primeiro Cancelar interrompe a criação e volta às imagens; o seguinte fecha a janela."""
        if self.criacao:
            self.parou = True
            self.criacao.requestInterruption()
        else:
            super().reject()

    def done(self, r):
        self.leitura.requestInterruption()
        self.leitura.wait()
        self.leitura.fila.clear()
        super().done(r)


def fora_do_pdf(fora) -> str:
    """O nome de cada imagem que não entrou, com o motivo."""
    motivos: dict = {}
    for nome, motivo in fora:
        motivos.setdefault(motivo, []).append(nome if len(nome) <= 60 else f"{nome[:40]}…{nome[-15:]}")  # sem espaços, alargaria a janela
    return "\n".join(trn(len(ns), "{1} não entrou. {2}", "{1} não entraram. {2}", ", ".join(ns[:5]) + ("…" if len(ns) > 5 else ""), m) for m, ns in motivos.items())
