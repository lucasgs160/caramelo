"""Espaço para assinatura: dados obrigatórios e busca de um lugar livre para o selo gov.br."""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout)

from . import pintura
from .idioma import ATUAL, tr
from .modelo import MM, cpf_formatado, cpf_valido
from .tardio import np

# Área do selo: fixa de propósito. Se pudesse diminuir, a reserva não garantiria nada.
RESERVA_W, RESERVA_H = 70 * MM, 25 * MM  # selo medido em ~60 x 18 mm, com folga
AREA_TEXTO = tr("7 × 2,5 cm")


def _mapa(aba, pag):
    """Soma acumulada dos pontos com conteúdo, a 1 pixel por ponto."""
    _mapas = aba.acervo.__dict__.setdefault("_mapas_assinatura", OrderedDict())
    ch = (pag.src, pag.idx, pag.w, pag.h, aba.acervo.versao)
    if ch not in _mapas:
        from dataclasses import replace
        img = aba.acervo.desenhar(replace(pag, rot=0), 1.0).convertToFormat(QImage.Format_Grayscale8)
        a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, : img.width()]
        fundo = int(np.bincount(a.ravel(), minlength=256).argmax())
        cheio = np.abs(a.astype(np.int16) - fundo) > 40
        s = np.zeros((a.shape[0] + 1, a.shape[1] + 1), np.int32)
        s[1:, 1:] = cheio.cumsum(0).cumsum(1)
        _mapas[ch] = s
        if len(_mapas) > 8:
            _mapas.popitem(last=False)
    return _mapas[ch]


def _conta(s, r: QRectF) -> int:
    h, w = s.shape[0] - 1, s.shape[1] - 1
    x0, x1 = (int(max(0, min(w, v))) for v in (r.left(), r.right()))
    y0, y1 = (int(max(0, min(h, v))) for v in (r.top(), r.bottom()))
    return int(s[y1, x1] - s[y0, x1] - s[y1, x0] + s[y0, x0])


def area_ocupada(aba, pag, r: QRectF, objs) -> bool:
    if not QRectF(0, 0, pag.w, pag.h).contains(r):
        return True
    if _conta(_mapa(aba, pag), r) > 3:
        return True
    for o in objs:
        c = pintura.caixa(o)
        if o["t"] == "assinatura" or (o["t"] == "forma" and o["forma"] in pintura.LINHAS):
            c = pintura.giro(o).mapRect(pintura.ret(o))
        if c.intersects(r):
            return True
    return False


def achar_lugar(aba, pag, w: float, h: float, perto: QRectF | None = None, objs=None) -> QRectF | None:
    """Lugar livre, como a pessoa vê a página.

    Com `perto`, o mais próximo dele; sem, o primeiro espaço depois do último conteúdo.
    """
    t = pintura.exibicao(pag.w, pag.h, pag.rot)
    inv = t.inverted()[0]
    pw, ph = pag.tam
    m, s = 28, _mapa(aba, pag)
    objs = aba.estado.da_pagina(pag.uid) if objs is None else objs
    if w > pw - 2 * m or h > ph - 2 * m:
        return None
    xs = [(pw - w) / 2, m, pw - m - w]
    ys = list(np.arange(m, ph - m - h + .1, 6))
    if perto is not None:
        xs.append(max(m, min(pw - m - w, perto.x())))
        ys.append(max(m, min(ph - m - h, perto.y())))
        pontos = sorted(((x, y) for y in ys for x in xs), key=lambda q: np.hypot(q[0] - perto.x(), q[1] - perto.y()))
    else:
        fim = m
        for y in np.arange(ph - m, m, -6):
            faixa = QRectF(m, y - 6, pw - 2 * m, 6)
            if area_ocupada(aba, pag, inv.mapRect(faixa), objs):
                fim = y + 8
                break
        pontos = [(x, y) for y in sorted(ys, key=lambda y: (y < fim, abs(y - fim))) for x in xs]
    for x, y in pontos:
        r = QRectF(x, y, w, h)
        if _conta(s, inv.mapRect(r)) <= 3 and not area_ocupada(aba, pag, inv.mapRect(r), objs):
            return r
    return None


def problema(aba, pag, o, objs) -> str:
    """Por que o selo não caberia: "menor", "girada", "ocupada" ou "" se está tudo certo."""
    if o["w"] < RESERVA_W - .5 or o["reserva"] < RESERVA_H - .5:
        return "menor"
    if (o["rot"] + pag.rot) % 360:
        return "girada"
    r = pintura.partes_assinatura(o)["reserva"].adjusted(1, 1, -1, -1.5)
    outros = [x for x in objs if x["id"] != o["id"]]
    return "ocupada" if area_ocupada(aba, pag, pintura.giro(o).mapRect(r), outros) else ""


