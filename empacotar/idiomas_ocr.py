"""Baixa os idiomas do Tesseract para build/tessdata e embute neles a análise de colunas. Usado no Linux: o Windows tem OCR próprio.

O PyMuPDF chama o Tesseract no modo "um bloco só", que mistura as colunas, e não deixa escolher outro.
Um arquivo de idioma pode levar a sua configuração, na primeira das partes. É a única mudança feita nele.
"""
import hashlib
import struct
import sys
import urllib.request
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent / "build" / "tessdata"
ORIGEM = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/88169441a5a6de8aa40939d709b3db1ab4270774/"  # licença Apache 2.0
IDIOMAS = {"por": "c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb",
           "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
           "spa": "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464",
           "fra": "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca"}
CONFIGURACAO = b"tessedit_pageseg_mode 3\n"


def preparar(b: bytes) -> bytes:
    """O arquivo começa com o número de partes e a posição de cada uma (-1: não tem). A parte 0 é a configuração."""
    n = struct.unpack_from("<i", b)[0]
    onde = struct.unpack_from(f"<{n}q", b, 4)
    inicio = 4 + 8 * n
    if onde[0] != -1 or min(o for o in onde if o >= 0) != inicio:
        raise ValueError("o arquivo de idioma não é o esperado")
    novas = [inicio, *(o + len(CONFIGURACAO) if o >= 0 else -1 for o in onde[1:])]
    return b[:4] + struct.pack(f"<{n}q", *novas) + CONFIGURACAO + b[inicio:]


def principal():
    PASTA.mkdir(parents=True, exist_ok=True)
    for nome, certo in IDIOMAS.items():
        b = urllib.request.urlopen(f"{ORIGEM}{nome}.traineddata", timeout=60).read()
        if hashlib.sha256(b).hexdigest() != certo:
            sys.exit(f"{nome}.traineddata não confere")
        (PASTA / f"{nome}.traineddata").write_bytes(preparar(b))
        print(nome, "pronto")


if __name__ == "__main__":
    principal()
