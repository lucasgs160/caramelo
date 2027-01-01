"""O app em inglês, espanhol e francês: nada sem traduzir, espaços certos e a escolha do idioma."""
import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from editor import idioma

RAIZ = Path(__file__).resolve().parent.parent
OUTROS = ("en", "es", "fr")


def chaves() -> set[str]:
    """Todo texto que o código passa a tr() e trn(). Um texto montado na hora não teria tradução."""
    r = set()
    for f in (RAIZ / "editor").glob("*.py"):
        if f.name == "idioma.py":
            continue
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("tr", "trn"):
                for a in n.args[:1] if n.func.id == "tr" else n.args[1:3]:
                    for parte in (a.body, a.orelse) if isinstance(a, ast.IfExp) else (a,):
                        assert isinstance(parte, ast.Constant) and isinstance(parte.value, str), f"{f.name}:{n.lineno}: o texto precisa estar escrito por inteiro"
                        r.add(parte.value)
    return r


@pytest.mark.parametrize("i", OUTROS)
def test_catalogo_completo(i):
    t, ks = idioma.ler(i), chaves()
    assert ks - set(t) == set(), "falta traduzir"
    assert set(t) - ks == set(), "tradução que ninguém usa"
    campos = lambda s: sorted(re.findall(r"\{[^{}]*\}", s))  # noqa: E731
    pontas = lambda s: (s[:len(s) - len(s.lstrip())], s[len(s.rstrip()):])  # noqa: E731
    for k, v in t.items():
        assert v.strip() and campos(k) == campos(v) and pontas(k) == pontas(v) and "|" not in v, k


def em(i: str, codigo: str, dados: Path) -> str:
    """Roda em outro processo: o idioma é lido uma vez, na abertura."""
    amb = {k: v for k, v in os.environ.items() if k != "CARAMELO_IDIOMA"} | {"EDITOR_PDF_DADOS": str(dados), "PYTHONIOENCODING": "utf-8"} | ({"CARAMELO_IDIOMA": i} if i else {})
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", codigo], cwd=RAIZ, env=amb, capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_plural_e_sentido(tmp_path):
    codigo = "from editor.idioma import tr, trn; print(trn(0, '{0} resultado', '{0} resultados'), trn(1, '{0} resultado', '{0} resultados'), trn(2, '{0} resultado', '{0} resultados'), tr('Agrupar|cópias'), tr('sem tradução {0}', 1), sep='/')"
    assert em("pt", codigo, tmp_path) == "0 resultados/1 resultado/2 resultados/Agrupar/sem tradução 1"
    assert em("en", codigo, tmp_path) == "0 results/1 result/2 results/Collate/sem tradução 1"
    assert em("fr", codigo, tmp_path) == "0 résultat/1 résultat/2 résultats/Assembler/sem tradução 1"


def test_escolha(tmp_path, monkeypatch):
    monkeypatch.setattr(idioma, "do_sistema", lambda: "en")
    monkeypatch.setattr(idioma, "DADOS", tmp_path)
    f = tmp_path / "config.json"
    assert idioma._da_configuracao() == "en"  # primeira vez: o do Windows
    for conteudo, certo in (('{"escuro": true}', "pt"), ('{"idioma": "auto"}', "en"), ('{"idioma": "fr"}', "fr"), ('{"idioma": "xx"}', "en"), ('{"idioma": ["fr"]}', "en"), ("lixo", "en"), ("[1]", "en")):
        f.write_text(conteudo, "utf-8")
        assert idioma._da_configuracao() == certo, conteudo


def test_quem_ja_usava_continua_em_portugues(tmp_path):
    from editor.sessao import Sessao
    (tmp_path / "config.json").write_text('{"escuro": true}', "utf-8")
    assert Sessao(tmp_path).config["idioma"] == "pt"
    assert Sessao(tmp_path / "novo").config["idioma"] == "auto"


@pytest.mark.skipif(sys.platform != "win32", reason="só do Windows")
def test_idioma_do_windows(monkeypatch):
    import ctypes
    from types import SimpleNamespace as N
    for codigo, certo in ((0x0416, "pt"), (0x0816, "pt"), (0x0409, "en"), (0x080A, "es"), (0x0C0C, "fr"), (0x0407, "en")):
        monkeypatch.setattr(ctypes, "windll", N(kernel32=N(GetUserDefaultUILanguage=lambda: codigo)))
        assert idioma.do_sistema() == certo


JANELA = """
import sys
from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QApplication, QAbstractButton, QLabel, QDialog
app = QApplication([])
from editor import janela, tema, assinatura, dialogos, impressao
from editor.sessao import Sessao
import pymupdf
from pathlib import Path
pasta = Path(PASTA)
def esperar(ms):
    l = QEventLoop(); QTimer.singleShot(ms, l.quit); l.exec()
d = pymupdf.open(); d.new_page(); d.save(pasta / "a.pdf")
tema.aplicar(False); j = janela.Janela(Sessao(pasta / "dados")); j.setAttribute(Qt.WA_DontShowOnScreen); j.resize(683, 700); j.aplicar_tema(); j.show()
j.abrir_arquivo(str(pasta / "a.pdf")); esperar(300)
"""


