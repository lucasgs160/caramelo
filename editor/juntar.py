"""Juntar PDFs e imagens em um PDF novo: a janela em que se ordenam os arquivos e a montagem."""
from __future__ import annotations

import os
import shutil
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QListWidget, QListWidgetItem, QMessageBox, QProgressBar,
                               QPushButton, QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout)

from . import tema
from .dialogos import _texto
from .idioma import tr, trn
from .imagens_pdf import criar_pdf, em_ordem, fora_do_pdf, ler_foto, _paginas as quadros
from .modelo import novo_id
from .pecas import Dialogo, sem_formato
from .pedidos import IMAGENS
from .pdfio import LOCK, PdfInvalido, SenhaNecessaria, abrir_doc
from .sessao import Aba
from .tardio import pymupdf

FILTRO = tr("PDFs e imagens") + f" (*.pdf {' '.join('*' + x for x in IMAGENS)})"


@dataclass(eq=False)
class Peca:
    """Um dos arquivos. `paginas` é 0 se ele tem senha: só com ela dá para contar."""
    caminho: Path
    paginas: int = 0
    senha: bool = False
    assinado: bool = False
    fotos: list = field(default_factory=list)


def _motivo(e) -> str:
    if isinstance(e, PdfInvalido) or type(e) is ValueError:
        return str(e)
    if isinstance(e, OSError):
        return tr("Não foi possível ler o arquivo.\n{0}", e.strerror or e).replace("\n", " ")
    return tr("O arquivo não é um PDF válido ou está danificado.")


def _assinado(d) -> bool:
    """Um campo de assinatura ainda vazio não conta."""
    return d.get_sigflags() > 0 and any(w.is_signed for p in d for w in p.widgets([pymupdf.PDF_WIDGET_TYPE_SIGNATURE]))


def ler(caminho) -> Peca:
    caminho = Path(caminho)
    if caminho.suffix.lower() != ".pdf":
        n = quadros(caminho)
        fotos = [ler_foto(caminho, k, n) for k in range(n)]
        return Peca(caminho, len(fotos), fotos=fotos)
    with LOCK:
        try:
            d = abrir_doc(caminho)
        except SenhaNecessaria:
            return Peca(caminho, senha=True)
        try:
            return Peca(caminho, d.page_count, assinado=_assinado(d))
        finally:
            d.close()


class Leitura(QThread):
    leu = Signal(object)
    falhou = Signal(str, str)

    def __init__(self, pai):
        super().__init__(pai)
        self.fila = deque()

    def run(self):
        while self.fila and not self.isInterruptionRequested():
            c = self.fila[0]
            try:
                self.leu.emit(ler(c))
            except Exception as e:
                self.falhou.emit(Path(c).name, _motivo(e))
            self.fila.popleft()


class Montagem:
    """O PDF novo, arquivo por arquivo. O primeiro dá a base; nenhum dos originais é alterado."""

    def __init__(self, raiz: Path):
        self.raiz, self.aba, self.pags, self.favoritos, self.falas = Path(raiz), None, [], {}, {}

    def por(self, peca: Peca, senha=None):
        """SenhaNecessaria se ela faltar ou estiver errada."""
        caminho, provisorio = peca.caminho, None
        try:
            if peca.fotos or senha is not None and not self.aba:
                self.raiz.mkdir(parents=True, exist_ok=True)
                provisorio = self.raiz / f"~{novo_id()}.pdf"
                if peca.fotos:
                    if fora := criar_pdf(peca.fotos, provisorio):
                        raise ValueError(fora[0][1])
                else:
                    self._sem_senha(caminho, provisorio, senha)
                    senha = None
                caminho = provisorio
            if self.aba:
                novas = self.aba.inserir_pdf(caminho, senha)
                self.aba.nomes[novas[0].src] = peca.caminho.name
                self.favoritos.update(self.aba.acervo.favoritos(novas))
                self.falas.update(self.aba.acervo.falas(novas))
                self.pags += novas
            else:
                self.aba = Aba.nova(self.raiz, caminho, senha)
                self.pags = list(self.aba.estado.pags)
                self.primeiro = peca.caminho
        finally:
            if provisorio:
                provisorio.unlink(missing_ok=True)

    @staticmethod
    def _sem_senha(caminho, destino, senha):
        """A senha do primeiro não passa para o PDF novo, assim como as dos outros."""
        with LOCK:
            d = abrir_doc(caminho, senha)
            try:
                d.save(str(destino), encryption=pymupdf.PDF_ENCRYPT_NONE)
            finally:
                d.close()

    def pronta(self) -> Aba:
        from .sessao import Historico
        a, e = self.aba, self.aba.estado
        a.desvincular()
        a.nome = f"{self.primeiro.stem} ({tr('juntado')}).pdf"
        a.lugar = self.primeiro.parent
        e = replace(e.com_pags(self.pags), favoritos={**e.favoritos, **self.favoritos}, falas={**e.falas, **self.falas})
        a.hist = Historico(e, salvo=False)  # não há o que desfazer: o PDF novo começa assim
        a._intacto = None  # salvar não pode copiar só o primeiro, como faz com um PDF que ninguém mudou
        a.acervo.sincronizar(e)
        a.persistir()
        self.aba = None
        return a

    def desistir(self):
        if self.aba:
            self.aba.fechar(True)
            self.aba = None


