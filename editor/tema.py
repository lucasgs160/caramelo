"""Cores, ícones e estilo da interface, claro e escuro."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFontDatabase, QIcon, QKeySequence, QPainter, QPainterPath, QPalette, QPixmap,
                           QShortcut)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from .idioma import tr

NOME = "Caramelo"
MARCA = Path(__file__).with_name("marca")
# A pelagem do cachorro: caramelo no corpo, orelha mais escura, focinho creme, nariz quase preto.
CARAMELO, ORELHA, FOCINHO, NARIZ = "#DB9A50", "#A9652A", "#FBEBD0", "#2B1A0F"
# contorno = caixas de digitar, com 3:1 sobre o fundo; apagado = o que não se pode usar agora
# realce = preenchimentos; foco = linhas finas e bordas, com contraste suficiente sobre o fundo
# O caramelo fica em áreas pequenas; o que é grande (mesa, faixa, painel) é claro, para a página dominar.
CLARO = {"fundo": "#F1EBE3", "barra": "#FFFEFC", "painel": "#FAF6F0", "campo": "#FFFFFF", "borda": "#E8DDCE",
         "texto": NARIZ, "fraco": "#76563A", "realce": CARAMELO, "sobre": NARIZ, "passa": "#F8F0E4",
         "marcado": "#F7E8D3", "alerta": "#B3261E", "novo": "#1B6E3C", "foco": ORELHA, "faixa": "#F5DDBB", "na_faixa": NARIZ,
         "ativo": "#F0C48C", "estudo": "#FAF3E8", "rolagem": "#BFA88F", "pegador": "#FFFFFF", "contorno": "#9C866C", "apagado": "#BFAF9B"}
# No escuro, tudo é cinza bem escuro com um leve azul; caramelo só no símbolo, no botão principal e em linhas finas.
ESCURO = {"fundo": "#0F1115", "barra": "#1B1E24", "painel": "#15181D", "campo": "#262A32", "borda": "#343A45",
          "texto": "#E8EAED", "fraco": "#A3AAB6", "realce": CARAMELO, "sobre": NARIZ, "passa": "#282D36",
          "marcado": "#2E3440", "alerta": "#FF9C8C", "novo": "#7FD3A0", "foco": "#E8AE68", "faixa": "#121419", "na_faixa": "#C9CED6",
          "ativo": "#3D4A60", "estudo": "#22262E", "rolagem": "#59616F", "pegador": "#E8EAED", "contorno": "#757D8B", "apagado": "#565E6B"}
C = dict(CLARO)
# Sobre a página, que tem as cores dela, estas não mudam com o tema.
PAGINA_ESCURA, SEM_IMAGEM, NEUTRO = "#1c1c1c", "#f3d9d9", "#7d8590"
TEXTO_MARCADO, ACHADO, CAMPO_PDF = (60, 130, 230, 75), (60, 130, 230, 60), (70, 130, 220, 38)
SAIU, ENTROU, MUDOU = (205, 45, 35), (20, 140, 75), (165, 45, 165)  # comparação de dois PDFs

_I = {
    "abrir": "M3 19V6a1 1 0 0 1 1-1h5l2 2.5h8a1 1 0 0 1 1 1V11M3 19l2.6-7.2a1 1 0 0 1 .9-.8H21a.8.8 0 0 1 .8 1L19.6 19z",
    "salvar": "M5 4h11l4 4v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM8 4v5h7V4M7.5 20v-7h9v7",
    "imprimir": "M7 9V4h10v5M7 17H5a1.5 1.5 0 0 1-1.5-1.5v-5A1.5 1.5 0 0 1 5 9h14a1.5 1.5 0 0 1 1.5 1.5v5A1.5 1.5 0 0 1 19 17h-2M7 14h10v6H7z",
    "desfazer": "M8.5 5 4 9.5 8.5 14M4 9.5h10a5.5 5.5 0 0 1 0 11h-3",
    "refazer": "M15.5 5 20 9.5 15.5 14M20 9.5H10a5.5 5.5 0 0 0 0 11h3",
    "selecionar": "M5.5 3.5 18.5 10l-5.7 1.9L10.6 18z M13 12.5l5 6",
    "mao": "M8 12V5.6a1.4 1.4 0 0 1 2.8 0V11M10.8 10.500V4.400a1.400 1.400 0 0 1 2.800 0V11M13.600 11V5.900a1.400 1.400 0 0 1 2.800 0V12M16.400 9.500a1.400 1.400 0 0 1 2.800 0V15a6 6 0 0 1-6 6h-1.200a6 6 0 0 1-4.700-2.300L4.300 14.500a1.400 1.400 0 0 1 2.200-1.700L8 14.500",
    "grifo": "M8.500 13.500 15.500 4.500l4 3.200-7 9zM8.500 13.500l-1.500 4 1.500 1.200 4-2M3 21h18",
    "marca": "M3 15c3-7 5 3 8-2s4-7 6-4 1 5 4 3M4 20.500h16",
    "sublinhado": "M7 4v7a5 5 0 0 0 10 0V4M5 20.500h14",
    "riscado": "M17 7.500C16 5 14 4.200 12 4.200c-3 0-5 1.500-5 3.700 0 5.300 10.300 2.700 10.300 8 0 2.500-2.300 4-5.300 4-2.600 0-4.600-1.100-5.500-3.400M3.500 12h17",
    "tinta": "M4 20l1-4.200L16.300 4.500a1.700 1.700 0 0 1 2.400 0l.8.8a1.700 1.700 0 0 1 0 2.400L8.200 19zM14.500 6.300l3.200 3.200",
    "borracha": "M9 20 3.800 14.800a1.500 1.500 0 0 1 0-2.100l8.400-8.400a1.500 1.500 0 0 1 2.100 0l5.400 5.400a1.500 1.500 0 0 1 0 2.100L11.500 20zM8 8.500l7.500 7.500M9 20h11",
    "nota": "M5 4h14a1.500 1.500 0 0 1 1.500 1.500v9A1.500 1.500 0 0 1 19 16h-7l-4.500 4.500V16H5a1.500 1.500 0 0 1-1.500-1.500v-9A1.500 1.500 0 0 1 5 4zM7.500 8.500h9M7.500 11.800h6",
    "texto": "M5 7V4.500h14V7M12 4.500v15M9 19.500h6",
    "imagem": "M4.500 4.500h15a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1v-13a1 1 0 0 1 1-1zM3.500 16l5-5 4.500 4.500 2.500-2.500 5 5M15.500 9.500h.01",
    "forma": "M4 4h9v9H4zM15.500 9.500a5.500 5.500 0 1 1-5.500 6",
    "anonimizar": "M4 4.500h16M4 19.500h10M3.500 8.500h17v7h-17zM7 15.500l4-7M12.500 15.500l4-7",
    "cadeado": "M6 11h12a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1zM8 11V8a4 4 0 0 1 8 0v3M12 14.500v2",
    "assinatura": "M3 20.500h18M4 16c3-1 6.500-11 9-11s-3 11-.5 11 3-4 4.500-4 .5 3.500 3.500 3",
    "buscar": "M10.500 4a6.500 6.500 0 1 1 0 13 6.500 6.500 0 0 1 0-13zM15.300 15.300 20.500 20.500",
    "exportar": "M12 15V4M8 7.500 12 3.500l4 4M5 13v6a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-6",
    "escuro": "M19.500 14.500A8 8 0 0 1 9.500 4.500a8 8 0 1 0 10 10z",
    "claro": "M12 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8zM12 2.500v2M12 19.500v2M2.500 12h2M19.500 12h2M5.300 5.300l1.400 1.400M17.300 17.300l1.400 1.400M18.700 5.300l-1.400 1.400M6.700 17.300l-1.400 1.400",
    "paginas": "M8 3.500h8l4 4v9a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1v-12a1 1 0 0 1 1-1zM16 3.500v4h4M4 8v11.500a1 1 0 0 0 1 1h10",
    "sumario": "M4 5.500h16M8 10h12M8 14.500h12M4 19h16", "favorito": "M7 3.500h10v17l-5-4-5 4z",
    "painel": "M4.500 4.500h15a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1v-13a1 1 0 0 1 1-1zM9.500 4.500v15",
    "camera": "M4 7.500h3l1.500-2.500h7l1.500 2.500h3a1 1 0 0 1 1 1v9.500a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8.500a1 1 0 0 1 1-1zM12 9.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7z",
    "recarregar": "M20 4.500v5h-5M4 19.500v-5h5M19.300 9.500A7.500 7.500 0 0 0 5.600 8.200M4.700 14.500A7.500 7.500 0 0 0 18.400 15.800",
    "digitalizar": "M4 9V5.500A1.500 1.500 0 0 1 5.500 4H9M15 4h3.500A1.500 1.500 0 0 1 20 5.500V9M20 15v3.500a1.500 1.500 0 0 1-1.500 1.500H15M9 20H5.500A1.500 1.500 0 0 1 4 18.500V15M3 12h18",
    "mais": "M12 5v14M5 12h14", "menos": "M5 12h14", "fechar": "M6 6l12 12M18 6 6 18",
    "lado_a_lado": "M4.500 4.500h15a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1v-13a1 1 0 0 1 1-1zM12 4.500v15",
    "empilhar": "M4.500 4.500h15a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1v-13a1 1 0 0 1 1-1zM3.500 12h17",
    "separar": "M4.500 4.500h6v15h-6zM13.500 4.500h6v15h-6z", "trocar_lados": "M4 9h15M15 5l4 4-4 4M20 16H5M9 12l-4 4 4 4",
    "largura": "M4 4v16M20 4v16M7.500 12h9M10 9l-3 3 3 3M14 9l3 3-3 3", "pagina": "M6 3.500h12v17H6zM9 8h6M9 12h6M9 16h4",
    "continuo": "M6 2.500v6h12v-6M6 21.500v-8h12v8", "unica": "M7 4h10v16H7zM3.500 9v6M20.500 9v6",
    "girar_e": "M4 4.500v5h5M4.500 9.500A8 8 0 1 1 4 13", "girar_d": "M20 4.500v5h-5M19.500 9.500A8 8 0 1 0 20 13",
    "espelhar_h": "M12 3v18M9 7v10H3.500zM15 7v10h5.500z", "espelhar_v": "M3 12h18M7 9h10V3.500zM7 15h10v5.500z",
    "lixeira": "M4.500 6.500h15M9 6.500v-2h6v2M6.500 6.500l.8 13h9.400l.8-13M10 10.500v5.500M14 10.500v5.500",
    "retangulo": "M4 6h16v12H4z", "arredondado": "M7.500 6h9a3.500 3.500 0 0 1 3.500 3.500v5a3.500 3.500 0 0 1-3.500 3.500h-9A3.500 3.500 0 0 1 4 14.500v-5A3.500 3.500 0 0 1 7.500 6z",
    "elipse": "M12 5.500c4.700 0 8.500 2.900 8.500 6.500s-3.800 6.500-8.500 6.500S3.500 15.600 3.500 12 7.300 5.500 12 5.500z",
    "triangulo": "M12 4.500 20.500 19h-17z", "losango": "M12 3.500 20.500 12 12 20.500 3.500 12z",
    "estrela": "M12 3.500l2.600 5.600 6 .7-4.500 4.100 1.200 6L12 16.900 6.700 19.900l1.200-6-4.500-4.100 6-.7z",
    "linha": "M4.500 19.500l15-15", "seta": "M4.500 19.500l15-15M11 4.500h8.500V13", "visto": "M4.500 12.500l5 5.500L20 6", "xis": "M5.500 5.500l13 13M18.500 5.500l-13 13",
    "desenho": "M12 4c5 0 8.500 2.500 8.500 6.500S16 15 15 17s-2 3.500-5 3S3.500 16 3.500 11.500 7 4 12 4z",
    "elemento": "M10 3.500v3M10 13.500v3M3.500 10h3M13.500 10h3M12.500 12.500l8 3-3.500 1.500-1.500 3.500z",
    "sem_fundo": "M4 4h.01M8 4h.01M12 4h.01M16 4h.01M20 4h.01M4 8h.01M20 8h.01M4 12h.01M20 12h.01M12 7.500a3 3 0 1 1 0 6 3 3 0 0 1 0-6zM5.500 20.500c.5-3.500 3-5 6.500-5s6 1.500 6.500 5z",
    "laco": "M5 6.500 13 4l6.500 6-3 8.500L6 17zM5 6.500h.01M13 4h.01M19.500 10h.01M16.500 18.500h.01M6 17h.01",
    "negrito": "M7 4.500h6a3.700 3.700 0 0 1 0 7.500H7zM7 12h7a3.800 3.800 0 0 1 0 7.500H7z", "italico": "M10.500 4.500h7M6.500 19.500h7M14.500 4.500l-5 15",
    "al_esq": "M4 6h16M4 10.500h10M4 15h16M4 19.500h10", "al_centro": "M4 6h16M7 10.500h10M4 15h16M7 19.500h10",
    "al_dir": "M4 6h16M10 10.500h10M4 15h16M10 19.500h10", "al_just": "M4 6h16M4 10.500h16M4 15h16M4 19.500h16",
    "ob_esq": "M4 3v18M7.500 6.500H20v4H7.500zM7.500 13.500H15v4H7.500z", "ob_centro_h": "M12 3v18M5 6.500h14v4H5zM8 13.500h8v4H8z",
    "ob_dir": "M20 3v18M4 6.500h12.500v4H4zM9 13.500h7.500v4H9z", "ob_topo": "M3 4h18M6.500 7.500h4V20h-4zM13.500 7.500h4V15h-4z",
    "ob_centro_v": "M3 12h18M6.500 5h4v14h-4zM13.500 8h4v8h-4z", "ob_base": "M3 20h18M6.500 4h4v12.500h-4zM13.500 9h4v7.500h-4z",
    "camadas": "M12 3.500 21 8.500l-9 5-9-5zM3.500 13l8.500 4.700 8.500-4.700M3.500 17l8.500 4.700 8.500-4.700",
    "ajustes": "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.700a2.300 2.300 0 1 1 0 4.600 2.300 2.300 0 0 1 0-4.600zM9 14.700a2.300 2.300 0 1 1 0 4.600 2.300 2.300 0 0 1 0-4.600z",
    "ocr": "M3.500 8V4.500a1 1 0 0 1 1-1H8M16 3.500h3.500a1 1 0 0 1 1 1V8M20.500 16v3.500a1 1 0 0 1-1 1H16M8 20.500H4.500a1 1 0 0 1-1-1V16M7.500 9V7.500h9V9M12 7.500v9M10 16.500h4",
    "formulario": "M4.500 3.500h15a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1zM7 7.500h10v3.500H7zM7 14.500h3v3H7zM13 16h4",
    "seta_baixo": "M6.500 9.500 12 15l5.500-5.500", "ordem": "M4 5.500 5.500 4.500v5M4 15h3l-3 4.500h3M11 7h9M11 17h9",
    "campo_texto": "M3.500 7h17v10h-17zM7 10v4", "campo_longo": "M3.500 4.500h17v15h-17zM7 8.500h10M7 12h10M7 15.500h6",
    "campo_data": "M4 6h16v14H4zM4 10.500h16M8 3.500V7M16 3.500V7", "campo_caixa": "M4.500 4.500h15v15h-15zM8 12l3 3.500L16.500 9",
    "campo_opcao": "M12 4a8 8 0 1 1 0 16 8 8 0 0 1 0-16zM12 9.500a2.500 2.500 0 1 1 0 5 2.500 2.500 0 0 1 0-5z",
    "campo_lista": "M3.500 7h17v10h-17zM13.500 10.700l2 2.300 2-2.300", "campo_multi": "M3.500 4.500h17v15h-17zM6.500 8.500l1 1 2-2M12 8.500h5.500M6.500 14.500l1 1 2-2M12 14.500h5.500",
    "campo_botao": "M6 7.500h12a2.500 2.500 0 0 1 2.500 2.500v4a2.500 2.500 0 0 1-2.500 2.500H6A2.500 2.500 0 0 1 3.500 14v-4A2.500 2.500 0 0 1 6 7.500zM8.500 12h7",
    "campo_assina": "M3 19.500h18M4 15.500c3-1 6.500-10 9-10s-3 10-.5 10 3-3.500 4.500-3.500.5 3 3.500 2.500",
    "reticencias": "M5 12h.01M12 12h.01M19 12h.01", "tela_cheia": "M4 9V4.500h5M20 9V4.500h-5M4 15v4.500h5M20 15v4.500h-5",
    "anterior": "M6 14.500l6-6 6 6", "proximo": "M6 9.500l6 6 6-6", "apresentar": "M3 4.500h18M4.500 4.500v11h15v-11M12 15.500v2.500M8 21l4-3 4 3M10.300 7.500l4 2.500-4 2.500z",
    "ponteiro": "M12 9.500a2.500 2.500 0 1 1 0 5 2.500 2.500 0 0 1 0-5zM12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.100 2.100M16.300 16.300l2.100 2.100M18.400 5.600l-2.100 2.100M7.700 16.300l-2.100 2.100",
    "pausa": "M8.500 5.500v13M15.500 5.500v13", "seguir": "M8 5l11 7-11 7z", "zerar": "M4.500 5v5h5M4.500 10a8 8 0 1 1-.4 4.500",
    "antes": "M14.500 6l-6 6 6 6", "depois": "M9.500 6l6 6-6 6", "copiar": "M9 8.500h10.500V20H9zM15 8.500V4.500H4.500V16H9",
}


@lru_cache(maxsize=400)
def _pixmap(nome: str, cor: str, dpr: float) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{_I[nome]}" fill="none" '
           f'stroke="{cor}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    lado = round(22 * dpr)
    pm = QPixmap(lado, lado)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, lado, lado))
    p.end()
    return pm


def icone(nome: str, cor: str | None = None, apagado: str | None = None) -> QIcon:
    ic = QIcon()
    for dpr in (1.0, 1.25, 1.5, 2.0):
        ic.addPixmap(_pixmap(nome, cor or C["texto"], dpr), QIcon.Normal)
        ic.addPixmap(_pixmap(nome, apagado or C["apagado"], dpr),
                     QIcon.Disabled)
    return ic


def cachorro(lado: int, dpr: float = 1.0) -> QPixmap:
    """O símbolo do app, no tamanho pedido."""
    pm = QPixmap(round(lado * dpr), round(lado * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(str(MARCA / "caramelo.svg")).render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def pagina_dobrada(r: QRectF, orelha: float) -> tuple[QPainterPath, QPainterPath]:
    """Contorno de uma página com o canto dobrado e a própria dobra, como a orelha do símbolo."""
    folha = QPainterPath(r.topLeft())
    folha.lineTo(r.right() - orelha, r.top())
    folha.lineTo(r.right(), r.top() + orelha)
    folha.lineTo(r.bottomRight())
    folha.lineTo(r.bottomLeft())
    folha.closeSubpath()
    a = r.topRight()
    dobra = QPainterPath(QPointF(a.x() - orelha, a.y()))
    dobra.lineTo(a.x(), a.y() + orelha)
    dobra.lineTo(a.x() - orelha * .68, a.y() + orelha)
    dobra.quadTo(a.x() - orelha, a.y() + orelha, a.x() - orelha, a.y() + orelha * .68)
    dobra.closeSubpath()
    return folha, dobra


@lru_cache(maxsize=1)
def _letras():
    for f in MARCA.glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))


def nome_cor(c: str) -> str:
    """Nome comum da cor, para as dicas e os leitores de tela."""
    q = QColor(c)
    h, s, l = max(0, q.hslHue()), q.hslSaturationF(), q.lightnessF()
    if l > .95 or l < .12:
        return tr("branco") if l > .5 else tr("preto")
    if s < .15:
        return tr("cinza")
    if (h < 20 or h >= 345) and l > .72:
        return tr("rosa")
    if 12 <= h < 45 and l < .4:
        return tr("marrom")
    for ate, nome in ((15, tr("vermelho")), (42, tr("laranja")), (68, tr("amarelo")), (170, tr("verde")),
                      (255, tr("azul claro") if l > .7 else tr("azul")), (295, tr("roxo")), (345, tr("rosa"))):
        if h < ate:
            return nome
    return tr("vermelho")


def xadrez() -> QBrush:
    pm = QPixmap(16, 16)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    p.fillRect(0, 0, 8, 8, QColor("#d9d9d9"))
    p.fillRect(8, 8, 8, 8, QColor("#d9d9d9"))
    p.end()
    return QBrush(pm)


def atalho(w, seq, fn) -> QShortcut:
    s = QShortcut(QKeySequence(seq), w)
    s.activated.connect(fn)
    return s


def aplicar(escuro: bool):
    _letras()
    C.clear()
    C.update(ESCURO if escuro else CLARO)
    app = QApplication.instance()
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if escuro else Qt.ColorScheme.Light)  # barra de título do Windows
    pal = QPalette()
    for papel, cor in ((QPalette.Window, "barra"), (QPalette.WindowText, "texto"), (QPalette.Base, "campo"),
                       (QPalette.AlternateBase, "painel"), (QPalette.Text, "texto"), (QPalette.Button, "barra"),
                       (QPalette.ButtonText, "texto"), (QPalette.ToolTipBase, "campo"), (QPalette.ToolTipText, "texto"),
                       (QPalette.Highlight, "realce"), (QPalette.HighlightedText, "sobre"),
                       (QPalette.PlaceholderText, "fraco"), (QPalette.Link, "realce")):
        pal.setColor(papel, QColor(C[cor]))
    for papel in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, papel, QColor(C["fraco"]))
    app.setPalette(pal)
    app.setStyleSheet(_qss())


def _qss() -> str:
    return """
