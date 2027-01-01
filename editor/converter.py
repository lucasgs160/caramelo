"""Grava um PDF em PDF/A ou PDF/X, com o Ghostscript, em um processo à parte: a janela não trava e dá para cancelar.

Uso: python -m editor --converter pasta entrada saída formato   (a senha, se houver, vem pela entrada padrão)
`entrada` e `saída` são nomes simples dentro de `pasta`: o Ghostscript dá sentido a % e não aceita todo caminho com acento.
Na saída padrão vão "p <feitas> <total>" a cada página e, no fim, "r <json>" com o que mudou na cópia.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import lzma
import os
import re
import secrets
import struct
from pathlib import Path

import pymupdf
from pymupdf import mupdf

from .pacotes import DLL, DLL_SOMA, DLL_TAMANHO, PACOTE, SEM_BIBLIOTECA, SOMA, TAMANHO

FORMATOS = ("a2", "a1", "x1")  # PDF/A-2b, PDF/A-1b e PDF/X-1a:2001
PONTOS = 300  # dpi das páginas que precisam virar imagem

LINK, NOTA, POPUP, ANEXO = pymupdf.PDF_ANNOT_LINK, pymupdf.PDF_ANNOT_TEXT, pymupdf.PDF_ANNOT_POPUP, pymupdf.PDF_ANNOT_FILE_ATTACHMENT
MIDIA = {pymupdf.PDF_ANNOT_SOUND, pymupdf.PDF_ANNOT_MOVIE, pymupdf.PDF_ANNOT_RICH_MEDIA, pymupdf.PDF_ANNOT_SCREEN, pymupdf.PDF_ANNOT_3D}
CAMPO = pymupdf.PDF_ANNOT_WIDGET
BASE14 = re.compile(r"(Helvetica|Times|Courier)(-(Roman|Bold|Italic|Oblique|BoldItalic|BoldOblique))?$|Symbol$|ZapfDingbats$")


# ---------------------------------------------------------------- a biblioteca
def _igual(c: Path) -> bool:
    try:
        return c.stat().st_size == DLL_TAMANHO and hashlib.sha256(c.read_bytes()).hexdigest() == DLL_SOMA
    except OSError:
        return False


def _tirar_do_pacote(b: bytes) -> bytes:
    """A biblioteca de dentro do instalador (NSIS, um bloco LZMA só). O pacote já foi conferido pelo SHA-256."""
    i = b.index(b"\xef\xbe\xad\xdeNullsoftInst") - 4 + 28
    p = b[i]
    filtro = {"id": lzma.FILTER_LZMA1, "dict_size": struct.unpack_from("<I", b, i + 1)[0], "lc": p % 9, "lp": p // 9 % 5, "pb": p // 45}
    tudo, k = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[filtro]).decompress(b[i + 5:]), 0
    while k + 4 <= len(tudo):
        n = struct.unpack_from("<I", tudo, k)[0]
        if n == DLL_TAMANHO and hashlib.sha256(peca := tudo[k + 4:k + 4 + n]).hexdigest() == DLL_SOMA:
            return peca
        k += 4 + n
    raise ValueError("pacote")


def biblioteca(pastas) -> Path:
    """O caminho da biblioteca conferida. Na primeira vez, tira do pacote baixado e apaga o pacote."""
    for p in pastas:
        if _igual(p / DLL):
            return p / DLL
    for p in pastas:
        c = p / PACOTE
        try:
            if c.stat().st_size != TAMANHO:
                continue
            b = c.read_bytes()
        except OSError:
            continue
        if hashlib.sha256(b).hexdigest() == SOMA:
            pasta = pastas[0]
            pasta.mkdir(parents=True, exist_ok=True)
            tmp = pasta / f"{DLL}.{os.getpid()}.parte"
            try:
                tmp.write_bytes(_tirar_do_pacote(b))
                tmp.replace(pasta / DLL)
            finally:
                tmp.unlink(missing_ok=True)
            try:
                c.unlink()
            except OSError:
                pass  # o da pasta do programa, por exemplo
            return pasta / DLL
    raise FileNotFoundError(PACOTE)


def _rodar(dll: Path, args: list[str], ao_escrever) -> tuple[int, str]:
    """Chama o Ghostscript. Devolve o código e o que ele escreveu."""
    g = ctypes.CDLL(str(dll))
    Escrever = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_char), ctypes.c_int)
    p, texto = ctypes.c_void_p, []

    def escreveu(_, s, n):
        t = s[:n].decode("utf-8", "replace")
        texto.append(t)
        ao_escrever(t)
        return n
    ler, sair = Escrever(lambda *_: 0), Escrever(escreveu)
    g.gsapi_new_instance.argtypes = [ctypes.POINTER(p), p]
    g.gsapi_set_stdio.argtypes = [p, Escrever, Escrever, Escrever]
    g.gsapi_set_arg_encoding.argtypes = [p, ctypes.c_int]
    g.gsapi_init_with_args.argtypes = [p, ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]
    g.gsapi_exit.argtypes = g.gsapi_delete_instance.argtypes = [p]
    i = p()
    if g.gsapi_new_instance(ctypes.byref(i), None) < 0:
        raise OSError("gsapi_new_instance")
    try:
        g.gsapi_set_stdio(i, ler, sair, sair)
        g.gsapi_set_arg_encoding(i, 1)  # UTF-8
        a = [b"gs", *(x.encode() for x in args)]
        r = g.gsapi_init_with_args(i, len(a), (ctypes.c_char_p * len(a))(*a))
        r = g.gsapi_exit(i) if r in (0, -101) else r  # só aqui o arquivo termina de ser gravado
    finally:
        g.gsapi_delete_instance(i)
    return r, "".join(texto)


# ---------------------------------------------------------------- antes de converter
# Pula os textos, os comentários e as imagens dentro do fluxo, onde "0 0 0 rg" não é uma cor.
_PRETO = re.compile(rb"""
    \((?:\\.|[^\\()]|\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\))*\)
  | <[0-9A-Fa-f\s]*>
  | %[^\r\n]*
  | (?<![^\s])BI\s.*?\sID\s.*?\sEI(?=\s|$)
  | (?<![^\s\]>)])(?P<c>[\d.]+)\s+(?P=c)\s+(?P=c)\s+(?P<op>rg|RG)(?=[\s/\[(<]|$)
""", re.S | re.X)


def _cinza(b: bytes) -> bytes:
    """Preto e cinza escritos em RGB passam a ser cinza. Sem isto, o texto preto sairia nas quatro tintas da gráfica."""
    return _PRETO.sub(lambda m: m["c"] + (b" g" if m["op"] == b"rg" else b" G") if m["op"] else m[0], b)


def _preto_puro(d):
    feitos = set()
    for p in d:
        for x in p.get_contents():
            feitos.add(x)
    for x in range(1, d.xref_length()):
        if d.xref_is_stream(x) and d.xref_get_key(x, "Subtype")[1] == "/Form":
            feitos.add(x)
    for x in feitos:
        try:
            b = d.xref_stream(x)
        except Exception:
            continue
        if b and (n := _cinza(b)) != b:
            d.update_stream(x, n)


def _por_chave(d, x, *caminho, valor="null"):
    """Muda um valor, só se já houver algo no caminho. Cada parte dele pode ser um objeto à parte, e a biblioteca não passa por eles ao gravar."""
    dentro = []
    for k in caminho[:-1]:
        dentro.append(k)
        tipo, v = d.xref_get_key(x, "/".join(dentro))
        if tipo == "xref":
            x, dentro = int(v.split()[0]), []
        elif tipo != "dict":
            return
    chave = "/".join([*dentro, caminho[-1]])
    if valor != "null" or d.xref_get_key(x, chave)[0] != "null":
        d.xref_set_key(x, chave, valor)


def _objeto(d, x):
    return mupdf.pdf_load_object(pymupdf._as_pdf_document(d), x)


def _soltar_anotacoes(d, p):
    """Alguns programas gravam o link ou a marcação dentro da própria lista da página, sem número. Aqui, cada um ganha o seu."""
    lista = mupdf.pdf_dict_gets(_objeto(d, p.xref), "Annots")
    for i in range(mupdf.pdf_array_len(lista)):
        if not mupdf.pdf_is_indirect(a := mupdf.pdf_array_get(lista, i)):
            mupdf.pdf_array_put(lista, i, mupdf.pdf_add_object(pymupdf._as_pdf_document(d), a))


def _cortes(d, p) -> dict[str, pymupdf.Rect]:
    """Onde a gráfica corta (TrimBox ou ArtBox) e até onde vai a sangria, já na posição que terão na cópia: a página sai
    desgirada e a partir do zero. O Ghostscript perde essas medidas ao gravar PDF/X."""
    o, m, r = _objeto(d, p.xref), p.mediabox, {}
    uu = d.xref_get_key(p.xref, "UserUnit")
    k = float(uu[1]) if uu[0] in ("int", "float") else 1
    for nome in ("BleedBox", "TrimBox", "ArtBox"):
        if not mupdf.pdf_is_array(v := mupdf.pdf_dict_gets(o, nome)):
            continue
        c = mupdf.pdf_to_rect(v)
        c = pymupdf.Rect(c.x0, c.y0, c.x1, c.y1).normalize() & r.get("sangria", m)
        if c.is_empty or nome == "ArtBox" and "TrimBox" in r:  # o PDF/X aceita um dos dois, não os dois
            continue
        if nome == "BleedBox":
            r["sangria"] = c
        x0, y0, x1, y1, w, h = c.x0 - m.x0, c.y0 - m.y0, c.x1 - m.x0, c.y1 - m.y0, m.width, m.height
        x0, y0, x1, y1 = {0: (x0, y0, x1, y1), 90: (y0, w - x1, y1, w - x0), 180: (w - x1, h - y1, w - x0, h - y0),
                          270: (h - y1, x0, h - y0, x1)}[p.rotation]
        r[nome] = pymupdf.Rect(x0 * k, y0 * k, x1 * k, y1 * k)
    r.pop("sangria", None)
    return r if "TrimBox" in r or "ArtBox" in r else {}


def _por_cortes(c: Path, cortes: list[dict]):
    """Repõe as medidas de corte na cópia pronta."""
    tmp = c.with_name(c.stem + "c.pdf")
    try:
        with pymupdf.open(c) as d:
            for p, r in zip(d, cortes):
                if "TrimBox" in r:  # apagar de verdade: com valor nulo, há conferidor que ainda a vê
                    mupdf.pdf_dict_dels(_objeto(d, p.xref), "ArtBox")
                for nome, m in r.items():
                    d.xref_set_key(p.xref, nome, "[" + " ".join(f"{v:.4f}".rstrip("0").rstrip(".") for v in m) + "]")
            d.save(tmp)
        tmp.replace(c)
    finally:
        tmp.unlink(missing_ok=True)


def _tem_script(d) -> bool:
    raiz = d.pdf_catalog()
    if d.xref_get_key(raiz, "Names/JavaScript")[0] != "null" or d.xref_get_key(raiz, "AA")[0] != "null":
        return True
    return any("/JavaScript" in o and re.search(r"/S\s*/JavaScript", o) for x in range(1, d.xref_length()) if (o := d.xref_object(x, compressed=True)))


def preparar(d, formato: str) -> dict:
    """Tira o que o formato não aceita e que o Ghostscript deixaria passar ou perderia. Devolve o que saiu, com as quantidades."""
    raiz, sai = d.pdf_catalog(), {}

    def conta(k, n=1):
        if n:
            sai[k] = sai.get(k, 0) + n
    if d.is_encrypted or d.metadata.get("encryption"):
        conta("senha")
    if _tem_script(d):
        conta("scripts")
    if d.get_sigflags() > 0:
        conta("assinatura")
    conta("anexos", d.embfile_count())
    for n in list(d.embfile_names()):
        d.embfile_del(n)
    for c in (("Names", "EmbeddedFiles"), ("Names", "JavaScript"), ("AF",), ("AA",), ("Collection",)):
        _por_chave(d, raiz, *c)
    if d.xref_get_key(raiz, "OpenAction")[0] in ("dict", "xref"):  # uma ação; o ponto em que o PDF abre vem como lista
        d.xref_set_key(raiz, "OpenAction", "null")
    if d.xref_get_key(raiz, "OCProperties")[0] != "null":  # o PDF/A só aceita camadas com nome, todas na lista
        _por_chave(d, raiz, "OCProperties", "D", "Name", valor="(Camadas)")
        _por_chave(d, raiz, "OCProperties", "D", "Order", valor=d.xref_get_key(raiz, "OCProperties/OCGs")[1])
        for c in (("OCProperties", "D", "AS"), ("OCProperties", "Configs")):
            _por_chave(d, raiz, *c)
    x1, fixadas = formato == "x1", 0
    for p in d:
        _por_chave(d, p.xref, "AA")
        _soltar_anotacoes(d, p)
        fica, tirou = [], False
        for x, tipo, _ in p.annot_xrefs():
            if tipo in MIDIA or tipo == ANEXO or x1 and tipo in (LINK, NOTA, POPUP):
                tirou = True
                if tipo != POPUP:  # a janelinha de uma nota sai com ela, e não conta
                    conta("anexos" if tipo == ANEXO else "midia" if tipo in MIDIA else "links" if tipo == LINK else "notas")
                continue
            fica.append(x)
            if tipo == CAMPO:
                conta("campos")
                continue
            f = d.xref_get_key(x, "F")
            f = int(f[1]) if f[0] == "int" else 0
            if not f & 2:  # as ocultas ficam de fora
                d.xref_set_key(x, "F", str(f & ~33 | 4))  # sem a marca de impressão, o formato manda descartar o link ou a marcação
            fixadas += tipo not in (LINK, POPUP)
        if tirou:  # a lista de uma vez: apagar um por um leva minutos em um manual com milhares de links
            d.xref_set_key(p.xref, "Annots", "[" + " ".join(f"{x} 0 R" for x in fica) + "]")
    if x1:
        conta("marcas", fixadas)
    if d.is_form_pdf or x1 and fixadas:
        d.bake(annots=x1, widgets=True)
        _por_chave(d, raiz, "AcroForm")
    if x1:
        _preto_puro(d)
    return sai


def _letras(p) -> int:
    return sum(not c.isspace() for c in p.get_text())


def _folha(p) -> bool:
    """A página tem uma imagem do tamanho dela, na resolução das que o Ghostscript transforma em imagem?"""
    lados = sorted(x * PONTOS / 72 for x in (p.rect.width, p.rect.height))
    return any(all(abs(a - b) < 3 for a, b in zip(sorted(i[2:4]), lados)) for i in p.get_images())


# ---------------------------------------------------------------- converter
def _texto_ps(t: str) -> str:
    return "<FEFF" + t.encode("utf-16-be").hex() + ">"


def _intencao(tipo, perfil, n, condicao) -> str:
    """O perfil de cor que o arquivo declara, sempre o mesmo que foi usado para converter as cores."""
    return (f"[/_objdef {{icc}} /type /stream /OBJ pdfmark [{{icc}} <</N {n}>> /PUT pdfmark [{{icc}} (%rom%iccprofiles/{perfil}) (r) file /PUT pdfmark "
            f"[/_objdef {{oi}} /type /dict /OBJ pdfmark [{{oi}} <</Type /OutputIntent /S /{tipo} /DestOutputProfile {{icc}} "
            f"/OutputConditionIdentifier ({condicao[0]}) /Info ({condicao[1]})>> /PUT pdfmark [{{Catalog}} <</OutputIntents [{{oi}}]>> /PUT pdfmark ")


def _argumentos(formato, entrada, saida, senha, titulo) -> list[str]:
    q = "<</QFactor 0.15 /Blend 1 /HSamples [1 1 1 1] /VSamples [1 1 1 1]>>"
    ps = f"<</ColorACSImageDict {q} /GrayACSImageDict {q}>> setdistillerparams "
    a = ["-dBATCH", "-dNOPAUSE", "-dNOPROMPT", "-dSAFER", "-sDEVICE=pdfwrite", f"-r{PONTOS}", f"-sOutputFile={saida}", "-dAutoRotatePages=/None",
         "-dDownsampleColorImages=false", "-dDownsampleGrayImages=false", "-dDownsampleMonoImages=false",
         "-sFONTPATH=" + (f"{os.environ.get('SystemRoot', 'C:/Windows')}/Fonts".replace("\\", "/") if os.name == "nt" else "/usr/share/fonts"), f"-sPDFPassword={senha}"]
    if formato == "x1":
        a += ["-dPDFX=1", "-dPDFACompatibilityPolicy=1", "-sColorConversionStrategy=CMYK"]
        ps += (f"[/GTS_PDFXVersion (PDF/X-1a:2001) /GTS_PDFXConformance (PDF/X-1a:2001) /Title {_texto_ps(titulo)} /Trapped /False /DOCINFO pdfmark "
               + _intencao("GTS_PDFX", "default_cmyk.icc", 4, ("Custom", "Artifex CMYK SWOP Profile")))
    else:
        a += [f"-dPDFA={formato[1]}", "-dPDFACompatibilityPolicy=1", "-sColorConversionStrategy=RGB"]
        ps += _intencao("GTS_PDFA1", "default_rgb.icc", 3, ("sRGB", "sRGB"))
    return [*a, "-c", ps, "-f", entrada]


def declara(d, formato: str) -> bool:
    """O arquivo se apresenta como o formato pedido? O Ghostscript pode desistir e gravar um PDF comum."""
    raiz = d.pdf_catalog()
    if d.xref_get_key(raiz, "OutputIntents")[0] == "null":
        return False
    if formato == "x1":
        info = d.xref_get_key(-1, "Info")
        return info[0] == "xref" and "PDF/X-1a" in d.xref_get_key(int(info[1].split()[0]), "GTS_PDFXVersion")[1]
    x = d.get_xml_metadata()
    return bool(re.search(rf"part(>|=['\"]){formato[1]}\b", x) and re.search(r"conformance(>|=['\"])B", x))


def converter(dll: Path, pasta: Path, entrada: str, saida: str, formato: str, senha=None, titulo="", avisar=lambda *_: None) -> dict:
    """Converte e confere. O relatório diz o que saiu, as páginas que viraram imagem e as letras que foram trocadas."""
    pasta = Path(pasta)
    pronta = pasta / (Path(entrada).stem + "p.pdf")
    d = pymupdf.open(pasta / entrada)
    try:
        if d.needs_pass and not d.authenticate(senha or ""):
            raise ValueError("senha")
        n = d.page_count
        antes = [(_letras(p), _folha(p)) for p in d]
        cortes = [_cortes(d, p) for p in d] if formato == "x1" else []
        sai = preparar(d, formato)
        chave = secrets.token_hex(16)  # a cópia de trabalho não fica aberta no disco, e a senha dela não depende do teclado de ninguém
        d.save(pronta, garbage=1, deflate=True, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=chave, owner_pw=chave)
        titulo = d.metadata.get("title") or titulo
    finally:
        d.close()
    resto = ""

    def escreveu(t):
        nonlocal resto
        *linhas, resto = (resto + t).split("\n")
        for x in linhas:
            if m := re.fullmatch(r"Page (\d+)\s*", x):
                avisar(int(m[1]) - 1, n)
    aqui = os.getcwd()
    os.chdir(pasta)
    try:
        r, texto = _rodar(dll, _argumentos(formato, pronta.name, saida, chave, titulo), escreveu)
    finally:
        os.chdir(aqui)
        pronta.unlink(missing_ok=True)
    if r < 0:
        raise ValueError(f"Ghostscript {r}: {texto[-600:]}")
    if any(cortes):
        _por_cortes(pasta / saida, cortes)
    with pymupdf.open(pasta / saida) as c:
        if c.page_count != n:
            raise ValueError(f"páginas: {c.page_count} de {n}")
        if not declara(c, formato):
            raise ValueError("formato")
        # a página digitalizada já era imagem: nela, o que se perde é o texto do OCR
        imagem = [i + 1 for i, (p, (letras, folha)) in enumerate(zip(c, antes)) if _folha(p) and (not folha or _letras(p) < letras / 2)]
    fontes = sorted({f.split("+")[-1] for f in re.findall(r"Loading font (\S+) \(or substitute\) from %rom%", texto)})
    return {"sai": sai, "imagem": imagem, "fontes": [f for f in fontes if not BASE14.match(f)]}


def principal(args) -> int:
    from .local import MODELOS, RAIZ
    try:
        with open(0, "rb", closefd=False) as f:  # sem console, sys.stdin pode não existir
            senha, _, titulo = f.read().decode("utf-8").partition("\n")
    except OSError:
        senha = titulo = ""
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.TOOLS.mupdf_display_warnings(False)

    def dizer(canal, t):
        with open(canal, "wb", closefd=False) as f:
            f.write((t + "\n").encode("utf-8"))
    try:
        pasta, entrada, saida, formato = args[:4]
        dll = biblioteca(tuple(dict.fromkeys((MODELOS, RAIZ / "modelos"))))
        r = converter(dll, Path(pasta), entrada, saida, formato, senha or None, titulo, lambda k, n: dizer(1, f"p {k} {n}"))
        dizer(1, "r " + json.dumps(r))
    except FileNotFoundError as e:
        dizer(2, f"{type(e).__name__}: {e}")
        return SEM_BIBLIOTECA if str(e) == PACOTE else 1
    except Exception as e:
        dizer(2, f"{type(e).__name__}: {e}")
        return 1
    return 0
