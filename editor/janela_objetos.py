"""Imagens, comentários e blocos de assinatura incluídos pela janela."""
from __future__ import annotations

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout

from . import pintura, tema
from .assinatura import AREA_TEXTO, DialogoAssinatura, achar_lugar, acomodar, com_area_minima, montar_blocos, problema
from .idioma import tr
from .imagem import EditorImagem, FILTRO, codificar, ler_imagem
from .sessao import nova_pagina_branca
from .vista_base import ESTILOS


class Objetos:
    # ================================================================ imagens
    def incluir_imagem(self):
        n, _ = QFileDialog.getOpenFileName(self, tr("Incluir imagem"), "", FILTRO)
        if n:
            self._imagem_de_arquivo(n)

    def _imagem_de_arquivo(self, n):
        try:
            img, dados, ext = ler_imagem(n)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, tr("Incluir imagem"), str(e))
            return
        self._nova_imagem(img, dados, ext)

    def _imagem_recebida(self, img, origem):
        if origem:
            self._imagem_de_arquivo(origem)
        else:
            self._nova_imagem(img, None, "png")

    def _nova_imagem(self, img: QImage, dados, ext):
        d = EditorImagem(img, self)
        if d.exec() != QDialog.Accepted:
            return
        a = self.aba
        bruto, e0 = (dados, ext) if dados else codificar(img)
        orig = a.guardar_imagem(bruto, e0)
        final = d.imagem
        nome = orig if not d.tocada else a.guardar_imagem(*codificar(final))
        self.vista.inserir_imagem(nome, orig, final.width() * .75, final.height() * .75)

    def _editar_objeto(self, uid, o):
        a = self.aba
        if o["t"] == "campo":
            pc = self.guia.campos
            pc.atualizar()
            if pc.nome:
                pc.nome.setFocus()
                pc.nome.selectAll()
            return
        if o["t"] == "assinatura":
            d = DialogoAssinatura(self, o)
            if d.exec() == QDialog.Accepted:
                n = com_area_minima({**o, **d.dados()[0]})
                it = self.vista.item_de(uid)
                e = a.estado.trocar(uid, {o["id"]: n})
                e = acomodar(a, e, it.pag, {o["id"]}) or e  # sem espaço, fica em vermelho e o salvamento avisa
                a.aplicar(e, {uid})
            return
        arq = a.imagens.caminho(o["orig"]) if o.get("orig") else None
        orig = pintura.abrir_imagem(arq) if arq and arq.is_file() else None
        d = EditorImagem(a.imagens.pegar(o["img"]), self, orig, editando=True)
        if d.exec() == QDialog.Accepted:
            antes, img = a.imagens.pegar(o["img"]), d.imagem
            k = o["w"] / antes.width()
            w, h = img.width() * k, img.height() * k
            c = pintura.ret(o).center()
            a.mudar_objs(uid, {o["id"]: {**o, "img": a.guardar_imagem(*codificar(img)), "x": c.x() - w / 2, "y": c.y() - h / 2, "w": w, "h": h}})

    # ================================================================ comentários
    def _editar_nota(self, uid, o):
        chave = "texto" if o["t"] == "nota" else "nota"
        existe = any(x["id"] == o["id"] for x in self.aba.estado.da_pagina(uid))
        d = QDialog(self)
        d.setWindowTitle(tr("Comentário"))
        d.setMinimumSize(380, 240)
        v = QVBoxLayout(d)
        t = QPlainTextEdit(o.get(chave, ""))
        t.setPlaceholderText(tr("Escreva o comentário"))
        v.addWidget(t)
        h = QHBoxLayout()
        if existe and o.get(chave):
            x = QPushButton(tr("Excluir comentário"))
            x.clicked.connect(lambda: d.done(2))
            h.addWidget(x)
        h.addStretch()
        c, s = QPushButton(tr("Cancelar")), QPushButton(tr("Salvar"))
        s.setObjectName("principal")
        c.clicked.connect(d.reject)
        s.clicked.connect(d.accept)
        tema.atalho(d, "Ctrl+Return", d.accept)
        h.addWidget(c)
        h.addWidget(s)
        v.addLayout(h)
        r = d.exec()
        texto = "" if r == 2 else t.toPlainText().strip()
        if r == QDialog.Rejected:
            return
        if o["t"] == "nota" and not texto:
            if existe:
                self.aba.mudar_objs(uid, {o["id"]: None})
        elif existe:
            self.aba.mudar_objs(uid, {o["id"]: {**o, chave: texto}})
        else:
            self.aba.somar_objs(uid, [{**o, chave: texto}])

    # ================================================================ assinatura
    def assinatura(self):
        if not self.aba:
            return
        self._preparar()
        d = DialogoAssinatura(self)
        if d.exec() == QDialog.Accepted:
            self.inserir_assinaturas(d.dados(), *d.medidas(), d.disposicao.currentIndex() == 0)

    def inserir_assinaturas(self, dados, w, reserva, lado=True, sem_lugar=None):
        a, v = self.aba, self.vista
        i = v.atual
        pag = a.estado.pags[i]
        tam = {**ESTILOS["assinatura"], **self.cfg["ferramentas"].get("assinatura", {})}["tam"]
        blocos, total = montar_blocos(dados, w, reserva, lado, pag.tam[0] - 56, tam)
        r = achar_lugar(a, pag, total.width(), total.height())
        e = a.estado

        def criar(pag, dado, ret):
            return {**v.novo_objeto("assinatura", **dado, reserva=reserva, **v.caixa_vista(pag, ret)), "tam": tam}
        if r is not None:
            novos = [criar(pag, d, b.translated(r.topLeft())) for d, b in blocos]
            e = e.com_objs(pag.uid, e.da_pagina(pag.uid) + tuple(novos))
        else:
            if (sem_lugar or self._sem_lugar(i)) != "nova":
                return
            larg = max(pag.tam[0], total.width() + 56)
            alt = max(pag.tam[1], max(b.height() for _, b in blocos) + 100)
            grupos, topo = [], None  # muitos signatários: quantas páginas forem precisas
            for d, b in blocos:
                if topo is None or b.bottom() - topo > alt - 100:
                    grupos.append([])
                    topo = b.top()
                grupos[-1].append((d, b.translated((larg - total.width()) / 2, 60 - topo)))
            novos = []
            for k, grupo in enumerate(grupos):
                p = nova_pagina_branca(larg, alt)
                e = e.com_pags(e.pags[: i + 1 + k] + (p,) + e.pags[i + 1 + k:])
                objs = [criar(p, d, b) for d, b in grupo]
                e = e.com_objs(p.uid, tuple(objs))
                if not k:
                    pag, novos = p, objs
        a.aplicar(e, None if e.pags != a.estado.pags else {pag.uid})
        v.definir_ferramenta("selecionar")
        it = v.item_de(pag.uid)
        v.mostrar(it.i, pintura.caixa(novos[0]))
        v.selecionar(pag.uid, [o["id"] for o in novos])

    def _sem_lugar(self, i):
        m = QMessageBox(QMessageBox.Question, tr("Espaço para assinatura"), tr("A página {0} não tem espaço livre para o selo do gov.br ({1}).", i + 1, AREA_TEXTO), parent=self)
        m.setInformativeText(tr("O app não consegue empurrar o texto que já existe no PDF. Posso criar uma página para as assinaturas logo depois desta."))
        n = m.addButton(tr("Criar nova página"), QMessageBox.AcceptRole)
        m.addButton(tr("Cancelar"), QMessageBox.RejectRole)
        m.exec()
        return "nova" if m.clickedButton() is n else "cancelar"

    def _reposicionar(self):
        """Botão "Achar lugar livre"."""
        a, v = self.aba, self.vista
        o, it = v.selecionados()[0], v.item_de(v.sel_uid)
        if not problema(a, it.pag, o, a.estado.da_pagina(it.pag.uid)):
            self.avisar(tr("A área do selo já está livre."))
            return
        self._corrigir_assinaturas([(it, o, "")])

    def _corrigir_assinaturas(self, ruins):
        """Leva cada assinatura para onde o selo cabe: na mesma página ou em uma nova, logo depois."""
        a, v = self.aba, self.vista
        e, novas = a.estado, {}
        for it, o, _ in ruins:
            n = acomodar(a, e, it.pag, {o["id"]})
            if n is None and it.pag.uid in novas:  # tenta a página já criada para esta
                p = novas[it.pag.uid]
                n = self._levar(e, it.pag, p, o)
            if n is None:
                p = novas[it.pag.uid] = nova_pagina_branca(max(it.pag.tam[0], o["w"] + 270), max(it.pag.tam[1], 260))
                k = next(i for i, x in enumerate(e.pags) if x.uid == it.pag.uid) + 1
                n = self._levar(e.com_pags(e.pags[:k] + (p,) + e.pags[k:]), it.pag, p, o)
            e = n
        a.aplicar(e, None if novas else {it.pag.uid for it, *_ in ruins})
        o = ruins[0][1]
        for it in v.itens:
            n = next((x for x in a.estado.da_pagina(it.pag.uid) if x["id"] == o["id"]), None)
            if n:
                v.mostrar(it.i, pintura.caixa(n))
                v.selecionar(it.pag.uid, [n["id"]])
        self.avisar(tr("Assinatura levada para uma nova página.") if novas else tr("Assinatura levada para um espaço livre."))

    def _levar(self, e, de, para, o):
        n = com_area_minima(o)
        r = achar_lugar(self.aba, para, n["w"], n["h"], objs=e.da_pagina(para.uid))
        if r is None:
            return None
        e = e.trocar(de.uid, {o["id"]: None})
        return e.com_objs(para.uid, e.da_pagina(para.uid) + ({**n, **self.vista.caixa_vista(para, r)},))

    def _conferir_assinaturas(self) -> bool:
        """Antes de gravar: o selo cabe em todos os espaços de assinatura? False cancela."""
        ruins = self.vista.assinaturas_com_problema()
        if not ruins:
            return True
        onde = "\n".join(tr("• {0}, página {1}: ", o['nome'], it.i + 1) + {
            "menor": tr("área menor que o selo"), "girada": tr("assinatura girada"), "ocupada": tr("há conteúdo na área")}[m]
            for it, o, m in ruins[:8])
        m = QMessageBox(QMessageBox.Warning, tr("Espaço para assinatura"), tr("O selo do gov.br não cabe nestes espaços:\n\n") + onde, parent=self)
        m.setInformativeText(tr("Posso levar cada assinatura para o espaço livre mais próximo ou para uma nova página."))
        c = m.addButton(tr("Corrigir e salvar"), QMessageBox.AcceptRole)
        s = m.addButton(tr("Salvar assim mesmo"), QMessageBox.DestructiveRole)
        m.addButton(tr("Cancelar"), QMessageBox.RejectRole)
        m.setDefaultButton(c)
        m.exec()
        if m.clickedButton() is c:
            self._corrigir_assinaturas(ruins)
            return not self.vista.assinaturas_com_problema()
        return m.clickedButton() is s