def com_area_minima(o) -> dict:
    """Aumenta a área até a medida do selo, sem tirar a linha do lugar."""
    w, res = max(o["w"], RESERVA_W), max(o["reserva"], RESERVA_H)
    h = pintura.altura_assinatura(res, o["tam"], bool(o.get("cargo")))
    n = {**o, "w": w, "reserva": res, "h": h}
    base = pintura.giro(o).map(pintura.ret(o).center() + QPointF(0, o["reserva"] - o["h"] / 2))
    n["x"], n["y"] = o["x"], o["y"]
    atual = pintura.giro(n).map(pintura.ret(n).center() + QPointF(0, res - h / 2))
    n["x"] += base.x() - atual.x()
    n["y"] += base.y() - atual.y()
    return n


def acomodar(aba, estado, pag, ids):
    """Estado com as assinaturas `ids` em lugar onde o selo cabe, ou None se a página não tem espaço."""
    t = pintura.exibicao(pag.w, pag.h, pag.rot)
    for o in estado.da_pagina(pag.uid):
        if o["id"] not in ids or o["t"] != "assinatura":
            continue
        objs = estado.da_pagina(pag.uid)
        if not problema(aba, pag, o, objs):
            continue
        n = com_area_minima(o)
        vista = t.mapRect(pintura.giro(n).mapRect(pintura.ret(n)))
        r = QRectF(0, 0, n["w"], n["h"])
        r.moveCenter(vista.center())
        n.update(caixa_vista(pag, r))
        if problema(aba, pag, n, objs):
            r = achar_lugar(aba, pag, n["w"], n["h"], r, [x for x in objs if x["id"] != o["id"]])
            if r is None:
                return None
            n.update(caixa_vista(pag, r))
        estado = estado.trocar(pag.uid, {o["id"]: n})
    return estado


def caixa_vista(pag, r: QRectF) -> dict:
    """Retângulo como a pessoa vê -> x, y, w, h, rot que aparece em pé."""
    c = pintura.exibicao(pag.w, pag.h, pag.rot).inverted()[0].map(r.center())
    return {"x": c.x() - r.width() / 2, "y": c.y() - r.height() / 2, "w": r.width(), "h": r.height(),
            "rot": (-pag.rot) % 360}


