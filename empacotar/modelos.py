"""Baixa os modelos de recorte para a pasta modelos, de onde o instalador completo os leva.

    .venv\\Scripts\\python.exe empacotar\\modelos.py

Só fica o que for igual ao original, pelo tamanho e pelo SHA-256 que estão em editor/recorte.py.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from editor.recorte import ARQUIVOS, endereco  # noqa: E402


def igual(b: bytes, tamanho: int, soma: str) -> bool:
    return len(b) == tamanho and hashlib.sha256(b).hexdigest() == soma


def baixar(pasta: Path):
    pasta.mkdir(exist_ok=True)
    for nome, (tamanho, soma) in ARQUIVOS.items():
        if not nome.endswith(".onnx"):
            continue  # o Ghostscript não vai no instalador completo
        f = pasta / nome
        if f.exists() and igual(f.read_bytes(), tamanho, soma):
            print(f"{nome}: já estava aqui")
            continue
        with urllib.request.urlopen(endereco(nome), timeout=60) as r:
            b = r.read(tamanho + 1)
        if not igual(b, tamanho, soma):
            sys.exit(f"{nome}: o arquivo recebido não é o esperado. Nada foi gravado.")
        f.write_bytes(b)
        print(f"{nome}: baixado e conferido")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    baixar(RAIZ / "modelos")
