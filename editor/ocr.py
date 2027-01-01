"""Reconhecimento de texto em páginas escaneadas: com o OCR que já vem no Windows ou, nos outros sistemas, com o Tesseract.

Tudo roda no computador, sem internet. O resultado de cada página é uma lista de linhas:
    {"t": tamanho da letra, "d": [dx, dy], "p": [[palavra, x, y, largura], ...]}
em pontos da página sem rotação; x e y são o início da linha de base da palavra.
"""
from __future__ import annotations

import functools
import math
import re
import statistics
import threading
import unicodedata

from PySide6.QtCore import QObject, QPointF, Signal
from PySide6.QtGui import QImage, QTransform

from . import pintura, tesseract
from .idioma import ATUAL, tr
from .local import WINDOWS
from .tardio import np

PPP = 250  # resolução com menos erros nos testes
MAIOR = 9000 if WINDOWS else 6000  # o OCR do Windows aceita até 10.000 pontos de imagem por lado; o Tesseract, mais, mas gasta memória e tempo demais
TESSERACT = not WINDOWS
_local = threading.local()


def motivo_indisponivel() -> str:
    """Vazio quando o OCR pode ser usado."""
    if TESSERACT:
        return "" if tesseract.pasta() else tr("Faltam os arquivos do reconhecimento de texto. Instale o Caramelo de novo.")
    try:
        from winrt.windows.media.ocr import OcrEngine
        if not list(OcrEngine.available_recognizer_languages):
            return tr("O Windows não tem nenhum idioma de reconhecimento de texto instalado.")
    except Exception as e:
        return tr("O reconhecimento de texto do Windows não está disponível neste computador.\n{0}", e)
    return ""


def sem_o_idioma() -> str:
    """O idioma que será usado no lugar do idioma do app, ou vazio se ele está instalado no Windows."""
    if TESSERACT:
        return ""
    from winrt.windows.media.ocr import OcrEngine
    ids = list(OcrEngine.available_recognizer_languages)
    return "" if not ids or any(i.language_tag.lower().startswith(ATUAL) for i in ids) else ids[0].display_name


def _motor():
    """Um motor por thread, no idioma do app quando houver."""
    if not hasattr(_local, "motor"):
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
        tags = [i.language_tag for i in OcrEngine.available_recognizer_languages]
        tags.sort(key=lambda t: (not t.lower().startswith(ATUAL), ATUAL == "pt" and t != "pt-BR"))
        motor = OcrEngine.try_create_from_language(Language(tags[0])) if tags else None
        if not motor:
            raise RuntimeError(tr("O Windows não conseguiu iniciar o reconhecimento de texto."))
        _local.motor = motor
    return _local.motor


def _ler(cinza: np.ndarray):
    """(ângulo do texto, [[(palavra, x, y, largura, altura), ...], ...]) em pixels."""
    if TESSERACT:
        rodada = getattr(_local, "rodada", None)
        if not (getattr(_local, "ajudante", None) and _local.ajudante.vivo()):
            _local.ajudante = tesseract.Ajudante(ATUAL)
            if rodada:
                rodada.ajudantes.append(_local.ajudante)
        if rodada and rodada.descartada:  # depois de anotar o ajudante: ou esta conferência vê o aviso, ou quem avisou vê o ajudante
            raise RuntimeError("descartada")
        return _local.ajudante.ler(cinza)
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    alt, larg = cinza.shape
    b = SoftwareBitmap.create_copy_from_buffer(cinza.tobytes(), BitmapPixelFormat.GRAY8, larg, alt)
    r = _motor().recognize_async(b).get()
    linhas = []
    for ln in r.lines:
        ps = []
        for p in ln.words:
            q = p.bounding_rect
            ps.append((p.text, q.x, q.y, q.width, q.height))
        linhas.append(ps)
    return r.text_angle or 0.0, linhas


_boas = tesseract.boas


# ---------------------------------------------------------------- medidas das letras
_fontes, _medidas = [], {}


def _medida(c: str):
    """(avanço, topo, base) da letra para tamanho 1."""
    if c not in _medidas:
        if not _fontes:
            import pymupdf
            _fontes.extend((pymupdf.Font("helv"), pymupdf.Font("tiro")))
        h, t = _fontes
        g = ord(c)
        if not h.has_glyph(g):
            g = ord("n")
        a, b = h.glyph_bbox(g), (t if t.has_glyph(g) else h).glyph_bbox(g)
        _medidas[c] = (h.glyph_advance(g), (a.y1 + b.y1) / 2, (a.y0 + b.y0) / 2)
    return _medidas[c]


