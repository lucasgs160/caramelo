"""Funções extras: a janela do app e as caixas do instalador. Os arquivos vêm de um servidor local, e nada é instalado no Windows."""
import hashlib
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "empacotar"))
import gerar  # noqa: E402
from editor import baixar, extras, idioma, recorte  # noqa: E402
from test_instalador import EXIGIR, ISCC, instalar, programa, ver  # noqa: E402
from test_recorte import ate, cena  # noqa: E402

app = QApplication.instance() or QApplication([])
FUNDO, ELEMENTO, FORMATOS = extras.EXTRAS
DADOS = {recorte.FUNDO: b"F" * 1_500_000, recorte.OLHO: b"O" * 900_000, recorte.MAO: b"M" * 600_000, recorte.PACOTE: b"P" * 700_000}
MODELOS = {n: b for n, b in DADOS.items() if n != recorte.PACOTE}
PRONTA = b"D" * 300_000  # o que sai de dentro do pacote no primeiro uso
ARQUIVOS = {n: (len(b), hashlib.sha256(b).hexdigest()) for n, b in DADOS.items()}


@pytest.fixture(scope="module")
def servidor():
    s = type("S", (), {"pedidos": [], "modo": {}})()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            n = self.path.rsplit("/", 1)[1]
            s.pedidos.append(n)
            modo, b = s.modo.get(n), DADOS[n]
            if modo == "404":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            try:
                self.wfile.write(b[:1000] if modo == "cai" else b[:-1] + b"X" if modo == "errado" else b)
            except OSError:
                pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    s.origem = f"http://127.0.0.1:{srv.server_port}/"
    yield s
    srv.shutdown()


@pytest.fixture
def site(servidor):
    servidor.pedidos.clear()
    servidor.modo.clear()
    return servidor


# ---------------------------------------------------------------- a janela
@pytest.fixture
def pastas(site, monkeypatch, tmp_path):
    p = tmp_path / "pessoa", tmp_path / "programa"
    monkeypatch.setattr(extras, "TEM_FORMATOS", True)
    monkeypatch.setattr(recorte, "PASTAS", p)
    monkeypatch.setattr(recorte, "ARQUIVOS", ARQUIVOS)
    monkeypatch.setattr(recorte, "ORIGEM", site.origem)
    monkeypatch.setattr(recorte, "OUTRAS_ORIGENS", {})
    monkeypatch.setattr(recorte, "DEPOIS", {recorte.PACOTE: (recorte.DLL, len(PRONTA))})
    return p


def por(pasta, *nomes):
    pasta.mkdir(exist_ok=True)
    for n in nomes:
        (pasta / n).write_bytes(DADOS[n])


def janela():
    d = extras.DialogoExtras()
    d.setAttribute(Qt.WA_DontShowOnScreen)
    d.show()
    return d


def responder(monkeypatch, texto):
    falas = []

    def exec_(m):
        falas.append(m.text() + m.informativeText())
        next(b for b in m.buttons() if b.text() == texto).click()
    monkeypatch.setattr(QMessageBox, "exec", exec_)
    return falas


def test_baixar_pela_janela(site, pastas):
    d = janela()
    (_, sit, b), (_, sit2, b2), _ = d.linhas
    assert sit.text() == sit2.text() == "Não instalado" and b.text().startswith("Baixar") and not site.pedidos
    b2.click()  # volta quando o download termina
    assert set(site.pedidos) == {recorte.OLHO, recorte.MAO} and sit2.text().startswith("Instalado") and b2.text() == "Remover"
    assert sit.text() == "Não instalado" and ver_bytes(pastas[0]) == {n: DADOS[n] for n in (recorte.OLHO, recorte.MAO)}


def ver_bytes(p):
    return {f.name: f.read_bytes() for f in p.iterdir()} if p.exists() else {}


def test_so_baixa_a_parte_que_falta(site, pastas):
    por(pastas[0], recorte.OLHO)
    d = janela()
    assert d.linhas[1][1].text() == "Não instalado"
    d.linhas[1][2].click()
    assert site.pedidos == [recorte.MAO] and not extras.faltam(ELEMENTO)


def test_o_do_instalador_completo_conta_como_instalado(pastas):
    por(pastas[1], recorte.FUNDO)
    assert janela().linhas[0][1].text().startswith("Instalado") and recorte.ler_modelo(recorte.FUNDO) == DADOS[recorte.FUNDO]


def test_modelo_trocado_em_uma_pasta_nao_esconde_o_bom_da_outra(pastas):
    por(pastas[1], recorte.FUNDO)
    pastas[0].mkdir()
    (pastas[0] / recorte.FUNDO).write_bytes(b"X" * len(DADOS[recorte.FUNDO]))
    assert recorte.ler_modelo(recorte.FUNDO) == DADOS[recorte.FUNDO]


