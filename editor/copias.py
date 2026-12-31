"""Duas cópias do PDF: a achatada, com marcações e campos fixos na página, e a reparada, de um arquivo que não abre."""
from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import QApplication, QCheckBox, QProgressBar, QVBoxLayout

from . import fixos
from .dialogos import _botoes, _justa, _texto
from .idioma import tr, trn
from .local import RAIZ, proprio
from .modelo import novo_id
from .pecas import Dialogo
from .pdfio import LOCK, abrir_doc
from .tardio import pymupdf

SEM_SENHA = 4  # o mesmo de reparar.py, que só o outro processo carrega
OCULTA, SO_PAPEL = 2, 32  # bandeiras de anotação: escondida, e fora da tela


# ---------------------------------------------------------------- achatar
def o_que_ha(aba) -> tuple[bool, bool]:
    """(há marcações ou objetos, há campos)."""
    a, e = aba.acervo, aba.estado
    objs = [o for p in e.pags for o in e.da_pagina(p.uid)]
    campos = any(o["t"] == "campo" for o in objs) or any(a.campos_da(p) for p in e.pags)
    return bool(e.fixos) or any(o["t"] != "campo" for o in objs) or any(x["tipo"] != "Link" for p in e.pags for x in a.anotacoes(p)), campos


def anexos(aba) -> int:
    """Arquivos presos a uma página, como um clipe. Achatados, seriam só o desenho do clipe."""
    return sum(x["tipo"] == "FileAttachment" for p in aba.estado.pags for x in aba.acervo.anotacoes(p))


def achatar(entrada, saida, senha, marcas: bool, campos: bool):
    with LOCK:
        d = abrir_doc(entrada, senha)
        try:
            for i in range(d.page_count):
                p = d[i]
                for x, tipo, _ in p.annot_xrefs():
                    campo = tipo == pymupdf.PDF_ANNOT_WIDGET
                    if not (campos if campo else marcas) or tipo in (pymupdf.PDF_ANNOT_LINK, pymupdf.PDF_ANNOT_POPUP):
                        continue
                    f = d.xref_get_key(x, "F")
                    if tipo in (pymupdf.PDF_ANNOT_TEXT, pymupdf.PDF_ANNOT_FILE_ATTACHMENT) or f[0] == "int" and int(f[1]) & (OCULTA | SO_PAPEL):  # o balão, o clipe e o que não aparece na tela
                        if campo:
                            p.delete_widget(p.load_widget(x))
                        else:
                            p.delete_annot(p.load_annot(x))
                p = None
            d.bake(annots=marcas, widgets=campos)
            if marcas:  # número de página e marca-d'água: sem esta anotação, o app não os reconhece mais como seus
                cat = d.pdf_catalog()
                if d.xref_get_key(cat, fixos.CHAVE)[0] != "null":
                    d.xref_set_key(cat, fixos.CHAVE, "null")
                for i in range(d.page_count):
                    if d.xref_get_key(x := d.page_xref(i), fixos.CHAVE_PAG)[0] != "null":
                        d.xref_set_key(x, fixos.CHAVE_PAG, "null")
            if campos and d.xref_get_key(d.pdf_catalog(), "Names/JavaScript")[0] != "null":
                d.xref_set_key(d.pdf_catalog(), "Names/JavaScript", "null")  # as contas e máscaras dos campos, que não existem mais
            d.save(str(saida), garbage=3, deflate=True, encryption=pymupdf.PDF_ENCRYPT_KEEP)
        finally:
            d.close()


class _DialogoCopia(Dialogo):
    """`guardar(janela)` pergunta o lugar e devolve o caminho, ou None: aí a cópia pronta continua aqui. `salvo`: onde ela ficou."""

    def __init__(self, titulo, guardar, pai=None):
        super().__init__(pai)
        self.guardar, self.feito, self.salvo = guardar, None, None
        self.setWindowTitle(titulo)
        self.setFixedWidth(520)
        QVBoxLayout(self).setSpacing(12)

    def showEvent(self, e):
        super().showEvent(e)
        _justa(self)

    def _dizer(self, t):
        self.recado.setText(t)
        self.recado.setVisible(bool(t))
        _justa(self)

    def _salvar(self):
        self.salvo = self.guardar(self)
        if self.salvo:
            self.accept()


