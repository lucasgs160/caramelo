"""Selecionar, alinhar, copiar e colar objetos na página."""
from __future__ import annotations

import copy
import json
from base64 import b64decode, b64encode
from dataclasses import replace

from PySide6.QtCore import QByteArray, QMimeData, QPointF, QRectF
from PySide6.QtGui import QGuiApplication, QImage

from . import assinatura, campos, pintura
from .idioma import tr
from .modelo import novo_id
from .vista_base import ESTILOS, MIME, ajustar_altura


class EdicaoObjetos:
    def selecionados(self) -> list[dict]:
        return [o for o in self.objetos(self.sel_uid) if o["id"] in self.sel]

    def selecionar(self, uid, ids):
        objs = self.editaveis(uid)
        grupos = {o["grupo"] for o in objs if o["id"] in ids and o.get("grupo")}
        self.sel_uid = uid
        self.sel = [o["id"] for o in objs if o["id"] in ids or o.get("grupo") in grupos and o.get("grupo")]
        self.sel_ext = None
        self._tsel = None
        self.selecaoMudou.emit()
        self.viewport().update()

    def selecionar_externa(self, it, xref):
        """Uma marcação feita em outro programa."""
        self.limpar_selecao()
        a = next((a for a in self.aba.acervo.anotacoes(it.pag) if a["xref"] == xref), None)
        if a:
            self.sel_ext = (it, a)
            self.selecaoMudou.emit()

    def limpar_selecao(self):
        self.sel, self.sel_ext, self._tsel = [], None, None
        self.selecaoMudou.emit()
        self.viewport().update()

    def editaveis(self, uid) -> list[dict]:
        """Na montagem do formulário, só os campos; fora dela, tudo menos os campos."""
        return [o for o in self.aba.estado.da_pagina(uid) if (o["t"] == "campo") == self.montando]

    def novo_objeto(self, t, **k) -> dict:
        est = {**ESTILOS[t], **self.config["ferramentas"].get(t, {})}
        return {"id": novo_id(), "t": t, "rot": 0, **copy.deepcopy(est), **k}

    # ---------------------------------------------------------------- edição em bloco
    def mudar_selecao(self, **k):
        """Aplica cor, espessura, fonte etc. aos objetos selecionados."""
        self.terminar_texto()
        novos = {}
        for o in self.selecionados():
            n = {**o, **{c: v for c, v in k.items() if c in o or c in ESTILOS.get(o["t"], {})}}
            if n["t"] == "texto" and {"tam", "fonte", "negrito", "italico", "traco", "esp"} & k.keys():
                ajustar_altura(n, max(pintura.altura_texto(n), n["tam"] * 1.4))
            if n["t"] == "assinatura" and "tam" in k:
                n["h"] = pintura.altura_assinatura(n["reserva"], n["tam"], bool(n.get("cargo")))
            if n != o:
                novos[o["id"]] = n
        if novos:
            self.aba.mudar_objs(self.sel_uid, novos)

    def aplicar(self, e):
        """Aplica um estado que pode ter mudado várias páginas (campos iguais, contas)."""
        a = self.aba.estado
        self.aba.aplicar(e, {k for k in {*a.objs, *e.objs} if a.objs.get(k) != e.objs.get(k)})

    def apagar_selecao(self):
        if self.sel:
            uid, ids = self.sel_uid, self.sel
            self.sel = []
            e = self.aba.estado.trocar(uid, {i: None for i in ids})
            self.aplicar(campos.calcular(e) if self.montando else e)
        elif self.sel_ext:
            it, a = self.sel_ext
            self.sel_ext = None
            e = self.aba.estado
            self.aba.aplicar(replace(e, ocultos=e.ocultos | {(it.pag.src, it.pag.idx, a["xref"])}), {it.pag.uid})

    def ordenar(self, como):
        lista = list(self.aba.estado.da_pagina(self.sel_uid))
        s = [o for o in lista if o["id"] in self.sel]
        if not s:
            return
        r = [o for o in lista if o["id"] not in self.sel]
        if como == "frente":
            nova = r + s
        elif como == "fundo":
            nova = s + r
        else:
            k = lista.index(s[-1] if como == "avancar" else s[0])
            antes = sum(1 for o in lista[:k] if o["id"] not in self.sel)
            pos = min(len(r), antes + 1) if como == "avancar" else max(0, antes - 1)
            nova = r[:pos] + s + r[pos:]
        if nova != lista:
            self.aba.aplicar(self.aba.estado.com_objs(self.sel_uid, nova), {self.sel_uid})

    def alinhar(self, como):
        """Alinha entre si; com um objeto só, alinha à página. Vale para o que se vê na tela."""
        it = self.item_de(self.sel_uid)
        objs = [o for o in self.selecionados() if "quads" not in o]
        if not it or not objs:
            return
        t, inv = it.transf, it.transf.inverted()[0]
        blocos = {}
        for o in objs:  # um grupo se move como uma peça só
            blocos.setdefault(o.get("grupo") or o["id"], []).append(o)
        cx = {}
        for k, os_ in blocos.items():
            r = QRectF()
            for o in os_:
                r = r.united(t.mapRect(pintura.caixa(o)))
            cx[k] = r
        alvo = QRectF()
        for r in cx.values():
            alvo = alvo.united(r)
        if len(cx) == 1:
            alvo = it.boundingRect()
        desl = {}
        if como in ("dist_h", "dist_v"):
            if len(cx) < 3:
                self.aviso.emit(tr("Selecione três ou mais objetos para distribuir."))
                return
            h = como == "dist_h"
            ordem = sorted(cx, key=lambda k: cx[k].center().x() if h else cx[k].center().y())
            tam = sum(cx[k].width() if h else cx[k].height() for k in ordem)
            vao = ((alvo.width() if h else alvo.height()) - tam) / (len(ordem) - 1)
            pos = alvo.left() if h else alvo.top()
            for k in ordem:
                desl[k] = (pos - cx[k].left(), 0) if h else (0, pos - cx[k].top())
                pos += (cx[k].width() if h else cx[k].height()) + vao
        else:
            for k, r in cx.items():
                desl[k] = {"esq": (alvo.left() - r.left(), 0), "dir": (alvo.right() - r.right(), 0),
                           "centro_h": (alvo.center().x() - r.center().x(), 0),
                           "topo": (0, alvo.top() - r.top()), "base": (0, alvo.bottom() - r.bottom()),
                           "centro_v": (0, alvo.center().y() - r.center().y())}[como]
        novos = {}
        for k, os_ in blocos.items():
            d = inv.map(QPointF(*desl[k])) - inv.map(QPointF(0, 0))
            for o in os_:
                novos[o["id"]] = {**o, "x": o["x"] + d.x(), "y": o["y"] + d.y()}
        self.aba.mudar_objs(self.sel_uid, novos)

    def agrupar(self, sim=True):
        g = novo_id() if sim else ""
        if sim and len(self.sel) < 2:
            return
        self.aba.mudar_objs(self.sel_uid, {o["id"]: {**o, "grupo": g} for o in self.selecionados()})

    # ---------------------------------------------------------------- área de transferência
    def copiar(self):
        if self._tsel:
            QGuiApplication.clipboard().setText(self.texto_selecionado())
            return
        objs = self.selecionados()
        if not objs:
            return
        imgs = {o["img"]: b64encode(self.aba.imagens.caminho(o["img"]).read_bytes()).decode()
                for o in objs if o["t"] == "imagem"}
        m = QMimeData()
        m.setData(MIME, QByteArray(json.dumps({"objs": objs, "imgs": imgs}).encode()))
        textos = [o["texto"] for o in objs if o["t"] == "texto"]
        if textos:
            m.setText("\n".join(textos))
        QGuiApplication.clipboard().setMimeData(m)

    def recortar(self):
        self.copiar()
        if self.sel:
            self.apagar_selecao()

    def colar(self):
        m = QGuiApplication.clipboard().mimeData()
        if m.hasFormat(MIME):
            self._colar_objs(json.loads(bytes(m.data(MIME)).decode()))
        elif m.hasImage():
            img = QImage(QGuiApplication.clipboard().image())
            if not img.isNull():
                self.recebeuImagem.emit(img, None)
        elif m.hasUrls() and m.urls()[0].isLocalFile():
            img = pintura.abrir_imagem(m.urls()[0].toLocalFile())
            if img.isNull():
                self.aviso.emit(tr("O arquivo copiado não é uma imagem."))
            else:
                self.recebeuImagem.emit(img, m.urls()[0].toLocalFile())
        elif m.hasText() and m.text().strip():
            it = self.itens[self.atual]
            r = self._centro_visivel(it, 260, 40)
            o = self.novo_objeto("texto", texto=m.text().strip(), **self.caixa_vista(it.pag, r))
            ajustar_altura(o, pintura.altura_texto(o))
            self.aba.somar_objs(it.pag.uid, [o])
            self.selecionar(it.pag.uid, [o["id"]])

    def _nome_de_copia(self, o, usados, novos):
        """A cópia é um campo novo; já um botão de opção entra no mesmo grupo, como outra resposta."""
        if o["tipo"] == "opcao":
            grupo = [x for _, x in campos.todos(self.aba.estado) if x["nome"] == o["nome"]] + \
                    [x for x in novos if x["nome"] == o["nome"]]
            if not grupo or grupo[0]["tipo"] == "opcao":
                o["liga"] = campos.nome_livre(o["liga"], [x["liga"] for x in grupo])
                o["valor"] = grupo[0]["valor"] if grupo else o["padrao"]
                return
        o["nome"] = campos.nome_livre(o["nome"], usados)
        o["valor"], o["ordem"] = o["padrao"], 0
        usados.append(o["nome"])

    def _colar_objs(self, d, desloc=14):
        it = self.itens[self.atual]
        mapa = {n: self.aba.guardar_imagem(b64decode(b), n.rsplit(".", 1)[-1]) for n, b in d["imgs"].items()}
        grupos, novos = {}, []
        de_campo = any(o["t"] == "campo" for o in d["objs"])
        if de_campo != self.montando:
            self.definir_montagem(de_campo)
        usados = self.nomes_usados() if de_campo else []
        for o in d["objs"]:
            o = {**o, "id": novo_id()}
            if o["t"] == "campo":
                self._nome_de_copia(o, usados, novos)
            if o.get("grupo"):
                o["grupo"] = grupos.setdefault(o["grupo"], novo_id())
            if o["t"] == "imagem":
                o["img"] = mapa[o["img"]]
            if "quads" in o:
                o["quads"] = [[v + desloc for v in q] for q in o["quads"]]
            else:
                o["x"], o["y"] = o["x"] + desloc, o["y"] + desloc
                r = pintura.caixa(o)
                o["x"] += min(0, it.pag.w - r.right()) + max(0, -r.left())
                o["y"] += min(0, it.pag.h - r.bottom()) + max(0, -r.top())
            novos.append(o)
        e = self.aba.estado
        e = e.com_objs(it.pag.uid, e.da_pagina(it.pag.uid) + tuple(novos))
        e = assinatura.acomodar(self.aba, e, it.pag, {o["id"] for o in novos})
        if e is None:
            self.aviso.emit(tr("Não colado: esta página não tem espaço livre para o selo do gov.br."))
            return
        self.aba.aplicar(e, {it.pag.uid})
        self.selecionar(it.pag.uid, [o["id"] for o in novos])

    def duplicar(self):
        objs = self.selecionados()
        if objs:
            imgs = {o["img"]: b64encode(self.aba.imagens.caminho(o["img"]).read_bytes()).decode()
                    for o in objs if o["t"] == "imagem"}
            self._colar_objs({"objs": objs, "imgs": imgs})

    def _centro_visivel(self, it, w, h) -> QRectF:
        vis = it.mapRectFromScene(self.mapToScene(self.viewport().rect()).boundingRect()).intersected(it.boundingRect())
        if vis.isEmpty():
            vis = it.boundingRect()
        c = vis.center()
        x = max(0, min(c.x() - w / 2, it.pag.tam[0] - w))
        y = max(0, min(c.y() - h / 2, it.pag.tam[1] - h))
        return QRectF(x, y, w, h)

    def inserir_imagem(self, nome: str, orig: str, w: float, h: float):
        it = self.itens[self.atual]
        pw, ph = it.pag.tam
        k = min(1, pw * .6 / w, ph * .6 / h)
        o = self.novo_objeto("imagem", img=nome, orig=orig,
                             **self.caixa_vista(it.pag, self._centro_visivel(it, w * k, h * k)))
        self.aba.somar_objs(it.pag.uid, [o])
        self.definir_ferramenta("selecionar")
        self.selecionar(it.pag.uid, [o["id"]])
