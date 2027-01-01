"""Versões novas do Caramelo: consulta, confere, baixa e instala, sempre depois de a pessoa pedir.

O site só guarda os arquivos; quem garante a origem é a assinatura. O aviso de versão é assinado com uma chave
que fica fora do site, e traz o tamanho e a impressão digital (SHA-256) do instalador. Sem isso, nada é executado.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QCheckBox, QProgressBar, QVBoxLayout

from . import CODIGO, VERSAO
from .dialogos import _botoes, _texto
from .idioma import ATUAL, tr
from .local import INSTALADO, PESSOAL, WINDOWS
from .pecas import Dialogo

# Chave pública (o arquivo caramelo.pub). Para trocar de chave, ponha a nova ao lado desta por algumas versões.
CHAVES = ("AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBHyQpXibvBWIE49XmrH4fFpZ1nGeFQVP1UkTJUPFF06IKmKinAwmGbvNeiyduRibb/X2ExRqsWDkw5PgBkZ5v+Q=",)
USO = b"caramelo-versao"  # uma assinatura feita para outra coisa não vale aqui
AVISO = "versao.json"
PASTA = PESSOAL / "atualizacao"
LIMITE = 64_000  # bytes do aviso


@dataclass(frozen=True)
class Versao:
    numero: str
    tamanho: int
    soma: str
    novidades: str

    @property
    def arquivo(self) -> str:
        return f"Caramelo-{self.numero}.exe"


def ativa() -> bool:
    """No Linux, ainda não: a conferência da assinatura e o instalador daqui são do Windows."""
    return WINDOWS and INSTALADO and bool(CODIGO)


def ordem(numero: str) -> tuple:
    return tuple(int(x) for x in numero.split("."))


# ---------------------------------------------------------------- assinatura
def _partes(b: bytes) -> list[bytes]:
    r = []
    while b:
        n = int.from_bytes(b[:4], "big")
        if len(b) < 4 + n:
            raise ValueError("assinatura cortada")
        r.append(b[4:4 + n])
        b = b[4 + n:]
    return r


def _ecdsa(ponto: bytes, resumo: bytes, rs: bytes) -> bool:
    """Confere com a criptografia do próprio Windows."""
    b, p = ctypes.WinDLL("bcrypt"), ctypes.c_void_p
    b.BCryptOpenAlgorithmProvider.argtypes = [p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong]
    b.BCryptImportKeyPair.argtypes = [p, p, ctypes.c_wchar_p, p, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_ulong]
    b.BCryptVerifySignature.argtypes = [p, p, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_ulong]
    b.BCryptDestroyKey.argtypes, b.BCryptCloseAlgorithmProvider.argtypes = [p], [p, ctypes.c_ulong]
    alg, chave = p(), p()
    if b.BCryptOpenAlgorithmProvider(ctypes.byref(alg), "ECDSA_P256", None, 0):
        raise OSError(tr("O Windows não ofereceu a conferência de assinatura."))
    try:
        molde = b"ECS1" + (32).to_bytes(4, "little") + ponto
        if b.BCryptImportKeyPair(alg, None, "ECCPUBLICBLOB", ctypes.byref(chave), molde, len(molde), 0):
            return False
        try:
            return b.BCryptVerifySignature(chave, None, resumo, len(resumo), rs, len(rs), 0) == 0
        finally:
            b.BCryptDestroyKey(chave)
    finally:
        b.BCryptCloseAlgorithmProvider(alg, 0)


def assinado(recado: bytes, assinatura: bytes) -> bool:
    """`assinatura`: no formato do ssh-keygen (SSHSIG), que assina também o uso a que ela se destina."""
    try:
        if assinatura[:10] != b"SSHSIG\0\0\0\1":
            return False
        chave, uso, reservado, resumo, valor = _partes(assinatura[10:])
        if base64.b64encode(chave).decode() not in CHAVES or uso != USO or resumo not in (b"sha256", b"sha512"):
            return False
        tipo, curva, ponto = _partes(chave)
        tipo_valor, numeros = _partes(valor)
        if (tipo, curva, tipo_valor) != (b"ecdsa-sha2-nistp256", b"nistp256", tipo) or len(ponto) != 65 or ponto[0] != 4:
            return False
        r, s = (x.lstrip(b"\0") for x in _partes(numeros))
        if max(len(r), len(s)) > 32:
            return False
    except ValueError:
        return False
    com_tamanho = b"".join(len(x).to_bytes(4, "big") + x for x in (uso, reservado, resumo, hashlib.new(resumo.decode(), recado).digest()))
    return _ecdsa(ponto[1:], hashlib.sha256(b"SSHSIG" + com_tamanho).digest(), r.rjust(32, b"\0") + s.rjust(32, b"\0"))


def ler_aviso(b: bytes) -> Versao:
    """O aviso de versão, só se a assinatura e todos os campos estiverem certos. Senão, ValueError."""
    try:
        d = json.loads(b)
        recado = d["recado"].encode()
        certo = assinado(recado, base64.b64decode(d["assinatura"], validate=True))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError("aviso ilegível") from None
    if not certo:
        raise ValueError("assinatura inválida")
    d = json.loads(recado)  # daqui em diante, o que está escrito é de quem tem a chave
    v = Versao(d["versao"], d["tamanho"], d["sha256"], d.get(f"novidades_{ATUAL}") or d["novidades"])
    if not (re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}", v.numero) and type(v.tamanho) is int and 0 < v.tamanho < 2e9 and re.fullmatch(r"[0-9a-f]{64}", v.soma)):
        raise ValueError("aviso com campo errado")
    return v


# ---------------------------------------------------------------- consulta
def _pedido(endereco: str) -> QNetworkRequest:
    p = QNetworkRequest(QUrl(endereco))
    p.setHeader(QNetworkRequest.UserAgentHeader, "Caramelo")  # nem a versão nem o computador são informados
    p.setTransferTimeout(30000)
    return p


class Atualizador(QObject):
    """Uma consulta por dia, se a pessoa não desligou. Só busca um arquivo público: nada é enviado."""
    respondeu = Signal(object)  # Versao, None se já é a mais nova, ou o texto do que deu errado

    def __init__(self, sessao, pai=None):
        super().__init__(pai)
        self.sessao, self.cfg = sessao, sessao.config
        self.rede, self.resposta, self.nova = QNetworkAccessManager(self), None, None
        self.pedida = False  # a consulta foi pedida pela pessoa, e não a do dia
        self.relogio = QTimer(self, interval=3 * 3600 * 1000)
        self.relogio.timeout.connect(self.do_dia)

    def todo_dia(self):
        """Consulta agora e volta a conferir de tempos em tempos: há quem deixe o app aberto por dias."""
        self.do_dia()
        self.relogio.start()

    def do_dia(self):
        try:
            pendente = not self.nova and ordem(self.cfg["versao_vista"]) > ordem(VERSAO)  # já anunciada e ainda não instalada: o botão volta
        except ValueError:
            pendente = False
        if ativa() and self.cfg["avisar_versao"] and (pendente or self.cfg["versao_consultada"] != date.today().isoformat()):
            for f in PASTA.glob("Caramelo-*"):  # o instalador que já foi usado
                try:
                    f.unlink()
                except OSError:
                    pass
            self.consultar(pedida=False)

    def consultar(self, pedida=True):
        self.pedida = pedida
        if self.resposta:
            return
        self._veio = b""
        r = self.resposta = self.rede.get(_pedido(f"{CODIGO}/releases/latest/download/{AVISO}"))
        r.readyRead.connect(self._chegou)
        r.finished.connect(self._acabou)

    def _chegou(self):
        self._veio += bytes(self.resposta.readAll())
        if len(self._veio) > LIMITE:
            self.resposta.abort()

    def _acabou(self):
        r, self.resposta = self.resposta, None
        self._veio += bytes(r.readAll()) if r.isOpen() else b""
        r.deleteLater()
        if r.error() != QNetworkReply.NoError or len(self._veio) > LIMITE:
            self.respondeu.emit(tr("Não foi possível consultar agora. Confira a internet e tente mais tarde."))
            return
        try:
            v = ler_aviso(self._veio)
        except (ValueError, KeyError, TypeError, OSError):
            self.respondeu.emit(tr("A resposta não veio do Caramelo original e foi ignorada."))
            return
        self.cfg["versao_consultada"], self.cfg["versao_vista"] = date.today().isoformat(), v.numero
        self.sessao.salvar_config()
        self.nova = v if ordem(v.numero) > ordem(VERSAO) else None  # uma versão antiga, mesmo assinada, não volta
        self.respondeu.emit(self.nova)


class DialogoAtualizar(Dialogo):
    """Mostra o que mudou, baixa e confere. Aceita só com o instalador completo e igual ao que foi assinado."""

    def __init__(self, versao: Versao, pai=None, sozinha=False):
        """`sozinha`: abriu sem a pessoa pedir. Dá para dispensar, e o teclado de quem digitava não baixa nem fecha a janela."""
        super().__init__(pai)
        self.versao, self.pronto = versao, PASTA / versao.arquivo
        self.rede, self.resposta, self.arquivo, self.erro = QNetworkAccessManager(self), None, None, ""
        self.setWindowTitle(tr("Atualizar o Caramelo"))
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        v.addWidget(_texto(f"Caramelo {versao.numero}", "titulo"))
        if versao.novidades:
            v.addWidget(_texto(versao.novidades[:1500], ""))
        v.addWidget(_texto(tr("Você usa a versão {0}. O Caramelo vai fechar, atualizar e abrir de novo, com as mesmas abas e edições.", VERSAO)))
        self.barra = QProgressBar()
        self.barra.setRange(0, 1000)
        self.barra.setTextVisible(False)
        self.barra.hide()
        v.addWidget(self.barra)
        self.recado = _texto("")
        v.addWidget(self.recado)
        self.dispensar = QCheckBox(tr("Não mostrar de novo"))
        self.dispensar.setToolTip(tr("Vale só para esta versão. O botão Atualizar continua no alto."))
        self.dispensar.setVisible(sozinha)
        v.addWidget(self.dispensar)
        self.b_nao, self.b_ir = _botoes(self, (tr("Agora não"), self.reject), (tr("Baixar {0} MB e atualizar", max(1, round(versao.tamanho / 1e6))), self.baixar))
        if sozinha:
            self.b_ir.setDefault(False)
            self.setFocusPolicy(Qt.ClickFocus)  # sem isto, o foco iria para o primeiro botão
            self.setFocus()
        else:
            self.b_ir.setFocus()

    def baixar(self):
        self.b_ir.setEnabled(False)
        self.b_nao.setText(tr("Cancelar"))
        self.barra.show()
        self.erro, self.soma, self.veio = "", hashlib.sha256(), 0
        try:
            PASTA.mkdir(parents=True, exist_ok=True)
            self.arquivo = open(f"{self.pronto}.parte", "wb")
        except OSError as e:
            self._falhou(tr("Não foi possível gravar em {0}. {1}", PASTA, e.strerror))
            return
        self.resposta = self.rede.get(_pedido(f"{CODIGO}/releases/download/v{self.versao.numero}/{self.versao.arquivo}"))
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
        if self.veio > self.versao.tamanho:
            self.erro = tr("O arquivo recebido não é o esperado e foi apagado.")
        if self.erro:
            r.abort()
            return
        self.barra.setValue(int(self.veio / self.versao.tamanho * 1000))
        self.recado.setText(tr("{0:.0f} de {1:.0f} MB", self.veio / 1e6, self.versao.tamanho / 1e6))

    def _acabou(self):
        r = self.resposta
        if r is None:  # cancelado
            return
        self._chegou()
        if r.error() != QNetworkReply.NoError and not self.erro:
            self.erro = tr("Não foi possível baixar. Confira a internet e tente de novo.")
        self.resposta = None
        r.deleteLater()
        if not self.erro and (self.veio, self.soma.hexdigest()) != (self.versao.tamanho, self.versao.soma):
            self.erro = tr("O arquivo recebido não é o esperado e foi apagado.")
        try:
            self.arquivo.close()
            parte = Path(f"{self.pronto}.parte")
            parte.unlink() if self.erro else parte.replace(self.pronto)
        except OSError as e:
            self.erro = self.erro or tr("Não foi possível gravar o arquivo. {0}", e.strerror)
        self._falhou(self.erro) if self.erro else self.accept()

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
            Path(f"{self.pronto}.parte").unlink(missing_ok=True)
        super().done(r)


# ---------------------------------------------------------------- instalação
def instalar(versao: Versao) -> bool:
    """Chamado depois de a janela fechar e guardar tudo. O instalador espera o Caramelo sair e o abre de novo."""
    f = PASTA / versao.arquivo
    try:
        with open(f, "rb") as a:  # o arquivo ficou no disco desde que foi conferido
            if hashlib.file_digest(a, "sha256").hexdigest() != versao.soma:
                return False
        if INSTALADO:  # o instalador não pode procurar bibliotecas na pasta que vai trocar
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        subprocess.Popen([str(f), "/SP-", "/SILENT", "/NORESTART", "/ATUALIZAR=1", f"/PROGRAMA={sys.executable}"], cwd=PASTA, close_fds=True,
                         env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    except OSError:
        return False
    return True
