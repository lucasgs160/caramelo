"""Abrir, salvar, proteger, compactar, converter e fechar PDFs na janela."""
from __future__ import annotations

import os
import shutil
from dataclasses import replace
from pathlib import Path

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


def documentos() -> Path:
    """A pasta Documentos de verdade, que pode estar no OneDrive ou em outro disco."""
    return Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or Path.home())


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
            finally:
                QApplication.restoreOverrideCursor()
            if erro:
                QMessageBox.warning(self, tr("Abrir PDF"), f"{caminho.name}\n{erro}")
                return None
            if a:
                return a
            senha = self._pedir_senha(caminho.name, senha is not None)
            if senha is None:
                return None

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
            anexos = a.acervo.anexos()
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
        m.setInformativeText("\n\n".join(t))
        dados = QCheckBox(tr("Apagar também autor, título e outros dados do arquivo"), m)  # com dono, vive tanto quanto o aviso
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
        ini = a.caminho or documentos() / a.nome
        anon = anonimizar.ha(a.estado)
        if anon or senha:
            ini = ini.with_name(f"{ini.stem} ({tr('anonimizado') if anon else tr('protegido')}).pdf")
        n, _ = QFileDialog.getSaveFileName(self, tr("Salvar como"), str(ini), "PDF (*.pdf)")
        if not n:
            return False
        p = Path(n if n.lower().endswith(".pdf") else n + ".pdf")
        if any(g is not self.guia and g.caminho == p for g in self.guias):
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
        nova.visao, nova.sem_oferta = g.vista.guardar_posicao(), g.aba.sem_oferta
        self._arq_capa(p).unlink(missing_ok=True)
        atual = self.pilha.currentWidget() is g.widget
        self._desmontar(g, True)
        g.aba, g.widget = nova, None
        self._carregar(g)
        if atual:
            self.pilha.setCurrentWidget(g.widget)
            g.vista.setFocus()
        self._rotular(self.guias.index(g))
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
            self.vista.conferir_texto()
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
        d = DialogoCompactar(a, self)
        if d.exec() != QDialog.Accepted:
            return
        ini = a.caminho or documentos() / a.nome
        n, _ = QFileDialog.getSaveFileName(self, tr("Salvar a cópia compacta"), str(ini.with_name(f"{ini.stem} ({tr('compacto')}).pdf")), "PDF (*.pdf)")
        try:
            if n:
                p = Path(n if n.lower().endswith(".pdf") else n + ".pdf")
                if self._aberto(p):
                    QMessageBox.warning(self, tr("Compactar"), tr("Esse arquivo está aberto no app. Escolha outro nome."))
                    return
                tmp = p.with_name(f".~{novo_id()}.pdf")
                try:
                    shutil.copyfile(d.feito, tmp)
                    os.replace(tmp, p)
                finally:
                    tmp.unlink(missing_ok=True)
                self.avisar(tr("Cópia compacta salva em {0}", p))
        except OSError as e:
            QMessageBox.warning(self, tr("Compactar"), tr("Não foi possível salvar.\n{0}", e.strerror or e))
        finally:
            d.feito.unlink(missing_ok=True)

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
        if g.sujo:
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
        self.guias.pop(i)
        self.abas.blockSignals(True)
        self.abas.removeTab(i)
        self.abas.blockSignals(False)
        self._desmontar(g, True)
        self._trocou()

    def _desmontar(self, g: Guia, apagar):
        if g.widget:
            g.leitor.parar()
            g.painel.encerrar()
            g.vista.encerrar()
            if not apagar:
                g.aba.visao = g.vista.guardar_posicao()
            self.pilha.removeWidget(g.widget)
            g.widget.deleteLater()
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
    def exportar(self):
        """PDF para imagens: o que está na tela ou, sem nenhum, um que a pessoa escolhe e que não fica aberto."""
        if self.aba:
            self._preparar()
            feitos = self._exportar(self.aba, self.vista.atual)
            if feitos:
                self.avisar(trn(len(feitos), "{0} imagem em {1}", "{0} imagens em {1}", feitos[0].parent))
            return
        n, _ = QFileDialog.getOpenFileName(self, tr("PDF para imagens"), "", "PDF (*.pdf)")
        a = self._ler_pdf(Path(n)) if n else None
        if not a:
            return
        try:
            feitos = self._exportar(a, None)
        finally:
            a.fechar(True)
        if feitos:  # na tela inicial não há rodapé para o recado
            m = QMessageBox(QMessageBox.Information, tr("PDF para imagens"), sem_formato(trn(len(feitos), "{0} imagem em {1}", "{0} imagens em {1}", feitos[0].parent)), parent=self)
            pasta = m.addButton(tr("Abrir a pasta"), QMessageBox.ActionRole)
            m.setDefaultButton(m.addButton(tr("Fechar"), QMessageBox.RejectRole))
            m.exec()
            if m.clickedButton() is pasta:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(feitos[0].parent)))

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
