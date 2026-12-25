"""Monta os ícones, o logotipo e a página de consulta do design system.

    .venv\\Scripts\\python.exe identidade\\sistema\\montar.py

Os ícones vêm do app (editor/tema.py) e as cores, de valores.css: nada é copiado à mão.
"""
import html
import os
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
sys.path.insert(0, str(RAIZ))

ICONES = ("abrir", "grifo", "nota", "buscar", "escuro", "formulario", "paginas", "ocr", "anonimizar", "cadeado", "imagem",
          "assinatura", "imprimir", "copiar", "visto", "seta_baixo", "tela_cheia", "sem_fundo", "elemento")
# Só do site: o app não precisa deles
NOVOS = {"baixar": "M12 4v11.500M8 12l4 4 4-4M5 14v5a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-5",
         "enviar": "M12 15V4M8 7.500 12 3.500l4 4M5 13v6a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-6",
         "alerta": "M12 4 21 19.500H3zM12 10v4.500M12 17h.01",
         "info": "M12 3.500a8.500 8.500 0 1 1 0 17 8.500 8.500 0 0 1 0-17zM12 11v5.500M12 7.800h.01",
         "casa": "M4 11.500 12 4.500l8 7M6 10v9.500h12V10"}

# (texto, fundo, mínimo, onde se usa). 4,5 para texto; 3 para bordas de controle, foco e números grandes.
PARES = [("cor-texto", "cor-pagina", 4.5, "Texto"), ("cor-texto", "cor-painel", 4.5, "Texto em bloco"),
         ("cor-texto", "cor-faixa", 4.5, "Texto em folha com orelha"), ("cor-texto", "cor-campo", 4.5, "Botão comum"),
         ("cor-texto", "cor-marcado", 4.5, "Aviso"), ("cor-fraco", "cor-pagina", 4.5, "Texto secundário"),
         ("cor-fraco", "cor-painel", 4.5, "Secundário em bloco"), ("cor-fraco", "cor-faixa", 4.5, "Secundário em folha com orelha"),
         ("cor-fraco", "cor-marcado", 4.5, "Secundário em aviso"), ("cor-sobre-realce", "cor-realce", 4.5, "Botão principal"),
         ("cor-sobre-realce", "cor-realce-passa", 4.5, "Botão principal, mouse em cima"),
         ("cor-sobre-realce", "cor-realce-aperta", 4.5, "Botão principal, apertado"),
         ("cor-linha", "cor-pagina", 4.5, "Pergunta com o mouse em cima"), ("cor-linha", "cor-painel", 3, "Foco, ícone e número"),
         ("cor-linha", "cor-faixa", 3, "Foco e sublinhado"), ("cor-contorno", "cor-pagina", 3, "Borda do botão"),
         ("cor-alerta", "cor-pagina", 3, "Borda de alerta"), ("cor-alerta", "cor-marcado", 3, "Ícone de alerta")]
GRIFOS = ("amarelo", "verde", "azul", "rosa", "laranja")


def ler_valores() -> dict[str, dict[str, str]]:
    """Os valores de cada bloco: fixos, dia, noite (automática) e noite (escolhida)."""
    t = re.sub(r"/\*.*?\*/", "", (AQUI / "valores.css").read_text("utf-8"), flags=re.S)
    r = {}
    for nome, seletor in (("fixos", ":root {"), ("dia", ':root, [data-tema="dia"] {'), ("noite_auto", ":root:not([data-tema]) {"),
                          ("noite", '\n[data-tema="noite"] {')):
        i = t.index(seletor) + len(seletor)
        r[nome] = dict(re.findall(r"--([\w-]+):\s*([^;]+);", t[i:t.index("}", i)]))
    return r


def contraste(a: str, b: str) -> float:
    def luz(h):
        v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
    x, y = sorted((luz(a), luz(b)), reverse=True)
    return (x + .05) / (y + .05)


def num(x: float) -> str:
    return f"{int(x * 10) / 10:.1f}".replace(".", ",")  # para baixo: 4,48 não pode virar 4,5


def icones() -> str:
    from editor.tema import _I
    s = "".join(f'\n  <symbol id="i-{n}" viewBox="0 0 24 24"><path d="{d}"/></symbol>' for n, d in ({n: _I[n] for n in ICONES} | NOVOS).items())
    return f'<svg xmlns="http://www.w3.org/2000/svg">{s}\n</svg>\n'