class DialogoAchatar(_DialogoCopia):
    def __init__(self, aba, guardar, pai=None):
        super().__init__(tr("Achatar em uma cópia"), guardar, pai)
        self.aba = aba
        v = self.layout()
        v.addWidget(_texto(tr("Na cópia, o que está por cima passa a fazer parte da página: não dá mais para mover, editar nem apagar com um clique. O PDF aberto não muda."), ""))
        ha, n = o_que_ha(aba), anexos(aba)
        sai = tr("Os comentários saem da cópia. O que foi marcado continua marcado.")
        if n:
            sai += " " + trn(n, "{0} arquivo anexado a uma página também sai.", "{0} arquivos anexados às páginas também saem.")
        self.marcas, self.campos = (QCheckBox(t) for t in (tr("Marcações, desenhos, textos e imagens"), tr("Campos de formulário")))
        for b, sim, t in ((self.marcas, ha[0], sai),
                          (self.campos, ha[1], tr("O que foi preenchido vira texto comum."))):
            b.setChecked(sim)
            b.setEnabled(sim)
            b.setAccessibleDescription(t)
            b.toggled.connect(self._mudou)
            par = QVBoxLayout()
            par.setSpacing(2)
            par.addWidget(b)
            x = _texto(t if sim else tr("Este PDF não tem."))
            x.setContentsMargins(24, 0, 0, 0)
            par.addWidget(x)
            v.addLayout(par)
        if aba.estado.falas:
            v.addWidget(_texto(tr("As anotações da apresentação não vão para a cópia.")))
        if aba.assinado:
            v.addWidget(_texto(tr("A assinatura digital perde a validade na cópia; guarde também o original."), "aviso"))
        self.recado = _texto("", "aviso")
        self.recado.hide()
        v.addWidget(self.recado)
        self.b_nao, self.b_ir = _botoes(self, (tr("Cancelar"), self.reject), (tr("Salvar a cópia…"), self._ir))
        self.b_ir.setEnabled(any(ha))
        n = novo_id()
        self.entrada, self.saida = aba.pasta / f"~{n}.pdf", aba.pasta / f"~{n}a.pdf"
        self.finished.connect(lambda _: [x.unlink(missing_ok=True) for x in (self.entrada, self.saida)])

    def _mudou(self):
        self.feito = None
        self.b_ir.setEnabled(self.marcas.isChecked() or self.campos.isChecked())

    def _ir(self):
        if not self.feito:
            a, erro = self.aba, ""
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                a.acervo.gravar(replace(a.estado, falas={}), self.entrada, a.imagens)
                achatar(self.entrada, self.saida, a.acervo.senhas.get("base"), self.marcas.isChecked(), self.campos.isChecked())
            except Exception as e:
                erro = tr("Não foi possível preparar a cópia.\n{0}", e)
            finally:
                QApplication.restoreOverrideCursor()
            self._dizer(erro)
            if erro:
                return
            self.feito = self.saida
        self._salvar()


# ---------------------------------------------------------------- reparar
def intervalos(nums) -> str:
    """[1, 2, 3, 7] -> "1-3, 7"."""
    partes = []
    for n in sorted(nums):
        if partes and partes[-1][1] == n - 1:
            partes[-1][1] = n
        else:
            partes.append([n, n])
    t = [str(a) if a == b else f"{a}-{b}" for a, b in partes]
    return ", ".join(t[:12]) + ("…" if len(t) > 12 else "")


