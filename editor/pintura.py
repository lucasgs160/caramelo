"""Desenho dos objetos. A mesma rotina serve para tela, impressão e gravação no PDF."""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QImageReader, QPainter, QPainterPath, QPen,
                           QPolygonF, QTextBlockFormat, QTextCharFormat, QTextCursor,
                           QTextDocument, QTextOption, QTransform)

from . import campos
from .idioma import tr

FONTE_BASE = 100  # o texto é composto em 100 px e reduzido: igual em tela, papel e PDF
ALINHAR = {"esq": Qt.AlignLeft, "centro": Qt.AlignHCenter, "dir": Qt.AlignRight,
           "just": Qt.AlignJustify}
FORMAS = [("retangulo", tr("Retângulo")), ("arredondado", tr("Retângulo arredondado")),
          ("elipse", tr("Elipse")), ("triangulo", tr("Triângulo")), ("losango", tr("Losango")),
          ("estrela", tr("Estrela")), ("linha", tr("Linha")), ("seta", tr("Seta")),
          ("visto", tr("Visto")), ("xis", "X")]
LINHAS = {"linha", "seta"}
# o que se guarda no PDF; a tarja de anonimizar nunca vai para ele
TIPOS = {"grifo", "sublinhado", "riscado", "marca", "tinta", "forma", "texto", "imagem", "nota", "assinatura", "campo"}


FORMATOS = {"png", "jpg", "jpeg", "bmp", "gif", "webp", "tif", "tiff"}


def leitor_de_imagem(caminho) -> QImageReader:
    """Vale o conteúdo, e não a extensão. SVG fica de fora: ele pode mandar buscar outros arquivos, até na rede."""
    r = QImageReader(str(caminho))
    r.setDecideFormatFromContent(True)
    fmt = bytes(r.format()).decode().lower()
    if not fmt and Path(caminho).suffix[1:].lower() in FORMATOS:
        raise ValueError(tr("Não foi possível abrir a imagem."))
    if fmt not in FORMATOS:  # ou nem reconhecido, como o HEIC
        raise ValueError(tr("Este tipo de imagem não é aceito. Use PNG, JPG, BMP, GIF, WebP ou TIFF."))
    return r


def abrir_imagem(caminho) -> QImage:
    """A imagem, ou uma vazia se o arquivo não servir."""
    try:
        return leitor_de_imagem(caminho).read()
    except ValueError:
        return QImage()


class Imagens:
    """Imagens usadas nos objetos, por id. O caminho é dado pela sessão."""

    def __init__(self, pasta):
        self.pasta = pasta
        self._cache: dict[str, QImage] = {}

    def caminho(self, nome: str):
        return self.pasta / Path(nome).name  # um caminho vindo do PDF não sai da pasta da aba

    def pegar(self, nome: str) -> QImage:
        if nome not in self._cache:
            if len(self._cache) > 40:
                self._cache.clear()
            self._cache[nome] = abrir_imagem(self.caminho(nome))
        return self._cache[nome]


def exibicao(w: float, h: float, rot: int) -> QTransform:
    """Página sem rotação -> página como é vista (rotação horária)."""
    rot %= 360
    if rot == 90:
        return QTransform(0, 1, -1, 0, h, 0)
    if rot == 180:
        return QTransform(-1, 0, 0, -1, w, h)
    if rot == 270:
        return QTransform(0, -1, 1, 0, 0, w)
    return QTransform()


# ---------------------------------------------------------------- texto

def documento_texto(o: dict, texto: str | None = None) -> QTextDocument:
    chave = (o.get("texto", "") if texto is None else texto, o.get("fonte", "Arial"),
             bool(o.get("negrito")), bool(o.get("italico")), o.get("cor", "#000000"),
             o.get("alinhar", "esq"), round(largura_texto(o) * FONTE_BASE / o["tam"], 1))
    return _documento(*chave)


@lru_cache(maxsize=256)
def _documento(texto, fonte, negrito, italico, cor, alinhar, largura) -> QTextDocument:
    d = QTextDocument()
    configurar_documento(d, fonte, negrito, italico, cor, alinhar, largura, texto)
    return d


