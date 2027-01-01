"""Trecho na busca, tela cheia, janela estreita, menus, cores e o OCR que para sem travar."""
import sys, threading, time, warnings
from dataclasses import replace
import pymupdf, pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QDialog, QLabel, QLineEdit, QMenu, QPushButton, QToolButton
from editor import VERSAO, dialogos, fixos, janela as jan, local, ocr, paineis, pecas, pintura, tema
from editor.assinatura import DialogoAssinatura
from editor.sessao import Sessao
from test_tela import arrastar, ate, esperar, j, objs, tela  # noqa: F401

@pytest.fixture
def longo(tmp_path):
    d = pymupdf.open()
    for i in range(3): p = d.new_page(width=600, height=800); p.insert_text((50, 100), "O começo da frase traz a palavra memória no meio e segue", fontsize=11); p.insert_text((50, 115), "por mais uma linha. A memó-", fontsize=11); p.insert_text((50, 130), "ria volta aqui.", fontsize=11)
    c = tmp_path / "longo.pdf"; d.save(c); return c

@pytest.fixture
def busca(j, longo):
    j.abrir_arquivo(str(longo)); esperar(80); j.buscar(); pa = j.guia.painel; pa.campo.setText("memoria"); pa.procurar(); dado = lambda k: pa.resultados.item(k).data(Qt.UserRole + 1)
    assert ate(lambda: pa.resultados.count() and dado(pa.resultados.count() - 1)); pa.dado = dado; return pa

# ---------------------------------------------------------------- busca
def test_trecho_em_volta_do_resultado(busca):
    assert busca.dado(0) == ("…da frase traz a palavra ", "memória", " no meio e segue por mais uma linha. A memória volta aqui.")
    a = busca.dado(1); assert a[0].startswith("…") and a[0].endswith("linha. A ") and "Página 1: " in busca.resultados.item(0).data(Qt.AccessibleTextRole)

def test_lista_mostra_a_pagina_uma_vez_e_cabe(busca, tmp_path):
    l = busca.resultados; k = [l.item(i).data(Qt.UserRole)[2] for i in range(l.count())]; alt = [l.sizeHintForRow(i) for i in range(l.count())]; assert k[:2] == [0, 1] and alt[0] > alt[1]
    esperar(50); im = l.grab().toImage(); assert not im.isNull() and l.horizontalScrollBar().maximum() == 0

def test_nova_busca_descarta_trechos_atrasados(busca):
    n = busca.buscador.rodada; busca.campo.setText("frase"); busca.procurar(); busca._leu(n, 0, [("x", "y", "z")]); assert ate(lambda: busca.resultados.count() == 3 and busca.dado(2)) and all(busca.dado(i)[1] == "frase" for i in range(3))

def test_trecho_da_busca_em_pagina_escaneada_ou_vazia(j): assert j.aba.acervo.trechos(j.aba.estado.pags[0], [[0, 0, 1, 0, 0, 1, 1, 1]]) == [("", "", "")]

# ---------------------------------------------------------------- tela cheia
def test_tela_cheia_mostra_so_a_pagina_e_volta(j):
    pa = j.guia.painel; assert not pa.isVisible(); j._painel(); antes = j.cfg["painel"]; assert antes and pa.isVisible(); j._tela_cheia(); esperar(60)
    assert j.isFullScreen() and not any(w.isVisible() for w in (j.topo, j.barra, j.rodape, pa)) and j.opcoes.isVisible() and j.leitura.isVisible() and j.pg_leitura.text() == "1 de 3"
    j.buscar(); assert pa.isVisible() and j.cfg["painel"] == antes; j._painel(); assert not pa.isVisible()
    QTest.keyClick(j.vista, Qt.Key_Escape); esperar(60); assert not j.lendo and not j.isFullScreen() and all(w.isVisible() for w in (j.topo, j.barra, j.rodape, pa)) and not j.leitura.isVisible()

def test_esc_primeiro_cancela_e_so_depois_sai(j):
    v = j.vista; j._tela_cheia(); esperar(60); j._ferramenta("grifo"); QTest.keyClick(v, Qt.Key_Escape); assert j.lendo and v.ferramenta == "selecionar"
    arrastar(v, tela(v, 0, 99, 195), tela(v, 0, 250, 195)); assert v._tsel; QTest.keyClick(v, Qt.Key_Escape); assert j.lendo; QTest.keyClick(v, Qt.Key_Escape); assert not j.lendo

