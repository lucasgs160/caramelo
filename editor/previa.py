"""Prévia do destino de um link interno: citação, figura, tabela ou nota, sem sair de onde se está lendo."""
from __future__ import annotations

import math
import re
import unicodedata

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from . import campos, fixos, pintura, tema
from .anonimizar import por_cima
from .idioma import tr
from .tardio import np

ESPERA = 400  # ms com o mouse parado
LARGURA, ALTURA, ALTURA_FIGURA = 520, 260, 340  # do recorte, em pontos da tela
MINIMO = 90  # com menos espaço que isso, fica só a dica com o número da página
FOLGA, MARGEM, RODAPE, BORDA = 8, 8, 26, 5  # BORDA: papel acima e abaixo do recorte
TRECHO = 170  # altura do recorte de texto, em pontos da página
MAIOR = 1.5  # pontos da tela por ponto da página
ANALISE = 2e6  # pixels da imagem usada para achar o recorte: uma página enorme encheria a memória
LEGENDA = r"(?:fig|tab|quadro|cuadro|graf|graph|chart|esquema|schem|imag|box|encadr)[a-z]*"


def _simples(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).casefold()


# ==================================================================== sumário
def marcar_sumario(links: list[dict], letras) -> None:
    """Põe em cada link `sumario`: se é uma linha de sumário, onde a prévia só atrapalharia.

    Uma linha de sumário é o link inteiro, ou só o número no fim dela. São ao menos três, e os destinos seguem a ordem do documento."""
    linhas = []
    lugar = np.array([((t.x0 + t.x1) / 2, (t.y0 + t.y1) / 2, t.x0) for t in letras]).reshape(-1, 3)
    for k in links:
        k["sumario"] = False
        if k["pagina"] is None:
            continue
        r = k["ret"]
        na_linha = np.flatnonzero((lugar[:, 1] >= r.top()) & (lugar[:, 1] <= r.bottom()))
        no_link = (lugar[na_linha, 0] >= r.left() - 1) & (lugar[na_linha, 0] <= r.right() + 1)
        d = "".join(letras[n].c for n in na_linha[no_link]).strip()
        f = "".join(letras[n].c for n in na_linha[~no_link])
        depois = any(letras[n].c.isalnum() for n in na_linha[~no_link & (lugar[na_linha, 2] >= r.right())])
        numero = bool(re.fullmatch(r"\d+|[ivxlc]+", d, re.I))
        if d and re.fullmatch(r"[\W\d_ivxlc]*", f, re.I) and not (numero and not f.strip()):
            linhas.append((k, None))
        elif numero and not depois and f.strip():
            linhas.append((k, r.right()))
    fins = sorted(x for _, x in linhas if x is not None)
    if fins:  # os números de página de um sumário terminam no mesmo ponto; os das citações, não
        meio = fins[len(fins) // 2]
        linhas = [(k, x) for k, x in linhas if x is None or abs(x - meio) <= 4]
    destinos = [(k["pagina"], k["y"]) for k, _ in sorted(linhas, key=lambda u: (round(u[0]["ret"].center().y()), u[0]["ret"].x()))]
    passos = list(zip(destinos, destinos[1:]))
    if len(set(destinos)) >= 3 and sum(a <= b for a, b in passos) >= .9 * len(passos):
        for k, _ in linhas:
            k["sumario"] = True


# ==================================================================== recorte
def _vaos(vazio) -> list[tuple[int, int]]:
    """Trechos seguidos de verdadeiros: [(início, fim)]."""
    v = np.diff(np.concatenate(([0], vazio.astype(np.int8), [0])))
    return list(zip(np.flatnonzero(v == 1).tolist(), np.flatnonzero(v == -1).tolist()))


def _tinta(img):
    """Onde há conteúdo, um elemento por ponto da página. O fundo é a cor que mais aparece."""
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, : img.width() * 3]
    cinza = a.reshape(img.height(), img.width(), 3).mean(axis=2).astype(np.int16)
    return np.abs(cinza - int(np.bincount(cinza.ravel(), minlength=256).argmax())) > 40