* {{ font-family: "Bricolage Grotesque", "Segoe UI"; font-size: 13px; }}
QMainWindow, QDialog {{ background: {barra}; }}
QToolTip {{ background: {campo}; color: {texto}; border: 1px solid {borda}; padding: 4px 6px; }}
#barra, #opcoes, #rodape {{ background: {barra}; }}
#barra {{ border-bottom: 1px solid {borda}; }}
#opcoes {{ border-bottom: 1px solid {borda}; }}
#rodape {{ border-top: 1px solid {borda}; }}
#lateral {{ background: {painel}; border-right: 1px solid {borda}; }}
#propriedades {{ background: {painel}; border-left: 1px solid {borda}; }}
#propriedadesArea, #propriedadesCorpo {{ background: transparent; }}
#propriedadesCorpo QListWidget {{ background: {campo}; border: 1px solid {borda}; border-radius: 6px; }}
QListWidget::indicator {{ width: 14px; height: 14px; border: 1px solid {fraco}; border-radius: 4px; background: {campo}; }}
QListWidget::indicator:checked {{ background: {realce}; border-color: {realce}; image: url("{ic}/visto_{modo}.svg"); }}
#faixaOcr {{ background: {marcado}; border-bottom: 1px solid {borda}; }}
#faixaOcr QPushButton {{ padding: 4px 12px; }}
#sep {{ background: {borda}; }}
#titulo {{ font-weight: 700; }}
#apresentador {{ background: {fundo}; }}
#apresentador QPlainTextEdit {{ font-size: 16px; }}
#apresentador QListWidget {{ font-size: 14px; background: {painel}; border: 1px solid {borda}; border-radius: 6px; }}
#cronometro {{ font-size: 28px; font-weight: 700; }}
#tira {{ background: transparent; border: none; }}
#dica, #fraco {{ color: {fraco}; }}
#rotulo {{ color: {fraco}; font-weight: 700; }}
#aviso {{ color: {alerta}; min-height: 18px; }}
#inicio, #abrindo {{ background: {painel}; }}
#marcaInicio {{ font-family: "Boldonse"; font-size: 40px; }}
#estudo {{ background: {estudo}; border-radius: 9px; }}
#abas QToolButton {{ color: {na_faixa}; }}
#abas QToolButton:hover {{ background: {marcado}; color: {texto}; }}
#abas QToolButton#casa {{ background: {estudo}; border-radius: 9px; padding: 2px; }}
#abas QToolButton#casa:hover {{ background: {campo}; }}
#abas {{ background: {faixa}; }}
QTabBar {{ background: {faixa}; qproperty-drawBase: 0; }}
QTabBar::tab {{ background: transparent; color: {na_faixa}; padding: 8px 10px 8px 14px; border: none; margin-top: 5px;
  border-top-left-radius: 9px; border-top-right-radius: 9px; min-width: 90px; max-width: 240px; }}
