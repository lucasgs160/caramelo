"""Fotografa o app para os guias do site, passo a passo, em cada idioma e nos dois modos.

    .venv\\Scripts\\python.exe site\\telas_guias.py [guia ou idioma ...]     sem nada, todos

Cria imagens/guia_<guia>_<passo>_<modo>.png, com _en, _es ou _fr no fim nos outros idiomas, e confere, no PDF salvo, que a tarefa deu certo.
Os documentos são inventados. As abas e as configurações de quem roda não são usadas.
"""
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
IDIOMA = os.environ.get("CARAMELO_IDIOMA", "pt")
LARG, ALT = 920, 600

# O que está escrito nos documentos. As letras do PDF só têm os sinais do Latin-1: aspas e apóstrofos retos, sem "œ"
TEXTOS = {
    "pt": {
        "inventado": "Documento inventado para mostrar o aplicativo.", "nome": "Joana Exemplo", "fone": "(00) 00000-0000",
        "declaracao": ("Declaração de atendimento", "Paciente: ", "CPF: ", "000.000.000-00", "Telefone: ", "Clínica Exemplo", (
            "Declaramos que {0} esteve nesta clínica na manhã de segunda-feira, das 8h às 10h, para uma consulta de rotina.",
            "A pedido de {0}, este documento não informa o motivo da consulta.",
            "A clínica guarda o registro do atendimento e pode confirmar as informações acima a quem apresentar esta declaração. "
            "O horário indicado inclui o tempo de espera e o de atendimento.")),
        "arquivos": ("declaracao", "ata escaneada", "biologia", "ficha", "termo"),
        "ata": ("Ata da reunião", "reforma", "A reforma foi aprovada pela maioria.", (
            "A associação de moradores se reuniu no salão da praça para decidir a reforma do parquinho.",
            "A reforma foi aprovada pela maioria. O orçamento escolhido inclui a troca dos balanços e do piso.",
            "Os moradores pediram que a obra comece depois das férias, para as crianças aproveitarem o parquinho.",
            "A próxima reunião vai tratar da iluminação da praça e da horta comunitária.")),
        "juntar": ("Contrato", "Recibo", "Comprovante", "{0}, folha {1}"),
        "marcar": ("A fotossíntese", "o próprio alimento", (
            "A clorofila, o pigmento verde das folhas,", "O oxigênio que sai pelas folhas", "sem luz, a fotossíntese para."), (
            "As plantas produzem o próprio alimento com a luz do sol, a água e o gás carbônico do ar.",
            "A clorofila, o pigmento verde das folhas, absorve a luz. Essa energia transforma a água e o gás carbônico em glicose.",
            "O oxigênio que sai pelas folhas é liberado durante esse processo.",
            "À noite, sem luz, a fotossíntese para. A respiração da planta continua, de dia e de noite."),
            "Conferir no livro: a respiração usa esse oxigênio."),
        "ficha": ("Ficha de inscrição", "Nome:", "E-mail:", "Telefone:", "Data:", "Oficina:", ("Desenho", "Cerâmica", "Fotografia"),
                  "Autorizo o uso da minha imagem nas fotos da oficina.", "Por que você quer participar?", "joana@exemplo.com", "10/03/2027"),
        "termo": ("Termo de empréstimo", "A biblioteca empresta um projetor para a feira da escola. Quem recebe o aparelho devolve com o cabo e o controle.",
                  "123.456.789-09", "Bibliotecária", "Pedro Modelo", "987.654.321-00", "Professor")},  # números inventados que passam na conferência dos dígitos
    "en": {
        "inventado": "Made-up document to show the app.", "nome": "Jane Sample", "fone": "000-000-0000",
        "declaracao": ("Proof of attendance", "Patient: ", "ID number: ", "000-00-0000", "Phone: ", "Sample Clinic", (
            "This is to confirm that {0} was at this clinic on Monday morning, from 8 to 10, for a routine appointment.",
            "At the request of {0}, this document does not state the reason for the visit.",
            "The clinic keeps a record of the visit and can confirm the information above to anyone who presents this document. "
            "The times shown include both the wait and the appointment.")),
        "arquivos": ("attendance", "scanned minutes", "biology", "form", "loan"),
        "ata": ("Meeting minutes", "renovation", "The renovation was approved by a majority.", (
            "The residents' association met in the town hall to decide on the renovation of the playground.",
            "The renovation was approved by a majority. The chosen quote includes new swings and a new floor.",
            "Residents asked for the work to start after the holidays, so that children can enjoy the playground.",
            "The next meeting will cover the lighting in the square and the community garden.")),
        "juntar": ("Contract", "Receipt", "Invoice", "{0}, page {1}"),
        "marcar": ("Photosynthesis", "their own food", (
            "Chlorophyll, the green pigment in leaves,", "The oxygen that comes out of the leaves", "without light, photosynthesis stops."), (
            "Plants make their own food with sunlight, water and carbon dioxide from the air.",
            "Chlorophyll, the green pigment in leaves, absorbs light. This energy turns water and carbon dioxide into glucose.",
            "The oxygen that comes out of the leaves is released during this process.",
            "At night, without light, photosynthesis stops. Plant respiration continues, day and night."),
            "Check in the book: respiration uses this oxygen."),
        "ficha": ("Registration form", "Name:", "E-mail:", "Phone:", "Date:", "Workshop:", ("Drawing", "Ceramics", "Photography"),
                  "I allow my image to be used in the workshop photos.", "Why do you want to take part?", "jane@example.com", "March 10, 2027"),
        "termo": ("Loan agreement", "The library is lending a projector for the school fair. Whoever receives it returns it with the cable and the remote.",
                  "ID 000001", "Librarian", "Peter Model", "ID 000002", "Teacher")},
    "es": {
        "inventado": "Documento inventado para mostrar la aplicación.", "nome": "Juana Ejemplo", "fone": "(00) 0000-0000",
        "declaracao": ("Constancia de atención", "Paciente: ", "Documento: ", "00.000.000", "Teléfono: ", "Clínica Ejemplo", (
            "Dejamos constancia de que {0} estuvo en esta clínica el lunes por la mañana, de 8 a 10, para una consulta de rutina.",
            "A pedido de {0}, este documento no informa el motivo de la consulta.",
            "La clínica guarda el registro de la atención y puede confirmar los datos de arriba a quien presente esta constancia. "
            "El horario indicado incluye el tiempo de espera y el de atención.")),
        "arquivos": ("constancia", "acta escaneada", "biologia", "ficha", "prestamo"),
        "ata": ("Acta de la reunión", "reforma", "La reforma fue aprobada por mayoría.", (
            "La asociación de vecinos se reunió en el salón de la plaza para decidir la reforma del parque infantil.",
            "La reforma fue aprobada por mayoría. El presupuesto elegido incluye el cambio de los columpios y del piso.",
            "Los vecinos pidieron que la obra empiece después de las vacaciones, para que los niños disfruten del parque.",
            "La próxima reunión tratará de la iluminación de la plaza y de la huerta comunitaria.")),
        "juntar": ("Contrato", "Recibo", "Factura", "{0}, hoja {1}"),
        "marcar": ("La fotosíntesis", "su propio alimento", (
            "La clorofila, el pigmento verde de las hojas,", "El oxígeno que sale por las hojas", "sin luz, la fotosíntesis se detiene."), (
            "Las plantas producen su propio alimento con la luz del sol, el agua y el dióxido de carbono del aire.",
            "La clorofila, el pigmento verde de las hojas, absorbe la luz. Esa energía transforma el agua y el dióxido de carbono en glucosa.",
            "El oxígeno que sale por las hojas se libera durante ese proceso.",
            "De noche, sin luz, la fotosíntesis se detiene. La respiración de la planta continúa, de día y de noche."),
            "Revisar en el libro: la respiración usa ese oxígeno."),
        "ficha": ("Ficha de inscripción", "Nombre:", "Correo:", "Teléfono:", "Fecha:", "Taller:", ("Dibujo", "Cerámica", "Fotografía"),
                  "Autorizo el uso de mi imagen en las fotos del taller.", "¿Por qué quieres participar?", "juana@ejemplo.com", "10/03/2027"),
        "termo": ("Acuerdo de préstamo", "La biblioteca presta un proyector para la feria de la escuela. Quien recibe el aparato lo devuelve con el cable y el control.",
                  "ID 000001", "Bibliotecaria", "Pedro Modelo", "ID 000002", "Profesor")},
    "fr": {
        "inventado": "Document inventé pour montrer l'application.", "nome": "Jeanne Exemple", "fone": "00 00 00 00 00",
        "declaracao": ("Attestation de présence", "Patiente : ", "Numéro d'identité : ", "000000000000", "Téléphone : ", "Clinique Exemple", (
            "Nous attestons que {0} était dans cette clinique lundi matin, de 8 h à 10 h, pour une consultation de routine.",
            "À la demande de {0}, ce document n'indique pas le motif de la consultation.",
            "La clinique conserve la trace de la visite et peut confirmer les informations ci-dessus à qui présente cette attestation. "
            "L'horaire indiqué comprend l'attente et la consultation.")),
        "arquivos": ("attestation", "compte rendu", "biologie", "fiche", "pret"),
        "ata": ("Compte rendu de réunion", "rénovation", "La rénovation a été approuvée par la majorité.", (
            "L'association des habitants s'est réunie à la mairie pour décider de la rénovation de l'aire de jeux.",
            "La rénovation a été approuvée par la majorité. Le devis choisi comprend de nouvelles balançoires et un nouveau sol.",
            "Les habitants ont demandé que les travaux commencent après les vacances, pour que les enfants profitent des jeux.",
            "La prochaine réunion portera sur l'éclairage de la place et sur le jardin partagé.")),
        "juntar": ("Contrat", "Reçu", "Facture", "{0}, page {1}"),
        "marcar": ("La photosynthèse", "leur propre nourriture", (
            "La chlorophylle, le pigment vert des feuilles,", "L'oxygène qui sort par les feuilles", "sans lumière, la photosynthèse s'arrête."), (
            "Les plantes produisent leur propre nourriture avec la lumière du soleil, l'eau et le gaz carbonique de l'air.",
            "La chlorophylle, le pigment vert des feuilles, absorbe la lumière. Cette énergie transforme l'eau et le gaz carbonique en glucose.",
            "L'oxygène qui sort par les feuilles est libéré pendant ce processus.",
            "La nuit, sans lumière, la photosynthèse s'arrête. La respiration de la plante continue, jour et nuit."),
            "Vérifier dans le livre : la respiration utilise cet oxygène."),
        "ficha": ("Fiche d'inscription", "Nom :", "E-mail :", "Téléphone :", "Date :", "Atelier :", ("Dessin", "Céramique", "Photo"),
                  "J'autorise l'utilisation de mon image dans les photos de l'atelier.", "Pourquoi voulez-vous participer ?", "jeanne@exemple.com", "10/03/2027"),
        "termo": ("Accord de prêt", "La bibliothèque prête un projecteur pour la fête de l'école. La personne qui le reçoit le rend avec le câble et la télécommande.",
                  "ID 000001", "Bibliothécaire", "Pierre Modèle", "ID 000002", "Professeur")}}