def _coluna(tinta, x, a: int, b: int) -> tuple[int, int]:
    """Em página de duas colunas, a do destino. Uma tabela larga em página de uma coluna não conta."""
    cheias = np.flatnonzero(tinta.any(axis=0))
    if x is None or not len(cheias) or x < cheias[0] - 30:  # um x na borda do papel não diz a coluna
        return 0, tinta.shape[1]
    esq, larg = int(cheias[0]), int(cheias[-1] - cheias[0])
    faixa = tinta[a:b].any(axis=0)
    com_algo = max(1, int(tinta.any(axis=1).sum()))
    for i, f in _vaos(~faixa):
        if f - i < 8 or not esq + larg * .35 < (i + f) / 2 < esq + larg * .65 or not faixa[:i].any() or not faixa[f:].any():
            continue
        m = (i + f) // 2
        if tinta[:, m - 2: m + 2].any(axis=1).sum() < .4 * com_algo:
            return (m, tinta.shape[1]) if x >= i - 3 else (0, m)
    return 0, tinta.shape[1]


def _linhas(letras, a, b) -> list[tuple]:
    """(alto, pé, texto, esquerda, direita) das linhas que estão na coluna, de cima para baixo."""
    d: dict = {}
    for t in letras:
        if a <= (t.x0 + t.x1) / 2 <= b and not t.c.isspace():
            d.setdefault(t.linha, []).append(t)
    todas = {}
    for t in letras:
        if t.linha in d:
            todas.setdefault(t.linha, []).append(t.c)
    return sorted((min(t.y0 for t in g), max(t.y1 for t in g), "".join(todas[n]).strip(), min(t.x0 for t in g), max(t.x1 for t in g)) for n, g in d.items())


def _procurar(linhas, texto: str, y: float):
    """O que o link cita, achado na página de destino: ("inicio", linha) da referência ou ("legenda", linha) da figura ou tabela."""
    texto = _simples(texto)
    palavras = re.findall(r"\w+", texto)
    if not palavras:
        return None
    so_numero = all(p.isdigit() for p in palavras)
    legenda = re.match(LEGENDA + r"\W*\d", texto)
    numero = re.search(r"\d+(?:\.\d+)*", texto)  # "2.3" é a figura 3 do capítulo 2
    outro = r"(?!\d|\.\d)"  # a figura 2 não é a 21 nem a 2.1
    alvo = numero[0] if so_numero else palavras[0]
    if not legenda and (so_numero or len(alvo) > 2):
        fim = outro if so_numero else r"(?!\w)"  # o número de uma nota vem colado ao texto dela
        perto = [u for u in linhas if y - 14 <= u[0] <= y + 40 and re.match(r"\W*" + re.escape(alvo) + fim, _simples(u[2]))]
        if perto:
            return "inicio", min(perto, key=lambda u: abs(u[0] - y))
    if numero and (legenda or so_numero):
        for u in linhas:
            m = re.match(rf"({LEGENDA})\W*0*{re.escape(numero[0])}{outro}", _simples(u[2]))
            if m and y - 20 <= u[0] <= y + 420 and (not legenda or m[1][:3] == palavras[0][:3]):
                return "legenda", u
    return None


