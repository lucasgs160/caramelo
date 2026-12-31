"""Acha o que mudou entre dois PDFs: as palavras que saíram e entraram, e as áreas que têm outra aparência.

Nada aqui altera os PDFs. As páginas são citadas pelo índice, e os lugares ficam nas coordenadas da página sem rotação.
"""
from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from . import pintura
from .pdfio import quads_letras
from .tardio import np

MARGEM = .1  # da altura da página, em cima e embaixo: onde ficam cabeçalho, rodapé e número
REPETE = 3  # páginas com a mesma linha na margem, para ela contar como cabeçalho ou rodapé
JUNTO = 2  # palavras iguais entre duas mudanças que ainda fazem delas uma só
ESCALA = 2.0  # 144 pontos por polegada: a vírgula e o ponto não se confundem
LIMIAR = 48  # de 255: o que a compressão de uma imagem muda fica abaixo
BLOCO = 12  # pixels do quadrinho em que as diferenças são agrupadas
MAX_AREAS = 12  # por página: acima disso, uma só, com a parte que mudou
MAX_PONTOS = 12e6  # por página: um pôster é comparado com menos detalhe, para caber na memória


# ================================================================ palavras
class Palavra:
    __slots__ = ("chave", "texto", "pag", "quads", "y", "quebrada")

    def __init__(self, chave, texto, pag, quads, y, quebrada=False):
        self.chave, self.texto, self.pag, self.quads = chave, texto, pag, quads
        self.y = y  # altura na página como vista, de 0 a 1
        self.quebrada = quebrada  # começa a linha, ou foi remontada de duas

    def em(self, pag):
        """A mesma palavra, em uma página que mudou de lugar. A de antes pode estar na tela, e não é alterada."""
        return Palavra(self.chave, self.texto, pag, self.quads, self.y, self.quebrada)

    def __repr__(self):
        return f"{self.texto}@{self.pag}"


@dataclass
class Mudanca:
    """Um trecho que mudou. `saiu` e `entrou` são só as palavras diferentes; os textos incluem as iguais no meio delas."""
    saiu: list
    entrou: list
    texto_a: str
    texto_b: str
    lugar_a: tuple | None  # (página, retângulo), mesmo quando nada saiu
    lugar_b: tuple | None
    paginas: int = 0  # em quantas páginas se repete, se está no cabeçalho ou no rodapé

    def igual(self, o) -> bool:
        return (self.texto_a, self.texto_b, self.lugar_a, self.lugar_b) == (o.texto_a, o.texto_b, o.lugar_a, o.lugar_b)


def _sem_espaco(c: str) -> bool:
    """Escritas que não separam as palavras: cada sinal conta como uma."""
    n = ord(c)
    return n >= 0x3040 and (0x3040 <= n <= 0x30FF or 0x3400 <= n <= 0x9FFF or 0xF900 <= n <= 0xFAFF or 0x20000 <= n <= 0x3FFFF)


def _chave(t: str) -> str:
    return unicodedata.normalize("NFKC", t).replace("\u00ad", "")


def _retangulo(quads) -> QRectF:
    xs, ys = [x for q in quads for x in q[0::2]], [y for q in quads for y in q[1::2]]
    return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _quad(r: QRectF) -> list:
    return [r.left(), r.top(), r.right(), r.top(), r.left(), r.bottom(), r.right(), r.bottom()]


def _altura(pag):
    """Função que dá a altura de um ponto na página como vista, de 0 a 1."""
    t, h = pintura.exibicao(pag.w, pag.h, pag.rot), max(1, pag.tam[1])
    a, b, c = t.m12() / h, t.m22() / h, t.dy() / h
    return lambda x, y: min(1.0, max(0.0, a * x + b * y + c))