def fonte_de(nome, negrito=False, italico=False) -> QFont:
    f = QFont(nome)
    f.setPixelSize(FONTE_BASE)
    f.setBold(negrito)
    f.setItalic(italico)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def configurar_documento(d, fonte, negrito, italico, cor, alinhar, largura, texto=None):
    d.setDocumentMargin(0)
    d.setDefaultFont(fonte_de(fonte, negrito, italico))
    op = QTextOption(ALINHAR.get(alinhar, Qt.AlignLeft))
    op.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    d.setDefaultTextOption(op)
    if texto is not None:
        d.setPlainText(texto)
    c = QTextCursor(d)
    c.select(QTextCursor.Document)
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(cor))
    c.mergeCharFormat(fmt)
    bloco = QTextBlockFormat()
    bloco.setAlignment(ALINHAR.get(alinhar, Qt.AlignLeft))
    c.mergeBlockFormat(bloco)
    d.setTextWidth(largura)


def folga(o: dict) -> float:
    return 3.0 + (o.get("esp", 1) if o.get("traco") else 0)


def largura_texto(o: dict) -> float:
    return max(4.0, o["w"] - 2 * folga(o))


def altura_texto(o: dict, texto: str | None = None) -> float:
    return documento_texto(o, texto).size().height() * o["tam"] / FONTE_BASE + 2 * folga(o)


# ---------------------------------------------------------------- geometria

def ret(o: dict) -> QRectF:
    return QRectF(o["x"], o["y"], o["w"], o["h"]).normalized()


def giro(o: dict) -> QTransform:
    r = o.get("rot", 0)
    if not r:
        return QTransform()
    c = ret(o).center()
    return QTransform().translate(c.x(), c.y()).rotate(r).translate(-c.x(), -c.y())


def pontos_quads(o):
    for q in o["quads"]:
        yield [QPointF(q[i], q[i + 1]) for i in (0, 2, 6, 4)]  # ul, ur, lr, ll


def caixa(o: dict) -> QRectF:
    """Área total ocupada pelo objeto, com traço e rotação."""
    if "quads" in o:
        r = QRectF()
        for pts in pontos_quads(o):
            r = r.united(QPolygonF(pts).boundingRect())
        return r.adjusted(-1, -1, 1, 1)
    r = ret(o)
    m = 0.5
    if o["t"] in ("tinta", "marca"):
        m += o["esp"] / 2
    elif o["t"] == "forma":
        m += o["esp"] / 2 * (1 if o["forma"] not in ("triangulo", "losango", "estrela") else 2.2)
        if o["forma"] == "seta":
            m += o["esp"] * 3 + 4
    elif o["t"] == "texto" and o.get("traco"):
        m += o.get("esp", 1)
    return giro(o).mapRect(r.adjusted(-m, -m, m, m))


def caminho_forma(forma: str, r: QRectF) -> QPainterPath:
    p = QPainterPath()
    if forma == "retangulo":
        p.addRect(r)
    elif forma == "arredondado":
        k = min(r.width(), r.height()) * 0.18
        p.addRoundedRect(r, k, k)
    elif forma == "elipse":
        p.addEllipse(r)
    elif forma == "triangulo":
        p.addPolygon(QPolygonF([QPointF(r.center().x(), r.top()), r.bottomRight(), r.bottomLeft()]))
        p.closeSubpath()
    elif forma == "losango":
        c = r.center()
        p.addPolygon(QPolygonF([QPointF(c.x(), r.top()), QPointF(r.right(), c.y()),
                                QPointF(c.x(), r.bottom()), QPointF(r.left(), c.y())]))
        p.closeSubpath()
    elif forma == "estrela":
        c, pts = r.center(), []
        for i in range(10):
            k = 1 if i % 2 == 0 else 0.42
            a = -math.pi / 2 + i * math.pi / 5
            pts.append(QPointF(c.x() + math.cos(a) * r.width() / 2 * k,
                               c.y() + math.sin(a) * r.height() / 2 * k))
        p.addPolygon(QPolygonF(pts))
        p.closeSubpath()
    elif forma == "visto":
        p.moveTo(r.left(), r.top() + r.height() * .55)
        p.lineTo(r.left() + r.width() * .36, r.bottom())
        p.lineTo(r.right(), r.top())
    elif forma == "xis":
        p.moveTo(r.topLeft())
        p.lineTo(r.bottomRight())
        p.moveTo(r.topRight())
        p.lineTo(r.bottomLeft())
    return p


def tracos_abs(o: dict):
    """Traços à mão são guardados de 0 a 1 dentro da caixa, para poder redimensionar."""
    for t in o["tracos"]:
        yield [(o["x"] + t[i] * o["w"], o["y"] + t[i + 1] * o["h"]) for i in range(0, len(t), 2)]