T = TEXTOS[IDIOMA]
NOME, FONE = T["nome"], T["fone"]
ARQ_DECLARACAO, ARQ_ATA, ARQ_BIOLOGIA, ARQ_FICHA, ARQ_TERMO = (f"{n}.pdf" for n in T["arquivos"])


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
        return RAIZ / "imagens" / f"guia_{self.guia}_{nome}_{self.modo}{'' if IDIOMA == 'pt' else '_' + IDIOMA}.png"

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
        from editor.idioma import tr
        QMessageBox.exec = lambda m: None
        QMessageBox.clickedButton = lambda m: next(b for b in m.buttons() if b.text() == tr("Não salvar"))
        self.j.close()
        self.app.quit()


def folha(titulo, *linhas):
    """Uma página A4 com título e parágrafos: cada linha é (y, texto)."""
    import pymupdf
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    p.insert_text((83, 64), titulo, fontname="hebo", fontsize=24)
    p.insert_text((83, 90), T["inventado"], fontname="heit", fontsize=11)
    for y, t in linhas:
        assert p.insert_textbox((83, y - 14, 512, y + 90), t, fontname="helv", fontsize=13, lineheight=1.5) >= 0, t
    return doc


def salvar(doc, arq):
    doc.save(arq)
    doc.close()
    return arq


