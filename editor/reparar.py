"""Tenta recuperar um PDF estragado, em uma cópia e em um processo à parte.

Uso: python -m editor --reparar entrada saida   (a senha, se houver, vem pela entrada padrão)
Escreve na saída padrão uma linha em JSON com o que foi recuperado; ver `reparar`.
"""
from __future__ import annotations

import json
import re
import zlib

import pymupdf

SEM_SENHA = 4  # código de saída: o arquivo pede senha, ou ela está errada
OBJ = re.compile(rb"(?<!\d)(\d{1,8})\s+(\d{1,5})\s+obj\b")
CABECALHO = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"


class PedeSenha(Exception):
    pass


def tem_partes(caminho) -> bool:
    """Há pedaços de PDF no arquivo, mesmo que ele não abra."""
    try:
        with open(caminho, "rb") as f:
            return bool(OBJ.search(f.read()))
    except OSError:
        return False


def _abrir(b: bytes, senha):
    d = pymupdf.open(stream=b, filetype="pdf")
    if d.needs_pass and not d.authenticate(senha or ""):
        d.close()
        raise PedeSenha()
    return d


def _tipo(d, x) -> str:
    try:
        return d.xref_get_key(x, "Type")[1]
    except Exception:
        return ""


def _numero(v: str) -> int:
    m = re.match(r"(\d+) \d+ R", v)
    return int(m[1]) if m else 0


def _filhos(d, x) -> list[int]:
    t, v = d.xref_get_key(x, "Kids")
    if t == "xref":
        v = d.xref_object(_numero(v), compressed=True)
    return [int(n) for n in re.findall(r"(\d+) \d+ R", v)] if t in ("array", "xref") else []


def _paginas(d, onde: dict) -> list[int]:
    """Os objetos de página que restaram, na ordem mais provável do documento."""
    n = d.xref_length()
    pags = {x for x in range(1, n) if _tipo(d, x) == "/Page"}
    nos = {x: _filhos(d, x) for x in range(1, n) if _tipo(d, x) == "/Pages"}
    dono = {f: x for x, fs in nos.items() for f in fs}
    ordem, visto = [], set()

    def descer(x):
        pilha = [x]
        while pilha:
            x = pilha.pop()
            if x in visto:
                continue
            visto.add(x)
            if x in pags:
                ordem.append(x)
            pilha += reversed(nos.get(x, ()))
    for x in sorted(nos, key=lambda x: (-len(nos[x]), x)):
        if x not in dono:
            descer(x)
    for x in nos:
        descer(x)
    # a página que a lista dela não cita foi excluída antes de o arquivo estragar; a que perdeu a lista, não
    soltas = [x for x in pags - visto if not nos.get(_numero(d.xref_get_key(x, "Parent")[1])) or not ordem]
    return ordem + sorted(soltas, key=lambda x: (onde.get(x, 1 << 60), x))


def _fim(b: bytes) -> tuple[bytes, int]:
    """O arquivo até o último objeto inteiro, com o que dá para aproveitar do que foi cortado no meio, e o número desse cortado."""
    k = b.rfind(b"endobj") + 6
    if k < 6:
        k = 0
    m = OBJ.search(b, k)
    fluxo = m and re.compile(rb"stream\r?\n").search(b, m.end())
    if not fluxo:
        return b[:k] + b"\n", 0
    dic = b[m.end():fluxo.start()]
    if not re.search(rb"/Type\s*/ObjStm\b", dic):
        return b[:k] + b"\n" + b[m.start():] + b"\nendstream\nendobj\n", int(m[1])
    # vários objetos comprimidos juntos: saem os que vieram antes do corte
    n, primeiro = (re.search(rb"/%s\s+(\d+)" % c, dic) for c in (b"N", b"First"))
    dados = b[fluxo.end():]
    if b"FlateDecode" in dic:
        try:
            dados = zlib.decompressobj().decompress(dados)
        except zlib.error:
            dados = b""
    if not (n and primeiro) or len(dados) < int(primeiro[1]):
        return b[:k] + b"\n", 0
    nums = [int(x) for x in re.findall(rb"\d+", dados[:int(primeiro[1])])][:2 * int(n[1])]
    pares, dados = list(zip(nums[::2], nums[1::2])), dados[int(primeiro[1]):]
    saida = [b[:k], b"\n"]
    for (x, ini), (_, fim) in zip(pares, pares[1:]):
        if fim <= len(dados):
            saida.append(b"%d 0 obj\n%s\nendobj\n" % (x, dados[ini:fim]))
    return b"".join(saida), 0


