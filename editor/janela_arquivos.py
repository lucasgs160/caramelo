"""Abrir, salvar, proteger, compactar e fechar PDFs na janela."""
from __future__ import annotations

import os
import shutil
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QFileDialog, QInputDialog, QLineEdit, QMessageBox

from . import anonimizar, campos
from .dialogos import DialogoCompactar, DialogoSenha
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
        nomes, _ = QFileDialog.getOpenFileNames(self, "Abrir PDF", ini, "PDF (*.pdf)")
        for n in nomes:
            self.abrir_arquivo(n)

    def abrir_arquivo(self, caminho):
        if caminho:
            caminho = Path(caminho).resolve()
            for i, g in enumerate(self.guias):
                if g.caminho and g.caminho == caminho:
                    self.abas.setCurrentIndex(i)
                    return
        senha = None
        while True:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            erro = None
            try:
                a = Aba.nova(self.sessao.abas_dir, caminho, senha)
            except SenhaNecessaria:
                a = None
            except (PdfInvalido, OSError) as e:
                erro = str(e) if isinstance(e, PdfInvalido) else f"Não foi possível ler o arquivo.\n{e.strerror or e}"
            finally:
                QApplication.restoreOverrideCursor()
            if erro:
                QMessageBox.warning(self, "Abrir PDF", f"{caminho.name}\n{erro}")
                return
            if a:
                break
            senha = self._pedir_senha(caminho.name, senha is not None)
            if senha is None:
                return
        if caminho:
            self.sessao.recente(caminho)
        g = Guia(aba=a)
        self.guias.append(g)
        self.abas.blockSignals(True)
        i = self.abas.addTab(a.nome)
        self.abas.setCurrentIndex(i)
        self.abas.blockSignals(False)
        self._rotular(i)
        self._trocou()

    def _pedir_senha(self, nome, errou):
        t, ok = QInputDialog.getText(self, "PDF protegido", ("Senha incorreta. Tente de novo.\n" if errou else "")
                                     + f"Digite a senha de “{nome}”:", QLineEdit.Password)
        return t if ok else None

    def _pedir_copia(self, a: Aba) -> bool:
        m = QMessageBox(QMessageBox.Warning, "PDF assinado", "Este PDF tem assinatura digital.", parent=self)
        m.setInformativeText("Qualquer edição pode invalidar a assinatura. Quer editar uma cópia? O original não será alterado.")
        s = m.addButton("Editar uma cópia", QMessageBox.AcceptRole)
        m.addButton("Não editar", QMessageBox.RejectRole)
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
        m = QMessageBox(QMessageBox.Warning, "Anonimizar", "O conteúdo marcado será apagado do arquivo para sempre."
                        if escolher else "Salvar e apagar para sempre o conteúdo marcado?", parent=self)
        t = [f"{n} {'área marcada' if n == 1 else 'áreas marcadas'}. Texto e imagem sob a tarja saem do PDF. Comentários e campos em que ela toca "
             "saem por inteiro. Depois de salvar, não dá para desfazer."]
        if escolher:
            t.append("Salvar uma cópia mantém o arquivo original como está, com o conteúdo.")
        if onde:
            linhas = []
            for x, ps in list(onde.items())[:4]:
                ps = [str(k) for k in ps]
                linhas.append(f"• “{x[:40]}{'…' if len(x) > 40 else ''}”: página{'s' if len(ps) > 1 else ''} "
                              + ", ".join(ps[:8]) + ("…" if len(ps) > 8 else ""))
            if len(onde) > 4:
                linhas.append(f"• e mais {len(onde) - 4}")
            t.append("Atenção: ainda aparece sem marcação:\n" + "\n".join(linhas))
        if not tudo:
            t.append("O documento é grande e não deu tempo de procurar repetições em todas as páginas. Use a busca para conferir.")
        if anexos:
            t.append(f"O PDF tem {anexos} anexo{'s' if anexos > 1 else ''}, que não será{'o' if anexos > 1 else ''} alterado{'s' if anexos > 1 else ''}.".replace("seráo", "serão"))
        m.setInformativeText("\n\n".join(t))
        dados = QCheckBox("Apagar também autor, título e outros dados do arquivo", m)  # com dono, vive tanto quanto o aviso
        dados.setChecked(True)
        m.setCheckBox(dados)
        if escolher:
            copia = m.addButton("Salvar uma cópia…", QMessageBox.AcceptRole)
            aqui = m.addButton("Apagar no original", QMessageBox.DestructiveRole)
        else:
            copia, aqui = None, m.addButton("Apagar e salvar", QMessageBox.AcceptRole)
        na_pagina = next((x for x, ps in onde.items() if any(isinstance(k, int) for k in ps)), None)  # a busca não lê comentários
        ver = m.addButton("Ver as repetições", QMessageBox.ActionRole) if na_pagina else None
        x = m.addButton("Cancelar", QMessageBox.RejectRole)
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
            QMessageBox.information(self, "Salvar", "O arquivo original foi movido ou apagado. Escolha onde salvar.")
            return self.salvar_como()
        if not a.sujo:
            self.avisar("Tudo já está salvo.")
            return True
        if a.original_mudou():
            m = QMessageBox(QMessageBox.Warning, "Salvar", "O arquivo original foi alterado por outro programa.", parent=self)
            m.setInformativeText("Se você substituir, as alterações feitas fora daqui serão perdidas.")
            outro = m.addButton("Salvar com outro nome", QMessageBox.AcceptRole)
            sub = m.addButton("Substituir", QMessageBox.DestructiveRole)
            m.addButton("Cancelar", QMessageBox.RejectRole)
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
            ini = ini.with_name(f"{ini.stem} ({'anonimizado' if anon else 'protegido'}).pdf")
        n, _ = QFileDialog.getSaveFileName(self, "Salvar como", str(ini), "PDF (*.pdf)")
        if not n:
            return False
        p = Path(n if n.lower().endswith(".pdf") else n + ".pdf")
        if any(g is not self.guia and g.caminho == p for g in self.guias):
            QMessageBox.warning(self, "Salvar como", "Esse arquivo está aberto em outra aba. Escolha outro nome.")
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
            erro = "O arquivo está aberto em outro programa ou a pasta não permite gravação. Feche o outro programa ou salve com outro nome."
        except Exception as e:
            erro = f"{e}\n\nO arquivo original não foi alterado, e suas edições continuam guardadas no app."
        finally:
            QApplication.restoreOverrideCursor()
        if erro:
            QMessageBox.warning(self, "Não foi possível salvar", sem_formato(erro))
            return False
        faltam = campos.faltando(a.estado) if campos.iniciado(a.estado) else []
        self.avisar(f"Salvo em {p}" + (f". Falta responder: {', '.join(faltam[:4])}{'…' if len(faltam) > 4 else ''}" if faltam else ""))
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
            erro = "O arquivo está aberto em outro programa ou a pasta não permite gravação. Feche o outro programa ou salve com outro nome."
        except Exception as e:
            erro = f"{e}\n\nNada foi alterado, e suas edições continuam guardadas no app."
        else:
            try:
                self._reabrir(g, p, a.acervo.senhas.get("base") if senha is None else senha or None)
            except Exception as e:
                erro = f"O arquivo foi salvo em {p}, mas não consegui reabri-lo aqui.\n{e}\n\nFeche esta aba sem salvar e abra o arquivo de novo."
        finally:
            QApplication.restoreOverrideCursor()
        if erro:
            QMessageBox.warning(self, "Não foi possível concluir", sem_formato(erro))
            return False
        self.avisar(f"Conteúdo apagado e arquivo salvo em {p}" if n else
                    f"Senha retirada. Salvo em {p}" if senha == "" else f"Protegido com senha. Salvo em {p}")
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
            QMessageBox.warning(self, "Proteger com senha", "O arquivo original foi alterado por outro programa. Salve uma cópia protegida, com outro nome.")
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
            QMessageBox.information(self, "Compactar", "Há conteúdo marcado para anonimizar. Salve o documento primeiro e depois compacte.")
            return
        if not self._conferir_assinaturas():
            return
        d = DialogoCompactar(a, self)
        if d.exec() != QDialog.Accepted:
            return
        ini = a.caminho or documentos() / a.nome
        n, _ = QFileDialog.getSaveFileName(self, "Salvar a cópia compacta", str(ini.with_name(f"{ini.stem} (compacto).pdf")), "PDF (*.pdf)")
        try:
            if n:
                p = Path(n if n.lower().endswith(".pdf") else n + ".pdf")
                if self._aberto(p):
                    QMessageBox.warning(self, "Compactar", "Esse arquivo está aberto no app. Escolha outro nome.")
                    return
                tmp = p.with_name(f".~{novo_id()}.pdf")
                try:
                    shutil.copyfile(d.feito, tmp)
                    os.replace(tmp, p)
                finally:
                    tmp.unlink(missing_ok=True)
                self.avisar(f"Cópia compacta salva em {p}")
        except OSError as e:
            QMessageBox.warning(self, "Compactar", f"Não foi possível salvar.\n{e.strerror or e}")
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
            m = QMessageBox(QMessageBox.Question, "Fechar PDF", f"Salvar as alterações em “{g.nome}”?", parent=self)
            m.setInformativeText("Se não salvar, as edições feitas aqui serão descartadas.")
            s = m.addButton("Salvar", QMessageBox.AcceptRole)
            c = m.addButton("Salvar como…", QMessageBox.AcceptRole)
            n = m.addButton("Não salvar", QMessageBox.DestructiveRole)
            x = m.addButton("Cancelar", QMessageBox.RejectRole)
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

    # ================================================================ imprimir e exportar
    def imprimir(self):
        if self.aba:
            self._preparar()
            if DialogoImpressao(self.aba, self.vista.atual, self).exec() == QDialog.Accepted:
                self.avisar("Documento enviado para a impressora.")

    def exportar(self):
        if self.aba:
            self._preparar()
            d = DialogoExportar(self.aba, self.vista.atual, self)
            if d.exec() == QDialog.Accepted and d.feitos:
                self.avisar(f"{len(d.feitos)} imagem(ns) em {d.feitos[0].parent}")
