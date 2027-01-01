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


def pasta(lingua: str):
    """Onde estão os arquivos deste idioma do app e do inglês, ou None."""
    return next((p for p in PASTAS if all((p / f"{n}.traineddata").exists() for n in (LINGUAS[lingua], "eng"))), None)


# ---------------------------------------------------------------- lado do aplicativo
class Ajudante:
    """O processo que lê. Atende uma imagem por vez e termina quando este objeto some."""

    def __init__(self, lingua: str):
        # o inglês junto melhora tabelas e códigos, sem demorar mais
        programa, args = proprio("--reconhecer", str(pasta(lingua)), "eng" if lingua == "en" else f"{LINGUAS[lingua]}+eng")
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

    def __del__(self):
        if p := getattr(self, "_p", None):
            p.kill()  # não guarda nada: pode parar a qualquer momento
            p.wait()
            p.stdin.raw.close()
            p.stdout.close()


# ---------------------------------------------------------------- lado do processo
def inclinacao(a: np.ndarray) -> float:
    """Quantos graus as linhas estão giradas no sentido horário: no ângulo certo, a tinta se junta em faixas."""
    passo = max(1, max(a.shape) // 1200)
    b = a[::passo, ::passo]
    papel = np.median(b)
    y, x = np.nonzero(b < papel * .7)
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
    saida, usadas = [], set()
    pontas = [(ln[0][1], ln[-1][1] + ln[-1][3], ln[0][5], ln[0][6]) for ln in linhas]  # começo, fim, base e corpo
    for i, ln in enumerate(linhas):
        if i in usadas:
            continue
        usadas.add(i)
        _, fim, base, corpo = pontas[i]
        while (j := next((j for j, (x, _, b, c) in enumerate(pontas) if j not in usadas and 0 <= x - fim < .8 * corpo
                          and abs(b - base) < .25 * corpo and .7 < c / corpo < 1.4), None)) is not None:
            usadas.add(j)
            ln, fim = ln + linhas[j], pontas[j][1]
        saida.append([p[:5] for p in ln])
    return saida


def ler(a: np.ndarray, lingua: str, dados: str):
    """(inclinação, linhas) de uma imagem em tons de cinza."""
    import pymupdf
    from PIL import Image
    ang = inclinacao(a)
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
    return ang, _emendar(list(linhas.values()))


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
