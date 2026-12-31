"""Abrir, salvar, proteger, compactar, converter e fechar PDFs na janela."""
from __future__ import annotations

import os
import shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QStandardPaths, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QFileDialog, QInputDialog, QLineEdit, QMessageBox

from . import anonimizar, campos
from .dialogos import DialogoCompactar, DialogoSenha
from .idioma import tr, trn
from .impressao import DialogoExportar, DialogoImpressao
from .janela_base import Guia
from .modelo import novo_id
from .pecas import sem_formato
from .pdfio import PdfInvalido, SenhaNecessaria
from .sessao import Aba
from .tardio import pymupdf


def documentos() -> Path:
    """A pasta Documentos de verdade, que pode estar no OneDrive ou em outro disco."""
    return Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or Path.home())


ESPERA = 700  # milissegundos sem chegar outro arquivo do Explorador


class Arquivos:
    # ================================================================ abrir
    def abrir(self):
        ini = str(self.guia.caminho.parent) if self.guia and self.guia.caminho else ""
        nomes, _ = QFileDialog.getOpenFileNames(self, tr("Abrir PDF"), ini, "PDF (*.pdf)")
        for n in nomes:
            self.abrir_arquivo(n)

    def abrir_arquivo(self, caminho):
        if caminho:
            caminho = Path(caminho).resolve()
            for i, g in enumerate(self.guias):
                if g.caminho and g.caminho == caminho:
                    if g.pasta != self.guia.pasta:  # senão, já está na tela, talvez pelo outro lado
                        self.abas.setCurrentIndex(i)
                    return
        a = self._ler_pdf(caminho)
        if a:
            if caminho:
                self.sessao.recente(caminho)
            self._nova_guia(a)

    def _ler_pdf(self, caminho) -> Aba | None:
        """Pede a senha, se houver. None se a pessoa desistir ou se o arquivo não servir."""
        senha = None
        while True:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            erro = None
            try:
                a = Aba.nova(self.sessao.abas_dir, caminho, senha)
            except SenhaNecessaria:
                a = None
            except (PdfInvalido, OSError) as e:
                erro = str(e) if isinstance(e, PdfInvalido) else tr("Não foi possível ler o arquivo.\n{0}", e.strerror or e)
            except (RuntimeError, ValueError, KeyError, pymupdf.mupdf.FzErrorBase):  # abre, mas alguma parte de que o app precisa se perdeu
                erro = tr("O arquivo não é um PDF válido ou está danificado.")
            finally:
                QApplication.restoreOverrideCursor()
            if erro:
                self._nao_abriu(caminho, erro)
                return None
            if a:
                return a
            senha = self._pedir_senha(caminho.name, senha is not None)
            if senha is None:
                return None

    def _nao_abriu(self, caminho: Path, erro: str):
        from .reparar import tem_partes
        texto = sem_formato(f"{caminho.name}\n{erro}")
        if not tem_partes(caminho):
            QMessageBox.warning(self, tr("Abrir PDF"), texto)
            return
        m = QMessageBox(QMessageBox.Warning, tr("Abrir PDF"), texto, parent=self)
        reparar = m.addButton(tr("Tentar reparar…"), QMessageBox.ActionRole)
        m.setDefaultButton(m.addButton(tr("Fechar"), QMessageBox.RejectRole))
        m.exec()
        if m.clickedButton() is reparar:
            self.reparar(caminho)

    def reparar(self, caminho=None):
        """Recupera um PDF estragado em uma cópia, que abre em uma aba."""
        from .copias import DialogoReparar
        titulo = tr("Reparar PDF")
        if not caminho:
            caminho, _ = QFileDialog.getOpenFileName(self, titulo, "", "PDF (*.pdf)")
        if not caminho:
            return
        caminho = Path(caminho)
        de = SimpleNamespace(caminho=caminho, nome=caminho.name)
        d = DialogoReparar(caminho, lambda d: self._guardar_copia(de, d.feito, titulo, tr("Salvar a cópia"), tr("reparado"), d),
                           lambda errou: self._pedir_senha(caminho.name, errou), self)
        d.exec()
        d.deleteLater()
        if d.salvo:
            self.abrir_arquivo(d.salvo)

    def dados_do_arquivo(self):
        from .dados import DialogoDados
        if not self.aba:
            return
        self._preparar()
        d = DialogoDados(self.aba, self)
        d.exec()
        d.deleteLater()
        if d.novo:
            self.aba.aplicar(d.novo)
            if self.aba.estado is d.novo:
                self.avisar(tr("Dados do arquivo mudados. Eles vão para o PDF quando você salvar."))

    def achatar(self):
        from .copias import DialogoAchatar
        a, titulo = self.aba, tr("Achatar em uma cópia")
        if not a:
            return
        self._preparar()
        if anonimizar.ha(a.estado):
            QMessageBox.information(self, titulo, tr("Há conteúdo marcado para anonimizar. Salve o documento primeiro e depois faça a cópia."))
            return
        if not self._conferir_assinaturas():
            return
        d = DialogoAchatar(a, lambda d: self._guardar_copia(a, d.feito, titulo, tr("Salvar a cópia"), tr("achatado"), d), self)
        d.exec()
        d.deleteLater()
        if d.salvo:
            self.avisar(tr("Cópia salva em {0}", d.salvo))

    def _nova_guia(self, a: Aba):
        g = Guia(aba=a)
        self.guias.append(g)
        self.abas.blockSignals(True)
        i = self.abas.addTab(a.nome)
        self.abas.setCurrentIndex(i)
        self.abas.blockSignals(False)
        self._rotular(i)
        self._trocou()

    def _pedir_senha(self, nome, errou):
        t, ok = QInputDialog.getText(self, tr("PDF protegido"), (tr("Senha incorreta. Tente de novo.\n") if errou else "")
                                     + tr("Digite a senha de “{0}”:", nome), QLineEdit.Password)
        return t if ok else None

    def _pedir_copia(self, a: Aba) -> bool:
        m = QMessageBox(QMessageBox.Warning, tr("PDF assinado"), tr("Este PDF tem assinatura digital."), parent=self)
        m.setInformativeText(tr("Qualquer edição pode invalidar a assinatura. Quer editar uma cópia? O original não será alterado."))
        s = m.addButton(tr("Editar uma cópia"), QMessageBox.AcceptRole)
        m.addButton(tr("Não editar"), QMessageBox.RejectRole)
        m.exec()
        if m.clickedButton() is s:
            a.desvincular()
            return True
        return False

    # ================================================================ salvar
    def _preparar(self):
        if self.vista:
            foco = self.focusWidget()
            if foco and self.guia.campos.isAncestorOf(foco):
                self.vista.setFocus()  # guarda o que estava sendo digitado no painel
            self.vista.terminar_texto()
            self.vista.terminar_campo()

    def _aberto(self, p: Path) -> bool:
        """O arquivo está aberto em alguma aba? Gravar por cima dele estragaria o que a aba mostra."""
        p = Path(p).resolve()
        return any(g.caminho and Path(g.caminho).resolve() == p for g in self.guias)

    def _confirmar_anon(self, a: Aba, escolher: bool):
        """Explica o que será apagado. Devolve "copia", "aqui" ou None (cancelou)."""
        n = anonimizar.ha(a.estado)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            onde, tudo = anonimizar.repeticoes(a.acervo, a.estado)
            anexos, cortadas = a.acervo.anexos(), sum(map(a.acervo.cortada, a.estado.pags))
        finally:
            QApplication.restoreOverrideCursor()
        m = QMessageBox(QMessageBox.Warning, tr("Anonimizar"), tr("O conteúdo marcado será apagado do arquivo para sempre.")
                        if escolher else tr("Salvar e apagar para sempre o conteúdo marcado?"), parent=self)
        t = [trn(n, "{0} área marcada.", "{0} áreas marcadas.") + " " +
             tr("Texto e imagem sob a tarja saem do PDF. Comentários e campos em que ela toca saem por inteiro. Depois de salvar, não dá para desfazer.")]
        if escolher:
            t.append(tr("Salvar uma cópia mantém o arquivo original como está, com o conteúdo."))
        if onde:
            linhas = []
            for x, ps in list(onde.items())[:4]:
                ps = [str(k) for k in ps]
                linhas.append("• " + trn(len(ps), "“{1}”: página {2}", "“{1}”: páginas {2}", x[:40] + ("…" if len(x) > 40 else ""),
                                         ", ".join(ps[:8]) + ("…" if len(ps) > 8 else "")))
            if len(onde) > 4:
                linhas.append(tr("• e mais {0}", len(onde) - 4))
            t.append(tr("Atenção: ainda aparece sem marcação:\n") + "\n".join(linhas))
        if not tudo:
            t.append(tr("O documento é grande e não deu tempo de procurar repetições em todas as páginas. Use a busca para conferir."))
        if anexos:
            t.append(trn(anexos, "O PDF tem {0} anexo, que não será alterado.", "O PDF tem {0} anexos, que não serão alterados."))
        if cortadas:
            t.append(trn(cortadas, "Em {0} página, uma parte foi cortada: ela não aparece, mas continua no arquivo. Para vê-la, abra Cortar margens, no menu Páginas.",
                         "Em {0} páginas, uma parte foi cortada: ela não aparece, mas continua no arquivo. Para vê-la, abra Cortar margens, no menu Páginas."))
        m.setInformativeText("\n\n".join(t))
        e = a.estado
        dados = QCheckBox(tr("Apagar também autor, título, favoritos, anotações da apresentação e outros dados do arquivo") if e.favoritos and e.falas else
                          tr("Apagar também autor, título, anotações da apresentação e outros dados do arquivo") if e.falas else
                          tr("Apagar também autor, título, favoritos e outros dados do arquivo") if e.favoritos else
                          tr("Apagar também autor, título e outros dados do arquivo"), m)  # com dono, vive tanto quanto o aviso
        dados.setChecked(True)
        m.setCheckBox(dados)
        if escolher:
            copia = m.addButton(tr("Salvar uma cópia…"), QMessageBox.AcceptRole)
            aqui = m.addButton(tr("Apagar no original"), QMessageBox.DestructiveRole)
        else:
            copia, aqui = None, m.addButton(tr("Apagar e salvar"), QMessageBox.AcceptRole)
        na_pagina = next((x for x, ps in onde.items() if any(isinstance(k, int) for k in ps)), None)  # a busca não lê comentários
        ver = m.addButton(tr("Ver as repetições"), QMessageBox.ActionRole) if na_pagina else None
        x = m.addButton(tr("Cancelar"), QMessageBox.RejectRole)
        m.setDefaultButton(ver or copia or aqui)
        m.setEscapeButton(x)
        m.exec()
        b = m.clickedButton()
        self._anon_dados = dados.isChecked()
        m.deleteLater()
        if ver and b is ver:
            self._buscar_para_anon(na_pagina)
            return None
        return "copia" if copia and b is copia else "aqui" if b is aqui else None

    def salvar(self) -> bool:
        g = self.guia
        if not g or not g.aba:
            return False
        self._preparar()
        a = g.aba
        if not a.caminho:
            return self.salvar_como()
        if not a.caminho.exists():
            QMessageBox.information(self, tr("Salvar"), tr("O arquivo original foi movido ou apagado. Escolha onde salvar."))
            return self.salvar_como()
        if not a.sujo:
            self.avisar(tr("Tudo já está salvo."))
            return True
        if a.original_mudou():
            m = QMessageBox(QMessageBox.Warning, tr("Salvar"), tr("O arquivo original foi alterado por outro programa."), parent=self)
            m.setInformativeText(tr("Se você substituir, as alterações feitas fora daqui serão perdidas."))
            outro = m.addButton(tr("Salvar com outro nome"), QMessageBox.AcceptRole)
            sub = m.addButton(tr("Substituir"), QMessageBox.DestructiveRole)
            m.addButton(tr("Cancelar"), QMessageBox.RejectRole)
            m.setDefaultButton(outro)
            m.exec()
            if m.clickedButton() is outro:
                return self.salvar_como()
            if m.clickedButton() is not sub:
                return False
        if anonimizar.ha(a.estado):
            como = self._confirmar_anon(a, True)
            if como == "copia":
                return self.salvar_como(confirmado=True)
            if como is None:
                return False
        return self._gravar(a, a.caminho)

    def salvar_como(self, confirmado=False, senha=None) -> bool:
        a = self.aba
        if not a:
            return False
        self._preparar()
        ini = a.caminho or (a.lugar or documentos()) / a.nome
        anon = anonimizar.ha(a.estado)
        if anon or senha:
            ini = ini.with_name(f"{ini.stem} ({tr('anonimizado') if anon else tr('protegido')}).pdf")
        n, _ = QFileDialog.getSaveFileName(self, tr("Salvar como"), str(ini), "PDF (*.pdf)")
        if not n:
            return False
        p = Path(n if n.lower().endswith(".pdf") else n + ".pdf")
        if any(g.pasta != self.guia.pasta and g.caminho == p for g in self.guias):
            QMessageBox.warning(self, tr("Salvar como"), tr("Esse arquivo está aberto em outra aba. Escolha outro nome."))
            return False
        if anon and not confirmado and self._confirmar_anon(a, False) is None:
            return False
        if self._gravar(a, p, senha):
            self.sessao.recente(p)
            return True
        return False

    def _reabrir(self, g: Guia, p: Path, senha) -> bool:
        """Troca a cópia de trabalho pelo arquivo salvo: nada do conteúdo antigo fica no app, nem no desfazer."""
        nova = Aba.nova(self.sessao.abas_dir, p, senha)
        nova.sem_oferta = g.aba.sem_oferta
        self._arq_capa(p).unlink(missing_ok=True)
        atual, antiga, todas = g is self.guia, g.aba, [g, *self.irmas(g)]
        for x in todas:
            self._tirar_vista(x)
        antiga.fechar(True)
        for x in todas:
            x.aba, x.leitor = nova, None
        self._carregar(g)
        if atual:
            self._mostrar()
            self._situar_painel()
            g.vista.setFocus()
        for x in todas:
            self._rotular(self.guias.index(x))
        self._situar()
        self._gravar_sessao()
        self._marcar_ferramenta(g.vista.ferramenta)

    def _gravar(self, a: Aba, p: Path, senha=None) -> bool:
        if not self._conferir_assinaturas():
            return False
        if anonimizar.ha(a.estado) or senha is not None:
            return self._gravar_e_trocar(a, p, senha)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        erro = ""
        try:
            a.salvar(p)
            for g in self.guias:
                if g.aba is a and g.vista:
                    g.vista.conferir_texto()
        except PermissionError:
            erro = tr("O arquivo está aberto em outro programa ou a pasta não permite gravação. Feche o outro programa ou salve com outro nome.")
        except Exception as e:
            erro = tr("{0}\n\nO arquivo original não foi alterado, e suas edições continuam guardadas no app.", e)
        finally:
            QApplication.restoreOverrideCursor()
        if erro:
            QMessageBox.warning(self, tr("Não foi possível salvar"), sem_formato(erro))
            return False
        faltam = campos.faltando(a.estado) if campos.iniciado(a.estado) else []
        self.avisar(tr("Salvo em {0}", p) + (tr(". Falta responder: {0}", ", ".join(faltam[:4]) + ("…" if len(faltam) > 4 else "")) if faltam else ""))
        return True

    def _gravar_e_trocar(self, a: Aba, p: Path, senha) -> bool:
        """Salvamentos que não podem deixar rastro da versão anterior: anonimizar e mudar a senha."""
        g, n = self.guia, anonimizar.ha(a.estado)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        erro = ""
        try:
            g.leitor.parar()
            a.acervo.gravar(a.estado, p, a.imagens, dados=self._anon_dados, senha=senha)
        except PermissionError:
            erro = tr("O arquivo está aberto em outro programa ou a pasta não permite gravação. Feche o outro programa ou salve com outro nome.")
        except Exception as e:
            erro = tr("{0}\n\nNada foi alterado, e suas edições continuam guardadas no app.", e)
        else:
            try:
                self._reabrir(g, p, a.acervo.senhas.get("base") if senha is None else senha or None)
            except Exception as e:
                erro = tr("O arquivo foi salvo em {0}, mas não consegui reabri-lo aqui.\n{1}\n\nFeche esta aba sem salvar e abra o arquivo de novo.", p, e)
        finally:
            QApplication.restoreOverrideCursor()
        if erro:
            QMessageBox.warning(self, tr("Não foi possível concluir"), sem_formato(erro))
            return False
        self.avisar(tr("Conteúdo apagado e arquivo salvo em {0}", p) if n else
                    tr("Senha retirada. Salvo em {0}", p) if senha == "" else tr("Protegido com senha. Salvo em {0}", p))
        return True

    def proteger(self):
        a = self.aba
        if not a:
            return
        self._preparar()
        if a.assinado and not self._pedir_copia(a):
            return
        tem = bool(a.caminho and a.caminho.exists())
        d = DialogoSenha(bool(a.acervo.senhas.get("base")), tem, self)
        if d.exec() != QDialog.Accepted:
            return
        if d.como == "copia" or not tem:
            self.salvar_como(senha=d.senha)
            return
        if a.original_mudou():
            QMessageBox.warning(self, tr("Proteger com senha"), tr("O arquivo original foi alterado por outro programa. Salve uma cópia protegida, com outro nome."))
            return
        if anonimizar.ha(a.estado) and self._confirmar_anon(a, False) is None:
            return
        self._gravar(a, a.caminho, d.senha)

    def copia_sem_falas(self):
        """Uma cópia para enviar: as anotações da apresentação ficam só no original."""
        a = self.aba
        if not a:
            return
        self._preparar()
        titulo, ini = tr("Cópia sem as anotações da apresentação"), a.caminho or documentos() / a.nome
        if anonimizar.ha(a.estado):
            QMessageBox.information(self, titulo, tr("Há conteúdo marcado para anonimizar. Salve o documento primeiro e depois faça a cópia."))
            return
        if not self._conferir_assinaturas():
            return
        n, _ = QFileDialog.getSaveFileName(self, titulo, str(ini.with_name(f"{ini.stem} ({tr('sem anotações')}).pdf")), "PDF (*.pdf)")
        if not n:
            return
        p = Path(n if n.lower().endswith(".pdf") else n + ".pdf")
        if self._aberto(p):
            QMessageBox.warning(self, titulo, tr("Esse arquivo está aberto no app. Escolha outro nome."))
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        erro = ""
        try:
            a.acervo.gravar(replace(a.estado, falas={}), p, a.imagens)
        except PermissionError:
            erro = tr("O arquivo está aberto em outro programa ou a pasta não permite gravação. Feche o outro programa ou salve com outro nome.")
        except Exception as x:
            erro = str(x)
        finally:
            QApplication.restoreOverrideCursor()
        if erro:
            QMessageBox.warning(self, titulo, erro)
        else:
            self.avisar(tr("Cópia salva em {0}", p) + (". " + tr("A assinatura digital perde a validade na cópia; guarde também o original.") if a.assinado else ""))

    def compactar(self):
        a = self.aba
        if not a:
            return
        self._preparar()
        if anonimizar.ha(a.estado):
            QMessageBox.information(self, tr("Compactar"), tr("Há conteúdo marcado para anonimizar. Salve o documento primeiro e depois compacte."))
            return
        if not self._conferir_assinaturas():
            return
        if p := self._compactar(a):
            self.avisar(tr("Cópia compacta salva em {0}", p))

    def _compactar(self, a: Aba) -> Path | None:
        d = DialogoCompactar(a, self)
        if d.exec() != QDialog.Accepted:
            return None
        try:
            return self._guardar_copia(a, d.feito, tr("Compactar"), tr("Salvar a cópia compacta"), tr("compacto"))
        finally:
            d.feito.unlink(missing_ok=True)

    def _guardar_copia(self, a: Aba, feito: Path, titulo, pergunta, sufixo, pai=None) -> Path | None:
        """Pergunta onde salvar o arquivo já pronto em `feito`."""
        pai = pai or self
        ini = a.caminho or documentos() / a.nome
        n, _ = QFileDialog.getSaveFileName(pai, pergunta, str(ini.with_name(f"{ini.stem} ({sufixo}).pdf")), "PDF (*.pdf)")
        try:
            if not n:
                return None
            p = Path(n if n.lower().endswith(".pdf") else n + ".pdf")
            if self._aberto(p):
                QMessageBox.warning(pai, titulo, tr("Esse arquivo está aberto no app. Escolha outro nome."))
                return None
            tmp = p.with_name(f".~{novo_id()}.pdf")
            try:
                shutil.copyfile(feito, tmp)
                os.replace(tmp, p)
            finally:
                tmp.unlink(missing_ok=True)
            return p
        except OSError as e:
            QMessageBox.warning(pai, titulo, tr("Não foi possível salvar.\n{0}", e.strerror or e))
            return None

    def _fixo(self, Dialogo):
        a = self.aba
        self._preparar()
        d = Dialogo(a, self.vista.atual, self)
        if d.exec() == QDialog.Accepted and d.fixos != a.estado.fixos:
            a.aplicar(replace(a.estado, fixos=d.fixos), set())

    # ================================================================ fechar
    def fechar_guia(self, i):
        if not 0 <= i < len(self.guias):
            return
        g = self.guias[i]
        if g.vista:
            g.vista.terminar_texto()
            g.vista.terminar_campo()
        if g.sujo and not self.irmas(g):  # com o PDF também no outro lado, nada se perde
            self.abas.setCurrentIndex(i)
            m = QMessageBox(QMessageBox.Question, tr("Fechar PDF"), tr("Salvar as alterações em “{0}”?", g.nome), parent=self)
            m.setInformativeText(tr("Se não salvar, as edições feitas aqui serão descartadas."))
            s = m.addButton(tr("Salvar"), QMessageBox.AcceptRole)
            c = m.addButton(tr("Salvar como…"), QMessageBox.AcceptRole)
            n = m.addButton(tr("Não salvar"), QMessageBox.DestructiveRole)
            x = m.addButton(tr("Cancelar"), QMessageBox.RejectRole)
            m.setDefaultButton(s)
            m.setEscapeButton(x)
            m.exec()
            b = m.clickedButton()
            if b is s and not self.salvar() or b is c and not self.salvar_como() or b not in (s, c, n):
                return
        outra = g.par.outra(g) if g.par else None
        self.abas.blockSignals(True)
        if outra:
            g.par.desfazer()
            if g is self.guia:
                self.abas.setCurrentIndex(self.guias.index(outra))  # o outro lado ocupa a janela
        i = self.guias.index(g)
        self.guias.pop(i)
        self.abas.removeTab(i)
        self.abas.blockSignals(False)
        if outra:
            self._rotular(self.guias.index(outra))
        self._desmontar(g, True)
        self._trocou()

    def _tirar_vista(self, g: Guia):
        if g.par and g.par.comparacao:
            g.par.comparacao.pausar()
        if g.widget:
            if not self.irmas(g):
                g.leitor.parar()
            g.painel.encerrar()
            g.vista.encerrar()
            g.visao = g.aba.visao = g.guardar_posicao()
            g.posicionada = False
            self.pilha.removeWidget(g.widget)
            g.widget.hide()
            g.widget.setParent(None)  # pode estar em um dos lados, e não na pilha
            g.widget.deleteLater()
            g.widget = g.vista = g.painel = g.campos = None

    def _desmontar(self, g: Guia, apagar):
        """`g` já saiu de `guias`. O PDF só fecha com a última aba dele."""
        self._tirar_vista(g)
        if self.irmas(g):
            return
        if g.aba:
            g.aba.fechar(apagar)
        elif apagar:
            shutil.rmtree(g.pasta, ignore_errors=True)

    # ================================================================ imprimir
    def imprimir(self):
        if self.aba:
            self._preparar()
            if DialogoImpressao(self.aba, self.vista.atual, self).exec() == QDialog.Accepted:
                self.avisar(tr("Documento enviado para a impressora."))

    # ================================================================ converter
    def exportar(self, caminho=None):
        """PDF para imagens: o que está na tela ou, sem nenhum, um que a pessoa escolhe e que não fica aberto."""
        if self.aba and not caminho:
            self._preparar()
            feitos = self._exportar(self.aba, self.vista.atual)
            if feitos:
                self.avisar(trn(len(feitos), "{0} imagem em {1}", "{0} imagens em {1}", feitos[0].parent))
            return
        feitos = self._de_um_pdf(tr("PDF para imagens"), lambda a: self._exportar(a, None), caminho)
        if feitos:
            self._feitas(tr("PDF para imagens"), trn(len(feitos), "{0} imagem em {1}", "{0} imagens em {1}", feitos[0].parent), feitos[0].parent)

    def _de_um_pdf(self, titulo, fn, caminho=None):
        """`caminho`, ou o PDF que a pessoa escolher, não fica aberto depois de fn(aba)."""
        n = caminho or QFileDialog.getOpenFileName(self, titulo, "", "PDF (*.pdf)")[0]
        a = self._ler_pdf(Path(n)) if n else None
        if not a:
            return None
        try:
            return fn(a)
        finally:
            a.fechar(True)

    def _feitas(self, titulo, texto, pasta: Path):
        """Para um PDF que não está aberto: o recado no rodapé seria do que está."""
        m = QMessageBox(QMessageBox.Information, titulo, sem_formato(texto), parent=self)
        abrir = m.addButton(tr("Abrir a pasta"), QMessageBox.ActionRole)
        m.setDefaultButton(m.addButton(tr("Fechar"), QMessageBox.RejectRole))
        m.exec()
        if m.clickedButton() is abrir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pasta)))

    def _exportar(self, a: Aba, atual) -> list[Path]:
        d = DialogoExportar(a, atual, self)
        d.exec()
        d.deleteLater()
        return d.feitos if d.result() == QDialog.Accepted else []

    def imagens_para_pdf(self, caminhos=()):
        """Sem `caminhos`, pergunta quais são. O PDF criado abre em uma aba nova, ainda sem salvar."""
        from .imagens_pdf import FILTRO, DialogoImagens
        if not caminhos:
            caminhos, _ = QFileDialog.getOpenFileNames(self, tr("Imagens para PDF"), "", FILTRO)
        if not caminhos:
            return
        d = DialogoImagens(caminhos, self.sessao.abas_dir, self)
        if d.exec() == QDialog.Accepted:
            self._nova_guia(Aba.montada(d.pasta, d.nome))
        d.deleteLater()

    def digitalizar(self):
        """O PDF criado abre em uma aba nova, ainda sem salvar, e o texto é reconhecido ali."""
        from .digitalizar import DialogoDigitalizar
        d = DialogoDigitalizar(self.sessao.abas_dir, self)
        if d.exec() == QDialog.Accepted:
            self._nova_guia(Aba.montada(d.pasta, d.nome))
            if d.reconhecer:
                self._ocr_documento()
        d.deleteLater()

    def extrair_imagens(self, caminho=None):
        titulo = tr("Extrair imagens")
        if self.aba and not caminho:
            self._preparar()
            if anonimizar.ha(self.aba.estado):
                QMessageBox.information(self, titulo, tr("Há conteúdo marcado para anonimizar. Salve o documento primeiro e depois extraia as imagens."))
                return
            if t := self._extrair_imagens(self.aba):
                self.avisar(t[0])
        elif t := self._de_um_pdf(titulo, self._extrair_imagens, caminho):
            self._feitas(titulo, *t)

    def _extrair_imagens(self, a: Aba) -> tuple[str, Path] | None:
        """(recado, pasta) do que foi salvo."""
        from .extrair import DialogoExtrair
        d = DialogoExtrair(a, self)
        d.exec()
        d.deleteLater()
        if d.result() != QDialog.Accepted:
            return None
        pasta = d.feitos[0].parent
        t = trn(len(d.feitos), "{0} imagem em {1}", "{0} imagens em {1}", pasta)
        if d.falhas:
            t += ". " + trn(d.falhas, "{0} não pôde ser lida.", "{0} não puderam ser lidas.")
        return t, pasta

    def salvar_formato(self, caminho=None):
        """Cópia em PDF/A ou PDF/X: do que está na tela ou, sem nenhum, de um PDF que a pessoa escolhe."""
        titulo = tr("Salvar em PDF/A ou PDF/X")
        if self.aba and not caminho:
            self._preparar()
            if anonimizar.ha(self.aba.estado):
                QMessageBox.information(self, titulo, tr("Há conteúdo marcado para anonimizar. Salve o documento primeiro e depois converta."))
                return
            if self._conferir_assinaturas() and (p := self._converter(self.aba, titulo)):
                self.avisar(tr("Cópia salva em {0}", p))
        elif p := self._de_um_pdf(titulo, lambda a: self._converter(a, titulo), caminho):
            self._feitas(titulo, tr("Cópia salva em {0}", p), p.parent)

    # ================================================================ pedidos do Explorador
    def pedir(self, acao, caminho):
        """Do botão direito do Windows. Os arquivos a juntar chegam um a um: espera os outros antes de começar."""
        self._pedidos.append((acao, Path(caminho)))
        self._espera_pedidos.start(ESPERA if acao == "juntar" else 0)

    def _atender(self):
        if not self._pedidos:
            return
        from .imagens_pdf import DialogoImagens
        from .juntar import DialogoJuntar
        aberta = QApplication.activeModalWidget() or QApplication.activePopupWidget()
        juntar = [c for acao, c in self._pedidos if acao == "juntar"]
        if juntar and (isinstance(aberta, DialogoJuntar) and aberta.recebe() or
                       isinstance(aberta, DialogoImagens) and not aberta.criacao and not any(c.suffix.lower() == ".pdf" for c in juntar)):
            aberta.adicionar(aberta.faltam(juntar))  # chegaram depois de a janela abrir
            self._pedidos = [p for p in self._pedidos if p[0] != "juntar"]
        if aberta or self._atendendo:  # outra janela espera uma resposta: os pedidos ficam para depois dela
            if self._pedidos:
                self._espera_pedidos.start(ESPERA)
            return
        self._atendendo = True
        try:
            acao, caminho = self._pedidos[0]
            if acao == "juntar":
                self._pedidos = [p for p in self._pedidos if p[0] != "juntar"]
                self._juntar_arquivos(list(dict.fromkeys(juntar)))
            elif self._um_por_vez(acao, caminho):
                self._pedidos.pop(0)
                {"compactar": self._compactar_arquivo, "imagens": self.exportar, "extrair": self.extrair_imagens, "formato": self.salvar_formato}[acao](caminho)
        finally:
            self._atendendo = False
            if self._pedidos:
                self._espera_pedidos.start(ESPERA)
            else:
                self._aceitos = []

    def _um_por_vez(self, acao, caminho) -> bool:
        """Com vários PDFs em uma função que age sobre um, a pessoa confirma antes de vir uma janela para cada um."""
        if (acao, caminho) in self._aceitos:
            return True
        mesmos = [p for p in self._pedidos if p[0] == acao]
        if len(mesmos) > 1:
            m = QMessageBox(QMessageBox.Question, "Caramelo", tr("Você escolheu {0} PDFs. Esta função trata um de cada vez, e uma janela se abre para cada um.", len(mesmos)), parent=self)
            b = m.addButton(tr("Continuar"), QMessageBox.AcceptRole)
            m.setEscapeButton(m.addButton(tr("Cancelar"), QMessageBox.RejectRole))
            m.setDefaultButton(b)
            m.exec()
            if m.clickedButton() is not b:
                self._pedidos = [p for p in self._pedidos if p not in mesmos]
                return False
            self._aceitos = mesmos
        return True

    def juntar_em_um(self):
        """Do menu. O PDF novo abre em uma aba, ainda sem salvar."""
        from .juntar import FILTRO
        nomes, _ = QFileDialog.getOpenFileNames(self, tr("Juntar em um PDF"), str(self.aba.caminho.parent) if self.aba and self.aba.caminho else "", FILTRO)
        if nomes:
            self._juntar_arquivos([Path(n) for n in nomes])

    def _juntar_arquivos(self, caminhos):
        from .juntar import DialogoJuntar
        if not any(c.suffix.lower() == ".pdf" for c in caminhos):
            self.imagens_para_pdf(caminhos)
            return
        d = DialogoJuntar(caminhos, self.sessao.abas_dir, self._pedir_senha, self)
        if d.exec() == QDialog.Accepted:
            self._nova_guia(d.aba)
        d.deleteLater()

    def _compactar_arquivo(self, caminho):
        titulo = tr("Compactar")
        if p := self._de_um_pdf(titulo, self._compactar, caminho):
            self._feitas(titulo, tr("Cópia compacta salva em {0}", p), p.parent)

    def _converter(self, a: Aba, titulo) -> Path | None:
        from .formatos import NOMES, DialogoFormato
        d = DialogoFormato(a, lambda d: self._guardar_copia(a, d.feito, titulo, tr("Salvar a cópia"), NOMES[d.formato()], d), self)
        d.exec()
        d.deleteLater()
        return d.salvo
