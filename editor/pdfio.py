"""Acesso ao PDF: abrir, desenhar, extrair texto, formulários e gravar.

O MuPDF não aceita uso simultâneo por várias threads: todo acesso passa por LOCK.
"""
from __future__ import annotations

import functools
import gc
import json
import math
import os
import re
import shutil
import threading
import time
from collections import OrderedDict, namedtuple
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, QSizeF
from PySide6.QtGui import QImage, QPageSize, QPainter, QPdfWriter

from . import anonimizar, campos as regras, campos_pdf, favoritos, fixos, medidas, ocr, pintura
from .idioma import tr
from .modelo import DE_TEXTO, MARCACOES, Estado, Pag, gravar_json, novo_id
from .tardio import np, pymupdf

LOCK = threading.RLock()

Letra = namedtuple("Letra", "c x0 y0 x1 y1 ox oy tam dx dy linha")
OCULTA, IMPRIME, SO_IMPRESSO = 2, 4, 32
CHAVE = "EditorPDF"
# tipos do PDF que entram na lista de marcações: comentário, realce, sublinhado (reto e ondulado), riscado e traço
DE_FORA = {0: "nota", 8: "grifo", 9: "sublinhado", 10: "sublinhado", 11: "riscado", 15: "marca"}
FONTE_OCR = "CarameloOCR"  # nome da fonte invisível e marca das páginas já reconhecidas


def _trocar(novo: Path, destino: Path):
    """O antivírus pode segurar o arquivo por um instante."""
    for k in range(8):
        try:
            os.replace(novo, destino)
            return
        except PermissionError:
            if k == 7:
                raise
            time.sleep(.15)


class SenhaNecessaria(Exception):
    """`src` e `nome` dizem qual dos PDFs da aba pede a senha."""

    def __init__(self, src="base", nome=""):
        super().__init__(src, nome)
        self.src, self.nome = src, nome


class PdfInvalido(Exception):
    pass


def _endereco(uri: str) -> str:
    """O endereço, se for da web ou de e-mail. Arquivos, programas e scripts ficam de fora: um PDF não é de confiança."""
    if re.match(r"(?i)www\.[\w-]+\.", uri):
        uri = "https://" + uri
    return uri if re.match(r"(?i)(https?://|mailto:)[^\s]", uri) else ""


def abrir_doc(caminho, senha=None):
    with open(caminho, "rb") as f:
        if b"%PDF" not in f.read(2048):
            raise PdfInvalido(tr("O arquivo não é um PDF."))
    try:
        d = pymupdf.open(str(caminho), filetype="pdf")
    except Exception as e:
        raise PdfInvalido(tr("O arquivo não é um PDF válido ou está danificado.")) from e
    if d.needs_pass and not (senha and d.authenticate(senha)):
        d.close()
        raise SenhaNecessaria()
    if d.page_count == 0:
        d.close()
        raise PdfInvalido(tr("O PDF não tem páginas."))
    return d


def _qimagem(pix) -> QImage:
    return QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()


def quads_letras(letras, a: int, b: int, justo=True) -> list:
    """Quads das letras [a, b): na altura da letra (justo) ou na altura da linha."""
    saida, i = [], max(0, a)
    b = min(b, len(letras))
    while i < b:
        ini = letras[i]
        j = i
        while j + 1 < b and letras[j + 1].linha == ini.linha and abs(letras[j + 1].tam - ini.tam) < .2:
            j += 1
        k = j
        while k > i and letras[k].c.isspace():
            k -= 1
        if not letras[k].c.isspace():
            ux, uy = ini.dx, ini.dy
            sx, sy = uy, -ux  # para cima, na direção da letra

            def lado(letra, fim):
                v = [(x - letra.ox) * ux + (y - letra.oy) * uy
                     for x in (letra.x0, letra.x1) for y in (letra.y0, letra.y1)]
                return max(v) if fim else 0
            fim = letras[k]
            ax, ay = ini.ox, ini.oy
            d = (fim.ox - ax) * ux + (fim.oy - ay) * uy + lado(fim, True)
            bx, by = ax + ux * d, ay + uy * d
            t, g = (.76, .22) if justo else (.95, .28)
            t, g = t * ini.tam, g * ini.tam
            saida.append([round(v, 3) for v in (
                ax + sx * t, ay + sy * t, bx + sx * t, by + sy * t,
                ax - sx * g, ay - sy * g, bx - sx * g, by - sy * g)])
        i = j + 1
    return saida


def _cor_do_pdf(c) -> str:
    """Cor de uma anotação em cinza, RGB ou CMYK."""
    if len(c) == 4:
        c = [1 - min(1, x + c[3]) for x in c[:3]]
    elif len(c) == 1:
        c = [c[0]] * 3
    return "#" + "".join("%02x" % round(255 * min(1, max(0, x))) for x in c) if len(c) == 3 else "#7d8590"


def _centros(letras):
    return np.array([((t.x0 + t.x1) / 2, (t.y0 + t.y1) / 2) for t in letras]) if letras else np.zeros((0, 2))


def _corrido(letras, ks) -> str:
    """O texto das letras de índices `ks`, em uma linha só e sem a divisão das palavras no fim da linha."""
    s, antes = [], None
    for k in ks:
        t, ultima = letras[k], k + 1 < len(letras) and letras[k + 1].linha != letras[k].linha
        if s and k - 1 != antes and not s[-1].endswith(" "):
            s.append(" ")  # há programas que marcam palavra por palavra, sem o espaço entre elas
        antes = k
        if ultima and t.c == "-" and k and letras[k - 1].c.isalpha():
            continue  # palavra partida no fim da linha
        s.append(t.c + (" " if ultima else ""))
    return re.sub(r"\s+", " ", "".join(s))


def _lida(d, xref) -> bool:
    """O texto da imagem já está na página: foi reconhecido, ou ela virou imagem ao ser anonimizada."""
    return d.xref_get_key(xref, FONTE_OCR)[0] != "null"


def so_imagem(p) -> bool:
    """A página é uma imagem, com pouco ou nenhum texto de verdade."""
    if _lida(p.parent, p.xref) or not p.get_images():
        return False
    r = p.rect
    area = sum(abs(pymupdf.Rect(i["bbox"]) & r) for i in p.get_image_info()) / abs(r)
    return area > .55 and len("".join(p.get_text().split())) < 250


