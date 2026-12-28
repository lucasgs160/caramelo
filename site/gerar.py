"""Monta o site.

    .venv\\Scripts\\python.exe site\\gerar.py --rascunho    em build/site, para ver neste computador
    .venv\\Scripts\\python.exe site\\gerar.py               em docs/, para publicar

Para publicar, a versão precisa estar assinada (instalador/versao.json) e os instaladores, no GitHub. Se algo falhar, docs/ não muda.
As páginas vêm de site/paginas, as perguntas de TEXTOS.md, as versões de NOVIDADES.md e as peças de identidade/sistema.
Tudo é escrito em português. As traduções ficam em site/idiomas e em novidades/; se faltar uma frase, o site não é gerado.
"""
import hashlib
import html
import io
import json
import os
import re
import shutil
import struct
import sys
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "identidade" / "sistema")]
import montar  # noqa: E402
from editor import CODIGO, VERSAO  # noqa: E402

SITE = "https://pdfcaramelo.com.br"
DOMINIO_LIGADO = True  # com False, o site é montado para github.io/caramelo, sem CNAME e fora dos buscadores
EMAIL = "pdfcaramelo@gmail.com"  # o e-mail do projeto, que aparece na ajuda; sem ele, o site não é gerado para publicar
CHAVE_INDEXNOW = "669790d0e71407ae45fd11863ce80f34"  # pública: prova ao Bing que o aviso de site/avisar.py vem do dono do site
SISTEMA = RAIZ / "identidade" / "sistema"
PAGINAS = {"inicio": "", "novidades": "novidades/", "ajuda": "ajuda/", "privacidade": "privacidade/", "assinatura": "assinatura/",
           "guias": "guias/", "anonimizar": "anonimizar-pdf/", "escaneado": "pdf-escaneado/", "juntar": "juntar-pdf/",
           "marcar": "marcar-texto-em-pdf/", "formulario": "preencher-formulario-pdf/", "espaco": "espaco-assinatura-gov-br/", "404": None}
# cada idioma: a pasta do site, o código que o navegador lê, o do cartão de compartilhar e o endereço de cada página.
# Toda página existe em todos, menos a de erro, que o GitHub só aceita uma. O que vale só no Brasil fica entre <!--pt--> e <!--/pt-->,
# e o que entra no lugar nos outros idiomas, entre <!--outros--> e <!--/outros-->, em português, como as demais frases
NOMES = {"pt": "Português", "en": "English", "es": "Español", "fr": "Français"}
LINGUA = {"pt": "pt-BR", "en": "en", "es": "es", "fr": "fr"}
CARTAO = {"pt": "pt_BR", "en": "en_US", "es": "es_ES", "fr": "fr_FR"}
CAMINHOS = {"pt": PAGINAS,
            "en": {"inicio": "en/", "novidades": "en/whats-new/", "ajuda": "en/help/", "privacidade": "en/privacy/", "assinatura": "en/code-signing/",
                   "guias": "en/guides/", "anonimizar": "en/redact-pdf/", "escaneado": "en/ocr-scanned-pdf/", "juntar": "en/merge-pdf/",
                   "marcar": "en/highlight-pdf/", "formulario": "en/fill-pdf-form/", "espaco": "en/pdf-signature-space/"},
            "es": {"inicio": "es/", "novidades": "es/novedades/", "ajuda": "es/ayuda/", "privacidade": "es/privacidad/", "assinatura": "es/firma/",
                   "guias": "es/guias/", "anonimizar": "es/anonimizar-pdf/", "escaneado": "es/pdf-escaneado/", "juntar": "es/unir-pdf/",
                   "marcar": "es/resaltar-texto-en-pdf/", "formulario": "es/rellenar-formulario-pdf/", "espaco": "es/espacio-para-firma-pdf/"},
            "fr": {"inicio": "fr/", "novidades": "fr/nouveautes/", "ajuda": "fr/aide/", "privacidade": "fr/confidentialite/", "assinatura": "fr/signature/",
                   "guias": "fr/guides/", "anonimizar": "fr/anonymiser-pdf/", "escaneado": "fr/pdf-numerise/", "juntar": "fr/fusionner-pdf/",
                   "marcar": "fr/surligner-pdf/", "formulario": "fr/remplir-formulaire-pdf/", "espaco": "fr/espace-de-signature-pdf/"}}