class DialogoAssinatura(QDialog):
    """Nome e CPF são obrigatórios; o botão só libera com CPF válido.

    Fora do português não há CPF: o documento é um texto livre, que pode ficar vazio."""

    def __init__(self, pai=None, obj: dict | None = None):
        super().__init__(pai)
        self.setWindowTitle(tr("Espaço para assinatura"))
        self.setMinimumWidth(520)
        self.editando = obj is not None
        self.com_cpf = bool(obj["cpf"]) or not obj.get("doc") and ATUAL == "pt" if obj else ATUAL == "pt"
        v = QVBoxLayout(self)
        v.setSpacing(12)
        info = QLabel(tr("Cria a linha com nome e CPF e reserva, acima dela, o espaço do selo do gov.br.") if self.com_cpf else
                      tr("Cria a linha com o nome e reserva, acima dela, o espaço da assinatura."))
        info.setWordWrap(True)
        v.addWidget(info)
        self.grade = QGridLayout()
        self.grade.setVerticalSpacing(6)
        for c, t in enumerate((tr("Nome completo *"), tr("CPF *") if self.com_cpf else tr("Documento (opcional)"), tr("Cargo ou função (opcional)"))):
            self.grade.addWidget(QLabel(t), 0, c)
        self.grade.setColumnStretch(0, 3)
        self.grade.setColumnStretch(1, 2)
        self.grade.setColumnStretch(2, 2)
        v.addLayout(self.grade)
        self.linhas: list = []
        self.aviso = QLabel()
        self.aviso.setTextFormat(Qt.PlainText)
        self.aviso.setObjectName("aviso")
        v.addWidget(self.aviso)
        self.mais = QPushButton(tr("Adicionar signatário"))
        self.menos = QPushButton(tr("Remover último"))
        self.mais.clicked.connect(self._mais)
        self.menos.clicked.connect(self._menos)
        lado = QHBoxLayout()
        lado.addWidget(self.mais)
        lado.addWidget(self.menos)
        lado.addStretch()
        v.addLayout(lado)
        f = QFormLayout()
        self.disposicao = QComboBox()
        self.disposicao.addItems([tr("Lado a lado"), tr("Um abaixo do outro")])
        f.addRow(tr("Disposição"), self.disposicao)
        area = QLabel(tr("{0} (medida fixa)", AREA_TEXTO))
        area.setObjectName("dica")
        f.addRow(tr("Área do selo"), area)
        v.addLayout(f)
        self.botoes = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.botoes.button(QDialogButtonBox.Ok).setText(tr("Salvar") if obj else tr("Inserir"))
        self.botoes.button(QDialogButtonBox.Cancel).setText(tr("Cancelar"))
        self.botoes.setStyleSheet("QDialogButtonBox { button-layout: 3; }")  # Cancelar antes, como nas outras janelas
        self.botoes.accepted.connect(self.accept)
        self.botoes.rejected.connect(self.reject)
        v.addWidget(self.botoes)
        self._mais()
        if obj:
            for campo, chave in zip(self.linhas[0], ("nome", "cpf" if self.com_cpf else "doc", "cargo")):
                campo.setText(obj.get(chave, ""))
            for w in (self.mais, self.menos, self.disposicao):
                w.hide()
            f.setRowVisible(self.disposicao, False)
        self._conferir()

    def _mais(self):
        n = len(self.linhas) + 1
        nome, cpf, cargo = QLineEdit(), QLineEdit(), QLineEdit()
        cpf.setMinimumWidth(136)
        if self.com_cpf:
            cpf.setPlaceholderText("000.000.000-00")
            cpf.setMaxLength(14)

        def formatar(t):
            novo = cpf_formatado(t)
            if novo != t:
                cpf.setText(novo)
                cpf.setCursorPosition(len(novo))
        if self.com_cpf:
            cpf.textEdited.connect(formatar)
        for c, w in enumerate((nome, cpf, cargo)):
            self.grade.addWidget(w, n, c)
            w.textChanged.connect(self._conferir)
        self.linhas.append((nome, cpf, cargo))
        nome.setFocus()
        self._conferir()

    def _menos(self):
        if len(self.linhas) > 1:
            for w in self.linhas.pop():
                self.grade.removeWidget(w)
                w.deleteLater()
        self._conferir()

    def _conferir(self):
        msg, erro = "", False
        for nome, cpf, _ in self.linhas:
            if not nome.text().strip():
                msg = msg or tr("Informe o nome de quem vai assinar.")
            elif not self.com_cpf:
                continue
            elif len(cpf.text()) < 14:
                msg = msg or tr("Informe o CPF completo.")
            elif not cpf_valido(cpf.text()):
                erro = erro or not msg
                msg = msg or tr("O CPF {0} não é válido. Confira os números.", cpf.text())
        self.aviso.setText(msg)
        self.aviso.setObjectName("aviso" if erro else "dica")  # vermelho só para erro
        self.aviso.style().unpolish(self.aviso)
        self.aviso.style().polish(self.aviso)
        self.botoes.button(QDialogButtonBox.Ok).setEnabled(not msg)
        self.menos.setEnabled(len(self.linhas) > 1)
        self.mais.setEnabled(len(self.linhas) < 8)
        self.disposicao.setEnabled(len(self.linhas) > 1)

    def dados(self) -> list[dict]:
        limpo = lambda w: " ".join(w.text().split())  # noqa: E731
        return [{"nome": limpo(n), **({"cpf": cpf_formatado(c.text())} if self.com_cpf else {"cpf": "", "doc": limpo(c)}), "cargo": limpo(g)}
                for n, c, g in self.linhas]

    @staticmethod
    def medidas() -> tuple[float, float]:
        return RESERVA_W, RESERVA_H


def montar_blocos(dados, w, reserva, lado_a_lado, larg_util, tam=10.0):
    """Posições relativas dos signatários. Quebra a fileira quando não cabe."""
    vao_x, vao_y = 22, 14
    por_fila = max(1, int((larg_util + vao_x) // (w + vao_x))) if lado_a_lado else 1
    blocos, y = [], 0.0
    for i in range(0, len(dados), por_fila):
        fila = dados[i:i + por_fila]
        h = max(pintura.altura_assinatura(reserva, tam, bool(d["cargo"])) for d in fila)
        for k, d in enumerate(fila):
            blocos.append((d, QRectF(k * (w + vao_x), y, w,
                                     pintura.altura_assinatura(reserva, tam, bool(d["cargo"])))))
        y += h + vao_y
    total = QRectF()
    for _, r in blocos:
        total = total.united(r)
    return blocos, total
