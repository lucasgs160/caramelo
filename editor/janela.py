"""Janela principal: abas, barras de ferramentas, salvar e fechar."""
from __future__ import annotations

import zlib
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QRectF, QSize, QTimer, QUrl, Qt
from PySide6.QtGui import QActionGroup, QColor, QDesktopServices, QGuiApplication, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
                               QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QSplitter, QStackedWidget,
                               QToolButton, QVBoxLayout, QWidget)

from . import VERSAO, dialogos, idioma, ocr, pintura, tema
from .idioma import tr, trn
from .local import INSTALADO, LEITOR_PADRAO, TEM_FORMATOS, WINDOWS
from .janela_arquivos import Arquivos
from .janela_base import Guia
from .faixa_abas import Abas
from .janela_comparar import Comparacoes
from .janela_lados import Lados
from .janela_objetos import Objetos
from .janela_opcoes import BarraOpcoes
from .janela_paginas import Paginas
from .paineis import BUSCA, Painel
from .painel_campos import PainelCampos
from .pdfio import SenhaNecessaria
from .pecas import Barra, Dica, FaixaOpcoes, janela_atalhos, teclas
from .sessao import Aba, Sessao
from .vista import Vista

CAPA = (124, 166)  # tamanho das capas na tela inicial


class Janela(Arquivos, BarraOpcoes, Paginas, Objetos, Lados, Comparacoes, QMainWindow):
    lendo = False  # tela cheia
    apresentacao = None  # enquanto dura, a janela não recebe mouse nem teclado

    def __init__(self, sessao: Sessao):
        super().__init__()
        self._anon_dados = True
        self.sessao, self.cfg = sessao, sessao.config
        self.cfg["painel"] = False  # cada abertura começa com a página inteira; F4 mostra o painel
        self.guias: list[Guia] = []
        self.setWindowTitle(tema.NOME)
        self.setAcceptDrops(True)
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(1320, area.width() - 16), min(860, area.height() - 48))  # a barra de título fica por fora
        self._icones: list = []
        self._preparada = self._mostrou = False
        self._montar()
        self._atalhos()
        if self.cfg["geometria"]:
            self.restoreGeometry(QByteArray.fromBase64(self.cfg["geometria"].encode()))
        self._situar()

    # ================================================================ montagem
    def _botao(self, icone, dica, fn=None, marcavel=False, texto="") -> QToolButton:
        b = QToolButton()
        b.setIcon(tema.icone(icone))
        b.setIconSize(QSize(21, 21))
        b.setToolTip(dica)
        b.setAccessibleName(dica.split(" (")[0])
        b.setCheckable(marcavel)
        if texto:
            b.setText(texto)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        if fn:
            b.clicked.connect(lambda _=False: fn())
        self._icones.append((b, icone))
        return b

    def _ferr(self, f, dica):
        b = self._botao(f, dica, lambda: self._ferramenta(f), True)
        self.ferr.addButton(b)
        self.b_ferr[f] = b
        return b

    @staticmethod
    def _sep():
        s = QFrame()
        s.setObjectName("sep")
        s.setFixedSize(1, 22)
        return s

    def _montar(self):
        raiz = QWidget()
        v = QVBoxLayout(raiz)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.setCentralWidget(raiz)
        # abas
        topo = QWidget()
        topo.setObjectName("abas")
        topo.setAttribute(Qt.WA_StyledBackground)
        th = QHBoxLayout(topo)
        th.setContentsMargins(8, 0, 6, 0)
        th.setSpacing(6)
        casa = QToolButton()
        casa.setObjectName("casa")
        casa.setIcon(QIcon(tema.cachorro(56, 2)))
        casa.setIconSize(QSize(28, 28))
        casa.setToolTip(tr("Abrir, juntar, digitalizar, converter, comparar, reparar e atalhos"))
        casa.setAccessibleName(tr("Menu do Caramelo"))
        casa.setPopupMode(QToolButton.InstantPopup)
        mc = QMenu(casa)
        mc.aboutToShow.connect(lambda: self._menu_casa(mc))
        casa.setMenu(mc)
        th.addWidget(casa)
        self.abas = Abas(self)
        self.abas.setTabsClosable(True)
        self.abas.setMovable(True)
        self.abas.setExpanding(False)
        self.abas.setElideMode(Qt.ElideMiddle)
        self.abas.setUsesScrollButtons(True)
        self.abas.currentChanged.connect(self._trocou)
        self.abas.tabMoved.connect(self._moveu)
        self.abas.tabCloseRequested.connect(self.fechar_guia)
        th.addWidget(self.abas, 1)
        self.b_versao = QPushButton(tr("Atualizar"))
        self.b_versao.setFocusPolicy(Qt.TabFocus)
        self.b_versao.clicked.connect(lambda: self.atualizar())
        self.b_versao.hide()
        th.addWidget(self.b_versao)
        self._espera = QTimer(self, interval=3000, singleShot=True)
        self._espera.timeout.connect(self._oferecer)
        self._ofereceu = False  # a janela da versão nova só abre sozinha uma vez
        self.ao_fechar = lambda: None
        self._pedidos, self._atendendo, self._aceitos = [], False, []  # do botão direito do Explorador
        self._espera_pedidos = QTimer(self, singleShot=True)
        self._espera_pedidos.timeout.connect(self._atender)
        self._atualizador, self.instalar, self.reabrir = None, None, False  # `instalar`: a versão a instalar depois de fechar
        th.addWidget(self._botao("mais", tr("Abrir outro PDF (Ctrl+O)"), self.abrir))
        v.addWidget(topo)
        self.topo = topo
        # ferramentas
        barra = self.barra = Barra()
        h = QHBoxLayout(barra)
        h.setContentsMargins(8, 3, 8, 3)
        h.setSpacing(2)
        self.b_painel = self._botao("painel", tr("Mostrar ou ocultar o painel lateral (F4)"), self._painel, True)
        h.addWidget(self.b_painel)
        b_abrir = self._botao("abrir", tr("Abrir (Ctrl+O)"), self.abrir)
        h.addWidget(b_abrir)
        self.b_salvar = self._botao("salvar", tr("Salvar (Ctrl+S)"), self.salvar)
        self.b_salvar.setPopupMode(QToolButton.MenuButtonPopup)
        m = QMenu(self.b_salvar)
        m.addAction(tr("Salvar"), self.salvar)
        m.addAction(tr("Salvar como…"), self.salvar_como)
        m.addSeparator()
        a = m.addAction(tema.icone("cadeado"), tr("Proteger com senha…"), self.proteger)
        self._icones.append((a, "cadeado"))
        m.addAction(tr("Dados do arquivo…"), self.dados_do_arquivo)
        m.addAction(tr("Compactar em uma cópia…"), self.compactar)
        m.addAction(tr("Achatar em uma cópia…"), self.achatar)
        m.addAction(tr("PDF para imagens…"), self.exportar)
        m.addAction(tr("Extrair imagens…"), self.extrair_imagens)
        self._item_formatos(m)
        sem = m.addAction(tr("Cópia sem as anotações da apresentação…"), self.copia_sem_falas)
        m.aboutToShow.connect(lambda: sem.setVisible(bool(self.aba and self.aba.estado.falas)))
        self.b_salvar.setMenu(m)
        self.b_imprimir = self._botao("imprimir", tr("Imprimir (Ctrl+P)"), self.imprimir)
        self.b_desf = self._botao("desfazer", tr("Desfazer (Ctrl+Z)"), self.desfazer)
        self.b_ref = self._botao("refazer", tr("Refazer (Ctrl+Y)"), self.refazer)
        for w in (self.b_salvar, self.b_imprimir, self._sep(), self.b_desf, self.b_ref, self._sep()):
            h.addWidget(w)
        self.ferr = QButtonGroup(self)
        self.b_ferr = {}
        for f, dica in (("selecionar", tr("Selecionar texto e objetos (V ou Esc)")), ("mao", tr("Mover a página (segure Espaço)"))):
            h.addWidget(self._ferr(f, dica))
        # o que mais se usa ao ler e estudar fica junto e em destaque
        estudo = QFrame()
        estudo.setObjectName("estudo")
        he = QHBoxLayout(estudo)
        he.setContentsMargins(4, 0, 4, 0)
        he.setSpacing(2)
        for f, dica in (("grifo", tr("Marcar texto, na altura da letra (G)")), ("marca", tr("Marca-texto livre, para imagens e páginas escaneadas")),
                        ("sublinhado", tr("Sublinhar texto (S)")), ("riscado", tr("Riscar texto (R)")), ("tinta", tr("Caneta (C)")),
                        ("borracha", tr("Borracha: apaga riscos e marca-texto (B)")), ("nota", tr("Comentário (N)"))):
            he.addWidget(self._ferr(f, dica))
        h.addSpacing(6)
        h.addWidget(estudo)
        h.addSpacing(6)
        h.addWidget(self._ferr("texto", tr("Caixa de texto (T)")))
        self.b_imagem = self._botao("imagem", tr("Incluir imagem"), self.incluir_imagem)
        h.addWidget(self.b_imagem)
        b = self.b_forma = self._botao("forma", tr("Formas"), None, True)
        b.setPopupMode(QToolButton.InstantPopup)
        mf = self.menu_formas = QMenu(b)
        for f, t in pintura.FORMAS:
            a = mf.addAction(tema.icone(f), t, lambda f=f: self._ferramenta("forma", f))
            self._icones.append((a, f))
        mf.addSeparator()
        a = mf.addAction(tema.icone("anonimizar"), tr("Tarja que apaga (anonimizar)"), lambda: self._ferramenta("tarja"))
        self._icones.append((a, "anonimizar"))
        b.setMenu(mf)
        self.ferr.addButton(b)
        self.b_ferr["forma"] = b
        h.addWidget(b)
        h.addWidget(self._sep())
        self.b_pag = self._botao("paginas", tr("Inserir, girar, cortar, mudar o tamanho, excluir, numerar, juntar, dividir e reconhecer texto"), None, texto=tr("Páginas"))
        self.b_pag.setAccessibleName(tr("Páginas"))
        self.b_pag.setPopupMode(QToolButton.InstantPopup)
        mp = QMenu(self.b_pag)
        mp.aboutToShow.connect(lambda: self._menu_paginas(mp))
        self.b_pag.setMenu(mp)
        h.addWidget(self.b_pag)
        self.b_ass = self._botao("assinatura", tr("Espaço para assinatura do gov.br"), self.assinatura, texto=tr("Assinatura"))
        h.addWidget(self.b_ass)
        b = self.b_anon = self._botao("anonimizar", tr("Anonimizar (A): apaga do arquivo, para sempre, o que você marcar"), None, True, tr("Anonimizar"))
        b.setPopupMode(QToolButton.InstantPopup)
        ma = QMenu(b)
        ma.addAction(tr("Seguir o texto, como um marca-texto (A)"), lambda: self._anonimizar("anon"))
        ma.addAction(tr("Tarja livre, para imagens e páginas escaneadas"), lambda: self._anonimizar("tarja"))
        ma.addSeparator()
        ma.addAction(tr("Buscar uma palavra e anonimizar todas…"), self._buscar_para_anon)
        b.setMenu(ma)
        self.ferr.addButton(b)
        self.b_ferr["anon"] = self.b_ferr["tarja"] = b
        h.addWidget(b)
        self.b_form = self._botao("formulario", tr("Montar formulário: criar e ajustar os campos de preencher"), self._montagem, True, tr("Formulário"))
        h.addWidget(self.b_form)
        self.b_mais = self._botao("reticencias", tr("Mais ferramentas"))
        barra.preparar_mais(self.b_mais)
        h.addWidget(self.b_mais)
        h.addStretch()
        self.b_busca = self._botao("buscar", tr("Buscar (Ctrl+F)"), self.buscar)
        self.b_tema = self._botao("escuro", tr("Modo escuro"), self._tema)
        self.b_tema.setPopupMode(QToolButton.MenuButtonPopup)
        mt = QMenu(self.b_tema)
        self.a_escuro = mt.addAction(tr("Interface escura"), self._tema)
        self.a_escuro.setCheckable(True)
        self.a_pag = mt.addAction(tr("Escurecer também as páginas"), self._pagina_escura)
        self.a_pag.setCheckable(True)
        self.b_tema.setMenu(mt)
        h.addWidget(self.b_busca)
        h.addWidget(self.b_tema)
        for b in barra.findChildren(QToolButton):  # mais baixa que as outras faixas: sobra altura para a página
            b.setIconSize(QSize(20, 20))
        v.addWidget(barra)
        barra.com_nome = [self.b_anon, self.b_pag, self.b_ass, self.b_form]
        barra.saem = [self.b_form, self.b_ass, self.b_anon, self.b_imagem, self.b_forma, self.b_imprimir, b_abrir,
                      self.b_ferr["mao"], self.b_ref]
        # opções da ferramenta
        self.opcoes = FaixaOpcoes()
        self.lop = self.opcoes.itens
        self.leitura = QWidget()  # só na tela cheia, no lugar do rodapé
        hl = QHBoxLayout(self.leitura)
        hl.setContentsMargins(8, 0, 0, 0)
        hl.setSpacing(10)
        self.recado_leitura = Dica()
        self.recado_leitura.setObjectName("dica")
        self.recado_leitura.setMaximumWidth(360)
        self.pg_leitura = QLabel()
        hl.addWidget(self.recado_leitura)
        hl.addWidget(self.pg_leitura)
        sair = QPushButton(tr("Sair da tela cheia"))
        sair.setToolTip(tr("Esc ou F11"))
        sair.setFocusPolicy(Qt.TabFocus)
        sair.clicked.connect(lambda: self._tela_cheia(False))
        hl.addWidget(sair)
        self.leitura.hide()
        self.opcoes.fim.addWidget(self.leitura)
        self._contexto, self._sinc = None, []
        v.addWidget(self.opcoes)
        v.addWidget(self._faixa_ocr())
        v.addWidget(self._faixa_comparar())
        # conteúdo
        self.pilha = QStackedWidget()
        self.inicio = self._tela_inicial()
        self.pilha.addWidget(self.inicio)
        self.abrindo = QLabel(alignment=Qt.AlignCenter)
        self.abrindo.setObjectName("abrindo")
        self.pilha.addWidget(self.abrindo)
        self._montar_lados()
        meio = QHBoxLayout()
        meio.setSpacing(0)
        meio.addWidget(self.pilha, 1)
        meio.addWidget(self._painel_diferencas())
        v.addLayout(meio, 1)
        # rodapé
        r = self.rodape = QWidget()
        r.setObjectName("rodape")
        r.setAttribute(Qt.WA_StyledBackground)
        rh = QHBoxLayout(r)
        rh.setContentsMargins(10, 3, 10, 3)
        rh.setSpacing(4)
        self.pg = QSpinBox()
        self.pg.setButtonSymbols(QSpinBox.NoButtons)
        self.pg.setAlignment(Qt.AlignCenter)
        self.pg.setFixedWidth(62)
        self.pg.setKeyboardTracking(False)
        self.pg.setAccessibleName(tr("Página atual"))
        self.pg.valueChanged.connect(lambda n: self.vista and n - 1 != self.vista.atual and self.vista.ir_para(n - 1))
        self.pg_total = QLabel()
        rh.addWidget(QLabel(tr("Página")))
        rh.addWidget(self.pg)
        rh.addWidget(self.pg_total)
        self.b_voltar = QPushButton()
        self.b_voltar.setToolTip(tr("Volta ao ponto em que você clicou no link (Alt+←)"))
        self.b_voltar.setFocusPolicy(Qt.TabFocus)
        self.b_voltar.clicked.connect(self._voltar)
        self.b_voltar.hide()
        rh.addWidget(self.b_voltar)
        self.recado = Dica(corte=Qt.ElideMiddle)  # o fim do caminho é o nome do arquivo
        self.recado.setObjectName("dica")
        rh.addSpacing(18)
        rh.addWidget(self.recado, 1)
        self._apaga_recado = QTimer(self, singleShot=True, interval=6000)
        self._apaga_recado.timeout.connect(lambda: self.avisar(""))
        self.b_cont = self._botao("continuo", tr("Rolagem contínua"), lambda: self._modo("continuo"), True)
        self.b_unica = self._botao("unica", tr("Uma página por vez"), lambda: self._modo("unica"), True)
        for b in (self.b_painel, self.b_cont, self.b_unica):  # estados de exibição não competem com a ferramenta ativa
            b.setProperty("quieto", True)
        self.b_larg = self._botao("largura", tr("Ajustar à largura (Ctrl+0)"), lambda: self.vista.ajustar("largura"))
        self.b_cheia = self._botao("pagina", tr("Ajustar à página (Ctrl+9)"), lambda: self.vista.ajustar("pagina"))
        self.b_separar = self._botao("separar", tr("Separar e voltar a um PDF na tela"), lambda: self.guia.par and self._separar(self.guia.par), texto=tr("Separar"))
        self.b_separar.hide()
        self.pilha.currentChanged.connect(lambda _: self._situar_separar())
        rh.addWidget(self.b_separar)
        for w in (self.b_cont, self.b_unica, self._sep(), self.b_larg, self.b_cheia,
                  self._botao("menos", tr("Diminuir zoom (Ctrl+-)"), lambda: self._zoom(1 / 1.15))):
            rh.addWidget(w)
        self.zoom = QSpinBox()
        self.zoom.setRange(8, 1600)
        self.zoom.setSuffix(" %")
        self.zoom.setButtonSymbols(QSpinBox.NoButtons)
        self.zoom.setAlignment(Qt.AlignCenter)
        self.zoom.setFixedWidth(70)
        self.zoom.setKeyboardTracking(False)
        self.zoom.setAccessibleName("Zoom")
        self.zoom.valueChanged.connect(lambda z: self.vista and self.vista.definir_zoom(z / 100))
        rh.addWidget(self.zoom)
        rh.addWidget(self._botao("mais", tr("Aumentar zoom (Ctrl++)"), lambda: self._zoom(1.15)))
        rh.addWidget(self._sep())
        b = self._botao("tela_cheia", tr("Tela cheia (F11). Na seta, apresentar"), self._tela_cheia)
        b.setPopupMode(QToolButton.MenuButtonPopup)
        ms = QMenu(b)
        for icone, nome, fn in (("tela_cheia", tr("Tela cheia para ler") + "\tF11", self._tela_cheia), ("apresentar", tr("Apresentar") + "\t" + teclas("Shift+F5"), self.apresentar),
                                ("nota", tr("Tela do apresentador"), lambda: self.apresentar(True))):
            a = ms.addAction(tema.icone(icone), nome, lambda fn=fn: fn())
            self._icones.append((a, icone))
        a.setToolTip(tr("Para escrever as anotações e ensaiar, com uma tela só"))
        ms.setToolTipsVisible(True)
        b.setMenu(ms)
        rh.addWidget(b)
        v.addWidget(r)

    def _tela_inicial(self):
        w = QWidget()
        w.setObjectName("inicio")
        w.setAttribute(Qt.WA_StyledBackground)
        fora = QHBoxLayout(w)
        fora.addStretch(1)
        v = QVBoxLayout()
        v.setSpacing(12)
        fora.addLayout(v, 3)
        fora.addStretch(1)
        v.addStretch(1)
        marca = QHBoxLayout()
        marca.setSpacing(22)
        cao = QLabel()
        cao.setPixmap(tema.cachorro(132, 2))
        marca.addWidget(cao)
        nome = QVBoxLayout()
        nome.setSpacing(0)
        nome.addStretch()
        t = QLabel(tema.NOME.lower())
        t.setObjectName("marcaInicio")
        nome.addWidget(t)
        d = QLabel(tr("Abra um arquivo ou arraste um PDF ou imagens para esta janela."))
        d.setObjectName("fraco")
        nome.addWidget(d)
        nome.addStretch()
        marca.addLayout(nome)
        marca.addStretch()
        v.addLayout(marca)
        h = QHBoxLayout()
        a = QPushButton(tr("Abrir PDF"))
        a.setObjectName("principal")
        a.clicked.connect(self.abrir)
        n = QPushButton(tr("Criar PDF em branco"))
        n.clicked.connect(lambda: self.abrir_arquivo(None))
        c = self.b_converter = QPushButton(tr("Converter"))
        c.setIcon(tema.icone("seta_baixo"))
        c.setLayoutDirection(Qt.RightToLeft)  # a seta depois do nome
        self._icones.append((c, "seta_baixo"))
        m = QMenu(c)
        m.setLayoutDirection(Qt.LeftToRight)
        for ic, t, fn in (("digitalizar", tr("Digitalizar…"), self.digitalizar), ("imagem", tr("Imagens para PDF…"), lambda: self.imagens_para_pdf()), ("paginas", tr("Juntar em um PDF…"), self.juntar_em_um), ("paginas", tr("PDF para imagens…"), self.exportar),
                          ("imagem", tr("Extrair imagens…"), self.extrair_imagens), *([("salvar", tr("Salvar em PDF/A ou PDF/X…"), self.salvar_formato)] if TEM_FORMATOS else [])):
            self._icones.append((m.addAction(tema.icone(ic), t, fn), ic))
        c.setMenu(m)
        h.addWidget(a)
        h.addWidget(n)
        h.addWidget(c)
        h.addStretch()
        v.addLayout(h)
        v.addSpacing(16)
        self.t_rec = QLabel(tr("Recentes"))
        self.t_rec.setObjectName("titulo")
        v.addWidget(self.t_rec)
        self.recentes = QListWidget()
        self.recentes.setObjectName("capas")
        self.recentes.setViewMode(QListWidget.IconMode)
        self.recentes.setMovement(QListWidget.Static)
        self.recentes.setResizeMode(QListWidget.Adjust)
        self.recentes.setIconSize(QSize(*CAPA))
        self.recentes.setGridSize(QSize(CAPA[0] + 34, CAPA[1] + 62))
        self.recentes.setWordWrap(True)
        self.recentes.setTextElideMode(Qt.ElideRight)
        self.recentes.setMinimumHeight(CAPA[1] + 76)
        self.recentes.itemActivated.connect(lambda i: self.abrir_arquivo(i.data(Qt.UserRole)))
        self.recentes.itemClicked.connect(lambda i: self.abrir_arquivo(i.data(Qt.UserRole)))
        v.addWidget(self.recentes)
        v.addStretch(2)
        return w

    def _encher_recentes(self):
        self.recentes.clear()
        for c in self.cfg["recentes"]:
            p = Path(c)
            if p.exists():
                i = QListWidgetItem(QIcon(self._capa(c)), p.stem)
                i.setData(Qt.UserRole, c)
                i.setToolTip(c)
                i.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
                self.recentes.addItem(i)
        tem = self.recentes.count() > 0
        self.recentes.setVisible(tem)
        self.t_rec.setVisible(tem)

    def _arq_capa(self, caminho) -> Path:
        c = str(caminho)
        return self.sessao.dados / "capas" / f"{zlib.crc32((c.lower() if WINDOWS else c).encode()):08x}.png"

    def _guardar_capa(self, a: Aba):
        """Primeira página, para a tela inicial. PDF com senha não ganha capa."""
        arq = self._arq_capa(a.caminho) if a.caminho else None
        if not arq or arq.exists() or a.acervo.senhas.get("base"):
            return
        p = next((x for x in a.estado.pags if x.src == "base" and x.idx == 0), None)
        if p:
            arq.parent.mkdir(exist_ok=True)
            a.acervo.desenhar(p, CAPA[0] * 2 / max(1, p.tam[0])).save(str(arq))
            usadas = {self._arq_capa(c).name for c in self.cfg["recentes"]} | {arq.name}
            for x in arq.parent.glob("*.png"):
                if x.name not in usadas:
                    x.unlink(missing_ok=True)

    def _capa(self, caminho) -> QPixmap:
        pm = QPixmap(CAPA[0] * 2, CAPA[1] * 2)
        pm.fill(Qt.transparent)
        r = QRectF(2, 2, pm.width() - 4, pm.height() - 4)
        folha, dobra = tema.pagina_dobrada(r, 52)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setClipPath(folha)
        p.fillRect(r, Qt.white)
        img = QImage(str(self._arq_capa(caminho)))
        if not img.isNull():
            k = max(r.width() / img.width(), r.height() / img.height())
            w, h = r.width() / k, r.height() / k
            p.drawImage(r, img, QRectF((img.width() - w) / 2, 0, w, h))
        else:
            for n in range(6):
                p.fillRect(QRectF(34, 96 + n * 30, 170 if n % 3 != 2 else 110, 9), QColor(tema.FOCINHO))
        p.setClipping(False)
        p.fillPath(dobra, QColor(tema.CARAMELO))
        p.setPen(QPen(QColor(tema.ORELHA), 2))
        p.drawPath(folha)
        p.end()
        pm.setDevicePixelRatio(2)
        return pm

    def _menu_casa(self, m):
        m.clear()
        m.addAction(tr("Abrir PDF…"), self.abrir)
        m.addAction(tr("Criar PDF em branco"), lambda: self.abrir_arquivo(None))
        m.addAction(tr("Digitalizar…"), self.digitalizar)
        m.addAction(tr("Imagens para PDF…"), lambda: self.imagens_para_pdf())
        m.addAction(tr("Juntar em um PDF…"), self.juntar_em_um)
        if not self.vista:
            m.addAction(tr("PDF para imagens…"), self.exportar)
            m.addAction(tr("Extrair imagens…"), self.extrair_imagens)
            self._item_formatos(m)
        m.addAction(tr("Comparar dois PDFs…"), self.comparar_dois)
        m.addAction(tr("Reparar um PDF…"), lambda: self.reparar())
        if self.vista:
            m.addSeparator()
            m.addAction(tr("Neste PDF")).setEnabled(False)
            m.addAction(tr("Apresentar") + f" ({teclas('Shift+F5')})", lambda: self.apresentar())
            m.addAction(tr("Salvar como…"), self.salvar_como)
            m.addAction(tr("Proteger com senha…"), self.proteger)
            m.addAction(tr("Dados do arquivo…"), self.dados_do_arquivo)
            m.addAction(tr("Compactar em uma cópia…"), self.compactar)
            m.addAction(tr("Achatar em uma cópia…"), self.achatar)
            m.addAction(tr("PDF para imagens…"), self.exportar)
            m.addAction(tr("Extrair imagens…"), self.extrair_imagens)
            self._item_formatos(m)
        abertos = {g.caminho for g in self.guias}  # esses já têm aba
        rec = [c for c in self.cfg["recentes"] if Path(c) not in abertos and Path(c).exists()][:5 if self.vista else 10]  # com um PDF aberto, o menu já é comprido
        if rec:
            m.addSeparator()
            m.addAction(tr("Abertos recentemente")).setEnabled(False)
            for c in rec:
                m.addAction(Path(c).name.replace("&", "&&"), lambda c=c: self.abrir_arquivo(c)).setToolTip(c)
            m.addSeparator()
            m.addAction(tr("Limpar recentes"), self._limpar_recentes)
        m.addSeparator()
        a = m.addAction(tr("Modo escuro"), self._tema)
        a.setCheckable(True)
        a.setChecked(self.cfg["escuro"])
        self._menu_idioma(m.addMenu(tr("Idioma") if idioma.ATUAL == "en" else tr("Idioma") + " (Language)"))
        m.addAction(tr("Atalhos do teclado (F1)"), self._mostrar_atalhos)
        if INSTALADO and WINDOWS:  # o Windows só aceita que a própria pessoa escolha, na tela dele
            m.addAction(tr("Usar como leitor padrão de PDF…"), lambda: QDesktopServices.openUrl(QUrl(LEITOR_PADRAO)))
        m.addSeparator()
        m.addAction(tr("Funções extras…"), self._extras)
        m.addAction(tr("Sobre o {0} {1}…", tema.NOME, VERSAO), self._sobre)

    def _extras(self):
        from .extras import DialogoExtras
        DialogoExtras(self).exec()

    def _item_formatos(self, m):
        if TEM_FORMATOS:
            m.addAction(tr("Salvar em PDF/A ou PDF/X…"), self.salvar_formato)

    def _menu_idioma(self, m):
        grupo = QActionGroup(m)
        for k, nome in ((idioma.AUTO, tr("Automático, o do Windows") if WINDOWS else tr("Automático, o do sistema")), *idioma.NOMES.items()):
            a = grupo.addAction(m.addAction(nome, lambda k=k: self._idioma(k)))
            a.setCheckable(True)
            a.setChecked(k == self.cfg["idioma"])

    def _idioma(self, k):
        """Muitos textos são montados na carga, então o idioma novo só aparece quando o app abre de novo."""
        self.cfg["idioma"] = k
        self.sessao.salvar_config()
        if idioma.efetivo(k) == idioma.ATUAL:
            return
        m = QMessageBox(QMessageBox.Information, tr("Idioma"), tr("O idioma muda quando o Caramelo abrir de novo."), parent=self)
        m.setInformativeText(tr("As abas e as edições continuam como estão."))
        agora = m.addButton(tr("Reabrir agora"), QMessageBox.AcceptRole)
        m.addButton(tr("Depois"), QMessageBox.RejectRole)
        m.setDefaultButton(agora)
        m.exec()
        if m.clickedButton() is agora:
            self.reabrir = self.close()

    @property
    def atualizador(self):
        if not self._atualizador:
            from .atualizar import Atualizador
            self._atualizador = Atualizador(self.sessao, self)
            self._atualizador.respondeu.connect(self._versao)
        return self._atualizador

    def _versao(self, r):
        nova = self.atualizador.nova
        self.b_versao.setVisible(bool(nova))
        if nova:
            self.b_versao.setToolTip(tr("O {0} {1} está disponível", tema.NOME, nova.numero))
            if not self.atualizador.pedida:
                self._oferecer()

    def _ocupada(self):
        """A pessoa está no meio de algo que uma janela aberta sozinha atrapalharia."""
        escrevendo = isinstance(self.focusWidget(), (QLineEdit, QPlainTextEdit)) and self.focusWidget().isVisible() or self.vista and self.vista.scene().focusItem()
        return bool(QApplication.activeModalWidget() or QApplication.activePopupWidget() or QApplication.mouseButtons() or self.lendo or self.apresentacao or self.isMinimized() or escrevendo)

    def _oferecer(self):
        """Mostra a versão nova sem a pessoa pedir: uma vez por abertura, e não para a versão que ela dispensou."""
        nova = self.atualizador.nova
        if self._ofereceu or not nova or not self.isVisible() or not self.cfg["avisar_versao"] or self.cfg["versao_dispensada"] == nova.numero:
            return
        if self._ocupada():
            if not self._espera.isActive():
                self._espera.start()
            return
        self._ofereceu = True
        self.atualizar(sozinha=True)

    def atualizar(self, sozinha=False):
        """Só depois de baixar e conferir o app fecha. Fechar guarda tudo, e o instalador o abre de novo."""
        from .atualizar import DialogoAtualizar
        nova = self.atualizador.nova
        if not nova:
            return
        self._ofereceu = True  # quem já a abriu pelo botão não precisa vê-la de novo
        d = DialogoAtualizar(nova, self, sozinha)
        if d.exec():
            self.instalar = nova
            self.close()
        elif d.dispensar.isChecked():
            self.cfg["versao_dispensada"] = nova.numero
            self.sessao.salvar_config()

    def _sobre(self):
        from .atualizar import ativa
        dialogos.DialogoSobre(self, self.atualizador if ativa() else None).exec()

    def _mostrar_atalhos(self):
        janela_atalhos(self).exec()

    def _limpar_recentes(self):
        """Esvazia a lista e apaga as capas guardadas. Os PDFs não são tocados."""
        for c in self.cfg["recentes"]:
            self._arq_capa(c).unlink(missing_ok=True)
        self.cfg["recentes"] = []
        self.sessao.salvar_config()
        self._encher_recentes()
        self.avisar(tr("Lista de recentes limpa. Os arquivos continuam no computador."))

    def _atalhos(self):
        for seq, fn in (("Ctrl+O", self.abrir), ("Ctrl+S", self.salvar), ("Ctrl+Shift+S", self.salvar_como), ("Ctrl+P", self.imprimir),
                        ("Ctrl+Z", self.desfazer), ("Ctrl+Y", self.refazer), ("Ctrl+Shift+Z", self.refazer), ("Ctrl+F", self.buscar),
                        ("F3", lambda: self._achar(1)), ("Shift+F3", lambda: self._achar(-1)), ("F7", lambda: self._andar_diferenca(1)), ("Shift+F7", lambda: self._andar_diferenca(-1)), ("Ctrl+W", lambda: self.fechar_guia(self.abas.currentIndex())),
                        ("Ctrl+Tab", lambda: self._proxima(1)), ("Ctrl+Shift+Tab", lambda: self._proxima(-1)),
                        ("Ctrl++", lambda: self._zoom(1.15)), ("Ctrl+=", lambda: self._zoom(1.15)), ("Ctrl+-", lambda: self._zoom(1 / 1.15)),
                        ("Ctrl+0", lambda: self.vista and self.vista.ajustar("largura")), ("Ctrl+9", lambda: self.vista and self.vista.ajustar("pagina")),
                        ("Ctrl+C", lambda: self._na_vista("copiar")), ("Ctrl+X", lambda: self._na_vista("recortar")),
                        ("Ctrl+V", lambda: self._na_vista("colar")), ("Ctrl+D", lambda: self._na_vista("duplicar")),
                        ("Alt+Left", self._voltar), ("Ctrl+G", lambda: self._na_vista("agrupar")), ("F4", self._painel), ("Ctrl+B", lambda: self.vista and not self.vista.editor and self._favoritar([self.vista.atual])), ("F11", self._tela_cheia), ("Shift+F5", self.apresentar), ("F1", self._mostrar_atalhos)):
            tema.atalho(self, seq, fn)

    # ================================================================ guias
    @property
    def guia(self) -> Guia | None:
        i = self.abas.currentIndex()
        return self.guias[i] if 0 <= i < len(self.guias) else None

    @property
    def vista(self) -> Vista | None:
        return self.guia.vista if self.guia else None

    @property
    def aba(self) -> Aba | None:
        return self.guia.aba if self.guia else None

    def _na_vista(self, nome):
        if self.vista and not self.vista.editor:
            getattr(self.vista, nome)()

    def preparar(self, arquivos=()) -> bool:
        """Mostra as abas da última vez, ainda sem ler os PDFs. False se não há nada a abrir."""
        infos, ativa = self.sessao.abas_salvas()
        self.abas.blockSignals(True)
        for info in infos:
            g = Guia(info)
            self.guias.append(g)
            self.abas.addTab(g.nome)
        if infos:
            self.abas.setCurrentIndex(max(0, min(ativa, len(infos) - 1)))
        self.abas.blockSignals(False)
        self._refazer_pares()
        for i in range(len(self.guias)):
            self._rotular(i)
        self._preparada = True
        nome = Path(arquivos[0]).name if arquivos else self.guia.nome if self.guia else ""
        self.abrindo.setText(tr("Abrindo “{0}”…", nome))
        self.pilha.setCurrentWidget(self.abrindo if nome else self.inicio)
        return bool(nome)

    def restaurar_sessao(self, arquivos=()):
        """Abre os arquivos pedidos ou, sem eles, a aba que estava à mostra. As demais esperam o clique."""
        if not self._preparada:
            self.preparar(arquivos)
        self._mostrou = False
        for a in arquivos:
            self.abrir_arquivo(a)
        if not self._mostrou:
            self._trocou()

    def _carregar(self, g: Guia) -> bool:
        """Abre de fato a aba. Na volta do app, cada PDF só é lido quando sua aba aparece."""
        if g.widget:
            return True
        if not g.aba:
            g.aba = next((x.aba for x in self.irmas(g) if x.aba), None)
        if not g.aba:
            senhas = {}
            while True:
                try:
                    g.aba = Aba.restaurar(g.pasta, senhas)
                    break
                except SenhaNecessaria as x:  # o principal e cada PDF juntado podem ter senhas diferentes
                    s = self._pedir_senha(x.nome or g.nome, x.src in senhas)
                    if s is None:
                        return False
                    senhas[x.src] = s
                except Exception as e:
                    QMessageBox.warning(self, tema.NOME, tr("Não foi possível reabrir “{0}”.\n{1}\n\n"
                                        "A cópia de trabalho continua em:\n{2}", g.nome, e, g.pasta))
                    return False
            if g.aba.recuperada:
                QMessageBox.warning(self, tema.NOME, tr("O registro das edições de “{0}” estava danificado.\n\n", g.nome) + (
                    tr("Recuperei a versão anterior. Confira se a última edição está lá.") if g.aba.recuperada == "anterior" else
                    tr("Recuperei o PDF, mas não as edições feitas nele. Salve com um novo nome.")))
        a = g.aba
        for x in self.irmas(g):
            x.aba = a
        a.pedir_copia = lambda: self._pedir_copia(a)
        g.vista = vi = Vista(a, self.cfg)
        vi.pagina_escura = self.cfg["pagina_escura"]
        vi.modo = self.cfg["modo_pagina"]
        g.painel = pa = Painel(vi)
        g.widget = s = QSplitter()
        s.setHandleWidth(1)
        s.addWidget(pa)
        s.addWidget(vi)
        g.campos = pc = PainelCampos(vi)
        s.addWidget(pc)
        s.setStretchFactor(1, 1)
        s.setSizes([220, 1000, 290])
        pa.setVisible(self._painel_visivel() and g is self.guia)
        pc.hide()
        self.pilha.addWidget(s)
        a.situacao.connect(lambda: self._situar())
        a.situacao.connect(lambda: self._rotular(self.guias.index(g)) if g in self.guias else None)
        vi.selecaoMudou.connect(self._atualizar_opcoes)
        vi.ferramentaMudou.connect(lambda f: g is self.guia and self._marcar_ferramenta(f))
        vi.paginaMudou.connect(lambda _: self._situar_pagina())
        vi.saltou.connect(self._situar_pagina)
        vi.escapou.connect(lambda: self._tela_cheia(False))
        vi.zoomMudou.connect(lambda _: self._situar_pagina())
        vi.aviso.connect(self.avisar)
        vi.recebeuImagem.connect(self._imagem_recebida)
        vi.pediuEditar.connect(self._editar_objeto)
        vi.pediuNota.connect(self._editar_nota)
        vi.setContextMenuPolicy(Qt.CustomContextMenu)
        vi.customContextMenuRequested.connect(self._menu_vista)
        pa.menuPaginas.connect(self._menu_miniaturas)
        pa.moverPaginas.connect(self._mover_paginas)
        vi.teclouCor.connect(self._cor_rapida)
        vi.montagemMudou.connect(lambda sim: self._montagem_mudou(g, sim))
        vi.pediuImprimir.connect(self.imprimir)
        vi.rolou.connect(lambda: self._rolar_junto(g))
        vi.deslocou.connect(lambda d: self._deslocou(g, d))
        g.leitor = next((x.leitor for x in self.irmas(g) if x.leitor), None)
        if not g.leitor:
            g.leitor = le = ocr.Leitor(a.acervo)
            le.leu.connect(lambda pag, n, t: self._ocr_leu(a, pag))
            le.acabou.connect(lambda n, erro: self._ocr_acabou(a, n, erro))
        pa.pediuOcr.connect(self._ocr_documento)
        pa.pediuAnon.connect(self._anon_achados)
        self._guardar_capa(a)
        self._vigiar(g)
        vi.montar()
        if g.par and g.par.comparacao:
            g.par.comparacao.religar()
        QTimer.singleShot(0, lambda: self._posicionar(g))
        return True

    def _posicionar(self, g):
        if g.vista and g.aba:
            g.vista.restaurar_posicao(g.visao or g.aba.visao)
            g.visao, g.posicionada = None, True
            g.painel._pagina(g.vista.atual)
            self._situar_pagina()

    def _trocou(self, _=None):
        self._mostrou = True
        self._trocar_uso()
        g = self.guia
        if g and self._carregar(g):
            self._mostrar()
            if not self._assenta.isActive():
                self._situar_painel()
            g.vista.setFocus()
            self._marcar_ferramenta(g.vista.ferramenta)
        else:
            self._encher_recentes()
            self.pilha.setCurrentWidget(self.inicio)
        self._situar()
        self._gravar_sessao()

    def _moveu(self, de, para):
        self.guias.insert(para, self.guias.pop(de))
        self._gravar_sessao()

    def _proxima(self, d):
        n = self.abas.count()
        if n:
            self.abas.setCurrentIndex((self.abas.currentIndex() + d) % n)

    def _rotular(self, i, par=True):
        g = self.guias[i]
        self.abas.setTabText(i, ("● " if g.sujo else "") + g.nome.replace("&", "&&"))
        dica = str(g.caminho) if g.caminho else tr("Ainda não salvo no computador")
        editada = tr("\nHá edições que não estão no arquivo original.") if g.sujo else ""
        dica += editada
        junto = tr("Clique com o botão direito para abrir lado a lado ou comparar.") if not g.par else tr("Este PDF nos dois lados") if g.par.mesmo else tr("Lado a lado com {0}", g.par.outra(g).nome)
        self.abas.setTabToolTip(i, dica + "\n" + junto + ("\n" + tr("Clique com o botão direito para separar.") if g.par else ""))
        self.abas.setAccessibleTabName(i, ". ".join(x for x in (g.nome, junto if g.par else "", editada.strip()) if x))
        if g.vista:
            g.vista.setAccessibleName(g.nome)
        if par and g.par:  # a dica da outra cita o nome desta
            self._rotular(self.guias.index(g.par.outra(g)), False)
        self.abas.setTabIcon(i, tema.icone("empilhar" if g.par.empilhado else "lado_a_lado", tema.C["foco"]) if g.par and g.par.guias[1] is g else QIcon())

    def _gravar_sessao(self):
        ids = list(dict.fromkeys(Path(g.pasta).name for g in self.guias))  # um PDF nos dois lados é uma aba só no registro
        self.sessao.salvar_abas(ids, ids.index(Path(self.guia.pasta).name) if self.guia else -1, self._pares_a_guardar())

    def closeEvent(self, e):
        """Fechar o app não pergunta nada: tudo volta na próxima abertura."""
        if self.apresentacao:
            self.apresentacao.sair(perguntar=False)
        self.ao_fechar()
        self._espera_pedidos.stop()
        self._gravar_sessao()
        self._guarda_divisoria.stop()  # gravaria de novo, já sem nenhuma aba
        self._assenta.stop()
        self.cfg["geometria"] = bytes((self._antes_de_ler if self.lendo else self.saveGeometry()).toBase64()).decode()
        self.sessao.salvar_config()
        self.hide()  # terminar a página que está no OCR pode levar alguns segundos
        while self.guias:
            self._desmontar(self.guias.pop(), False)
        e.accept()

    # ================================================================ estado da interface
    def avisar(self, t):
        for r in (self.recado, self.recado_leitura):
            r.setText(t)
        if t:
            self._apaga_recado.start()

    def _situar(self):
        a = self.aba
        tem = bool(a and self.vista)
        for b in (self.b_salvar, self.b_imprimir, self.b_imagem, self.b_pag, self.b_ass, self.b_form, self.b_busca, self.b_painel, *self.b_ferr.values()):
            b.setEnabled(tem)
        self.b_desf.setEnabled(tem and a.hist.pode_desfazer)
        self.b_ref.setEnabled(tem and a.hist.pode_refazer)
        if self.lendo and not tem:
            self._tela_cheia(False)
        self.topo.setVisible(not self.lendo)
        self.barra.setVisible(bool(self.guias) and not self.lendo)  # na tela inicial, as ferramentas só distraem
        self.rodape.setVisible(tem and not self.lendo)
        self.leitura.setVisible(self.lendo)
        self.opcoes.setVisible(tem)
        self._situar_ocr()
        self._situar_comparacao()
        self.b_form.setChecked(tem and self.vista.montando)
        self.b_painel.setChecked(self._painel_visivel())
        self.a_escuro.setChecked(self.cfg["escuro"])
        self.a_pag.setChecked(self.cfg["pagina_escura"])
        self.b_cont.setChecked(self.cfg["modo_pagina"] == "continuo")
        self.b_unica.setChecked(self.cfg["modo_pagina"] == "unica")
        self.setWindowTitle(f"{a.nome} - {tema.NOME}" if tem else tema.NOME)
        if tem:
            self._situar_pagina()
            self._atualizar_opcoes()

    def _situar_pagina(self):
        self._situar_ocr()
        v = self.vista
        if not v:
            return
        n = len(v.itens)
        for w, val in ((self.pg, v.atual + 1), (self.zoom, round(v.zoom * 100))):
            w.blockSignals(True)
            if w is self.pg:
                w.setRange(1, max(1, n))
            w.setValue(val)
            w.blockSignals(False)
        self.pg_total.setText(tr("de {0}", n))
        self.pg_leitura.setText(tr("{0} de {1}", v.atual + 1, n))
        volta = v.pagina_da_volta()
        self.b_voltar.setVisible(volta is not None)
        self._situar_separar()
        if volta is not None:
            self.b_voltar.setText(tr("Voltar à página {0}", volta + 1))

    def _voltar(self):
        if self.vista:
            self.vista.voltar()

    def _zoom(self, k):
        if self.vista:
            self.vista.definir_zoom(self.vista.zoom * k)

    def _modo(self, m):
        self.cfg["modo_pagina"] = m
        self.sessao.salvar_config()
        for g in self.guias:
            if g.vista:
                g.vista.definir_modo(m)
        self._situar()

    def _painel_visivel(self) -> bool:
        return self._painel_lendo if self.lendo else self.cfg["painel"]

    def _painel(self):
        if self.lendo:  # na tela cheia, abrir o painel não muda a preferência
            self._painel_lendo = not self._painel_lendo
        else:
            self.cfg["painel"] = not self.cfg["painel"]
            self.sessao.salvar_config()
        self._situar_painel()

    def _situar_painel(self):
        self._assenta.stop()
        self.faixa_ocr.setEnabled(True)
        foco = self.focusWidget()
        for g in self.guias:  # com dois lados na tela, só o que está em uso mostra os painéis
            if g.painel:
                usa = g is self.guia
                for w, sim in ((g.painel, usa and self._painel_visivel()), (g.campos, usa and g.vista.montando)):
                    if not sim and foco and w.isAncestorOf(foco) and self.vista:
                        self.vista.setFocus()  # ao esconder, o Qt passaria o foco ao próximo, que pode ser o outro lado
                    w.setAttribute(Qt.WA_TransparentForMouseEvents, False)
                    w.setVisible(sim)
        if self._dividida():
            self._dividir_tela(self.guia.par)
        self.b_painel.setChecked(self._painel_visivel())

    def _tela_cheia(self, sim=None):
        """Só a página e as opções da ferramenta, que na seleção são as cores de grifo."""
        sim = not self.lendo if sim is None else sim
        if sim == self.lendo or sim and not self.vista:
            return
        if sim:
            self._antes_de_ler, self._painel_lendo = self.saveGeometry(), False
        self.lendo = sim
        # o estado maximizado continua marcado, e a janela volta a ele na saída
        self.setWindowState(self.windowState() | Qt.WindowFullScreen if sim else self.windowState() & ~Qt.WindowFullScreen)
        self._situar_painel()
        self._situar()
        if self.vista:
            self.vista.setFocus()

    def apresentar(self, preparar=False):
        """Uma página inteira por vez, a partir da atual. Com duas telas, a outra é de quem apresenta."""
        if not self.vista or self.apresentacao:
            return
        from .apresentar import Apresentacao
        self._preparar()
        self.apresentacao = Apresentacao(self, self.guia, preparar)
        self.setEnabled(False)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.WindowStateChange and self.lendo and not self.isFullScreen() and not self.isMinimized():
            self._tela_cheia(False)  # o Windows tirou a janela da tela cheia

    def buscar(self):
        if self.vista:
            self._situar_painel()
            if not self._painel_visivel():
                self._painel()
            t = self.vista.texto_selecionado()
            if t and "\n" not in t and len(t) < 80:
                self.guia.painel.campo.setText(t)
            self.guia.painel.mostrar(BUSCA)

    def _achar(self, d):
        if self.guia and self.guia.painel:
            self.guia.painel.andar(d)

    def desfazer(self):
        if self.aba and not self.vista.editor:
            self.aba.desfazer()
            if "Ctrl+Z" in self.recado.text():
                self.avisar("")  # já desfez

    def refazer(self):
        if self.aba and not self.vista.editor:
            self.aba.refazer()

    def _tema(self):
        self.cfg["escuro"] = not self.cfg["escuro"]
        self.sessao.salvar_config()
        self.aplicar_tema()

    def aplicar_tema(self):
        tema.aplicar(self.cfg["escuro"])
        for b, n in self._icones:
            b.setIcon(tema.icone(n))
        self.b_tema.setIcon(tema.icone("claro" if self.cfg["escuro"] else "escuro"))
        self.b_tema.setToolTip(tr("Modo claro") if self.cfg["escuro"] else tr("Modo escuro"))
        for g in self.guias:
            if g.vista:
                g.vista.setBackgroundBrush(QColor(tema.C["fundo"]))
                g.painel.tema_mudou()
                g.campos.tema_mudou()
        for i in range(len(self.guias)):
            self._rotular(i)
        self._contexto = None
        self.barra.medir()
        self._situar()

    def _pagina_escura(self):
        self.cfg["pagina_escura"] = not self.cfg["pagina_escura"]
        self.sessao.salvar_config()
        for g in self.guias:
            if g.vista:
                g.vista.definir_pagina_escura(self.cfg["pagina_escura"])
                g.painel.lista.viewport().update()
        self._situar()

    # ================================================================ ferramentas
    def _ferramenta(self, f, forma=None):
        if self.vista:
            self.vista.definir_ferramenta(f, forma)
            self.vista.setFocus()

    def _anonimizar(self, f):
        """Com texto selecionado, já marca; senão, liga a ferramenta."""
        v = self.vista
        if not v:
            return
        if f == "anon" and v._tsel and v.ferramenta == "selecionar":
            v.marcar_texto("anon")
        self._ferramenta(f)

    def _buscar_para_anon(self, termo=""):
        if not self.vista:
            return
        pa = self.guia.painel
        pa.anonimizando = True
        self.buscar()
        if termo:
            pa.campo.setText(termo)
            pa.procurar()
        else:
            pa.oferecer_anon()

    def _anon_achados(self):
        n = self.vista.anonimizar_achados(self.guia.painel.campo.text().strip())
        self.avisar(trn(n, "{0} trecho marcado. O conteúdo é apagado de vez quando você salvar. Ctrl+Z desfaz.",
                        "{0} trechos marcados. O conteúdo é apagado de vez quando você salvar. Ctrl+Z desfaz.") if n
                    else tr("Esses trechos já estão marcados."))

    def _marcar_ferramenta(self, f):
        self.vista.setBackgroundBrush(QColor(tema.C["fundo"]))
        if f in self.b_ferr:
            self.b_ferr[f].setChecked(True)
        self._atualizar_opcoes()

    # ---------------------------------------------------------------- formulário
    def _montagem(self):
        v = self.vista
        if v:
            v.definir_montagem(not v.montando)
            v.setFocus()

    def _montagem_mudou(self, g, sim):
        self._situar_painel()
        if sim:
            g.campos.atualizar()
        self._situar()

    # ================================================================ menus de contexto
    def _menu_vista(self, pos):
        v = self.vista
        if v.editor:
            return
        it, p = v.pagina_em(pos)
        if it:
            o = v.objeto_em(it, p)
            if o and o["id"] not in v.sel:
                v.selecionar(it.pag.uid, [o["id"]])
        m = QMenu(self)
        lk = v.link_em(it, p) if it else None
        if lk and lk["pagina"] is not None or lk and lk["url"]:
            m.addAction(tr("Abrir o link") if lk["url"] else tr("Ir para o destino do link"), lambda: v.abrir_link(it, lk))
            if lk["url"]:
                m.addAction(tr("Copiar o endereço do link"), lambda: QGuiApplication.clipboard().setText(lk["url"]))
            m.addSeparator()
        if v._tsel:
            m.addAction(tr("Copiar"), v.copiar)
            for t in ("grifo", "sublinhado", "riscado"):
                m.addAction({"grifo": tr("Marcar|texto"), "sublinhado": tr("Sublinhar"), "riscado": tr("Riscar")}[t], lambda t=t: v.marcar_texto(t))
            m.addAction(tr("Anonimizar (apagar ao salvar)"), lambda: v.marcar_texto("anon"))
        elif v.sel:
            objs = v.selecionados()
            if len(objs) == 1:
                o = objs[0]
                if o["t"] in ("imagem", "assinatura"):
                    m.addAction(tr("Editar…"), lambda: self._editar_objeto(v.sel_uid, o))
                elif o["t"] == "texto":
                    m.addAction(tr("Editar texto"), lambda: v.editar_texto(v.item_de(v.sel_uid), o))
                elif o["t"] == "nota" or "quads" in o:
                    m.addAction(tr("Comentário…"), lambda: self._editar_nota(v.sel_uid, o))
                m.addSeparator()
            if v.montando and len(objs) == 1:
                m.addAction(tr("Repetir com o mesmo conteúdo"), v.repetir_campo).setEnabled(objs[0]["tipo"] not in ("botao", "assina", "opcao"))
                m.addSeparator()
            m.addAction(tr("Copiar"), v.copiar)
            m.addAction(tr("Recortar"), v.recortar)
            m.addAction(tr("Duplicar"), v.duplicar)
            m.addSeparator()
            m.addAction(tr("Trazer para a frente"), lambda: v.ordenar("frente"))
            m.addAction(tr("Enviar para o fundo"), lambda: v.ordenar("fundo"))
            m.addSeparator()
            m.addAction(tr("Excluir"), v.apagar_selecao)
        else:
            if v.sel_ext:
                m.addAction(tr("Excluir marcação"), v.apagar_selecao)
            md = QGuiApplication.clipboard().mimeData()
            m.addAction(tr("Colar"), v.colar).setEnabled(md.hasImage() or md.hasText() or md.hasUrls() or bool(md.formats()))
            m.addSeparator()
            self._acoes_paginas(m, [v.atual if not it else it.i])
        m.exec(v.viewport().mapToGlobal(pos))

    # ================================================================ arrastar arquivos
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        lado = self._lado_em(e.position().toPoint())
        if lado:
            self._usar(lado)  # a imagem vai para o PDF em que foi solta
        fila, outros = [], []
        for u in e.mimeData().urls():
            c = u.toLocalFile()
            if c.lower().endswith(".pdf"):
                fila.append((self.abrir_arquivo, c))
            elif c and self.vista:
                fila.append((self._imagem_de_arquivo, c))
            elif c:
                outros.append(c)
        if outros:  # sem PDF aberto, imagens viram um PDF novo
            from .imagens_pdf import e_imagem
            imagens = [c for c in outros if e_imagem(c)]
            if imagens:
                fila.append((self.imagens_para_pdf, imagens))

        def abrir():  # um por vez: a pergunta da senha de um não aparece por cima da janela do outro
            for fn, c in fila:
                fn(c)
        QTimer.singleShot(0, abrir)
