"""O site gerado: links certos, nada de fora, textos iguais aos aprovados, e nenhuma troca quando algo falha."""
import html
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "site"))
import gerar  # noqa: E402

VERSAO = {"tamanho": "55 MB", "tamanho_completo": "244 MB", "soma": "a" * 64}


@pytest.fixture(scope="module")
def pronto(tmp_path_factory):
    """O site montado uma vez só: converter as imagens é a parte demorada."""
    d = tmp_path_factory.mktemp("pronto") / "site"
    with pytest.MonkeyPatch.context() as m:
        m.setattr(gerar, "EMAIL", "projeto@exemplo.com")
        m.setattr(gerar, "DOMINIO_LIGADO", True)
        m.setattr(gerar, "versao", lambda publicar: VERSAO)
        gerar.gerar(d, True)
    return d


@pytest.fixture
def site(app, pronto, tmp_path, monkeypatch):
    monkeypatch.setattr(gerar, "EMAIL", "projeto@exemplo.com")
    monkeypatch.setattr(gerar, "DOMINIO_LIGADO", True)
    monkeypatch.setattr(gerar, "versao", lambda publicar: VERSAO)
    return Path(shutil.copytree(pronto, tmp_path / "site"))


def test_pronto_para_publicar(site):
    assert not gerar.conferir(site)
    assert (site / "CNAME").read_text("utf-8").strip() == "pdfcaramelo.com.br"
    inicio, ajuda, erro = ((site / n).read_text("utf-8") for n in ("index.html", "ajuda/index.html", "404.html"))
    assert f'{gerar.CODIGO}/releases/download/v{gerar.VERSAO}/Caramelo-{gerar.VERSAO}.exe"' in inicio
    assert "noindex" not in inicio + ajuda and "noindex" in erro
    assert "mailto:projeto@exemplo.com" in ajuda and VERSAO["soma"] in ajuda
    assert not re.findall(r'(?:href|src|srcset)="(?!/|#|https://|mailto:)', erro)  # a página de erro abre em qualquer endereço


def test_o_que_buscadores_e_signpath_leem(site):
    inicio, politica, mapa = ((site / n).read_text("utf-8") for n in ("index.html", "assinatura/index.html", "sitemap.xml"))
    ficha, = re.findall(r'<script type="application/ld\+json">(.*?)</script>', inicio)
    pagina, app = json.loads(ficha)["@graph"]
    assert pagina["name"] == app["name"] == "Caramelo" and app["softwareVersion"] == gerar.VERSAO and app["offers"]["price"] == "0"
    assert f'href="{app["downloadUrl"]}"' in inicio
    assert "Code signing policy" in inicio and 'href="assinatura/"' in inicio and "Code signing policy" in politica
    assert f"{gerar.SITE}/assinatura/" in mapa


def test_antes_de_ligar_o_dominio(app, tmp_path, monkeypatch):
    """Sem CNAME, para o GitHub não mandar ninguém a um endereço que ainda não abre; e fora dos buscadores."""
    monkeypatch.setattr(gerar, "DOMINIO_LIGADO", False)
    monkeypatch.setattr(gerar, "versao", lambda publicar: VERSAO)
    d = tmp_path / "docs"
    gerar.gerar(d, True)
    assert not (d / "CNAME").exists()
    assert all("noindex" in f.read_text("utf-8") for f in d.rglob("*.html"))
    assert 'href="/caramelo/estilo.css' in (d / "404.html").read_text("utf-8")


def test_nada_de_fora(site):
    for f in site.rglob("*.html"):
        t = f.read_text("utf-8")
        assert gerar.CSP in t
        assert not re.findall(r'<(?:script|img|source|link)[^>]*(?:src|srcset|href)="https?:[^"]+', re.sub(r'<link rel="(?:canonical|alternate)"[^>]*>', "", t)), f
    assert "http" not in (site / "estilo.css").read_text("utf-8")


@pytest.mark.parametrize("antes, depois, aviso", [
    ('href="ajuda/#alerta"', 'href="ajuda/#nada"', "não existe o trecho"), ('href="novidades/"', 'href="novidade/"', "não existe novidade/"),
    (' alt="O Caramelo', ' data-x="O Caramelo', "sem texto alternativo"), ("<h3>Páginas", "<h1>Páginas", "títulos"),
    ('src="site.js', 'src="https://exemplo.com/a.js', "carrega ou aponta"), ("<main ", '<main style="color:red" ', "bloqueia")])