# ------------------------------------------------------------------ anonimizar
def declaracao(pasta):
    titulo, paciente, documento, numero, fone, clinica, textos = T["declaracao"]
    doc = folha(titulo, *((210 + 66 * k, x.format(NOME)) for k, x in enumerate(textos)))
    for y, t in ((130, paciente + NOME), (152, documento + numero), (174, fone + FONE)):
        doc[0].insert_text((83, y), t, fontname="helv", fontsize=13)
    doc.new_page(width=595, height=842)
    doc.set_metadata({"title": f"{titulo}, {NOME}", "author": clinica})
    return salvar(doc, pasta / ARQ_DECLARACAO)


def anonimizar(a, pasta):
    import pymupdf
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from editor.idioma import tr
    f, j, numero = declaracao(pasta), a.j, T["declaracao"][3]
    a.abrir(f)
    # 1. marcar
    j._anonimizar("anon")
    for t in (numero, FONE):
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
    copia = pasta / f"{f.stem} ({tr('anonimizado')}).pdf"
    escolhido = {}

    def responder(m):
        m.setAttribute(Qt.WA_DontShowOnScreen)
        m.show()
        a.esperar(300)
        a.guardar("salvar", m)
        escolhido["b"] = next(b for b in m.buttons() if b.text() == tr("Salvar uma cópia…"))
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
        assert not [t for t in (NOME, NOME.split()[0], numero, FONE) if t in texto], texto
        assert T["declaracao"][6][0].split(" {0}")[0] in " ".join(texto.split()), texto
    with pymupdf.open(f) as doc:
        assert NOME in doc[0].get_text(), "o original mudou"


