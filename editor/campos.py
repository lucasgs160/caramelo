"""Campos de formulário criados no app: regras, valores, cálculos e detecção.

Um campo é um objeto da página (t="campo"), como uma forma ou um texto. Campos com o mesmo
nome são "iguais": compartilham o conteúdo e as regras; só a posição e a aparência são de cada um.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

from PySide6.QtCore import QRectF

from .idioma import tr
from .modelo import Estado, Pag, cpf_formatado, cpf_valido, novo_id

TIPOS = {"texto": tr("Texto"), "longo": tr("Texto longo"), "data": tr("Data"), "caixa": tr("Caixa de seleção"),
         "opcao": tr("Opção única"), "lista": tr("Lista"), "multi": tr("Lista com várias respostas"),
         "botao": tr("Botão"), "assina": tr("Assinatura digital")}
DIGITAVEIS = {"texto", "longo", "data"}
MARCAVEIS = {"caixa", "opcao"}
FORMATOS = {"": tr("Livre"), "numero": tr("Número"), "moeda": tr("Moeda (R$)"), "data": tr("Data"), "cpf": "CPF",
            "cnpj": "CNPJ", "telefone": tr("Telefone"), "cep": "CEP"}
CONTAS = {"SUM": tr("Soma"), "PRD": tr("Multiplicação"), "AVG": tr("Média"), "MIN": tr("Menor valor"), "MAX": tr("Maior valor")}
IMPRESSAO = {"sempre": tr("Na tela e no papel"), "tela": tr("Só na tela"), "papel": tr("Só no papel")}
ACOES = {"limpar": tr("Limpar o formulário"), "imprimir": tr("Imprimir"), "link": tr("Abrir um link")}
FONTES = ["Arial", "Times New Roman", "Courier New"]
TAMANHO = {"texto": (180, 20), "longo": (240, 70), "data": (90, 20), "caixa": (13, 13), "opcao": (13, 13),
           "lista": (150, 20), "multi": (150, 62), "botao": (110, 24), "assina": (200, 60)}
# valem para todos os campos de mesmo nome
COMUNS = {"tipo", "ajuda", "obrig", "leitura", "max", "formato", "casas", "opcoes", "auto", "calc", "cond",
          "padrao", "valor"}
PADRAO = {"t": "campo", "rot": 0, "opac": 1, "valor": "", "padrao": "", "ajuda": "", "obrig": False,
          "leitura": False, "max": 0, "formato": "", "casas": 2, "opcoes": [], "liga": "", "auto": "",
          "calc": None, "cond": None, "imprimir": "sempre", "ordem": 0, "marca": "visto", "rotulo": "",
          "acao": "limpar", "link": "", "alinhar": "esq", "fonte": "Arial", "tam": 0, "negrito": False,
          "cor": "#000000", "fundo": "", "traco": "#7d8590", "esp": .8}


# ---------------------------------------------------------------- consulta

def todos(e: Estado) -> list[tuple[Pag, dict]]:
    return [(p, o) for p in e.pags for o in e.objs.get(p.uid, ()) if o["t"] == "campo"]


def valores(e: Estado) -> dict:
    """Nome -> valor. Guardado enquanto o estado for o mesmo: é consultado a cada desenho."""
    if _memo[0] is not e:
        v = {}
        for _, o in todos(e):
            v.setdefault(o["nome"], o["valor"])
        _memo[0], _memo[1] = e, v
    return _memo[1]


_memo = [None, {}]


def nomes(e: Estado) -> list[str]:
    return list(valores(e))


def na_ordem(e: Estado, pag: Pag) -> list[dict]:
    """Ordem da tecla Tab: a numerada e, sem número, a de leitura."""
    objs = [o for o in e.da_pagina(pag.uid) if o["t"] == "campo"]
    objs.sort(key=lambda o: (o["y"] + o["h"] / 2, o["x"]))
    linhas, saida = [], []
    for o in objs:  # campos na mesma altura contam como uma linha, da esquerda para a direita
        if linhas and abs(o["y"] + o["h"] / 2 - linhas[-1][0]) < 8:
            linhas[-1][1].append(o)
        else:
            linhas.append((o["y"] + o["h"] / 2, [o]))
    for _, os_ in linhas:
        saida += sorted(os_, key=lambda o: o["x"])
    return sorted(saida, key=lambda o: o["ordem"] or 9999)


def bloqueado(o) -> bool:
    return o["leitura"] or bool(o["calc"]) or o["tipo"] == "assina"


def vazio(v) -> bool:
    return v in ("", None, False, [])


def atende(cond, vals) -> bool:
    """A condição 'mostrar só quando' é satisfeita?"""
    if not cond or cond["campo"] not in vals:
        return True
    v, alvo = vals[cond["campo"]], cond.get("valor", "")
    if isinstance(v, bool):
        return v == (alvo != "nao")
    if not alvo:
        return not vazio(v)
    return alvo in v if isinstance(v, list) else str(v).strip().lower() == str(alvo).strip().lower()


def filtrar(e: Estado, objs, modo="tela") -> list:
    """Tira os campos que não aparecem na tela ou no papel."""
    if not any(o["t"] == "campo" for o in objs):
        return objs
    fora = "papel" if modo == "tela" else "tela"
    vals = valores(e)
    return [o for o in objs if o["t"] != "campo" or o["imprimir"] != fora and atende(o["cond"], vals)]


def faltando(e: Estado) -> list[str]:
    """Obrigatórios sem resposta, entre os que estão visíveis."""
    vals = valores(e)
    return list(dict.fromkeys(o["nome"] for _, o in todos(e)
                              if o["obrig"] and vazio(o["valor"]) and not bloqueado(o) and atende(o["cond"], vals)))


def valido(o) -> bool:
    """As regras de um campo lido de um PDF estão no formato que o app espera?"""
    def textos(v):
        return isinstance(v, list) and all(isinstance(x, str) for x in v)
    c, q = o["calc"], o["cond"]
    return (o["tipo"] in TIPOS and o["formato"] in FORMATOS and o["fonte"] in FONTES and o["imprimir"] in IMPRESSAO
            and o["acao"] in ACOES and textos(o["opcoes"]) and o["casas"] in range(10) and type(o["max"]) is int
            and all(isinstance(o[k], str) for k in ("nome", "ajuda", "liga", "auto", "rotulo", "link", "cor", "fundo", "traco"))
            and isinstance(o["padrao"], (str, bool, list)) and isinstance(o["ordem"], (int, float))
            and (c is None or c["op"] in CONTAS and textos(c["campos"]))
            and (q is None or isinstance(q["campo"], str) and isinstance(q.get("valor", ""), str)))


# ---------------------------------------------------------------- nomes

def limpar_nome(t: str) -> str:
    """O ponto separa níveis nos formulários PDF, por isso não entra no nome."""
    return re.sub(r"\s+", " ", t.replace(".", " ")).strip()[:60]


def nome_livre(base: str, usados) -> str:
    base = limpar_nome(base) or tr("Campo")
    usados = {u.lower() for u in usados}
    if base.lower() not in usados:
        return base
    raiz = re.sub(r" \d+$", "", base)
    n = 2
    while f"{raiz} {n}".lower() in usados:
        n += 1
    return f"{raiz} {n}"


def estado_pdf(texto: str) -> str:
    """Nome interno de uma opção marcada: só letras sem acento e números.
    Os sinais que mudam a resposta viram palavras: "A+" e "A-" não podem ter o mesmo nome."""
    texto = re.sub(r"(?<=\w)[-\u2212\u2013](?!\w)|(?<!\w)[-\u2212\u2013](?=\d)", " menos ", texto)
    for sinal, nome in (("+", " mais "), ("<", " menor "), (">", " maior ")):
        texto = texto.replace(sinal, nome)
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\W+", "_", t).strip("_") or "op" + "".join(f"{ord(c):x}" for c in texto)[:12] or "Sim"


def estados_pdf(opcoes) -> dict:
    """{resposta: nome interno} de uma pergunta, sem dois nomes iguais."""
    saida, usados = {}, {"off"}
    for t in dict.fromkeys(opcoes):
        base = nome = estado_pdf(t)
        n = 2
        while nome.lower() in usados:
            nome, n = f"{base}_{n}", n + 1
        usados.add(nome.lower())
        saida[t] = nome
    return saida


# ---------------------------------------------------------------- criação e edição

def novo(tipo: str, nome: str, cx: dict, **k) -> dict:
    o = {**PADRAO, "id": novo_id(), "tipo": tipo, "nome": nome}
    if tipo == "caixa":
        o.update(valor=False, padrao=False)
    elif tipo == "opcao":
        o.update(liga=tr("Opção 1"))
    elif tipo == "data":
        o.update(formato="data")
    elif tipo in ("lista", "multi"):
        o.update(opcoes=[tr("Opção 1"), tr("Opção 2"), tr("Opção 3")])
        if tipo == "multi":
            o.update(valor=[], padrao=[])
    elif tipo == "botao":
        o.update(rotulo=tr("Limpar"), imprimir="tela", fundo="#e7e9ec", alinhar="centro")
    return {**o, **cx, **k}


def criar(acervo, pag: Pag, tipo: str, cx: dict, usados) -> dict:
    """Campo novo, com o nome e o formato sugeridos pelo texto ao lado."""
    r = QRectF(cx["x"], cx["y"], cx["w"], cx["h"])
    lt = _Letreiro(acervo.letras(pag))
    if tipo in ("botao", "assina"):
        nome = ""
    elif tipo in MARCAVEIS:
        nome = lt.a_direita(r, pag.w)
    else:
        nome = lt.a_esquerda(r, 0) or lt.acima(r)
    base = tr("Pergunta") if tipo == "opcao" else nome or TIPOS[tipo]
    f = _formato_do_nome(nome) if tipo == "texto" else "data" if tipo == "data" else ""
    if tipo == "texto" and f == "data":
        tipo = "data"
    k = {"liga": nome} if tipo == "opcao" and nome else {}
    return novo(tipo, nome_livre(base, usados), cx, formato=f, **k)


def mudar(e: Estado, ids, k: dict) -> Estado:
    """Aplica as mudanças aos campos `ids`; as regras comuns vão também para os campos iguais."""
    ids = set(ids)
    alvo = {o["nome"] for _, o in todos(e) if o["id"] in ids}
    comuns = {c: v for c, v in k.items() if c in COMUNS}
    for uid, objs in list(e.objs.items()):
        n = {}
        for o in objs:
            if o["t"] == "campo" and (o["id"] in ids or comuns and o["nome"] in alvo):
                x = {**o, **(k if o["id"] in ids else comuns)}
                if "padrao" in k and "valor" not in k and o["valor"] == o["padrao"]:
                    x["valor"] = k["padrao"]
                if x["tipo"] == "lista" and x["valor"] and x["valor"] not in x["opcoes"]:
                    x["valor"] = ""
                if x["tipo"] == "lista" and x["padrao"] not in x["opcoes"]:
                    x["padrao"] = ""
                if x["tipo"] == "multi":
                    x["valor"] = [v for v in x["valor"] if v in x["opcoes"]]
                if x != o:
                    n[o["id"]] = x
        if n:
            e = e.trocar(uid, n)
    return calcular(e)


def renomear(e: Estado, ids, nome: str) -> tuple[Estado, str]:
    """Troca o nome. Se já existe outro campo com ele, passa a ser um campo igual.
    Devolve o estado e o motivo da recusa, se houver."""
    nome, ids = limpar_nome(nome), set(ids)
    if not nome:
        return e, tr("Dê um nome ao campo.")
    meus = [o for _, o in todos(e) if o["id"] in ids]
    if not meus or all(o["nome"] == nome for o in meus):
        return e, ""
    igual = next((o for _, o in todos(e) if o["nome"] == nome and o["id"] not in ids), None)
    if igual and any(o["tipo"] != igual["tipo"] for o in meus):
        return e, tr("Já existe um campo “{0}” de outro tipo ({1}).", nome, TIPOS[igual['tipo']].lower())
    velhos = {o["nome"] for o in meus}
    for uid, objs in list(e.objs.items()):
        n = {o["id"]: {**o, "nome": nome, **({c: igual[c] for c in COMUNS} if igual else {})}
             for o in objs if o["id"] in ids}
        if n:
            e = e.trocar(uid, n)
    sumiram = velhos - set(nomes(e))
    if sumiram:  # quem usava o nome antigo em uma conta ou condição acompanha a troca
        for uid, objs in list(e.objs.items()):
            n = {}
            for o in objs:
                if o["t"] != "campo":
                    continue
                x = dict(o)
                if o["calc"] and sumiram & set(o["calc"]["campos"]):
                    x["calc"] = {**o["calc"], "campos": list(dict.fromkeys(
                        nome if c in sumiram else c for c in o["calc"]["campos"]))}
                if o["cond"] and o["cond"]["campo"] in sumiram:
                    x["cond"] = {**o["cond"], "campo": nome}
                if x != o:
                    n[o["id"]] = x
            if n:
                e = e.trocar(uid, n)
    return calcular(e), ""


# ---------------------------------------------------------------- preenchimento

def hoje() -> str:
    return date.today().strftime("%d/%m/%Y")


def iniciado(e: Estado) -> bool:
    return any(o["valor"] != o["padrao"] and not o["calc"] for _, o in todos(e))


def preencher(e: Estado, nome: str, v) -> Estado:
    """Grava o valor em todos os campos iguais, põe a data automática e refaz as contas."""
    comeco = not iniciado(e)
    e = _gravar(e, {nome: v})
    if comeco and not vazio(v):
        e = _gravar(e, {o["nome"]: hoje() for _, o in todos(e)
                        if o["auto"] == "hoje" and o["nome"] != nome and vazio(o["valor"])})
    return calcular(e)


def _gravar(e: Estado, novos: dict) -> Estado:
    for uid, objs in list(e.objs.items()):
        n = {o["id"]: {**o, "valor": novos[o["nome"]]} for o in objs
             if o["t"] == "campo" and o["nome"] in novos and o["valor"] != novos[o["nome"]]}
        if n:
            e = e.trocar(uid, n)
    return e


def limpar(e: Estado) -> Estado:
    return calcular(_gravar(e, {o["nome"]: o["padrao"] for _, o in todos(e)}))


def livre(o) -> bool:
    """O conteúdo está como a pessoa escreveu ("1.234,5"), e não no padrão interno ("1234.50")."""
    return o["formato"] not in ("numero", "moeda") and not o["calc"]


def calcular(e: Estado) -> Estado:
    contas = {o["nome"]: o for _, o in todos(e) if o["calc"]}
    livres = {o["nome"] for _, o in todos(e) if livre(o)} if contas else set()
    for _ in range(len(contas)):  # uma conta pode usar o resultado de outra
        vals, novos = valores(e), {}
        for nome, o in contas.items():
            fontes = [c for c in o["calc"]["campos"] if c in vals and c != nome]
            nums = [(ler_numero(str(vals[c])) if c in livres else numero(vals[c])) for c in fontes]
            if not nums or all(vazio(vals[c]) for c in fontes):
                r = ""
            else:
                nums = [x or 0 for x in nums]
                op = o["calc"]["op"]
                r = sum(nums) if op in ("SUM", "AVG") else min(nums) if op == "MIN" else max(nums)
                if op == "AVG":
                    r /= len(nums)
                elif op == "PRD":
                    r = 1
                    for x in nums:
                        r *= x
                r = f"{r:.{o['casas']}f}"
            novos[nome] = r
        n = _gravar(e, novos)
        if n is e:
            break
        e = n
    return e


# ---------------------------------------------------------------- formatos

def _digitos(t):
    return "".join(c for c in str(t) if c.isdigit())


def _de_cnpj(t):
    """Desde julho de 2026, o CNPJ pode ter letras nas 12 primeiras posições."""
    return re.sub(r"[^0-9A-Z]", "", str(t).upper())


def _encaixar(d, molde):
    s, i = "", 0
    for c in molde:
        if i >= len(d):
            break
        if c == "0":
            s, i = s + d[i], i + 1
        else:
            s += c
    return s


def mascara(formato: str, t: str) -> str:
    """Põe a pontuação enquanto a pessoa digita."""
    d = _digitos(t)
    if formato == "cpf":
        return cpf_formatado(d)
    if formato == "cnpj":
        return _encaixar(_de_cnpj(t)[:14], "00.000.000/0000-00")
    if formato == "cep":
        return _encaixar(d[:8], "00000-000")
    if formato == "telefone":
        return _encaixar(d[:11], "(00) 00000-0000" if len(d) > 10 else "(00) 0000-0000")
    if formato == "data" and not re.search(r"\d[/.\- ]", t):
        return _encaixar(d[:8], "00/00/0000")
    return t


def numero(v) -> float | None:
    """Valor guardado ("1234.56") -> número."""
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return ler_numero(str(v))


def ler_numero(t: str) -> float | None:
    """O que a pessoa digitou, no padrão brasileiro ("1.234,56")."""
    t = re.sub(r"[R$\s\u00a0]", "", t)
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?[1-9]\d{0,2}(\.\d{3})+", t):  # ponto de milhar; em "0.500" ele é decimal
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def _cnpj_valido(t):
    d = _de_cnpj(t)
    if not re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", d) or d == d[0] * 14:
        return False
    for n in (12, 13):
        pesos = [(n - 1 - i) % 8 + 2 for i in range(n)]
        r = sum((ord(a) - 48) * b for a, b in zip(d, pesos)) % 11
        if int(d[n]) != (0 if r < 2 else 11 - r):
            return False
    return True


def _ano(a: int, mes: int, d: int, nome: str) -> int:
    """Ano escrito com dois números. Até 20 anos à frente é deste século ("30" para uma validade), e o resto é
    do passado. Nascimento nunca é no futuro."""
    hoje, a = date.today(), a + 2000
    passou = (a, mes, d) > (hoje.year, hoje.month, hoje.day) if "nasc" in nome.lower() else a > hoje.year + 20
    return a - 100 if passou else a


def normalizar(o: dict, t: str) -> tuple[str, str]:
    """(valor a guardar, aviso). O aviso não impede: a resposta fica como foi escrita."""
    f, s = o["formato"], t.strip()
    if not s:
        return "", ""
    if f in ("numero", "moeda"):
        n = ler_numero(s)
        return (t, tr("Escreva um número.")) if n is None else (f"{n:.{o['casas']}f}", "")
    if f == "data":
        m = re.fullmatch(r"(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{4}|\d{2})", s)
        try:
            d, mes, a = map(int, m.groups())
            return date(_ano(a, mes, d, o.get("nome", "")) if a < 100 else a, mes, d).strftime("%d/%m/%Y"), ""
        except (AttributeError, ValueError):
            return t, tr("Data inválida. Use dia/mês/ano, como 05/03/2026.")
    if f in ("cpf", "cnpj"):
        v = mascara(f, s)
        if cpf_valido(v) if f == "cpf" else _cnpj_valido(v):
            return v, ""
        return v, tr("CPF inválido. Confira os números.") if f == "cpf" else tr("CNPJ inválido. Confira as letras e os números.")
    if f in ("cep", "telefone"):
        n = len(_digitos(s))
        certo = n == 8 if f == "cep" else n in (10, 11)
        return (mascara(f, s), "") if certo else (t, tr("{0} incompleto.", FORMATOS[f]) if n < 10 else tr("{0} com números demais.", FORMATOS[f]))
    return t, ""


def erro(o: dict) -> str:
    return "" if vazio(o["valor"]) or not isinstance(o["valor"], str) else normalizar(o, mostrar(o))[1]


def _br(n: float, casas: int) -> str:
    return f"{n:,.{casas}f}".translate(str.maketrans(",.", ".,"))


def mostrar(o: dict) -> str:
    """Texto como aparece no campo."""
    v = o["valor"]
    if o["formato"] in ("numero", "moeda") and not vazio(v):
        n = numero(v)
        if n is not None:
            return ("R$ " if o["formato"] == "moeda" else "") + _br(n, o["casas"])
    return "" if vazio(v) or isinstance(v, (bool, list)) else str(v)


def para_digitar(o: dict) -> str:
    return mostrar(o).replace("R$ ", "")


# ---------------------------------------------------------------- detecção

_FORMATO_DE = [("cpf", r"\bcpf\b"), ("cnpj", r"\bcnpj\b"), ("cep", r"\bcep\b"),
               ("telefone", r"\b(telefone|celular|fone|tel|whatsapp)\b"),
               ("data", r"\b(data|nascimento)\b"), ("moeda", r"(r\$|\bvalor\b|\bpreço\b)")]


def _formato_do_nome(nome: str) -> str:
    return next((f for f, r in _FORMATO_DE if re.search(r, nome.lower())), "")


class _Letreiro:
    """Texto da página, para achar rótulos e áreas livres."""

    def __init__(self, letras):
        self.letras = [t for t in letras if abs(t.dy) < .1 and t.dx > 0]
        self.linhas = {}
        for t in self.letras:
            self.linhas.setdefault(t.linha, []).append(t)

    def dentro(self, r: QRectF, tolera="_ "):
        return [t for t in self.letras if t.c not in tolera and not t.c.isspace()
                and r.left() < (t.x0 + t.x1) / 2 < r.right() and r.top() < t.oy - t.tam * .3 < r.bottom()]

    @staticmethod
    def _limpo(t):
        t = re.sub(r"[_\[\]()☐□❑❏○◯]+", " ", t)
        return re.sub(r"\s+", " ", t).strip(" :;.-–*•\t")[:40].strip()

    @staticmethod
    def _frase(ls):
        return _Letreiro._limpo("".join(
            ("" if not k or ls[k - 1].linha == t.linha and t.x0 - ls[k - 1].x1 < t.tam * .2 else " ") + t.c
            for k, t in enumerate(ls)))

    def _faixa(self, y0, y1, x0, x1):
        """Texto entre x0 e x1 na altura dada, parando em vãos grandes."""
        ls = sorted((t for t in self.letras if y0 < t.oy - t.tam * .3 < y1 and x0 <= t.x0 and t.x1 <= x1),
                    key=lambda t: t.x0)
        return ls

    def a_esquerda(self, r, limite):
        ls = self._faixa(r.top() - 1, r.bottom() + 4, limite, r.left() + 3)
        saida, x = [], r.left()
        for t in reversed(ls):
            if x - t.x1 > max(24, t.tam * 2) or t.c in "_)]":
                break
            saida.append(t)
            x = t.x0
        return self._limpo("".join(t.c for t in reversed(saida)))

    def a_direita(self, r, limite):
        saida, x = [], r.right()
        for t in self._faixa(r.top() - 2, r.bottom() + 3, r.right() - 1, limite):
            if t.x0 - x > max(14, t.tam * 1.6) or t.c in "_([☐□❑❏○◯":
                break
            saida.append(t.c)
            x = t.x1
        return self._limpo("".join(saida))

    def _bloco(self, y0, y1, r):
        por = {}
        for t in self.letras:
            if y0 < t.oy < y1 and r.left() - 4 <= t.x0 <= r.right():
                por.setdefault(t.linha, []).append(t)
        return por

    def acima(self, r):
        por = self._bloco(r.top() - 16, r.top() + 1, r)
        return self._limpo("".join(t.c for t in max(por.values(), key=lambda l: l[0].oy))) if por else ""

    def abaixo(self, r):
        por = self._bloco(r.bottom() + 2, r.bottom() + 18, r)
        return self._limpo("".join(t.c for t in min(por.values(), key=lambda l: l[0].oy))) if por else ""


def _celulas(hs, vs):
    """Quadros formados por linhas soltas, como em tabelas."""
    tol, saida = 2.5, []
    for y, a, b in hs:
        toca = sorted({round(x, 1) for x, c, d in vs if a - tol <= x <= b + tol and c - tol <= y < d - tol})
        xs = [x for k, x in enumerate(toca) if not k or x - toca[k - 1] > 3]
        for x0, x1 in zip(xs, xs[1:]):
            y1 = min((yy for yy, c, d in hs if yy > y + 5 and c - tol <= x0 and d + tol >= x1), default=None)
            if y1 and all(any(abs(x - v) < tol and c - tol <= y and d + tol >= y1 for v, c, d in vs) for x in (x0, x1)):
                saida.append(QRectF(x0, y, x1 - x0, y1 - y))
    return saida


def detectar(acervo, pag: Pag, ocupados: list[QRectF], usados) -> list[dict]:
    """Sugere campos a partir de linhas, quadros, sublinhas digitadas e parênteses vazios."""
    if pag.src == "branco":
        return []
    lt = _Letreiro(acervo.letras(pag))
    hs, vs, caixas = [], [], []
    for a, b in acervo.tracos(pag):
        x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
        if y1 - y0 < 2 and x1 - x0 > 5:
            hs.append(((y0 + y1) / 2, x0, x1))
        elif x1 - x0 < 2 and y1 - y0 > 5:
            vs.append(((x0 + x1) / 2, y0, y1))
        elif x1 - x0 > 5 and y1 - y0 > 5:
            caixas.append(QRectF(x0, y0, x1 - x0, y1 - y0))
    if len(hs) + len(vs) > 1500:  # desenho técnico ou gráfico, não formulário
        hs, vs, caixas = [], [], []
    quadros = caixas + _celulas(hs, vs)
    achados: list[tuple[str, QRectF, str]] = []

    # 1. marcas escritas no texto: ____  __/__/____  ( )  [ ]
    for ls in lt.linhas.values():
        s = "".join(t.c for t in ls)

        def area(m, alto=1.0):
            a, b = ls[m.start()], ls[m.end() - 1]
            return QRectF(a.x0, a.oy - a.tam * alto, b.x1 - a.x0, a.tam * (alto + .22))
        usado = []
        for m in re.finditer(r"_+\s*/\s*_+\s*/\s*_+", s):
            achados.append(("data", area(m, 1.05), ""))
            usado.append(m.span())
        for m in re.finditer(r"_(?:\s?_){3,}", s):
            if not any(a <= m.start() < b for a, b in usado):
                achados.append(("texto", area(m, 1.05), ""))
        marcas = list(re.finditer(r"\([ \u00a0]{1,8}\)|\[[ \u00a0]{0,8}\]|[☐□❑❏○◯]", s))
        opcao = sum(1 for m in marcas if m.group()[0] in "(○◯") > 1
        for m in marcas:
            r = area(m, .82)
            lado = min(r.height(), max(9.0, ls[m.start()].tam * .95))
            r = QRectF(r.center().x() - lado / 2, r.center().y() - lado / 2, lado, lado)
            achados.append(("opcao" if opcao and m.group()[0] in "(○◯" else "caixa", r, ""))

    # 2. quadros vazios, ou com espaço livre ao lado ou abaixo do rótulo
    def contem(q, r):
        return q is not r and q.adjusted(-1, -1, 1, 1).contains(r) and q.width() * q.height() > r.width() * r.height() * 1.15
    grandes = [q for q in quadros if not any(contem(q, r) for r in quadros)]
    escrito = [_Letreiro._frase(lt.dentro(q)) for q in grandes]

    def vizinha(k, lado):
        """Célula encostada, na mesma linha ou coluna da tabela."""
        q = grandes[k]
        for n, x in enumerate(grandes):
            if n == k:
                continue
            if lado in ("esq", "dir") and abs(x.top() - q.top()) < 3 and abs(x.bottom() - q.bottom()) < 3 and \
                    abs(x.right() - q.left() if lado == "esq" else x.left() - q.right()) < 3:
                return n
            if lado in ("cima", "baixo") and abs(x.left() - q.left()) < 3 and abs(x.right() - q.right()) < 3 and \
                    abs(x.bottom() - q.top() if lado == "cima" else x.top() - q.bottom()) < 3:
                return n
        return None

    def rotulo(k, lado):
        """Anda pelas células vazias até achar a que tem texto."""
        vazias, n = 0, vizinha(k, lado)
        while n is not None and not escrito[n] and vazias < 60:
            vazias, n = vazias + 1, vizinha(n, lado)
        return (escrito[n] if n is not None else ""), vazias
    tabela = len(grandes) <= 400
    for k, q in enumerate(grandes):
        w, h = q.width(), q.height()
        if 6 <= w <= 20 and 6 <= h <= 20 and max(w, h) / min(w, h) < 1.35:
            if not lt.dentro(q):
                achados.append(("caixa", q, ""))
            continue
        if w < 28 or h < 9.5 or w > pag.w * .97 and h > pag.h * .5:
            continue
        ls, nome, r = lt.dentro(q), "", q.adjusted(1.5, 1.5, -1.5, -1.5)
        if not ls and tabela:
            linha, antes = rotulo(k, "esq")
            coluna, _ = rotulo(k, "cima")
            d = vizinha(k, "dir")
            sozinha = not antes and (d is None or escrito[d])  # única lacuna depois do rótulo
            nome = linha if linha and (sozinha or not coluna) else " - ".join(x for x in (linha, coluna) if x)[:60]
        if ls:
            if tabela and any(n is not None and not escrito[n] for n in (vizinha(k, "dir"), vizinha(k, "baixo"))):
                continue  # rótulo ou cabeçalho: a resposta vai na célula vazia ao lado
            nome = escrito[k]
            baixo, fim = max(t.oy + t.tam * .25 for t in ls), max(t.x1 for t in ls)
            if q.bottom() - baixo >= 11:
                r.setTop(baixo + 1)
            elif q.right() - fim >= 45 and len({t.linha for t in ls}) == 1:
                r.setLeft(fim + 4)
            else:
                continue
        achados.append(("longo" if r.height() > 36 else "texto", r, nome))

    # 3. linhas para escrever em cima, fora de quadros
    for y, a, b in hs:
        if b - a < 40 or b - a > pag.w * .9:
            continue
        if any(min(b, q.right()) - max(a, q.left()) > q.width() * .5 and (abs(q.top() - y) < 3 or abs(q.bottom() - y) < 3)
               for q in quadros):
            continue
        r = QRectF(a, y - 15, b - a, 14.2)
        ls = lt.dentro(r)
        if ls:
            fim = max(t.x1 for t in ls)
            if fim > a + (b - a) * .55:
                continue  # texto sublinhado, não espaço em branco
            r.setLeft(fim + 3)
        achados.append(("texto", r, ""))

    # descarta repetidos e o que já é campo
    saida: list[tuple[str, QRectF, str]] = []
    for t, r, n in achados:
        area_r = r.width() * r.height()
        livre = True
        for x in [*ocupados, *(s[1] for s in saida)]:
            i = r.intersected(x)
            if i.width() * i.height() > .3 * min(area_r, x.width() * x.height()):
                livre = False
                break
        if livre:
            saida.append((t, r, n))
    saida.sort(key=lambda s: (round(s[1].center().y() / 6), s[1].left()))

    usados, novos, grupo = list(usados), [], None
    for k, (t, r, nome) in enumerate(saida):
        mesma = [s[1] for s in saida if s[1] is not r and abs(s[1].center().y() - r.center().y()) < 8]
        esq = max((m.right() for m in mesma if m.right() <= r.left() + 1), default=0)
        dir_ = min((m.left() for m in mesma if m.left() >= r.right() - 1), default=pag.w)
        cx = {"x": r.left(), "y": r.top(), "w": r.width(), "h": r.height()}
        if t in MARCAVEIS:
            rot = lt.a_direita(r, dir_) or lt.a_esquerda(r, esq)
            if t == "opcao":
                if not grupo or abs(grupo[1] - r.center().y()) > 8:
                    titulo = lt.a_esquerda(r, esq) or lt.acima(r.adjusted(-60, 0, 200, 0)) or tr("Pergunta")
                    grupo = [nome_livre(titulo, usados), r.center().y(), set()]
                    usados.append(grupo[0])
                rot = rot or tr("Opção")
                liga, n = rot, 2
                while liga in grupo[2]:
                    liga, n = f"{rot} {n}", n + 1
                grupo[2].add(liga)
                novos.append(novo("opcao", grupo[0], cx, liga=liga, traco="", ajuda=""))
                continue
            nome = nome_livre(rot or tr("Caixa"), usados)
            novos.append(novo("caixa", nome, cx, traco=""))
        else:
            rot = nome or lt.a_esquerda(r, esq) or lt.acima(r) or lt.abaixo(r)
            nome = nome_livre(rot or tr("Campo"), usados)
            f = "data" if t == "data" else _formato_do_nome(nome) if t == "texto" else ""
            tipo = "data" if f == "data" else t
            # fundo branco: a data preenchida não fica embaralhada com as barras impressas
            novos.append(novo(tipo, nome, cx, formato=f, traco="", fundo="#ffffff" if t == "data" else ""))
        usados.append(nome)
    return novos