QTabBar::tab:selected {{ background: {barra}; color: {texto}; font-weight: 700; }}
QTabBar::tab:hover:!selected {{ background: {marcado}; color: {texto}; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 5px; color: {texto}; }}
QToolButton:hover {{ background: {passa}; }}
QToolButton:pressed {{ background: {borda}; }}
QToolButton:checked {{ background: {ativo}; border-color: {ativo}; border-bottom: 2px solid {foco}; }}
QToolButton[quieto="true"]:checked {{ background: {marcado}; border-color: {marcado}; }}
QToolButton:focus {{ border-color: {foco}; }}
QToolButton[popupMode="1"] {{ padding-right: 15px; }}
#barra QToolButton {{ padding: 4px; }}
#barra QToolButton[popupMode="1"] {{ padding-right: 15px; }}
#opcoes QToolButton {{ padding: 1px 3px; }}
QToolButton::menu-button {{ border: none; width: 13px; }}
QToolButton::menu-indicator {{ image: none; }}
QPushButton {{ background: {campo}; border: 1px solid {borda}; border-radius: 6px; padding: 6px 14px; color: {texto}; }}
QPushButton:hover {{ background: {passa}; }}
QPushButton:focus {{ border-color: {foco}; }}
QPushButton:disabled {{ color: {apagado}; background: {painel}; }}
QPushButton::menu-indicator {{ image: none; width: 0; }}
QPushButton:checked {{ background: {ativo}; border-color: {ativo}; }}
QPushButton#origem {{ border-radius: 12px; }}
QPushButton#origem:hover {{ border-color: {foco}; }}
QToolButton#fonte {{ border: 1px solid {borda}; border-radius: 8px; background: {campo}; padding: 5px 2px; }}
QToolButton#fonte:hover {{ background: {passa}; }}
QToolButton#fonte:checked {{ background: {ativo}; border-color: {ativo}; }}
QToolButton#fonte:focus {{ border-color: {foco}; }}
QPushButton#principal, QDialogButtonBox QPushButton:default {{ background: {realce}; color: {sobre}; border-color: {realce}; }}
QPushButton#principal {{ font-weight: 700; }}
QPushButton#principal:focus {{ border-color: {foco}; }}
QPushButton#principal:disabled, QDialogButtonBox QPushButton:default:disabled {{ background: {painel}; color: {apagado}; border-color: {borda}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QFontComboBox {{
  background: {campo}; border: 1px solid {contorno}; border-radius: 6px; padding: 4px 6px; color: {texto};
  selection-background-color: {realce}; selection-color: {sobre}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {foco}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled, QFontComboBox:disabled {{ color: {apagado}; background: {painel}; border-color: {borda}; }}
