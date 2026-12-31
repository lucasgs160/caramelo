"""Título, autor, assunto e palavras-chave do PDF: a janela e a gravação."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from io import BytesIO

from PySide6.QtCore import QDateTime, QLocale, QTimeZone
from PySide6.QtWidgets import QFormLayout, QLineEdit, QVBoxLayout

from .dialogos import _botoes, _texto, tamanho
from .idioma import ATUAL, tr
from .pecas import Dialogo
from .pdfio import LOCK
from .tardio import pymupdf

CAMPOS = ("title", "author", "subject", "keywords")
RDF, DC = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}", "{http://purl.org/dc/elements/1.1/}"
PDF, XMP, XML = "{http://ns.adobe.com/pdf/1.3/}", "{http://ns.adobe.com/xap/1.0/}", "{http://www.w3.org/XML/1998/namespace}"
NO_XMP = {"title": DC + "title", "author": DC + "creator", "subject": DC + "description", "keywords": PDF + "Keywords"}


def limpo(t) -> str:
    """Sem caracteres de controle nem metades de emoji, que não podem ser gravadas."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(t or "")).split())


# ---------------------------------------------------------------- PDF
def ler(d) -> dict:
    """Só os campos que têm alguma coisa."""
    md = d.metadata or {}
    return {k: v for k in CAMPOS if (v := limpo(md.get(k)))}


def _xmp(x: str, novos: dict) -> str | None:
    """O XMP repete os mesmos dados em outro formato, e há programas que só leem este. None se não der para entendê-lo."""
    corpo = re.sub(r"<\?xpacket.*?\?>", "", x, flags=re.S).strip().lstrip("\ufeff")
    try:
        for _, (prefixo, uri) in ET.iterparse(BytesIO(corpo.encode("utf-8")), ["start-ns"]):
            if prefixo and not re.match(r"ns\d+$", prefixo):
                ET.register_namespace(prefixo, uri)
        raiz = ET.fromstring(corpo.encode("utf-8"))
    except (ET.ParseError, ValueError, UnicodeError):
        return None
    partes = list(raiz.iter(RDF + "Description"))
    if not partes:
        return None
    for prefixo, uri in (("rdf", RDF), ("dc", DC), ("pdf", PDF), ("xmp", XMP)):
        ET.register_namespace(prefixo, uri[1:-1])
    sai = {NO_XMP[k] for k in novos} | {XMP + "ModifyDate", XMP + "MetadataDate"} | ({DC + "subject"} if "keywords" in novos else set())
    for p in partes:
        for k in sai & set(p.attrib):
            del p.attrib[k]
        for f in [f for f in p if f.tag in sai]:
            p.remove(f)
    for k, v in novos.items():
        if not v:
            continue
        e = ET.SubElement(partes[0], NO_XMP[k])
        if k == "keywords":
            e.text = v
            continue
        lista = ET.SubElement(e, RDF + ("Seq" if k == "author" else "Alt"))
        li = ET.SubElement(lista, RDF + "li")
        li.text = v
        if k != "author":
            li.set(XML + "lang", "x-default")
    ET.SubElement(partes[0], XMP + "ModifyDate").text = QDateTime.currentDateTime().toOffsetFromUtc(QDateTime.currentDateTime().offsetFromUtc()).toString("yyyy-MM-ddTHH:mm:sst").replace("UTC", "")
    return '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n' + ET.tostring(raiz, encoding="unicode") + '\n<?xpacket end="w"?>'


def gravar(d, novos: dict):
    """Muda só os campos que estão em `novos`; texto vazio apaga."""
    d.set_metadata({**{k: v for k, v in (d.metadata or {}).items() if k not in ("format", "encryption") and v}, **novos, "modDate": pymupdf.get_pdf_now()})
    if x := d.get_xml_metadata():
        if n := _xmp(x, novos):
            d.set_xml_metadata(n)
        else:
            d.del_xml_metadata()  # com o valor antigo, ele contaria outra história


