"""Painel da montagem de formulário: tipos de campo e propriedades do que está selecionado."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit,
                               QProgressDialog, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

from . import campos, campos_pdf, tema
from .idioma import tr, trn

CM = 72 / 2.54
CURTO = {"texto": tr("Texto"), "longo": tr("Texto longo"), "data": tr("Data"), "caixa": tr("Caixa"), "opcao": tr("Opção única"),
         "lista": tr("Lista"), "multi": tr("Lista múltipla"), "botao": tr("Botão"), "assina": tr("Assinatura")}
DICAS = {"texto": tr("Uma linha: nome, CPF, telefone, valor…"), "longo": tr("Várias linhas"),
         "data": tr("Data, com opção de preencher com o dia de hoje"), "caixa": tr("Quadradinho de marcar"),
         "opcao": tr("Botões em que só uma resposta vale. Cada clique na página soma uma resposta à mesma pergunta."),
         "lista": tr("Lista que abre para escolher um item"), "multi": tr("Lista em que se podem marcar vários itens"),
         "botao": tr("Limpar, imprimir ou abrir um link"), "assina": tr("Espaço para certificado digital. Não é o do gov.br.")}
CORES = ["#000000", "#1d2430", "#1f5fd6", "#12834a", "#d62f2f", "#7d8590", "#e7e9ec", "#fff6d6", "#ffffff"]


class TextoLongo(QPlainTextEdit):
    """Aplica ao sair do quadro, e não a cada letra."""
    terminou = Signal()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if e.reason() != Qt.PopupFocusReason:
            self.terminou.emit()


def _amostra(cor: str) -> QIcon:
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor(tema.C["fraco"]))
    p.setBrush(QColor(cor) if cor else Qt.NoBrush)
    p.drawRoundedRect(3, 3, 26, 26, 6, 6)
    if not cor:
        p.drawLine(7, 25, 25, 7)
    p.end()
    return QIcon(pm)


class PainelCampos(QWidget):
    def __init__(self, vista):
        super().__init__()
        self.vista = vista
        self.setObjectName("propriedades")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setMinimumWidth(268)
        self.setMaximumWidth(380)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 4, 0)
        v.setSpacing(8)
        v.addWidget(self._titulo(tr("Adicionar campo")))
        g = QGridLayout()
        g.setSpacing(4)
        g.setContentsMargins(0, 0, 8, 0)
        self.b_tipo = {}
        for k, t in enumerate(campos.TIPOS):
            b = QToolButton()
            b.setText(CURTO[t])
            b.setToolTip(DICAS[t])
            b.setCheckable(True)
            b.setIconSize(QSize(18, 18))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, t=t: self._tipo(t))
            g.addWidget(b, k // 2, k % 2)
            self.b_tipo[t] = b
        v.addLayout(g)
        self.b_det = QPushButton(tr("Detectar campos na página"))
        self.b_det.setToolTip(tr("Sugere campos onde há linhas, quadros e parênteses vazios"))
        self.b_det.clicked.connect(lambda: self.detectar(False))
        self.b_mais = QToolButton()
        self.b_mais.setIcon(tema.icone("seta_baixo"))
        self.b_mais.setToolTip(tr("Outras formas de detectar"))
        self.b_mais.setAccessibleName(tr("Outras formas de detectar"))
        self.b_mais.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self.b_mais)
        m.addAction(tr("Detectar em todas as páginas"), lambda: self.detectar(True))
        self.a_conv = m.addAction(tr("Converter os campos que já existem"), self.converter)
        self.b_mais.setMenu(m)
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 8, 0)
        h.addWidget(self.b_det, 1)
        h.addWidget(self.b_mais)
        v.addLayout(h)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QScrollArea.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setObjectName("propriedadesArea")
        v.addWidget(self.area, 1)
        self._chave, self._sinc, self.nome = None, [], None
        self._adiado = QTimer(self, singleShot=True, interval=0)
        self._adiado.timeout.connect(self.atualizar)
        vista.selecaoMudou.connect(self._adiado.start)
        vista.aba.mudou.connect(lambda _: self._adiado.start())
        vista.ferramentaMudou.connect(self._marcar)
        self.tema_mudou()

    # ------------------------------------------------------------ barra de tipos
    def _tipo(self, t):
        v = self.vista
        if v.ferramenta == "campo" and v.tipo_campo == t:
            v.definir_ferramenta("selecionar")
        else:
            v.escolher_campo(t)
        v.setFocus()

    def _marcar(self, f):
        for t, b in self.b_tipo.items():
            b.setChecked(f == "campo" and t == self.vista.tipo_campo)

    def tema_mudou(self):
        for t, b in self.b_tipo.items():
            b.setIcon(tema.icone("campo_" + t))
        self.b_mais.setIcon(tema.icone("seta_baixo"))
        self._chave = None
        self._adiado.start()

    def externos(self) -> int:
        v = self.vista
        return sum(1 for it in v.itens if it.pag.src == "base" for c in v.aba.acervo.campos_da(it.pag) if not c["assinado"])

    def converter(self):
        v = self.vista
        e, n, scripts = campos_pdf.converter(v.aba.acervo, v.aba.estado, campos.nomes(v.aba.estado))
        if not n:
            v.aviso.emit(tr("Este PDF não tem campos de outro programa para converter."))
            return
        v.aplicar(e)
        t = trn(n, "{0} campo convertido.", "{0} campos convertidos.")
        if scripts:
            t += " " + tr("Regras próprias de {0} deles não foram trazidas. Ctrl+Z desfaz.", scripts)
        v.aviso.emit(t)

    def detectar(self, todas):
        v = self.vista
        paginas = list(range(len(v.itens))) if todas else [v.atual]
        andamento = None
        if len(paginas) > 15:
            d = QProgressDialog(tr("Procurando linhas e quadros…"), tr("Parar"), 0, len(paginas), self.window())
            d.setWindowModality(Qt.WindowModal)
            d.setMinimumDuration(300)

            def andamento(k):
                d.setValue(k)
                QApplication.processEvents()
                return not d.wasCanceled()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            n = v.detectar_campos(paginas, andamento)
        finally:
            QApplication.restoreOverrideCursor()
            if len(paginas) > 15:
                d.close()
        if n:
            v.aviso.emit(trn(n, "{0} campo sugerido.", "{0} campos sugeridos.")
                         + " " + tr("Confira nomes e posições; Delete apaga os que sobrarem."))
        else:
            v.aviso.emit(tr("Nenhum campo novo encontrado. Página digitalizada é uma imagem: adicione os campos à mão."))

    # ------------------------------------------------------------ propriedades
    def atualizar(self):
        v = self.vista
        if not self.isVisible():
            return
        self.a_conv.setEnabled(self.externos() > 0)
        objs = [o for o in v.selecionados() if o["t"] == "campo"]
        o = objs[0] if objs else None
        chave = (tuple(x["id"] for x in objs), o and (
            o["tipo"], o["formato"], o["auto"], bool(o["calc"]), o["cond"] and o["cond"]["campo"], o["acao"],
            tuple(o["opcoes"]), tuple(campos.nomes(v.aba.estado)), self._iguais(o)))
        if chave != self._chave:
            # quem está digitando no painel não perde o lugar
            foco, rolagem = self.focusWidget(), self.area.verticalScrollBar().value()
            nome_foco = foco.accessibleName() if foco and self.area.isAncestorOf(foco) and foco.hasFocus() else ""
            mesma = self._chave and self._chave[0] == chave[0]
            self._chave = chave
            self._montar(objs)
            if mesma:
                self.area.widget().adjustSize()
                self.area.verticalScrollBar().setValue(rolagem)
                alvo = next((w for w in self.area.widget().findChildren(QWidget) if nome_foco and w.accessibleName() == nome_foco), None)
                if alvo:
                    alvo.setFocus()
        for fn in self._sinc:
            fn()

    def _iguais(self, o):
        return sum(1 for _, x in campos.todos(self.vista.aba.estado) if x["nome"] == o["nome"])

    @staticmethod
    def _titulo(t):
        r = QLabel(t)
        r.setObjectName("titulo")
        return r

    def _atuais(self, ids):
        return [o for _, o in campos.todos(self.vista.aba.estado) if o["id"] in ids]

    def _montar(self, objs):
        corpo = QWidget()
        corpo.setObjectName("propriedadesCorpo")
        f = self.f = QVBoxLayout(corpo)
        f.setContentsMargins(0, 4, 12, 16)
        f.setSpacing(6)
        self._sinc, self.nome = [], None
        self.ids = [o["id"] for o in objs]
        if not objs:
            r = QLabel(tr("Escolha um tipo acima e clique na página, ou arraste para dar o tamanho.\n\n"
                       "Clique em um campo para mudar nome, formato e aparência."))
            r.setObjectName("dica")
            r.setWordWrap(True)
            f.addWidget(r)
        elif len(objs) == 1:
            self._um(objs[0])
        else:
            f.addWidget(self._titulo(tr("{0} campos selecionados", len(objs))))
        if objs:
            tipos = {o["tipo"] for o in objs}
            self._regras(tipos)
            self._aparencia(tipos)
            self._onde(objs)
            self._medidas(objs)
        f.addStretch()
        velho = self.area.takeWidget()
        self.area.setWidget(corpo)
        if velho:
            velho.deleteLater()

    # ---- peças
    def _linha(self, rotulo, w, dica=""):
        r = QLabel(rotulo)
        r.setObjectName("fraco")
        r.setBuddy(w)
        w.setAccessibleName(rotulo)
        if dica:
            w.setToolTip(dica)
        self.f.addWidget(r)
        self.f.addWidget(w)
        return w

    def _nota(self, t):
        r = QLabel(t)
        r.setObjectName("dica")
        r.setWordWrap(True)
        self.f.addWidget(r)
        return r

    def _secao(self, t):
        self.f.addSpacing(8)
        self.f.addWidget(self._titulo(t))

    def _aplicar(self, **k):
        v = self.vista
        v.aplicar(campos.mudar(v.aba.estado, self.ids, k))

    def _ler(self, chave):
        o = next(iter(self._atuais(self.ids[:1])), None)
        return o[chave] if o else None

    def _texto(self, rotulo, chave, dica="", limpar=str.strip, mostrar=None):
        w = self._linha(rotulo, QLineEdit(), dica)
        ids = list(self.ids)
        ler = mostrar or (lambda: self._ler(chave) or "")

        def sinc():
            if not w.hasFocus():
                w.setText(ler())

        def feito():
            if w.isModified():
                w.setModified(False)
                v = self.vista
                v.aplicar(campos.mudar(v.aba.estado, ids, {chave: limpar(w.text())}))
        w.editingFinished.connect(feito)
        self._sinc.append(sinc)
        return w

    def _escolha(self, rotulo, itens: dict, ler, mudar, dica=""):
        w = self._linha(rotulo, QComboBox(), dica)
        w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for k, t in itens.items():
            w.addItem(t, k)

        def sinc():
            w.blockSignals(True)
            w.setCurrentIndex(max(0, w.findData(ler())))
            w.blockSignals(False)
        w.activated.connect(lambda _: mudar(w.currentData()))
        self._sinc.append(sinc)
        return w

    def _marca(self, texto, ler, mudar, dica=""):
        w = QCheckBox(texto)
        w.setAccessibleName(texto)
        w.setToolTip(dica)
        self.f.addWidget(w)

        def sinc():
            w.blockSignals(True)
            w.setChecked(bool(ler()))
            w.blockSignals(False)
        w.toggled.connect(mudar)
        self._sinc.append(sinc)
        return w

    def _numero(self, ler, mudar, a, b, casas, passo, nome, sufixo="", zero=""):
        w = QDoubleSpinBox()
        w.setRange(a, b)
        w.setDecimals(casas)
        w.setSingleStep(passo)
        w.setSuffix(sufixo)
        w.setSpecialValueText(zero)
        w.setKeyboardTracking(False)
        w.setAccessibleName(nome)
        w.setToolTip(nome)

        def sinc():
            v = ler()
            if v is not None and not w.hasFocus() or v is not None and abs(w.value() - v) > 10 ** -casas:
                w.blockSignals(True)
                w.setValue(v)
                w.blockSignals(False)
        w.valueChanged.connect(mudar)
        self._sinc.append(sinc)
        return w

    def _cor(self, rotulo, chave, opcional):
        b = QToolButton()
        b.setText(rotulo)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setAccessibleName(tr("Cor: {0}", rotulo))
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        if opcional:
            m.addAction(_amostra(""), tr("Nenhuma"), lambda: self._aplicar(**{chave: ""}))
        for c in CORES:
            m.addAction(_amostra(c), c, lambda c=c: self._aplicar(**{chave: c}))

        def outra():
            c = QColorDialog.getColor(QColor(self._ler(chave) or "#000000"), self, tr("Escolher cor"))
            if c.isValid():
                self._aplicar(**{chave: c.name()})
        m.addSeparator()
        m.addAction(tr("Outra cor…"), outra)
        b.setMenu(m)
        self._sinc.append(lambda: b.setIcon(_amostra(self._ler(chave) or "")))
        return b

    # ---- um campo só
    def _um(self, o):
        v, t = self.vista, o["tipo"]
        self.f.addWidget(self._titulo(campos.TIPOS[t]))
        opcao = t == "opcao"
        w = self.nome = self._linha(tr("Pergunta (nome do grupo)") if opcao else tr("Nome"), QLineEdit(),
                                    tr("Campos com o mesmo nome são iguais: o que for preenchido em um aparece em todos."))
        ids = [o["id"]]

        def sinc():
            if not w.hasFocus():
                w.setText(self._ler("nome") or "")

        def feito():
            if not w.isModified():
                return
            w.setModified(False)
            alvo = ids
            if opcao:  # o nome é da pergunta: vale para todas as respostas dela
                antes = next((x["nome"] for x in self._atuais(ids)), "")
                alvo = [x["id"] for _, x in campos.todos(v.aba.estado) if x["nome"] == antes]
            externos = set(v.nomes_usados()) - set(campos.nomes(v.aba.estado))
            if campos.limpar_nome(w.text()) in externos:
                v.aviso.emit(tr("Esse nome já é usado por um campo de outro programa neste PDF."))
                w.setText(self._ler("nome") or "")
                return
            e, erro = campos.renomear(v.aba.estado, alvo, w.text())
            if erro:
                v.aviso.emit(erro)
                w.setText(self._ler("nome") or "")
            else:
                v.aplicar(e)
        w.editingFinished.connect(feito)
        self._sinc.append(sinc)
        n = self._iguais(o)
        if opcao:
            self._texto(tr("Resposta deste botão"), "liga", tr("O que fica registrado quando este botão é marcado"))
            self._nota(trn(n, "{0} resposta nesta pergunta. Para somar outra, duplique com Ctrl+D.", "{0} respostas nesta pergunta. Para somar outra, duplique com Ctrl+D."))
        else:
            if n > 1:
                self._nota(trn(n - 1, "Igual a outro campo: o que preencher em um aparece em todos.", "Igual a outros {0} campos: o que preencher em um aparece em todos."))
            if t not in ("botao", "assina"):
                b = QPushButton(tr("Repetir em outro lugar"))
                b.setToolTip(tr("Cria um campo igual na página que está à vista. O conteúdo de um aparece no outro."))
                b.clicked.connect(v.repetir_campo)
                self.f.addWidget(b)
        if t in campos.DIGITAVEIS:
            self._digitavel(o)
        elif t == "caixa":
            self._marca(tr("Começa marcada"), lambda: self._ler("padrao"), lambda x: self._aplicar(padrao=x))
        elif opcao:
            self._marca(tr("Começa marcada"), lambda: self._ler("padrao") == self._ler("liga"),
                        lambda x: self._aplicar(padrao=self._ler("liga") if x else ""))
        elif t in ("lista", "multi"):
            self._opcoes(o)
        elif t == "botao":
            self._botao(o)
        else:
            self._nota(tr("Reserva o lugar para assinar com certificado digital (ICP-Brasil) em outro programa. "
                       "Para o gov.br, use a ferramenta Assinatura da barra principal."))
        if t not in ("assina",):
            self._texto(tr("Texto de ajuda"), "ajuda", tr("Aparece ao parar o mouse sobre o campo"))

    def _digitavel(self, o):
        t = o["tipo"]
        if t == "texto":
            def formato(f):
                self._aplicar(formato=f, **({"calc": None} if f not in ("numero", "moeda", "") else {}),
                              **({"auto": ""} if f != "data" else {}))
            self._escolha(tr("Formato"), campos.FORMATOS, lambda: self._ler("formato"), formato)
        autos = {"": tr("Não preencher sozinho")}
        if o["formato"] == "data":
            autos["hoje"] = tr("Data de hoje")
        if t == "texto" and o["formato"] in ("", "numero", "moeda"):
            autos["calc"] = tr("Cálculo com outros campos")
        if len(autos) > 1:
            def auto(a):
                k = {"auto": "hoje" if a == "hoje" else "", "calc": None}
                if a == "calc":
                    k["calc"] = o["calc"] or {"op": "SUM", "campos": []}
                    k["formato"] = o["formato"] or "numero"
                self._aplicar(**k)
            self._escolha(tr("Preenchimento automático"), autos,
                          lambda: "calc" if self._ler("calc") else self._ler("auto"), auto)
            if o["auto"] == "hoje":
                self._nota(tr("A data entra quando alguém começa a preencher. Ela continua podendo ser mudada."))
        if o["formato"] in ("numero", "moeda"):
            h = QHBoxLayout()
            r = QLabel(tr("Casas decimais"))
            r.setObjectName("fraco")
            h.addWidget(r, 1)
            h.addWidget(self._numero(lambda: self._ler("casas"), lambda x: self._aplicar(casas=int(x)), 0, 4, 0, 1, tr("Casas decimais")))
            self.f.addLayout(h)
        if o["calc"]:
            self._conta(o)
            return
        if t != "longo" and not o["auto"]:
            def limpar(x):
                return campos.normalizar(o, x)[0]
            self._texto(tr("Valor inicial"), "padrao", tr("Já aparece preenchido e pode ser mudado"), limpar,
                        lambda: campos.para_digitar({**o, "valor": self._ler("padrao") or ""}))
        if not o["formato"]:
            h = QHBoxLayout()
            r = QLabel(tr("Limite de caracteres"))
            r.setObjectName("fraco")
            h.addWidget(r, 1)
            h.addWidget(self._numero(lambda: self._ler("max"), lambda x: self._aplicar(max=int(x)), 0, 9999, 0, 1,
                                     tr("Limite de caracteres"), zero=tr("sem limite")))
            self.f.addLayout(h)

    def _conta(self, o):
        def mudar(**k):
            self._aplicar(calc={**(self._ler("calc") or {"op": "SUM", "campos": []}), **k})
        self._escolha(tr("Conta"), campos.CONTAS, lambda: (self._ler("calc") or {}).get("op"), lambda x: mudar(op=x))
        r = QLabel(tr("Campos que entram na conta"))
        r.setObjectName("fraco")
        self.f.addWidget(r)
        todos = {x["nome"]: x for _, x in campos.todos(self.vista.aba.estado)}
        nomes = [n for n, x in todos.items() if x["tipo"] in ("texto", "lista") and n != o["nome"]
                 and x["formato"] in ("", "numero", "moeda")]
        if not nomes:
            self._nota(tr("Crie antes os campos com os números."))
            return
        l = QListWidget()
        l.setAccessibleName(tr("Campos que entram na conta"))
        for n in nomes:
            i = QListWidgetItem(n)
            i.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            i.setCheckState(Qt.Checked if n in o["calc"]["campos"] else Qt.Unchecked)
            l.addItem(i)
        l.setFixedHeight(min(150, 26 * len(nomes) + 8))
        l.itemChanged.connect(lambda _: mudar(campos=[l.item(k).text() for k in range(l.count())
                                                      if l.item(k).checkState() == Qt.Checked]))
        self.f.addWidget(l)
        self._nota(tr("O resultado se atualiza sozinho e não pode ser digitado."))

    def _opcoes(self, o):
        w = self._linha(tr("Itens, um por linha"), TextoLongo(), tr("Mude a ordem das linhas para mudar a ordem dos itens"))
        w.setFixedHeight(110)
        ids = [o["id"]]

        def sinc():
            t = "\n".join(self._ler("opcoes") or [])
            if not w.hasFocus() and w.toPlainText() != t:
                w.setPlainText(t)

        def feito(ordenar=False):
            itens = list(dict.fromkeys(x.strip() for x in w.toPlainText().splitlines() if x.strip()))
            if ordenar:
                itens.sort(key=lambda x: campos.estado_pdf(x).lower())
            e = self.vista.aba.estado
            self.vista.aplicar(campos.mudar(e, ids, {"opcoes": itens}))
        w.terminou.connect(feito)
        self._sinc.append(sinc)
        b = QPushButton(tr("Pôr em ordem alfabética"))
        b.clicked.connect(lambda: feito(True))
        self.f.addWidget(b)
        if o["tipo"] == "lista":
            self._escolha(tr("Valor inicial"), {"": tr("Nenhum"), **{x: x for x in o["opcoes"]}},
                          lambda: self._ler("padrao"), lambda x: self._aplicar(padrao=x))

    def _botao(self, o):
        self._texto(tr("Texto do botão"), "rotulo")
        self._escolha(tr("Ao clicar"), campos.ACOES, lambda: self._ler("acao"), lambda x: self._aplicar(acao=x))
        if o["acao"] == "link":
            def endereco(t):
                t = t.strip()
                return t if not t or "://" in t or t.startswith("mailto:") else "https://" + t
            self._texto(tr("Endereço"), "link", limpar=endereco)

    # ---- o que vale para um ou vários
    def _regras(self, tipos):
        if tipos & {"botao", "assina"} or any(o["calc"] for o in self._atuais(self.ids)):
            return
        self._secao(tr("Regras"))
        self._marca(tr("Obrigatório"), lambda: self._ler("obrig"), lambda x: self._aplicar(obrig=x),
                    tr("Fica com contorno vermelho enquanto estiver vazio"))
        self._marca(tr("Somente leitura"), lambda: self._ler("leitura"), lambda x: self._aplicar(leitura=x),
                    tr("Mostra o valor inicial e não pode ser mudado"))

    def _aparencia(self, tipos):
        self._secao(tr("Aparência"))
        if not tipos & campos.MARCAVEIS and "assina" not in tipos:
            w = QComboBox()
            w.addItems(campos.FONTES)
            w.setAccessibleName(tr("Fonte"))
            w.activated.connect(lambda _: self._aplicar(fonte=w.currentText()))
            self._sinc.append(lambda: w.setCurrentText(self._ler("fonte") or ""))
            tam = self._numero(lambda: self._ler("tam"), lambda x: self._aplicar(tam=round(x, 1)), 0, 72, 1, 1,
                               tr("Tamanho da letra"), " pt", tr("Ajustar"))
            tam.setToolTip(tr("Tamanho da letra. “Ajustar” escolhe o maior que couber no campo."))
            h = QHBoxLayout()
            h.addWidget(w, 1)
            h.addWidget(tam)
            self.f.addLayout(h)
            h = QHBoxLayout()
            h.setSpacing(2)
            for ic, k, dica in (("al_esq", "esq", tr("Alinhar à esquerda")), ("al_centro", "centro", tr("Centralizar")),
                                ("al_dir", "dir", tr("Alinhar à direita"))):
                b = self._alterna(ic, dica)
                b.clicked.connect(lambda _=False, k=k: self._aplicar(alinhar=k))
                self._sinc.append(lambda b=b, k=k: b.setChecked(self._ler("alinhar") == k))
                h.addWidget(b)
            b = self._alterna("negrito", tr("Negrito"))
            b.clicked.connect(lambda x: self._aplicar(negrito=x))
            self._sinc.append(lambda: b.setChecked(bool(self._ler("negrito"))))
            h.addSpacing(8)
            h.addWidget(b)
            h.addStretch()
            self.f.addLayout(h)
        if tipos == {"caixa"}:
            self._escolha(tr("Marca"), {"visto": tr("Visto"), "xis": tr("Xis")}, lambda: self._ler("marca"), lambda x: self._aplicar(marca=x))
        h = QHBoxLayout()
        h.setSpacing(2)
        for r, k, op in ((tr("Letra"), "cor", False), (tr("Fundo"), "fundo", True), (tr("Borda"), "traco", True)):
            h.addWidget(self._cor(r, k, op))
        h.addStretch()
        self.f.addLayout(h)

    @staticmethod
    def _alterna(ic, dica):
        b = QToolButton()
        b.setIcon(tema.icone(ic))
        b.setIconSize(QSize(18, 18))
        b.setCheckable(True)
        b.setProperty("quieto", True)
        b.setToolTip(dica)
        b.setAccessibleName(dica)
        return b

    def _onde(self, objs):
        self._secao(tr("Quando aparece"))
        self._escolha(tr("Tela e impressão"), campos.IMPRESSAO, lambda: self._ler("imprimir"), lambda x: self._aplicar(imprimir=x),
                      tr("“Só na tela” faz o campo sumir ao imprimir"))
        meus = {o["nome"] for o in objs}
        donos = {x["nome"]: x for _, x in campos.todos(self.vista.aba.estado)
                 if x["nome"] not in meus and x["tipo"] not in ("botao", "assina", "multi")}
        atual = objs[0]["cond"]
        if not donos:
            return

        def dono(n):
            x = donos.get(n)
            self._aplicar(cond=None if not x else {"campo": n, "valor": ""})
        self._escolha(tr("Mostrar só conforme a resposta de"), {"": tr("Sempre mostrar"), **{n: n for n in donos}},
                      lambda: (self._ler("cond") or {}).get("campo", ""), dono)
        x = donos.get(atual["campo"]) if atual else None
        if not x:
            return

        def valor(t):
            self._aplicar(cond={**(self._ler("cond") or atual), "valor": t})

        def ler():
            return (self._ler("cond") or {}).get("valor", "")
        if x["tipo"] == "caixa":
            self._escolha(tr("Quando ela estiver"), {"": tr("Marcada"), "nao": tr("Desmarcada")}, ler, valor)
        elif x["tipo"] == "opcao":
            respostas = [y["liga"] for _, y in campos.todos(self.vista.aba.estado) if y["nome"] == x["nome"]]
            self._escolha(tr("Quando a resposta for"), {"": tr("Qualquer uma"), **{y: y for y in respostas}}, ler, valor)
        elif x["tipo"] == "lista":
            self._escolha(tr("Quando a resposta for"), {"": tr("Qualquer uma"), **{y: y for y in x["opcoes"]}}, ler, valor)
        else:
            w = self._linha(tr("Quando a resposta for"), QLineEdit(), tr("Deixe vazio para “qualquer resposta”"))
            w.setPlaceholderText(tr("Qualquer uma"))
            self._sinc.append(lambda: w.hasFocus() or w.setText(ler()))
            w.editingFinished.connect(lambda: w.isModified() and valor(w.text().strip()))

    def _medidas(self, objs):
        self._secao(tr("Tamanho"))

        def mudar(chave, x):
            v = self.vista
            v.aplicar(campos.mudar(v.aba.estado, self.ids, {chave: x * CM}))
        h = QHBoxLayout()
        for chave, nome in (("w", tr("Largura")), ("h", tr("Altura"))):
            h.addWidget(self._numero(lambda c=chave: (self._ler(c) or 0) / CM, lambda x, c=chave: mudar(c, x),
                                     .2, 60, 2, .1, nome, " cm"))
            if chave == "w":
                h.addWidget(QLabel("×"))
        h.addStretch()
        self.f.addLayout(h)