def _valor(b: bytes, i: int) -> bytes:
    """A referência ou o dicionário que começa em `i`."""
    if m := re.compile(rb"\s*\d+\s+\d+\s+R\b").match(b, i):
        return m[0]
    fundo, ini = 0, i
    for m in re.compile(rb"\((?:\\.|[^\\)])*\)|<<|>>", re.S).finditer(b, i, i + 20_000):
        fundo += {b"<<": 1, b">>": -1}.get(m[0], 0)
        if fundo <= 0 and m[0] == b">>":
            return b[ini:m.end()]
    return b""


def _cifra(b: bytes) -> bytes:
    """O que abre um PDF protegido, tirado do fim antigo do arquivo ou, se ele se perdeu, do objeto da proteção."""
    saida = b""
    if (i := b.rfind(b"/Encrypt")) >= 0:
        saida = b"/Encrypt " + _valor(b, i + 8)
    else:
        for m in OBJ.finditer(b):
            if re.compile(rb"\s*<<[^>]*?/Filter\s*/Standard\b").match(b, m.end()):
                saida = b"/Encrypt %s %s R" % (m[1], m[2])
    if saida and (m := re.search(rb"/ID\s*\[\s*(?:<[^>]*>|\((?:\\.|[^\\)])*\))\s*(?:<[^>]*>|\((?:\\.|[^\\)])*\))\s*\]", b, re.S)):
        saida += m[0]
    return saida


def _remontar(b: bytes, senha) -> tuple:
    """O documento com uma lista de páginas nova, feita com as que ainda existem no arquivo, e o número do objeto cortado no meio."""
    onde = {int(m[1]): m.start() for m in OBJ.finditer(b)}
    if not onde:
        raise ValueError("sem objetos")
    raiz = max(onde) + (5_000 if b"ObjStm" in b else 1)  # os objetos comprimidos podem ter números maiores
    raiz = max(raiz, *(int(n) for n in re.findall(rb"/Size\s+(\d{1,7})\b", b)), 1)
    lista = raiz + 1
    cifra = _cifra(b)
    inteiros, cortado = _fim(b)
    b = b"".join((b"" if b"%PDF" in b[:2048] else CABECALHO, inteiros,
                  b"%d 0 obj\n<</Type/Catalog/Pages %d 0 R>>\nendobj\n%d 0 obj\n<</Type/Pages/Kids[]/Count 0>>\nendobj\n" % (raiz, lista, lista),
                  b"trailer\n<</Root %d 0 R/Size %d%s>>\nstartxref\n0\n%%%%EOF\n" % (raiz, lista + 1, cifra)))
    d = _abrir(b, senha)
    antigas = _paginas(d, onde)
    antiga = next((x for x in range(1, d.xref_length()) if _tipo(d, x) == "/Catalog" and x != raiz), 0)
    boas = []
    for x in antigas:
        for k in ("Resources", "MediaBox", "CropBox", "Rotate"):  # o que ela herdava da lista antiga
            y, passos = x, 0
            while y and passos < 30 and d.xref_get_key(y, k)[0] == "null":
                y, passos = _numero(d.xref_get_key(y, "Parent")[1]), passos + 1
            if y and y != x and passos < 30:
                d.xref_set_key(x, k, d.xref_get_key(y, k)[1])
        if d.xref_get_key(x, "MediaBox")[0] == "null":
            d.xref_set_key(x, "MediaBox", "[0 0 595 842]")
        d.xref_set_key(x, "Parent", f"{lista} 0 R")
        boas.append(x)
    d.xref_set_key(lista, "Kids", "[" + " ".join(f"{x} 0 R" for x in boas) + "]")
    d.xref_set_key(lista, "Count", str(len(boas)))
    if antiga:  # sumário, campos e o resto que o documento tinha
        for k in ("Outlines", "AcroForm", "Names", "Dests", "PageLabels", "Metadata", "OCProperties"):
            t, v = d.xref_get_key(antiga, k)
            if t in ("xref", "dict", "array"):
                d.xref_set_key(raiz, k, v)
    return _abrir(d.tobytes(encryption=pymupdf.PDF_ENCRYPT_KEEP), senha), cortado


class _Partes:
    """Diz se faltam no arquivo fontes, imagens ou outra parte que a página usa."""

    def __init__(self, d, cortado=0):
        self.d, self.cita = d, {cortado: None}

    def _citados(self, x) -> tuple | None:
        if x not in self.cita:
            try:
                t = self.d.xref_object(x, compressed=True) if 0 < x < self.d.xref_length() else "null"
            except Exception:
                t = "null"
            self.cita[x] = None if t.strip() in ("null", "") else tuple(int(n) for n in re.findall(r"(\d+) \d+ R", re.sub(r"/(?:Parent|StructParents?|P) \d+ \d+ R", "", t)))
        return self.cita[x]

    def falta(self, pagina: int) -> bool:
        fila = [int(n) for k in ("Resources", "Contents") for n in re.findall(r"(\d+) \d+ R", self.d.xref_get_key(pagina, k)[1])]
        vistos = set()
        while fila:
            x = fila.pop()
            if x in vistos:
                continue
            vistos.add(x)
            c = self._citados(x)
            if c is None:
                return True
            fila += c
        return False