class Acervo:
    """Os PDFs abertos de uma aba: o principal ("base") e os inseridos."""

    def __init__(self, pasta: Path):
        self.pasta = Path(pasta)
        self.docs: dict = {}
        self.senhas: dict = {}
        self.versao = 0  # muda quando a aparência das páginas do PDF muda
        self._letras: OrderedDict = OrderedDict()
        self._links: dict = {}
        self._campos: dict = {}
        self._forms: dict = {}
        self._ocultos: frozenset = frozenset()
        self._medidas: dict = {}
        self.pasta_ocr = self.pasta / "ocr"
        self.lidas = {(n[0], int(n[1])) for f in self.pasta_ocr.glob("*_*.json") if (n := f.stem.rsplit("_", 1))[1].isdigit()}
        self._escaneadas: dict = {}
        self.versao_texto = 0  # muda quando o texto reconhecido passa para dentro do PDF
        self._incorporando = threading.Lock()
        self.fixos: dict = {}  # numeração e marca-d'água encontradas ao abrir

    # ------------------------------------------------------------ abertura
    def abrir(self, src: str, senha=None) -> list[Pag]:
        with LOCK:
            d = abrir_doc(self.caminho(src), senha)
            self.docs[src] = d
            self.senhas[src] = senha
            self._links = {k: v for k, v in self._links.items() if k[0] != src}
            pags = []
            for i in range(d.page_count):
                p = d[i]
                rot = p.rotation
                if rot:
                    p.set_rotation(0)
                pags.append(Pag(novo_id(), src, i, round(p.rect.width, 3), round(p.rect.height, 3), rot))
            for ch in [c for c in self.lidas if c[0] == src and self._tem_ocr(d, c[1])]:
                self._esquecer(ch)  # o app fechou entre gravar o texto no PDF e apagar o rascunho
            return pags

    def caminho(self, src: str) -> Path:
        return self.pasta / f"{src}.pdf"

    def fechar(self):
        with LOCK:
            for d in self.docs.values():
                d.close()
            self.docs.clear()

    def _pag(self, src, idx):
        p = self.docs[src][idx]
        if p.rotation:
            p.set_rotation(0)
            p = None  # os links já foram lidos com o giro: a página tem de ser carregada de novo
            p = self.docs[src][idx]
        return p

    def assinado(self) -> bool:
        with LOCK:
            d = self.docs["base"]
            if d.get_sigflags() <= 0:
                return False
            return any(c["tipo"] == "assinatura" and c["assinado"] for c in self.campos("base"))

    def anexos(self) -> int:
        with LOCK:
            return self.docs["base"].embfile_count()

    def sumario(self) -> list:
        with LOCK:
            return self.docs["base"].get_toc(simple=True)

    # ------------------------------------------------------------ importação
    def extrair_proprios(self, pags: list[Pag], imagens: Path) -> dict:
        """Tira do PDF os objetos feitos neste app e os devolve editáveis."""
        objs = {}
        with LOCK:
            d = self.docs["base"]
            tinha = d.xref_get_key(d.pdf_catalog(), fixos.CHAVE)[0] != "null"
            self.fixos = fixos.extrair(d)
            mudou = tinha
            for pag in pags:
                p = self._pag("base", pag.idx)
                achados = []
                for x, especie, *_ in p.annot_xrefs():
                    tipo, valor = d.xref_get_key(x, CHAVE)
                    if tipo != "string":
                        continue
                    try:
                        o = json.loads(valor)
                        o.pop("img", None)  # nomes de arquivo não vêm do PDF: levariam a outra pasta ou à rede
                        o.pop("orig", None)
                        r = [float(v) for v in d.xref_get_key(x, "Rect")[1].strip("[]").split()]
                        if o["t"] == "campo" and especie == pymupdf.PDF_ANNOT_WIDGET:
                            o = self._campo_proprio(d, p, x, o, r)
                            if pintura.serve(o):
                                achados.append((x, o))
                            continue
                        if max(abs(a - b) for a, b in zip(r, o.pop("_ret"))) > 1:
                            continue  # outro programa moveu: tratar como anotação comum
                        if o["t"] == "imagem":
                            ix = int(d.xref_get_key(x, CHAVE + "Img")[1].split()[0])
                            o["img"] = self._extrair_imagem(d, ix, imagens)
                            if pintura.abrir_imagem(imagens / o["img"]).isNull():
                                continue  # o PDF diz que é uma imagem, mas o conteúdo é outro
                        if o["t"] != "campo" and pintura.serve(o, pintura.Imagens(imagens)):
                            achados.append((x, o))
                    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError, RuntimeError,
                            pymupdf.mupdf.FzErrorBase):
                        continue  # marca do app malformada: fica como anotação comum
                for x, o in achados:
                    if o["t"] == "campo":
                        p.delete_widget(p.load_widget(x))
                    else:
                        p.delete_annot(p.load_annot(x))
                    objs.setdefault(pag.uid, []).append(o)
                    mudou = True
            self._juntar_opcoes(objs)
            if mudou:
                campos_pdf.arrumar(d)
                senha = self.senhas["base"]
                novo = self.caminho("base").with_suffix(".novo")
                d.save(str(novo), encryption=pymupdf.PDF_ENCRYPT_KEEP)
                p = None
                d.close()
                gc.collect()  # campos já lidos podem manter o arquivo aberto
                os.replace(novo, self.caminho("base"))
                self.docs["base"] = abrir_doc(self.caminho("base"), senha)
        return {k: tuple(v) for k, v in objs.items()}

    @staticmethod
    def _campo_proprio(d, p, x, o, r) -> dict:
        """Campo feito aqui: traz a resposta e a posição atuais, que outro programa pode ter mudado."""
        antes = o.pop("_ret")
        o = {**regras.PADRAO, **o, "valor": campos_pdf.valor_gravado(d, x, o)}
        if max(abs(a - b) for a, b in zip(r, antes)) > .1:
            q = pymupdf.Rect(r) * p.transformation_matrix
            q.normalize()
            w, h = (q.height, q.width) if o["rot"] % 180 else (q.width, q.height)
            o.update(x=(q.x0 + q.x1 - w) / 2, y=(q.y0 + q.y1 - h) / 2, w=w, h=h)
        return o

    @staticmethod
    def _juntar_opcoes(objs):
        """Em um grupo de opções, todas guardam qual está marcada."""
        grupo = [o for l in objs.values() for o in l if o["t"] == "campo" and o["tipo"] == "opcao"]
        marcada = {o["nome"]: o["valor"] for o in grupo if o["valor"]}
        for o in grupo:
            o["valor"] = marcada.get(o["nome"], "")

    @staticmethod
    def _extrair_imagem(d, xref, pasta: Path) -> str:
        info = d.extract_image(xref)
        if info.get("smask"):
            pix = pymupdf.Pixmap(d.extract_image(xref)["image"])
            if pix.alpha:
                pix = pymupdf.Pixmap(pix, 0)
            pix = pymupdf.Pixmap(pix, pymupdf.Pixmap(d.extract_image(info["smask"])["image"]))
            nome = novo_id() + ".png"
            pix.save(str(pasta / nome))
        else:
            nome = f"{novo_id()}.{'jpg' if info['ext'] in ('jpeg', 'jpg') else info['ext']}"
            (pasta / nome).write_bytes(info["image"])
        return nome

    # ------------------------------------------------------------ desenho
    def desenhar(self, pag: Pag, escala: float, recorte: QRectF | None = None,
                 modo: str = "tela", marcas: bool = True) -> QImage:
        """Imagem da página já rotacionada. `recorte` em pontos da página exibida.
        `modo`: "tela", "impressao" ou "plateia", que não mostra os comentários."""
        if pag.src == "branco":
            w, h = (recorte.width(), recorte.height()) if recorte else pag.tam
            img = QImage(max(1, round(w * escala)), max(1, round(h * escala)), QImage.Format_RGB888)
            img.fill(0xffffffff)
            return img
        m = pymupdf.Matrix(escala, escala).prerotate(pag.rot)
        clip = None
        if recorte is not None:
            inv, _ = pintura.exibicao(pag.w, pag.h, pag.rot).inverted()
            r = inv.mapRect(recorte)
            clip = pymupdf.Rect(r.left(), r.top(), r.right(), r.bottom())
        with LOCK:
            p = self._pag(pag.src, pag.idx)
            voltar = []
            if modo != "tela" or not marcas:
                voltar = self._preparar_impressao(p, modo, marcas)
                if voltar:
                    p = self._pag(pag.src, pag.idx)  # a página foi recarregada: a de antes não vale mais
            try:
                return _qimagem(p.get_pixmap(matrix=m, clip=clip, alpha=False, annots=True))
            finally:
                for x, antes in voltar:
                    self.docs[pag.src].xref_set_key(x, "F", str(antes))
                if voltar:
                    p = self.docs[pag.src].reload_page(p)

    def _preparar_impressao(self, p, modo, marcas):
        """Respeita os campos 'só na tela' e 'só na impressão'."""
        d, voltar = p.parent, []
        for x, tipo, _ in p.annot_xrefs():
            if tipo == pymupdf.PDF_ANNOT_LINK:
                continue
            f = self._bandeiras(d, x)
            novo = f
            if modo == "impressao":
                novo = f | OCULTA if not f & IMPRIME else f & ~SO_IMPRESSO
            if not marcas and tipo != pymupdf.PDF_ANNOT_WIDGET or modo == "plateia" and tipo in (pymupdf.PDF_ANNOT_TEXT, pymupdf.PDF_ANNOT_POPUP):
                novo |= OCULTA
            if novo != f:
                d.xref_set_key(x, "F", str(novo))
                voltar.append((x, f))
        if voltar:
            d.reload_page(p)
        return voltar

    @staticmethod
    def _bandeiras(d, x) -> int:
        t, v = d.xref_get_key(x, "F")
        return int(v) if t == "int" else 0

    # ------------------------------------------------------------ texto
    def letras(self, pag: Pag) -> list[Letra]:
        if pag.src == "branco":
            return []
        chave = (pag.src, pag.idx)
        with LOCK:
            if chave in self._letras:
                self._letras.move_to_end(chave)
                return self._letras[chave]
            saida = self._letras[chave] = self._extrair_letras(pag)
            if len(self._letras) > 12:
                self._letras.popitem(last=False)
            return saida

    def _extrair_letras(self, pag: Pag, lido=True) -> list[Letra]:
        with LOCK:
            saida, linha = [], 0
            blocos = self._pag(pag.src, pag.idx).get_text(
                "rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_PRESERVE_LIGATURES
                | pymupdf.TEXT_MEDIABOX_CLIP)["blocks"]
            for b in blocos:
                for ln in b.get("lines", ()):
                    dx, dy = ln["dir"]
                    for s in ln["spans"]:
                        for c in s["chars"]:
                            saida.append(Letra(c["c"], *c["bbox"], *c["origin"], s["size"], dx, dy, linha))
                    linha += 1
            return saida + ocr.letras(self.texto_lido(pag), Letra, linha) if lido else saida

    def buscar(self, pag: Pag, texto: str) -> list:
        """Um quad por trecho encontrado, sem diferenciar acentos nem maiúsculas."""
        alvo = ocr.alvo_da_busca(texto)
        if pag.src == "branco" or not alvo:
            return []
        with LOCK:
            p = self._pag(pag.src, pag.idx)
            lido = self.texto_lido(pag)
            n = ocr.contar(alvo, p.get_text() + "\n" + ocr.corrido(lido))
            if not n:
                return []
            qs = p.search_for(texto, quads=True)
            if n <= len(qs):  # o caminho rápido, do próprio PDF
                return [[q.ul.x, q.ul.y, q.ur.x, q.ur.y, q.ll.x, q.ll.y, q.lr.x, q.lr.y] for q in qs]
            letras = self._extrair_letras(pag)
        return [q for a, b in ocr.buscar(letras, alvo) for q in quads_letras(letras, a, b)]

    def trechos(self, pag: Pag, quads) -> list[tuple]:
        """(antes, achado, depois) de cada resultado da busca, para dar para escolher sem abrir um a um."""
        letras = self._letras_soltas(pag)
        m = _centros(letras)

        def texto(a, b):
            return _corrido(letras, range(a, b))
        saida = []
        for q in quads:
            x, y = q[0::2], q[1::2]
            ks = np.flatnonzero((m[:, 0] >= min(x)) & (m[:, 0] <= max(x)) & (m[:, 1] >= min(y)) & (m[:, 1] <= max(y)))
            if not len(ks):
                saida.append(("", "", ""))
                continue
            a, b = int(ks[0]), int(ks[-1]) + 1
            ini = max(0, a - 26)  # curto, para o termo cair na primeira linha da lista
            while 0 < ini < a and letras[ini - 1].linha == letras[ini].linha and not letras[ini - 1].c.isspace():
                ini += 1  # começa em palavra inteira
            antes, depois = ("…" if ini else "") + texto(ini, a).lstrip(), texto(b, min(len(letras), b + 120)).rstrip()
            saida.append((antes, texto(a, b).rstrip(), (" " if letras[b - 1].c.isspace() else "") + depois))
        return saida

    def _letras_soltas(self, pag: Pag) -> list[Letra]:
        """Sem guardar: ler o documento todo tiraria da memória as páginas que estão na tela."""
        if pag.src == "branco":
            return []
        with LOCK:
            return self._letras.get((pag.src, pag.idx)) or self._extrair_letras(pag)

    def sob_quads(self, pag: Pag, grupos):
        """(centros das letras, [(primeira letra ou None, texto)]) de cada grupo de quads, para a lista de marcações."""
        letras = self._letras_soltas(pag)
        m, saida = _centros(letras), []
        for quads in grupos:
            dentro = np.zeros(len(m), bool)
            for q in quads:
                x, y = q[0::2], q[1::2]
                dentro |= (m[:, 0] >= min(x)) & (m[:, 0] <= max(x)) & (m[:, 1] >= min(y)) & (m[:, 1] <= max(y))
            ks = np.flatnonzero(dentro)
            t = _corrido(letras, ks.tolist()).strip()
            if t and letras[ks[-1]].c == "-" and t[-1] != "-":
                t += "-"  # só a primeira metade da palavra foi marcada
            saida.append((int(ks[0]) if len(ks) else None, t))
        return m, saida

    def tracos(self, pag: Pag) -> list:
        """Linhas e quadros desenhados na página, cada um pelos cantos opostos."""
        if pag.src == "branco":
            return []
        saida = []
        with LOCK:
            desenhos = self._pag(pag.src, pag.idx).get_cdrawings()
        for g in desenhos:
            if g["type"] == "f" and g.get("fill") and min(g["fill"]) > .97:
                continue  # fundo branco não é quadro
            for i in g["items"]:
                if i[0] == "l":
                    saida.append((i[1], i[2]))
                elif i[0] == "re":
                    saida.append((i[1][:2], i[1][2:]))
                elif i[0] == "qu":
                    saida.append((i[1][0], i[1][3]))
        return saida

    # ------------------------------------------------------------ páginas escaneadas
    def escaneada(self, pag: Pag) -> bool:
        ch = (pag.src, pag.idx)
        if pag.src == "branco":
            return False
        if ch not in self._escaneadas:
            with LOCK:
                self._escaneadas[ch] = so_imagem(self._pag(*ch))
        return self._escaneadas[ch]

    def falta_ler(self, pag: Pag) -> bool:
        return (pag.src, pag.idx) not in self.lidas and self.escaneada(pag)

    def documento_escaneado(self, pags) -> bool:
        """Olha uma amostra: a capa de um livro comum também é uma imagem."""
        amostra = pags if len(pags) <= 9 else [pags[round(i * (len(pags) - 1) / 8)] for i in range(9)]
        return sum(map(self.escaneada, amostra)) * 3 >= len(amostra)

    def reconhecer(self, pag: Pag):
        """Lê a página por OCR e guarda o resultado. Demora: use fora da interface."""
        ch = (pag.src, pag.idx)
        with LOCK:  # a página pode ter sido cortada depois do pedido, e pode mudar de novo durante a leitura
            r, m = self._pag(*ch).rect, self._medidas.get(medidas.chave(pag))
            pag = replace(pag, w=r.width, h=r.height)
            k = min(ocr.PPP / 72, ocr.MAIOR / max(pag.w, pag.h))
            img, letras = self.desenhar(pag, k, marcas=False), self._extrair_letras(pag, False)
        linhas = ocr.sem_repetir(ocr.reconhecer(img, pag, k), letras)
        if m:
            linhas = medidas.levar_linhas(linhas, 1 / m[0], -m[1] / m[0], -m[2] / m[0])
        self.pasta_ocr.mkdir(exist_ok=True)
        gravar_json(self.pasta_ocr / f"{pag.src}_{pag.idx}.json", linhas)
        with LOCK:
            self.lidas.add(ch)
            self._letras.pop(ch, None)

    def texto_lido(self, pag: Pag) -> list[dict]:
        m = self._medidas.get(medidas.chave(pag))
        return medidas.levar_linhas(self._texto_cru(pag), *m[:3]) if m else self._texto_cru(pag)

    def _texto_cru(self, pag: Pag) -> list[dict]:
        """Na posição da página como está no arquivo, sem cortes nem mudança de tamanho."""
        if (pag.src, pag.idx) not in self.lidas:
            return []
        try:
            return json.loads((self.pasta_ocr / f"{pag.src}_{pag.idx}.json").read_text("utf-8"))
        except (OSError, ValueError):
            return []

    @staticmethod
    def _tem_ocr(d, idx) -> bool:
        return idx < d.page_count and _lida(d, d.page_xref(idx))

    def _esquecer(self, ch):
        self.lidas.discard(ch)
        (self.pasta_ocr / f"{ch[0]}_{ch[1]}.json").unlink(missing_ok=True)

    def incorporar(self, parar=None):
        """Põe o texto reconhecido, invisível, na cópia de trabalho do PDF.

        Assim ele é gravado uma vez só, e os salvamentos seguintes continuam rápidos.
        A trava do MuPDF é solta entre as páginas, para a tela não parar.
        """
        with self._incorporando:
            for src in sorted({c[0] for c in set(self.lidas)}):  # a cópia não muda enquanto outra página é lida
                if src in self.docs:
                    self._incorporar(src, sorted(i for s, i in set(self.lidas) if s == src), parar)

    def _incorporar(self, src, paginas, parar):
        caminho, senha = self.caminho(src), self.senhas.get(src)
        tmp = caminho.with_suffix(".ocr")
        tmp2 = caminho.with_suffix(".ocr2")
        try:
            shutil.copyfile(caminho, tmp)
            with LOCK:
                d = abrir_doc(tmp, senha)
                f = pymupdf.Font("helv")
            glifo = functools.lru_cache(None)(lambda c: "%04x" % (f.has_glyph(ord(c)) or f.has_glyph(63)))
            try:
                for i in paginas:
                    if parar is not None and parar.is_set():
                        return
                    linhas = self._texto_cru(Pag("", src, i, 0, 0))
                    with LOCK:
                        p = d[i]
                        rot = p.rotation
                        if rot:
                            p.set_rotation(0)
                        if linhas:
                            p.insert_font(fontname=FONTE_OCR, fontbuffer=f.buffer)
                            m = tuple(~p.transformation_matrix)
                            x = pymupdf.TOOLS._insert_contents(p, b" ", False)  # sob a imagem
                            d.update_stream(x, ocr.fluxo(linhas, glifo, FONTE_OCR, m), compress=True)
                        d.xref_set_key(p.xref, FONTE_OCR, "true")
                        if rot:
                            p.set_rotation(rot)
                with LOCK:
                    if d.can_save_incrementally():
                        d.saveIncr()
                    else:
                        d.save(str(tmp2), encryption=pymupdf.PDF_ENCRYPT_KEEP)
            finally:
                with LOCK:
                    d.close()
                    gc.collect()
            if tmp2.exists():
                os.replace(tmp2, tmp)
            with LOCK:
                if src not in self.docs:
                    return
                self.docs[src].close()
                gc.collect()
                try:
                    _trocar(tmp, caminho)
                finally:
                    self.docs[src] = abrir_doc(caminho, senha)
                for i in paginas:
                    self._esquecer((src, i))
                    self._letras.pop((src, i), None)
                    self._escaneadas[(src, i)] = False
                self.versao_texto += 1
                e = Estado(forms=self._forms, ocultos=self._ocultos, medidas=self._medidas)
                self._forms, self._ocultos, self._medidas = {}, frozenset(), {}  # o PDF reaberto não tem as mudanças feitas em memória
                self.sincronizar(e)
        finally:
            for t in (tmp, tmp2):
                t.unlink(missing_ok=True)

    # ------------------------------------------------------------ anotações de outros programas
    def anotacoes(self, pag: Pag) -> list[dict]:
        if pag.src == "branco":
            return []
        with LOCK:
            p = self._pag(pag.src, pag.idx)
            return [{"xref": a.xref, "tipo": a.type[1], "ret": QRectF(*a.rect[:2], a.rect.width, a.rect.height),
                     "nota": a.info.get("content", "")}
                    for a in p.annots() or ()
                    if a.type[0] != pymupdf.PDF_ANNOT_POPUP
                    and (pag.src, pag.idx, a.xref) not in self._ocultos]

    def marcacoes(self, pag: Pag, objs=()) -> list[dict]:
        """Marca-textos e comentários que já estavam no PDF. Os que uma tarja vai apagar ficam fora."""
        if pag.src == "branco":
            return []
        saida, rs = [], anonimizar.areas(objs)
        with LOCK:
            p = self._pag(pag.src, pag.idx)
            fora = set(anonimizar._anotacoes_tocadas(p, rs)) if rs else ()
            for x, especie, _ in p.annot_xrefs():
                t = DE_FORA.get(especie)
                if not t or x in fora or self._bandeiras(p.parent, x) & OCULTA:
                    continue
                if t == "marca" and '"t": "marca"' not in p.parent.xref_get_key(x, CHAVE)[1]:
                    continue  # traço de caneta; o marca-texto livre do app também é gravado assim
                if p.parent.xref_get_key(x, "StateModel")[0] != "null":
                    continue  # "aceito" ou "concluído", que outros programas guardam como se fosse um comentário
                a = p.load_annot(x)
                v = a.vertices if t in DE_TEXTO else None
                quads = [[c for q in v[k:k + 4] for c in q] for k in range(0, len(v) - 3, 4)] if v else []
                cor, r = (a.colors or {}).get("stroke") or (), a.rect
                saida.append({"id": x, "t": t, "quads": quads, "ret": QRectF(*r[:2], r.width, r.height),
                              "cor": _cor_do_pdf(cor),
                              "nota": a.info.get("content", "")})
        return saida

    def favoritos(self, pags) -> dict:
        return self._das_paginas(favoritos.ler, pags)

    def falas(self, pags) -> dict:
        """As anotações de quem apresenta, guardadas no PDF."""
        return self._das_paginas(favoritos.ler_falas, pags)

    def _das_paginas(self, ler, pags) -> dict:
        saida = {}
        with LOCK:
            for src in dict.fromkeys(p.src for p in pags):
                if src in self.docs:
                    saida |= ler(self.docs[src], [p for p in pags if p.src == src])
        return saida

    # ------------------------------------------------------------ links
    def links(self, pag: Pag) -> list[dict]:
        """Links da página: `ret`, e `url` (web ou e-mail) ou `pagina`, `x` e `y` (destino no mesmo PDF).
        `altura` diz se o link informa o ponto da página, e não só qual é ela.
        Sem nenhum dos dois, o link leva a um arquivo ou programa, ou a um destino que não existe."""
        if pag.src == "branco":
            return []
        ch = (pag.src, pag.idx)
        if ch not in self._links:
            with LOCK:
                self._links[ch] = self._ler_links(*ch)
        return self._links[ch]

    def _ler_links(self, src, idx) -> list[dict]:
        saida, d = [], self.docs[src]
        try:
            pagina = self._pag(src, idx)
            k = pagina.first_link
            while k:
                uri, r = (k.uri or "").strip(), k.rect
                o = {"ret": QRectF(r.x0, r.y0, r.width, r.height), "url": "", "pagina": None, "x": None, "y": 0.0, "altura": False,
                     "interno": uri.startswith("#")}
                if o["interno"]:
                    n = d.resolve_link(uri)[0]
                    if 0 <= n < d.page_count:
                        self._pag(src, n)  # tira o giro, para o destino vir na página em pé
                        _, x, y = d.resolve_link(uri)
                        o.update(pagina=n, x=x if math.isfinite(x) else None, y=y if math.isfinite(y) else 0.0, altura=math.isfinite(y))
                else:
                    if uri.startswith("file:"):  # o MuPDF lê "www.site.com" como arquivo; o PDF diz se era endereço
                        tipo, cru = d.xref_get_key(k.xref, "A/URI")
                        uri = cru.strip() if tipo == "string" else uri
                    o["url"] = _endereco(uri)
                saida.append(o)
                k = k.next
        except Exception:  # link malformado: os que já foram lidos valem
            pass
        return saida

    # ------------------------------------------------------------ formulários
    @staticmethod
    @functools.lru_cache(None)
    def _tipos() -> dict:
        return {pymupdf.PDF_WIDGET_TYPE_TEXT: "texto", pymupdf.PDF_WIDGET_TYPE_CHECKBOX: "caixa",
                pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON: "opcao", pymupdf.PDF_WIDGET_TYPE_COMBOBOX: "lista",
                pymupdf.PDF_WIDGET_TYPE_LISTBOX: "lista", pymupdf.PDF_WIDGET_TYPE_SIGNATURE: "assinatura",
                pymupdf.PDF_WIDGET_TYPE_BUTTON: "botao"}

    def campos(self, src: str) -> list[dict]:
        if src == "branco":
            return []
        if src not in self._campos:
            lista = []
            with LOCK:
                d = self.docs[src]
                if d.is_form_pdf:
                    for i in range(d.page_count):
                        p = self._pag(src, i)
                        for w in p.widgets() or ():
                            tipo = self._tipos().get(w.field_type, "botao")
                            liga = w.on_state() if tipo in ("caixa", "opcao") else None
                            f = w.field_flags or 0
                            v = w.field_value
                            if tipo == "caixa":
                                v = v not in (False, "Off", "", None)
                            elif tipo == "opcao":
                                v = self._valor_opcao(d, w.xref)
                            lista.append({
                                "src": src, "idx": i, "xref": w.xref, "nome": w.field_name or f"x{w.xref}",
                                "tipo": tipo, "ret": QRectF(w.rect.x0, w.rect.y0, w.rect.width, w.rect.height),
                                "rotulo": w.field_label or "", "liga": liga, "valor": v,
                                "opcoes": [o if isinstance(o, str) else o[-1] for o in (w.choice_values or [])],
                                "so_leitura": bool(f & 1), "multilinha": tipo == "texto" and bool(f & 4096),
                                "max": w.text_maxlen or 0, "tam": w.text_fontsize or 0,
                                "assinado": bool(w.is_signed) if tipo == "assinatura" else False})
            self._campos[src] = lista
        return self._campos[src]

    @staticmethod
    def _valor_opcao(d, x):
        """Estado ligado do grupo de opções ao qual o botão pertence."""
        pai = d.xref_get_key(x, "Parent")
        for alvo in ([int(pai[1].split()[0])] if pai[0] == "xref" else []) + [x]:
            t, v = d.xref_get_key(alvo, "V")
            if t == "name":
                return v.lstrip("/")
        t, v = d.xref_get_key(x, "AS")
        return v.lstrip("/") if t == "name" else "Off"

    def campos_da(self, pag: Pag) -> list[dict]:
        return [c for c in self.campos(pag.src) if c["idx"] == pag.idx
                and (pag.src, pag.idx, c["xref"]) not in self._ocultos]

    def detalhes_campo(self, c: dict) -> dict:
        """Aparência e regras de um campo feito em outro programa, para convertê-lo."""
        with LOCK:
            d, x = self.docs[c["src"]], c["xref"]
            w = self._pag(c["src"], c["idx"]).load_widget(x)
            f, ff = self._bandeiras(d, x), w.field_flags or 0
            acao = {}
            if c["tipo"] == "botao":
                tipo = d.xref_get_key(x, "A/S")[1]
                if tipo == "/ResetForm":
                    acao = {"acao": "limpar"}
                elif tipo == "/Named" and d.xref_get_key(x, "A/N")[1] == "/Print":
                    acao = {"acao": "imprimir"}
                elif tipo == "/URI":
                    acao = {"acao": "link", "link": d.xref_get_key(x, "A/URI")[1]}
            giro, q = d.xref_get_key(x, "MK/R"), d.xref_get_key(x, "Q")
            scripts = {"K": w.script_stroke, "F": w.script_format, "V": w.script_change, "C": w.script_calc}
            return {"varias": bool(ff & campos_pdf.VARIAS), "obrig": bool(ff & 2), "cor": w.text_color,
                    "fundo": w.fill_color, "traco": w.border_color, "esp": w.border_width or 1,
                    "fonte": w.text_font or "", "legenda": w.button_caption or "", "acao": acao,
                    "giro": int(giro[1]) if giro[0] == "int" else 0, "q": int(q[1]) if q[0] == "int" else 0,
                    "imprimir": "papel" if f & SO_IMPRESSO else "sempre" if f & IMPRIME else "tela",
                    "scripts": {k: v for k, v in scripts.items() if v}}

    def valor(self, c: dict):
        return self._forms.get(f"{c['src']}|{c['nome']}", c["valor"])

    def _escrever(self, d, campos, nome, valor):
        for c in campos:
            if c["nome"] != nome or c["tipo"] in ("botao", "assinatura"):
                continue
            x = c["xref"]
            if c["tipo"] in ("caixa", "opcao"):
                ligado = (valor == c["liga"]) if c["tipo"] == "opcao" else bool(valor)
                est = "/" + (c["liga"] if ligado else "Off")
                d.xref_set_key(x, "AS", est)
                pai = d.xref_get_key(x, "Parent")
                v = "/" + (valor or "Off") if c["tipo"] == "opcao" else est
                if c["tipo"] == "opcao" and pai[0] == "xref":
                    d.xref_set_key(int(pai[1].split()[0]), "V", v)
                else:
                    d.xref_set_key(x, "V", v)
                continue
            p = d[c["idx"]]
            for w in p.widgets():
                if w.xref == x:
                    w.field_value = valor or " "  # vazio seria ignorado pelo MuPDF
                    w.update()
                    if not valor:
                        d.xref_set_key(x, "V", "()")
                    break

    def sincronizar(self, e: Estado):
        """Leva ao PDF em memória os valores de formulário, as anotações apagadas e as medidas das páginas."""
        if e.forms == self._forms and e.ocultos == self._ocultos and e.medidas == self._medidas:
            return
        with LOCK:
            mudou = {c.rpartition("|")[0] for c in {*e.medidas, *self._medidas} if e.medidas.get(c) != self._medidas.get(c)}
            for src in mudou & self.docs.keys():
                self._medir(src, medidas.do_pdf(e.medidas, src), any(c.rpartition("|")[0] == src for c in self._medidas))
            self._medidas = dict(e.medidas)
            for k in {k for k in {**e.forms, **self._forms} if e.forms.get(k) != self._forms.get(k)}:
                src, nome = k.split("|", 1)
                if src not in self.docs:
                    continue
                orig = next((c["valor"] for c in self.campos(src) if c["nome"] == nome), "")
                self._escrever(self.docs[src], self.campos(src), nome, e.forms.get(k, orig))
            for src, idx, x in e.ocultos ^ self._ocultos:
                if src in self.docs:
                    d = self.docs[src]
                    f = self._bandeiras(d, x)
                    d.xref_set_key(x, "F", str(f | OCULTA if (src, idx, x) in e.ocultos else f & ~OCULTA))
            for src, d in self.docs.items():  # descarta páginas em cache com a aparência antiga
                for p in list(getattr(d, "_page_refs", {}).values()):
                    try:
                        d.reload_page(p)
                    except Exception:
                        pass
            self._forms, self._ocultos = dict(e.forms), e.ocultos
            self.versao += 1

    def _medir(self, src, quais, reabrir):
        """As medidas partem sempre do PDF como está no disco: por isso, para trocá-las, ele é aberto de novo."""
        if reabrir or any(k.startswith(src + "|") for k in self._forms) or any(o[0] == src for o in self._ocultos):
            novo = abrir_doc(self.caminho(src), self.senhas.get(src))
            self.docs[src].close()
            self.docs[src] = novo
            self._forms = {k: v for k, v in self._forms.items() if not k.startswith(src + "|")}
            self._ocultos = frozenset(o for o in self._ocultos if o[0] != src)
        medidas.aplicar(self.docs[src], quais)
        pymupdf.TOOLS.store_shrink(100)  # as texturas que a biblioteca guarda sairiam fora do lugar na página mudada
        self._campos.pop(src, None)
        for guardado in (self._letras, self._escaneadas):
            for ch in [ch for ch in guardado if ch[0] == src]:
                del guardado[ch]
        self._links.clear()  # um link de outra página pode levar a uma que mudou
        self.versao_texto += 1

    def folha(self, pag: Pag) -> QRectF:
        """A folha inteira, com a parte cortada, em pontos da página como a pessoa vê."""
        if pag.src == "branco":
            return QRectF(0, 0, *pag.tam)
        with LOCK:
            p = self._pag(pag.src, pag.idx)
            r = (p.mediabox * p.transformation_matrix).normalize()
        return pintura.exibicao(pag.w, pag.h, pag.rot).mapRect(QRectF(r.x0, r.y0, r.width, r.height))

    def cortada(self, pag: Pag) -> bool:
        """Há parte da folha escondida, por um corte feito aqui ou em outro programa."""
        r = self.folha(pag)
        return r.width() > pag.tam[0] + 1 or r.height() > pag.tam[1] + 1

    # ------------------------------------------------------------ gravação
    def gravar(self, e: Estado, destino: Path, imagens: pintura.Imagens, indices=None, dados=True, senha=None):
        """Grava em arquivo temporário, confere e só então troca o destino.

        `dados`: ao anonimizar, apaga também autor, título e outros dados do arquivo.
        `senha`: None mantém a proteção atual, "" retira, e outro texto passa a ser a senha para abrir.
        """
        self.incorporar()
        destino = Path(destino)
        tmp = destino.with_name(f".~{destino.stem}-{novo_id()}.pdf")
        tmp2 = tmp.with_name(tmp.name + "2")
        pags = e.pags if indices is None else tuple(e.pags[i] for i in indices)
        try:
            shutil.copyfile(self.caminho("base"), tmp)
            with LOCK:
                d = abrir_doc(tmp, self.senhas["base"])
                try:
                    inteiro = self._montar(d, e, pags, imagens, dados, indices is not None)
                    if senha is not None:
                        cifra = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": senha, "owner_pw": senha,
                                 "permissions": -1} if senha else {"encryption": pymupdf.PDF_ENCRYPT_NONE}
                        d.save(str(tmp2), garbage=1, deflate=True, **cifra)
                    elif inteiro or not d.can_save_incrementally():
                        d.save(str(tmp2), garbage=1, deflate=True, encryption=pymupdf.PDF_ENCRYPT_KEEP)
                    else:
                        d.saveIncr()
                finally:
                    d.close()
                    gc.collect()  # campos já lidos podem manter o arquivo aberto
                if tmp2.exists():
                    os.replace(tmp2, tmp)
                conf = abrir_doc(tmp, self.senhas["base"] if senha is None else senha or None)
                n = conf.page_count
                conf.close()
            if n != len(pags):
                raise OSError(tr("A conferência falhou: {0} páginas gravadas de {1}.", n, len(pags)))
            os.replace(tmp, destino)
        finally:
            for t in (tmp, tmp2):
                if t.exists():
                    t.unlink()

    @staticmethod
    def _retirar(p, x):
        if any(a[0] == x and a[1] == pymupdf.PDF_ANNOT_WIDGET for a in p.annot_xrefs()):
            p.delete_widget(p.load_widget(x))
        else:
            a = p.load_annot(x)
            if a:
                p.delete_annot(a)

    def _montar(self, d, e: Estado, pags, imagens, dados=True, parte=False) -> bool:
        n0 = d.page_count
        marcadas = {}
        for pag in pags:
            rs, ficam, assar = anonimizar.separar(e.da_pagina(pag.uid))
            if rs:
                marcadas[pag.uid] = rs, assar
                e = e.com_objs(pag.uid, ficam)
        # anotações apagadas e formulários do documento principal
        for src, idx, x in e.ocultos:
            if src == "base":
                p = d[idx]
                self._retirar(p, x)
        for k, v in e.forms.items():
            src, nome = k.split("|", 1)
            if src == "base":
                self._escrever(d, self.campos("base"), nome, v)
        medidas.aplicar(d, medidas.do_pdf(e.medidas, "base"))
        # objetos: aparências criadas em páginas provisórias no fim do arquivo
        feitos = self._aparencias(d, e, pags, imagens)
        provisorias = d.page_count > n0
        # páginas novas e inseridas
        seq, extras = [], {}
        for pag in pags:
            if pag.src == "base":
                seq.append(pag.idx)
                continue
            if pag.src == "branco":
                d.new_page(-1, width=pag.w, height=pag.h)
            else:
                if pag.src not in extras:
                    x = abrir_doc(self.caminho(pag.src), self.senhas.get(pag.src))
                    for k, v in e.forms.items():
                        src, nome = k.split("|", 1)
                        if src == pag.src:
                            self._escrever(x, self.campos(src), nome, v)
                    for src, idx, xr in e.ocultos:
                        if src == pag.src:
                            self._retirar(x[idx], xr)
                    medidas.aplicar(x, medidas.do_pdf(e.medidas, pag.src))
                    extras[pag.src] = x
                d.insert_pdf(extras[pag.src], from_page=pag.idx, to_page=pag.idx)
            seq.append(d.page_count - 1)
        for x in extras.values():
            x.close()
        estrutura = seq != list(range(n0))
        if estrutura or provisorias:
            d.select(seq)
        formulario, textos, trocadas = [], set(), {}
        numerar = fixos.Gravador(d, e, parte) if e.fixos else None
        for i, pag in enumerate(pags):
            novos = feitos.get(pag.uid)
            p = d[i]
            if pag.uid in marcadas:
                rs, assar = marcadas[pag.uid]
                if p.rotation:
                    p.set_rotation(0)
                if assar:
                    self._assar(d, p, [n for n in novos if n[0]["id"] in assar])
                    novos = [n for n in novos if n[0]["id"] not in assar]
                textos |= anonimizar.pagina(d, i, rs, trocadas)
                p = d[i]
            if novos and p.rotation:
                p.set_rotation(0)
            if novos:
                self._anexar(d, p, [n for n in novos if n[0]["t"] != "campo"])
                aps = {n[0]["id"]: n[1] for n in novos if n[0]["t"] == "campo"}
                m = p.transformation_matrix
                formulario += [(d.page_xref(i), m, o, aps[o["id"]]) for o in regras.na_ordem(e, pag)]
                p = d[i]
            if numerar:
                if p.rotation:
                    p.set_rotation(0)
                numerar.pagina(p, pag)
                p = d[i]
            if p.rotation != pag.rot % 360:
                p.set_rotation(pag.rot % 360)
        campos_pdf.gravar(d, formulario)
        if numerar:
            numerar.fim()
        nomes, falas = e.favoritos, e.falas
        if e.dados:
            from . import dados as dados_do_arquivo  # a janela dela usa este módulo
            dados_do_arquivo.gravar(d, e.dados)
        if marcadas:
            anonimizar.documento(d, textos, trocadas, dados)
            nomes = {} if dados else {k: anonimizar.sem_textos(v, textos) for k, v in nomes.items()}
            falas = {} if dados else {k: anonimizar.linhas_sem_textos(v, textos) for k, v in falas.items()}
        apagou = favoritos.gravar(d, pags, nomes, falas)  # por último: mudar a ordem das páginas apagaria o que veio antes
        return estrutura or bool(marcadas) or apagou or bool(e.dados)  # gravar só no fim do arquivo deixaria nele os dados antigos

    @staticmethod
    def _assar(d, p, itens):
        """Passa objetos do app para o conteúdo da página, para a anonimização alcançar cada parte deles."""
        tm = ~p.transformation_matrix
        s, nomes = [], {}
        for o, ap, img in itens:
            r = pintura.caixa(o)
            nome = "CarA" + o["id"]
            if o["t"] in ("marca", "imagem"):
                conteudo, recursos, _ = _fluxo(o, lambda x, y: tuple(pymupdf.Point(x, y) * tm), img)
                a, b = pymupdf.Point(r.left(), r.bottom()) * tm, pymupdf.Point(r.right(), r.top()) * tm
                ap = d.get_new_xref()
                d.update_object(ap, "<</Type/XObject/Subtype/Form/BBox[%.3f %.3f %.3f %.3f]/Resources<<%s>>>>"
                                % (a.x, a.y, b.x, b.y, recursos))
                d.update_stream(ap, conteudo.encode())
                s.append(f"q /{nome} Do Q")
            else:
                q = pymupdf.Point(r.left(), r.top() + math.ceil(r.height()) + 1) * tm
                s.append(f"q 1 0 0 1 {q.x:.3f} {q.y:.3f} cm /{nome} Do Q")
            nomes[nome] = ap
        if not p.is_wrapped:
            p.wrap_contents()
        x = pymupdf.TOOLS._insert_contents(p, b" ", True)
        d.update_stream(x, "\n".join(s).encode())
        anonimizar.recurso(d, p, "XObject", nomes)

    def _aparencias(self, d, e, pags, imagens) -> dict:
        """uid -> [(objeto, xref da aparência ou None, xref da imagem)]"""
        qt, saida = [], {}
        for pag in pags:
            for o in e.da_pagina(pag.uid):
                saida.setdefault(pag.uid, []).append([o, None, None])
                if o["t"] == "campo":
                    saida[pag.uid][-1][1] = {}
                    qt += [(saida[pag.uid][-1], v, x, campos_pdf.retangulo(o)) for v, x in campos_pdf.variantes(o)]
                elif o["t"] not in ("grifo", "sublinhado", "riscado", "marca", "imagem"):
                    qt.append((saida[pag.uid][-1], "", o, pintura.caixa(o)))
        if qt:
            buf = QBuffer()
            buf.open(QIODevice.WriteOnly)
            w = QPdfWriter(buf)
            w.setResolution(1200)
            w.setPageMargins(QMarginsF(0, 0, 0, 0))
            pintor = None
            for _, _, o, r in qt:
                w.setPageSize(QPageSize(QSizeF(math.ceil(r.width()) + 1, math.ceil(r.height()) + 1),
                                        QPageSize.Point, "", QPageSize.ExactMatch))
                if pintor is None:
                    pintor = QPainter(w)
                else:
                    w.newPage()
                pintor.save()
                pintor.scale(1200 / 72, 1200 / 72)
                pintor.translate(-r.topLeft())
                pintura.pintar(pintor, o, imagens)
                pintor.restore()
            pintor.end()
            tmp = pymupdf.open("pdf", bytes(buf.data()))
            ini = d.page_count
            d.insert_pdf(tmp, annots=False, links=False)
            tmp.close()
            for k, (item, variante, _, r) in enumerate(qt):
                p = d[ini + k]
                corpo = b"\n".join(d.xref_stream(c) for c in p.get_contents())
                x = d.get_new_xref()
                recursos = d.xref_get_key(p.xref, "Resources")[1]
                w, h = p.rect.width, p.rect.height
                area = (0, h - r.height(), r.width(), h) if variante else (0, 0, w, h)  # campo: medida exata
                d.update_object(x, "<</Type/XObject/Subtype/Form/BBox[%g %g %g %g]/Resources %s>>"
                                % (*area, "<<>>" if recursos == "null" else recursos))
                d.update_stream(x, corpo or b" ")
                if variante:
                    item[1][variante] = x
                else:
                    item[1] = x
        com_img = [i for l in saida.values() for i in l if i[0]["t"] == "imagem"]
        if com_img:
            p = d.new_page(-1, width=100, height=100)
            vistos = {}
            for item in com_img:
                nome = item[0]["img"]
                if nome not in vistos:
                    vistos[nome] = p.insert_image(pymupdf.Rect(0, 0, 10, 10),
                                                  stream=imagens.caminho(nome).read_bytes(),
                                                  keep_proportion=False)
                item[2] = vistos[nome]
        return saida

    def _anexar(self, d, p, itens):
        tm = ~p.transformation_matrix

        def pdf(x, y):
            q = pymupdf.Point(x, y) * tm
            return q.x, q.y

        if not itens:
            return
        refs = []
        for o, ap, img in itens:
            r = pintura.caixa(o)
            extra, conteudo = "", None
            if o["t"] in ("grifo", "sublinhado", "riscado", "marca", "imagem"):
                conteudo, recursos, extra = _fluxo(o, pdf, img)
            else:
                larg, alt = math.ceil(r.width()) + 1, math.ceil(r.height()) + 1
                r = QRectF(r.left(), r.top(), larg, alt)
            x0, y1 = pdf(r.left(), r.top())
            x1, y0 = pdf(r.right(), r.bottom())
            if conteudo is not None:
                ap = d.get_new_xref()
                d.update_object(ap, "<</Type/XObject/Subtype/Form/BBox[%.3f %.3f %.3f %.3f]/Resources<<%s>>>>"
                                % (x0, y0, x1, y1, recursos))
                d.update_stream(ap, conteudo.encode())
            sub, mais = _subtipo(o, pdf)
            guardado = {k: v for k, v in o.items() if k not in ("img", "orig")}
            guardado["_ret"] = [round(v, 3) for v in (x0, y0, x1, y1)]
            nota = o.get("nota") or (o.get("texto") if o["t"] in ("texto", "nota") else "") or ""
            a = d.get_new_xref()
            d.update_object(a, "<</Type/Annot/Subtype/%s/Rect[%.3f %.3f %.3f %.3f]/F 4/P %d 0 R/NM %s"
                               "/M %s/AP<</N %d 0 R>>%s%s%s/%s %s>>" % (
                                   sub, x0, y0, x1, y1, p.xref, pymupdf.get_pdf_str(o["id"]),
                                   pymupdf.get_pdf_str(pymupdf.get_pdf_now()), ap, mais, extra,
                                   "/Contents " + pymupdf.get_pdf_str(nota) if nota else "",
                                   CHAVE, pymupdf.get_pdf_str(json.dumps(guardado))))
            refs.append(f"{a} 0 R")
        tipo, atual = d.xref_get_key(p.xref, "Annots")
        if tipo == "xref":
            atual = d.xref_object(int(atual.split()[0]), compressed=True)
        antes = atual.strip()[1:-1] if tipo != "null" else ""
        d.xref_set_key(p.xref, "Annots", f"[{antes} {' '.join(refs)}]")