def test_remover_tira_das_duas_pastas_e_so_o_escolhido(pastas, monkeypatch):
    for p in pastas:
        por(p, *DADOS)
    d = janela()
    responder(monkeypatch, "Cancelar")
    d.linhas[0][2].click()
    assert all(ver_bytes(p) == DADOS for p in pastas)
    falas = responder(monkeypatch, "Remover")
    recorte._sessoes[recorte.FUNDO] = object()  # carregado na memória
    d.linhas[0][2].click()
    assert FUNDO.nome in falas[0] and not recorte._sessoes
    assert all(set(ver_bytes(p)) == set(DADOS) - {recorte.FUNDO} for p in pastas)
    assert d.linhas[0][1].text() == "Não instalado" and d.linhas[1][2].text() == "Remover"


def test_o_que_sai_do_pacote_conta_como_instalado(site, pastas, monkeypatch):
    d = janela()
    vistos = []
    _exec = baixar.DialogoModelo.exec
    monkeypatch.setattr(baixar.DialogoModelo, "exec", lambda x: vistos.append(x.findChildren(QLabel)[0].text()) or _exec(x))
    d.linhas[2][2].click()
    assert site.pedidos == [recorte.PACOTE] and "O seu PDF não sai do computador." in vistos[0] and not extras.faltam(FORMATOS)
    (pastas[0] / recorte.PACOTE).unlink()
    (pastas[0] / recorte.DLL).write_bytes(PRONTA)  # como fica depois da primeira conversão
    assert not extras.faltam(FORMATOS) and extras.ocupa(FORMATOS) == round(len(PRONTA) / 1e6)
    responder(monkeypatch, "Remover")
    d.linhas[2][2].click()
    assert not ver_bytes(pastas[0]) and extras.faltam(FORMATOS) == [recorte.PACOTE]


def test_cada_arquivo_vem_do_seu_endereco():
    assert recorte.endereco(recorte.FUNDO).startswith("https://github.com/danielgatis/rembg/") and recorte.endereco(recorte.PACOTE).startswith("https://github.com/ArtifexSoftware/ghostpdl-downloads/")


@pytest.mark.so_windows
def test_arquivo_preso_avisa_e_continua_instalado(pastas, monkeypatch):
    por(pastas[0], *DADOS)
    responder(monkeypatch, "Remover")
    d = janela()
    with open(pastas[0] / recorte.FUNDO, "rb"):  # o Windows não deixa apagar
        d.linhas[0][2].click()
    assert d.recado.isVisible() and "remover" in d.recado.text() and d.linhas[0][2].text() == "Remover"


def test_depois_de_remover_a_funcao_oferece_baixar(pastas, monkeypatch):
    from editor.imagem import EditorImagem
    por(pastas[0], *DADOS)
    extras.remover(FUNDO)
    pediu = []
    monkeypatch.setattr(EditorImagem, "_baixar", lambda s, nomes: pediu.append(nomes))
    d = EditorImagem(cena())
    d.tirar_fundo()
    ate(lambda: pediu)
    assert pediu == [[recorte.FUNDO]]
    d.reject()


def test_falha_no_download_deixa_como_estava(site, pastas, monkeypatch):
    site.modo[recorte.FUNDO] = "404"
    vistos = []

    def exec_(d):
        ate(lambda: d.b_ir.isEnabled())
        vistos.append(d.recado.text())
        d.reject()
    monkeypatch.setattr(baixar.DialogoModelo, "exec", exec_)
    d = janela()
    d.linhas[0][2].click()
    assert "internet" in vistos[0] and d.linhas[0][1].text() == "Não instalado" and not ver_bytes(pastas[0])


def test_so_com_o_teclado_e_com_nome_para_leitor_de_tela(pastas):
    por(pastas[0], recorte.FUNDO)
    d = janela()
    b1, b2, b3 = (b for *_, b in d.linhas)
    b1.setFocus()
    QTest.keyClick(d, Qt.Key_Tab)
    assert d.focusWidget() is b2
    QTest.keyClick(d, Qt.Key_Tab)
    assert d.focusWidget() is b3
    QTest.keyClick(d, Qt.Key_Tab)
    assert d.focusWidget() is d.b_fechar
    assert FUNDO.nome in b1.accessibleName() and ELEMENTO.nome in b2.accessibleName()


CABE = """
from editor.extras import DialogoExtras
from PySide6.QtWidgets import QMenu
m = QMenu(); j._menu_casa(m); nomes = [a.text() for a in m.actions()]
d = DialogoExtras(j); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); esperar(100)
print(nomes[-2] == d.windowTitle() + "…", d.width() <= 683, [x.text() for x in (*d.findChildren(QLabel), *d.findChildren(QAbstractButton)) if x.isVisibleTo(d) and x.text()
      and (x.height() < x.heightForWidth(x.width()) if isinstance(x, QLabel) else x.width() < x.sizeHint().width())])
d.close(); j.close()
"""