def palavras_da_pagina(letras, pag, n: int) -> list[Palavra]:
    """`letras`: as da página, na ordem do PDF. A palavra partida no fim da linha é remontada."""
    trechos, ini, altura = [], None, _altura(pag)
    for k, l in enumerate(letras):
        solta = _sem_espaco(l.c)
        if ini is not None and (l.c.isspace() or solta or letras[k - 1].linha != l.linha or _sem_espaco(letras[k - 1].c)):
            trechos.append((ini, k))
            ini = None
        if ini is None and not l.c.isspace():
            ini = k
    if ini is not None:
        trechos.append((ini, len(letras)))
    saida, antes = [], None
    for a, b in trechos:
        t = "".join(l.c for l in letras[a:b])
        if not _chave(t).strip():
            continue
        quads = quads_letras(letras, a, b)
        if not quads:
            continue
        comeca = antes is None or letras[antes].linha != letras[a].linha
        u = saida[-1] if saida else None
        if comeca and u and len(u.texto) > 1 and u.texto[-1] in "-\u00ad\u2010" and u.texto[-2].isalpha() and t[0].islower():
            u.texto = u.texto[:-1] + t
            u.chave, u.quads, u.quebrada = _chave(u.texto), u.quads + quads, True
        else:
            saida.append(Palavra(_chave(t), t, n, quads, altura(letras[a].ox, letras[a].oy), comeca))
        antes = a
    return saida


def palavras_soltas(aba, estado, pag, n: int) -> list[Palavra]:
    """O que está em campos preenchidos e em caixas de texto feitas no Caramelo, que não fazem parte do texto do PDF."""
    lista = [(c["ret"], str(v)) for c in aba.acervo.campos_da(pag) if c["tipo"] not in ("caixa", "opcao", "botao", "assinatura")
             and isinstance(v := aba.acervo.valor(c), str)]
    lista += [(pintura.caixa(o), o.get("texto", "")) for o in estado.da_pagina(pag.uid) if o["t"] == "texto"]
    lista = [(r, t) for r, t in lista if t.strip()]
    lista.sort(key=lambda x: (round(x[0].top()), x[0].left()))
    altura = _altura(pag)
    return [Palavra(_chave(p), p, n, [_quad(r)], altura(r.center().x(), r.center().y())) for r, t in lista for p in t.split()]


# ================================================================ cabeçalho e rodapé
NUMERO = re.compile(r"\d{1,18}")


def _linhas_da_margem(paginas) -> list[tuple]:
    """(página, em cima?, palavras) de cada linha que está inteira na margem."""
    saida = []
    for n, ps in enumerate(paginas):
        linhas = defaultdict(list)
        for p in ps:
            if p.y < MARGEM or p.y > 1 - MARGEM:
                linhas[(p.y < MARGEM, round(p.quads[0][5]))].append(p)
        saida += [(n, topo, l) for (topo, _), l in sorted(linhas.items(), key=lambda x: (not x[0][0], x[0][1]))]
    return saida


def _molde(linha) -> str:
    return NUMERO.sub("#", " ".join(p.chave for p in linha))


def _mascarar(linha, fixos) -> list[str]:
    """As chaves da linha, com # no lugar dos números que acompanham a página."""
    k = iter(fixos)
    return [NUMERO.sub(lambda m: m.group() if next(k) else "#", p.chave) for p in linha]


@dataclass
class Corrido:
    """Uma linha de cabeçalho ou rodapé: `linha` é a da primeira página em que ela aparece."""
    molde: str
    fixos: tuple  # de cada número da linha: é sempre o mesmo?
    saltos: set  # diferença entre os outros números e a página
    chaves: list
    paginas: int
    linha: list


def corridos(paginas) -> tuple[list, set]:
    """As linhas que se repetem nas margens e os ids das palavras de todas elas.

    O número que acompanha a página conta como igual em todas. Qualquer outro que varie tira a linha daqui: pode ser uma
    tabela que continua na página seguinte, e ela é comparada como o resto do texto."""
    grupos = defaultdict(list)
    for n, topo, l in _linhas_da_margem(paginas):
        grupos[(topo, _molde(l))].append((n, l))
    achados, ids = {}, set()
    for (_topo, molde), linhas in grupos.items():
        if len(linhas) < REPETE:
            continue
        nums = [[int(x) for x in NUMERO.findall(" ".join(p.chave for p in l))] for _, l in linhas]
        fixos = tuple(len({v[k] for v in nums}) == 1 for k in range(len(nums[0])))
        por_salto = defaultdict(list)
        for (n, l), v in zip(linhas, nums):
            por_salto[tuple(x - n for f, x in zip(fixos, v) if not f)].append((n, l))
        for salto, iguais in por_salto.items():
            if len({n for n, _ in iguais}) < REPETE:
                continue
            chaves = _mascarar(iguais[0][1], fixos)
            c = achados.setdefault(" ".join(chaves), Corrido(molde, fixos, set(), chaves, 0, iguais[0][1]))
            c.paginas += len(iguais)
            c.saltos.update(salto)
            ids.update(id(p) for _, l in iguais for p in l)
    return list(achados.values()), ids