def test_recado_aparece_na_tela_cheia(j): j._tela_cheia(); j.avisar("oi"); assert j.recado_leitura.text() == "oi"; j._tela_cheia()

def test_fechar_em_tela_cheia_nao_reabre_nela(app, j):
    j.showMaximized(); esperar(30); j._tela_cheia(); esperar(30); d = j.sessao.dados; j.close(); w = jan.Janela(Sessao(d)); assert not w.isFullScreen() and not w.lendo; w.deleteLater()

def test_fechar_a_ultima_aba_sai_da_tela_cheia(j): j._tela_cheia(); j.fechar_guia(0); assert not j.lendo and j.topo.isVisible() and not j.barra.isVisible(); j._tela_cheia(); assert not j.lendo

# ---------------------------------------------------------------- espaço
def test_cabe_em_metade_da_tela(j):
    j.resize(683, 700); esperar(60); assert j.width() == 683
    for f in ("selecionar", "texto", "forma", "tarja"): j._ferramenta(f); esperar(20); assert j.width() == 683, f
    v = j.vista; v.definir_montagem(True); esperar(20); assert j.width() <= 760; v.definir_montagem(False)

def test_o_que_sai_da_barra_vai_para_o_menu(j):
    b = j.barra; fora = lambda: [w for w in b.saem if w.isHidden()]; b.setFixedWidth(3000); assert not fora() and b.b_mais.isHidden() and all(w.toolButtonStyle() == Qt.ToolButtonTextBesideIcon for w in b.com_nome)
    b.setFixedWidth(b.minimumSizeHint().width()); assert len(fora()) == len(b.saem) and not b.b_mais.isHidden(); m = QMenu(); b._encher(m); nomes = [a.text() for a in m.actions()]
    assert len(nomes) == len(b.saem) and all(nomes) and {"Anonimizar", "Formas", "Imprimir", "Refazer", "Incluir imagem"} <= set(nomes)
    next(a for a in m.actions() if a.text() == "Formulário").trigger(); assert j.vista.montando; assert j.b_ferr["grifo"].isVisibleTo(j) and j.b_salvar.isVisibleTo(j)

def test_opcoes_que_nao_cabem_sao_alcancadas_pelas_setas(j):
    o = j.opcoes; j._ferramenta("texto"); o.setFixedWidth(500); esperar(30); assert all(not s.isHidden() for s in o.setas) and not o.setas[0].isEnabled()
    for _ in range(12): o.setas[1].click()
    b = o.rolo.horizontalScrollBar(); assert b.value() == b.maximum() > 0 and not o.setas[1].isEnabled(); j._ferramenta("grifo"); assert b.value() == 0; o.setFixedWidth(3000); assert all(s.isHidden() for s in o.setas)

def test_abre_com_o_painel_recolhido(app, tmp_path):
    s = Sessao(tmp_path / "d"); s.config["painel"] = True; s.salvar_config()  # ficou aberto da última vez
    w = jan.Janela(Sessao(tmp_path / "d")); assert not w._painel_visivel(); w._painel(); assert w._painel_visivel()

def test_tela_inicial_sem_ferramentas(app, tmp_path):
    w = jan.Janela(Sessao(tmp_path / "d")); w.setAttribute(Qt.WA_DontShowOnScreen); w.aplicar_tema(); w.restaurar_sessao(); w.show(); assert not w.barra.isVisible() and not w.rodape.isVisible() and w.topo.isVisible(); g = w.screen().availableGeometry(); assert w.width() <= max(g.width(), w.minimumSizeHint().width()); w.close()

# ---------------------------------------------------------------- menus e avisos
def test_menu_do_cachorro_tem_as_funcoes_do_arquivo(j):
    m = QMenu(); j._menu_casa(m); t = [a.text() for a in m.actions()]; assert {"Compactar em uma cópia…", "Proteger com senha…", "PDF para imagens…", "Modo escuro", "Atalhos do teclado (F1)", f"Sobre o Caramelo {VERSAO}…"} <= set(t)
    j.fechar_guia(0); j._menu_casa(m); t = [a.text() for a in m.actions()]; assert "Compactar em uma cópia…" not in t and "Modo escuro" in t

def test_menu_de_paginas_separa_pagina_e_documento(j):
    assert j.b_pag.text() == "Páginas"; m = QMenu(); j._menu_paginas(m); t = [a.text() for a in m.actions()]; c = t.index("Para o documento todo")
    assert t.index("Excluir") < c < t.index("Numerar páginas…") and {"Dividir o documento…", "Marca-d'água…"} <= set(t[c:]) and "Juntar outro PDF depois…" in t[:c]