@pytest.mark.parametrize("i", idioma.NOMES)
def test_no_menu_e_sem_texto_cortado(i, tmp_path):
    from test_idiomas import JANELA, em
    assert em(i, JANELA.replace("PASTA", repr(str(tmp_path))) + CABE, tmp_path) == "True True []"


# ---------------------------------------------------------------- o instalador
def test_a_lista_do_instalador_e_a_do_app(tmp_path):
    f = tmp_path / "lista.iss"
    gerar.lista_de_extras(f)
    t = f.read_text("utf-8-sig")
    for e in extras.EXTRAS:
        assert f"Result := '{e.chave}'" in t
        for n in e.arquivos:
            tam, soma = recorte.ARQUIVOS[n]
            assert f"Nome := '{n}'; Tamanho := {tam}; Soma := '{soma}'" in t and f'Source: "{{tmp}}\\{n}"' in t
    assert all(f"Result := '{recorte.endereco(n)}'" in t for n in recorte.ARQUIVOS) and f"Nome := '{recorte.DLL}'; Tamanho := {recorte.DLL_TAMANHO}" in t and all(t.count(f"\n{i}.Extra") == len(extras.EXTRAS) for i in idioma.NOMES)
    nomes = [x.partition("=")[2] for x in t.splitlines() if ".Extra" in x.partition("=")[0]]
    assert len(set(nomes)) == len(nomes), "nome sem tradução"


@pytest.fixture(scope="module")
def brinquedo(tmp_path_factory, servidor):
    if not ISCC and not EXIGIR:
        pytest.skip("sem o Inno Setup")
    d = tmp_path_factory.mktemp("extras")
    novo = programa(d / "novo", "nova")
    gerar.lista_de_extras(d / "lista.iss", ARQUIVOS, servidor.origem)
    r = subprocess.run([str(ISCC), "/Qp", f"/DNovo={novo}", f"/DListaDeExtras={d / 'lista.iss'}", f"/O{d}", str(RAIZ / "testes" / "troca_teste.iss")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return d / "troca.exe"


PROGRAMA = {"Caramelo.exe": "nova", "_internal/base.dll": "nova", "licencas/a.txt": "nova"}


def por_dentro(brinquedo, tmp_path, *args):
    pasta = tmp_path / "pessoa"
    assert instalar(brinquedo, tmp_path / "app", f"/PASTA={pasta}", *args) == 0
    assert {k: v for k, v in ver(tmp_path / "app").items() if not k.startswith("modelos/")} == PROGRAMA
    return ver_bytes(pasta)


def test_sem_escolher_nada_e_baixado(brinquedo, site, tmp_path):
    assert por_dentro(brinquedo, tmp_path) == {} and not site.pedidos


def test_o_instalador_baixa_o_escolhido(brinquedo, site, tmp_path):
    assert por_dentro(brinquedo, tmp_path, "/EXTRAS=elemento") == {n: DADOS[n] for n in ELEMENTO.arquivos}
    assert set(site.pedidos) == set(ELEMENTO.arquivos)
    site.pedidos.clear()
    assert por_dentro(brinquedo, tmp_path, "/EXTRAS=fundo,elemento") == MODELOS
    assert site.pedidos == [recorte.FUNDO]  # o que já estava lá não vem de novo


@pytest.mark.parametrize("modo", ("404", "cai", "errado"))
def test_falha_no_extra_nao_impede_a_instalacao(brinquedo, site, tmp_path, modo):
    site.modo[recorte.FUNDO] = modo
    assert por_dentro(brinquedo, tmp_path, "/EXTRAS=fundo,elemento") == {n: DADOS[n] for n in ELEMENTO.arquivos}


def test_quem_tem_o_completo_nao_baixa_de_novo(brinquedo, site, tmp_path):
    (tmp_path / "app").mkdir()
    por(tmp_path / "app" / "modelos", *DADOS)
    assert por_dentro(brinquedo, tmp_path, "/EXTRAS=fundo,elemento") == {} and not site.pedidos
    assert ver_bytes(tmp_path / "app" / "modelos") == DADOS


def test_quem_ja_converteu_nao_baixa_o_pacote_de_novo(brinquedo, site, tmp_path):
    (tmp_path / "pessoa").mkdir()
    with open(tmp_path / "pessoa" / recorte.DLL, "wb") as f:
        f.truncate(recorte.DLL_TAMANHO)
    assert set(por_dentro(brinquedo, tmp_path, "/EXTRAS=formatos")) == {recorte.DLL} and not site.pedidos


def test_modelo_estragado_e_trocado_pelo_bom(brinquedo, site, tmp_path):
    (tmp_path / "pessoa").mkdir()
    (tmp_path / "pessoa" / recorte.FUNDO).write_bytes(b"pela metade")
    assert por_dentro(brinquedo, tmp_path, "/EXTRAS=fundo") == {recorte.FUNDO: DADOS[recorte.FUNDO]}