def _tirar_corridos(a, b):
    """Separa das duas versões as linhas repetidas, inclusive a que só se repete o bastante em uma delas."""
    (ca, ia), (cb, ib) = corridos(a), corridos(b)
    todos = [*ca, *cb]
    for paginas, seus, ids in ((a, ca, ia), (b, cb, ib)):
        for n, _topo, l in _linhas_da_margem(paginas):
            if id(l[0]) in ids:
                continue
            molde = _molde(l)
            for c in todos:
                if c.molde != molde:
                    continue
                nums = [int(x) for x in NUMERO.findall(" ".join(p.chave for p in l))]
                if any(min(abs(x - n - s) for s in c.saltos) > 20 for f, x in zip(c.fixos, nums) if not f):
                    continue  # um número qualquer, e não o da página
                chaves = _mascarar(l, c.fixos)
                meu = next((x for x in seus if x.chaves == chaves), None)
                if meu:
                    meu.paginas += 1
                else:
                    seus.append(Corrido(molde, c.fixos, c.saltos, chaves, 1, l))
                ids.update(id(p) for p in l)
                break
    for seus in (ca, cb):
        seus.sort(key=lambda c: (c.linha[0].pag, c.linha[0].y))
    return ca, cb, *([p for ps in paginas for p in ps if id(p) not in ids] for paginas, ids in ((a, ia), (b, ib)))


# ================================================================ alinhar
def _crescente(pares) -> list:
    """A maior sequência que cresce nos dois lados. `pares` já vem na ordem do primeiro."""
    fins, onde, antes = [], [], [None] * len(pares)
    for k, (_, j) in enumerate(pares):
        n = bisect_left(fins, j)
        antes[k] = onde[n - 1] if n else None
        if n == len(fins):
            fins.append(j)
            onde.append(k)
        else:
            fins[n], onde[n] = j, k
    saida, k = [], onde[-1] if onde else None
    while k is not None:
        saida.append(pares[k])
        k = antes[k]
    return saida[::-1]


def _ancoras(a, b, i1, i2, j1, j2) -> list:
    """Sequências que aparecem uma vez só em cada lado: quanto mais longas, menos coincidência."""
    for n in (6, 3, 1):
        if min(i2 - i1, j2 - j1) < n:
            continue

        def unicas(s, x, y):
            onde = {}
            for k in range(x, y - n + 1):
                t = tuple(s[k:k + n])
                onde[t] = None if t in onde else k
            return onde
        ub = unicas(b, j1, j2)
        pares = [(k, j) for t, k in unicas(a, i1, i2).items() if k is not None and (j := ub.get(t)) is not None]
        pares.sort()
        if pares:
            return _crescente(pares)
    return []


