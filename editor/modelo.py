"""Estado editável de um PDF.

O PDF original nunca é alterado durante a edição. Tudo o que o usuário faz fica
em um `Estado` imutável; desfazer e refazer é só trocar de estado.

Coordenadas: pontos (1/72 pol.), origem no canto superior esquerdo da página
SEM rotação. A rotação é aplicada só na exibição e na gravação.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field, replace

from .idioma import tr

MARCACOES = {"grifo", "sublinhado", "riscado", "marca", "tinta", "nota"}
DE_TEXTO = {"grifo", "sublinhado", "riscado"}
MM = 72 / 25.4


def novo_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass(frozen=True)
class Pag:
    uid: str
    src: str  # "base", "branco" ou o id de um PDF inserido
    idx: int
    w: float
    h: float
    rot: int = 0

    @property
    def tam(self) -> tuple[float, float]:
        """Tamanho como a pessoa vê, já com a rotação."""
        return (self.h, self.w) if self.rot % 180 else (self.w, self.h)


@dataclass(frozen=True)
class Estado:
    pags: tuple = ()
    objs: dict = field(default_factory=dict)  # uid da página -> tupla de objetos
    forms: dict = field(default_factory=dict)  # "src|campo" -> valor
    ocultos: frozenset = frozenset()  # (src, idx, xref) de anotações apagadas
    fixos: dict = field(default_factory=dict)  # numeração ("num") e marca-d'água ("marca")
    favoritos: dict = field(default_factory=dict)  # uid da página -> nome; vazio é "Página N"
    falas: dict = field(default_factory=dict)  # uid da página -> anotações de quem apresenta
    medidas: dict = field(default_factory=dict)  # "src|índice" -> corte e tamanho novos; ver medidas.py
    dados: dict = field(default_factory=dict)  # título, autor, assunto e palavras-chave que mudaram; ver dados.py

    def da_pagina(self, uid: str) -> tuple:
        return self.objs.get(uid, ())

    def com_objs(self, uid: str, lista) -> "Estado":
        objs = dict(self.objs)
        lista = tuple(lista)
        if lista:
            objs[uid] = lista
        else:
            objs.pop(uid, None)
        return replace(self, objs=objs)

    def trocar(self, uid: str, novos: dict) -> "Estado":
        """Substitui objetos pelo id; valor None apaga."""
        lista = []
        for o in self.da_pagina(uid):
            if o["id"] in novos:
                if novos[o["id"]] is not None:
                    lista.append(novos[o["id"]])
            else:
                lista.append(o)
        return self.com_objs(uid, lista)

    def com_pags(self, pags) -> "Estado":
        pags = tuple(pags)
        vivos = {p.uid for p in pags}
        return replace(self, pags=pags, objs={k: v for k, v in self.objs.items() if k in vivos},
                       favoritos={k: v for k, v in self.favoritos.items() if k in vivos},
                       falas={k: v for k, v in self.falas.items() if k in vivos})

    def para_json(self) -> dict:
        return {
            "pags": [[p.uid, p.src, p.idx, p.w, p.h, p.rot] for p in self.pags],
            "objs": {k: list(v) for k, v in self.objs.items()},
            "forms": self.forms,
            "ocultos": sorted(map(list, self.ocultos)), "fixos": self.fixos, "favoritos": self.favoritos, "falas": self.falas,
            "medidas": self.medidas, "dados": self.dados,
        }

    @staticmethod
    def de_json(d: dict) -> "Estado":
        return Estado(
            tuple(Pag(*p) for p in d["pags"]),
            {k: tuple(v) for k, v in d["objs"].items()},
            dict(d["forms"]),
            frozenset(tuple(o) for o in d["ocultos"]),
            d.get("fixos", {}),
            {str(k): str(v) for k, v in d.get("favoritos", {}).items()},
            {str(k): str(v) for k, v in d.get("falas", {}).items()},
            d.get("medidas", {}),
            {str(k): str(v) for k, v in d.get("dados", {}).items()},
        )


class Historico:
    LIMITE = 300

    def __init__(self, estado: Estado, salvo: bool = True):
        self.atual = estado
        self._salvo = estado if salvo else None
        self._antes: list[Estado] = []
        self._depois: list[Estado] = []

    @property
    def sujo(self) -> bool:
        return self.atual is not self._salvo

    def aplicar(self, novo: Estado):
        if novo is self.atual:
            return
        self._antes.append(self.atual)
        del self._antes[: -self.LIMITE]
        self._depois.clear()
        self.atual = novo

    def desfazer(self) -> bool:
        if not self._antes:
            return False
        self._depois.append(self.atual)
        self.atual = self._antes.pop()
        return True

    def refazer(self) -> bool:
        if not self._depois:
            return False
        self._antes.append(self.atual)
        self.atual = self._depois.pop()
        return True

    def marcar_salvo(self):
        self._salvo = self.atual

    pode_desfazer = property(lambda s: bool(s._antes))
    pode_refazer = property(lambda s: bool(s._depois))


# ---------------------------------------------------------------- utilidades

def cpf_digitos(texto: str) -> str:
    return "".join(c for c in texto if c.isdigit())


def cpf_valido(texto: str) -> bool:
    d = cpf_digitos(texto)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if (soma * 10 % 11) % 10 != int(d[n]):
            return False
    return True


def cpf_formatado(texto: str) -> str:
    d = cpf_digitos(texto)[:11]
    s = d[:3]
    if len(d) > 3:
        s += "." + d[3:6]
    if len(d) > 6:
        s += "." + d[6:9]
    if len(d) > 9:
        s += "-" + d[9:]
    return s


def ler_intervalo(texto: str, total: int) -> list[int]:
    """'1-3, 5, 8-' -> índices a partir de 0, na ordem escrita. ValueError se inválido."""
    saida: list[int] = []
    for parte in texto.replace(";", ",").split(","):
        parte = parte.strip()
        if not parte:
            continue
        if "-" in parte:
            a, _, b = parte.partition("-")
            ini = int(a) if a.strip() else 1
            fim = int(b) if b.strip() else total
        else:
            ini = fim = int(parte)
        if not (1 <= ini <= total and 1 <= fim <= total):
            raise ValueError(tr("O intervalo vai de 1 a {0}", total))
        saida += range(ini - 1, fim) if ini <= fim else range(ini - 1, fim - 2, -1)
    if not saida:
        raise ValueError(tr("Informe ao menos uma página"))
    return saida


def ordem_livreto(paginas: list) -> list[tuple]:
    """Faces do livreto: cada face leva (esquerda, direita); None é página vazia."""
    p = list(paginas)
    p += [None] * (-len(p) % 4)
    faces, a, b = [], 0, len(p) - 1
    while a < b:
        faces.append((p[b], p[a]))
        faces.append((p[a + 1], p[b - 1]))
        a, b = a + 2, b - 2
    return faces


def gravar_json(caminho, dados):
    """Grava por arquivo temporário, para uma queda não deixar o arquivo pela metade."""
    import os
    tmp = f"{caminho}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, caminho)
