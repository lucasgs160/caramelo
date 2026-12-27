"""Avisa o Bing, pelo IndexNow, das páginas do site que mudaram.

    python site/avisar.py COMMIT             as páginas que mudaram desde esse commit
    python site/avisar.py                    todas as páginas do sitemap
    python site/avisar.py --mostrar [COMMIT] só mostra os endereços, sem avisar

Quem roda é o GitHub, a cada mudança em docs/ (.github/workflows/avisar.yml). Antes de avisar, espera a mudança chegar ao site.
O Bing repassa o aviso aos outros buscadores do IndexNow. O aviso não garante que a página apareça na busca.
"""
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DOCS = RAIZ / "docs"
SITE = "https://" + (DOCS / "CNAME").read_text("utf-8").strip()
SERVICO = "https://www.bing.com/indexnow"
ESPERA = 600  # segundos para o GitHub publicar a mudança


def chave() -> str:
    """O arquivo da chave, escrito por gerar.py, tem a chave no nome e no conteúdo."""
    achadas = [f.stem for f in DOCS.glob("*.txt") if re.fullmatch(r"[0-9a-f]{32}", f.stem) and f.read_text("utf-8") == f.stem]
    if len(achadas) != 1:
        sys.exit(f"docs/ precisa ter uma chave do IndexNow, e tem {len(achadas)}.")
    return achadas[0]


def todas() -> list[str]:
    return re.findall(r"<loc>(.*?)</loc>", (DOCS / "sitemap.xml").read_text("utf-8"))


def escolher(mudados: list[str], k: str) -> list[str]:
    """Os endereços das páginas em uma lista de arquivos mudados. Com chave nova, são todas."""
    if f"docs/{k}.txt" in mudados:
        return todas()
    return [f"{SITE}/{m[1]}" for m in (re.fullmatch(r"docs/((?:.+/)?)index\.html", a) for a in mudados) if m]


def mudados(desde: str) -> list[str] | None:
    """Os arquivos de docs/ que mudaram desde um commit, ou None se ele não existe mais aqui."""
    r = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", desde, "HEAD", "--", "docs"], cwd=RAIZ, capture_output=True, encoding="utf-8")
    return None if r.returncode else [a for a in r.stdout.split("\0") if a]


def baixar(endereco: str) -> tuple[int, bytes]:
    pedido = urllib.request.Request(endereco, headers={"Cache-Control": "no-cache", "User-Agent": "avisar-indexnow"})
    try:
        with urllib.request.urlopen(pedido, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except OSError:
        return 0, b""


def no_ar(endereco: str) -> bool:
    """Se o site já mostra o que está em docs/. Uma página apagada precisa responder 404."""
    f = DOCS / endereco.removeprefix(SITE + "/")
    f = f / "index.html" if endereco.endswith("/") else f
    codigo, corpo = baixar(endereco)
    return codigo == 200 and corpo == f.read_bytes() if f.is_file() else codigo == 404


def esperar(enderecos: list[str]) -> list[str]:
    """Espera a mudança chegar ao site e devolve os endereços que não chegaram a tempo."""
    fim = time.monotonic() + ESPERA
    while (enderecos := [e for e in enderecos if not no_ar(e)]) and time.monotonic() < fim:
        time.sleep(15)
    return enderecos


def avisar(enderecos: list[str], k: str) -> tuple[int, str]:
    corpo = {"host": SITE.split("//")[1], "key": k, "keyLocation": f"{SITE}/{k}.txt", "urlList": enderecos}
    pedido = urllib.request.Request(SERVICO, json.dumps(corpo).encode(), {"Content-Type": "application/json; charset=utf-8", "User-Agent": "avisar-indexnow"})
    for espera in (30, 60, 0):
        try:
            with urllib.request.urlopen(pedido, timeout=30) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            codigo, texto = e.code, e.read().decode("utf-8", "replace")
        except OSError as e:
            codigo, texto = 0, str(e)
        if 400 <= codigo < 500 and codigo != 429:  # repetir não muda a resposta
            break
        time.sleep(espera)
    return codigo, texto


def principal(args: list[str]):
    mostrar = "--mostrar" in args
    desde = next((a for a in args if a != "--mostrar"), "")
    k = chave()
    lista = mudados(desde) if desde else None
    enderecos = todas() if lista is None else escolher(lista, k)
    print("\n".join(enderecos) or "Nenhuma página mudou.", flush=True)
    if mostrar or not enderecos:
        return
    atrasados = esperar([f"{SITE}/{k}.txt", *enderecos])
    if f"{SITE}/{k}.txt" in atrasados:
        sys.exit("A chave não chegou ao site. O Bing não foi avisado.")
    if atrasados:
        print("Ainda não chegaram ao site e ficaram fora do aviso:", *atrasados, sep="\n")
        enderecos = [e for e in enderecos if e not in atrasados]
    if enderecos:
        codigo, texto = avisar(enderecos, k)
        print(f"Resposta do Bing: {codigo} {texto[:500]}".rstrip())
        if codigo not in (200, 202):
            sys.exit("O Bing não aceitou o aviso.")
        print(f"Endereços avisados: {len(enderecos)}.")
    if atrasados:
        sys.exit("O aviso ficou incompleto. Rode de novo quando o site estiver atualizado.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    principal(sys.argv[1:])