DESDE = (1, 3, 0)  # antes desta versão, o app só falava português, e o site prometeria o que não existe
PESO = 300_000  # o máximo que a página inicial pode baixar
CSP = "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'"


class Parar(Exception):
    """O site não pode ser gerado assim."""


# ---------------------------------------------------------------- versão
def versao(publicar: bool) -> dict[str, str]:
    """Número, tamanhos e SHA-256 da versão publicada: nada disso é digitado à mão."""
    from editor.atualizar import ler_aviso, ordem
    if publicar and ordem(VERSAO) < DESDE:
        raise Parar("O site fala dos idiomas do app, que só existem a partir da {}.{}.{}.".format(*DESDE))
    comum, completo = f"Caramelo-{VERSAO}.exe", f"Caramelo-{VERSAO}-completo.exe"
    try:
        v = ler_aviso((RAIZ / "instalador" / "versao.json").read_bytes())
        if v.numero != VERSAO:
            raise Parar(f"versao.json é da {v.numero}, e o app está na {VERSAO}.")
        if publicar:
            with urllib.request.urlopen(f"{CODIGO.replace('github.com', 'api.github.com/repos')}/releases/tags/v{VERSAO}", timeout=30) as r:
                nogit = {a["name"]: a for a in json.load(r)["assets"]}
            if nogit.get(comum, {}).get("size") != v.tamanho or nogit[comum].get("digest") != f"sha256:{v.soma}" or completo not in nogit:
                raise Parar("Os instaladores do GitHub não são os desta versão.")
            maior = nogit[completo]["size"]
        else:
            maior = (RAIZ / "instalador" / completo).stat().st_size
    except (OSError, ValueError) as x:
        if publicar:
            raise Parar(f"Não deu para conferir a versão: {x}") from x
        return {"tamanho": "(tamanho)", "tamanho_completo": "(tamanho)", "soma": "(entra quando a versão for assinada)"}
    mb = lambda n: f"{round(n / 1e6)} MB"  # noqa: E731
    return {"tamanho": mb(v.tamanho), "tamanho_completo": mb(maior), "soma": v.soma}


# ---------------------------------------------------------------- arquivos
def woff(ttf: bytes) -> bytes:
    """A mesma letra em WOFF: cada tabela comprimida, sem tirar nada."""
    tipo, n = struct.unpack(">4sH", ttf[:6])
    corpo, indice, total, pos = b"", b"", 12 + 16 * n, 44 + 20 * n
    for i in range(n):
        nome, soma, ini, tam = struct.unpack(">4sIII", ttf[12 + 16 * i:28 + 16 * i])
        cru = ttf[ini:ini + tam]
        z = min(zlib.compress(cru, 9), cru, key=len)
        indice += struct.pack(">4sIIII", nome, pos + len(corpo), len(z), tam, soma)
        corpo += z + b"\0" * (-len(z) % 4)
        total += tam + (-tam % 4)
    return struct.pack(">4s4sIHHIHHIIIII", b"wOFF", tipo, pos + len(corpo), n, 0, total, 1, 0, 0, 0, 0, 0, 0) + indice + corpo


def _qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    return QGuiApplication.instance() or QGuiApplication([])


def desenhar(arq: Path, larg: int, alt: int, pintar):
    from PySide6.QtGui import QColor, QImage, QPainter
    img = QImage(larg, alt, QImage.Format_RGB32)
    img.fill(QColor("#F5DDBB"))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    pintar(p)
    p.end()
    if not img.save(str(arq)):
        raise Parar(f"Não deu para gravar {arq.name}.")


def cao(p, x, y, lado):
    from PySide6.QtCore import QRectF
    from PySide6.QtSvg import QSvgRenderer
    QSvgRenderer(str(RAIZ / "identidade" / "caramelo.svg")).render(p, QRectF(x, y, lado, lado))