class PintorPeca(QStyledItemDelegate):
    """O nome, à esquerda, e quantas páginas entram, à direita."""

    def sizeHint(self, op, idx):
        return QSize(200, op.fontMetrics.lineSpacing() + 14)

    def paint(self, p, op, idx):
        x, r = idx.data(Qt.UserRole), op.rect.adjusted(3, 1, -3, -1)
        p.save()
        if op.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tema.C["marcado" if op.state & QStyle.State_Selected else "passa"]))
            p.setRenderHint(p.RenderHint.Antialiasing)
            p.drawRoundedRect(r, 5, 5)
        r = r.adjusted(9, 0, -9, 0)
        p.setFont(op.font)
        t = quantas(x)
        larg = op.fontMetrics.horizontalAdvance(t)
        p.setPen(QColor(tema.C["fraco"]))
        p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, t)
        p.setPen(QColor(tema.C["texto"]))
        r.setWidth(r.width() - larg - 16)
        p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, op.fontMetrics.elidedText(idx.data(), Qt.ElideMiddle, r.width()))
        p.restore()


def quantas(x: Peca) -> str:
    return tr("com senha") if x.senha else trn(x.paginas, "{0} página", "{0} páginas")


class DialogoJuntar(Dialogo):
    """Depois de aceita, `aba` é o PDF novo, ainda sem salvar. `pedir_senha(nome, errou)` devolve a senha ou None."""

    def __init__(self, caminhos, raiz: Path, pedir_senha, pai=None):
        super().__init__(pai)
        self.raiz, self.pedir_senha, self.aba, self.montagem = Path(raiz), pedir_senha, None, None
        self.setWindowTitle(tr("Juntar em um PDF"))
        v = QVBoxLayout(self)
        v.setSpacing(10)
        v.addWidget(_texto(tr("Os arquivos entram na ordem da lista. O PDF novo abre no Caramelo, para você conferir e salvar. Os originais não mudam."), ""))
        self.lista = QListWidget()
        self.lista.setAccessibleName(tr("Arquivos a juntar"))
        self.lista.setItemDelegate(PintorPeca(self.lista))
        self.lista.setMouseTracking(True)
        self.lista.setSelectionMode(QAbstractItemView.SingleSelection)
        self.lista.setDragDropMode(QAbstractItemView.InternalMove)
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        v.addWidget(self.lista, 1)
        h = QHBoxLayout()
        h.setSpacing(4)
        self.acoes = []
        for ic, dica, seq, fn in (("anterior", tr("Mover para cima (Alt+↑)"), "Alt+Up", lambda: self._mover(-1)),
                                  ("proximo", tr("Mover para baixo (Alt+↓)"), "Alt+Down", lambda: self._mover(1)),
                                  ("lixeira", tr("Retirar da lista (Delete)"), "Delete", self._retirar)):
            b = QToolButton()
            b.setIcon(tema.icone(ic))
            b.setIconSize(QSize(20, 20))
            b.setToolTip(dica)
            b.setAccessibleName(dica.split(" (")[0])
            b.clicked.connect(lambda _=False, fn=fn: fn())
            tema.atalho(self.lista, seq, fn).setContext(Qt.WidgetShortcut)
            h.addWidget(b)
            self.acoes.append(b)
        h.addStretch()
        self.total = _texto("")
        self.total.setWordWrap(False)
        h.addWidget(self.total)
        v.addLayout(h)
        self.aviso, self.nota = _texto("", "aviso"), _texto("")
        v.addWidget(self.aviso)
        v.addWidget(self.nota)
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.setFixedHeight(8)
        v.addWidget(self.barra)
        h = QHBoxLayout()
        self.b_mais, self.b_nao, self.b_ir = QPushButton(tema.icone("mais"), tr("Adicionar arquivos")), QPushButton(tr("Cancelar")), QPushButton(tr("Juntar"))
        for b, fn in ((self.b_mais, self._escolher), (self.b_nao, self.reject), (self.b_ir, self._juntar)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            h.addWidget(b)
        h.insertStretch(1)
        self.b_ir.setObjectName("principal")
        self.b_ir.setDefault(True)
        v.addLayout(h)
        self.fora, self.lendo, self.arrumada = [], False, False  # `arrumada`: a pessoa já deu a sua ordem
        self.leitura = Leitura(self)
        self.leitura.leu.connect(self._leu)
        self.leitura.falhou.connect(self._ficou_fora)
        self.leitura.finished.connect(self._leu_tudo)
        self.lista.itemSelectionChanged.connect(self._situar)
        self.lista.model().rowsMoved.connect(self._arrumou)
        self.resize(560, 460)
        self.adicionar(em_ordem(caminhos))
        self.lista.setFocus()

    # ------------------------------------------------------------ a lista
    def pecas(self) -> list[Peca]:
        return [self.lista.item(k).data(Qt.UserRole) for k in range(self.lista.count())]

    def recebe(self) -> bool:
        """Outros arquivos pedidos agora podem entrar nesta lista?"""
        return self.isVisible() and not self.montagem

    def faltam(self, caminhos) -> list:
        """Os que ainda não estão na lista nem a caminho dela."""
        ja = {os.path.normcase(x.caminho) for x in self.pecas()} | {os.path.normcase(c) for c in self.leitura.fila}
        return [c for c in caminhos if os.path.normcase(c) not in ja]

    def _escolher(self):
        ps = self.pecas()
        nomes, _ = QFileDialog.getOpenFileNames(self, tr("Adicionar arquivos"), str(ps[-1].caminho.parent) if ps else "", FILTRO)
        self.arrumada = self.arrumada or bool(nomes)  # os que ela escolhe agora vão para o fim
        self.adicionar(em_ordem(nomes))

    def adicionar(self, caminhos):
        if self.montagem or not caminhos:
            self._situar()
            return
        if not self.lendo:
            self.fora = []
        self.leitura.fila.extend(caminhos)
        if not self.lendo:
            self.lendo = True
            self.leitura.start()
        self._situar()

    def _leu(self, x: Peca):
        i = QListWidgetItem(x.caminho.name)
        i.setData(Qt.UserRole, x)
        i.setData(Qt.AccessibleTextRole, f"{x.caminho.name}, {quantas(x)}")
        i.setToolTip(sem_formato(str(x.caminho)))
        i.setFlags(i.flags() & ~Qt.ItemIsDropEnabled)
        ps = [p.caminho for p in self.pecas()]
        self.lista.insertItem(len(ps) if self.arrumada else em_ordem([*ps, x.caminho]).index(x.caminho), i)
        if self.lista.count() == 1:
            self.lista.setCurrentRow(0)
        self._situar()

    def _ficou_fora(self, nome, motivo):
        self.fora.append((nome, motivo))
        self._situar()

    def _leu_tudo(self):
        if self.leitura.fila:
            self.leitura.start()  # chegaram outros quando ela já estava terminando
        else:
            self.lendo = False
        self._situar()

    def _arrumou(self, *_):
        self.arrumada = True
        self._situar()

    def _mover(self, d):
        k = self.lista.currentRow()
        if not self.montagem and k >= 0 and 0 <= k + d < self.lista.count():
            i = self.lista.takeItem(k)
            self.lista.insertItem(k + d, i)
            self.lista.setCurrentRow(k + d)
            self._arrumou()

    def _retirar(self):
        if not self.montagem and self.lista.currentRow() >= 0:
            self.lista.takeItem(self.lista.currentRow())
            self._situar()

    def _situar(self, *_):
        ps, k, n, livre = self.pecas(), self.lista.currentRow(), self.lista.count(), not self.montagem
        foco = self.focusWidget()
        for b, pode in zip(self.acoes, (k > 0, 0 <= k < n - 1, k >= 0)):
            b.setEnabled(livre and pode)
        if foco in self.acoes and not foco.isEnabled():
            self.lista.setFocus()
        self.lista.setEnabled(livre)
        self.b_mais.setEnabled(livre)
        self.b_ir.setEnabled(livre and not self.lendo and n > 1)
        self.barra.setVisible(self.lendo or not livre)
        if livre:
            self.barra.setRange(0, 0)
        paginas = sum(x.paginas for x in ps)
        self.total.setText(trn(n, "{0} arquivo", "{0} arquivos") + ", " + trn(paginas, "{0} página", "{0} páginas") if n and not any(x.senha for x in ps) else
                           trn(n, "{0} arquivo", "{0} arquivos") if n else "")
        self.aviso.setText(fora_do_pdf(self.fora))
        self.aviso.setVisible(bool(self.fora))
        notas = [tr("Adicione outro arquivo para juntar.") if n else tr("Adicione os arquivos que quer juntar.")] if n < 2 and not self.lendo else []
        if any(x.senha for x in ps):
            notas.append(tr("O PDF novo fica sem senha. Para pôr uma, use Proteger com senha depois de juntar."))
        if any(x.assinado for x in ps):
            notas.append(tr("No PDF novo, a assinatura digital perde a validade. Guarde também o original."))
        self.nota.setText("\n".join(notas))
        self.nota.setVisible(bool(notas))

    # ------------------------------------------------------------ juntar
    def _juntar(self):
        self.fora, self._resta = [], self.pecas()
        self.montagem = Montagem(self.raiz)
        self.barra.setRange(0, len(self._resta))
        self.barra.setValue(0)
        self._situar()
        QTimer.singleShot(0, self._passo)

    def _passo(self):
        """Um arquivo por vez, para a janela responder e poder cancelar."""
        m = self.montagem
        if not m:
            return
        if not self._resta:
            self._acabou()
            return
        x, senha = self._resta.pop(0), None
        while True:
            try:
                m.por(x, senha)
                break
            except SenhaNecessaria:
                senha = self.pedir_senha(x.caminho.name, senha is not None)
                if senha is None:  # sem ela, nada é criado: faltaria um dos arquivos escolhidos
                    self._parar()
                    return
            except Exception as e:
                self.fora.append((x.caminho.name, _motivo(e)))
                break
        self.barra.setValue(self.barra.value() + 1)
        QTimer.singleShot(0, self._passo)

    def _parar(self):
        m, self.montagem, self._resta = self.montagem, None, []
        if m:
            m.desistir()
        self._situar()
        self.lista.setFocus()  # ela o perdeu enquanto estava desligada

    def _acabou(self):
        titulo = self.windowTitle()
        if self.fora:  # um arquivo que falta não pode passar despercebido
            t = fora_do_pdf(self.fora)
            self._parar()
            QMessageBox.warning(self, titulo, sem_formato(tr("O PDF não foi criado.\n{0}\n\nRetire da lista o que não pode entrar e tente de novo.", t)))
            return
        try:
            self.aba = self.montagem.pronta()
        except Exception as e:
            self._parar()
            QMessageBox.warning(self, titulo, sem_formato(tr("Não foi possível criar o PDF.\n{0}", e)))
            return
        self.montagem = None
        self.accept()

    def reject(self):
        """O primeiro Cancelar interrompe e volta à lista; o seguinte fecha a janela."""
        if self.montagem:
            self._parar()
        else:
            super().reject()

    def done(self, r):
        self.leitura.requestInterruption()
        self.leitura.wait()
        self.leitura.fila.clear()
        super().done(r)
