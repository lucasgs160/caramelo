"""O design system (identidade/sistema) e o app têm as mesmas cores e ícones, e todo par tem contraste suficiente."""
import re
import sys
from pathlib import Path

import pytest

PASTA = Path(__file__).resolve().parent.parent / "identidade" / "sistema"
sys.path.insert(0, str(PASTA))
import montar  # noqa: E402
from editor import tema  # noqa: E402

V = montar.ler_valores()
# nome no design system: (nome no app de dia, nome no app à noite)
IGUAIS = {"cor-pagina": ("barra", "fundo"), "cor-painel": ("painel", "painel"), "cor-faixa": ("faixa", "barra"), "cor-campo": ("campo",) * 2,
          "cor-borda": ("borda",) * 2, "cor-contorno": ("contorno",) * 2, "cor-texto": ("texto",) * 2, "cor-fraco": ("fraco",) * 2,
          "cor-linha": ("foco",) * 2, "cor-realce": ("realce",) * 2, "cor-sobre-realce": ("sobre",) * 2, "cor-passa": ("passa",) * 2,
          "cor-marcado": ("marcado",) * 2, "cor-alerta": ("alerta",) * 2}


def test_cores_iguais_as_do_app():
    for nome, (dia, noite) in IGUAIS.items():
        assert V["dia"][nome].lower() == tema.CLARO[dia].lower(), nome
        assert V["noite"][nome].lower() == tema.ESCURO[noite].lower(), nome
    f = V["fixos"]
    assert [f[n] for n in ("pelo", "orelha", "focinho", "nariz")] == [tema.CARAMELO, tema.ORELHA, tema.FOCINHO, tema.NARIZ]
    from editor.sessao import PADRAO
    assert [f[f"grifo-{n}"].lower() for n in montar.GRIFOS] == PADRAO["cores_grifo"]


def test_noite_automatica_igual_a_escolhida():
    assert V["noite_auto"] == V["noite"]
    assert V["dia"].keys() == V["noite"].keys()


@pytest.mark.parametrize("modo", ["dia", "noite"])
def test_contraste(modo):
    ruins = [(a, b) for a, b, minimo, _ in montar.PARES if montar.contraste(V[modo][a], V[modo][b]) < minimo]
    assert not ruins
    assert all(montar.contraste(V["fixos"]["nariz"], V["fixos"][f"grifo-{n}"]) >= 4.5 for n in montar.GRIFOS)


def test_pecas_so_usam_valores():
    css = re.sub(r"/\*.*?\*/", "", (PASTA / "pecas.css").read_text("utf-8"), flags=re.S)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b(?=[^{]*;)|rgba?\(", css)
    conhecidos = set(V["fixos"]) | set(V["dia"]) | {"dobra", "cor-grifo"}
    assert set(re.findall(r"var\(--([\w-]+)", css)) <= conhecidos


def test_pagina_em_dia(app):
    """Se falhar, rode identidade/sistema/montar.py."""
    pagina = (PASTA / "index.html").read_text("utf-8")
    assert pagina == montar.pagina()
    assert (PASTA / "icones.svg").read_text("utf-8") == montar.icones()
    ids = set(re.findall(r'\bid="([^"]+)"', pagina))
    assert set(re.findall(r'href="#([^"]+)"', pagina)) <= ids
    classes = {c for x in re.findall(r'class="([^"]+)"', pagina) for c in x.split()}
    css = (PASTA / "pecas.css").read_text("utf-8") + pagina.split("</style>")[0]
    assert not {c for c in classes if f".{c}" not in css}