# ------------------------------------------------------------------ página escaneada
def ocr(a, pasta):
    import pymupdf
    from editor import ocr as leitura
    leitura.sem_o_idioma = lambda: ""  # quem lê o guia tem o idioma dele no Windows; o computador que fotografa pode não ter
    titulo, palavra, frase, textos = T["ata"]
    base = salvar(folha(titulo, *((140 + 66 * k, x) for k, x in enumerate(textos))), pasta / "base.pdf")
    doc = pymupdf.open()
    with pymupdf.open(base) as b:
        img = b[0].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    for _ in range(2):  # duas páginas, para aparecerem as duas escolhas
        doc.new_page(width=595, height=842).insert_image((0, 0, 595, 842), pixmap=img)
    f = salvar(doc, pasta / ARQ_ATA)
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
    a.sobre(base, frase)
    j._ferramenta("selecionar")
    j.buscar()
    pa = j.guia.painel
    pa.campo.setText(palavra)
    pa.procurar()
    a.esperar(1500)
    a.guardar("buscar")
    copia = pasta / "copia.pdf"
    j.aba.acervo.gravar(j.aba.estado, copia, j.aba.imagens)
    with pymupdf.open(f) as antes, pymupdf.open(copia) as depois:
        assert not antes[0].get_text().strip() and palavra in depois[0].get_text(), depois[0].get_text()