def _figura(linhas, u, y: float, tem) -> tuple[float, float]:
    """(alto, pé) da figura ou tabela com a legenda `u`. A legenda pode vir acima ou abaixo dela."""
    corrido = .95 * max(v[4] - v[3] for v in linhas)  # linha de texto corrido: quase tão larga quanto a maior
    pe = u[1]
    for v in linhas:  # legenda de várias linhas
        if u[0] < v[0] and v[0] - pe < 4:
            pe = max(pe, v[1])
    if u[0] > y + 20:  # o destino é o alto da figura, e a legenda vem depois
        return y, pe
    acima = [v for v in linhas if v[1] <= u[0] + 2 and v[4] - v[3] >= corrido]
    abaixo = [v for v in linhas if v[0] >= pe - 2 and v[4] - v[3] >= corrido]
    fim = acima[-1][1] if acima else 0.0
    for v in linhas:  # o resto do parágrafo, depois da última linha cheia
        if acima and v[1] > fim and v[0] - fim < 4 and v[1] <= u[0] + 2:
            fim = v[1]
    texto_acima = not tem[int(fim) + 2: max(0, int(u[0]) - 2)].any()  # nada entre o texto e a legenda: a figura está do outro lado
    texto_abaixo = bool(abaixo) and not tem[int(pe) + 3: int(abaixo[0][0]) - 2].any()
    nada_abaixo = not tem[int(pe) + 3: int(pe) + 60].any()
    tabela = _simples(u[2]).startswith(("tab", "quadro", "cuadro", "box", "encadr"))
    if nada_abaixo or texto_acima == texto_abaixo:
        sobe = nada_abaixo or not tabela
    else:
        sobe = texto_abaixo
    if not sobe:
        return u[0], min(abaixo[0][0] - 4 if abaixo else len(tem), pe + 420)
    return max(fim + 2, u[0] - 420), pe


def _corte(conta, i: int, alcance: int) -> int:
    """Onde cortar perto de `i`, subindo: em um vazio ou, se as linhas são muito juntas, onde há menos conteúdo."""
    v = conta[max(0, i - alcance): i + 1][::-1]
    return i - int(np.argmin(v)) if len(v) else i


def _comeco(tem, i: int) -> int:
    """O alto da linha achada. O retângulo das letras pode invadir a linha de cima ou, em uma equação, ficar abaixo do alto dela."""
    vazias = [j for j in range(max(0, i - 14), min(len(tem), i + 5)) if not tem[j]]
    return min(vazias, key=lambda j: abs(j - i)) if vazias else i


def recortar(img, letras, texto: str, x, y: float, larg_tela: int = LARGURA, alt_tela: int = ALTURA) -> tuple[QRectF, bool]:
    """O pedaço da página a mostrar, e se precisa caber inteiro, como uma figura ou a própria página. `img`: um ponto da tela por ponto da página."""
    tinta = _tinta(img)
    alt, larg = tinta.shape
    y = max(0.0, min(float(y), alt - 12.0))
    a, b = _coluna(tinta, x, int(max(0, y - 4)), int(min(alt, y + TRECHO)))
    linhas = _linhas(letras, a, b)
    achado = _procurar(linhas, texto, y)
    figura = bool(achado and achado[0] == "legenda")
    if figura:
        ini, fim = _figura(linhas, achado[1], y, tinta[:, a:b].any(axis=1))
        meio = a or b
        if meio < larg and tinta[int(ini): int(fim), max(0, meio - 2): meio + 2].any(axis=1).sum() > 12:  # ocupa as duas colunas
            a, b = 0, larg
    else:
        ini = achado[1][0] if achado else y
        fim = ini + TRECHO
        if achado and (a, b) == (0, larg):  # o link não disse a coluna; a linha achada diz
            a, b = _coluna(tinta, achado[1][3], int(max(0, ini - 4)), int(min(alt, fim)))
    conta = tinta[:, a:b].sum(axis=1)
    tem = conta > 0
    i = int(max(0, min(ini, alt - 1)))
    if not figura:
        i = _comeco(tem, i) if achado else _corte(conta, i, 16)
    f = max(i + 12, int(min(alt, fim)))
    if not figura:
        lados = np.flatnonzero(tinta[i:f, a:b].any(axis=0))
        k = min(larg_tela / (int(lados[-1] - lados[0]) + 21), MAIOR) if len(lados) else MAIOR
        f = max(i + 12, _corte(conta, min(f, alt - 1, i + int(min(alt_tela, ALTURA) / k) - 6), 16))
    cheias = np.flatnonzero(tem[i:f])
    if not len(cheias):  # o destino é um espaço em branco
        return QRectF(0, 0, larg, alt), True
    i, f = i + int(cheias[0]), i + int(cheias[-1]) + 1  # tira o vazio de cima e o de baixo
    lados = np.flatnonzero(tinta[i:f, a:b].any(axis=0))
    if len(lados):
        a, b = a + int(lados[0]), a + int(lados[-1]) + 1
    for _ in range(3):  # uma folga, sem encostar na linha vizinha: o arredondamento mostraria um pedaço dela
        i -= bool(i > 1 and not tem[i - 2: i].any())
        f += bool(f < alt - 1 and not tem[f: f + 2].any())
    r = QRectF(a, i, b - a, f - i).adjusted(-10, 0, 10, 0)
    if r.width() < 150:  # uma palavra sozinha ficaria enorme
        r.setWidth(150)
    return r & QRectF(0, 0, larg, alt), figura


