"""Montar e preencher campos de formulário na página."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QEvent, QRectF, QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLineEdit, QMenu, QPlainTextEdit

from . import campos, campos_pdf, pintura
from .idioma import tr
from .modelo import novo_id


class CamposNaPagina:
    # ================================================================ montagem de formulário
    def definir_montagem(self, sim):
        if sim == self.montando:
            return
        self.terminar_texto()
        self.terminar_campo()
        self.montando = sim
        self.limpar_selecao()
        self.definir_ferramenta("selecionar")
        self.montagemMudou.emit(sim)
        self.viewport().update()

    def escolher_campo(self, tipo):
        self.definir_montagem(True)
        self.tipo_campo = tipo
        self.definir_ferramenta("campo")

    def nomes_usados(self) -> list[str]:
        ac = self.aba.acervo
        return campos.nomes(self.aba.estado) + [c["nome"] for src in ac.docs for c in ac.campos(src)]

    def _criar_campo(self, it, ini, r):
        t, e = self.tipo_campo, self.aba.estado
        if r is None:
            w, h = campos.TAMANHO[t]
            w = min(w, max(20, it.pag.tam[0] - ini.x() - 6))
            r = QRectF(ini.x() - (w / 2 if t in campos.MARCAVEIS else 0), ini.y() - h / 2, w, h)
        cx = self.caixa_vista(it.pag, r)
        grupo = [o for _, o in campos.todos(e) if o["nome"] == self._grupo_opcao] if self._grupo_opcao else []
        if t == "opcao" and grupo:  # cliques seguidos somam respostas à mesma pergunta
            comum = {k: grupo[0][k] for k in campos.COMUNS}
            o = campos.novo(t, self._grupo_opcao, {**cx, **comum},
                            liga=campos.nome_livre(tr("Opção {0}", len(grupo) + 1), [g["liga"] for g in grupo]))
        else:
            o = campos.criar(self.aba.acervo, it.pag, t, cx, self.nomes_usados())
        self.aplicar(e.com_objs(it.pag.uid, e.da_pagina(it.pag.uid) + (o,)))
        if t != "opcao":
            self.definir_ferramenta("selecionar")
        self._grupo_opcao = o["nome"] if t == "opcao" else ""
        self.selecionar(it.pag.uid, [o["id"]])

    def repetir_campo(self):
        """Cria outro campo com o mesmo nome: o que for preenchido em um aparece em todos."""
        it, objs = self.itens[self.atual], self.selecionados()
        if len(objs) != 1:
            return
        o = {**objs[0], "id": novo_id(), "ordem": 0}
        if it.pag.uid == self.sel_uid:
            o["y"] += o["h"] + 8
            if o["y"] + o["h"] > it.pag.h:
                o["y"] = max(0, objs[0]["y"] - o["h"] - 8)
        else:
            o.update(self.caixa_vista(it.pag, self._centro_visivel(it, o["w"], o["h"])))
        e = self.aba.estado
        self.aplicar(e.com_objs(it.pag.uid, e.da_pagina(it.pag.uid) + (o,)))
        self.selecionar(it.pag.uid, [o["id"]])

    def detectar_campos(self, paginas, andamento=None) -> int:
        e, usados, n, primeira = self.aba.estado, self.nomes_usados(), 0, None
        for k, i in enumerate(paginas):
            if andamento and not andamento(k):
                break
            pag = self.itens[i].pag
            ocupados = [campos_pdf.retangulo(o) for o in e.da_pagina(pag.uid) if o["t"] == "campo"]
            ocupados += [c["ret"] for c in self.aba.acervo.campos_da(pag)]
            novos = campos.detectar(self.aba.acervo, pag, ocupados, usados)
            if novos:
                usados += [o["nome"] for o in novos]
                e = e.com_objs(pag.uid, e.da_pagina(pag.uid) + tuple(novos))
                n += len(novos)
                primeira = primeira or (i, [o["id"] for o in novos])
        if n:
            self.aplicar(e)
            if primeira[0] != self.atual:
                self.ir_para(primeira[0])
            self.selecionar(self.itens[primeira[0]].pag.uid, primeira[1])
        return n

    def _numerar(self, it, p):
        o = self.objeto_em(it, p)
        if not o:
            return
        uid = it.pag.uid
        if (uid, o["id"]) in self._ordem:
            self._ordem.remove((uid, o["id"]))
        else:
            self._ordem.append((uid, o["id"]))
        fila = [x for u, x in self._ordem if u == uid]
        self.aba.mudar_objs(uid, {x["id"]: {**x, "ordem": fila.index(x["id"]) + 1 if x["id"] in fila else 0}
                                  for x in self.editaveis(uid)})

    # ================================================================ preenchimento
    def _meu_campo_em(self, it, p):
        """Campo feito no app, pronto para receber resposta."""
        if self.montando:
            return None
        objs = campos.filtrar(self.aba.estado, [o for o in self.aba.estado.da_pagina(it.pag.uid) if o["t"] == "campo"])
        return next((o for o in reversed(objs) if not campos.bloqueado(o) and campos_pdf.retangulo(o).contains(p)), None)

    def _responder(self, o, v):
        self.aplicar(campos.preencher(self.aba.estado, o["nome"], v))

    def _usar_meu_campo(self, it, o, p):
        t, v = o["tipo"], o["valor"]
        if t == "caixa":
            self._responder(o, not v)
        elif t == "opcao":
            self._responder(o, o["liga"])
        elif t == "multi":
            y = pintura.giro(o).inverted()[0].map(p).y() - o["y"] - pintura.recuo_multi(o)
            k = int(y // (pintura.tam_multi(o) * 1.3))
            if 0 <= k < len(o["opcoes"]):
                marcadas = set(v) ^ {o["opcoes"][k]}
                self._responder(o, [x for x in o["opcoes"] if x in marcadas])
        elif t == "lista":
            m = QMenu(self)
            for op in o["opcoes"]:
                ac = m.addAction(op, lambda op=op: self._responder(o, op))
                ac.setCheckable(True)
                ac.setChecked(op == v)
            m.addSeparator()
            m.addAction(tr("Limpar"), lambda: self._responder(o, ""))
            m.exec(self.viewport().mapToGlobal(self.na_tela(it, campos_pdf.retangulo(o)).bottomLeft()))
        elif t == "botao":
            if o["acao"] == "limpar":
                n = campos.limpar(self.aba.estado)
                if n is not self.aba.estado:
                    self.aplicar(n)
                    self.aviso.emit(tr("Respostas apagadas. Ctrl+Z desfaz."))
            elif o["acao"] == "imprimir":
                self.pediuImprimir.emit()
            elif QUrl(o["link"]).scheme() in ("http", "https", "mailto"):
                QDesktopServices.openUrl(QUrl(o["link"]))
            else:
                self.aviso.emit(tr("Este botão não tem um endereço válido."))
        else:
            self._digitar_campo(it, self._para_digitar(o), campos.para_digitar(o))

    @staticmethod
    def _para_digitar(o) -> dict:
        return {"meu": o, "ret": campos_pdf.retangulo(o), "multilinha": o["tipo"] == "longo",
                "max": 0 if o["formato"] else o["max"], "tam": o["tam"], "src": "", "xref": o["id"]}

    # ---------------------------------------------------------------- campos de outros programas
    def _campo_em(self, it, p):
        return None if self.montando else next((c for c in self.aba.acervo.campos_da(it.pag)
                     if c["ret"].contains(p) and not c["so_leitura"] and c["tipo"] not in ("botao", "assinatura")), None)

    def _usar_campo(self, it, c):
        v = self.aba.acervo.valor(c)
        if c["tipo"] == "caixa":
            self.preencher(c, not v)
        elif c["tipo"] == "opcao":
            self.preencher(c, c["liga"])
        elif c["tipo"] == "lista":
            m = QMenu(self)
            for op in c["opcoes"]:
                ac = m.addAction(op or "(vazio)", lambda op=op: self.preencher(c, op))
                ac.setCheckable(True)
                ac.setChecked(op == v)
            m.addSeparator()
            m.addAction(tr("Limpar"), lambda: self.preencher(c, ""))
            m.exec(self.viewport().mapToGlobal(self.na_tela(it, c["ret"]).bottomLeft()))
        else:
            self._digitar_campo(it, c, v)

    def _digitar_campo(self, it, c, v):
        r = self.na_tela(it, c["ret"])
        w = (QPlainTextEdit if c["multilinha"] else QLineEdit)(self.viewport())
        if c["multilinha"]:
            w.setPlainText(v or "")
        else:
            w.setText(v or "")
            if c["max"]:
                w.setMaxLength(c["max"])
            w.selectAll()
            f = c["meu"]["formato"] if "meu" in c else ""
            if f:
                def pontuar(t):
                    if w.cursorPosition() == len(t):  # no meio do texto, não atrapalha a correção
                        w.setText(campos.mascara(f, t))
                w.textEdited.connect(pontuar)
        f_ = w.font()
        alt = c["tam"] or min(12, c["ret"].height() * .62)
        f_.setPixelSize(max(8, round(alt * self.escala)))
        w.setFont(f_)
        w.setObjectName("campoPdf")
        w.setGeometry(r.adjusted(-2, -2, 2, 2))
        w.installEventFilter(self)
        w.show()
        w.setFocus()
        self.campo = (w, c)

    def eventFilter(self, w, e):
        if self.campo and w is self.campo[0]:
            c = self.campo[1]
            if e.type() == QEvent.KeyPress:
                if e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
                    self.terminar_campo()
                    self._proximo_campo(c, -1 if e.key() == Qt.Key_Backtab else 1)
                    return True
                if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not c["multilinha"] or e.key() == Qt.Key_Escape:
                    self.terminar_campo()
                    return True
            elif e.type() == QEvent.FocusOut and e.reason() != Qt.PopupFocusReason:
                QTimer.singleShot(0, self.terminar_campo)
        return super().eventFilter(w, e)

    def terminar_campo(self):
        alvo, self.campo = self.campo, None
        if alvo:
            w, c = alvo
            v = w.toPlainText() if c["multilinha"] else w.text()
            w.hide()
            w.deleteLater()
            if "meu" in c:
                self._guardar_resposta(c["meu"], v)
            elif v != (self.aba.acervo.valor(c) or ""):
                self.preencher(c, v)

    def _guardar_resposta(self, o, t):
        if t.strip() == campos.para_digitar(o).strip():
            return
        v, aviso = campos.normalizar(o, t)
        if aviso:
            self.aviso.emit(aviso)
        if v != o["valor"]:
            self._responder(o, v)

    def _proximo_campo(self, c, passo):
        e, ordem = self.aba.estado, []
        for it in self.itens:
            ordem += [(it, x) for x in self.aba.acervo.campos_da(it.pag) if x["tipo"] == "texto" and not x["so_leitura"]]
            if any(o["t"] == "campo" for o in e.da_pagina(it.pag.uid)):
                ordem += [(it, self._para_digitar(o)) for o in campos.filtrar(e, campos.na_ordem(e, it.pag))
                          if o["tipo"] in campos.DIGITAVEIS and not campos.bloqueado(o)]
        k = next((i for i, (_, x) in enumerate(ordem) if x["xref"] == c["xref"] and x["src"] == c["src"]), None)
        if k is not None and len(ordem) > 1:
            it, x = ordem[(k + passo) % len(ordem)]
            self.mostrar(it.i, x["ret"])
            self._digitar_campo(it, x, campos.para_digitar(x["meu"]) if "meu" in x else self.aba.acervo.valor(x))

    def preencher(self, c, v):
        e = self.aba.estado
        nome = f"{c['src']}|{c['nome']}"
        idx = {x["idx"] for x in self.aba.acervo.campos(c["src"]) if x["nome"] == c["nome"]}
        self.aba.aplicar(replace(e, forms={**e.forms, nome: v}),
                         {p.uid for p in e.pags if p.src == c["src"] and p.idx in idx})