# ------------------------------------------------------------------ juntar
def juntar(a, pasta):
    import pymupdf
    from PySide6.QtGui import QPainter
    from PySide6.QtWidgets import QFileDialog
    contrato_, recibo_, nota_, folha_n = T["juntar"]
    cores = {recibo_: (.86, .93, .84), contrato_: (.99, .9, .74), nota_: (.82, .9, .97)}

    def pdf(nome, paginas):
        doc = pymupdf.open()
        for k in range(paginas):
            p = doc.new_page(width=595, height=842)
            p.draw_rect((0, 0, 595, 120), color=None, fill=cores[nome])
            p.insert_text((60, 76), nome if paginas == 1 else folha_n.format(nome, k + 1), fontname="hebo", fontsize=34)
            p.insert_text((60, 160), T["inventado"], fontname="heit", fontsize=13)
            for n in range(9):
                p.draw_line((60, 210 + n * 34), (535 if n % 4 != 3 else 330, 210 + n * 34), color=(.8, .8, .8), width=6)
        return salvar(doc, pasta / f"{nome.lower()}.pdf")

    contrato, recibo, nota = pdf(contrato_, 2), pdf(recibo_, 1), pdf(nota_, 1)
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
    QFileDialog.getOpenFileNames = lambda *x, **k: ([str(recibo), str(nota)], "")
    j._juntar(2)
    a.esperar(1200)
    a.guardar("juntados")
    # 3. a ordem trocada: o último vai para antes do recibo, como ao arrastar
    j._mover_paginas([3], 2)
    a.esperar(1200)
    a.guardar("ordem")
    copia = pasta / "copia.pdf"
    j.aba.acervo.gravar(j.aba.estado, copia, j.aba.imagens)
    with pymupdf.open(copia) as doc:
        assert [x.get_text().split("\n")[0] for x in doc] == [folha_n.format(contrato_, 1), folha_n.format(contrato_, 2), nota_, recibo_]
    with pymupdf.open(contrato) as doc:
        assert len(doc) == 2, "o original mudou"


# ------------------------------------------------------------------ marcar texto
def marcar(a, pasta):
    import pymupdf
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QPlainTextEdit
    titulo, escolhido, trechos, textos, comentario = T["marcar"]
    f = salvar(folha(titulo, *((140 + 66 * k, x) for k, x in enumerate(textos))), pasta / ARQ_BIOLOGIA)
    j = a.j
    a.abrir(f)
    # 1. selecionar: a barra mostra as cores
    j._ferramenta("selecionar")
    a.sobre(f, escolhido)
    a.esperar(400)
    assert a.v._tsel, "nada foi selecionado"
    a.guardar("selecionar")
    a.v.marcar_texto("grifo")
    # 2. várias cores e um comentário
    j._ferramenta("grifo")
    for cor, t in enumerate(trechos, 1):
        j._cor_rapida(cor)
        a.sobre(f, t)
    j._ferramenta("selecionar")

    def escrever(d):
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.findChild(QPlainTextEdit).setPlainText(comentario)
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
        assert sum(t == "Highlight" for t, _ in notas) == 4 and any(comentario in c for _, c in notas), notas