def avancos(palavra: str, tam: float, larg: float) -> tuple[list, float]:
    """Largura de cada letra e o espaço extra entre elas, para a palavra ocupar `larg`."""
    n = [_medida(c)[0] * tam for c in palavra]
    extra = (larg - sum(n)) / len(n)
    return [a + extra for a in n], extra


# ---------------------------------------------------------------- arrumação
def _juntar_numeros(ps, vao):
    """O OCR às vezes parte números: "1 ,248" e "8, I" voltam a ser "1,248" e "8,1"."""
    saida = []
    for p in ps:
        if saida:
            a = saida[-1]
            perto = p[1] - a[1] - a[3] < vao
            t = None
            if perto and re.fullmatch(r"[.,]\d+\S*", p[0]) and re.search(r"(\d|^[IlO])$", a[0]):
                t = {"I": "1", "l": "1", "O": "0"}.get(a[0], a[0]) + p[0]
            elif perto and re.search(r"\d[.,]$", a[0]) and re.fullmatch(r"(\d+\S*|[IlO])", p[0]):
                t = a[0] + {"I": "1", "l": "1", "O": "0"}.get(p[0], p[0])
            if t:
                y = min(a[2], p[2])
                saida[-1] = (t, a[1], y, p[1] + p[3] - a[1], max(a[2] + a[4], p[2] + p[4]) - y)
                continue
        saida.append(p)
    return saida


def _linha(ps, vao, mapa: QTransform, k: float):
    """Linha em pixels -> linha na página. `k`: pixels por ponto."""
    ps = [p for p in _juntar_numeros(ps, vao) if p[0].strip() and p[3] > 0 and p[4] > 0]
    if not ps:
        return None
    tams, m = [], []
    for t, _, _, _, h in ps:
        md = [_medida(c) for c in t]
        topo, base = max(v[1] for v in md), min(v[2] for v in md)
        m.append(base)
        if topo - base > .3:  # traços e pontos não dizem o tamanho da letra
            tams += [h / (topo - base)] * len(t)
    tam = statistics.median(tams) if tams else max(p[4] for p in ps)
    base = statistics.median([p[2] + p[4] + b * tam for p, b in zip(ps, m) for _ in p[0]])
    o, d = mapa.map(QPointF(0, 0)), mapa.map(QPointF(1, 0))
    dx, dy = d.x() - o.x(), d.y() - o.y()
    n = math.hypot(dx, dy)
    palavras = []
    for t, x, _, w, _ in ps:
        q = mapa.map(QPointF(x, base))
        palavras.append([t, round(q.x(), 2), round(q.y(), 2), round(w / k, 2)])
    return {"t": round(tam / k, 2), "d": [round(dx / n, 5), round(dy / n, 5)], "p": palavras}


