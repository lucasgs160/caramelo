"""Baixa os arquivos das funções extras na primeira vez que a pessoa usa a função. Nada é enviado: só o arquivo vem."""
from __future__ import annotations

import hashlib

from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QLabel, QProgressBar, QVBoxLayout

from . import recorte
from .dialogos import _botoes
from .idioma import tr
from .pecas import Dialogo


class DialogoModelo(Dialogo):
    """Avisa o tamanho, baixa e confere. Só aceita com todos os arquivos completos e iguais aos originais."""

    def __init__(self, nomes, pai=None, garantia=None):
        super().__init__(pai)
        self.pasta = recorte.PASTAS[0]
        self.fila = [(n, *recorte.ARQUIVOS[n]) for n in nomes]
        self.total, self.pronto = sum(t for _, t, _ in self.fila), 0
        self.rede, self.resposta, self.arquivo, self.erro = QNetworkAccessManager(self), None, None, ""
        self.setWindowTitle(tr("Baixar para usar esta função"))
        self.setMinimumWidth(440)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        mb = round(self.total / 1e6)
        t = QLabel(tr("Esta função precisa baixar {0} MB, uma única vez. Depois, ela funciona sem internet.\n\n"
                   "{1}", mb, garantia or tr("A sua imagem não sai do computador.")))
        t.setWordWrap(True)
        v.addWidget(t)
        self.barra = QProgressBar()
        self.barra.setRange(0, 1000)
        self.barra.setTextVisible(False)
        self.barra.hide()
        v.addWidget(self.barra)
        self.recado = QLabel()
        self.recado.setObjectName("dica")
        self.recado.setWordWrap(True)
        v.addWidget(self.recado)
        self.b_nao, self.b_ir = _botoes(self, (tr("Agora não"), self.reject), (tr("Baixar {0} MB", mb), self.baixar))

    def baixar(self):
        self.b_ir.setEnabled(False)
        self.b_nao.setText(tr("Cancelar"))
        self.barra.show()
        self.pronto, self.erro = 0, ""
        self._proximo()

    def _proximo(self):
        while self.fila and recorte.ler_modelo(self.fila[0][0]) is not None:
            self.pronto += self.fila.pop(0)[1]
        if not self.fila:
            self.accept()
            return
        nome = self.fila[0][0]
        try:
            self.pasta.mkdir(parents=True, exist_ok=True)
            self.arquivo = open(self.pasta / (nome + ".parte"), "wb")
        except OSError as e:
            self._falhou(tr("Não foi possível gravar em {0}. {1}", self.pasta, e.strerror))
            return
        self.soma, self.veio = hashlib.sha256(), 0
        p = QNetworkRequest(QUrl(recorte.endereco(nome)))
        p.setTransferTimeout(30000)  # meio minuto sem chegar nada
        self.resposta = self.rede.get(p)
        self.resposta.readyRead.connect(self._chegou)
        self.resposta.finished.connect(self._acabou)

    def _chegou(self):
        r = self.resposta
        if r is None or r.attribute(QNetworkRequest.HttpStatusCodeAttribute) != 200:
            return
        b = bytes(r.readAll())
        self.soma.update(b)
        self.veio += len(b)
        try:
            self.arquivo.write(b)
        except OSError as e:
            self.erro = tr("Não foi possível gravar o arquivo. {0}", e.strerror)
            r.abort()
            return
        if self.veio > self.fila[0][1]:
            self.erro = tr("O arquivo recebido não é o esperado.")
            r.abort()
            return
        feito = self.pronto + self.veio
        self.barra.setValue(int(feito / self.total * 1000))
        self.recado.setText(tr("{0:.0f} de {1:.0f} MB", feito / 1e6, self.total / 1e6))

    def _acabou(self):
        r = self.resposta
        if r is None:  # cancelado
            return
        self._chegou()
        falha = r.error() != QNetworkReply.NoError
        self.resposta = None
        r.deleteLater()
        nome, tam, soma = self.fila[0]
        parte = self.pasta / (nome + ".parte")
        try:
            self.arquivo.close()
            if not (falha or self.erro) and (self.veio, self.soma.hexdigest()) != (tam, soma):
                self.erro = tr("O arquivo recebido não é o esperado.")
            if falha or self.erro:
                parte.unlink(missing_ok=True)
            else:
                parte.replace(self.pasta / nome)
        except OSError as e:
            self.erro = tr("Não foi possível gravar o arquivo. {0}", e.strerror)
        if falha or self.erro:
            self._falhou(self.erro or tr("Não foi possível baixar. Confira a internet e tente de novo."))
        else:
            self._proximo()

    def _falhou(self, texto):
        self.barra.hide()
        self.recado.setText(texto)
        self.b_ir.setText(tr("Tentar de novo"))
        self.b_ir.setEnabled(True)
        self.b_nao.setText(tr("Fechar"))

    def done(self, r):
        resposta, self.resposta = self.resposta, None
        if resposta:
            resposta.abort()
            resposta.deleteLater()
        if self.arquivo and not self.arquivo.closed:
            self.arquivo.close()
            (self.pasta / (self.fila[0][0] + ".parte")).unlink(missing_ok=True)
        super().done(r)