# ------------------------------------------------------------------ formulário
def formulario(a, pasta):
    import pymupdf
    from editor import campos as K
    titulo, nome, email, fone, data, oficina, opcoes, autorizo, por_que, endereco, dia = T["ficha"]
    doc = folha(titulo)
    p = doc[0]
    esc = lambda x, y, t: p.insert_text((x, y), t, fontname="helv", fontsize=13)  # noqa: E731
    linhas, letra = [], pymupdf.Font("helv")  # get_text_length não conta as letras com acento
    for x, fim, y, rotulo, resposta in ((83, 512, 140, nome, NOME), (83, 512, 178, email, endereco), (83, 290, 216, fone, FONE), (312, 512, 216, data, dia)):
        esc(x, y, rotulo)
        ini = round(x + letra.text_length(rotulo, 13) + 5)
        p.draw_line((ini, y + 3), (fim, y + 3))
        linhas.append((ini + 1, fim, y + 3, resposta))
    esc(83, 260, "   ".join([oficina, *(f"(   ) {x}" for x in opcoes)]).replace("   (", "  (", 1))
    p.draw_rect((83, 288, 95, 300)), esc(103, 299, autorizo)
    esc(83, 342, por_que), p.draw_rect((83, 352, 512, 430))
    f = salvar(doc, pasta / ARQ_FICHA)
    j = a.j
    a.abrir(f)
    # 1. escrever por cima, sem campos
    for x, fim, y, t in linhas:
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
        assert all(t in d2[0].get_text() for t in (NOME, endereco, FONE, dia)), d2[0].get_text()
    # 2. criar os campos
    while j.aba.hist.pode_desfazer:
        j.desfazer()
    j._ferramenta("selecionar")
    j.b_form.click()
    a.esperar(200)
    j.guia.campos.detectar(False)
    a.esperar(700)
    achados = [(o["tipo"], o["nome"]) for _, o in K.todos(j.aba.estado)]
    sem = lambda t: t.rstrip(" :")  # noqa: E731
    assert {*map(sem, (nome, email, fone, data, oficina))} <= {n for _, n in achados} and len(achados) == 9, achados
    a.v.ajustar("largura")
    a.esperar(500)
    a.guardar("detectar")
    # 3. preencher
    j.b_form.click()
    e = j.aba.estado
    for n, x in ((nome, NOME), (email, endereco), (fone, FONE), (oficina, opcoes[1])):
        e = K.preencher(e, sem(n), x)
    j.aba.aplicar(e)
    a.v.ajustar("largura")
    a.esperar(600)
    a.guardar("preencher")
    j.aba.acervo.gravar(j.aba.estado, copia, j.aba.imagens)
    with pymupdf.open(copia) as d2:
        campos = {w.field_name: w.field_value for w in d2[0].widgets()}
        assert campos[sem(nome)] == NOME, campos


# ------------------------------------------------------------------ espaço para assinar
def assinatura(a, pasta):
    import pymupdf
    from PySide6.QtCore import Qt
    from editor.assinatura import DialogoAssinatura
    titulo, texto, numero1, cargo1, nome2, numero2, cargo2 = T["termo"]
    f = salvar(folha(titulo, (140, texto)), pasta / ARQ_TERMO)
    j = a.j
    a.abrir(f)
    # 1. a janela preenchida
    d = DialogoAssinatura(j)
    d.setAttribute(Qt.WA_DontShowOnScreen)
    d._mais()
    for linha, dados in zip(d.linhas, ((NOME, numero1, cargo1), (nome2, numero2, cargo2))):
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
        assert len(doc) == 1 and NOME in t and numero2 in t and "gov.br" not in t, t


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
        if estranhos := set(sys.argv[1:]) - {*GUIAS, *TEXTOS}:
            sys.exit("Não conheço: " + ", ".join(sorted(estranhos)))
        quais, idiomas = ([x for x in todos if x in sys.argv[1:]] or list(todos) for todos in (GUIAS, TEXTOS))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            fila, ruins = [(i, g, m) for i in idiomas for g in quais for m in ("clara", "escura")], []

            def uma(x):
                i, g, m = x
                pasta = Path(t) / i / g / m
                pasta.mkdir(parents=True)
                amb = {**os.environ, "CARAMELO_IDIOMA": i, "EDITOR_PDF_DADOS": str(pasta / "dados"), "QT_SCALE_FACTOR": "1", "QT_ENABLE_HIGHDPI_SCALING": "0"}
                try:
                    ruim = subprocess.run([sys.executable, "-X", "utf8", __file__, "--um", g, m, str(pasta)], env=amb, cwd=RAIZ, timeout=120).returncode
                except subprocess.TimeoutExpired:  # não deixa o app aberto fora da tela
                    ruim = 1
                if ruim:
                    ruins.append(" ".join(x))
            with ThreadPoolExecutor(4) as ao_mesmo_tempo:  # quatro por vez, para não pesar no computador
                list(ao_mesmo_tempo.map(uma, fila))
            if ruins:
                sys.exit("Não ficaram prontas: " + ", ".join(ruins))
        print("Pronto: imagens/guia_*.png")