def reconhecer(img: QImage, pag, k: float) -> list[dict]:
    """`img`: a página como é vista, com `k` pixels por ponto."""
    img = img.convertToFormat(QImage.Format_Grayscale8)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width()].copy()
    giro, (ang, linhas) = 0, _ler(a)
    poucas = max(12, sum(map(len, linhas)) / 10) if TESSERACT else 12  # em página deitada, o Tesseract devolve letras soltas aos milhares
    if _boas(linhas) < poucas and (a < 128).mean() > .004:  # tabela ou página deitada
        for g in (90, 270):
            t = _ler(np.ascontiguousarray(np.rot90(a, -g // 90)))
            if _boas(t[1]) > max(8, (1 if TESSERACT and giro else 2) * _boas(linhas)):  # o Tesseract também lê de cabeça para baixo, só que pior
                giro, (ang, linhas) = g, t
    alt, larg = a.shape
    w, h = (alt, larg) if giro else (larg, alt)
    # caixas -> imagem lida (inclinada) -> imagem original -> pontos da página vista -> página sem rotação
    mapa = QTransform().translate(w / 2, h / 2).rotate(ang).translate(-w / 2, -h / 2)
    mapa = mapa * pintura.exibicao(larg, alt, giro).inverted()[0] * QTransform.fromScale(1 / k, 1 / k)
    mapa = mapa * pintura.exibicao(pag.w, pag.h, pag.rot).inverted()[0]
    alturas = [p[4] for ln in linhas for p in ln if len(p[0]) > 2]
    vao = .24 * statistics.median(alturas) if alturas else 0
    return [ln for ln in (_linha(ps, vao, mapa, k) for ps in linhas) if ln]


def sem_repetir(linhas, letras) -> list[dict]:
    """Tira o que a página já tem como texto de verdade, como um carimbo de download."""
    pts = np.array([((t.x0 + t.x1) / 2, (t.y0 + t.y1) / 2) for t in letras if not t.c.isspace()])
    if not len(pts):
        return linhas
    saida = []
    for ln in linhas:
        (dx, dy), t = ln["d"], ln["t"]
        ps = []
        for p in ln["p"]:
            v = pts - (p[1], p[2])
            s, c = v[:, 0] * dx + v[:, 1] * dy, v[:, 0] * dy - v[:, 1] * dx
            if not ((s > 0) & (s < p[3]) & (c > -.2 * t) & (c < .8 * t)).any():
                ps.append(p)
        if ps:
            saida.append({**ln, "p": ps})
    return saida


# ---------------------------------------------------------------- uso do texto
def letras(linhas, Letra, n: int) -> list:
    """As mesmas letras que o PDF daria, a partir da linha número `n`."""
    saida = []
    for i, ln in enumerate(linhas, n):
        (dx, dy), t, ps = ln["d"], ln["t"], ln["p"]

        def por(c, x, y, a):
            xs = [x + dx * s + dy * v for s in (0, a) for v in (.9 * t, -.22 * t)]
            ys = [y + dy * s - dx * v for s in (0, a) for v in (.9 * t, -.22 * t)]
            saida.append(Letra(c, min(xs), min(ys), max(xs), max(ys), x, y, t, dx, dy, i))
        for k, (palavra, x, y, w) in enumerate(ps):
            s = 0
            for c, a in zip(palavra, avancos(palavra, t, w)[0]):
                por(c, x + dx * s, y + dy * s, a)
                s += a
            if k + 1 < len(ps):
                vao = (ps[k + 1][1] - x) * dx + (ps[k + 1][2] - y) * dy - w
                por(" ", x + dx * w, y + dy * w, max(vao, .05 * t))
    return saida


_ACENTOS = re.compile("[\u0300-\u036f]")


def simples(t: str) -> str:
    """Sem acento, ligadura nem maiúscula: o OCR às vezes lê "É" como "E"."""
    return _ACENTOS.sub("", unicodedata.normalize("NFKD", t)).casefold()


_simples_letra = functools.lru_cache(4096)(simples)


def alvo_da_busca(texto: str) -> str:
    return " ".join(simples(texto).split())


def contar(alvo: str, texto: str) -> int:
    """Quantas vezes `alvo` aparece, juntando palavras partidas no fim da linha."""
    t = simples(texto)
    if "-\n" not in t:
        return " ".join(t.split()).count(alvo)
    return max(" ".join(t.split()).count(alvo), " ".join(t.replace("-\n", "").split()).count(alvo))


def corrido(linhas) -> str:
    return "\n".join(" ".join(p[0] for p in ln["p"]) for ln in linhas)


def buscar(letras, alvo: str) -> list[tuple[int, int]]:
    """Ocorrências como intervalos [a, b) na lista de letras."""
    s, onde, n = [], [], len(letras)
    for k, t in enumerate(letras):
        ultima = k + 1 < n and letras[k + 1].linha != t.linha
        if ultima and t.c == "-" and k and letras[k - 1].c.isalpha():
            continue  # palavra partida no fim da linha
        for c in " " if t.c.isspace() else _simples_letra(t.c):
            if c != " " or s and s[-1] != " ":
                s.append(c)
                onde.append(k)
        if ultima and s and s[-1] != " ":
            s.append(" ")
            onde.append(k)
    s, saida, i = "".join(s), [], 0
    while (i := s.find(alvo, i)) >= 0:
        saida.append((onde[i], onde[i + len(alvo) - 1] + 1))
        i += len(alvo)
    return saida


def fluxo(linhas, glifo, fonte: str, m) -> bytes:
    """Texto invisível para gravar no PDF. `glifo`: letra -> número em hexadecimal; `m`: matriz página -> PDF."""
    s = ["q BT 3 Tr"]
    ma, mb, mc, md, me, mf = m
    for ln in linhas:
        (dx, dy), t, n = ln["d"], ln["t"], len(ln["p"])
        s.append(f"/{fonte} {t:g} Tf")
        eixo = f"{dx:g} {-dy:g} {dy:g} {dx:g}"
        for k, (palavra, x, y, w) in enumerate(ln["p"]):
            extra = avancos(palavra, t, w)[1]
            g = "".join(map(glifo, palavra)) + (glifo(" ") if k + 1 < n else "")
            s.append(f"{extra:.3f} Tc {eixo} {x * ma + y * mc + me:.2f} {x * mb + y * md + mf:.2f} Tm <{g}> Tj")
    s.append("ET Q")
    return "\n".join(s).encode()


# ---------------------------------------------------------------- segundo plano
class _Rodada:
    """Um pedido de leitura. Cada um tem o seu estado, para um que foi interrompido não mexer no seguinte."""

    def __init__(self, pags, so_escaneadas, paralelas):
        self.fila, self.so_escaneadas = list(pags)[::-1], so_escaneadas
        self.vivos = min(paralelas, len(self.fila))
        self.parar, self.trava = threading.Event(), threading.Lock()
        self.fios: list[threading.Thread] = []
        self.descartada = False  # o PDF foi fechado ou trocado: nada do que chegar depois interessa
        self.ajudantes: list[tesseract.Ajudante] = []  # fora do Windows, os processos que leem para esta rodada
        self.total, self.feitas, self.lidas, self.erro = len(self.fila), 0, 0, ""


class Leitor(QObject):
    """Reconhece várias páginas em segundo plano, a começar pela que está aberta."""
    leu = Signal(object, int, int)  # página, feitas, total
    acabou = Signal(int, str)  # páginas lidas, erro
    _leu, _acabou = Signal(object, object), Signal(object)  # das threads para a interface, com a rodada
    PARALELAS = 2

    def __init__(self, acervo):
        super().__init__()
        self.acervo = acervo
        self._r: _Rodada | None = None
        self._antigas: list[_Rodada] = []  # interrompidas, terminando a página em que estavam
        self._leu.connect(self._chegou)
        self._acabou.connect(self._terminou)

    total = property(lambda self: self._r.total if self._r else 0)
    feitas = property(lambda self: self._r.feitas if self._r else 0)
    lidas = property(lambda self: self._r.lidas if self._r else 0)

    @property
    def ativo(self) -> bool:
        return bool(self._r)

    def iniciar(self, pags, so_escaneadas=False):
        self.interromper()
        r = self._r = _Rodada(pags, so_escaneadas, self.PARALELAS)
        antigos = [f for a in self._antigas for f in a.fios]
        r.fios = [threading.Thread(target=self._rodar, args=(r, antigos), daemon=True) for _ in range(r.vivos)]
        for f in r.fios:
            f.start()

    def interromper(self) -> int:
        """Para sem esperar: a página em andamento termina sozinha, em segundo plano. Devolve quantas foram lidas."""
        r, self._r = self._r, None
        if not r:
            return 0
        r.parar.set()
        self._antigas = [a for a in [*self._antigas, r] if any(f.is_alive() for f in a.fios)]
        return r.lidas

    def parar(self):
        """Para e espera a página em andamento: para fechar o PDF ou trocar o arquivo dele. O Tesseract demora, e por isso é encerrado."""
        self.interromper()
        for a in self._antigas:
            a.descartada = True
            for x in list(a.ajudantes):
                x.encerrar()
            for f in a.fios:
                f.join()
        self._antigas = []

    def _chegou(self, r, pag):
        if not r.descartada:  # a página que estava em andamento na interrupção também vale
            self.leu.emit(pag, r.feitas, r.total)

    def _terminou(self, r):
        if r is self._r:
            self._r = None
            self.acabou.emit(r.lidas, r.erro)

    def _rodar(self, r, antigos):
        _local.rodada = r
        try:
            self._ler_fila(r, antigos)
        finally:
            if x := _local.__dict__.pop("ajudante", None):
                x.encerrar()

    def _ler_fila(self, r, antigos):
        for f in antigos:  # a mesma página não pode ser lida duas vezes ao mesmo tempo
            f.join()
        while not r.parar.is_set():
            with r.trava:
                if not r.fila:
                    break
                pag = r.fila.pop()
            try:
                leu = not r.so_escaneadas or self.acervo.falta_ler(pag)
                if leu:
                    self.acervo.reconhecer(pag)
            except Exception as e:
                r.erro = str(e) or type(e).__name__
                if r.lidas == 0:
                    r.parar.set()  # nem a primeira funcionou: não adianta insistir
                continue
            with r.trava:
                r.lidas += leu
                r.feitas += 1
            self._leu.emit(r, pag)
        with r.trava:
            r.vivos -= 1
            fim = not r.vivos
        if fim:
            if r.lidas and not r.parar.is_set():
                try:
                    self.acervo.incorporar(r.parar)
                except Exception:
                    pass  # o texto continua guardado à parte, e salvar tenta de novo
            self._acabou.emit(r)