def alinhar(a, b, vivo=lambda: None) -> list[tuple]:
    """[(início em a, início em b, quantas)]: os trechos iguais, na ordem. `vivo` pode interromper, com uma exceção."""
    iguais, pilha = [], [(0, len(a), 0, len(b))]
    while pilha:
        vivo()
        i1, i2, j1, j2 = pilha.pop()
        n = 0
        while i1 + n < i2 and j1 + n < j2 and a[i1 + n] == b[j1 + n]:
            n += 1
        if n:
            iguais.append((i1, j1, n))
            i1, j1 = i1 + n, j1 + n
        n = 0
        while i2 - n > i1 and j2 - n > j1 and a[i2 - n - 1] == b[j2 - n - 1]:
            n += 1
        if n:
            i2, j2 = i2 - n, j2 - n
            iguais.append((i2, j2, n))
        if i1 >= i2 or j1 >= j2:
            continue
        if (i2 - i1) * (j2 - j1) > 60000:
            ancoras = _ancoras(a, b, i1, i2, j1, j2)
            if ancoras:
                x, y = i1, j1
                for i, j in ancoras:
                    if i < x or j < y:
                        continue  # já dentro do trecho anterior
                    n = 0
                    while i + n < i2 and j + n < j2 and a[i + n] == b[j + n]:
                        n += 1
                    pilha.append((x, i, y, j))
                    iguais.append((i, j, n))
                    x, y = i + n, j + n
                pilha.append((x, i2, y, j2))
                continue
            if (i2 - i1) * (j2 - j1) > 4e6:
                continue  # nada em comum que sirva de guia: é texto trocado
        s = SequenceMatcher(None, a[i1:i2], b[j1:j2], autojunk=(i2 - i1) * (j2 - j1) > 60000)
        iguais += [(i1 + i, j1 + j, n) for i, j, n in s.get_matching_blocks() if n]
    iguais.sort()
    juntos = []
    for i, j, n in iguais:
        if juntos and juntos[-1][0] + juntos[-1][2] == i and juntos[-1][1] + juntos[-1][2] == j:
            juntos[-1][2] += n
        else:
            juntos.append([i, j, n])
    return [tuple(x) for x in juntos]


def _limpar(iguais, na, nb) -> list:
    """Uma ou duas palavras iguais no meio de um trecho reescrito são coincidência, e picariam a mudança."""
    while True:
        fica, mudou = [], False
        for k, (i, j, n) in enumerate(iguais):
            pi, pj = (fica[-1][0] + fica[-1][2], fica[-1][1] + fica[-1][2]) if fica else (0, 0)
            si, sj = iguais[k + 1][:2] if k + 1 < len(iguais) else (na, nb)
            if n <= 2 and max(i - pi, j - pj) >= 4 * n and max(si - i - n, sj - j - n) >= 4 * n:
                mudou = True
            else:
                fica.append((i, j, n))
        if not mudou:
            return fica
        iguais = fica


def _so_quebra(sa, sb) -> bool:
    """A mesma palavra, partida em outro ponto pelo fim da linha?"""
    if not any(p.quebrada for p in [*sa[1:], *sb[1:]]) and not (len(sa) == len(sb) == 1 and (sa[0].quebrada or sb[0].quebrada)):
        return False
    junta = lambda s: re.sub(r"(?<=[^\W\d_])[-\u2010]", "", "".join(p.chave for p in s))
    return junta(sa) == junta(sb)


def _texto(s) -> str:
    saida = ""
    for p in s:
        cola = saida and _sem_espaco(saida[-1]) and _sem_espaco(p.texto[0])
        saida += ("" if not saida or cola else " ") + p.texto
    return saida


def _vao(s, k) -> tuple | None:
    """Onde a palavra `k` entraria: um risco depois da anterior ou antes da seguinte."""
    if k:
        q, pag = s[k - 1].quads[-1], s[k - 1].pag
        return pag, QRectF(max(q[2], q[6]) + 1, min(q[3], q[7]), 1.5, abs(q[7] - q[3])) if abs(q[7] - q[3]) > 1 else _retangulo([q])
    if s:
        return s[0].pag, _retangulo(s[0].quads[:1])
    return None


def _mudancas(a, b, iguais, paginas=None) -> list[Mudanca]:
    trechos, i, j = [], 0, 0
    for x, y, n in [*iguais, (len(a), len(b), 0)]:
        if (x > i or y > j) and not _so_quebra(a[i:x], b[j:y]):
            if trechos and i - trechos[-1][-1][1] <= JUNTO and j - trechos[-1][-1][3] <= JUNTO:
                trechos[-1].append((i, x, j, y))
            else:
                trechos.append([(i, x, j, y)])
        i, j = x + n, y + n
    saida = []
    for t in trechos:
        i1, i2, j1, j2 = t[0][0], t[-1][1], t[0][2], t[-1][3]
        sa, sb = [p for i, x, _, _ in t for p in a[i:x]], [p for _, _, j, y in t for p in b[j:y]]
        lugar = lambda s, todas, k: (s[0].pag, _retangulo([q for p in s if p.pag == s[0].pag for q in p.quads])) if s else _vao(todas, k)
        saida.append(Mudanca(sa, sb, _texto(a[i1:i2]) if sa else "", _texto(b[j1:j2]) if sb else "", lugar(sa, a, i1), lugar(sb, b, j1),
                             max((paginas(p) for p in (*sa, *sb)), default=0) if paginas else 0))
    return saida


