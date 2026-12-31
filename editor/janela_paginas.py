"""Menus e ações de páginas, com o reconhecimento de texto."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu,
                               QMessageBox, QProgressBar, QPushButton)

from . import ocr
from .dialogos import DialogoMarca, DialogoNumeros
from .idioma import tr, trn
from .modelo import ler_intervalo
from .pecas import sem_formato
from .pdfio import PdfInvalido, SenhaNecessaria
from .sessao import girar, nova_pagina_branca


class Paginas:
    def _menu_miniaturas(self, pos):
        m = QMenu(self)
        self._acoes_paginas(m, self.guia.painel.paginas_marcadas() or [self.vista.atual])
        m.exec(pos)

    def _menu_paginas(self, m):
        m.clear()
        self._acoes_paginas(m, self.guia.painel.paginas_marcadas() or [self.vista.atual])

    def _acoes_paginas(self, m: QMenu, idx: list[int]):
        n = len(self.aba.estado.pags)
        t = m.addAction(tr("Para a página {0}", idx[0] + 1) if len(idx) == 1 else tr("Para as {0} páginas", len(idx)))
        t.setEnabled(False)
        favorita = self._favoritas(idx)
        m.addAction(tr("Retirar dos favoritos") if favorita else tr("Adicionar aos favoritos"), lambda: self._favoritar(idx))
        m.addSeparator()
        m.addAction(tr("Inserir página em branco antes"), lambda: self._inserir_branca(idx[0]))
        m.addAction(tr("Inserir página em branco depois"), lambda: self._inserir_branca(idx[-1] + 1))
        m.addSeparator()
        m.addAction(tr("Girar para a direita"), lambda: self._girar(idx, 90))
        m.addAction(tr("Girar para a esquerda"), lambda: self._girar(idx, -90))
        m.addAction(tr("Cortar margens…"), lambda: self._medir_paginas("DialogoCortar", idx))
        m.addAction(tr("Mudar o tamanho…"), lambda: self._medir_paginas("DialogoTamanho", idx))
        m.addAction(tr("Mover para…"), lambda: self._mover_para(idx))
        m.addAction(tr("Extrair para um novo PDF…"), lambda: self._extrair(idx))
        m.addAction(tr("Excluir"), lambda: self._excluir(idx)).setEnabled(len(idx) < n)
        m.addSeparator()
        m.addAction(tr("Reconhecer o texto da imagem (OCR)") if len(idx) == 1 else tr("Reconhecer o texto das imagens (OCR)"),
                    lambda: self._ocr_paginas(idx)).setEnabled(not self.guia.leitor.ativo)
        m.addAction(tr("Juntar outro PDF depois…"), lambda: self._juntar(idx[-1] + 1))
        m.addSeparator()
        m.addAction(tr("Para o documento todo")).setEnabled(False)
        for t, D in ((tr("Numerar páginas…"), DialogoNumeros), (tr("Marca-d'água…"), DialogoMarca)):
            m.addAction(t, lambda D=D: self._fixo(D))
        m.addAction(tr("Dividir o documento…"), self._dividir).setEnabled(n > 1)
        m.addAction(tr("Achar páginas vazias ou repetidas…"), self._achar_repetidas).setEnabled(n > 1)
        m.addAction(tr("Reconhecer o texto das páginas escaneadas (OCR)"), self._ocr_documento).setEnabled(not self.guia.leitor.ativo)

    def _favoritas(self, idx) -> bool:
        e = self.aba.estado
        return all(e.pags[i].uid in e.favoritos for i in idx)

    def _favoritar(self, idx):
        """Se todas já são favoritas, tira; senão, põe as que faltam."""
        tirar = self._favoritas(idx)
        if self.vista.favoritar([self.aba.estado.pags[i].uid for i in idx], not tirar):
            n = idx[0] + 1
            if tirar:
                t = tr("Página {0} retirada dos favoritos. Ctrl+Z desfaz.", n) if len(idx) == 1 else tr("{0} páginas retiradas dos favoritos. Ctrl+Z desfaz.", len(idx))
            else:
                t = tr("Página {0} adicionada aos favoritos.", n) if len(idx) == 1 else tr("{0} páginas adicionadas aos favoritos.", len(idx))
            self.avisar(t)

    # ================================================================ páginas escaneadas
    def _faixa_ocr(self):
        f = self.faixa_ocr = QFrame()
        f.setObjectName("faixaOcr")
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 6, 8, 6)
        h.setSpacing(8)
        self.t_ocr = QLabel()
        h.addWidget(self.t_ocr)
        self.p_ocr = QProgressBar()
        self.p_ocr.setTextVisible(False)
        self.p_ocr.setFixedSize(180, 10)
        h.addWidget(self.p_ocr)
        h.addStretch()
        self.b_ocr_doc, self.b_ocr_pag = QPushButton(tr("Reconhecer o PDF todo")), QPushButton(tr("Só esta página"))
        self.b_ocr_nao, self.b_ocr_parar = QPushButton(tr("Agora não")), QPushButton(tr("Parar"))
        self.b_ocr_doc.setObjectName("principal")
        for b, fn in ((self.b_ocr_doc, self._ocr_documento), (self.b_ocr_pag, lambda: self._ocr_paginas([self.vista.atual])),
                      (self.b_ocr_nao, self._ocr_dispensar), (self.b_ocr_parar, self._ocr_parar)):
            b.clicked.connect(lambda _=False, fn=fn: fn())
            b.setFocusPolicy(Qt.TabFocus)
            h.addWidget(b)
        f.hide()
        return f

    def _situar_ocr(self):
        """Mostra o andamento ou, em uma página escaneada, oferece reconhecer o texto."""
        if self._assenta.isActive():
            return
        g = self.guia
        if not (g and g.widget and g.aba and g.vista.itens):
            self.faixa_ocr.hide()
            return
        lendo, a = g.leitor.ativo, g.aba
        oferecer = False
        if not lendo and not a.sem_oferta and not g.vista.montando:
            pag = g.vista.itens[min(g.vista.atual, len(g.vista.itens) - 1)].pag
            oferecer = a.acervo.falta_ler(pag) and a.acervo.documento_escaneado(a.estado.pags)
        for b in (self.b_ocr_doc, self.b_ocr_pag, self.b_ocr_nao):
            b.setVisible(oferecer)
        for w in (self.p_ocr, self.b_ocr_parar):
            w.setVisible(lendo)
        if lendo:
            fim = g.leitor.feitas == g.leitor.total
            self.t_ocr.setText(tr("Guardando o texto reconhecido…") if fim else
                               tr("Reconhecendo o texto: {0} de {1}. Você pode continuar lendo.", g.leitor.feitas, g.leitor.total))
            self.p_ocr.setRange(0, g.leitor.total)
            self.p_ocr.setValue(g.leitor.feitas)
        elif oferecer:
            self.b_ocr_doc.setVisible(len(a.estado.pags) > 1)
            self.t_ocr.setText(tr("Este PDF é escaneado. Reconheça o texto para buscar, copiar e marcar."))
        self.faixa_ocr.setVisible(lendo or oferecer)

    def _ocr_iniciar(self, pags, so_escaneadas=False):
        g = self.guia
        if not pags or g.leitor.ativo:
            return
        erro = ocr.motivo_indisponivel()
        if erro:
            QMessageBox.warning(self, tr("Reconhecer texto"), erro)
            return
        if not self._ocr_idioma() or g.aba.assinado and not g.aba.pedir_copia():
            return
        g.leitor.iniciar(pags, so_escaneadas)
        self._situar_ocr()

    def _ocr_idioma(self) -> bool:
        """Sem português no Windows, os acentos saem errados: a pessoa decide antes, uma vez a cada abertura do app."""
        outro = "" if getattr(self, "_sem_pt", False) else ocr.sem_o_idioma()
        if not outro:
            return True
        m = QMessageBox(QMessageBox.Warning, tr("Reconhecer texto"), tr("Seu Windows não tem o português para reconhecer texto."), parent=self)
        m.setInformativeText(tr("O idioma usado será: {0}. Em textos em português, acentos e palavras podem sair errados.\n\n"
                             "Para instalar, abra as Configurações do Windows, vá em Hora e idioma, depois em Idioma, e adicione Português (Brasil).", outro))
        s = m.addButton(tr("Reconhecer assim mesmo"), QMessageBox.AcceptRole)
        m.setDefaultButton(m.addButton(tr("Cancelar"), QMessageBox.RejectRole))
        m.exec()
        self._sem_pt = m.clickedButton() is s
        return self._sem_pt

    def _ocr_paginas(self, idx):
        self._ocr_iniciar([p for i in idx if (p := self.aba.estado.pags[i]).src != "branco"])

    def _ocr_documento(self):
        a, i = self.aba, self.vista.atual
        pags = a.estado.pags[i:] + a.estado.pags[:i]  # a página aberta primeiro
        self._ocr_iniciar([p for p in pags if p.src != "branco" and (p.src, p.idx) not in a.acervo.lidas], True)

    def _ocr_parar(self):
        g = self.guia
        n = g.leitor.interromper()
        self._ocr_atualizar(g)
        self.avisar(trn(n, "Reconhecimento interrompido. {0} página com o texto pronto.", "Reconhecimento interrompido. {0} páginas com o texto pronto.") if n else tr("Reconhecimento interrompido."))

    def _ocr_dispensar(self):
        self.aba.sem_oferta = True
        self.aba.persistir()
        self._situar_ocr()

    def _ocr_leu(self, a, pag):
        lidos = [g for g in self.guias if g.aba is a and g.vista]
        for g in lidos:
            g.vista.leu_pagina(pag)
        if lidos:
            a.leu_pagina(pag)
        if self.aba is a:
            self._situar_ocr()

    def _ocr_atualizar(self, g):
        g.vista.conferir_texto()
        if g is self.guia:
            self._situar_ocr()
        if g.painel.campo.text().strip() and g.painel.b_ocr.isVisibleTo(g.painel):
            g.painel.procurar()

    def _ocr_acabou(self, a, n, erro):
        lidos = [g for g in self.guias if g.aba is a and g.vista]
        if not lidos:
            return
        for g in lidos:
            self._ocr_atualizar(g)
            if n and g.par and g.par.comparacao:
                g.par.comparacao.mexeu()
        if erro:
            QMessageBox.warning(self, tr("Reconhecer texto"), (tr("Não foi possível reconhecer todas as páginas.") if n else tr("Não foi possível reconhecer o texto.")) + f"\n{erro}")
        elif n:
            self.avisar(trn(n, "Texto reconhecido em {0} página. Confira os números ao copiar, porque o OCR pode errar.",
                            "Texto reconhecido em {0} páginas. Confira os números ao copiar, porque o OCR pode errar."))
        else:
            self.avisar(tr("Nenhuma página escaneada sem texto."))

    # ================================================================ páginas
    def _pags(self, nova, ir=None, marcar=(), favoritos=None, falas=None):
        a = self.aba
        self.vista.terminar_texto()
        e = a.estado.com_pags(nova)
        a.aplicar(replace(e, favoritos={**e.favoritos, **(favoritos or {})}, falas={**e.falas, **(falas or {})}) if favoritos or falas else e)
        if ir is not None:
            self.vista.ir_para(ir)
        if marcar:
            self.guia.painel.marcar(marcar)
        self._situar_pagina()

    def _inserir_branca(self, i):
        p = self.aba.estado.pags
        ref = p[max(0, min(i - 1 if i else 0, len(p) - 1))]
        self._pags(p[:i] + (nova_pagina_branca(*ref.tam),) + p[i:], i, [i])

    def _girar(self, idx, g):
        s = set(idx)
        self._pags([girar(p, g) if i in s else p for i, p in enumerate(self.aba.estado.pags)], marcar=idx)

    def _medir_paginas(self, qual, idx):
        """Cortar margens e mudar o tamanho."""
        from . import janela_medidas
        a = self.aba
        self._preparar()
        i = self.vista.atual if self.vista.atual in idx else idx[0]
        d = getattr(janela_medidas, qual)(a, i, idx, self)
        d.exec()
        d.deleteLater()
        if d.novo is None:
            return
        a.aplicar(d.novo)
        if a.estado is not d.novo:  # o PDF é assinado, e a pessoa não quis editar uma cópia
            return
        self.vista.ir_para(i)
        self.guia.painel.marcar(idx)
        self._situar_pagina()
        n = abs(d.quantas)
        self.avisar(trn(n, "{0} página inteira de novo. Ctrl+Z desfaz.", "{0} páginas inteiras de novo. Ctrl+Z desfaz.") if d.quantas < 0 else
                    trn(n, "Margens cortadas em {0} página. Ctrl+Z desfaz.", "Margens cortadas em {0} páginas. Ctrl+Z desfaz.") if qual == "DialogoCortar" else
                    trn(n, "Tamanho mudado em {0} página. Ctrl+Z desfaz.", "Tamanho mudado em {0} páginas. Ctrl+Z desfaz."))

    def _excluir(self, idx):
        s = set(idx)
        self._pags([p for i, p in enumerate(self.aba.estado.pags) if i not in s], min(idx[0], len(self.aba.estado.pags) - len(s) - 1))
        self.avisar(trn(len(s), "{0} página excluída. Ctrl+Z desfaz.", "{0} páginas excluídas. Ctrl+Z desfaz."))

    def _achar_repetidas(self):
        from .repetidas import DialogoRepetidas
        self._preparar()
        d = DialogoRepetidas(self.aba, self)
        if d.exec() == QDialog.Accepted and (idx := d.marcadas()):
            self._excluir(idx)
        d.deleteLater()

    def _mover_paginas(self, idx, destino):
        p, s = self.aba.estado.pags, set(idx)
        antes = [x for i, x in enumerate(p[:destino]) if i not in s]
        depois = [x for i, x in enumerate(p[destino:], destino) if i not in s]
        nova = antes + [p[i] for i in idx] + depois
        if tuple(nova) != p:
            self._pags(nova, len(antes), range(len(antes), len(antes) + len(idx)))

    def _mover_para(self, idx):
        n = len(self.aba.estado.pags)
        k, ok = QInputDialog.getInt(self, tr("Mover páginas"), tr("Nova posição (1 a {0}):", n - len(idx) + 1), idx[0] + 1, 1, n - len(idx) + 1)
        if ok:
            resto = [i for i in range(n) if i not in set(idx)]
            self._mover_paginas(idx, resto[k - 1] if k - 1 < len(resto) else n)

    def _juntar(self, i):
        nomes, _ = QFileDialog.getOpenFileNames(self, tr("Juntar PDF"), str(self.aba.caminho.parent) if self.aba.caminho else "", "PDF (*.pdf)")
        novas = []
        for n in nomes:
            senha = None
            while True:
                try:
                    novas += self.aba.inserir_pdf(n, senha)
                    break
                except SenhaNecessaria:
                    senha = self._pedir_senha(Path(n).name, senha is not None)
                    if senha is None:
                        break
                except (PdfInvalido, OSError) as e:
                    QMessageBox.warning(self, tr("Juntar PDF"), f"{Path(n).name}\n{e}")
                    break
        if novas:
            p = self.aba.estado.pags
            self._pags(p[:i] + tuple(novas) + p[i:], i, range(i, i + len(novas)), self.aba.acervo.favoritos(novas), self.aba.acervo.falas(novas))

    def _extrair(self, idx):
        a = self.aba
        self._preparar()
        quais = {a.estado.pags[i].uid for i in idx}
        if self.vista.assinaturas_com_problema(quais):
            QMessageBox.warning(self, tr("Extrair páginas"), tr("O selo do gov.br não cabe em um espaço de assinatura destas páginas.\n"
                                "Selecione a assinatura em vermelho, use “Achar lugar livre” e tente de novo."))
            return
        nome = f"{Path(a.nome).stem} - {tr('página {0}', idx[0] + 1) if len(idx) == 1 else tr('páginas')}.pdf"
        n, _ = QFileDialog.getSaveFileName(self, tr("Extrair páginas"), str((a.caminho.parent if a.caminho else Path.home()) / nome), "PDF (*.pdf)")
        if n:
            p = Path(n if n.lower().endswith(".pdf") else n + ".pdf")
            if self._aberto(p):
                QMessageBox.warning(self, tr("Extrair páginas"), tr("Esse arquivo está aberto no app, e só as páginas extraídas ficariam nele. Escolha outro nome."))
                return
            try:
                a.acervo.gravar(a.estado, p, a.imagens, idx)
                self.avisar(tr("Páginas gravadas em {0}", p))
            except Exception as e:
                QMessageBox.warning(self, tr("Extrair páginas"), sem_formato(str(e)))

    def _dividir(self):
        a, n = self.aba, len(self.aba.estado.pags)
        self._preparar()
        if self.vista.assinaturas_com_problema():
            QMessageBox.warning(self, tr("Dividir o documento"), tr("O selo do gov.br não cabe em um espaço de assinatura deste documento.\n"
                                "Selecione a assinatura em vermelho, use “Achar lugar livre” e tente de novo."))
            return
        t, ok = QInputDialog.getText(self, tr("Dividir o documento"), tr("Cada quantas páginas? Ou informe as partes separadas por ponto e vírgula.\n"
                                     "Exemplos:  10   ou   1-12; 13-40; 41-"), text="10")
        if not ok or not t.strip():
            return
        try:
            if t.strip().isdigit():
                k = int(t)
                if k < 1:
                    raise ValueError
                partes = [list(range(i, min(n, i + k))) for i in range(0, n, k)]
            else:
                partes = [ler_intervalo(x, n) for x in t.split(";") if x.strip()]
        except ValueError:
            QMessageBox.warning(self, tr("Dividir o documento"), tr("Não entendi as partes. O documento tem {0} páginas.", n))
            return
        pasta = QFileDialog.getExistingDirectory(self, tr("Pasta para as partes"), str(a.caminho.parent) if a.caminho else "")
        if not pasta:
            return
        destinos = [Path(pasta) / f"{Path(a.nome).stem} - {tr('parte')} {i:0{len(str(len(partes)))}d}.pdf" for i in range(1, len(partes) + 1)]
        abertos = [d.name for d in destinos if self._aberto(d)]
        if abertos:
            QMessageBox.warning(self, tr("Dividir o documento"), tr("“{0}” está aberto no app e seria substituído. Feche a aba ou escolha outra pasta.", abertos[0]))
            return
        ja = [d.name for d in destinos if d.exists()]
        if ja and QMessageBox.question(self, tr("Dividir o documento"), trn(len(ja), "{0} arquivo com esse nome já existe na pasta. Substituir?", "{0} arquivos com esses nomes já existem na pasta. Substituir?")) != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for d, p in zip(destinos, partes):
                a.acervo.gravar(a.estado, d, a.imagens, p)
            self.avisar(trn(len(partes), "{0} arquivo gravado em {1}", "{0} arquivos gravados em {1}", pasta))
        except Exception as e:
            QMessageBox.warning(self, tr("Dividir o documento"), sem_formato(str(e)))
        finally:
            QApplication.restoreOverrideCursor()
