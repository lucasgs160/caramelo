"""Fotografa o app para o site, em cada idioma e nos dois modos.

    .venv\\Scripts\\python.exe site\\telas.py            inglês, espanhol e francês
    .venv\\Scripts\\python.exe site\\telas.py pt en      só os idiomas pedidos

Cria imagens/tela_clara_en.png, tela_escura_en.png e as outras. As abas e as configurações de quem roda não são usadas.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
# título, aviso, começo do primeiro parágrafo, trecho amarelo, fim; começo do segundo, trecho azul, fim; os dois subtítulos
TEXTOS = {
    "pt": ("Sono e memória", "Texto inventado para mostrar o aplicativo.", "1. Introdução",
           "Dormir bem ajuda a fixar ", "o que foi estudado durante o dia", ". Enquanto o corpo descansa, o cérebro revê as experiências recentes e reforça as ligações mais usadas.",
           "Neste texto, imaginamos um grupo de estudantes que leu o mesmo capítulo em dois horários. ", "Metade dormiu logo depois", "; a outra metade continuou acordada.", "2. O que observar"),
    "en": ("Sleep and memory", "Made-up text to show the app.", "1. Introduction",
           "Sleeping well helps to fix ", "what was studied during the day", ". While the body rests, the brain reviews recent experiences and strengthens the connections used the most.",
           "In this text, we imagine a group of students who read the same chapter at two different times. ", "Half slept right after", "; the other half stayed awake.", "2. What to look for"),
    "es": ("Sueño y memoria", "Texto inventado para mostrar la aplicación.", "1. Introducción",
           "Dormir bien ayuda a fijar ", "lo que se estudió durante el día", ". Mientras el cuerpo descansa, el cerebro repasa las experiencias recientes y refuerza las conexiones más usadas.",
           "En este texto, imaginamos un grupo de estudiantes que leyó el mismo capítulo en dos horarios. ", "La mitad durmió enseguida", "; la otra mitad siguió despierta.", "2. Qué observar"),
    "fr": ("Sommeil et mémoire", "Texte inventé pour montrer l'application.", "1. Introduction",
           "Bien dormir aide à fixer ", "ce qui a été étudié dans la journée", ". Pendant que le corps se repose, le cerveau revoit les expériences récentes et renforce les liens les plus utilisés.",
           "Dans ce texte, nous imaginons un groupe d'étudiants qui a lu le même chapitre à deux moments. ", "La moitié a dormi juste après", " ; l'autre moitié est restée éveillée.", "2. Ce qu'il faut observer")}


def documento(idioma: str, pasta: Path) -> tuple[Path, str, str]:
    import pymupdf
    titulo, aviso, um, a, amarelo, b, c, azul, d, dois = TEXTOS[idioma]
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    p.insert_text((83, 60), titulo, fontname="hebo", fontsize=27)
    p.insert_text((83, 104), aviso, fontname="heit", fontsize=13)
    for y, t in ((141, um), (326, dois)):
        p.insert_text((83, y), t, fontname="hebo", fontsize=17)
    for y, t in ((163, a + amarelo + b), (235, c + azul + d)):
        assert p.insert_textbox((83, y, 512, y + 75), t, fontname="helv", fontsize=13, lineheight=1.5) >= 0, t
    for _ in range(2):
        doc.new_page(width=595, height=842)
    f = pasta / f"{titulo}.pdf"
    doc.save(f)
    return f, amarelo, azul


def fotografar(idioma: str, pasta: Path):
    sys.path.insert(0, str(RAIZ))
    from PySide6.QtCore import QEventLoop, QPointF, Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from editor import janela, tema
    from editor.sessao import Sessao
    app = QApplication([])
    f, *trechos = documento(idioma, pasta)

    def esperar(ms):
        laco = QEventLoop()
        QTimer.singleShot(ms, laco.quit)
        laco.exec()

    tema.aplicar(False)
    j = janela.Janela(Sessao(pasta / "dados"))
    j.setAttribute(Qt.WA_DontShowOnScreen)
    j.resize(1320, 860)
    j.aplicar_tema()
    j.show()
    j.abrir_arquivo(str(f))
    esperar(500)
    v = j.vista
    folha = v.itens[0]
    ponto = lambda x, y: v.viewportTransform().map(folha.mapToScene(folha.transf.map(QPointF(x, y)))).toPoint()  # noqa: E731
    import pymupdf
    with pymupdf.open(f) as doc:
        partes = [doc[0].search_for(t) for t in trechos]
    j._ferramenta("grifo")
    for i, r in enumerate(partes):
        QTest.keyClick(v, Qt.Key(Qt.Key_1 + i * 2))  # 1 é amarelo e 3, azul
        a, b = r[0], r[-1]
        QTest.mousePress(v.viewport(), Qt.LeftButton, Qt.NoModifier, ponto(a.x0 + 1, (a.y0 + a.y1) / 2))
        QTest.mouseMove(v.viewport(), ponto((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2))
        QTest.mouseMove(v.viewport(), ponto(b.x1 - 1, (b.y0 + b.y1) / 2))
        QTest.mouseRelease(v.viewport(), Qt.LeftButton, Qt.NoModifier, ponto(b.x1 - 1, (b.y0 + b.y1) / 2))
    QTest.keyClick(v, Qt.Key_1)
    marcas = [o for o in j.aba.estado.da_pagina(j.aba.estado.pags[0].uid) if o["t"] == "grifo"]
    assert len(marcas) == 2 and marcas[0]["cor"] != marcas[1]["cor"], marcas
    fim = "" if idioma == "pt" else f"_{idioma}"
    for nome in ("clara", "escura"):
        if nome == "escura":
            j._tema()
        esperar(1200)
        assert j.grab().save(str(RAIZ / "imagens" / f"tela_{nome}{fim}.png"))
    j.close()
    app.quit()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--um"]:
        fotografar(sys.argv[2], Path(sys.argv[3]))
    else:
        idiomas = sys.argv[1:] or ["en", "es", "fr"]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            ps = []
            for i in idiomas:
                (Path(t) / i).mkdir()
                amb = {**os.environ, "CARAMELO_IDIOMA": i, "EDITOR_PDF_DADOS": str(Path(t) / i / "dados"), "QT_SCALE_FACTOR": "1", "QT_ENABLE_HIGHDPI_SCALING": "0"}
                ps.append(subprocess.Popen([sys.executable, "-X", "utf8", __file__, "--um", i, str(Path(t) / i)], env=amb, cwd=RAIZ))
            if any([p.wait(120) for p in ps]):
                sys.exit("Alguma imagem não foi feita.")
        print("Pronto: imagens/tela_*.png")