@dataclass
class Palavras:
    mudancas: list
    pares: list  # [(página em a ou None, página em b ou None)]
    mapa: list  # [(ponto em a, ponto em b)], em páginas, crescente nos dois
    sairam: int = 0
    entraram: int = 0
    total: tuple = (0, 0)
    parecidos: float = 1.0  # parte das palavras que está nos dois


def comparar_palavras(a, b, semelhanca=None, vivo=lambda: None) -> Palavras:
    """`a` e `b`: as palavras de cada página. `semelhanca(lista_a, lista_b)`: pares de páginas sem texto que se parecem."""
    ca, cb, fa, fb = _tirar_corridos(a, b)
    ordem = {}
    ka, kb = ([ordem.setdefault(p.chave, len(ordem)) for p in f] for f in (fa, fb))
    iguais = _limpar(alinhar(ka, kb, vivo), len(ka), len(kb))
    lista = _mudancas(fa, fb, iguais)
    # cabeçalhos e rodapés: cada um conta uma vez, na primeira página em que aparece
    quantas = {id(p): c.paginas for c in (*ca, *cb) for p in c.linha}
    linhas, chaves = ([p for c in lado for p in c.linha] for lado in (ca, cb)), ([k for c in lado for k in c.chaves] for lado in (ca, cb))
    lista += _mudancas(*linhas, alinhar(*chaves), lambda p: quantas[id(p)])
    onde = lambda m: (m.lugar_b or (0, QRectF()), m.lugar_a or (0, QRectF()))
    lista.sort(key=lambda m: (onde(m)[0][0], onde(m)[0][1].top(), onde(m)[1][0], onde(m)[1][1].top()))
    n = sum(x[2] for x in iguais)
    r = Palavras(lista, emparelhar(a, b, fa, fb, iguais, semelhanca), [], sum(len(m.saiu) for m in lista), sum(len(m.entrou) for m in lista),
                 (sum(map(len, a)), sum(map(len, b))), n / max(1, min(len(fa), len(fb))))
    r.mapa = _mapa(fa, fb, iguais, r.pares, len(a), len(b))
    return r


# ================================================================ páginas
def emparelhar(a, b, fa, fb, iguais, semelhanca=None) -> list[tuple]:
    """Que página de um corresponde a que página do outro, sem cruzar. As que só existem em um ficam com None no outro."""
    comuns = Counter()
    for i, j, n in iguais:
        for k in range(n):
            comuns[(fa[i + k].pag, fb[j + k].pag)] += 1
    ta, tb = Counter(p.pag for p in fa), Counter(p.pag for p in fb)
    notas = {(i, j): c / max(ta[i], tb[j]) for (i, j), c in comuns.items()}
    notas = {k: v for k, v in notas.items() if v > .15}
    sem = [i for i in range(len(a)) if not ta[i]], [j for j in range(len(b)) if not tb[j]]
    if sem[0] and sem[1]:
        notas.update(semelhanca(*sem) if semelhanca else {(i, j): .5 for i in sem[0] for j in sem[1] if i == j})
    # a sequência crescente de maior nota
    arvore, melhor = [(0.0, None)] * (len(b) + 1), {}
    for i, js in _por_linha(notas):
        novos = []
        for j in js:
            k, m = j, (0.0, None)
            while k > 0:
                m = max(m, arvore[k], key=lambda x: x[0])
                k &= k - 1
            novos.append((j, m[0] + notas[(i, j)], m[1]))
        for j, v, antes in novos:
            melhor[(i, j)] = antes
            k = j + 1
            while k <= len(b):
                if v > arvore[k][0]:
                    arvore[k] = (v, (i, j))
                k += k & -k
    k, m = len(b), (0.0, None)
    while k > 0:
        m = max(m, arvore[k], key=lambda x: x[0])
        k &= k - 1
    certos, x = [], m[1]
    while x:
        certos.append(x)
        x = melhor[x]
    saida, i, j = [], 0, 0
    for x, y in [*certos[::-1], (len(a), len(b))]:
        if x - i == y - j:  # a página toda reescrita, entre duas que se correspondem
            saida += zip(range(i, x), range(j, y))
        else:
            saida += [(k, None) for k in range(i, x)] + [(None, k) for k in range(j, y)]
        if x < len(a):
            saida.append((x, y))
        i, j = x + 1, y + 1
    return saida


