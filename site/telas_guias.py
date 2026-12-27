"""Fotografa o app para os guias do site, passo a passo, nos dois modos. Só em português: os guias ainda não têm tradução.

    .venv\\Scripts\\python.exe site\\telas_guias.py [guia ...]

Cria imagens/guia_<guia>_<passo>_<modo>.png e confere, no PDF salvo, que a tarefa deu certo.
Os documentos são inventados. As abas e as configurações de quem roda não são usadas.
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NOME, CPF, FONE = "Joana Exemplo", "000.000.000-00", "(00) 00000-0000"
LARG, ALT = 920, 600


class Foto:
    """O app aberto fora da tela, com o que os guias precisam: esperar, arrastar, clicar e guardar a imagem."""

    def __init__(self, guia, modo, pasta):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from editor import janela, tema
        from editor.sessao import Sessao
        self.guia, self.modo, self.pasta = guia, modo, pasta
        self.app = QApplication([])
        tema.aplicar(False)
        j = self.j = janela.Janela(Sessao(pasta / "dados"))
        j.setAttribute(Qt.WA_DontShowOnScreen)
        j.resize(LARG, ALT)
        j.aplicar_tema()
        j.show()
        if modo == "escura":
            j._tema()

    @property
    def v(self):
        return self.j.vista

    def esperar(self, ms):
        from PySide6.QtCore import QEventLoop, QTimer
        laco = QEventLoop()
        QTimer.singleShot(ms, laco.quit)
        laco.exec()

    def ate(self, pronto, segundos=40):
        fim = time.time() + segundos
        while not pronto():
            assert time.time() < fim, "demorou demais"
            self.esperar(50)

    def abrir(self, arq):
        self.j.abrir_arquivo(str(arq))
        self.esperar(600)

    def guardar(self, nome, w=None):
        from PySide6.QtWidgets import QApplication
        if w is None:
            self.j.avisar("")
            QApplication.processEvents()
        assert (w or self.j).grab().save(str(self.destino(nome)))

    def destino(self, nome):
        return RAIZ / "imagens" / f"guia_{self.guia}_{nome}_{self.modo}.png"

    def ponto(self, x, y, i=0):
        from PySide6.QtCore import QPointF
        folha = self.v.itens[i]
        return self.v.viewportTransform().map(folha.mapToScene(folha.transf.map(QPointF(x, y)))).toPoint()

    def arrastar(self, *pontos, i=0):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        p, tela = [self.ponto(*x, i=i) for x in pontos], self.v.viewport()
        QTest.mousePress(tela, Qt.LeftButton, Qt.NoModifier, p[0])
        for x in p[1:]:
            QTest.mouseMove(tela, x)
        QTest.mouseRelease(tela, Qt.LeftButton, Qt.NoModifier, p[-1])

    def sobre(self, arq, texto, fim=None):
        """Arrasta sobre um trecho, achado no PDF que tem o texto; `fim` é a última palavra, se ele tiver mais de uma linha."""
        import pymupdf
        with pymupdf.open(arq) as doc:
            a = doc[0].search_for(texto)[0]
            b = doc[0].search_for(fim)[0] if fim else a
        m = lambda r: (r.y0 + r.y1) / 2  # noqa: E731
        self.arrastar((a.x0 + 1, m(a)), ((a.x0 + b.x1) / 2, m(b)), (b.x1 - 1, m(b)))

    def clicar(self, x, y, i=0):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        QTest.mouseClick(self.v.viewport(), Qt.LeftButton, Qt.NoModifier, self.ponto(x, y, i))

    def fechar(self):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.exec = lambda m: None
        QMessageBox.clickedButton = lambda m: next(b for b in m.buttons() if b.text() == "Não salvar")
        self.j.close()
        self.app.quit()


def folha(titulo, *linhas):
    """Uma página A4 com título e parágrafos: cada linha é (y, texto)."""
    import pymupdf
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    p.insert_text((83, 64), titulo, fontname="hebo", fontsize=24)
    p.insert_text((83, 90), "Documento inventado para mostrar o aplicativo.", fontname="heit", fontsize=11)
    for y, t in linhas:
        assert p.insert_textbox((83, y - 14, 512, y + 90), t, fontname="helv", fontsize=13, lineheight=1.5) >= 0, t
    return doc


def salvar(doc, arq):
    doc.save(arq)
    doc.close()
    return arq


# ------------------------------------------------------------------ anonimizar
def declaracao(pasta):
    doc = folha("Declaração de atendimento", *((y, t) for y, t in (
        (210, f"Declaramos que {NOME} esteve nesta clínica na manhã de segunda-feira, das 8h às 10h, para uma consulta de rotina."),
        (276, f"A pedido de {NOME}, este documento não informa o motivo da consulta."),
        (342, "A clínica guarda o registro do atendimento e pode confirmar as informações acima a quem apresentar esta declaração. "
              "O horário indicado inclui o tempo de espera e o de atendimento."))))
    for y, t in ((130, f"Paciente: {NOME}"), (152, f"CPF: {CPF}"), (174, f"Telefone: {FONE}")):
        doc[0].insert_text((83, y), t, fontname="helv", fontsize=13)
    doc.new_page(width=595, height=842)
    doc.set_metadata({"title": f"Declaração de {NOME}", "author": "Clínica Exemplo"})
    return salvar(doc, pasta / "declaracao.pdf")


def anonimizar(a, pasta):
    import pymupdf
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    f, j = declaracao(pasta), a.j
    a.abrir(f)
    # 1. marcar
    j._anonimizar("anon")
    for t in (CPF, FONE):
        a.sobre(f, t)
    a.esperar(700)
    a.guardar("marcar")
    # 2. achar as repetições
    j._buscar_para_anon(NOME)
    a.esperar(1500)
    a.guardar("buscar")
    assert j.guia.painel.b_anon.isVisible(), "o botão da busca não apareceu"
    j._anon_achados()
    a.esperar(300)
    # 3. salvar uma cópia: o aviso aparece por cima da janela
    copia = pasta / "declaracao (anonimizado).pdf"
    escolhido = {}

    def responder(m):
        m.setAttribute(Qt.WA_DontShowOnScreen)
        m.show()
        a.esperar(300)
        a.guardar("salvar", m)
        escolhido["b"] = next(b for b in m.buttons() if b.text() == "Salvar uma cópia…")
        m.hide()

    QMessageBox.exec = responder
    QMessageBox.clickedButton = lambda m: escolhido["b"]
    QFileDialog.getSaveFileName = lambda *x, **k: (str(copia), "")
    assert j.salvar(), "a cópia não foi salva"
    a.esperar(900)
    # 4. conferir: a mesma busca, na cópia, não acha nada
    j._ferramenta("selecionar")
    pa = j.guia.painel
    j.buscar()
    pa.campo.setText(NOME)
    pa.procurar()
    a.esperar(1200)
    a.guardar("conferir")
    with pymupdf.open(copia) as doc:
        texto = "".join(p.get_text() for p in doc) + str(doc.metadata)
        assert not [t for t in (NOME, "Joana", CPF, FONE) if t in texto], texto
        assert "Declaramos que" in texto
    with pymupdf.open(f) as doc:
        assert NOME in doc[0].get_text(), "o original mudou"


# ------------------------------------------------------------------ página escaneada
def ocr(a, pasta):
    import pymupdf
    base = salvar(folha("Ata da reunião",
                        (140, "A associação de moradores se reuniu no salão da praça para decidir a reforma do parquinho."),
                        (206, "A reforma foi aprovada pela maioria. O orçamento escolhido inclui a troca dos balanços e do piso."),
                        (272, "Os moradores pediram que a obra comece depois das férias, para as crianças aproveitarem o parquinho."),
                        (338, "A próxima reunião vai tratar da iluminação da praça e da horta comunitária.")), pasta / "base.pdf")
    doc = pymupdf.open()
    with pymupdf.open(base) as b:
        img = b[0].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    for _ in range(2):  # duas páginas, para aparecerem as duas escolhas
        doc.new_page(width=595, height=842).insert_image((0, 0, 595, 842), pixmap=img)
    f = salvar(doc, pasta / "ata escaneada.pdf")
    j = a.j
    a.abrir(f)
    # 1. a oferta, no alto da página
    assert j.faixa_ocr.isVisible() and j.b_ocr_doc.isVisible(), "a oferta não apareceu"
    a.guardar("oferta")
    # 2. buscar o texto reconhecido e marcar uma frase
    j.b_ocr_doc.click()
    a.ate(lambda: not j.guia.leitor.ativo)
    a.esperar(500)
    j._ferramenta("grifo")
    a.sobre(base, "A reforma foi aprovada pela maioria.")
    j._ferramenta("selecionar")
    j.buscar()
    pa = j.guia.painel
    pa.campo.setText("reforma")
    pa.procurar()
    a.esperar(1500)
    a.guardar("buscar")
    copia = pasta / "copia.pdf"
    j.aba.acervo.gravar(j.aba.estado, copia, j.aba.imagens)
    with pymupdf.open(f) as antes, pymupdf.open(copia) as depois:
        assert not antes[0].get_text().strip() and "aprovada" in depois[0].get_text(), depois[0].get_text()


# ------------------------------------------------------------------ juntar
def juntar(a, pasta):
    import pymupdf
    from PySide6.QtGui import QPainter
    from PySide6.QtWidgets import QFileDialog
    cores = {"Recibo": (.86, .93, .84), "Contrato": (.99, .9, .74), "Comprovante": (.82, .9, .97)}

    def pdf(nome, paginas):
        doc = pymupdf.open()
        for k in range(paginas):
            p = doc.new_page(width=595, height=842)
            p.draw_rect((0, 0, 595, 120), color=None, fill=cores[nome])
            p.insert_text((60, 76), nome if paginas == 1 else f"{nome}, folha {k + 1}", fontname="hebo", fontsize=34)
            p.insert_text((60, 160), "Documento inventado para mostrar o aplicativo.", fontname="heit", fontsize=13)
            for n in range(9):
                p.draw_line((60, 210 + n * 34), (535 if n % 4 != 3 else 330, 210 + n * 34), color=(.8, .8, .8), width=6)
        return salvar(doc, pasta / f"{nome.lower()}.pdf")

    contrato, recibo, comprovante = pdf("Contrato", 2), pdf("Recibo", 1), pdf("Comprovante", 1)
    j = a.j
    if not j.cfg["painel"]:
        j._painel()
    a.abrir(contrato)
    j.guia.painel.marcar([1])
    # 1. o menu Páginas aberto
    m = j.b_pag.menu()
    j._menu_paginas(m)
    m.ensurePolished()
    m.adjustSize()
    foto, menu = j.grab(), m.grab()
    onde = j.b_pag.mapTo(j, j.b_pag.rect().bottomLeft())
    p = QPainter(foto)
    p.drawPixmap(min(onde.x(), foto.width() - menu.width() - 8), onde.y(), menu)
    p.end()
    assert onde.y() + menu.height() < foto.height(), "o menu não coube"
    assert foto.save(str(a.destino("menu")))
    # 2. os arquivos juntados, com as páginas novas marcadas
    QFileDialog.getOpenFileNames = lambda *x, **k: ([str(recibo), str(comprovante)], "")
    j._juntar(2)
    a.esperar(1200)
    a.guardar("juntados")
    # 3. a ordem trocada: o comprovante vai para antes do recibo, como ao arrastar
    j._mover_paginas([3], 2)
    a.esperar(1200)
    a.guardar("ordem")
    copia = pasta / "copia.pdf"
    j.aba.acervo.gravar(j.aba.estado, copia, j.aba.imagens)
    with pymupdf.open(copia) as doc:
        assert [x.get_text().split("\n")[0] for x in doc] == ["Contrato, folha 1", "Contrato, folha 2", "Comprovante", "Recibo"]
    with pymupdf.open(contrato) as doc:
        assert len(doc) == 2, "o original mudou"


# ------------------------------------------------------------------ marcar texto
def marcar(a, pasta):
    import pymupdf
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QPlainTextEdit
    f = salvar(folha("A fotossíntese",
                     (140, "As plantas produzem o próprio alimento com a luz do sol, a água e o gás carbônico do ar."),
                     (206, "A clorofila, o pigmento verde das folhas, absorve a luz. Essa energia transforma a água e o gás carbônico em glicose."),
                     (272, "O oxigênio que sai pelas folhas é liberado durante esse processo."),
                     (338, "À noite, sem luz, a fotossíntese para. A respiração da planta continua, de dia e de noite.")), pasta / "biologia.pdf")
    j = a.j
    a.abrir(f)
    # 1. selecionar: a barra mostra as cores
    j._ferramenta("selecionar")
    a.sobre(f, "o próprio alimento")
    a.esperar(400)
    assert a.v._tsel, "nada foi selecionado"
    a.guardar("selecionar")
    a.v.marcar_texto("grifo")
    # 2. várias cores e um comentário
    j._ferramenta("grifo")
    for cor, t in ((1, "A clorofila, o pigmento verde das folhas,"), (2, "O oxigênio que sai pelas folhas"), (3, "sem luz, a fotossíntese para.")):
        j._cor_rapida(cor)
        a.sobre(f, t)
    j._ferramenta("selecionar")

    def escrever(d):
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.findChild(QPlainTextEdit).setPlainText("Conferir no livro: a respiração usa esse oxigênio.")
        d.show()
        a.esperar(300)
        a.guardar("comentario", d)
        d.hide()
        return QDialog.Accepted

    QDialog.exec = escrever
    pag = j.aba.estado.pags[0]
    azul = next(o for o in j.aba.estado.da_pagina(pag.uid) if o["cor"].lower() == "#8fdcf5")
    j._editar_nota(pag.uid, azul)
    a.v.limpar_selecao()
    a.esperar(600)
    a.guardar("cores")
    copia = pasta / "copia.pdf"
    j.aba.acervo.gravar(j.aba.estado, copia, j.aba.imagens)
    with pymupdf.open(copia) as doc:
        notas = [(x.type[1], x.info["content"]) for x in doc[0].annots()]
        assert sum(t == "Highlight" for t, _ in notas) == 4 and any("Conferir no livro" in c for _, c in notas), notas


# ------------------------------------------------------------------ formulário
def formulario(a, pasta):
    import pymupdf
    from editor import campos as K
    doc = folha("Ficha de inscrição")
    p = doc[0]
    esc = lambda x, y, t: p.insert_text((x, y), t, fontname="helv", fontsize=13)  # noqa: E731
    esc(83, 140, "Nome:"), p.draw_line((126, 143), (512, 143))
    esc(83, 178, "E-mail:"), p.draw_line((132, 181), (512, 181))
    esc(83, 216, "Telefone:"), p.draw_line((144, 219), (290, 219))
    esc(312, 216, "Data:"), p.draw_line((350, 219), (512, 219))
    esc(83, 260, "Oficina:  (   ) Desenho   (   ) Cerâmica   (   ) Fotografia")
    p.draw_rect((83, 288, 95, 300)), esc(103, 299, "Autorizo o uso da minha imagem nas fotos da oficina.")
    esc(83, 342, "Por que você quer participar?"), p.draw_rect((83, 352, 512, 430))
    f = salvar(doc, pasta / "ficha.pdf")
    j = a.j
    a.abrir(f)
    # 1. escrever por cima, sem campos
    for x, fim, y, t in ((127, 512, 143, NOME), (133, 512, 181, "joana@exemplo.com"), (145, 290, 219, FONE), (351, 512, 219, "10/03/2027")):
        a.v.terminar_texto()
        j._ferramenta("texto")
        a.arrastar((x, y - 19), ((x + fim) / 2, y - 8), (fim, y - 1))
        assert a.v.editor, "a caixa de texto não abriu"
        a.v.editor.setPlainText(t)
        a.v.editor._cresceu()
    a.esperar(500)
    a.guardar("escrever")
    a.v.terminar_texto()
    copia = pasta / "copia.pdf"
    j.aba.acervo.gravar(j.aba.estado, copia, j.aba.imagens)
    with pymupdf.open(copia) as d2:
        assert all(t in d2[0].get_text() for t in (NOME, "joana@exemplo.com", FONE, "10/03/2027")), d2[0].get_text()
    # 2. criar os campos
    while j.aba.hist.pode_desfazer:
        j.desfazer()
    j._ferramenta("selecionar")
    j.b_form.click()
    a.esperar(200)
    j.guia.campos.detectar(False)
    a.esperar(700)
    achados = [(o["tipo"], o["nome"]) for _, o in K.todos(j.aba.estado)]
    assert {"Nome", "E-mail", "Telefone", "Data", "Oficina"} <= {n for _, n in achados} and len(achados) >= 8, achados
    a.v.ajustar("largura")
    a.esperar(500)
    a.guardar("detectar")
    # 3. preencher
    j.b_form.click()
    e = j.aba.estado
    for n, x in (("Nome", NOME), ("E-mail", "joana@exemplo.com"), ("Telefone", FONE), ("Oficina", "Cerâmica")):
        e = K.preencher(e, n, x)
    j.aba.aplicar(e)
    a.v.ajustar("largura")
    a.esperar(600)
    a.guardar("preencher")
    j.aba.acervo.gravar(j.aba.estado, copia, j.aba.imagens)
    with pymupdf.open(copia) as d2:
        campos = {w.field_name: w.field_value for w in d2[0].widgets()}
        assert campos["Nome"] == NOME, campos


# ------------------------------------------------------------------ espaço para assinar
def assinatura(a, pasta):
    import pymupdf
    from PySide6.QtCore import Qt
    from editor.assinatura import DialogoAssinatura
    f = salvar(folha("Termo de empréstimo",
                     (140, "A biblioteca empresta um projetor para a feira da escola. Quem recebe o aparelho devolve com o cabo e o controle.")), pasta / "termo.pdf")
    j = a.j
    a.abrir(f)
    # 1. a janela preenchida
    d = DialogoAssinatura(j)
    d.setAttribute(Qt.WA_DontShowOnScreen)
    d._mais()
    # números inventados que passam na conferência dos dígitos
    for linha, dados in zip(d.linhas, ((NOME, "123.456.789-09", "Bibliotecária"), ("Pedro Modelo", "987.654.321-00", "Professor"))):
        for w, t in zip(linha, dados):
            w.setText(t)
    d.show()
    for linha in d.linhas:
        linha[0].deselect()
    d.botoes.buttons()[0].setFocus()
    a.esperar(400)
    assert d.botoes.buttons()[0].isEnabled() and not d.aviso.text(), d.aviso.text()
    a.guardar("janela", d)
    # 2. o espaço na página
    j.inserir_assinaturas(d.dados(), *d.medidas(), True)
    d.hide()
    pag = j.aba.estado.pags[0]
    a.v.selecionar(pag.uid, [j.aba.estado.da_pagina(pag.uid)[0]["id"]])  # com uma só, a barra mostra "Achar lugar livre"
    a.v.selecaoMudou.emit()
    a.v.verticalScrollBar().setValue(a.v.verticalScrollBar().minimum())
    a.esperar(700)
    a.guardar("pagina")
    copia = pasta / "copia.pdf"
    j.aba.acervo.gravar(j.aba.estado, copia, j.aba.imagens)
    with pymupdf.open(copia) as doc:
        t = doc[0].get_text()
        assert len(doc) == 1 and NOME in t and "987.654.321-00" in t and "gov.br" not in t, t


GUIAS = {f.__name__: f for f in (anonimizar, ocr, juntar, marcar, formulario, assinatura)}


def fotografar(guia, modo, pasta):
    sys.path.insert(0, str(RAIZ))
    a = Foto(guia, modo, pasta)
    GUIAS[guia](a, pasta)
    a.fechar()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--um"]:
        fotografar(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
    else:
        quais = sys.argv[1:] or list(GUIAS)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            fila, ruins = [(g, m) for g in quais for m in ("clara", "escura")], []
            for k in range(0, len(fila), 4):  # quatro por vez, para não pesar no computador
                ps = []
                for g, m in fila[k:k + 4]:
                    pasta = Path(t) / g / m
                    pasta.mkdir(parents=True)
                    amb = {**os.environ, "CARAMELO_IDIOMA": "pt", "EDITOR_PDF_DADOS": str(pasta / "dados"), "QT_SCALE_FACTOR": "1", "QT_ENABLE_HIGHDPI_SCALING": "0"}
                    ps.append((g, m, subprocess.Popen([sys.executable, "-X", "utf8", __file__, "--um", g, m, str(pasta)], env=amb, cwd=RAIZ)))
                for g, m, p in ps:
                    try:
                        ruim = p.wait(120)
                    except subprocess.TimeoutExpired:  # não deixa o app aberto fora da tela
                        p.kill()
                        ruim = p.wait() or 1
                    if ruim:
                        ruins.append(f"{g} {m}")
            if ruins:
                sys.exit("Não ficaram prontas: " + ", ".join(ruins))
        print("Pronto: imagens/guia_*.png")
