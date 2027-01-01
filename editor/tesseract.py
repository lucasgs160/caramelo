"""Reconhecimento de texto fora do Windows, com o Tesseract que vem dentro do PyMuPDF.

A leitura roda em outro processo: o PyMuPDF não solta a interface enquanto lê uma página.
O processo recebe imagens em tons de cinza pela entrada e responde uma linha de JSON para cada uma:
    [inclinação em graus, [[[palavra, x, y, largura, altura], ...], ...]]
em pixels da imagem já endireitada, como o OCR do Windows.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

from .idioma import tr
from .local import RAIZ, proprio
from .tardio import np

PASTAS = (RAIZ / "tessdata", RAIZ / "build" / "tessdata")  # a do programa instalado e a de quem desenvolve
MAIOR_INCLINACAO = 8  # graus
LINGUAS = {"pt": "por", "en": "eng", "es": "spa", "fr": "fra"}


def pasta():
    """Onde estão os arquivos de idioma, ou None."""
    return next((p for p in PASTAS if all((p / f"{n}.traineddata").exists() for n in LINGUAS.values())), None)


def boas(linhas) -> int:
    """Quantas palavras parecem de verdade."""
    return sum(len(p[0]) > 2 and boa(p[0]) for ln in linhas for p in ln)


def boa(t: str) -> bool:
    return t.strip(".,;:()").isalpha()


# ---------------------------------------------------------------- lado do aplicativo
class Ajudante:
    """O processo que lê. Atende uma imagem por vez e termina quando este objeto some."""

    def __init__(self, lingua: str):
        # os outros idiomas vão juntos: o PDF pode não estar no do app, e assim a leitura não demora mais
        todas = sorted(LINGUAS.values(), key=lambda x: x != LINGUAS[lingua])
        programa, args = proprio("--reconhecer", str(pasta()), "+".join(todas))
        self._p = subprocess.Popen([programa, *args], cwd=RAIZ, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def ler(self, cinza: np.ndarray):
        alt, larg = cinza.shape
        try:
            self._p.stdin.write(f"{larg} {alt}\n".encode() + cinza.tobytes())
            self._p.stdin.flush()
            r = self._p.stdout.readline()
        except OSError:
            r = b""
        if not r:
            raise RuntimeError(tr("O reconhecimento de texto parou no meio da página."))
        r = json.loads(r)
        if isinstance(r, str):
            raise RuntimeError(r)
        return r[0], [[tuple(p) for p in ln] for ln in r[1]]

    def vivo(self) -> bool:
        return self._p.poll() is None

    def encerrar(self):
        """Pode ser chamado de outra thread: quem estiver esperando uma leitura recebe RuntimeError."""
        self._p.kill()  # não guarda nada: pode parar a qualquer momento

    def __del__(self):
        if p := getattr(self, "_p", None):
            p.kill()
            p.wait()
            p.stdin.raw.close()
            p.stdout.close()


# ---------------------------------------------------------------- lado do processo
def inclinacao(a: np.ndarray, linhas=None) -> float:
    """Quantos graus as linhas estão giradas no sentido horário: no ângulo certo, a tinta se junta em faixas.
    Com `linhas`, já lidas, só conta a tinta das palavras: um desenho inclinado não diz nada sobre o texto."""
    passo = max(1, max(a.shape) // 1200)
    b = a[::passo, ::passo]
    tinta = b < np.median(b) * .7
    if linhas is not None:
        texto = np.zeros_like(tinta)
        for t, x, _, larg, _, base, corpo in (p for ln in linhas for p in ln if boa(p[0]) and len(p[0]) > 2):
            texto[max(0, round(base - 1.2 * corpo)) // passo:round(base + .2 * corpo) // passo + 1, x // passo:(x + larg) // passo + 1] = True
        tinta &= texto
    y, x = np.nonzero(tinta)
    if not 200 < len(x) < b.size * .4:
        return 0.
    if len(x) > 40_000:
        quais = np.random.default_rng(0).choice(len(x), 40_000, replace=False)
        y, x = y[quais], x[quais]
    x = x - b.shape[1] / 2
    meio = b.shape[1]

    def nota(g):
        r = np.radians(g)
        return float((np.bincount((y * np.cos(r) - x * np.sin(r) + meio).astype(int)).astype(float) ** 2).sum())
    notas = {g: nota(g) for g in np.arange(-MAIOR_INCLINACAO, MAIOR_INCLINACAO + .1, .5)}
    g = max(notas, key=notas.get)
    fino = {f: nota(f) for f in np.arange(g - .5, g + .51, .1)}
    f = max(fino, key=fino.get)
    return float(f) if abs(f) >= .25 and fino[f] > 1.05 * notas[0] else 0.


def _altura(tinta, x0, y0, x1, y1):
    """Topo e base da tinta da palavra: o Tesseract só dá os da linha inteira."""
    linhas = np.nonzero(tinta[y0:y1, x0:x1].sum(1) >= max(1, .01 * (x1 - x0)))[0]
    return (y0 + int(linhas[0]) - .5, y0 + int(linhas[-1]) + 1.5) if len(linhas) else (y0, y1)  # meio ponto de cada lado: a borda da letra é clara demais para contar


_OPERACAO = re.compile(rb"/F0 (\S+) Tf|(\S+) Tz|(\S+) (\S+) Td|<([0-9A-Fa-f]*)>\s*Tj")


def _palavras(conteudo: bytes, alt: int):
    """(linha, palavra, x0, y0, x1, y1) como o PyMuPDF as escreve: um Td e um Tj para cada uma, com letras de meio corpo.
    Ler o texto da página seria mais simples, mas junta palavras próximas, como "conforme a"."""
    tam = escala = x = y = 0.
    linha = 0
    for m in _OPERACAO.finditer(conteudo, max(0, conteudo.find(b"BT"))):
        t, z, dx, dy, hexa = m.groups()
        if t:
            tam = float(t)
        elif z:
            escala = float(z) / 100
        elif dx:
            x, y, linha = x + float(dx), y + float(dy), linha + (float(dy) != 0 or float(dx) < 0)
        elif p := bytes.fromhex(hexa.decode()).decode("utf-16-be", "ignore").strip():
            yield linha, p, x, alt - y - tam, x + len(p) * tam * escala / 2, alt - y


def _emendar(linhas: list[list]) -> list[list]:
    """Rótulos alinhados, como "1." e "2.", podem ser tomados por uma coluna. Um vão do tamanho de um espaço não separa colunas."""
    if not linhas:
        return []
    saida, livres = [], np.ones(len(linhas), bool)
    x, base, corpo = (np.array([ln[0][k] for ln in linhas], float) for k in (1, 5, 6))
    for i, ln in enumerate(linhas):
        if not livres[i]:
            continue
        livres[i] = False
        iguais = (abs(base - base[i]) < .25 * corpo[i]) & (abs(corpo / corpo[i] - 1.05) < .35)
        while True:
            vao = x - ln[-1][1] - ln[-1][3]
            achou = np.nonzero(livres & iguais & (vao >= 0) & (vao < .8 * corpo[i]))[0]
            if not len(achou):
                break
            livres[achou[0]] = False
            ln = ln + linhas[achou[0]]
        saida.append(ln)
    return saida


def ler(a: np.ndarray, lingua: str, dados: str):
    """(inclinação, linhas) de uma imagem em tons de cinza."""
    ang = inclinacao(a)
    reta, linhas = _ler_girada(a, ang, lingua, dados)
    if resto := inclinacao(reta, linhas):  # o que entortou a conta foi um desenho: agora ela é feita só com o texto
        certo = ang + resto if abs(ang + resto) >= .25 else 0.
        outras = _ler_girada(a, certo, lingua, dados)[1]
        if boas(outras) > .7 * boas(linhas):  # os traços do desenho, lidos tortos, também contam como palavras
            ang, linhas = certo, outras
    return ang, [[p[:5] for p in ln] for ln in _emendar(linhas)]


def _ler_girada(a, ang, lingua, dados):
    """(a imagem endireitada, as linhas com a base e a altura que o Tesseract deu a cada uma)"""
    import pymupdf
    from PIL import Image
    if ang:
        a = np.asarray(Image.fromarray(a).rotate(ang, Image.BICUBIC, fillcolor=int(np.median(a))))
    alt, larg = a.shape
    px = pymupdf.Pixmap(pymupdf.csRGB, larg, alt, np.repeat(a[:, :, None], 3, 2).tobytes(), False)  # em tons de cinza, esta versão do PyMuPDF não acha nada
    px.set_dpi(72, 72)
    d = pymupdf.open("pdf", px.pdfocr_tobytes(compress=False, language=lingua, tessdata=dados))
    tinta, linhas = a < np.median(a) * .7, {}
    for linha, t, x0, y0, x1, y1 in _palavras(d[0].read_contents(), alt):
        x0, y0, x1, y1 = max(0, round(x0)), max(0, round(y0)), min(larg, round(x1)), min(alt, round(y1))
        if x1 > x0 and y1 > y0:
            t0, t1 = _altura(tinta, x0, y0, x1, y1)
            linhas.setdefault(linha, []).append((t, x0, t0, x1 - x0, t1 - t0, y1, y1 - y0))
    d.close()
    return a, list(linhas.values())


def principal(args) -> int:
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.TOOLS.mupdf_display_warnings(False)
    dados, lingua = args[:2]
    saida = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # o que uma biblioteca escrever não se mistura com as respostas
    with open(0, "rb", closefd=False) as entrada:
        while cab := entrada.readline():
            larg, alt = map(int, cab.split())
            b = entrada.read(larg * alt)
            if len(b) < larg * alt:
                break
            try:
                r = ler(np.frombuffer(b, np.uint8).reshape(alt, larg), lingua, dados)
            except Exception as e:
                r = f"{type(e).__name__}: {e}"
            saida.write(json.dumps(r).encode() + b"\n")
            saida.flush()
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