def _por_linha(notas):
    linhas = defaultdict(list)
    for i, j in notas:
        linhas[i].append(j)
    return sorted(linhas.items())


def _mapa(fa, fb, iguais, pares, na, nb) -> list[tuple]:
    pontos = [(p.pag + min(.98, p.y), q.pag + min(.98, q.y)) for i, j, n in iguais for k in {0, *range(0, n, 12), n - 1}
              for p, q in ((fa[i + k], fb[j + k]),)]
    com = {int(x) for x, _ in pontos}
    pontos += [(i + d, j + d) for i, j in pares if i is not None and j is not None and i not in com for d in (0, .98)]
    pontos.sort()
    saida = [(0.0, 0.0)]
    for x, y in pontos:
        if x > saida[-1][0] and y > saida[-1][1]:
            saida.append((x, y))
    fim = (float(na), float(nb))
    while len(saida) > 1 and (saida[-1][0] >= fim[0] or saida[-1][1] >= fim[1]):
        saida.pop()
    return [*saida, fim]


def corresponder(mapa, t: float, volta=False) -> float:
    """O ponto do outro PDF que mostra o mesmo trecho. `volta`: de b para a."""
    if len(mapa) < 2:
        return t
    d, o = (1, 0) if volta else (0, 1)
    k = min(len(mapa) - 1, max(1, bisect_right(mapa, t, key=lambda p: p[d])))
    p, q = mapa[k - 1], mapa[k]
    return p[o] + (min(max(t, p[d]), q[d]) - p[d]) * (q[o] - p[o]) / max(1e-9, q[d] - p[d])


# ================================================================ aparência
def _pontos(img: QImage):
    img = img.convertToFormat(QImage.Format_RGB888)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 3]
    return a.reshape(img.height(), img.width(), 3).copy()  # a imagem some da memória ao sair daqui


def escala_para(*tams) -> float:
    return min(ESCALA, (MAX_PONTOS / max(1, *(w * h for w, h in tams))) ** .5)


def _na_mesma_folha(a, b):
    """As duas com o mesmo tamanho, a partir do canto de cima: o que falta em uma é papel branco."""
    h, w = max(a.shape[0], b.shape[0]), max(a.shape[1], b.shape[1])

    def por(x):
        if x.shape[:2] == (h, w):
            return x
        n = np.full((h, w, 3), 255, np.uint8)
        n[:x.shape[0], :x.shape[1]] = x
        return n
    return por(a), por(b)


def _falta(a, b, ys, xs):
    """Quais destes pontos de `a` fogem das cores que `b` tem em volta do mesmo lugar, a até um pixel de distância."""
    h, w = b.shape[:2]
    alvo = a[ys, xs].astype(np.int16)
    menor = maior = b[ys, xs].astype(np.int16)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            v = b[np.clip(ys + dy, 0, h - 1), np.clip(xs + dx, 0, w - 1)].astype(np.int16)
            menor, maior = np.minimum(menor, v), np.maximum(maior, v)
    return np.maximum(menor - alvo, alvo - maior).max(1) > LIMIAR