TITULOS = {"pt": ("Leia, ", "marque", " e edite.", "Seus PDFs sem", "assinatura ou", "planos premium.", "Caramelo, leitor e editor", "de PDF para Windows"),
           "en": ("Read, ", "highlight", ", edit.", "Your PDFs, with no", "subscription or", "premium plans.", "Caramelo, PDF reader", "and editor for Windows"),
           "es": ("Lee, ", "resalta", " y edita.", "Tus PDF sin", "suscripción ni", "planes premium.", "Caramelo, lector y editor", "de PDF para Windows"),
           "fr": ("Lisez, ", "surlignez", ", modifiez.", "Vos PDF sans", "abonnement ni", "forfait premium.", "Caramelo, lecteur et éditeur", "de PDF pour Windows")}


def cartao(p, idioma="pt"):
    """A imagem que aparece quando alguém compartilha o endereço."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF
    familia = [QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(f)))[0] for f in
               (RAIZ / "editor/marca/BricolageGrotesque-Regular.ttf", RAIZ / "editor/marca/BricolageGrotesque-Bold.ttf")][1]
    cao(p, 690, 205, 520)
    f = QFont(familia)
    f.setPixelSize(70)
    f.setWeight(QFont.Bold)
    p.setFont(f)
    m, y = QFontMetricsF(f), 150
    leia, marque, edite, *linhas, app1, app2 = TITULOS[idioma]
    antes = m.horizontalAdvance(leia)
    p.fillRect(QRectF(72 + antes - 6, y - 63, m.horizontalAdvance(marque) + 12, 82), QColor("#FFE45C"))
    p.setPen(QColor("#2B1A0F"))
    for i, linha in enumerate((leia + marque + edite, *linhas)):
        p.drawText(72, y + i * 84, linha)
    f.setWeight(QFont.Normal)
    f.setPixelSize(31)
    p.setFont(f)
    p.setPen(QColor("#76563A"))
    p.drawText(72, 500, app1)
    p.drawText(72, 541, app2)


def arquivos(d: Path):
    from PIL import Image
    (d / "letras").mkdir(parents=True)
    (d / "imagens").mkdir()
    letras = ""
    for nome, peso in (("Regular", 400), ("Bold", 700)):
        (d / "letras" / f"bricolage-{peso}.woff").write_bytes(woff((RAIZ / f"editor/marca/BricolageGrotesque-{nome}.ttf").read_bytes()))
        letras += f'@font-face {{ font-family: "Bricolage Grotesque"; src: url("{com_marca(d, f"letras/bricolage-{peso}.woff")}") format("woff"); font-weight: {peso}; font-display: swap; }}\n'
    shutil.copy(RAIZ / "editor/marca/BricolageGrotesque-OFL.txt", d / "letras" / "OFL.txt")
    estilo = letras + "".join(f.read_text("utf-8") for f in (SISTEMA / "valores.css", SISTEMA / "pecas.css", AQUI / "site.css"))
    (d / "estilo.css").write_text(estilo, "utf-8", newline="\n")
    shutil.copy(SISTEMA / "pecas.js", d / "site.js")

    prontas = RAIZ / "build" / "webp"  # a conversão é lenta: só se repete quando a imagem muda
    prontas.mkdir(parents=True, exist_ok=True)
    modo = {"lossless": True, "quality": 100, "method": 6}

    def converter(n):
        png = (RAIZ / "imagens" / f"{n}.png").read_bytes()
        guardada = prontas / f"{hashlib.sha256(png + repr(modo).encode()).hexdigest()}.webp"
        if not guardada.is_file():
            b = io.BytesIO()
            with Image.open(io.BytesIO(png)) as im:
                im.convert("RGB").save(b, "WEBP", **modo)
            parcial = prontas / f"{guardada.stem}.{os.getpid()}"  # outro processo pode estar fazendo a mesma
            parcial.write_bytes(b.getvalue())
            parcial.replace(guardada)
        shutil.copyfile(guardada, d / "imagens" / f"{n}.webp")
    with ThreadPoolExecutor(4) as ao_mesmo_tempo:  # é a parte demorada
        list(ao_mesmo_tempo.map(converter, [*(f"tela_{t}{fim(i)}" for t in ("clara", "escura") for i in CAMINHOS), *(n + fim(i) for i in CAMINHOS for n in telas_guias(i))]))
    shutil.copy(RAIZ / "identidade" / "caramelo.svg", d / "icone.svg")
    shutil.copy(RAIZ / "editor" / "icone.ico", d / "favicon.ico")
    app = _qt()
    desenhar(d / "icone-180.png", 180, 180, lambda p: cao(p, 18, 18, 144))
    for i in CAMINHOS:
        desenhar(d / "imagens" / f"cartao{fim(i)}.png", 1200, 630, lambda p: cartao(p, i))
    del app


def telas_guias(idioma: str = "pt") -> list[str]:
    """As fotos dos guias em um idioma, feitas por telas_guias.py, sem o fim do nome."""
    return sorted(m[1] for f in (RAIZ / "imagens").glob("guia_*.png") if (m := re.fullmatch(rf"(guia_\w+_(?:clara|escura)){fim(idioma)}", f.stem)))


def medir(corpo: str, idioma: str) -> str:
    """A altura e a largura das fotos dos guias: o mesmo aviso muda de tamanho com o idioma."""
    def uma(m):
        larg, alt = struct.unpack(">II", (RAIZ / "imagens" / f"{m[2]}{fim(idioma)}.png").read_bytes()[16:24])
        return f'{m[1]} width="{larg}" height="{alt}"'
    return re.sub(r'(<img src="\{\{(guia_\w+)\}\}") width="\d+" height="\d+"', uma, corpo)


def fim(idioma: str) -> str:
    """O fim do nome das imagens que têm texto."""
    return "" if idioma == "pt" else f"_{idioma}"


def com_marca(d: Path, arq: str) -> str:
    """O endereço muda quando o arquivo muda: o navegador não mistura um estilo antigo com uma página nova."""
    return f"{arq}?v={hashlib.sha256((d / arq).read_bytes()).hexdigest()[:8]}"


# ---------------------------------------------------------------- páginas
def raiz() -> str:
    """Onde o site começa: no domínio próprio, "/"; sem ele, a pasta com o nome do projeto."""
    return "/" if DOMINIO_LIGADO else f"/{CODIGO.rsplit('/', 1)[1]}/"


def frase(t: str) -> str:
    return html.escape(t, quote=False)


# O que separa uma frase da outra: tudo, menos ligação, negrito e marca-texto, que ficam dentro dela.
# Desenho, código e trecho que já está em outro idioma passam sem mudar.
SEPARA = re.compile(r'(<svg\b.*?</svg>|<code\b.*?</code>|<(?P<t>\w+)[^>]*\slang="\w\w"[^>]*>.*?</(?P=t)>|<!doctype[^>]*>|\{\{(?:desenhos|cabeca|conteudo|perguntas|lista_novidades|idiomas)\}\}|</?(?!(?:a|strong|mark)\b)\w+[^>]*>)', re.S)


def atributos(t: str):
    """Os textos que ficam dentro das tags, como a descrição de uma imagem."""
    for n, x in enumerate(re.split(r'(?<=\s)((?:alt|title|aria-label)=")([^"{]+)', t)):
        yield n % 3 == 2, x


def pecas(t: str):
    """As partes do texto, em ordem: (é frase, parte). Juntas, refazem `t`."""
    i = 0
    for m in [*SEPARA.finditer(t), None]:
        solto = t[i:m.start() if m else len(t)]
        antes, depois = re.match(r"\s*", solto)[0], ""
        solto = solto[len(antes):]
        while x := re.fullmatch(r"(<(a|strong|mark)\b[^>]*>)((?:(?!<\2\b).)*)(</\2>\s*)", solto, re.S) or re.fullmatch(r"(<a\b[^>]*>)()((?:(?!</a>).)*)()", solto, re.S) \
                or re.fullmatch(r"()()((?:(?!<a\b).)*)(</a>\s*)", solto, re.S):  # a ligação que envolve a frase inteira não faz parte dela
            antes, solto, depois = antes + x[1], x[3], x[4] + depois
        dentro = solto.rstrip()
        yield from atributos(antes)  # a ligação pode ter nome próprio, como a do logo
        yield from ((bool(re.search(r"[^\W\d_]", re.sub(r"<[^>]+>|\{\{\w+\}\}|&\w+;", "", dentro))), dentro), (False, solto[len(dentro):] + depois))
        if m:
            fixo = m[0].startswith(("<svg", "<code", "<!")) or m["t"]
            yield from [(False, m[0])] if fixo else atributos(m[0])
            i = m.end()


def ler_idioma(idioma: str) -> dict[str, str]:
    return {} if idioma == "pt" else json.loads((AQUI / "idiomas" / f"{idioma}.json").read_text("utf-8"))


def traduzir(t: str, frases: dict[str, str], faltam: set[str]) -> str:
    """`t` com cada frase trocada. A que não tem tradução entra em `faltam`."""
    def uma(x):
        chave = re.sub(r"\s+", " ", x)
        if chave not in frases:
            faltam.add(chave)
        return frases.get(chave, x)
    return "".join(uma(x) if e else x for e, x in pecas(t)) if frases else t


def perguntas() -> str:
    bloco = (AQUI / "TEXTOS.md").read_text("utf-8").split("## Perguntas\n")[1].split("\n## ")[0]
    return "\n".join(f'    <details class="pergunta"><summary>{frase(p)}<svg class="icone" aria-hidden="true"><use href="#i-seta_baixo"/></svg></summary><p>{frase(r)}</p></details>'
                     for p, r in re.findall(r"\*\*(.+?)\*\*\n(.+)", bloco))


def novidades(idioma: str = "pt") -> str:
    r = []
    for parte in (RAIZ / ("NOVIDADES.md" if idioma == "pt" else f"novidades/{idioma}.md")).read_text("utf-8").split("\n## ")[1:]:
        numero, *linhas = parte.strip().splitlines()
        r.append(f'<section><h2>{frase(numero)}</h2><ul>{"".join(f"<li>{frase(x[2:])}</li>" for x in linhas if x.startswith("- "))}</ul></section>')
    if f"<h2>{VERSAO}</h2>" not in r[0]:
        raise Parar(f"As novidades em {NOMES[idioma]} não começam pela versão {VERSAO}.")
    return "\n".join(r)


def outras(nome: str, base: str, fim: str, idioma: str) -> str:
    """A escolha do idioma, no alto: leva à mesma página. Se ela não existe no outro idioma, ao início."""
    itens = "".join(f'<li><a href="{base + (CAMINHOS[i].get(nome) or CAMINHOS[i]["inicio"]) + fim or "./"}" lang="{LINGUA[i]}" hreflang="{LINGUA[i]}"'
                    f'{" aria-current=" + chr(34) + "true" + chr(34) if i == idioma and nome != "404" else ""}>{NOMES[i]}</a></li>' for i in CAMINHOS)
    return (f'<details class="idiomas"><summary><span class="so-leitor">{{{{idioma}}}}: </span>{NOMES[idioma]}<svg class="icone" aria-hidden="true"><use href="#i-seta_baixo"/></svg></summary>'
            f'<ul>{itens}</ul></details>')


def pagina(d: Path, nome: str, fixos: dict[str, str], publicar: bool, idioma: str = "pt") -> str:
    frases, faltam = ler_idioma(idioma), set()
    dizer = lambda t: traduzir(t, frases, faltam)  # noqa: E731
    t = (AQUI / "paginas" / f"{nome}.html").read_text("utf-8")
    dados, corpo = re.match(r"<!--\n(.*?)\n-->\n(.*)", t, re.S).groups()
    dados = {n: html.escape(dizer(x)) for n, x in (linha.split(": ", 1) for linha in dados.splitlines())}
    while "<!--parte " in corpo:  # o que se repete nos guias; uma parte pode ter outra dentro
        corpo = re.sub(r"<!--parte (\w+)-->\n?", lambda m: (AQUI / "partes" / f"{m[1]}.html").read_text("utf-8"), corpo)
    if idioma == "en":  # a página inteira já está em inglês
        corpo = re.sub(r'<section lang="en">.*?</section>\n', "", corpo, flags=re.S)
    fica, sai = ("pt", "outros") if idioma == "pt" else ("outros", "pt")
    corpo = re.sub(rf"<!--/?{fica}-->", "", re.sub(rf"<!--{sai}-->.*?<!--/{sai}-->", "", corpo, flags=re.S))
    if falta := set(re.findall(r"\{\{(guia_\w+)\}\}", corpo)) - set(telas_guias(idioma)):
        raise Parar(f"Falta fotografar em {NOMES[idioma]}, com site/telas_guias.py: {', '.join(sorted(falta))}")
    corpo = medir(corpo, idioma)
    # a página de erro aparece em qualquer endereço, então precisa de caminhos a partir da raiz
    aqui = CAMINHOS[idioma].get(nome)
    base = (raiz() if publicar else "") if nome == "404" else "../" * aqui.count("/")
    fim_ = "" if publicar else "index.html"  # aberto direto do computador, o navegador não acha a página da pasta
    liga = {n: (base + p + fim_) or "./" for n, p in CAMINHOS[idioma].items() if p is not None}
    arq = lambda a: base + com_marca(d, a)  # noqa: E731
    cabeca = [f'<meta http-equiv="Content-Security-Policy" content="{CSP}">', '<meta name="referrer" content="no-referrer">',
              f'<link rel="icon" href="{base}favicon.ico" sizes="32x32">', f'<link rel="icon" href="{base}icone.svg" type="image/svg+xml">',
              f'<link rel="apple-touch-icon" href="{base}icone-180.png">',
              f'<link rel="preload" href="{arq("letras/bricolage-700.woff")}" as="font" type="font/woff" crossorigin>',
              f'<link rel="stylesheet" href="{arq("estilo.css")}">', f'<script src="{arq("site.js")}" defer></script>']
    if nome == "404" or not publicar or not DOMINIO_LIGADO:
        cabeca.append('<meta name="robots" content="noindex">')
    if nome != "404":
        irmas = [i for i, c in CAMINHOS.items() if nome in c]
        alt = dizer("Leia, marque e edite. Seus PDFs sem assinatura ou planos premium. Ao lado, o cachorro do Caramelo.")
        cabeca += [f'<link rel="canonical" href="{SITE}/{aqui}">',
                   # o buscador mostra a cada pessoa a página no idioma dela; em inglês, a quem fala outro
                   *(f'<link rel="alternate" hreflang="{LINGUA.get(i, i)}" href="{SITE}/{CAMINHOS.get(i, CAMINHOS["en"])[nome]}">' for i in ([*irmas, "x-default"] if len(irmas) > 1 else [])),
                   '<meta property="og:type" content="website">', f'<meta property="og:locale" content="{CARTAO[idioma]}">',
                   *(f'<meta property="og:locale:alternate" content="{c}">' for i, c in CARTAO.items() if i != idioma and i in irmas),
                   '<meta property="og:site_name" content="Caramelo">', f'<meta property="og:title" content="{dados["titulo"]}">',
                   f'<meta property="og:description" content="{dados["descricao"]}">', f'<meta property="og:url" content="{SITE}/{aqui}">',
                   f'<meta property="og:image" content="{SITE}/imagens/cartao{fim(idioma)}.png">', '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
                   f'<meta property="og:image:alt" content="{alt}">',
                   '<meta name="twitter:card" content="summary_large_image">']
    if nome == "inicio":
        cabeca.append(ficha(idioma, dizer("Leitor e editor de PDF para Windows, gratuito e em português.")))
    endereco = f"{SITE}/{CAMINHOS[idioma]['inicio']}".rstrip("/")
    v = {**fixos, **liga, **dados, "conteudo": dizer(corpo.replace("{{perguntas}}", fixos["perguntas"])).strip(), "cabeca": "\n".join(cabeca),
         "idiomas": outras(nome, base, fim_, idioma), "idioma": dizer("Idioma"), "lingua": LINGUA[idioma], "lista_novidades": novidades(idioma),
         **{f"inicio_{i}": base + CAMINHOS[i]["inicio"] + fim_ for i in CAMINHOS},
         "privacidade_en": base + CAMINHOS["en"]["privacidade"] + fim_, "endereco": endereco, "endereco_curto": endereco.split("//")[1],
         "tela_clara": arq(f"imagens/tela_clara{fim(idioma)}.webp"), "tela_escura": arq(f"imagens/tela_escura{fim(idioma)}.webp"),
         **{n: arq(f"imagens/{n}{fim(idioma)}.webp") for n in telas_guias(idioma)}}
    r = dizer((AQUI / "modelo.html").read_text("utf-8"))
    if faltam:
        raise Parar(f"Falta traduzir em site/idiomas/{idioma}.json:\n" + "\n".join(sorted(faltam)))
    for _ in range(3):  # o conteúdo também tem espaços a preencher
        r = re.sub(r"\{\{(\w+)\}\}", lambda m: v[m[1]], r)
    if nome != "inicio":
        r = r.replace(f'<li><a href="{liga.get(nome)}">', f'<li><a href="{liga.get(nome)}" aria-current="page">', 1)
    return r


def ficha(idioma: str, descricao: str) -> str:
    """O que o app é, no formato que os buscadores leem. É só dado: o navegador não executa."""
    aqui = f"{SITE}/{CAMINHOS[idioma]['inicio']}"
    site = {"@type": "WebSite", "name": "Caramelo", "alternateName": "PDF Caramelo", "url": aqui, "inLanguage": LINGUA[idioma]}
    app = {"@type": "SoftwareApplication", "name": "Caramelo", "url": aqui, "description": descricao,
           "applicationCategory": "BusinessApplication", "operatingSystem": "Windows 10, Windows 11", "softwareVersion": VERSAO, "inLanguage": [*LINGUA.values()],
           "isAccessibleForFree": True, "offers": {"@type": "Offer", "price": "0", "priceCurrency": "BRL"}, "license": f"{CODIGO}/blob/main/LICENSE",
           "downloadUrl": f"{CODIGO}/releases/download/v{VERSAO}/Caramelo-{VERSAO}.exe", "image": f"{SITE}/imagens/cartao{fim(idioma)}.png", "sameAs": CODIGO}
    dados = json.dumps({"@context": "https://schema.org", "@graph": [site, app]}, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{dados}</script>'


def valores(publicar: bool) -> dict[str, str]:
    if publicar and not re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", EMAIL):
        raise Parar("Falta o e-mail do projeto em EMAIL, no começo deste arquivo.")
    baixar = f"{CODIGO}/releases/download/v{VERSAO}/Caramelo-{VERSAO}"
    return {**versao(publicar), "versao": VERSAO, "desenhos": montar.desenhos(), "perguntas": perguntas(),
            "codigo": CODIGO, "erros": f"{CODIGO}/issues", "seguranca": f"{CODIGO}/security/advisories/new", "licenca": f"{CODIGO}/blob/main/LICENSE",
            "versoes": f"{CODIGO}/releases", "instalador": f"{baixar}.exe", "completo": f"{baixar}-completo.exe",
            "email": f'<a href="mailto:{EMAIL}">{EMAIL}</a>' if EMAIL else "<strong>(falta o e-mail do projeto)</strong>"}


# ---------------------------------------------------------------- conferência
class Leitor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.ligas, self.titulos, self.erros, self.carrega = set(), [], [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            if a["id"] in self.ids:
                self.erros.append(f"id repetido: {a['id']}")
            self.ids.add(a["id"])
        if tag in ("h1", "h2", "h3"):
            self.titulos.append(int(tag[1]))
        if tag == "img" and not (a.get("alt") and a.get("width") and a.get("height")):
            self.erros.append("imagem sem texto alternativo ou sem medida")
        if "style" in a or tag == "style" or (tag == "script" and "src" not in a and a.get("type") != "application/ld+json") or any(n.startswith("on") for n in a):
            self.erros.append(f"estilo ou código dentro da página, que a política de conteúdo bloqueia: <{tag}>")
        if tag == "a":
            self.ligas.append(a.get("href", ""))
        fonte = a.get("src") or a.get("srcset") or (a.get("href") if tag == "link" and a.get("rel") not in ("canonical", "alternate") else None)
        if fonte:
            self.carrega.append(fonte)


def conferir(d: Path) -> list[str]:
    """O que impede de publicar: ligação quebrada, imagem sem texto, título fora de ordem, algo de fora do site ou página pesada."""
    erros, lidas = [], {}
    for f in sorted(d.rglob("*.html")):
        lidas[f] = Leitor()
        lidas[f].feed(f.read_text("utf-8"))
    for f, p in lidas.items():
        nome = f.relative_to(d).as_posix()
        erros += [f"{nome}: {e}" for e in p.erros]
        if p.titulos.count(1) != 1 or p.titulos[0] != 1 or any(b > a + 1 for a, b in zip(p.titulos, p.titulos[1:])):
            erros.append(f"{nome}: títulos fora de ordem")
        for x in p.ligas + p.carrega:
            fora = re.match(r"[a-z]+:", x)
            if fora:
                if x in p.carrega or not x.startswith(("https://", "mailto:")):
                    erros.append(f"{nome}: carrega ou aponta para {x}")
                continue
            caminho, _, ancora = x.partition("#")
            caminho = caminho.split("?")[0]
            alvo = f if not caminho else ((d / caminho.removeprefix(raiz())) if caminho.startswith("/") else f.parent / caminho).resolve()
            if alvo.is_dir():
                alvo /= "index.html"
            if not alvo.is_file():
                erros.append(f"{nome}: não existe {x}")
            elif ancora and ancora not in lidas[next(k for k in lidas if k.resolve() == alvo.resolve())].ids:
                erros.append(f"{nome}: não existe o trecho {x}")
    erros += [f"a página inicial em {NOMES[i]} pesa {peso(d, i) // 1000} KB" for i in CAMINHOS if peso(d, i) > PESO]
    return erros


def peso(d: Path, idioma: str = "pt") -> int:
    """O que a página inicial baixa, sem contar a compressão do servidor. Só uma das duas telas é baixada."""
    telas = max((d / "imagens" / f"tela_{n}{fim(idioma)}.webp").stat().st_size for n in ("clara", "escura"))
    return telas + sum((d / a).stat().st_size for a in (f"{CAMINHOS[idioma]['inicio']}index.html", "estilo.css", "site.js", "letras/bricolage-400.woff", "letras/bricolage-700.woff", "icone.svg"))


# ---------------------------------------------------------------- tudo
def gerar(d: Path, publicar: bool):
    """Monta tudo em uma pasta ao lado e só troca `d` se a conferência passar."""
    fixos = valores(publicar)
    nova = d.with_name(d.name + ".novo")
    shutil.rmtree(nova, ignore_errors=True)
    nova.mkdir(parents=True)
    arquivos(nova)
    for i, caminhos in CAMINHOS.items():
        for nome, caminho in caminhos.items():
            f = nova / ("404.html" if caminho is None else f"{caminho}index.html")
            f.parent.mkdir(exist_ok=True)
            f.write_text(pagina(nova, nome, fixos, publicar, i), "utf-8", newline="\n")
    mapa = "".join(f"  <url><loc>{SITE}/{c}</loc></url>\n" for x in CAMINHOS.values() for c in x.values() if c is not None)
    escrever = {"sitemap.xml": f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{mapa}</urlset>\n',
                "robots.txt": f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n" if publicar else "User-agent: *\nDisallow: /\n",
                ".nojekyll": ""}
    if publicar and DOMINIO_LIGADO:  # é o que liga o domínio no GitHub Pages
        escrever["CNAME"] = SITE.split("//")[1] + "\n"
        escrever[f"{CHAVE_INDEXNOW}.txt"] = CHAVE_INDEXNOW
    for n, t in escrever.items():
        (nova / n).write_text(t, "utf-8", newline="\n")
    erros = conferir(nova)
    if erros:
        raise Parar("\n".join(erros))
    if d.exists():
        if not (d / "sitemap.xml").exists():
            raise Parar(f"{d} já existe e não parece ser o site. Nada foi apagado.")
        shutil.rmtree(d)
    nova.rename(d)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    publicar = "--rascunho" not in sys.argv
    destino = RAIZ / "docs" if publicar else RAIZ / "build" / "site"
    try:
        gerar(destino, publicar)
    except Parar as x:
        sys.exit(f"O site não foi gerado.\n{x}")
    print(f"Pronto: {destino / 'index.html'}\nA página inicial pesa {peso(destino) // 1000} KB.")
    if not EMAIL:
        print("Falta o e-mail do projeto.")