def desenhar(acervo, pag, texto, x, y, larg: int, alt: int, dpr: float):
    """(imagem, recorte em pontos da página, pontos da tela por ponto da página). `y` nulo: o link só diz a página."""
    if y is None or pag.rot % 360:
        r, figura = QRectF(0, 0, *pag.tam), True
    else:
        e, letras = min(1.0, math.sqrt(ANALISE / (pag.w * pag.h))), acervo.letras(pag)
        if e < 1:
            letras = [t._replace(x0=t.x0 * e, y0=t.y0 * e, x1=t.x1 * e, y1=t.y1 * e) for t in letras]
        r, figura = recortar(acervo.desenhar(pag, e), letras, texto, None if x is None else x * e, y * e, larg, alt)
        r = QRectF(r.x() / e, r.y() / e, r.width() / e, r.height() / e) & QRectF(0, 0, *pag.tam)
    k = min(larg / r.width(), MAIOR, alt / r.height() if figura else MAIOR)
    return acervo.desenhar(pag, k * dpr, r), r, k


# ==================================================================== cartão
class Cartao(QWidget):
    """O recorte e o número da página. Não recebe o mouse: o clique continua no link."""

    def __init__(self, pai):
        super().__init__(pai)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self.img = None
        self.hide()

    def mostrar(self, img, numero: int, link: QRect, area: QRect):
        self.img, self.rodape = img, tr("Página {0}", numero)
        self.setAccessibleName(self.rodape)
        t = img.deviceIndependentSize().toSize()
        larg = max(t.width(), self.fontMetrics().horizontalAdvance(self.rodape) + 24) + 2
        alt = t.height() + 2 * BORDA + RODAPE
        x = max(area.left() + MARGEM, min(link.left() - 12, area.right() - MARGEM - larg))
        y = link.bottom() + FOLGA
        if y + alt > area.bottom() - MARGEM and link.top() - area.top() > area.bottom() - link.bottom():
            y = link.top() - FOLGA - alt
        self.setGeometry(x, y, larg, alt)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        forma = QPainterPath()
        forma.addRoundedRect(r, 8, 8)
        p.fillPath(forma, QColor(tema.C["campo"]))
        p.setClipPath(forma)
        pe = self.height() - RODAPE
        p.fillRect(QRectF(0, 0, self.width(), pe), self.img.pixelColor(0, 0))
        p.drawImage(QPoint(1, BORDA), self.img)
        p.setPen(QColor(tema.C["borda"]))
        p.drawLine(0, pe, self.width(), pe)
        p.setPen(QColor(tema.C["fraco"]))
        p.drawText(QRect(12, pe, self.width() - 24, RODAPE), Qt.AlignVCenter | Qt.AlignLeft, self.rodape)
        p.setClipping(False)
        p.setPen(QPen(QColor(tema.C["contorno"]), 1))
        p.drawPath(forma)