def test_conferencia_acha_o_erro(site, antes, depois, aviso):
    f = site / "index.html"
    t = f.read_text("utf-8")
    assert antes in t
    f.write_text(t.replace(antes, depois, 1), "utf-8")
    assert any(aviso in e for e in gerar.conferir(site))


def test_falha_nao_troca_o_site(site, monkeypatch):
    antes = {f: f.read_bytes() for f in site.rglob("*") if f.is_file()}
    monkeypatch.setattr(gerar, "conferir", lambda d: ["algo errado"])
    with pytest.raises(gerar.Parar):
        gerar.gerar(site, True)
    monkeypatch.setattr(gerar, "EMAIL", "")
    with pytest.raises(gerar.Parar, match="e-mail"):
        gerar.gerar(site, True)
    assert antes == {f: f.read_bytes() for f in site.rglob("*") if f.is_file()}


def test_nao_apaga_pasta_que_nao_e_o_site(app, tmp_path, monkeypatch):
    monkeypatch.setattr(gerar, "versao", lambda publicar: VERSAO)
    d = tmp_path / "docs"
    d.mkdir()
    (d / "meu.txt").write_text("importante")
    with pytest.raises(gerar.Parar, match="não parece ser o site"):
        gerar.gerar(d, False)
    assert (d / "meu.txt").read_text() == "importante"


def test_letras_abrem(site, app):
    from PySide6.QtGui import QFontDatabase
    for f in (site / "letras").glob("*.woff"):
        n = QFontDatabase.addApplicationFont(str(f))
        assert n < 0 or QFontDatabase.applicationFontFamilies(n)  # nem todo Qt lê WOFF; o tamanho e as tabelas são conferidos abaixo
        import struct
        import zlib
        b = f.read_bytes()
        assert struct.unpack(">I", b[8:12])[0] == len(b)
        for i in range(struct.unpack(">H", b[12:14])[0]):
            _, ini, z, tam, _ = struct.unpack(">4sIIII", b[44 + 20 * i:64 + 20 * i])
            assert len(b[ini:ini + z] if z == tam else zlib.decompress(b[ini:ini + z])) == tam


def test_textos_sao_os_aprovados(site):
    """Cada frase das páginas está em TEXTOS.md."""
    junto = lambda s: re.sub(r"[^\w]", "", s).lower()  # noqa: E731
    doc = (RAIZ / "site" / "TEXTOS.md").read_text("utf-8").split("\n## Notas")[0]
    for a, b in (("{1.1.0}", gerar.VERSAO), ("{55 MB}", "55 MB"), ("{244 MB}", "244 MB"), ("{e-mail do projeto}", "projeto@exemplo.com"), ("{código}", VERSAO["soma"])):
        doc = doc.replace(a, b)
    doc = junto(re.sub(r"\d+\. (?=\*\*)", "", doc))
    faltam = []
    for f in (site / ("404.html" if c is None else f"{c}index.html") for c in gerar.PAGINAS.values()):
        t = html.unescape(re.search(r"<main.*?</main>", f.read_text("utf-8"), re.S)[0])
        if f.parent.name == "novidades":
            t = t.split('<div class="corpo">')[0]
        faltam += [b.strip() for b in re.split(r"</?(?:p|h1|h2|h3|h4|li|td|th|button|summary|br|span|div|section|legend|label|ul|code)\b[^>]*>", t)
                   if len(junto(re.sub(r"<[^>]+>", "", b))) > 3 and junto(re.sub(r"<[^>]+>", "", b)) not in doc]
    assert [x for x in faltam if "Cor do marca-texto" not in x] == []


def test_marca_texto_e_nao_grifo(site):
    """Palavra escolhida pelo dono: o site diz marca-texto."""
    for f in site.rglob("*.html"):
        t = re.sub(r"<svg.*?</svg>", "", f.read_text("utf-8"), flags=re.S)
        visivel = re.sub(r"<[^>]+>", " ", t) + " ".join(re.findall(r'(?:alt|content|title|aria-label)="([^"]*)"', t))
        assert not re.search(r"grif", visivel, re.I), f