def _examinar(d, cortado=0) -> tuple[list[int], list[int]]:
    """Índices das páginas que não abrem e das que abrem com alguma parte ilegível."""
    perdidas, falhas, partes = [], [], _Partes(d, cortado)
    for i in range(d.page_count):
        pymupdf.TOOLS.reset_mupdf_warnings()
        try:
            p = d.load_page(i)
            lisa = p.get_pixmap(matrix=pymupdf.Matrix(.1, .1)).is_unicolor and not p.get_text().strip()
        except Exception:
            perdidas.append(i)
            continue
        if " error:" in pymupdf.TOOLS.mupdf_warnings() or partes.falta(p.xref):
            (perdidas if lisa else falhas).append(i)  # sem nada legível, não há o que aproveitar
    return perdidas, falhas


def reparar(entrada, saida, senha=None) -> dict:
    """{total, perdidas, falhas, lista, indice, assinado}: páginas na cópia, as que não abriram (número no original),
    as que têm partes ilegíveis (número na cópia), se a lista de páginas ou o índice do arquivo foi refeito e se havia assinatura."""
    with open(entrada, "rb") as f:
        b = f.read()
    opcoes, erro, pede = [], None, False
    for lista in (False, True):
        try:
            d, cortado = _remontar(b, senha) if lista else (_abrir(b if b"%PDF" in b[:2048] else CABECALHO + b, senha), 0)
            perdidas, falhas = _examinar(d, cortado)
            opcoes.append((d.page_count - len(perdidas), -len(falhas), not lista, d, perdidas, falhas))
        except PedeSenha:
            pede = True
            break
        except Exception as e:
            erro = e
        if opcoes and opcoes[-1][0] and not opcoes[-1][4]:
            break  # todas as páginas abrem: não há o que remontar
    opcoes = [o for o in opcoes if o[0] > 0]
    if not opcoes:
        if pede:
            raise PedeSenha()
        raise erro or ValueError("nenhuma página")
    _, _, inteira, d, perdidas, falhas = max(opcoes, key=lambda o: o[:3])
    r = {"lista": not inteira, "indice": bool(d.is_repaired) or b"%PDF" not in b[:2048], "assinado": d.get_sigflags() > 0}
    if perdidas:
        d.select([i for i in range(d.page_count) if i not in set(perdidas)])
    n, soltas = d.page_count, set(perdidas)
    falhas = [k for k, i in enumerate(i for i in range(n + len(soltas)) if i not in soltas) if i in falhas]  # nos números da cópia
    try:
        d.save(saida, garbage=3, deflate=True, encryption=pymupdf.PDF_ENCRYPT_KEEP)
        with open(saida, "rb") as f:
            c = _abrir(f.read(), senha)
        if c.page_count != n:
            raise ValueError("páginas")
    except Exception:  # alguma parte fora das páginas não pode ser gravada: vão só as páginas
        c = pymupdf.open()
        for i in range(n):
            try:
                c.insert_pdf(d, from_page=i, to_page=i)
            except Exception:
                perdidas.append(i)
        if not c.page_count:
            raise
        r["lista"] = True
        cifra = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": senha, "owner_pw": senha, "permissions": -1} if senha else {}
        c.save(saida, garbage=3, deflate=True, **cifra)
    falhas = sorted({*falhas, *_examinar(c)[1]})
    return {"total": c.page_count, "perdidas": [i + 1 for i in perdidas], "falhas": [i + 1 for i in falhas if i < c.page_count], **r}


def principal(args) -> int:
    try:
        with open(0, "rb", closefd=False) as f:  # sem console, sys.stdin pode não existir
            senha = f.read().decode("utf-8")
    except OSError:
        senha = ""
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.TOOLS.mupdf_display_warnings(False)

    def dizer(canal, t):
        with open(canal, "wb", closefd=False) as f:
            f.write((t + "\n").encode("utf-8"))
    try:
        dizer(1, json.dumps(reparar(*args[:2], senha or None)))
    except PedeSenha:
        return SEM_SENHA
    except Exception as e:
        dizer(2, f"{type(e).__name__}: {e}")
        return 1
    return 0