class PreviaDeLinks:
    """Parte da área de leitura que mostra a prévia ao parar o mouse em um link interno."""

    def _preparar_previa(self):
        self.cartao = Cartao(self.viewport())
        self._espia: dict | None = None  # link sob o mouse; com "chave" depois que a prévia foi pedida
        self._pedidos = 0
        self._hora = QTimer(self, singleShot=True, interval=ESPERA)
        self._hora.timeout.connect(self._pedir_previa)

    def _espiar(self, pos):
        """O mouse passou por aqui, sem nenhum botão apertado."""
        it, p = self.pagina_em(pos) if self.ferramenta in ("selecionar", "mao") and not self._espaco and not self.editor else (None, None)
        k = self.link_em(it, p) if it else None
        if not k or k["pagina"] is None:
            self.fechar_previa()
        elif self._espia and self._espia["k"] is k:
            self._espia["p"] = p
            if self._hora.isActive():
                self._hora.start()
        else:
            self.fechar_previa()
            self._espia = {"it": it, "k": k, "p": p}
            self._hora.start()

    def fechar_previa(self):
        if self._espia:
            self._espia = None
            self._hora.stop()
            self.cartao.hide()
            self.desenhista.descartar(lambda c: c[0] != "previa")

    def dispensar_previa(self) -> bool:
        """Esc: some e só volta depois que o mouse sair do link. Falso se não havia prévia à vista."""
        if self.cartao.isHidden():
            return False
        self.cartao.hide()
        self._espia.pop("chave", None)
        return True

    def _pedir_previa(self):
        e = self._espia
        if not e or self._acao:
            return
        it, k = e["it"], e["k"]
        x = self._destino(it, k)
        if not x or self._dica_objeto(it, e["p"]):
            return
        letras = self.aba.acervo.letras(it.pag)
        if "sumario" not in k:
            marcar_sumario(self.aba.acervo.links(it.pag), letras)
        if k["sumario"]:
            return
        area, link = self.viewport().rect(), self.na_tela(it, k["ret"])
        alt = max(area.bottom() - link.bottom(), link.top() - area.top()) - FOLGA - MARGEM - RODAPE - 2 * BORDA - 1
        larg = min(LARGURA, area.width() - 2 * MARGEM - 2)
        if alt < MINIMO or larg < MINIMO:
            return
        texto = "".join(t.c for t in letras if k["ret"].contains((t.x0 + t.x1) / 2, (t.y0 + t.y1) / 2))
        self._pedidos += 1
        e["chave"], e["alvo"] = ("previa", self._pedidos), x
        self.desenhista.pedir(e["chave"], -2, x.pag, (texto, k["x"], k["y"] if k["altura"] else None, larg, min(alt, ALTURA_FIGURA),
                                                      self.viewport().devicePixelRatioF()), None, self.pagina_escura)

    def _chegou_previa(self, chave, feito):
        e = self._espia
        if not e or e.get("chave") != chave:
            return
        if not feito:
            del e["chave"]
            return
        img, r, k = feito
        dpr = self.viewport().devicePixelRatioF()
        img.setDevicePixelRatio(dpr)
        pag, escuro, est = e["alvo"].pag, self.pagina_escura, self.aba.estado
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(k, k)
        p.translate(-r.topLeft())
        fixos.pintar(p, est, pag, escuro)
        p.setTransform(e["alvo"].transf, True)
        for o in por_cima(campos.filtrar(est, est.da_pagina(pag.uid))):  # como nas miniaturas: a tarja ainda não salva já cobre
            pintura.pintar(p, o, self.aba.imagens, escuro=escuro)
        p.end()
        QToolTip.hideText()
        self.cartao.mostrar(img, e["alvo"].i + 1, self.na_tela(e["it"], e["k"]["ret"]), self.viewport().rect())