# ---------------------------------------------------------------- janela
def data(t: str) -> str:
    """"D:20261230101500-03'00'" -> como se escreve no idioma do app, na hora deste computador."""
    m = re.match(r"(?:D:)?(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?(\d\d)?(?:([+-])(\d\d)'?(\d\d)?|(Z))?", t or "")
    if not m:
        return ""
    n = [int(x) if x else p for x, p in zip(m.groups()[:6], (0, 1, 1, 0, 0, 0))]
    iso = "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}".format(*n)
    q = QDateTime.fromString(iso, "yyyy-MM-ddTHH:mm:ss")
    if m[7] or m[10]:
        q.setTimeZone(QTimeZone((int(m[8]) * 3600 + int(m[9] or 0) * 60) * (-1 if m[7] == "-" else 1) if m[7] else 0))
        q = q.toLocalTime()
    return QLocale({"pt": "pt_BR"}.get(ATUAL, ATUAL)).toString(q, QLocale.ShortFormat) if q.isValid() else ""


class DialogoDados(Dialogo):
    """`novo`: o estado com os dados mudados, ou None se nada mudou."""

    def __init__(self, aba, pai=None):
        super().__init__(pai)
        self.aba, self.novo = aba, None
        self.setWindowTitle(tr("Dados do arquivo"))
        self.setMinimumWidth(500)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        v.addWidget(_texto(tr("Ficam gravados no PDF, e quem receber o arquivo pode ver."), ""))
        with LOCK:
            d = aba.acervo.docs["base"]
            self.antes, md = ler(d), dict(d.metadata or {})
        agora = {**self.antes, **aba.estado.dados}
        f = QFormLayout()
        v.addLayout(f)
        self.campos = {}
        for k, t in (("title", tr("Título")), ("author", tr("Autor")), ("subject", tr("Assunto")), ("keywords", tr("Palavras-chave"))):
            c = self.campos[k] = QLineEdit()
            c.setMaxLength(max(2000, len(agora.get(k, ""))))  # o que já é maior não pode ser cortado sem a pessoa mexer
            c.setText(agora.get(k, ""))
            c.setCursorPosition(0)
            f.addRow(t, c)
        self.campos["keywords"].setPlaceholderText(tr("separadas por vírgula"))
        n = len(aba.estado.pags)
        fatos = [(tr("Páginas"), str(n)), (tr("Tamanho do arquivo"), tamanho((aba.pasta / "base.pdf").stat().st_size)),
                 (tr("Criado em"), data(md.get("creationDate"))), (tr("Alterado em"), data(md.get("modDate"))),
                 (tr("Criado com"), limpo(md.get("creator"))), (tr("PDF gerado por"), limpo(md.get("producer"))), (tr("Versão do formato"), limpo(md.get("format")))]
        g = QFormLayout()
        v.addSpacing(6)
        v.addLayout(g)
        self.fatos = {}
        for t, valor in fatos:
            if valor:
                r = self.fatos[t] = _texto(valor)
                g.addRow(_texto(t), r)
        nomes = [x.itemAt(k, QFormLayout.LabelRole).widget() for x in (f, g) for k in range(x.rowCount())]
        for r in nomes:  # as duas partes alinhadas na mesma coluna
            r.ensurePolished()
        larg = max(r.fontMetrics().horizontalAdvance(r.text()) for r in nomes) + 4
        for r in nomes:
            r.setMinimumWidth(larg)
        v.addStretch()
        _botoes(self, (tr("Cancelar"), self.reject), (tr("Aplicar"), self._aplicar))

    def _aplicar(self):
        agora = {k: limpo(c.text()) for k, c in self.campos.items()}
        dados = {k: v for k, v in agora.items() if v != self.antes.get(k, "")}
        if dados != self.aba.estado.dados:
            self.novo = replace(self.aba.estado, dados=dados)
        self.accept()