def tracos_rel(pontos: list[list[tuple]]) -> dict:
    xs = [p[0] for t in pontos for p in t]
    ys = [p[1] for t in pontos for p in t]
    x, y = min(xs), min(ys)
    w, h = max(max(xs) - x, .01), max(max(ys) - y, .01)
    return {"x": x, "y": y, "w": w, "h": h,
            "tracos": [[round(v, 5) for p in t for v in ((p[0] - x) / w, (p[1] - y) / h)]
                       for t in pontos]}


def caminho_tinta(o: dict) -> QPainterPath:
    p = QPainterPath()
    for t in tracos_abs(o):
        p.moveTo(*t[0])
        if len(t) == 1:
            p.lineTo(t[0][0] + .01, t[0][1])
        elif len(t) == 2:
            p.lineTo(*t[1])
        else:
            for a, b in zip(t[1:-1], t[2:]):  # curva suave pelos pontos médios
                p.quadTo(a[0], a[1], (a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            p.lineTo(*t[-1])
    return p


# ---------------------------------------------------------------- assinatura

AVISOS_SELO = {"ocupada": tr("Há conteúdo nesta área: o selo não cabe"), "menor": tr("Área menor que o selo do gov.br"),
               "girada": tr("Assinatura girada: o selo não cabe")}


def partes_assinatura(o: dict) -> dict:
    """Área reservada ao selo, linha e textos dentro da caixa do objeto."""
    r = ret(o)
    y = r.top() + o["reserva"]
    tam = o.get("tam", 10)
    linhas = [o["nome"], *(["CPF: " + o["cpf"]] if o["cpf"] else []), *(x for x in (o.get("doc"), o.get("cargo")) if x)]
    return {"reserva": QRectF(r.left(), r.top(), r.width(), o["reserva"]), "y": y,
            "textos": [(QRectF(r.left(), y + 2 + i * tam * 1.3, r.width(), tam * 1.3), t, i == 0)
                       for i, t in enumerate(linhas)], "tam": tam}


def altura_assinatura(reserva: float, tam: float, cargo: bool) -> float:
    return reserva + 3 + tam * 1.3 * (3 if cargo else 2)


# ---------------------------------------------------------------- pintura

def _finitos(v) -> bool:
    if isinstance(v, (list, tuple)):
        return all(map(_finitos, v))
    return not isinstance(v, (int, float)) or math.isfinite(v) and abs(v) < 1e6


def serve(o, imagens=None) -> bool:
    """O objeto lido de um PDF está completo? A prova é medi-lo e pintá-lo uma vez, fora da tela."""
    try:
        if o["t"] not in TIPOS or not isinstance(o["id"], str) or not all(map(_finitos, o.values())):
            return False
        if o["t"] == "campo" and not campos.valido(o):
            return False
        caixa(o)
        giro(o)
        img = QImage(8, 8, QImage.Format_ARGB32_Premultiplied)
        p = QPainter(img)
        try:
            pintar(p, o, imagens)
            return True
        finally:
            p.end()
    except Exception:  # veio de fora: qualquer falha quer dizer que não serve
        return False


def pintar(p: QPainter, o: dict, imagens: Imagens | None = None, edicao=False,
           escuro=False, conflito=False):
    p.save()
    p.setBrush(Qt.NoBrush)  # quem chama pode ter deixado um pincel ativo
    p.setPen(Qt.NoPen)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setOpacity(p.opacity() * o.get("opac", 1))
    getattr(_Pintor, o["t"])(p, o, imagens, edicao, escuro, conflito)
    p.restore()


def cor_na_tela(cor: str, escuro: bool) -> QColor:
    """Na página escurecida, a cor escura clareia, como o texto do próprio PDF; senão, sumiria."""
    c = QColor(cor)
    if escuro and c.lightnessF() < .5:
        c = QColor.fromHslF(max(0, c.hslHueF()), c.hslSaturationF(), 1 - c.lightnessF() * .9)
    return c


def _multiplicar(p, cor, escuro):
    c = QColor(cor)
    if escuro:
        c.setAlphaF(.38)
    else:
        p.setCompositionMode(QPainter.CompositionMode_Multiply)
    return c


class _Pintor:
    @staticmethod
    def anon(p, o, im, ed, escuro, _):
        """Antes de salvar, dá para ver o que será apagado; na impressão e nas miniaturas, já sai preto."""
        r = ret(o)
        if not ed:
            p.setRenderHint(QPainter.Antialiasing, False)
            p.fillRect(r, Qt.black)
            return
        p.fillRect(r, QColor(20, 22, 28, 150) if not escuro else QColor(0, 0, 0, 170))
        t = QBrush(QColor(255, 255, 255, 90), Qt.BDiagPattern)
        t.setTransform(QTransform().scale(.5, .5))
        p.fillRect(r, t)
        p.setPen(QPen(QColor("#D62F2F"), .9))
        p.drawRect(r)

    @staticmethod
    def grifo(p, o, im, ed, escuro, _):
        c = _multiplicar(p, o["cor"], escuro)
        cam = QPainterPath()
        cam.setFillRule(Qt.WindingFill)
        for pts in pontos_quads(o):
            cam.addPolygon(QPolygonF(pts))
            cam.closeSubpath()
        p.fillPath(cam, c)

    @staticmethod
    def _linha_quads(p, o, k, escuro):
        for ul, ur, lr, ll in pontos_quads(o):
            alt = math.hypot(ll.x() - ul.x(), ll.y() - ul.y())
            p.setPen(QPen(cor_na_tela(o["cor"], escuro), max(.7, alt * .07), Qt.SolidLine, Qt.FlatCap))
            p.drawLine(ul + (ll - ul) * k, ur + (lr - ur) * k)

    @staticmethod
    def sublinhado(p, o, im, ed, escuro, _):
        _Pintor._linha_quads(p, o, .96, escuro)

    @staticmethod
    def riscado(p, o, im, ed, escuro, _):
        _Pintor._linha_quads(p, o, .55, escuro)

    @staticmethod
    def marca(p, o, im, ed, escuro, _):
        c = _multiplicar(p, o["cor"], escuro)
        p.setTransform(giro(o), True)
        p.setPen(QPen(c, o["esp"], Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
        p.drawPath(caminho_tinta(o))

    @staticmethod
    def tinta(p, o, im, ed, escuro, _):
        p.setTransform(giro(o), True)
        p.setPen(QPen(cor_na_tela(o["cor"], escuro), o["esp"], Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(caminho_tinta(o))

    @staticmethod
    def forma(p, o, im, ed, escuro, _):
        p.setTransform(giro(o), True)
        cor = cor_na_tela(o["cor"], escuro)
        caneta = QPen(cor, o["esp"], Qt.SolidLine, Qt.RoundCap, Qt.MiterJoin)
        p.setPen(caneta if o["esp"] > 0 else Qt.NoPen)
        if o["forma"] in LINHAS:
            a, b = QPointF(o["x"], o["y"]), QPointF(o["x"] + o["w"], o["y"] + o["h"])
            if o["forma"] == "seta":
                comp = math.hypot(o["w"], o["h"]) or 1
                ux, uy = o["w"] / comp, o["h"] / comp
                k = min(o["esp"] * 3 + 4, comp)
                base = QPointF(b.x() - ux * k, b.y() - uy * k)
                p.drawLine(a, base)
                p.setPen(Qt.NoPen)
                p.setBrush(cor)
                p.drawPolygon(QPolygonF([b, QPointF(base.x() - uy * k * .5, base.y() + ux * k * .5),
                                         QPointF(base.x() + uy * k * .5, base.y() - ux * k * .5)]))
            else:
                p.drawLine(a, b)
            return
        if o.get("fundo") and o["forma"] not in ("visto", "xis"):
            p.setBrush(QColor(o["fundo"]))
        p.drawPath(caminho_forma(o["forma"], ret(o)))

    @staticmethod
    def texto(p, o, im, ed, escuro, _):
        p.setTransform(giro(o), True)
        r = ret(o)
        if o.get("fundo"):
            p.fillRect(r, QColor(o["fundo"]))
        if o.get("traco"):
            p.setPen(QPen(cor_na_tela(o["traco"], escuro), o.get("esp", 1), Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
            p.drawRect(r)
        if ed == "digitando":
            return
        f = folga(o)
        p.translate(r.left() + f, r.top() + f)
        k = o["tam"] / FONTE_BASE
        p.scale(k, k)
        if escuro and not o.get("fundo"):
            o = {**o, "cor": cor_na_tela(o.get("cor", "#000000"), True).name()}
        documento_texto(o).drawContents(p)

    @staticmethod
    def imagem(p, o, im, *_):
        p.setTransform(giro(o), True)
        img = im.pegar(o["img"])
        if not img.isNull():
            p.drawImage(ret(o), img)

    @staticmethod
    def nota(p, o, *_):
        r = ret(o)
        p.setPen(QPen(QColor("#6b5a00"), .8))
        p.setBrush(QColor(o["cor"]))
        cam = QPainterPath()
        cam.addRoundedRect(QRectF(r.left(), r.top(), r.width(), r.height() * .78), 2.5, 2.5)
        bico = QPainterPath()
        bico.addPolygon(QPolygonF([QPointF(r.left() + r.width() * .22, r.top() + r.height() * .72),
                                   QPointF(r.left() + r.width() * .25, r.bottom()),
                                   QPointF(r.left() + r.width() * .55, r.top() + r.height() * .72)]))
        bico.closeSubpath()
        p.drawPath(cam.united(bico))
        for i in range(3):
            y = r.top() + r.height() * (.2 + .19 * i)
            p.drawLine(QPointF(r.left() + r.width() * .2, y), QPointF(r.right() - r.width() * .2, y))

    @staticmethod
    def assinatura(p, o, im, ed, escuro, conflito):
        partes = partes_assinatura(o)
        r = ret(o)
        if ed:
            res = partes["reserva"]
            cor = QColor("#c0392b" if conflito else "#8A4F1D")
            fundo = QColor(cor)
            fundo.setAlphaF(.09)
            p.fillRect(res, fundo)
            p.setPen(QPen(cor, .8, Qt.DashLine))
            p.drawRect(res.adjusted(.5, .5, -.5, -.5))
            f = fonte_de("Segoe UI")
            f.setPixelSize(8)
            p.setFont(f)
            p.drawText(res, Qt.AlignCenter | Qt.TextWordWrap,
                       AVISOS_SELO.get(conflito, tr("Área do selo gov.br\n(não aparece no PDF)")))
        p.setPen(QPen(cor_na_tela("#000000", escuro), .8, Qt.SolidLine, Qt.FlatCap))
        p.drawLine(QPointF(r.left(), partes["y"]), QPointF(r.right(), partes["y"]))
        k = partes["tam"] / FONTE_BASE
        for area, t, forte in partes["textos"]:
            p.save()
            p.translate(area.center())
            f = fonte_de("Arial", forte)
            p.setFont(f)
            larg = p.fontMetrics().horizontalAdvance(t) * k
            kk = k * min(1, area.width() / larg) if larg else k
            p.scale(kk, kk)
            meia = QRectF(-area.width() / kk / 2, -area.height() / kk / 2,
                          area.width() / kk, area.height() / kk)
            p.drawText(meia, Qt.AlignCenter | Qt.TextDontClip, t)
            p.restore()

    # ------------------------------------------------------------ campos de formulário
    @staticmethod
    def campo(p, o, im, ed, escuro, _):
        p.setTransform(giro(o), True)
        r, tipo = ret(o), o["tipo"]
        montar = ed == "montar"
        redondo = tipo == "opcao"
        desenhar = p.drawEllipse if redondo else p.drawRect
        cor = cor_na_tela(o["cor"], escuro and not o["fundo"])
        if o["fundo"]:
            p.setBrush(QColor(o["fundo"]))
            desenhar(r)
        if ed and (montar or not campos.bloqueado(o) and tipo != "botao"):
            p.setBrush(QColor(70, 130, 220, 55 if montar else 38))
            p.setPen(QPen(QColor(70, 130, 220, 170), .6, Qt.DashLine) if montar and not o["traco"] else Qt.NoPen)
            desenhar(r.adjusted(.3, .3, -.3, -.3))
        esp = o["esp"] if o["traco"] else 0
        if ed and not montar and o["obrig"] and campos.vazio(o["valor"]) or ed and campos.erro(o):
            p.setPen(QPen(QColor("#d62f2f"), 1.1))
            p.setBrush(Qt.NoBrush)
            desenhar(r.adjusted(.55, .55, -.55, -.55))
        elif esp:
            p.setPen(QPen(QColor(o["traco"]), esp, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
            p.setBrush(Qt.NoBrush)
            desenhar(r.adjusted(esp / 2, esp / 2, -esp / 2, -esp / 2))
        p.setClipRect(r)
        dentro = r.adjusted(esp + 2, esp, -esp - 2, -esp)
        if tipo in campos.MARCAVEIS:
            if o["valor"] and (tipo == "caixa" or o["valor"] == o["liga"]):
                m = min(r.width(), r.height())
                alvo = QRectF(r.center().x() - m * .28, r.center().y() - m * .28, m * .56, m * .56)
                if redondo:
                    p.setPen(Qt.NoPen)
                    p.setBrush(cor)
                    p.drawEllipse(alvo.adjusted(m * .03, m * .03, -m * .03, -m * .03))
                else:
                    p.setPen(QPen(cor, max(.9, m * .12), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    p.setBrush(Qt.NoBrush)
                    p.drawPath(caminho_forma(o["marca"], alvo))
        elif tipo == "multi":
            tam = tam_multi(o)
            for k, t in enumerate(o["opcoes"]):
                linha = QRectF(dentro.left(), r.top() + recuo_multi(o) + k * tam * 1.3, dentro.width(), tam * 1.3)
                if t in o["valor"]:
                    p.fillRect(linha.adjusted(-1, 0, 1, 0), QColor(153, 193, 218, 170))
                _linha(p, t, linha, {**o, "tam": tam}, cor)
        elif tipo == "botao":
            _linha(p, o["rotulo"], dentro, o, cor)
        elif tipo == "assina":
            if ed:
                _linha(p, tr("Assinatura digital"), dentro, {**o, "tam": 0, "alinhar": "centro"}, QColor("#5a6b85"))
        else:
            if tipo == "lista" and ed:  # a seta só aparece na tela, como nos outros leitores
                m = min(7, r.height() * .35)
                c = QPointF(r.right() - m - 2, r.center().y())
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#5a6b85"))
                p.drawPolygon(QPolygonF([c + QPointF(-m / 2, -m / 4), c + QPointF(m / 2, -m / 4), c + QPointF(0, m / 3)]))
                dentro.setRight(c.x() - m / 2 - 2)
            texto = campos.mostrar(o)
            if texto:
                (_paragrafo if tipo == "longo" else _linha)(p, texto, dentro, o, cor)
            elif montar:
                _linha(p, o["nome"], dentro, {**o, "tam": min(9, r.height() * .6)}, QColor("#5a6b85"))


def tam_multi(o: dict) -> float:
    """Letra da lista com várias respostas: a escolhida, ou a que faz todas caberem."""
    return o["tam"] or min(11, max(4, (o["h"] - 2 * recuo_multi(o)) / max(1, len(o["opcoes"])) / 1.3))


def recuo_multi(o: dict) -> float:
    return (o["esp"] if o["traco"] else 0) + 1


def tamanho_linha(o: dict, texto: str, area: QRectF) -> float:
    """Tamanho da letra: o escolhido, ou o maior que cabe."""
    if o["tam"]:
        return o["tam"]
    f = fonte_de(o["fonte"], o["negrito"])
    larg = QFontMetricsF(f).horizontalAdvance(texto) / FONTE_BASE or .01
    return max(4.0, min(12.0, area.height() * .68, area.width() / larg))


def _linha(p, texto, area, o, cor):
    k = tamanho_linha(o, texto, area) / FONTE_BASE
    p.save()
    p.setPen(cor)
    p.setFont(fonte_de(o["fonte"], o["negrito"]))
    p.translate(area.topLeft())
    p.scale(k, k)
    p.drawText(QRectF(0, 0, area.width() / k, area.height() / k),
               ALINHAR.get(o["alinhar"], Qt.AlignLeft) | Qt.AlignVCenter | Qt.TextSingleLine | Qt.TextDontClip, texto)
    p.restore()


def _paragrafo(p, texto, area, o, cor):
    tam = o["tam"]
    if not tam:
        for tam in (12, 11, 10, 9, 8, 7, 6, 5, 4):
            d = documento_texto({**o, "tam": tam, "w": area.width() + 6, "traco": ""}, texto)
            if d.size().height() * tam / FONTE_BASE <= area.height() - 2:
                break
    d = documento_texto({**o, "tam": tam, "w": area.width() + 6, "traco": "", "cor": cor.name()}, texto)
    p.save()
    p.translate(area.left(), area.top() + 1.5)
    p.scale(tam / FONTE_BASE, tam / FONTE_BASE)
    d.drawContents(p)
    p.restore()
