"""Abas, cópias de trabalho e configurações, guardadas em disco a cada mudança."""
from __future__ import annotations

import copy
import json
import os
import shutil
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import campos, idioma
from .idioma import tr
from .local import DADOS, WINDOWS
from .modelo import Estado, Historico, Pag, gravar_json, novo_id
from .pdfio import Acervo, SenhaNecessaria
from .pintura import Imagens

PADRAO = {
    "escuro": False, "pagina_escura": False, "painel": False, "modo_pagina": "continuo", "lista_diferencas": True,
    "cores_grifo": ["#ffe45c", "#a5ec8f", "#8fdcf5", "#ffb3d1", "#ffc27a"],
    "cores_caneta": ["#1d2430", "#d62f2f", "#1f5fd6", "#12834a", "#8a3fc7"],
    "ferramentas": {}, "recentes": [], "geometria": "",
    "idioma": idioma.AUTO, "avisar_versao": True, "versao_consultada": "", "versao_vista": "", "versao_dispensada": "",
}


REGISTRO, ANTERIOR = "estado.json", "estado.ant.json"
RECUPERADO = tr("PDF recuperado.pdf")


def _registros(pasta: Path):
    """(arquivo, conteúdo) dos registros da aba que dá para usar: o atual e o da gravação anterior."""
    for nome in (REGISTRO, ANTERIOR):
        try:
            d = json.loads((Path(pasta) / nome).read_text("utf-8"))
            Estado.de_json(d["estado"])
            if not isinstance(d["nome"], str) or not isinstance(d["fontes"], list) or not isinstance(d["visao"], dict):
                continue
            d["caminho"], d["marca"], d["assinado"], d["sujo"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            continue
        yield nome, d


def _do_mesmo_tipo(lido, padrao):
    """O valor lido, se for do tipo esperado; senão, o padrão."""
    if type(lido) is not type(padrao):
        return padrao
    if isinstance(padrao, list) and not all(isinstance(x, str) for x in lido):
        return padrao
    if isinstance(padrao, dict) and not all(isinstance(x, dict) for x in lido.values()):
        return padrao
    return lido


def _marca_arquivo(caminho):
    try:
        s = os.stat(caminho)
        return [s.st_mtime_ns, s.st_size]
    except OSError:
        return None


class Aba(QObject):
    """Um PDF aberto. O original só é tocado em `salvar`."""
    mudou = Signal(object)  # None: páginas mudaram; senão, conjunto de uids alterados
    situacao = Signal()

    def __init__(self, pasta: Path):
        super().__init__()
        self.pasta = Path(pasta)
        self.caminho: Path | None = None
        self.nome = ""
        self.marca = None
        self.visao: dict = {}
        self.acervo = Acervo(self.pasta)
        self.imagens = Imagens(self.pasta)
        self.hist = Historico(Estado())
        self.assinado = False
        self.ocr_novo = False  # há texto reconhecido que ainda não está no arquivo
        self.sem_oferta = False  # a pessoa dispensou o aviso de página escaneada
        self.nomes: dict = {}  # nome original de cada PDF juntado, para pedir a senha certa
        self.recuperada = ""  # "anterior" ou "pdf", se o registro da aba estava danificado
        self._intacto = None  # estado idêntico ao arquivo aberto
        self.pedir_copia = lambda: True  # a janela troca por uma pergunta
        self._relogio = QTimer(self, singleShot=True, interval=600)
        self._relogio.timeout.connect(self.persistir)

    # ---------------------------------------------------------- criação
    @classmethod
    def nova(cls, raiz: Path, caminho: Path | None, senha=None) -> "Aba":
        pasta = raiz / novo_id()
        pasta.mkdir(parents=True)
        a = cls(pasta)
        try:
            if caminho is None:
                import pymupdf
                d = pymupdf.open()
                d.new_page(width=595.276, height=841.89)
                d.save(str(pasta / "base.pdf"))
                d.close()
                a.nome = tr("Sem título.pdf")
            else:
                caminho = Path(caminho)
                a.marca = _marca_arquivo(caminho)
                shutil.copyfile(caminho, pasta / "base.pdf")
                a.caminho, a.nome = caminho, caminho.name
            pags = a.acervo.abrir("base", senha)
            a.assinado = a.acervo.assinado()
            objs = {} if a.assinado else a.acervo.extrair_proprios(pags, pasta)
            a.hist = Historico(campos.calcular(Estado(tuple(pags), objs, fixos=a.acervo.fixos, favoritos=a.acervo.favoritos(pags), falas=a.acervo.falas(pags))))
            a._intacto = a.hist.atual
            a.persistir()
            return a
        except BaseException:
            a.acervo.fechar()
            shutil.rmtree(pasta, ignore_errors=True)
            raise

    @classmethod
    def montada(cls, pasta: Path, nome: str) -> "Aba":
        """Um PDF que o app acabou de criar, em base.pdf, dentro de `pasta`. Ainda não está salvo em outro lugar."""
        a = cls(pasta)
        try:
            a.nome = nome
            a.hist = Historico(Estado(tuple(a.acervo.abrir("base")), {}), salvo=False)
            a._intacto = a.hist.atual
            a.persistir()
            return a
        except BaseException:
            a.acervo.fechar()
            shutil.rmtree(pasta, ignore_errors=True)
            raise

    @classmethod
    def restaurar(cls, pasta: Path, senhas=None) -> "Aba":
        """`senhas`: {PDF da aba: senha}, ou só a do principal. Cada PDF protegido pede a sua."""
        senhas = senhas if isinstance(senhas, dict) else {"base": senhas} if senhas else {}
        nome, d = next(_registros(pasta), ("", None))
        if d is None:
            return cls._recuperar(pasta, senhas)
        a = cls(pasta)
        try:
            a.recuperada = "" if nome == REGISTRO else "anterior"
            estado = Estado.de_json(d["estado"])
            a.nomes = d.get("nomes") or {}
            a.caminho = Path(d["caminho"]) if d["caminho"] else None
            a.nome, a.marca, a.visao, a.assinado = d["nome"], d["marca"], d["visao"], d["assinado"]
            a.ocr_novo, a.sem_oferta = d.get("ocr_novo", False), d.get("sem_oferta", False)
            usados = {p.src for p in estado.pags}
            for src in dict.fromkeys(["base", *d["fontes"]]):
                if src == "base" or src in usados:  # um PDF juntado e desfeito não precisa voltar
                    a._abrir_fonte(src, senhas)
            if "favoritos" not in d["estado"]:  # aba guardada antes da 1.4: os do PDF não podem sumir ao salvar
                estado = replace(estado, favoritos=a.acervo.favoritos(estado.pags))
            if "falas" not in d["estado"]:
                estado = replace(estado, falas=a.acervo.falas(estado.pags))
            a.hist = Historico(estado, salvo=not d.get("editado", d["sujo"]))
            a.acervo.sincronizar(a.hist.atual)
            return a
        except BaseException:
            a.acervo.fechar()
            raise

    def _abrir_fonte(self, src: str, senhas: dict) -> list[Pag]:
        for s in dict.fromkeys([None, senhas.get(src), *senhas.values()]):
            try:
                return self.acervo.abrir(src, s)
            except SenhaNecessaria:
                continue
        raise SenhaNecessaria(src, self.nome if src == "base" else self.nomes.get(src) or tr("PDF juntado a {0}", self.nome))

    @classmethod
    def _recuperar(cls, pasta: Path, senhas: dict) -> "Aba":
        """Sem registro que sirva, volta ao menos o PDF; ao salvar, pede um novo nome."""
        a = cls(pasta)
        try:
            a.nome, a.recuperada = RECUPERADO, "pdf"
            pags = a._abrir_fonte("base", senhas)
            a.assinado = a.acervo.assinado()
            a.hist = Historico(Estado(tuple(pags), {}, favoritos=a.acervo.favoritos(pags), falas=a.acervo.falas(pags)), salvo=False)
            return a
        except BaseException:
            a.acervo.fechar()
            raise

    # ---------------------------------------------------------- edição
    @property
    def estado(self) -> Estado:
        return self.hist.atual

    @property
    def sujo(self) -> bool:
        return self.hist.sujo or self.ocr_novo

    def leu_pagina(self, pag: Pag):
        if not self.ocr_novo:
            self.ocr_novo = True
            self.situacao.emit()
        self._relogio.start()

    def aplicar(self, novo: Estado, uids=None):
        if novo is self.estado:
            return
        if self.assinado and not self.pedir_copia():
            self.mudou.emit(set())
            return
        self.hist.aplicar(novo)
        self._avisar(uids)

    def _avisar(self, uids):
        self.acervo.sincronizar(self.estado)
        self.mudou.emit(uids)
        self.situacao.emit()
        self._relogio.start()

    def _passo(self, fn):
        antes = self.estado
        if fn():
            self._avisar(None if antes.pags != self.estado.pags or antes.medidas != self.estado.medidas else
                         {k for k in {*antes.objs, *self.estado.objs}
                          if antes.objs.get(k) != self.estado.objs.get(k)})

    def desfazer(self):
        self._passo(self.hist.desfazer)

    def refazer(self):
        self._passo(self.hist.refazer)

    def mudar_objs(self, uid: str, novos: dict):
        self.aplicar(self.estado.trocar(uid, novos), {uid})

    def somar_objs(self, uid: str, objs):
        self.aplicar(self.estado.com_objs(uid, self.estado.da_pagina(uid) + tuple(objs)), {uid})

    def inserir_pdf(self, caminho, senha=None) -> list[Pag]:
        src = novo_id()
        shutil.copyfile(caminho, self.pasta / f"{src}.pdf")
        try:
            pags = self.acervo.abrir(src, senha)
            self.nomes[src] = Path(caminho).name
            return pags
        except BaseException:
            (self.pasta / f"{src}.pdf").unlink(missing_ok=True)
            raise

    def guardar_imagem(self, dados: bytes, ext: str) -> str:
        nome = f"{novo_id()}.{ext}"
        (self.pasta / nome).write_bytes(dados)
        return nome

    # ---------------------------------------------------------- disco
    def persistir(self):
        self._relogio.stop()
        atual = self.pasta / REGISTRO
        if atual.exists():
            try:
                shutil.copyfile(atual, self.pasta / ANTERIOR)
            except OSError:
                pass  # a cópia é uma garantia a mais; sem ela, o registro novo continua sendo gravado
        gravar_json(atual, {
            "caminho": str(self.caminho) if self.caminho else None, "nome": self.nome,
            "marca": self.marca, "visao": self.visao, "assinado": self.assinado,
            "sujo": self.sujo, "editado": self.hist.sujo, "ocr_novo": self.ocr_novo, "sem_oferta": self.sem_oferta,
            "fontes": list(self.acervo.docs), "nomes": self.nomes, "estado": self.estado.para_json()})

    def original_mudou(self) -> bool:
        return bool(self.caminho and self.caminho.exists() and _marca_arquivo(self.caminho) != self.marca)

    def salvar(self, destino: Path):
        destino = Path(destino)
        self.acervo.incorporar()
        if self.estado is self._intacto and not self.estado.objs and not self.estado.fixos:  # os objetos do app saem da cópia ao abrir
            tmp = destino.with_name(f".~{novo_id()}.pdf")  # sem edição: cópia idêntica
            try:
                shutil.copyfile(self.pasta / "base.pdf", tmp)
                os.replace(tmp, destino)
            finally:
                tmp.unlink(missing_ok=True)
        else:
            self.acervo.gravar(self.estado, destino, self.imagens)
        self.caminho, self.nome, self.marca = destino, destino.name, _marca_arquivo(destino)
        self.hist.marcar_salvo()
        self.ocr_novo = bool(self.acervo.lidas)  # páginas lidas enquanto salvava
        self.persistir()
        self.situacao.emit()

    lugar: Path | None = None  # a pasta sugerida ao salvar um PDF que ainda não tem a sua

    def desvincular(self):
        """Passa a trabalhar em uma cópia: salvar vai pedir um novo nome."""
        p = Path(self.nome)
        self.caminho, self.marca, self.nome = None, None, f"{p.stem} ({tr('cópia')}){p.suffix}"
        self.assinado = False
        self.situacao.emit()
        self._relogio.start()

    def fechar(self, apagar: bool):
        self._relogio.stop()
        if not apagar:
            self.persistir()
        self.acervo.fechar()
        if apagar:
            (self.pasta / REGISTRO).unlink(missing_ok=True)  # sem ele, a pasta não volta na próxima abertura
            shutil.rmtree(self.pasta, ignore_errors=True)


class Sessao:
    def __init__(self, dados: Path = DADOS):
        self.dados = Path(dados)
        self.abas_dir = self.dados / "abas"
        self.abas_dir.mkdir(parents=True, exist_ok=True)
        if not WINDOWS:  # aqui ficam cópias dos PDFs abertos: só a pessoa entra
            try:
                os.chmod(self.dados, 0o700)
            except OSError:
                pass  # uma pasta escolhida por ela, em um disco sem permissões
        lido = self._ler("config.json", {})
        self.config = {**lido, **{k: _do_mesmo_tipo(lido.get(k), copy.deepcopy(v)) for k, v in PADRAO.items()}}
        self.config["idioma"] = idioma.escolhido(lido)

    def _ler(self, nome, padrao):
        try:
            d = json.loads((self.dados / nome).read_text("utf-8"))
            return d if isinstance(d, dict) else padrao
        except (OSError, ValueError):
            return padrao

    def salvar_config(self):
        gravar_json(self.dados / "config.json", self.config)

    def recente(self, caminho):
        c = str(caminho)
        self.config["recentes"] = [c] + [r for r in self.config["recentes"] if r != c][:14]
        self.salvar_config()

    def salvar_abas(self, ids: list[str], ativa: int, pares=()):
        gravar_json(self.dados / "sessao.json", {"abas": ids, "ativa": ativa, "pares": list(pares)})

    def pares_salvos(self) -> list[tuple[str, str, float, dict]]:
        """(primeira aba, segunda, parte do espaço que é da primeira, o resto). A mesma aba duas vezes: um PDF nos dois lados."""
        saida, d = [], self._ler("sessao.json", {}).get("pares")
        for x in d if isinstance(d, list) else ():
            if isinstance(x, list) and len(x) in (3, 4) and isinstance(x[0], str) and isinstance(x[1], str) and type(x[2]) in (int, float):
                saida.append((*x[:3], x[3] if len(x) == 4 and isinstance(x[3], dict) else {}))
        return saida

    def abas_salvas(self) -> tuple[list[dict], int]:
        """Abas a reabrir. Pastas com edições que ficaram fora da lista também voltam."""
        d = self._ler("sessao.json", {})
        abas = d.get("abas") if isinstance(d.get("abas"), list) else []
        ids = [i for i in dict.fromkeys(x for x in abas if isinstance(x, str) and x)
               if (self.abas_dir / i / REGISTRO).exists()]
        for p in sorted(self.abas_dir.iterdir()):
            if p.name not in ids and (p / REGISTRO).exists():
                ids.append(p.name)
            elif not (p / REGISTRO).exists():
                shutil.rmtree(p, ignore_errors=True)  # sobra de uma abertura que falhou
        saida = []
        for i in ids:  # registro danificado não some com a aba: ela volta com o que der para recuperar
            _, e = next(_registros(self.abas_dir / i), ("", {"nome": RECUPERADO, "sujo": True, "caminho": None}))
            saida.append({"pasta": self.abas_dir / i, "nome": e["nome"], "sujo": e["sujo"], "caminho": e["caminho"]})
        return saida, d["ativa"] if isinstance(d.get("ativa"), int) else 0


def nova_pagina_branca(w: float, h: float) -> Pag:
    return Pag(novo_id(), "branco", 0, w, h, 0)


def girar(p: Pag, graus: int) -> Pag:
    return replace(p, rot=(p.rot + graus) % 360)