@pytest.mark.parametrize("i", ("pt", *OUTROS))
def test_janela_cabe_em_meia_tela(i, tmp_path):
    """Meia tela de um notebook de 1366 pontos: palavras mais longas não podem alargar a janela."""
    r = em(i, JANELA.replace("PASTA", repr(str(tmp_path))) + """
print(j.width())
for f in ("grifo", "tinta", "texto", "borracha", "nota", "anonimizar"):
    try: j._ferramenta(f)
    except KeyError: continue
    esperar(30); assert j.width() == 683, (f, j.width())
j._ferramenta("selecionar"); j.close()
""", tmp_path)
    assert r == "683"


@pytest.mark.parametrize("i", ("pt", *OUTROS))
def test_assinatura_sem_cpf_fora_do_portugues(i, tmp_path):
    r = em(i, JANELA.replace("PASTA", repr(str(tmp_path))) + """
d = assinatura.DialogoAssinatura(j)
print("CPF" in " ".join(x.text() for x in d.findChildren(QLabel)))
d.close(); j.close()
""", tmp_path)
    assert r == str(i == "pt")


@pytest.mark.parametrize("i", ("pt", *OUTROS))
def test_editor_de_imagem_sem_texto_cortado(i, tmp_path):
    """Na 1.3.0, "Brightness" aparecia sem o fim."""
    r = em(i, JANELA.replace("PASTA", repr(str(tmp_path))) + """
from PySide6.QtGui import QImage
from editor.imagem import EditorImagem
img = QImage(400, 300, QImage.Format_RGB32); img.fill(0xffffff)
d = EditorImagem(img, j); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); esperar(100)
print([x.text() for x in (*d.findChildren(QLabel), *d.findChildren(QAbstractButton)) if x.text() and x.isVisibleTo(d)
       and not (isinstance(x, QLabel) and x.wordWrap()) and x.width() < x.sizeHint().width()])
d.close(); j.close()
""", tmp_path)
    assert r == "[]"


@pytest.mark.parametrize("i", ("pt", *OUTROS))
def test_painel_lateral_sem_aba_cortada(i, tmp_path):
    """Na 1.3.0, "Sommaire" e "Recherche" perdiam o meio. Só a aba aberta mostra o nome, e trocar de aba não muda a largura. Vale ao abrir e com o painel no menor tamanho, sem alargar a janela."""
    r = em(i, JANELA.replace("PASTA", repr(str(tmp_path))) + """
g = j.guias[0]; g.painel.show(); esperar(50)
def cortadas():
    ruins, largs = [], set()
    for k, b in enumerate(g.painel.grupo.buttons()):
        g.painel.mostrar(k); esperar(20); largs.add(g.painel.width())
        ruins += [x.text() for x in g.painel.grupo.buttons() if x.width() < x.sizeHint().width()]
        if [x.toolButtonStyle() == Qt.ToolButtonTextBesideIcon for x in g.painel.grupo.buttons()] != [x is b for x in g.painel.grupo.buttons()] or not b.accessibleName(): ruins.append(k)
    return ruins if len(largs) == 1 and max(largs) <= 260 else (ruins, largs)
for larg in (1200, 683):
    j.resize(larg, 700); esperar(50); print(j.width() == larg, cortadas(), end=" ")
    g.widget.setSizes([1, 1000, 0]); esperar(50); print(g.painel.isVisible() and g.painel.width() > 1, cortadas(), end=" ")
j.close()
""", tmp_path)
    assert r == "True [] True [] True [] True []"


def test_trocar_no_menu(tmp_path):
    """Guarda a escolha, só pergunta quando algo muda, e só fecha para reabrir se a pessoa quiser."""
    r = em("en", JANELA.replace("PASTA", repr(str(tmp_path))) + """
from PySide6.QtWidgets import QMenu, QMessageBox
m = QMenu(); j._menu_casa(m)
lingua = next(a for a in m.actions() if a.text() == "Language").menu()
print([a.text() for a in lingua.actions()], [a.isChecked() for a in lingua.actions()].index(True))
falas, resposta = [], ["Later"]
def responder(m):
    falas.append(m.text()); next(b for b in m.buttons() if b.text() == resposta[0]).click()
QMessageBox.exec = responder
j._idioma("en"); print(len(falas), j.cfg["idioma"])
j._idioma("fr"); print(len(falas), j.reabrir, j.isVisible(), Sessao(pasta / "dados").config["idioma"])
resposta[0] = "Reopen now"; j._idioma("es"); print(j.reabrir, j.isVisible(), Sessao(pasta / "dados").config["idioma"])
""", tmp_path)
    sistema = "Windows" if sys.platform == "win32" else "the system"
    assert r.splitlines() == [f"['Automatic, same as {sistema}', 'Português', 'English', 'Español', 'Français'] 0", "0 en", "1 False True fr", "True False es"]
