"""Texto do PDF na área de leitura: seleção, grifos, tarjas da busca e links."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QUrl
from PySide6.QtGui import QDesktopServices

from . import anonimizar, ocr
from .idioma import tr
from .modelo import DE_TEXTO, novo_id
from .pdfio import quads_letras
from .tardio import np


class TextoELinks:
    # ------------------------------------------------------------ links
    def link_em(self, it, p: QPointF):
        if self.montando:
            return None
        return next((k for k in self.aba.acervo.links(it.pag) if k["ret"].contains(p)), None)

    def _destino(self, it, k):
        """A página do documento para onde o link leva; ela pode ter mudado de lugar ou sido excluída."""
        return next((x for x in self.itens if (x.pag.src, x.pag.idx) == (it.pag.src, k["pagina"])), None)

    def _dica_link(self, it, k) -> str:
        if k["url"]:
            return k["url"][:200].replace("<", "%3C")
        x = self._destino(it, k) if k["pagina"] is not None else None
        return tr("Ir para a página {0}", x.i + 1) if x else ""

    def abrir_link(self, it, k):
        if k["url"]:
            if not QDesktopServices.openUrl(QUrl(k["url"])):
                self.aviso.emit(tr("Não consegui abrir o link no navegador."))
            return
        x = self._destino(it, k) if k["pagina"] is not None else None
        if x:
            pos = self.guardar_posicao()
            self._voltas = [*self._voltas[-49:], (self.itens[pos["pag"]].pag.uid, pos["dy"])]
            y = x.transf.map(QPointF(0, k["y"])).y() if not x.pag.rot % 360 else 0
            self.ir_para(x.i, y - 24 if y > 24 else None)
            self.saltou.emit()
        elif k["interno"]:
            self.aviso.emit(tr("O destino deste link não está neste documento."))
        else:
            self.aviso.emit(tr("Este link leva a um arquivo ou programa. Por segurança, o Caramelo não o abre."))

    def pagina_da_volta(self) -> int | None:
        while self._voltas:
            it = self.item_de(self._voltas[-1][0])
            if it:
                return it.i
            self._voltas.pop()  # a página foi excluída
        return None

    def voltar(self):
        i = self.pagina_da_volta()
        if i is not None:
            self.ir_para(i, self._voltas.pop()[1])
            self.saltou.emit()

    # ================================================================ texto do PDF
    def _letra_em(self, it, p: QPointF, limite=None):
        """Posição do cursor de texto mais próxima do ponto."""
        self.conferir_texto()
        letras = self.aba.acervo.letras(it.pag)
        if not letras:
            return None
        ch = (it.pag.src, it.pag.idx)
        if ch not in self._np:
            self._np[ch] = np.array([(t.x0, t.y0, t.x1, t.y1) for t in letras])
            if len(self._np) > 12:
                self._np.popitem(last=False)
        a = self._np[ch]
        dx = np.maximum(np.maximum(a[:, 0] - p.x(), p.x() - a[:, 2]), 0)
        dy = np.maximum(np.maximum(a[:, 1] - p.y(), p.y() - a[:, 3]), 0)
        vert = abs(letras[0].dy) > .7
        d = np.hypot(dx * (3 if vert else 1), dy * (1 if vert else 3))
        k = int(d.argmin())
        if limite is not None and math.hypot(dx[k], dy[k]) > limite:
            return None
        t = letras[k]
        cx, cy = (t.x0 + t.x1) / 2, (t.y0 + t.y1) / 2
        return k + (1 if (p.x() - cx) * t.dx + (p.y() - cy) * t.dy > 0 else 0)

    def conferir_texto(self):
        """Quando o texto reconhecido entra no PDF, a numeração das letras muda."""
        if self._vt != self.aba.acervo.versao_texto:
            self._vt, self._tsel = self.aba.acervo.versao_texto, None
            self._np.clear()

    def leu_pagina(self, pag):
        """O texto reconhecido entra em uso."""
        self._np.pop((pag.src, pag.idx), None)
        self.viewport().update()

    def _faixas(self):
        """[(item, letra inicial, letra final)] da seleção de texto."""
        self.conferir_texto()
        if not self._tsel:
            return []
        (i0, a), (i1, b) = sorted(self._tsel)
        saida = []
        for i in range(i0, i1 + 1):
            n = len(self.aba.acervo.letras(self.itens[i].pag))
            ini, fim = (a if i == i0 else 0), (b if i == i1 else n)
            if fim > ini:
                saida.append((self.itens[i], ini, fim))
        return saida

    def texto_selecionado(self) -> str:
        partes = []
        for it, a, b in self._faixas():
            letras, s = self.aba.acervo.letras(it.pag), []
            for k in range(a, b):
                t = letras[k]
                if k > a and t.linha != letras[k - 1].linha:
                    ant = letras[k - 1]
                    s.append(" " if abs(t.oy - ant.oy) < ant.tam * .3 and t.dx > .9 else "\n")
                s.append(t.c)
            partes.append("".join(s))
        return "\n".join(partes)

    def realces(self, it):
        for k, q in enumerate(self.achados.get(it.pag.uid, ())):
            yield [q], self.achado_atual == (it.pag.uid, k)
        if self._tsel:
            for alvo, a, b in self._faixas():
                if alvo is it:
                    yield quads_letras(self.aba.acervo.letras(it.pag), a, b,
                                       justo=self.ferramenta in DE_TEXTO or self.ferramenta == "anon"), False

    def marcar_texto(self, tipo):
        faixas = self._faixas()
        self._tsel = None
        e, uids, feitos = self.aba.estado, set(), []
        for it, a, b in faixas:
            q = quads_letras(self.aba.acervo.letras(it.pag), a, b)
            if q and tipo == "anon":
                novos = self.tarjas(q)
                e = e.com_objs(it.pag.uid, e.da_pagina(it.pag.uid) + tuple(novos))
                uids.add(it.pag.uid)
                feitos += novos
            elif q:
                o = self.novo_objeto(tipo, quads=q)
                e = e.com_objs(it.pag.uid, e.da_pagina(it.pag.uid) + (o,))
                uids.add(it.pag.uid)
                feitos.append(o)
        if uids:
            self.aba.aplicar(e, uids)
        self.viewport().update()
        return feitos

    def tarjas(self, quads, grupo=True) -> list:
        """Uma marcação de anonimizar por trecho; as da mesma seleção andam juntas."""
        g = {"grupo": novo_id()} if grupo and len(quads) > 1 else {}
        saida = []
        for q in quads:
            xs, ys = q[0::2], q[1::2]
            saida.append(self.novo_objeto("anon", x=min(xs) - .5, y=min(ys), w=max(xs) - min(xs) + 1, h=max(ys) - min(ys), **g))
        return saida

    def anonimizar_achados(self, termo) -> int:
        """Marca todos os resultados da busca, na altura da letra."""
        e, uids, n = self.aba.estado, set(), 0
        for pag in e.pags:
            quads = self.achados.get(pag.uid)
            if not quads:
                continue
            letras = self.aba.acervo.letras(pag)
            justos = [quads_letras(letras, a, b) for a, b in ocr.buscar(letras, ocr.alvo_da_busca(termo))]
            novos = [o for q in justos for o in self.tarjas(q)]
            for q in quads:  # achado que a leitura letra a letra não encontrou
                c = QPointF(sum(q[0::2]) / 4, sum(q[1::2]) / 4)
                if not any(anonimizar.area(o).contains(c) for o in novos):
                    o = self.tarjas([q])[0]
                    novos.append({**o, "y": o["y"] + o["h"] * .2, "h": o["h"] * .72})
            ja = anonimizar.areas(e.da_pagina(pag.uid))
            novos = [o for o in novos if not any(r.adjusted(-1, -1, 1, 1).contains(anonimizar.area(o)) for r in ja)]
            if novos:
                e = e.com_objs(pag.uid, e.da_pagina(pag.uid) + tuple(novos))
                uids.add(pag.uid)
                n += len(quads)
        if uids:
            self.aba.aplicar(e, uids)
        return n
