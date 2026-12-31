"""Janelas de senha, compactação, numeração e marca-d'água."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QProcess, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QRadioButton, QSlider, QSpinBox, QVBoxLayout)

from . import AUTOR, CODIGO, VERSAO, fixos, tema
from .idioma import ATUAL, tr
from .local import RAIZ, proprio
from .modelo import novo_id
from .pdfio import compor
from .pecas import Dialogo


def _texto(t, nome="dica") -> QLabel:
    r = QLabel(t)
    r.setTextFormat(Qt.PlainText)
    r.setObjectName(nome)
    r.setWordWrap(True)
    return r


def _justa(d):
    """Altura certa para o texto que está na janela, sem mudar a largura: o Qt reserva espaço demais para texto que quebra."""
    d.layout().activate()
    d.resize(d.width(), d.layout().totalHeightForWidth(d.width()))


def _botoes(d, *itens):
    """Linha de botões; o último é o principal."""
    h = QHBoxLayout()
    h.addStretch()
    saida = []
    for k, (t, fn) in enumerate(itens):
        b = QPushButton(t)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False, fn=fn: fn())
        if k == len(itens) - 1:
            b.setObjectName("principal")
            b.setDefault(True)
        h.addWidget(b)
        saida.append(b)
    d.layout().addLayout(h)
    return saida


class DialogoSobre(Dialogo):
    """Versão, autoria e licença, como a AGPL pede."""

    def __init__(self, pai=None, atualizador=None):
        super().__init__(pai)
        self.setWindowTitle(tr("Sobre o {0}", tema.NOME))
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        v.addWidget(_texto(f"{tema.NOME} {VERSAO}", "titulo"))
        v.addWidget(_texto(tr("Leitor e editor de PDF, gratuito e de código aberto."), ""))
        v.addWidget(_texto(tr("© 2026 {0}. Você pode usar, copiar, modificar e redistribuir o {1} nos termos da licença GNU AGPL 3. "
                           "Ele é oferecido sem nenhuma garantia.", AUTOR, tema.NOME), ""))
        v.addWidget(_texto(tr("O nome {0} e o desenho do cachorro são reservados.", tema.NOME)))
        if atualizador:
            avisar = QCheckBox(tr("Avisar quando houver uma versão nova"))
            avisar.setToolTip(tr("Uma consulta por dia ao site do projeto. Nada seu é enviado."))
            avisar.setChecked(atualizador.cfg["avisar_versao"])
            avisar.toggled.connect(lambda s: (atualizador.cfg.update(avisar_versao=s), atualizador.sessao.salvar_config()))
            v.addWidget(avisar)
            h = QHBoxLayout()
            self.b_buscar, self.situacao = QPushButton(tr("Buscar agora")), _texto("")
            self.b_buscar.setAutoDefault(False)
            h.addWidget(self.b_buscar)
            h.addWidget(self.situacao, 1)
            v.addLayout(h)
            self.b_buscar.clicked.connect(lambda: self._buscar(atualizador))
            atualizador.respondeu.connect(self._respondeu)
        itens = [(tr("Ver as licenças"), lambda: self._abrir(QUrl.fromLocalFile(str(self.licencas()))))]
        if CODIGO:
            itens.append((tr("Ver o código-fonte"), lambda: self._abrir(QUrl(CODIGO))))
        _botoes(self, *itens, (tr("Fechar"), self.accept))

    def _buscar(self, atualizador):
        self.b_buscar.setEnabled(False)
        self.situacao.setText(tr("Consultando…"))
        atualizador.consultar()

    def _respondeu(self, r):
        self.b_buscar.setEnabled(True)
        self.situacao.setText(r if isinstance(r, str) else tr("A versão {0} está disponível. Feche esta janela e clique em Atualizar, no alto.", r.numero) if r else
                              tr("Você já tem a versão mais nova."))

    @staticmethod
    def licencas():
        return RAIZ / "licencas"

    @staticmethod
    def _abrir(url):
        QDesktopServices.openUrl(url)


class DialogoSenha(Dialogo):
    """`como` depois de aceitar: "copia" ou "aqui"; `senha`: a nova, ou "" para retirar."""

    def __init__(self, protegido: bool, tem_arquivo: bool, pai=None):
        super().__init__(pai)
        self.setWindowTitle(tr("Proteger com senha"))
        self.setMinimumWidth(460)
        self.como, self.senha = "", ""
        v = QVBoxLayout(self)
        v.setSpacing(10)
        v.addWidget(_texto(tr("Este PDF já tem senha. Digite outra para trocar, ou retire a proteção.") if protegido else
                           tr("O PDF só abre com a senha, aqui ou em qualquer outro leitor."), ""))
        f = QFormLayout()
        self.um, self.dois = QLineEdit(), QLineEdit()
        for c in (self.um, self.dois):
            c.setEchoMode(QLineEdit.Password)
            c.setMaxLength(40)
            c.textChanged.connect(self._conferir)
        f.addRow(tr("Senha"), self.um)
        f.addRow(tr("Repita a senha"), self.dois)
        v.addLayout(f)
        ver = QCheckBox(tr("Mostrar a senha"))
        ver.toggled.connect(lambda s: [c.setEchoMode(QLineEdit.Normal if s else QLineEdit.Password) for c in (self.um, self.dois)])
        v.addWidget(ver)
        self.aviso = _texto("", "aviso")
        v.addWidget(self.aviso)
        v.addWidget(_texto(tr("Guarde bem a senha: se você a esquecer, não há como abrir o arquivo.")))
        itens = [(tr("Cancelar"), self.reject)]
        if protegido:
            itens.append((tr("Retirar a senha"), self._retirar))
        if tem_arquivo:
            itens.append((tr("Proteger este arquivo"), lambda: self._aceitar("aqui")))
        itens.append((tr("Salvar uma cópia protegida…"), lambda: self._aceitar("copia")))
        bs = _botoes(self, *itens)
        self.acoes = bs[2 if protegido else 1:]
        self._conferir()
        self.um.setFocus()

    def _conferir(self):
        a, b = self.um.text(), self.dois.text()
        diferente = bool(b) and a != b
        self.aviso.setText(tr("As senhas estão diferentes.") if diferente else
                           tr("Senha curta é fácil de descobrir. Prefira 8 caracteres ou mais.") if 0 < len(a) < 8 else "")
        for x in self.acoes:
            x.setEnabled(bool(a) and a == b)

    def _aceitar(self, como):
        self.como, self.senha = como, self.um.text()
        self.accept()

    def _retirar(self):
        self.como, self.senha = "aqui", ""
        self.accept()


def tamanho(n: int) -> str:
    mb = f"{n / 1e6:.1f}"
    return tr("{0} MB", mb if ATUAL == "en" else mb.replace(".", ",")) if n >= 1e6 else tr("{0} KB", max(1, round(n / 1e3)))


class DialogoCompactar(Dialogo):
    """Compacta uma cópia e mostra o ganho antes de a pessoa decidir salvar. `feito`: arquivo pronto."""

    def __init__(self, aba, pai=None):
        super().__init__(pai)
        self.aba, self.feito, self._proc = aba, None, None
        self.setWindowTitle(tr("Compactar"))
        self.setMinimumWidth(480)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        v.addWidget(_texto(tr("Gera uma cópia menor. O PDF aberto não muda."), ""))
        if aba.assinado:
            v.addWidget(_texto(tr("Este PDF tem assinatura digital. Na cópia compacta, ela perde a validade; guarde também o original."), "aviso"))
        self.niveis = {}
        for k, t in (("leve", tr("Leve: imagens quase iguais, boas para imprimir (220 dpi)")),
                     ("media", tr("Média: boa leitura na tela (150 dpi)")),
                     ("forte", tr("Forte: para enviar por e-mail; as imagens perdem detalhe (100 dpi)"))):
            b = self.niveis[k] = QRadioButton(t)
            v.addWidget(b)
        self.niveis["media"].setChecked(True)
        self.barra = QProgressBar()
        self.barra.setRange(0, 0)
        self.barra.setTextVisible(False)
        self.barra.hide()
        v.addWidget(self.barra)
        self.recado = _texto("", "")
        v.addWidget(self.recado)
        self.b_nao, self.b_ir = _botoes(self, (tr("Cancelar"), self.reject), (tr("Compactar"), self._ir))
        n = novo_id()
        self.entrada, self.saida = aba.pasta / f"~{n}.pdf", aba.pasta / f"~{n}c.pdf"
        self.finished.connect(lambda r: self._limpar(r))

    def _ir(self):
        if self.feito:
            self.accept()
            return
        self.b_ir.setEnabled(False)
        self.barra.show()
        self.recado.setText(tr("Compactando…"))
        QTimer.singleShot(0, self._comecar)

    def _comecar(self):
        a = self.aba
        try:
            a.acervo.gravar(a.estado, self.entrada, a.imagens)
        except Exception as e:
            self._parou(tr("Não foi possível preparar a cópia.\n{0}", e))
            return
        nivel = next(k for k, b in self.niveis.items() if b.isChecked())
        p = self._proc = QProcess(self)
        p.setWorkingDirectory(str(RAIZ))
        p.finished.connect(self._fim)
        p.errorOccurred.connect(lambda e: e == QProcess.FailedToStart and self._parou(tr("Não foi possível iniciar a compactação.")))
        p.start(*proprio("--compactar", str(self.entrada), str(self.saida), nivel))
        p.write((a.acervo.senhas.get("base") or "").encode("utf-8"))
        p.closeWriteChannel()

    def _fim(self, codigo, situacao):
        if not self.isVisible():
            return
        if codigo or situacao != QProcess.NormalExit or not self.saida.exists():
            self._parou(tr("Não foi possível compactar este PDF."))
            return
        antes, depois = self.entrada.stat().st_size, self.saida.stat().st_size
        if depois > antes * .97:
            self._parou(tr("Este PDF já está compacto: a cópia ficaria praticamente do mesmo tamanho."))
            return
        self.barra.hide()
        self.recado.setText(tr("De {0} para {1}: {2}% menor.", tamanho(antes), tamanho(depois), round(100 - depois / antes * 100)))
        self.feito = self.saida
        self.b_ir.setText(tr("Salvar a cópia…"))
        self.b_ir.setEnabled(True)
        for b in self.niveis.values():
            b.toggled.connect(self._outro)

    def _outro(self):
        """Mudou o nível depois de pronto: precisa compactar de novo."""
        self.feito = None
        self.recado.setText("")
        self.b_ir.setText(tr("Compactar"))

    def _parou(self, t):
        self.barra.hide()
        self.recado.setText(t)
        self.b_ir.setEnabled(True)

    def _limpar(self, r):
        if self._proc and self._proc.state() != QProcess.NotRunning:
            self._proc.kill()
            self._proc.waitForFinished(3000)
        self.entrada.unlink(missing_ok=True)
        if r != QDialog.Accepted:
            self.saida.unlink(missing_ok=True)


class _DialogoFixo(Dialogo):
    """Base de numeração e marca-d'água: ajustes à esquerda, a página à direita."""
    chave, padrao = "", {}

    def __init__(self, aba, atual: int, pai=None):
        super().__init__(pai)
        self.aba, self.atual = aba, atual
        self.v = {**self.padrao, **aba.estado.fixos.get(self.chave, {})}
        if "da" in self.v:  # a página em que a numeração começava pode ter sido excluída
            self.v["da"] = min(self.v["da"], len(aba.estado.pags))
        self.fixos = dict(aba.estado.fixos)
        QVBoxLayout(self)
        h = QHBoxLayout()
        h.setSpacing(18)
        self.layout().addLayout(h)
        esq = QVBoxLayout()
        self.f = QFormLayout()
        esq.addLayout(self.f)
        self.aviso = _texto("", "aviso")
        esq.addWidget(self.aviso)
        esq.addStretch()
        h.addLayout(esq, 1)
        self.previa = QLabel()
        self.previa.setFixedSize(300, 380)
        self.previa.setAlignment(Qt.AlignCenter)
        h.addWidget(self.previa)
        self._espera = QTimer(self, singleShot=True, interval=60)
        self._espera.timeout.connect(self._mostrar)
        self._campos()
        itens = [(tr("Cancelar"), self.reject), (tr("Aplicar"), self._aplicar)]
        if self.chave in aba.estado.fixos:
            itens.insert(1, (tr("Retirar"), self._retirar))
        self.b_ok = _botoes(self, *itens)[-1]
        self._mostrar()

    def _mudou(self, **k):
        self.v.update(k)
        self._espera.start()

    def _conferir(self) -> str:
        return ""

    def _mostrar(self):
        erro = self._conferir()
        self.aviso.setText(erro)
        self.b_ok.setEnabled(not erro)
        if erro:
            return
        a, k = self.aba, self.devicePixelRatioF()
        i = max(self.atual, self.v.get("da", 1) - 1)
        w, h = a.estado.pags[i].tam
        z = min(296 / w, 376 / h)
        img = compor(a.acervo, replace(a.estado, fixos={**self.fixos, self.chave: self.v}), i, z * k, a.imagens, "tela")
        p = QPainter(img)
        p.setPen(QColor(tema.C["borda"]))
        p.drawRect(img.rect().adjusted(0, 0, -1, -1))
        p.end()
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(k)
        self.previa.setPixmap(pm)

    def _cor(self):
        b = QPushButton()
        b.setAutoDefault(False)

        def pinta():
            b.setStyleSheet(f"background: {self.v['cor']}; min-width: 40px; max-width: 40px; border: 1px solid {tema.C['fraco']};")
        pinta()

        def escolher():
            c = QColorDialog.getColor(QColor(self.v["cor"]), self, tr("Cor"))
            if c.isValid():
                self._mudou(cor=c.name())
                pinta()
        b.clicked.connect(lambda _=False: escolher())
        b.setAccessibleName(tr("Cor"))
        self.f.addRow(tr("Cor"), b)

    def _combo(self, rotulo, itens, chave):
        c = QComboBox()
        for t, x in itens:
            c.addItem(t, x)
        c.setCurrentIndex(max(0, c.findData(self.v[chave])))
        c.currentIndexChanged.connect(lambda _: self._mudou(**{chave: c.currentData()}))
        self.f.addRow(rotulo, c)
        return c

    def _numero(self, rotulo, chave, a, b, sufixo="", casas=0):
        s = QDoubleSpinBox() if casas else QSpinBox()
        s.setRange(a, b)
        s.setSuffix(sufixo)
        if casas:
            s.setDecimals(casas)
            s.setSingleStep(.5)
        s.setValue(self.v[chave])
        s.valueChanged.connect(lambda x: self._mudou(**{chave: x}))
        self.f.addRow(rotulo, s)
        return s

    def _aplicar(self):
        if self._conferir():
            return
        self.fixos[self.chave] = self.v
        self.accept()

    def _retirar(self):
        self.fixos.pop(self.chave, None)
        self.accept()