def recuperado(r: dict) -> list[str]:
    """O que dizer à pessoa sobre a cópia."""
    t = []
    if r["indice"]:
        t.append(tr("O índice interno do arquivo foi refeito."))
    if r["lista"]:
        t.append(tr("A lista de páginas foi refeita com as que restaram. Confira se falta alguma e se o sumário, os links e os campos voltaram."))
    if p := r["perdidas"]:
        t.append(trn(len(p), "{0} página não pôde ser lida e ficou de fora: {1}.", "{0} páginas não puderam ser lidas e ficaram de fora: {1}.", intervalos(p)))
    if p := r["falhas"]:
        t.append(trn(len(p), "{0} página da cópia perdeu alguma parte, como fonte ou imagem: {1}.", "{0} páginas da cópia perderam alguma parte, como fonte ou imagem: {1}.", intervalos(p)))
    if r["assinado"]:
        t.append(tr("A assinatura digital perde a validade na cópia; guarde também o original."))
    return t


class DialogoReparar(_DialogoCopia):
    """`pedir_senha(errou)` devolve a senha, ou None se a pessoa desistir."""

    def __init__(self, caminho: Path, guardar, pedir_senha, pai=None):
        super().__init__(tr("Reparar PDF"), guardar, pai)
        self.caminho, self.pedir_senha, self._proc, self._senha = Path(caminho), pedir_senha, None, None
        v = self.layout()
        v.addWidget(_texto(tr("O arquivo “{0}” não muda. O que for recuperado vai para uma cópia.", self.caminho.name), ""))
        self.barra = QProgressBar()
        self.barra.setRange(0, 0)
        self.barra.setTextVisible(False)
        v.addWidget(self.barra)
        self.pronta = _texto("", "titulo")
        self.pronta.hide()
        v.addWidget(self.pronta)
        self.recado = _texto(tr("Procurando as páginas…"), "")
        v.addWidget(self.recado)
        self.b_nao, self.b_ir = _botoes(self, (tr("Cancelar"), self.reject), (tr("Salvar a cópia…"), self._salvar))
        self.b_ir.setEnabled(False)
        self.pasta = Path(tempfile.mkdtemp(prefix="caramelo-"))
        self.saida = self.pasta / "reparado.pdf"
        self.finished.connect(lambda _: self._limpar())
        QTimer.singleShot(0, self._comecar)

    def _comecar(self):
        p = self._proc = QProcess(self)
        p.setWorkingDirectory(str(RAIZ))
        p.finished.connect(self._fim)
        p.errorOccurred.connect(lambda e: e == QProcess.FailedToStart and self._parou())
        p.start(*proprio("--reparar", str(self.caminho), str(self.saida)))
        p.write((self._senha or "").encode("utf-8"))
        p.closeWriteChannel()

    def _fim(self, codigo, situacao):
        if self._proc is None:  # a janela fechou
            return
        saiu = bytes(self._proc.readAllStandardOutput())
        if codigo == SEM_SENHA:
            self._senha = self.pedir_senha(self._senha is not None)
            if self._senha is None:
                self.reject()
            else:
                self._comecar()
            return
        try:
            r = json.loads(saiu.decode("utf-8").strip().splitlines()[-1])
        except (ValueError, IndexError):
            r = None
        if codigo or situacao != QProcess.NormalExit or r is None or not self.saida.exists():
            self._parou()
            return
        self.barra.hide()
        n, t = r["total"], recuperado(r)
        self.pronta.setText(trn(n, "{0} página recuperada", "{0} páginas recuperadas") if t else tr("O arquivo não parece danificado"))
        self.pronta.show()
        self.feito = self.saida
        self.b_ir.setEnabled(True)
        self.b_ir.setFocus()
        self._dizer("\n\n".join(t) if t else trn(n, "A cópia tem {0} página e não precisou de reparo.", "A cópia tem {0} páginas e não precisou de reparo."))

    def _parou(self):
        self.barra.hide()
        self._dizer(tr("Não foi possível recuperar nenhuma página. Se o arquivo veio da internet ou por e-mail, tente baixá-lo de novo."))

    def _limpar(self):
        p, self._proc = self._proc, None
        if p and p.state() != QProcess.NotRunning:
            p.kill()
            p.waitForFinished(3000)
        shutil.rmtree(self.pasta, ignore_errors=True)