def test_aviso_some_ao_desfazer(j): j._excluir([0]); assert "Ctrl+Z" in j.recado.text(); j.desfazer(); assert j.recado.text() == ""; j.avisar("outro"); j.desfazer(); assert j.recado.text() == "outro"

def test_lista_de_atalhos_confere_com_os_do_app(j):
    d = pecas.janela_atalhos(j); t = " ".join(x.text() for x in d.findChildren(QLabel)); tem = {s.key().toString() for s in j.findChildren(jan.tema.QShortcut)}
    assert {"F11", "F1", "F4"} <= tem and all(k in t for k in ("Ctrl+O", "Ctrl+Shift+S", "F11", "F4", "Ctrl+W", "Ctrl+Tab", "Ctrl+D", "Ctrl+G", "Ctrl+9"))
    for k in ("Ctrl+O", "Ctrl+S", "Ctrl+Shift+S", "Ctrl+P", "Ctrl+W", "Ctrl+Tab", "Ctrl+Z", "Ctrl+Y", "Ctrl+F", "F3", "Shift+F3", "Ctrl+D", "Ctrl+G", "Ctrl+0", "Ctrl+9"): assert k in tem

def test_cancelar_vem_antes_na_assinatura(app):
    d = DialogoAssinatura(); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); b = d.botoes; assert b.button(b.StandardButton.Cancel).x() < b.button(b.StandardButton.Ok).x(); d.close()

def test_compactar_avisa_que_a_assinatura_perde_a_validade(j):
    tem = lambda: any("perde a validade" in x.text() for x in dialogos.DialogoCompactar(j.aba, j).findChildren(QLabel)); assert not tem(); j.aba.assinado = True; assert tem()

# ---------------------------------------------------------------- cores e acessibilidade
@pytest.mark.parametrize("cor,nome", [("#ffe45c", "amarelo"), ("#a5ec8f", "verde"), ("#8fdcf5", "azul claro"), ("#ffb3d1", "rosa"), ("#ffc27a", "laranja"), ("#1d2430", "cinza"), ("#d62f2f", "vermelho"), ("#1f5fd6", "azul"), ("#12834a", "verde"), ("#8a3fc7", "roxo"), ("#ffffff", "branco"), ("#000000", "preto"), ("#808080", "cinza"), ("#6b3f1a", "marrom")])
def test_nome_das_cores(cor, nome): assert tema.nome_cor(cor) in (nome, "azul" if cor == "#1d2430" else nome)

def test_botoes_tem_nome_e_tamanho(j):
    j._ferramenta("selecionar"); esperar(20); bs = [b for b in j.opcoes.dentro.findChildren(QToolButton) if not b.isHidden()]; assert len(bs) >= 5 and all(b.accessibleName() and b.height() >= 24 for b in bs) and "Marcar de amarelo" in [b.accessibleName() for b in bs]
    assert all(b.accessibleName() for b, *_ in j.guia.painel.nav)

def test_contraste_dos_contornos():
    def lum(c): q = QColor(c); f = lambda x: x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4; return .2126 * f(q.redF()) + .7152 * f(q.greenF()) + .0722 * f(q.blueF())
    def razao(a, b): x, y = sorted((lum(a), lum(b)), reverse=True); return (x + .05) / (y + .05)
    for t in (tema.CLARO, tema.ESCURO):
        for f in ("campo", "barra", "painel"): assert razao(t["contorno"], t[f]) >= 3, f
        assert razao(t["foco"], t["ativo"]) >= 2 and razao(t["apagado"], t["barra"]) < razao(t["fraco"], t["barra"])

def test_letra_escura_aparece_na_pagina_escura(app):
    assert pintura.cor_na_tela("#1d2430", True).lightnessF() > .8 and pintura.cor_na_tela("#1d2430", False) == QColor("#1d2430") and pintura.cor_na_tela("#ffe45c", True) == QColor("#ffe45c")
    def mais_clara(o, escuro):
        im = QImage(200, 60, QImage.Format_RGB32); im.fill(QColor(tema.PAGINA_ESCURA)); p = QPainter(im); pintura.pintar(p, o, escuro=escuro); p.end(); return max(im.pixelColor(x, y).lightness() for x in range(200) for y in range(60))
    o = {"id": "a", "t": "texto", "texto": "Nota", "x": 5, "y": 5, "w": 180, "h": 40, "rot": 0, "cor": "#1d2430", "fonte": "Arial", "tam": 24, "alinhar": "esq", "negrito": False, "italico": False, "fundo": "", "traco": "", "esp": 1, "opac": 1}
    assert mais_clara(o, True) > 180 and mais_clara(o, False) < 60

