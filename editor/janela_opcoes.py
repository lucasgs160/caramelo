"""O que a barra de opções mostra para cada ferramenta ou objeto escolhido."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QDoubleSpinBox, QFontComboBox, QLabel, QMenu, QPushButton,
                               QSlider, QToolButton)

from . import pintura, tema
from .idioma import tr
from .janela_base import DE_GRIFO, NOMES
from .pecas import Dica
from .vista_base import ESTILOS

def _amostra(cor, ativa, marca) -> str:
    """Marca-texto aparece como um traço; caneta, como uma gota de tinta."""
    borda = f"3px solid {tema.C['texto']}" if ativa else f"1px solid {QColor(cor).darker(155).name()}"
    return f"QToolButton {{ background: {cor}; border: {borda}; border-radius: {5 if marca else 12}px; padding: 0; }}"


class BarraOpcoes:
    def _opcoes_montagem(self, ctx, objs, rot, bt):
        v, add = self.vista, self.lop.addWidget
        rot(tr("Montar formulário"), "titulo")
        add(self._sep())
        if objs:
            if ctx[2] == "um" and objs[0]["tipo"] not in ("botao", "assina", "opcao"):
                bt("copiar", tr("Cria um campo igual: o que preencher em um aparece no outro"), v.repetir_campo, tr("Repetir"))
            bt("mais", tr("Copia as configurações para um campo novo (Ctrl+D)"), v.duplicar, tr("Duplicar"))
            self._menu_alinhar(objs, ctx, bt, False)
            bt("lixeira", tr("Excluir (Delete)"), v.apagar_selecao)
        else:
            rot({"campo": tr("Clique na página ou arraste para dar o tamanho.")
                          + (tr(" Cada clique soma uma resposta à pergunta.") if v.tipo_campo == "opcao" else ""),
                 "ordem": tr("Clique nos campos na ordem em que a tecla Tab deve passar. Clicar de novo tira o número.")}.get(
                     v.ferramenta, tr("Clique em um campo para ajustar, arraste para mover.")), "dica")
        self.lop.addStretch()
        b = bt("ordem", tr("Definir a ordem da tecla Tab"), lambda: self._ferramenta("selecionar" if v.ferramenta == "ordem" else "ordem"), tr("Ordem do Tab"))
        b.setCheckable(True)
        b.setChecked(v.ferramenta == "ordem")
        ok = QPushButton(tr("Concluir e preencher"))
        ok.setObjectName("principal")
        ok.clicked.connect(lambda: v.definir_montagem(False))
        add(ok)

    # ---------------------------------------------------------------- barra de opções
    def _atualizar_opcoes(self):
        v = self.vista
        if not v:
            return
        objs = v.selecionados()
        if v.montando:
            ctx = ("montar", v.ferramenta, "um" if len(objs) == 1 else "varios" if objs else "", bool(objs and objs[0].get("grupo")),
                   objs[0]["tipo"] if objs else v.tipo_campo)
        elif objs:
            ctx = ("sel", tuple(sorted({o["t"] for o in objs})), len(objs) > 1, bool(objs[0].get("grupo")),
                   objs[0].get("forma") if objs[0]["t"] == "forma" else "")
        elif v.sel_ext:
            ctx = ("ext",)
        elif v._tsel and v.ferramenta == "selecionar":
            ctx = ("tsel",)
        else:
            ctx = ("ferr", v.ferramenta, v.forma if v.ferramenta == "forma" else "")
        if ctx != self._contexto:
            self._contexto = ctx
            self._montar_opcoes(ctx, objs)
        for fn in self._sinc:
            fn()
        self.opcoes.caber()

    def _valor(self, chave):
        v = self.vista
        objs = [o for o in v.selecionados() if chave in o or chave in ESTILOS.get(o["t"], {})] if v else []
        if objs:
            return objs[0].get(chave, ESTILOS[objs[0]["t"]].get(chave))
        t = self._tipo_opcoes
        return {**ESTILOS.get(t, {}), **self.cfg["ferramentas"].get(t, {})}.get(chave)

    def _mudar(self, **k):
        """Vale para o que está selecionado e passa a ser o padrão da ferramenta."""
        v = self.vista
        tipos = {o["t"] for o in v.selecionados()} or {self._tipo_opcoes}
        for t in tipos:
            proprios = {c: x for c, x in k.items() if c in ESTILOS.get(t, {})}
            if proprios:
                self.cfg["ferramentas"].setdefault(t, {}).update(proprios)
        self.sessao.salvar_config()
        if v.sel:
            v.mudar_selecao(**k)
        self._atualizar_opcoes()

    def _montar_opcoes(self, ctx, objs):
        self.opcoes.rolo.horizontalScrollBar().setValue(0)
        while self.lop.count():
            w = self.lop.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self._sinc = []
        add = self.lop.addWidget

        def rot(t, nome=""):
            r = Dica(t) if nome == "dica" else QLabel(t)
            r.setObjectName(nome)
            add(r)
            return r

        def bt(ic, dica, fn, texto=""):
            b = QToolButton()
            b.setIcon(tema.icone(ic))
            b.setIconSize(QSize(19, 19))
            b.setToolTip(dica)
            b.setAccessibleName(dica)
            if texto:
                b.setText(texto)
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                b.setProperty("encolhe", True)
            b.clicked.connect(lambda _=False: fn())
            add(b)
            return b

        if ctx[0] == "montar":
            self._opcoes_montagem(ctx, objs, rot, bt)
            return
        if ctx[0] == "ext":
            nota = self.vista.sel_ext[1]["nota"]
            rot(tr("Marcação feita em outro programa"), "titulo")
            if nota:
                rot(nota[:90].replace("\n", " "), "dica")
            bt("lixeira", tr("Excluir (Delete)"), self.vista.apagar_selecao)
            self.lop.addStretch()
            return
        if ctx[0] == "tsel":
            rot(tr("Marcar|texto"), "titulo")
            self._cores_rapidas()
            add(self._sep())
            for t, n, tecla in (("sublinhado", tr("Sublinhar"), "S"), ("riscado", tr("Riscar"), "R")):
                bt(t, f"{n} ({tecla})", lambda t=t: self._marcar(t), n)
            bt("nota", tr("Marcar e escrever um comentário"), self._comentar_texto, tr("Comentar"))
            bt("anonimizar", tr("Apagar do arquivo, para sempre, ao salvar"), lambda: self._marcar("anon"), tr("Anonimizar"))
            add(self._sep())
            bt("copiar", tr("Copiar (Ctrl+C)"), self.vista.copiar, tr("Copiar"))
            self.lop.addStretch()
            return
        if ctx[0] == "ferr" and ctx[1] in ("anon", "tarja"):
            rot(tr("Anonimizar"), "titulo")
            for f, ic, tx in (("anon", "grifo", tr("Seguir o texto")), ("tarja", "anonimizar", tr("Tarja livre"))):
                b = bt(ic, tx, lambda f=f: self._ferramenta(f), tx)
                b.setCheckable(True)
                b.setChecked(f == ctx[1])
            add(self._sep())
            bt("buscar", tr("Achar uma palavra e marcar todas as vezes em que aparece"), self._buscar_para_anon, tr("Buscar palavra"))
            add(self._sep())
            rot(tr("Marque o que deve sumir. Ao salvar, é apagado do arquivo para sempre."), "dica")
            self.lop.addStretch()
            return
        tipos = ctx[1] if ctx[0] == "sel" else (ctx[1],)
        t = self._tipo_opcoes = tipos[0]
        dicas = {"selecionar": tr("Clique em um objeto para editar ou arraste sobre o texto para selecionar."),
                 "mao": tr("Arraste para mover a página."), "borracha": tr("Passe sobre riscos e marca-texto para apagar."),
                 "texto": tr("Clique na página para escrever. Também serve para preencher formulários sem campos."),
                 "nota": tr("Clique onde quer deixar o comentário."),
                 "grifo": tr("Arraste sobre o texto."), "sublinhado": tr("Arraste sobre o texto."), "riscado": tr("Arraste sobre o texto."),
                 "marca": tr("Pinte livremente. Segure Shift para uma linha reta.")}
        if len(tipos) == 1 and t in NOMES:
            nome = dict(pintura.FORMAS).get(ctx[-1], NOMES[t]) if t == "forma" else NOMES[t]
            rot(nome, "titulo")
        elif ctx[0] == "sel":
            rot(tr("{0} objetos", len(objs)), "titulo")
        tem = lambda c: all(c in ESTILOS.get(x, {}) for x in tipos)
        if tem("cor"):
            self._cores("cores_grifo" if set(tipos) <= DE_GRIFO else "cores_caneta", "cor")
        if tem("fonte"):
            self._opcoes_texto()
        if tem("esp") and t != "texto":
            add(self._sep())
            rot(tr("Espessura"))
            e = QDoubleSpinBox()
            e.setRange(.5, 60)
            e.setSingleStep(1 if t == "marca" else .5)
            e.setDecimals(1)
            e.setKeyboardTracking(False)
            e.valueChanged.connect(lambda x: self._mudar(esp=x))
            self._ligar(e, lambda: self._valor("esp"))
            add(e)
        if tem("fundo") and not (t == "forma" and ctx[-1] in {*pintura.LINHAS, "visto", "xis"}):
            add(self._sep())
            self._cor_opcional(tr("Preenchimento"), "fundo")
            if t == "texto":
                self._cor_opcional(tr("Borda"), "traco")
        if tem("opac"):
            add(self._sep())
            rot(tr("Opacidade")).setProperty("encolhe", True)
            s = QSlider(Qt.Horizontal)
            s.setRange(5, 100)
            s.setFixedWidth(64)
            s.setAccessibleName(tr("Opacidade"))
            r = rot("")
            s.valueChanged.connect(lambda x: r.setText(f"{x}%"))
            s.setTracking(False)
            s.sliderMoved.connect(lambda x: r.setText(f"{x}%"))
            s.valueChanged.connect(lambda x: self._mudar(opac=x / 100))

            def sinc():
                s.blockSignals(True)
                s.setValue(round((self._valor("opac") or 1) * 100))
                s.blockSignals(False)
                r.setText(f"{s.value()}%")
            self._sinc.append(sinc)
            self.lop.insertWidget(self.lop.indexOf(r), s)
        if ctx[0] == "ferr":
            if t == "selecionar":
                rot(tr("Marcar com"), "titulo")
                self._cores_rapidas()
                add(self._sep())
            if t in dicas:
                self.lop.addSpacing(8)
                rot(dicas[t], "dica")
            self.lop.addStretch()
            return
        v = self.vista
        if tipos == ("anon",):
            rot(tr("O que está sob a marcação será apagado para sempre ao salvar."), "dica")
            bt("lixeira", tr("Tirar a marcação (Delete)"), v.apagar_selecao, tr("Tirar a marcação"))
            self.lop.addStretch()
            return
        add(self._sep())
        if len(objs) == 1 and t == "imagem":
            bt("tinta", tr("Abrir o editor de imagem"), lambda: self._editar_objeto(v.sel_uid, v.selecionados()[0]), tr("Editar imagem"))
        if len(objs) == 1 and t == "assinatura":
            bt("tinta", tr("Mudar nome, CPF ou cargo"), lambda: self._editar_objeto(v.sel_uid, v.selecionados()[0]), tr("Editar dados"))
            bt("buscar", tr("Mover para o espaço livre mais próximo"), self._reposicionar, tr("Achar lugar livre"))
        if len(objs) == 1 and (t == "nota" or "quads" in objs[0]):
            bt("nota", tr("Escrever ou ler o comentário"), lambda: self._editar_nota(v.sel_uid, v.selecionados()[0]), tr("Comentário"))
        if any("quads" not in o for o in objs):
            self._menu_alinhar(objs, ctx, bt)
        b = bt("camadas", tr("Camadas"), lambda: None)
        m = QMenu(b)
        for tx, k in ((tr("Trazer para a frente"), "frente"), (tr("Avançar uma camada"), "avancar"), (tr("Recuar uma camada"), "recuar"),
                      (tr("Enviar para o fundo"), "fundo")):
            m.addAction(tx, lambda k=k: v.ordenar(k))
        b.setMenu(m)
        b.setPopupMode(QToolButton.InstantPopup)
        bt("lixeira", tr("Excluir (Delete)"), v.apagar_selecao)
        self.lop.addStretch()

    def _menu_alinhar(self, objs, ctx, bt, agrupar=True):
        v = self.vista
        b = bt("ob_esq", tr("Alinhar e distribuir"), lambda: None)
        m = QMenu(b)
        for ic, tx, k in (("ob_esq", tr("Alinhar à esquerda"), "esq"), ("ob_centro_h", tr("Centralizar na horizontal"), "centro_h"),
                          ("ob_dir", tr("Alinhar à direita"), "dir"), ("ob_topo", tr("Alinhar ao topo"), "topo"),
                          ("ob_centro_v", tr("Centralizar na vertical"), "centro_v"), ("ob_base", tr("Alinhar à base"), "base")):
            m.addAction(tema.icone(ic), tx, lambda k=k: v.alinhar(k))
        m.addSeparator()
        for tx, k in ((tr("Distribuir na horizontal"), "dist_h"), (tr("Distribuir na vertical"), "dist_v")):
            m.addAction(tx, lambda k=k: v.alinhar(k)).setEnabled(len(objs) > 2)
        if not agrupar:
            b.setMenu(m)
            b.setPopupMode(QToolButton.InstantPopup)
            return
        m.addSeparator()
        m.addAction(tr("Agrupar (Ctrl+G)"), v.agrupar).setEnabled(len(objs) > 1 and not ctx[3])
        m.addAction(tr("Desagrupar"), lambda: v.agrupar(False)).setEnabled(ctx[3])
        b.setMenu(m)
        b.setPopupMode(QToolButton.InstantPopup)

    def _ligar(self, w, ler):
        def sinc():
            val = ler()
            if val is not None and not (w.hasFocus() and abs(w.value() - val) < 1e-6):
                w.blockSignals(True)
                w.setValue(val)
                w.blockSignals(False)
        self._sinc.append(sinc)

    def _marcar(self, tipo):
        self.vista.marcar_texto(tipo)
        self._atualizar_opcoes()

    def _comentar_texto(self):
        v = self.vista
        feitos = v.marcar_texto("grifo")
        if feitos:
            uid = next(p.uid for p in self.aba.estado.pags if feitos[0] in self.aba.estado.da_pagina(p.uid))
            self._editar_nota(uid, feitos[0])
            if not any(o["id"] == feitos[0]["id"] and o.get("nota") for o in self.aba.estado.da_pagina(uid)):
                self.aba.desfazer()  # desistiu do comentário: o grifo também sai

    def _cores_rapidas(self):
        """Um clique grifa o texto selecionado, ou pega o marca-texto naquela cor."""
        for i, c in enumerate(self.cfg["cores_grifo"][:9]):
            b = QToolButton()
            b.setFixedSize(26, 24)
            nome = tema.nome_cor(c)
            b.setToolTip(tr("Marcar de {0} (tecla {1})", nome, i + 1))
            b.setAccessibleName(tr("Marcar de {0}", nome))
            b.setStyleSheet(_amostra(c, False, True))
            b.clicked.connect(lambda _=False, i=i: self._cor_rapida(i, True))
            self.lop.addWidget(b)

    def _cor_rapida(self, i, grifar=False):
        v = self.vista
        objs = v.selecionados()
        caneta = not grifar and ({o["t"] for o in objs} - DE_GRIFO if objs else
                                 not v._tsel and v.ferramenta in ("tinta", "sublinhado", "riscado", "forma", "texto"))
        cores = self.cfg["cores_caneta" if caneta else "cores_grifo"]
        if i >= len(cores):
            return
        if objs or caneta or v.ferramenta == "marca":
            self._mudar(cor=cores[i])
            return
        self.cfg["ferramentas"].setdefault("grifo", {})["cor"] = cores[i]
        self.sessao.salvar_config()
        if v._tsel:
            self._marcar("grifo")
        else:
            self._ferramenta("grifo")
            self._atualizar_opcoes()

    def _cores(self, lista, chave):
        botoes = []
        marca = lista == "cores_grifo"
        for i, c in enumerate(self.cfg[lista]):
            b = QToolButton()
            b.setFixedSize(26 if marca else 24, 24)
            nome = tema.nome_cor(c)
            b.setToolTip(nome.capitalize() + (tr(" (tecla {0})", i + 1) if i < 9 else "") + tr(". Botão direito para trocar ou remover."))
            b.setAccessibleName(tr("Cor {0}", nome))
            b.clicked.connect(lambda _=False, c=c: self._mudar(**{chave: c}))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda p, b=b, i=i: self._menu_cor(b, p, lista, i))
            botoes.append((b, c))
            self.lop.addWidget(b)
        mais = QToolButton()
        mais.setFixedSize(24, 24)
        mais.setIcon(tema.icone("mais"))
        mais.setToolTip(tr("Adicionar cor favorita"))
        mais.setAccessibleName(tr("Adicionar cor favorita"))
        mais.clicked.connect(lambda: self._nova_cor(lista, chave))
        self.lop.addWidget(mais)

        def sinc():
            atual = self._valor(chave)
            for b, c in botoes:
                b.setStyleSheet(_amostra(c, c == atual, marca))
        self._sinc.append(sinc)

    def _menu_cor(self, b, p, lista, i):
        m = QMenu(self)

        def trocar():
            c = QColorDialog.getColor(QColor(self.cfg[lista][i]), self, tr("Trocar cor favorita"))
            if c.isValid():
                self.cfg[lista][i] = c.name()
                self._refazer_opcoes()

        def tirar():
            self.cfg[lista].pop(i)
            self._refazer_opcoes()
        m.addAction(tr("Trocar esta cor…"), trocar)
        m.addAction(tr("Remover das favoritas"), tirar).setEnabled(len(self.cfg[lista]) > 1)
        m.exec(b.mapToGlobal(p))

    def _nova_cor(self, lista, chave):
        c = QColorDialog.getColor(QColor(self._valor(chave) or "#000000"), self, tr("Nova cor favorita"))
        if c.isValid():
            if c.name() not in self.cfg[lista]:
                self.cfg[lista] = (self.cfg[lista] + [c.name()])[-10:]
            self._mudar(**{chave: c.name()})
            self._refazer_opcoes()

    def _refazer_opcoes(self):
        self.sessao.salvar_config()
        self._contexto = None
        self._atualizar_opcoes()

    def _cor_opcional(self, nome, chave):
        b = QToolButton()
        b.setText(nome)
        b.setToolTip(nome)
        b.setProperty("encolhe", True)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        m.addAction(tr("Sem {0}", nome.lower()), lambda: self._mudar(**{chave: ""}))

        def escolher():
            c = QColorDialog.getColor(QColor(self._valor(chave) or "#ffffff"), self, nome)
            if c.isValid():
                self._mudar(**{chave: c.name()})
        for c in dict.fromkeys(["#ffffff"] + self.cfg["cores_grifo"] + self.cfg["cores_caneta"]):
            pm = tema.QPixmap(16, 16)
            pm.fill(QColor(c))
            m.addAction(tema.QIcon(pm), c, lambda c=c: self._mudar(**{chave: c}))
        m.addSeparator()
        m.addAction(tr("Outra cor…"), escolher)
        b.setMenu(m)
        self.lop.addWidget(b)

        def sinc():
            c = self._valor(chave)
            pm = tema.QPixmap(16, 16)
            pm.fill(QColor(c) if c else Qt.transparent)
            p = tema.QPainter(pm)
            p.setPen(QColor(tema.C["fraco"]))
            p.drawRect(0, 0, 15, 15)
            if not c:
                p.drawLine(0, 15, 15, 0)
            p.end()
            b.setIcon(tema.QIcon(pm))
        self._sinc.append(sinc)

    def _opcoes_texto(self):
        add = self.lop.addWidget
        add(self._sep())
        f = QFontComboBox()
        f.setFixedWidth(150)
        f.setEditable(False)
        f.setAccessibleName(tr("Fonte"))
        f.currentFontChanged.connect(lambda x: self._mudar(fonte=x.family()))

        def sinc_f():
            f.blockSignals(True)
            f.setCurrentFont(QFont(self._valor("fonte") or "Arial"))
            f.blockSignals(False)
        self._sinc.append(sinc_f)
        add(f)
        t = QDoubleSpinBox()
        t.setRange(4, 200)
        t.setDecimals(1)
        t.setKeyboardTracking(False)
        t.setAccessibleName(tr("Tamanho da letra"))
        t.valueChanged.connect(lambda x: self._mudar(tam=x))
        self._ligar(t, lambda: self._valor("tam"))
        add(t)
        for ic, dica, k in (("negrito", tr("Negrito"), "negrito"), ("italico", tr("Itálico"), "italico")):
            b = QToolButton()
            b.setIcon(tema.icone(ic))
            b.setToolTip(dica)
            b.setCheckable(True)
            b.clicked.connect(lambda x, k=k: self._mudar(**{k: x}))
            self._sinc.append(lambda b=b, k=k: b.setChecked(bool(self._valor(k))))
            add(b)
        g = QButtonGroup(self.opcoes)
        for ic, dica, k in (("al_esq", tr("Alinhar à esquerda"), "esq"), ("al_centro", tr("Centralizar"), "centro"),
                            ("al_dir", tr("Alinhar à direita"), "dir"), ("al_just", tr("Justificar"), "just")):
            b = QToolButton()
            b.setIcon(tema.icone(ic))
            b.setToolTip(dica)
            b.setCheckable(True)
            g.addButton(b)
            b.clicked.connect(lambda _=False, k=k: self._mudar(alinhar=k))
            self._sinc.append(lambda b=b, k=k: b.setChecked(self._valor("alinhar") == k))
            add(b)
