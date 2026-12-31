"""Salvar em PDF/A ou PDF/X: a janela. Quem converte é editor/converter.py, em outro processo."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QDialog, QProgressBar, QRadioButton, QVBoxLayout

from . import extras
from .dialogos import _botoes, _justa, _texto, tamanho
from .idioma import tr, trn
from .local import RAIZ, proprio
from .modelo import novo_id
from .pacotes import SEM_BIBLIOTECA
from .pecas import Dialogo

NOMES = {"a2": "PDF-A", "a1": "PDF-A", "x1": "PDF-X"}  # no nome do arquivo não pode haver barra


def mudancas(r: dict, formato: str) -> list[str]:
    """O que o relatório do conversor diz, em frases."""
    s, t = r["sai"], []
    if "senha" in s:
        t.append(tr("A cópia abre sem senha: este formato não aceita proteção."))
    if "assinatura" in s:
        t.append(tr("A assinatura digital perde a validade na cópia; guarde também o original."))
    if n := s.get("anexos"):
        t.append(trn(n, "{0} arquivo anexo ficou de fora.", "{0} arquivos anexos ficaram de fora."))
    if n := s.get("midia"):
        t.append(trn(n, "{0} áudio, vídeo ou objeto 3D ficou de fora.", "{0} áudios, vídeos ou objetos 3D ficaram de fora."))
    if "scripts" in s:
        t.append(tr("Os scripts ficaram de fora."))
    if n := s.get("campos"):
        t.append(trn(n, "{0} campo de formulário virou parte da página, com o que estava preenchido.",
                     "{0} campos de formulário viraram parte da página, com o que estava preenchido."))
    if n := s.get("links"):
        t.append(trn(n, "{0} link ficou de fora.", "{0} links ficaram de fora."))
    if n := s.get("notas"):
        t.append(trn(n, "{0} comentário ficou de fora.", "{0} comentários ficaram de fora."))
    if n := s.get("marcas"):
        t.append(trn(n, "{0} marcação virou parte da página.", "{0} marcações viraram parte da página."))
    if ps := r["imagem"]:
        quais = ", ".join(map(str, ps[:8])) + ("…" if len(ps) > 8 else "")
        t.append(trn(len(ps), "{0} página com transparência virou imagem, sem texto selecionável (p. {1}).",
                     "{0} páginas com transparência viraram imagem, sem texto selecionável (p. {1}).", quais))
    if fs := r["fontes"]:
        t.append(tr("Letras que não vinham no PDF foram trocadas por parecidas: {0}. Confira a aparência.", ", ".join(fs[:5]) + ("…" if len(fs) > 5 else "")))
    return t


class DialogoFormato(Dialogo):
    """Converte uma cópia e mostra o que mudou antes de a pessoa decidir salvar. `feito`: arquivo pronto; `salvo`: onde ela o guardou.

    `guardar(janela)` pergunta o lugar e devolve o caminho, ou None: aí a cópia continua aqui, sem precisar converter de novo.
    """

    def __init__(self, aba, guardar, pai=None):
        super().__init__(pai)
        self.aba, self.guardar, self.feito, self.salvo, self._proc, self._saiu = aba, guardar, None, None, None, b""
        self.setWindowTitle(tr("Salvar em PDF/A ou PDF/X"))
        self.setFixedWidth(540)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        v.addWidget(_texto(tr("Gera uma cópia no formato escolhido e mostra o que mudou antes de salvar. O PDF aberto não muda."), ""))
        self.formatos = {}
        for k, nome, t in (("a2", tr("PDF/A-2b, para arquivar ou protocolar"), tr("Use este se pediram PDF/A sem dizer a versão.")),
                           ("a1", tr("PDF/A-1b, versão mais antiga"), tr("Só se pedirem esta versão. Páginas com transparência viram imagem.")),
                           ("x1", tr("PDF/X-1a, para gráfica"), tr("Cores em CMYK, sem links nem comentários. Páginas com transparência viram imagem."))):
            b = self.formatos[k] = QRadioButton(nome)
            b.setAccessibleDescription(t)
            b.toggled.connect(self._outro)
            x = _texto(t)
            x.setContentsMargins(24, 0, 0, 0)
            par = QVBoxLayout()  # a explicação fica junto da opção dela
            par.setSpacing(2)
            par.addWidget(b)
            par.addWidget(x)
            v.addLayout(par)
        self.formatos["a2"].setChecked(True)
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.hide()
        v.addWidget(self.barra)
        self.pronta = _texto("", "titulo")
        self.recado = _texto("", "")
        for x in (self.pronta, self.recado):
            x.hide()
            v.addWidget(x)
        self.nota = _texto("")
        self.nota.hide()
        v.addWidget(self.nota)
        v.addStretch()
        self.b_nao, self.b_ir = _botoes(self, (tr("Cancelar"), self.reject), (tr("Converter"), self._ir))
        n = novo_id()
        self.entrada, self.saida = aba.pasta / f"~{n}.pdf", aba.pasta / f"~{n}f.pdf"
        self.finished.connect(self._limpar)

    def showEvent(self, e):
        super().showEvent(e)
        _justa(self)

    def _dizer(self, t, pronta=""):
        for x, texto in ((self.recado, t), (self.pronta, pronta)):
            x.setText(texto)
            x.setVisible(bool(texto))
        self.nota.setVisible(bool(pronta))
        _justa(self)

    def formato(self) -> str:
        return next(k for k, b in self.formatos.items() if b.isChecked())

    # ------------------------------------------------------------ converter
    def _ir(self):
        if self.feito:
            self.salvo = self.guardar(self)
            if self.salvo:
                self.accept()
            return
        if f := extras.faltam(extras.FORMATOS):
            from .baixar import DialogoModelo
            if DialogoModelo(f, self, tr("O seu PDF não sai do computador.")).exec() != QDialog.Accepted:
                return
        self._travar(True)
        self._dizer(tr("Convertendo…"))
        QTimer.singleShot(0, self._comecar)

    def _travar(self, sim):
        self.b_ir.setEnabled(not sim)
        for b in self.formatos.values():
            b.setEnabled(not sim)
        self.barra.setRange(0, 0)
        self.barra.setVisible(sim)

    def _comecar(self):
        if not self.isVisible():  # fechou nesse instante
            return
        a = self.aba
        try:
            a.acervo.gravar(a.estado, self.entrada, a.imagens)
        except Exception as e:
            self._parou(tr("Não foi possível preparar a cópia.\n{0}", e))
            return
        self._saiu = b""
        p = self._proc = QProcess(self)
        p.setWorkingDirectory(str(RAIZ))
        p.readyReadStandardOutput.connect(self._andou)
        p.finished.connect(self._fim)
        p.errorOccurred.connect(lambda e: e == QProcess.FailedToStart and self._parou(tr("Não foi possível iniciar a conversão.")))
        p.start(*proprio("--converter", str(a.pasta), self.entrada.name, self.saida.name, self.formato()))
        p.write(((a.acervo.senhas.get("base") or "") + "\n" + Path(a.nome).stem).encode("utf-8"))
        p.closeWriteChannel()

    def _andou(self):
        self._saiu += bytes(self._proc.readAllStandardOutput())
        linhas = self._saiu.split(b"\n")[:-1]
        if linhas and linhas[-1].startswith(b"p "):
            feitas, total = map(int, linhas[-1].split()[1:])
            self.barra.setRange(0, total)
            self.barra.setValue(feitas)
            self.recado.setText(tr("Convertendo a página {0} de {1}…", feitas + 1, total))

    def _fim(self, codigo, situacao):
        if not self.isVisible():
            return
        self._andou()
        r = next((json.loads(x[2:]) for x in self._saiu.splitlines() if x.startswith(b"r ")), None)
        if codigo or situacao != QProcess.NormalExit or r is None or not self.saida.exists():
            self.saida.unlink(missing_ok=True)
            if codigo == SEM_BIBLIOTECA:
                try:
                    extras.remover(extras.FORMATOS)  # assim, o próximo clique oferece baixar
                except OSError:
                    pass
                self._parou(tr("O conversor instalado está incompleto ou foi alterado. Clique em Converter para baixar de novo."))
                return
            self._parou(tr("Não foi possível converter este PDF."))
            return
        self._travar(False)
        t = mudancas(r, self.formato())
        self.nota.setText(tr("As cores usam o perfil SWOP, padrão dos Estados Unidos. Confirme com a gráfica se ela aceita.")
                          if self.formato() == "x1" else tr("Se quem pediu exigir comprovação, confira a cópia em um validador, como o veraPDF."))
        self._dizer("\n• ".join([tr("O que mudou nela:"), *t]) if t else tr("Nada precisou ser retirado."), tr("Cópia pronta, com {0}", tamanho(self.saida.stat().st_size)))
        self.feito = self.saida
        self.b_ir.setText(tr("Salvar a cópia…"))
        self.b_ir.setFocus()

    def _outro(self):
        """Mudou o formato depois de pronto: precisa converter de novo."""
        if self.feito:
            self.feito = None
            self._dizer("")
            self.b_ir.setText(tr("Converter"))

    def _parou(self, t):
        self._travar(False)
        self._dizer(t)

    def _limpar(self):
        if self._proc and self._proc.state() != QProcess.NotRunning:
            self._proc.kill()
            self._proc.waitForFinished(3000)
        self.entrada.unlink(missing_ok=True)
        self.entrada.with_name(self.entrada.stem + "p.pdf").unlink(missing_ok=True)  # a cópia de trabalho do conversor, se ele foi interrompido
        for x in (self.saida, self.saida.with_name(self.saida.stem + "c.pdf")):
            x.unlink(missing_ok=True)