def areas_diferentes(ia: QImage, ib: QImage, escala=ESCALA) -> list[QRectF]:
    """Retângulos, em pontos da página como vista, do que tem outra aparência. O que só andou menos de meio ponto não conta."""
    a, b = _na_mesma_folha(_pontos(ia), _pontos(ib))
    dif = np.zeros(a.shape[:2], bool)
    for y in range(0, a.shape[0], 256):  # em faixas, para não triplicar a memória da página
        fa, fb = a[y:y + 256], b[y:y + 256]
        dif[y:y + 256] = (np.maximum(fa, fb) - np.minimum(fa, fb)).max(2) > LIMIAR
    ys, xs = np.nonzero(dif)
    if not len(ys):
        return []
    fica = _falta(a, b, ys, xs) | _falta(b, a, ys, xs)
    ys, xs = ys[fica], xs[fica]
    if not len(ys):
        return []
    gh, gw = a.shape[0] // BLOCO + 1, a.shape[1] // BLOCO + 1
    grade = np.zeros((gh, gw), np.int32)
    np.add.at(grade, (ys // BLOCO, xs // BLOCO), 1)
    soltos = grade >= 3
    if not soltos.any():
        return []
    rotulo, grupos = np.zeros((gh, gw), np.int32), 0
    for y, x in zip(*np.nonzero(soltos)):
        if rotulo[y, x]:
            continue
        grupos += 1
        rotulo[y, x], fila = grupos, [(y, x)]
        while fila:
            cy, cx = fila.pop()
            y0, x0 = max(0, cy - 1), max(0, cx - 2)
            vy, vx = np.nonzero(soltos[y0:cy + 2, x0:cx + 3] & (rotulo[y0:cy + 2, x0:cx + 3] == 0))
            for dy, dx in zip(vy.tolist(), vx.tolist()):
                rotulo[y0 + dy, x0 + dx] = grupos
                fila.append((y0 + dy, x0 + dx))
    if grupos > 40 * MAX_AREAS:  # sujeira na folha toda
        return [QRectF(xs.min() / escala, ys.min() / escala, (xs.max() + 1 - xs.min()) / escala, (ys.max() + 1 - ys.min()) / escala)]
    qual = rotulo[ys // BLOCO, xs // BLOCO]
    caixas = []
    for g in range(1, grupos + 1):
        m = qual == g
        x0, x1, y0, y1 = xs[m].min(), xs[m].max() + 1, ys[m].min(), ys[m].max() + 1
        caixas.append(QRectF(x0 / escala, y0 / escala, (x1 - x0) / escala, (y1 - y0) / escala))
    caixas = _fundir(caixas)
    if len(caixas) > MAX_AREAS:
        todas = caixas[0]
        for c in caixas[1:]:
            todas = todas.united(c)
        caixas = [todas]
    return sorted(caixas, key=lambda r: (round(r.top() / 6), r.left()))


def _fundir(caixas) -> list:
    """Junta as que se cobrem ou quase se tocam."""
    k = 0
    while k < len(caixas):
        r = caixas[k].adjusted(-3, -3, 3, 3)
        junta = next((n for n in range(len(caixas)) if n != k and r.intersects(caixas[n])), None)
        if junta is None:
            k += 1
        else:
            caixas[k] = caixas[k].united(caixas[junta])
            caixas.pop(junta)
            k = 0
    return caixas


def resumo_da_pagina(img: QImage):
    """Uma miniatura em cinza, para achar a página parecida."""
    a = _pontos(img.scaled(24, 32)).astype(np.int16).mean(2)
    return a - a.mean()


def parecidas(ra: dict, rb: dict) -> dict:
    """{(página em a, página em b): nota} das páginas sem texto que podem ser a mesma."""
    notas = {}
    if not rb:
        return notas
    js = list(rb)
    todas = np.stack([rb[j] for j in js])
    for i, x in ra.items():
        d = np.abs(todas - x).mean((1, 2))
        for k in np.argsort(d, kind="stable")[:8]:
            if d[k] < 12:
                notas[(i, js[k])] = 1 - float(d[k]) / 24 - min(.2, abs(i - js[k]) * .01)  # entre iguais, a mais próxima
    return notas


def na_pagina(pag, r: QRectF) -> QRectF:
    """Da página como vista para as coordenadas dela sem rotação."""
    return pintura.exibicao(pag.w, pag.h, pag.rot).inverted()[0].mapRect(r)