def test_miniaturas_escurecem_com_a_pagina(j):
    pa, pag = j.guia.painel, j.aba.estado.pags[0]; assert ate(lambda: pa.miniatura(pag)); claro = pa.miniatura(pag).toImage().pixelColor(3, 3).lightness(); j._pagina_escura(); assert ate(lambda: pa.miniatura(pag)); assert claro > 240 and pa.miniatura(pag).toImage().pixelColor(3, 3).lightness() < 60

# ---------------------------------------------------------------- OCR
class Lento:
    """Faz as vezes do acervo: cada página demora até ser liberada."""
    def __init__(self): self.solta, self.feitas, self.agora, self.juntas, self.incorporou, self.t = threading.Event(), [], set(), 0, 0, threading.Lock()
    def falta_ler(self, p): return True
    def reconhecer(self, p):
        with self.t: self.juntas += p in self.agora; self.agora.add(p)
        self.solta.wait(5)
        with self.t: self.agora.discard(p); self.feitas.append(p)
    def incorporar(self, parar): self.incorporou += 1

def test_parar_o_ocr_nao_espera_a_pagina(app):
    a = Lento(); l = ocr.Leitor(a); leu, fim = [], []; l.leu.connect(lambda p, *_: leu.append(p)); l.acabou.connect(lambda *k: fim.append(k)); l.iniciar([1, 2, 3, 4]); assert ate(lambda: len(a.agora) == 2)
    t = time.perf_counter(); assert l.interromper() == 0 and time.perf_counter() - t < .1 and not l.ativo
    l.iniciar([4, 1]); esperar(60); assert l.ativo and not a.juntas and not a.feitas  # o novo pedido espera o anterior terminar
    a.solta.set(); assert ate(lambda: fim) and fim == [(2, "")] and not a.juntas and sorted(a.feitas) == [1, 1, 2, 4] or sorted(a.feitas) == [1, 3, 4, 4]; assert a.incorporou == 1 and not l.ativo

def test_fechar_descarta_avisos_atrasados(app):
    a = Lento(); l = ocr.Leitor(a); leu = []; l.leu.connect(lambda p, *_: leu.append(p)); l.iniciar([1, 2]); assert ate(lambda: len(a.agora) == 2); threading.Timer(.1, a.solta.set).start(); l.parar(); assert len(a.feitas) == 2 and not l._antigas; esperar(60); assert not leu

def test_erro_na_primeira_pagina_para_tudo(app):
    a = Lento(); a.reconhecer = lambda p: 1 / 0; l = ocr.Leitor(a); fim = []; l.acabou.connect(lambda *k: fim.append(k)); l.iniciar(list(range(9))); assert ate(lambda: fim) and fim[0][0] == 0 and "zero" in fim[0][1]; esperar(40); assert len(fim) == 1

# ---------------------------------------------------------------- preparo para o instalador
def test_caminhos_no_programa_instalado(tmp_path):
    import os, subprocess
    c = f"import sys; sys.frozen=True; sys.executable=r'{tmp_path}\\prog\\Caramelo.exe'\nfrom editor import local\nprint(local.DADOS, local.MODELOS, local.proprio('--compactar','a'), sep='|')"; amb = {k: v for k, v in os.environ.items() if k != "EDITOR_PDF_DADOS"}
    s = subprocess.run([sys.executable, "-c", c], cwd=local.RAIZ, env={**amb, "LOCALAPPDATA": str(tmp_path), "XDG_DATA_HOME": str(tmp_path)}, capture_output=True, text=True, timeout=30).stdout.strip().split("|")
    casa = tmp_path / ("Caramelo" if os.name == "nt" else "caramelo"); assert s[0] == str(casa / "dados") and s[1] == str(casa / "modelos") and "-m" not in s[2] and "--compactar" in s[2] and local.proprio("x")[1] == ["-m", "editor", "x"]

def test_compactar_pelo_proprio_programa(j, tmp_path):
    d = dialogos.DialogoCompactar(j.aba, j); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); d._ir(); assert ate(lambda: d.b_ir.isEnabled(), 20) and "Não foi possível" not in d.recado.text(); d.reject()