QLineEdit#campoPdf, QPlainTextEdit#campoPdf {{ background: #ffffff; color: #111111; border: 2px solid {foco}; border-radius: 0; padding: 0 2px; }}
QMenu {{ background: {campo}; border: 1px solid {borda}; padding: 5px; }}
QMenu::item {{ padding: 6px 26px 6px 12px; border-radius: 4px; }}
QMenu::item:selected {{ background: {marcado}; }}
QMenu::item:disabled {{ color: {fraco}; }}
QMenu::separator {{ height: 1px; background: {borda}; margin: 5px 8px; }}
QListView, QTreeWidget, QListWidget {{ background: {painel}; border: none; outline: none; }}
QTreeWidget::item, QListWidget::item {{ padding: 5px 4px; border-radius: 4px; }}
QTreeWidget::item:selected, QListWidget::item:selected {{ background: {marcado}; color: {texto}; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: {passa}; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; }}
QScrollBar::handle {{ background: {rolagem}; border-radius: 4px; margin: 2px; min-height: 36px; min-width: 36px; }}
QScrollBar::handle:hover {{ background: {fraco}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {borda}; }}
#linhaLado {{ background: {borda}; }}
#linhaLado[uso="true"] {{ background: {foco}; }}
QCheckBox, QRadioButton {{ spacing: 7px; }}
QListWidget#capas {{ background: transparent; }}
QListWidget#capas::item {{ border-radius: 9px; padding: 8px 4px; color: {texto}; }}
QListWidget#capas::item:hover {{ background: {passa}; }}
QListWidget#capas::item:selected {{ background: {marcado}; }}
QSlider::groove:horizontal {{ height: 4px; background: {borda}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {realce}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {pegador}; border: 1px solid {fraco}; width: 12px; height: 12px; margin: -5px 0; border-radius: 7px; }}
QSlider::handle:horizontal:focus {{ border-color: {foco}; }}
QProgressBar {{ border: 1px solid {borda}; border-radius: 5px; text-align: center; background: {campo}; }}
QProgressBar::chunk {{ background: {realce}; border-radius: 4px; }}
#opcoes QDoubleSpinBox, #opcoes QSpinBox, #opcoes QComboBox, #opcoes QFontComboBox {{ padding: 1px 5px; }}
#opcoes QPushButton {{ padding: 2px 10px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url("{ic}/baixo_{modo}.svg"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {campo}; border: 1px solid {borda}; selection-background-color: {marcado}; selection-color: {texto}; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ border: none; background: transparent; width: 18px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{ic}/cima_{modo}.svg"); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{ic}/baixo_{modo}.svg"); width: 10px; height: 10px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {fraco}; border-radius: 4px; background: {campo}; }}
QCheckBox::indicator:checked {{ background: {realce}; border-color: {realce}; image: url("{ic}/visto_{modo}.svg"); }}
QCheckBox:focus {{ color: {foco}; }}
QRadioButton::indicator {{ width: 13px; height: 13px; border: 1px solid {fraco}; border-radius: 7px; background: {campo}; }}
QRadioButton::indicator:checked {{ width: 7px; height: 7px; border: 4px solid {realce}; }}
QRadioButton:focus {{ color: {foco}; }}
QTabBar::close-button {{ image: url("{ic}/fechar_{modo}.svg"); border-radius: 4px; padding: 2px; }}
QTabBar::close-button:hover {{ background: {borda}; }}
#lateral QScrollBar:vertical {{ width: 9px; }}
QToolButton:disabled {{ color: {apagado}; background: transparent; border-color: transparent; }}
""".format(**C, modo="escuro" if C["barra"] == ESCURO["barra"] else "claro",
           ic=Path(__file__).with_name("icones").as_posix())