def nome_desenhado() -> tuple[str, str]:
    """A palavra "caramelo" em Boldonse, como desenho: o site não precisa baixar a letra."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QPainterPath
    app = QGuiApplication.instance() or QGuiApplication([])
    n = QFontDatabase.addApplicationFont(str(RAIZ / "editor" / "marca" / "Boldonse-Regular.ttf"))
    f = QFont(QFontDatabase.applicationFontFamilies(n)[0])
    f.setPixelSize(100)
    f.setHintingPreference(QFont.PreferNoHinting)
    c = QPainterPath()
    c.addText(0, 0, f, "caramelo")
    r, p, i = c.boundingRect(), [], 0
    g = lambda e: f"{e.x - r.x():.1f} {e.y - r.y():.1f}"  # noqa: E731
    while i < c.elementCount():
        e = c.elementAt(i)
        if e.isCurveTo():
            p.append("C" + " ".join(g(c.elementAt(i + k)) for k in range(3)))
            i += 3
        else:
            p.append(("M" if e.isMoveTo() else "L") + g(e))
            i += 1
    del app
    return "".join(p) + "Z", f"0 0 {r.width():.1f} {r.height():.1f}"


def cachorro(nome: str) -> str:
    f = RAIZ / "identidade" / ("caramelo.svg" if nome == "simbolo" else f"cachorro/{nome}.svg")
    t = re.sub(r"<!--.*?-->|<title>.*?</title>", "", f.read_text("utf-8"), flags=re.S)
    caixa, dentro = re.search(r'viewBox="([^"]+)"[^>]*>(.*)</svg>', t, re.S).groups()
    return f'<symbol id="cao-{nome}" viewBox="{caixa}">{" ".join(dentro.split())}</symbol>'


def desenhos() -> str:
    """Tudo o que as páginas usam com <use href="#...">, em um bloco escondido no começo do corpo."""
    caixa, d = re.search(r'viewBox="([^"]+)".* d="([^"]+)"', (AQUI / "nome.svg").read_text("utf-8")).groups()
    s = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", icones()).strip()
    caes = "\n  ".join(cachorro(n) for n in ("simbolo", "lendo", "procurando", "dormindo"))
    return f'<svg hidden width="0" height="0" xmlns="http://www.w3.org/2000/svg">\n  {s}\n  <symbol id="nome" viewBox="{caixa}"><path d="{d}"/></symbol>\n  {caes}\n</svg>'


def tabelas() -> dict[str, str]:
    v = ler_valores()
    dia, noite, fixos = v["dia"], v["noite"], v["fixos"]
    am = lambda c: f'<span class="amostra" style="background:{c}"></span><code>{c}</code>'  # noqa: E731
    cores = "".join(f"<tr><th scope=row><code>--{n}</code></th><td>{am(dia[n])}</td><td>{am(noite[n])}</td></tr>" for n in dia if n != "color-scheme")
    par = lambda t, a, b: num(contraste(t[a], t[b]))  # noqa: E731
    contr = "".join(f"<tr><th scope=row>{o}</th><td><code>{a}</code> sobre <code>{b}</code></td><td>{num(m)}</td><td>{par(dia, a, b)}</td><td>{par(noite, a, b)}</td></tr>" for a, b, m, o in PARES)
    esp = "".join(f'<li><code>--{n}</code><span class="barra" style="width:var(--{n})"></span><span class="miudo">{x}</span></li>' for n, x in fixos.items() if n.startswith("esp-"))
    ics = "".join(f'<li><svg class="icone" aria-hidden="true"><use href="#i-{n}"/></svg><code>{n}</code></li>' for n in (*ICONES, *NOVOS))
    return {"cores": cores, "contrastes": contr, "espacos": esp, "icones": ics}


def exemplos(t: str) -> str:
    """Cada <!--peca--> … <!--/peca--> aparece pronto e com o código embaixo."""
    def um(m):
        c = m[1].strip("\n")
        rec = min((len(x) - len(x.lstrip()) for x in c.splitlines() if x.strip()), default=0)
        c = "\n".join(x[rec:] for x in c.splitlines())
        return (f'<div class="exemplo">{c}</div>\n<details class="codigo-fonte"><summary>Ver o código</summary>'
                f'<pre tabindex="0"><code>{html.escape(c)}</code></pre></details>')
    return re.sub(r"<!--peca-->(.*?)<!--/peca-->", um, t, flags=re.S)


def pagina() -> str:
    t = exemplos((AQUI / "modelo.html").read_text("utf-8")).replace("{{desenhos}}", desenhos())
    for n, x in tabelas().items():
        t = t.replace("{{" + n + "}}", x)
    if "{{" in t:
        sys.exit("Ficou um espaço sem preencher em modelo.html.")
    return t


if __name__ == "__main__":
    if not (AQUI / "nome.svg").exists():  # apague o arquivo para refazer o desenho do nome
        d, caixa = nome_desenhado()
        (AQUI / "nome.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{caixa}"><title>caramelo</title><path fill="#2B1A0F" d="{d}"/></svg>\n', "utf-8", newline="\n")
    (AQUI / "icones.svg").write_text(icones(), "utf-8", newline="\n")
    (AQUI / "index.html").write_text(pagina(), "utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print("Pronto: index.html, icones.svg e nome.svg")