# ---------------------------------------------------------------- idiomas
def test_cada_pagina_aponta_para_as_irmas(site):
    """O buscador só aceita a ligação entre idiomas se ela for de mão dupla e incluir a própria página."""
    mapa = (site / "sitemap.xml").read_text("utf-8")
    for nome in (n for n, c in gerar.PAGINAS.items() if c is not None):
        existem = {i: c for i, c in gerar.CAMINHOS.items() if nome in c}
        esperado = {gerar.LINGUA[i]: f"{gerar.SITE}/{c[nome]}" for i, c in existem.items()}
        if len(existem) > 1:
            esperado["x-default"] = esperado["en"]
        for i, c in existem.items():
            t = (site / c[nome] / "index.html").read_text("utf-8")
            assert dict(re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', t)) == (esperado if len(existem) > 1 else {})
            assert f'<html lang="{gerar.LINGUA[i]}">' in t and f'<link rel="canonical" href="{esperado[gerar.LINGUA[i]]}">' in t and f"<loc>{esperado[gerar.LINGUA[i]]}</loc>" in mapa
            assert re.findall(r'aria-current="true">([^<]+)<', t) == [gerar.NOMES[i]] and "{{" not in t


GUIAS = ("anonimizar", "escaneado", "juntar", "marcar", "formulario", "espaco")


@pytest.mark.parametrize("i", ("pt", "en", "es", "fr"))
def test_guias_em_todos_os_idiomas(site, i):
    """Cada guia existe no idioma, é alcançado pela página inicial e pela lista, e mostra o app naquele idioma."""
    c = gerar.CAMINHOS[i]
    ler = lambda nome: (site / c[nome] / "index.html").read_text("utf-8")  # noqa: E731
    leva = lambda de, para: (site / c[para]).resolve() in {(site / c[de] / h).resolve() for h in re.findall(r'href="([^"#?:]*)"', ler(de))}  # noqa: E731
    assert leva("inicio", "guias")
    for g in GUIAS:
        t = ler(g)
        assert leva("inicio", g) and leva("guias", g) and "<!--" not in t, g
        fotos = re.findall(r'(?:src|srcset)="(?:\.\./)+(imagens/guia_[^?"]+)', t)
        assert len(fotos) >= 4 and all((site / f).is_file() for f in fotos), g
        assert all(f.endswith(("clara.webp", "escura.webp") if i == "pt" else f"_{i}.webp") for f in fotos), (g, fotos)
        # a ordem combinada com o dono: motivo, exemplo, passo a passo; o botão de baixar fica só no fim
        ordem = [t.index(x) for x in ("<h1>", "guia__exemplo", 'id="passos"', 'id="limites"', 'id="perguntas"', 'id="baixar"')]
        assert ordem == sorted(ordem), g
        assert t.count("botao--grande so-computador") == 1, g
    exemplo = {"pt": "Joana Exemplo", "en": "Jane Sample", "es": "Juana Ejemplo", "fr": "Jeanne Exemple"}[i]
    assert f"{exemplo}</span>" in ler("anonimizar") and 'tarja--vazia" aria-hidden="true"></span>' in ler("anonimizar")  # coberto tem o nome; anonimizado, não


@pytest.mark.parametrize("i", ("pt", "en", "es", "fr"))
def test_lista_de_idiomas_fica_na_mesma_pagina(site, i):
    """Trocar o idioma leva à mesma página no outro idioma, em todas as páginas."""
    caminhos = {o: {n: c for n, c in p.items() if n != "404"} for o, p in gerar.CAMINHOS.items()}  # a de erro é uma só, com os quatro idiomas
    assert all(set(p) == set(caminhos["pt"]) for p in caminhos.values())
    for nome, c in caminhos[i].items():
        lista = re.search(r'<details class="idiomas">.*?</details>', (site / c / "index.html").read_text("utf-8"), re.S)[0]
        destinos = {(site / c / h).resolve() for h in re.findall(r'href="([^"]*)"', lista)}
        assert {(site / caminhos[o][nome]).resolve() for o in caminhos if o != i} <= destinos, nome


def test_traducoes_do_site_completas(site):
    """Toda frase traduzida é usada, e não sobra português nas páginas dos outros idiomas."""
    usadas = set()
    class Olho(dict):
        def get(self, k, padrao=None):
            usadas.add(k)
            return super().get(k, padrao)
    ler = gerar.ler_idioma
    for i in ("en", "es", "fr"):
        usadas.clear()
        with pytest.MonkeyPatch.context() as m:
            m.setattr(gerar, "ler_idioma", lambda x: Olho(ler(x)))
            fixos = gerar.valores(True)
            for nome in gerar.CAMINHOS[i]:
                gerar.pagina(site, nome, fixos, True, i)
        assert set(ler(i)) == usadas, i
        for k, v in ler(i).items():
            assert sorted(re.findall(r"\{\{\w+\}\}|</?\w+", k)) == sorted(re.findall(r"\{\{\w+\}\}|</?\w+", v)), k
        for nome, c in gerar.CAMINHOS[i].items():
            t = re.sub(r'<details class="idiomas">.*?</details>', "", (site / c / "index.html").read_text("utf-8"), flags=re.S)
            assert not re.search(r"\b(?:não|você|seus|gov\.br|CPF)\b", re.sub(r"<[^>]+>", " ", t)), (i, nome)


def test_frase_sem_traducao_para_tudo(site, monkeypatch):
    ler = gerar.ler_idioma
    monkeypatch.setattr(gerar, "ler_idioma", lambda i: {k: v for k, v in ler(i).items() if k != "Baixar para Windows"})
    with pytest.raises(gerar.Parar, match="Baixar para Windows"):
        gerar.pagina(site, "inicio", gerar.valores(True), True, "en")


def test_nome_do_logo_traduzido(site):
    """Só o leitor de tela lê esse nome: em português, ninguém perceberia olhando a página."""
    for c, nome in (("", "Caramelo, início"), ("en", "Caramelo, home"), ("es", "Caramelo, inicio"), ("fr", "Caramelo, accueil")):
        assert f'aria-label="{nome}"' in (site / c / "index.html").read_text("utf-8")


def test_novidades_iguais_em_todos_os_idiomas():
    formato = lambda t: [(x[:8] if x.startswith("## ") else "-") for x in t.splitlines() if x.startswith(("## ", "- "))]  # noqa: E731
    pt = formato((RAIZ / "NOVIDADES.md").read_text("utf-8"))
    for i in ("en", "es", "fr"):
        assert formato((RAIZ / "novidades" / f"{i}.md").read_text("utf-8")) == pt, i


def test_nao_publica_os_idiomas_antes_do_app(monkeypatch):
    monkeypatch.setattr(gerar, "VERSAO", "1.2.0")
    with pytest.raises(gerar.Parar, match="1.3.0"):
        gerar.versao(True)


def test_aviso_ao_bing(site, tmp_path, monkeypatch):
    """A chave vai para o site e só as páginas que mudaram entram no aviso, depois de chegarem ao ar."""
    import avisar
    k = gerar.CHAVE_INDEXNOW
    monkeypatch.setattr(avisar, "DOCS", site)
    assert avisar.SITE == gerar.SITE and avisar.chave() == k
    assert len(avisar.todas()) == 48 and all((site / e.removeprefix(gerar.SITE + "/") / "index.html").is_file() for e in avisar.todas())
    mudou = ["docs/index.html", "docs/en/help/index.html", "docs/404.html", "docs/estilo.css", "docs/sitemap.xml"]
    assert avisar.escolher(mudou, k) == [f"{gerar.SITE}/", f"{gerar.SITE}/en/help/"]
    assert avisar.escolher(["docs/estilo.css"], k) == []
    assert avisar.escolher([f"docs/{k}.txt"], k) == avisar.todas()
    assert avisar.mudados("0" * 40) is None and avisar.mudados("HEAD") == []

    ar, enviados = {}, []
    monkeypatch.setattr(avisar, "baixar", lambda e: ar.get(e, (404, b"")))
    monkeypatch.setattr(avisar, "ESPERA", 0)
    monkeypatch.setattr(avisar, "avisar", lambda e, k: enviados.append(e) or (202, ""))
    monkeypatch.setattr(avisar, "mudados", lambda desde: ["docs/index.html", "docs/ajuda/index.html", "docs/apagada/index.html"])
    with pytest.raises(SystemExit):  # sem a chave no ar, o Bing recusaria
        avisar.principal(["x"])
    assert not enviados
    ar[f"{gerar.SITE}/{k}.txt"] = 200, k.encode()
    ar[f"{gerar.SITE}/"] = 200, (site / "index.html").read_bytes()
    ar[f"{gerar.SITE}/ajuda/"] = 200, b"antiga"
    with pytest.raises(SystemExit):  # a página atrasada fica de fora, e a execução falha para alguém ver
        avisar.principal(["x"])
    assert enviados == [[f"{gerar.SITE}/", f"{gerar.SITE}/apagada/"]]
    ar[f"{gerar.SITE}/ajuda/"] = 200, (site / "ajuda" / "index.html").read_bytes()
    avisar.principal(["x"])
    assert enviados[1] == [f"{gerar.SITE}/", f"{gerar.SITE}/ajuda/", f"{gerar.SITE}/apagada/"]