def _rgb(cor: str) -> str:
    return "%.3f %.3f %.3f" % tuple(int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _fluxo(o, pdf, img):
    """Aparência escrita à mão: grifos usam multiplicação, e imagens mantêm os bytes originais."""
    op = o.get("opac", 1)
    gs = "/ExtGState<</G<</ca %.3f/CA %.3f%s>>>>" % (
        op, op, "/BM/Multiply" if o["t"] in ("grifo", "marca") else "")
    s = ["/G gs"]
    if o["t"] == "imagem":
        r, g = pintura.ret(o), pintura.giro(o)
        ll, lr, ul = (pdf(q.x(), q.y()) for q in (g.map(r.bottomLeft()), g.map(r.bottomRight()), g.map(r.topLeft())))
        s.append("q %.4f %.4f %.4f %.4f %.4f %.4f cm /I Do Q" % (
            lr[0] - ll[0], lr[1] - ll[1], ul[0] - ll[0], ul[1] - ll[1], ll[0], ll[1]))
        return "\n".join(s), gs + "/XObject<</I %d 0 R>>" % img, f"/{CHAVE}Img {img} 0 R"
    if o["t"] == "marca":
        g = pintura.giro(o)
        s.append("%s RG %.3f w 0 J 1 j" % (_rgb(o["cor"]), o["esp"]))
        cam = pintura.caminho_tinta(o)
        i = 0
        while i < cam.elementCount():
            el = cam.elementAt(i)
            if el.isCurveTo():
                pts = [pdf(*(g.map(QPointF(cam.elementAt(i + k).x, cam.elementAt(i + k).y)).toTuple()))
                       for k in range(3)]
                s.append("%.3f %.3f %.3f %.3f %.3f %.3f c" % tuple(v for q in pts for v in q))
                i += 3
                continue
            s.append("%.3f %.3f %s" % (*pdf(*g.map(QPointF(el.x, el.y)).toTuple()), "m" if el.isMoveTo() else "l"))
            i += 1
        s.append("S")
        return "\n".join(s), gs, ""
    s.append("%s %s" % (_rgb(o["cor"]), "rg" if o["t"] == "grifo" else "RG"))
    for ul, ur, lr, ll in pintura.pontos_quads(o):
        if o["t"] == "grifo":
            pts = [pdf(q.x(), q.y()) for q in (ul, ur, lr, ll)]
            s.append("%.3f %.3f m %.3f %.3f l %.3f %.3f l %.3f %.3f l h" % tuple(v for q in pts for v in q))
        else:
            k = .96 if o["t"] == "sublinhado" else .55
            alt = math.hypot(ll.x() - ul.x(), ll.y() - ul.y())
            a, b = ul + (ll - ul) * k, ur + (lr - ur) * k
            s.append("%.3f w %.3f %.3f m %.3f %.3f l S" % (max(.7, alt * .07), *pdf(a.x(), a.y()), *pdf(b.x(), b.y())))
    if o["t"] == "grifo":
        s.append("f")
    return "\n".join(s), gs, ""


def _subtipo(o, pdf):
    """Tipo padrão do PDF, para que outros leitores reconheçam a marcação."""
    t = o["t"]
    cor = "/C[%s]/CA %.3f" % (_rgb(o.get("cor", "#000000")), o.get("opac", 1))
    if t in ("grifo", "sublinhado", "riscado"):
        q = " ".join("%.3f %.3f" % pdf(q[i], q[i + 1]) for q in o["quads"] for i in (0, 2, 4, 6))
        return {"grifo": "Highlight", "sublinhado": "Underline", "riscado": "StrikeOut"}[t], cor + f"/QuadPoints[{q}]"
    if t in ("tinta", "marca"):
        g = pintura.giro(o)
        ink = "".join("[" + " ".join("%.2f %.2f" % pdf(*g.map(QPointF(*pt)).toTuple()) for pt in tr) + "]"
                      for tr in pintura.tracos_abs(o))
        return "Ink", cor + f"/InkList[{ink}]/BS<</W {o['esp']:.2f}>>"
    if t == "nota":
        return "Text", cor + "/Name/Comment"
    if t == "texto":
        return "FreeText", "/DA(/Helv %g Tf %s rg)" % (o["tam"], _rgb(o["cor"]))
    return "Stamp", ""


def compor(acervo: Acervo, e: Estado, i: int, escala: float, imagens, modo="impressao", marcas=True, parte: QRectF | None = None) -> QImage:
    """Página final em imagem, para imprimir ou exportar. `parte`: só este pedaço, em pontos da página como vista."""
    pag = e.pags[i]
    return sobrepor(acervo.desenhar(pag, escala, parte, modo=modo, marcas=marcas), e, pag, imagens, modo, marcas, parte, escala)


def sobrepor(img: QImage, e: Estado, pag: Pag, imagens, modo="impressao", marcas=True, parte: QRectF | None = None, escala=1.0) -> QImage:
    """Põe sobre a imagem da página o que foi feito no Caramelo. `escala` só importa com `parte`."""
    img = img.convertToFormat(QImage.Format_RGB32)
    p = QPainter(img)
    if parte is None:
        p.scale(img.width() / pag.tam[0], img.height() / pag.tam[1])
    else:
        p.scale(escala, escala)
        p.translate(-parte.topLeft())
    fixos.pintar(p, e, pag)
    p.setTransform(pintura.exibicao(pag.w, pag.h, pag.rot), True)
    for o in anonimizar.por_cima(regras.filtrar(e, e.da_pagina(pag.uid), "papel" if modo == "impressao" else "tela")):
        if marcas or o["t"] not in MARCACOES:
            pintura.pintar(p, o, imagens)
    p.end()
    return img