class DialogoNumeros(_DialogoFixo):
    chave, padrao = "num", fixos.NUM

    def _campos(self):
        self.setWindowTitle(tr("Numerar páginas"))
        self._combo(tr("Formato"), fixos.FORMATOS, "formato")
        self._combo(tr("Lugar"), fixos.POSICOES, "pos")
        self._numero(tr("Começar na página"), "da", 1, len(self.aba.estado.pags))
        self._numero(tr("Primeiro número"), "primeiro", 1, 99999)
        self._numero(tr("Tamanho da letra"), "tam", 6, 36, " pt", 1)
        self._cor()
        self.f.addRow(_texto(tr("Para pular a capa, comece na página 2. A numeração se ajusta sozinha quando você insere, "
                             "move ou exclui páginas.")))


class DialogoMarca(_DialogoFixo):
    chave, padrao = "marca", fixos.MARCA

    def _campos(self):
        self.setWindowTitle(tr("Marca-d'água"))
        self.texto = QComboBox()
        self.texto.setEditable(True)
        self.texto.addItems([tr("RASCUNHO"), tr("CONFIDENCIAL"), tr("CÓPIA"), tr("NÃO DISTRIBUIR")])
        self.texto.setCurrentText(self.v["texto"])
        self.texto.lineEdit().setMaxLength(60)
        self.texto.currentTextChanged.connect(lambda t: self._mudou(texto=t))
        self.f.addRow(tr("Texto"), self.texto)
        s = QSlider(Qt.Horizontal)
        s.setRange(5, 60)
        s.setValue(round(self.v["opac"] * 100))
        s.setAccessibleName(tr("Intensidade"))
        s.valueChanged.connect(lambda x: self._mudou(opac=x / 100))
        self.f.addRow(tr("Intensidade"), s)
        g = QCheckBox(tr("Inclinar na diagonal"))
        g.setChecked(self.v["giro"])
        g.toggled.connect(lambda x: self._mudou(giro=x))
        self.f.addRow("", g)
        self._cor()
        self.f.addRow(_texto(tr("Aparece em todas as páginas, na tela, na impressão e no PDF. Outra pessoa pode "
                             "retirá-la com um editor de PDF.")))

    def _conferir(self):
        t = self.v["texto"]
        return tr("Escreva o texto da marca.") if not t.strip() else "" if fixos.aceita(t) else \
            tr("Há um símbolo que a letra da marca não tem. Use letras, números e pontuação comuns.")