def test_sobre_mostra_versao_autoria_e_licenca(app, monkeypatch):
    abertos = []; monkeypatch.setattr(dialogos.QDesktopServices, "openUrl", lambda u: abertos.append(u.toLocalFile())); d = dialogos.DialogoSobre(); t = " ".join(r.text() for r in d.findChildren(QLabel))
    assert VERSAO in t and "©" in t and "AGPL 3" in t and "sem nenhuma garantia" in t
    b = next(b for b in d.findChildren(dialogos.QPushButton) if b.text() == "Ver as licenças"); b.click(); assert len(abertos) == 1 and d.licencas().is_dir(); d.close()

# ---------------------------------------------------------------- Enter no botão em foco
@pytest.mark.parametrize("nome", ["sobre", "senha", "compactar", "números", "marca-d'água", "exportar", "imprimir", "editor, imagem nova", "editor, editando", "modelo", "assinatura", "atualizar", "atualizar sozinha", "imagens"])
def test_enter_aciona_o_botao_em_foco(j, nome):
    """O Enter em "Cancelar" salvava, compactava ou baixava: acionava o botão principal, e não o que estava em foco."""
    from editor import atualizar, baixar, imagem, imagens_pdf, impressao, recorte
    img = QImage(300, 200, QImage.Format_RGB32); img.fill(Qt.red); v = atualizar.Versao("9.0.0", 55_000_000, "a" * 64, "- x")
    d = {"sobre": lambda: dialogos.DialogoSobre(j), "senha": lambda: dialogos.DialogoSenha(True, True, j), "compactar": lambda: dialogos.DialogoCompactar(j.aba, j), "números": lambda: dialogos.DialogoNumeros(j.aba, 0, j),
         "marca-d'água": lambda: dialogos.DialogoMarca(j.aba, 0, j), "exportar": lambda: impressao.DialogoExportar(j.aba, 0, j), "imprimir": lambda: impressao.DialogoImpressao(j.aba, 0, j), "editor, imagem nova": lambda: imagem.EditorImagem(img, j),
         "editor, editando": lambda: imagem.EditorImagem(img, j, editando=True), "modelo": lambda: baixar.DialogoModelo([recorte.OLHO], j), "assinatura": lambda: DialogoAssinatura(j), "atualizar": lambda: atualizar.DialogoAtualizar(v, j),
         "atualizar sozinha": lambda: atualizar.DialogoAtualizar(v, j, True), "imagens": lambda: imagens_pdf.DialogoImagens([], j.sessao.abas_dir, j)}[nome]()
    d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); QApplication.setActiveWindow(d); esperar(250); foi = []; bs = [b for b in d.findChildren(QAbstractButton) if isinstance(b, (QPushButton, QToolButton))]
    if nome == "atualizar sozinha": [QTest.keyClick(d.focusWidget() or d, t) for t in (Qt.Key_Return, Qt.Key_Space)]; assert d.isVisible() and d.b_ir.isEnabled() and not d.dispensar.isChecked()  # quem digitava não baixa nem fecha
    for b in bs:  # só anota: nada é salvo, impresso nem baixado
        with warnings.catch_warnings(): warnings.simplefilter("ignore"); b.disconnect(b, None, None, None)
        b.clicked.connect(lambda *_, b=b: foi.append(b))
    if nome == "senha": d.um.setText("abcdefgh"); d.dois.setText("abcdefgh"); d.dois.setFocus()
    if nome == "assinatura": [c.setText(t) for c, t in zip(d.linhas[0], ("Ana Souza", "529.982.247-25", "Médica"))]; d.linhas[0][0].setFocus()
    if nome not in ("atualizar sozinha", "imagens"):  # quem abre a janela e aperta Enter, sem escolher um botão, faz a ação principal
        QTest.keyClick(d.focusWidget() or d, Qt.Key_Return); assert foi == ([b for b in bs if b.objectName() == "principal"] or [d.botoes.button(d.botoes.StandardButton.Ok)])
    com_foco = [b for b in bs if b.isVisible() and b.isEnabled() and b.focusPolicy() & Qt.TabFocus]; assert com_foco
    for b in com_foco:
        for tecla in (Qt.Key_Return, Qt.Key_Enter):
            foi.clear(); b.setFocus(); assert b.hasFocus(); QTest.keyClick(b, tecla); assert foi == [b], b.text() or b.toolTip()
    d.done(0)
