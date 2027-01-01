"""O botão direito no Explorador: os itens que o instalador registra, a chegada dos arquivos e a janela de juntar."""
import ctypes, json, os, re, subprocess, sys, time
from pathlib import Path

import pymupdf, pytest
from PIL import Image
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMenu, QMessageBox
from editor import __main__ as entrada, imagem, janela as jan, janela_arquivos as ja, juntar, local, pedidos, tema
from editor.pdfio import SenhaNecessaria
from editor.sessao import Sessao
from test_instalador import ISCC
from test_lados import pdf
from test_tela import ate, esperar

RAIZ = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- argumentos
@pytest.mark.skipif(sys.platform != "win32", reason="só do Windows")
def test_argumentos():
    d = lambda *a: pedidos.dos_argumentos(list(a))
    assert d("C:/a b.pdf", "n.txt", "C:/B.PDF") == ["C:\\a b.pdf", "C:\\B.PDF"] and d() == []
    assert d("--fazer", "juntar", "C:/x/foto 1.JPG") == ["fazer\tjuntar\tC:\\x\\foto 1.JPG"] and d("--fazer", "compactar", "C:/x.pdf") == ["fazer\tcompactar\tC:\\x.pdf"]
    # ação que não existe, arquivo que ela não aceita, pedido incompleto ou com sobra: nada é feito
    for ruim in (("apagar", "C:/x.pdf"), ("compactar", "C:/x.png"), ("juntar", "C:/x.exe"), ("juntar",), (), ("juntar", "C:/a.pdf", "C:/b.pdf")): assert d("--fazer", *ruim) == []


def test_separar_o_recado(monkeypatch):
    monkeypatch.setattr(pedidos, "WINDOWS", True)  # o do Linux está em test_linux.py
    assert pedidos.separar("C:\\a.pdf") == ("", "C:\\a.pdf") and pedidos.separar("mostrar") == ("", "mostrar") and pedidos.separar("fazer\tjuntar\tC:\\a.pdf") == ("juntar", "C:\\a.pdf")
    for ruim in ("fazer\tapagar\tC:\\a.pdf", "fazer\tjuntar", "fazer\tjuntar\tC:\\a.exe", "x\tjuntar\tC:\\a.pdf", "a\tb\tc\td"): assert pedidos.separar(ruim) == ("", "")


def test_quebra_de_linha_unicode_no_nome():
    """O Windows aceita U+2028 e U+0085 em nomes. O recado só pode ser separado por \\n."""
    r = pedidos.dos_argumentos(["--fazer", "juntar", "C:/a\u2028b\x85c.pdf"]); certo = str(Path("C:/a\u2028b\x85c.pdf").resolve()); assert [pedidos.separar(x) for x in "\n".join(r * 2).split("\n")] == [("juntar", certo)] * 2
    assert "splitlines()" not in Path(entrada.__file__).read_text("utf-8")


def test_extensoes_iguais_as_do_app(): assert set(pedidos.IMAGENS) == set(re.findall(r"\*(\.\w+)", imagem.FILTRO))


# ---------------------------------------------------------------- instalador
@pytest.fixture(scope="module")
def registro(tmp_path_factory):
    """As linhas de [Registry], já com as macros resolvidas. Nada é registrado no Windows."""
    if not ISCC: pytest.skip("sem o Inno Setup")
    d = tmp_path_factory.mktemp("menu"); f = d / "menu_teste.iss"; e = RAIZ / "empacotar"
    f.write_text(f'[Setup]\nAppName=x\nAppVersion=1\nDefaultDirName={{tmp}}\\x\nUninstallable=no\nPrivilegesRequired=lowest\n#include "{e / "idiomas.iss"}"\n[Registry]\n#include "{e / "menu.iss"}"\n#expr SaveToFile("{d / "pronto.iss"}")\n', "utf-8-sig")
    r = subprocess.run([str(ISCC), "/Qp", f"/O{d}", "/Fmenu", str(f)], capture_output=True, text=True, timeout=100); assert r.returncode == 0, r.stdout + r.stderr
    itens = []
    for l in (d / "pronto.iss").read_text("utf-8-sig").splitlines():
        if l.startswith("Root:"):
            c = {k: v[1:-1].replace('""', '"') if v[:1] == '"' else v for k, v in re.findall(r'(\w+): ((?:"(?:[^"]|"")*")|[^;]+)', l)}; itens.append(c)
    return itens


@pytest.mark.so_windows
def test_itens_do_menu(registro):
    tipo = "Software\\Classes\\SystemFileAssociations\\"; assert all(x["Root"] == "HKA" and x["Subkey"].startswith(tipo) for x in registro)
    comandos = {x["Subkey"][len(tipo):].removesuffix("\\command"): x["ValueData"] for x in registro if x["Subkey"].endswith("\\command")}
    acoes = {}
    for chave, c in comandos.items():
        exe, acao = re.fullmatch(r'"\{app\}\\([\w\\]+\.exe)" --fazer (\w+) "%1"', c).groups(); assert exe == "_internal\\CarameloMenu.exe"; ext = chave.split("\\")[0]; assert pedidos.serve(acao, "C:\\x" + ext); acoes.setdefault(ext, []).append(acao)
    assert acoes == {".pdf": list(pedidos.ACOES), **{x: ["juntar"] for x in pedidos.IMAGENS}}
    valor = lambda sub, nome: [x.get("ValueData") for x in registro if x["Subkey"] == tipo + sub and x.get("ValueName") == nome]
    for sub in (".pdf\\shell\\Caramelo", *(x + "\\shell\\CarameloJuntar" for x in pedidos.IMAGENS)): assert valor(sub, "MultiSelectModel") == ["Player"] and valor(sub, "NeverDefault") == [""]
    for ext in (".pdf", *pedidos.IMAGENS): assert len({x["Subkey"][len(tipo):].split("\\")[2] for x in registro if x["Subkey"].startswith(tipo + ext + "\\shell\\")}) == 1  # um item só por arquivo
    assert valor(".pdf\\shell\\Caramelo", "SubCommands") == [""] and valor(".pdf\\shell\\Caramelo", "NeverDefault") == [""]


def test_itens_do_menu_saem_com_o_programa(registro):
    """Cada chave é criada dentro de uma que a desinstalação apaga inteira. As do Windows só saem se ficarem vazias."""
    saem = [x["Subkey"] for x in registro if "uninsdeletekey" in x.get("Flags", "").split()]
    for x in registro:
        if "ValueType" in x: assert any(x["Subkey"] == s or x["Subkey"].startswith(s + "\\") for s in saem), x
        else: assert x["Flags"] == "uninsdeletekeyifempty" and re.search(r"SystemFileAssociations\\\.\w+(\\shell)?$", x["Subkey"])
    assert all(re.search(r"\\shell\\Caramelo(Juntar)?$", s) for s in saem) and all(x["Flags"].split() == ["deletekey", "uninsdeletekey"] for x in registro if x["Subkey"] in saem and "deletekey" in x.get("Flags", ""))


def test_textos_do_menu_nos_quatro_idiomas(registro):
    t = (RAIZ / "empacotar" / "idiomas.iss").read_text("utf-8-sig"); usados = {m for x in registro for m in re.findall(r"\{cm:(\w+)\}", x.get("ValueData", ""))}; assert len(usados) == 7
    for m in usados:
        for l in ("pt", "en", "es", "fr"): assert len(re.findall(rf"(?m)^{l}\.{m}=\S", t)) == 1, (l, m)


def test_menu_esta_no_instalador(): assert '#include "menu.iss"' in (RAIZ / "empacotar" / "caramelo.iss").read_text("utf-8-sig").split("[Registry]")[1].split("[Run]")[0]


# ---------------------------------------------------------------- o ajudante que reúne os arquivos
CSC = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
FALSO = """using System; using System.IO; class F { static void Main(string[] a) { File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "chamada-" + Guid.NewGuid() + ".txt"), string.Join("|", a)); } }"""


@pytest.fixture(scope="module")
def ajudante(tmp_path_factory):
    """O de verdade, ao lado de um Caramelo de mentira que só anota como foi chamado."""
    if not CSC.exists(): pytest.skip("sem o compilador do .NET")
    sys.path.insert(0, str(RAIZ / "empacotar")); import gerar
    d = tmp_path_factory.mktemp("ajudante"); (d / "_internal").mkdir(); (d / "falso.cs").write_text(FALSO); gerar.BUILD.mkdir(exist_ok=True); gerar.menu(d / "_internal")
    r = subprocess.run([str(CSC), "/nologo", "/target:winexe", f"/out:{d / 'Caramelo.exe'}", str(d / "falso.cs")], capture_output=True, text=True); assert r.returncode == 0, r.stdout; return d


@pytest.fixture
def chamar(ajudante, tmp_path, monkeypatch):
    """Roda o ajudante uma vez por arquivo, com uma pasta temporária própria. Devolve como o Caramelo foi chamado."""
    monkeypatch.setenv("TEMP", str(tmp_path)); monkeypatch.setenv("TMP", str(tmp_path)); monkeypatch.setattr(pedidos.tempfile, "gettempdir", lambda: str(tmp_path)); [f.unlink() for f in ajudante.glob("chamada-*")]
    def ir(*arquivos, acao="juntar", espera=0.0):
        try: ps = [(subprocess.Popen([str(ajudante / "_internal" / "CarameloMenu.exe"), "--fazer", acao, a]), time.sleep(espera))[0] for a in arquivos]
        except PermissionError: pytest.skip("o Windows ou o antivírus não deixou abrir o ajudante: a reunião dos arquivos NÃO foi conferida")
        cods = [p.wait(30) for p in ps]; esperar_chamada = time.time() + 5
        while not list(ajudante.glob("chamada-*")) and not any(cods) and time.time() < esperar_chamada: time.sleep(.05)
        time.sleep(.3); return cods, [f.read_text("utf-8").split("|") for f in ajudante.glob("chamada-*")]
    return ir


def test_ajudante_abre_o_caramelo_uma_vez_so(chamar, tmp_path):
    cs = [f"C:\\pasta & cia\\ação %TEMP% {k}.pdf" for k in range(25)] + ["C:\\meio \ud83d.png"]; cods, vezes = chamar(*cs, espera=.02); assert not any(cods) and len(vezes) == 1 and vezes[0][:3] == ["--fazer", "juntar", "--lista"]
    veio = pedidos.dos_argumentos(vezes[0]); assert sorted(veio) == sorted(f"fazer\tjuntar\t{c}" for c in cs) and not list((tmp_path / "CarameloMenu").iterdir())  # a lista e as anotações saem
    assert pedidos.dos_argumentos(vezes[0]) == []


def test_ajudante_ignora_sobra_de_outra_vez(chamar, tmp_path):
    d = tmp_path / "CarameloMenu"; d.mkdir(); velho = time.time() - 3600
    for n, t in (("juntar-1.pedido", "C:\\velho.pdf"), ("lista-" + "0" * 32 + ".txt", "C:\\x.pdf")): (d / n).write_bytes(t.encode("utf-16-le")); os.utime(d / n, (velho, velho))
    _, vezes = chamar("C:\\novo.pdf"); assert pedidos.dos_argumentos(vezes[0]) == ["fazer\tjuntar\tC:\\novo.pdf"] and not list(d.iterdir())


def test_ajudante_sem_pasta_temporaria_passa_o_arquivo_direto(chamar, tmp_path):
    (tmp_path / "CarameloMenu").write_text("um arquivo no lugar da pasta"); _, vezes = chamar("C:\\a b.pdf"); assert vezes == [["--fazer", "juntar", "C:\\a b.pdf"]]


def test_ajudante_recusa_acao_estranha(chamar): cods, vezes = chamar("C:\\a.pdf", acao="..\\x"); assert cods == [2] and not vezes


@pytest.mark.so_windows
def test_lista_so_vale_a_do_ajudante(tmp_path, monkeypatch):
    """O que é lido como lista é apagado: um caminho qualquer não pode servir."""
    monkeypatch.setattr(pedidos.tempfile, "gettempdir", lambda: str(tmp_path)); d = tmp_path / "CarameloMenu"; d.mkdir(); certo = "lista-" + "a" * 32 + ".txt"
    for f in (tmp_path / certo, d / "outra.txt", d / "lista-1.txt"): f.write_bytes("C:\\a.pdf".encode("utf-16-le")); assert pedidos.dos_argumentos(["--fazer", "juntar", "--lista", str(f)]) == [] and f.exists()
    (d / certo).write_bytes("C:\\a.pdf\nC:\\b.exe\n".encode("utf-16-le")); assert pedidos.dos_argumentos(["--fazer", "juntar", "--lista", str(d / certo)]) == ["fazer\tjuntar\tC:\\a.pdf"]
    assert pedidos.dos_argumentos(["--fazer", "juntar", "--lista", str(d / certo)]) == []


@pytest.mark.so_windows
def test_lista_com_a_pasta_temporaria_abreviada(tmp_path, monkeypatch):
    """Com nome de usuário comprido, o Windows abrevia a pasta temporária (NOMECO~1), e o ajudante a escreve inteira."""
    d = tmp_path / "nome comprido de pessoa"; (d / "CarameloMenu").mkdir(parents=True); curta = ctypes.create_unicode_buffer(500); ctypes.windll.kernel32.GetShortPathNameW(str(d), curta, 500)
    if "~" not in Path(curta.value).name: pytest.skip("este disco não abrevia nomes")
    for temp, outra in ((curta.value, d), (d, curta.value)):
        monkeypatch.setattr(pedidos.tempfile, "gettempdir", lambda: str(temp)); f = Path(outra) / "CarameloMenu" / ("lista-" + "b" * 32 + ".txt"); f.write_bytes("C:\\a.pdf".encode("utf-16-le"))
        assert pedidos.dos_argumentos(["--fazer", "juntar", "--lista", str(f)]) == ["fazer\tjuntar\tC:\\a.pdf"] and not f.exists()


# ---------------------------------------------------------------- várias aberturas ao mesmo tempo
CORRIDA = """
import json, sys, time
from editor import local, pedidos
r = pedidos.dos_argumentos(sys.argv[1:])
if local.so_uma(r): sys.exit(0)
time.sleep(1.5)  # a interface carregando
from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalServer
a, s, veio = QCoreApplication([]), QLocalServer(), list(r); s.listen(local.CANAL); local.receber(s, lambda x: veio.extend(x.splitlines())); fim = time.time() + 20
while len(veio) < 12 and time.time() < fim: a.processEvents(); time.sleep(.01)
print(json.dumps(veio))
"""


def test_doze_arquivos_abrem_uma_janela_so(tmp_path):
    amb = {**os.environ, "EDITOR_PDF_DADOS": str(tmp_path)}; cs = [str(tmp_path / f"ação {k}.pdf") for k in range(12)]
    ps = [subprocess.Popen([sys.executable, "-c", CORRIDA, "--fazer", "juntar", c], cwd=RAIZ, env=amb, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for c in cs]
    saidas = [p.communicate(timeout=60) for p in ps]; assert all(p.returncode == 0 for p in ps), saidas
    veio = [json.loads(o) for o, _ in saidas if o.strip()]; assert len(veio) == 1 and sorted(veio[0]) == sorted(f"fazer\tjuntar\t{c}" for c in cs)


def test_canal_de_outra_conta_abre_janela_propria(monkeypatch):
    monkeypatch.setattr(local, "entregar", lambda a: None); t = time.time(); assert local.so_uma(["x"]) is False and time.time() - t < 1


def test_quem_nao_responde_nao_prende(monkeypatch):
    monkeypatch.setattr(local, "CANAL", f"caramelo-mudo-{os.getpid()}"); monkeypatch.setattr(local, "entregar", lambda a: False); assert local._tomar_a_vez()
    t = time.time(); assert local.so_uma(["x"], .5) is False and .4 < time.time() - t < 3


def test_nome_que_nao_e_texto_valido(app, monkeypatch):
    """O Windows aceita metade de um caractere no nome. Não pode derrubar quem envia nem quem recebe."""
    import threading
    from PySide6.QtNetwork import QLocalServer
    monkeypatch.setattr(local, "CANAL", f"caramelo-meio-{os.getpid()}"); s, veio = QLocalServer(), []; assert s.listen(local.CANAL); local.receber(s, veio.append); nome = "C:\\a\ud83d.pdf"
    t = threading.Thread(target=lambda: local.entregar([nome])); t.start(); assert ate(lambda: veio, 5); t.join(); assert veio == [nome]; s.close()


# ---------------------------------------------------------------- na janela
@pytest.fixture
def casa(app, tmp_path):
    tema.aplicar(False); w = jan.Janela(Sessao(tmp_path / "dados")); w.setAttribute(Qt.WA_DontShowOnScreen); w.resize(1000, 760); w.aplicar_tema(); w.restaurar_sessao(); w.show(); esperar(30); yield w
    if w.isVisible(): w.close()


@pytest.fixture
def feito(casa, monkeypatch):
    """Troca as funções por anotações. As janelas têm os seus próprios testes."""
    foi = []
    for n in ("_juntar_arquivos", "_compactar_arquivo", "exportar", "extrair_imagens", "salvar_formato"): monkeypatch.setattr(casa, n, lambda c, n=n: foi.append((n, c)))
    return foi


def test_reune_os_que_chegam_juntos(casa, feito):
    for n in ("b", "a", "b"): casa.pedir("juntar", f"C:\\{n}.pdf"); esperar(150)
    assert not feito and ate(lambda: feito, 3); esperar(ja.ESPERA + 100); assert feito == [("_juntar_arquivos", [Path("C:\\b.pdf"), Path("C:\\a.pdf")])]


def test_cada_acao_chama_a_sua_funcao(casa, feito):
    for a, n in (("compactar", "_compactar_arquivo"), ("imagens", "exportar"), ("extrair", "extrair_imagens"), ("formato", "salvar_formato")):
        t = time.time(); casa.pedir(a, "C:\\a.pdf"); assert ate(lambda: feito, 2) and time.time() - t < .4 and feito == [(n, Path("C:\\a.pdf"))]; feito.clear()


def test_espera_a_janela_que_esta_aberta(casa, feito):
    """Um pedido não pode abrir por cima de uma pergunta, nem se perder."""
    d = QDialog(casa); d.setModal(True); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); casa.pedir("compactar", "C:\\a.pdf"); casa.pedir("juntar", "C:\\b.pdf"); esperar(ja.ESPERA * 2 + 200); assert not feito
    d.close(); assert ate(lambda: len(feito) == 2, 5)


def test_dois_pedidos_um_depois_do_outro(casa, monkeypatch):
    foi, dentro = [], []
    def lento(c): dentro.append(c); assert len(dentro) == 1; c.stem == "a" and casa.pedir("compactar", "C:/b.pdf"); esperar(ja.ESPERA + 300); foi.append(c); dentro.clear()
    monkeypatch.setattr(casa, "_compactar_arquivo", lento); casa.pedir("compactar", "C:/a.pdf"); assert ate(lambda: len(foi) == 2, 8) and [c.name for c in foi] == ["a.pdf", "b.pdf"]


@pytest.mark.parametrize("sim", (True, False))
def test_varios_em_uma_funcao_de_um_so_perguntam_uma_vez(casa, feito, monkeypatch, sim):
    vistas = []; monkeypatch.setattr(QMessageBox, "exec", lambda m: vistas.append(m.text())); monkeypatch.setattr(QMessageBox, "clickedButton", lambda m: next(b for b in m.buttons() if b.text() == ("Continuar" if sim else "Cancelar")))
    for vez in (1, 2):
        for n in "abc": casa.pedir("compactar", f"C:/{n}.pdf")
        casa.pedir("juntar", "C:/d.pdf"); assert ate(lambda: ("_juntar_arquivos", [Path("C:/d.pdf")]) in feito, 8) and len(vistas) == vez and "3 PDFs" in vistas[0]
        assert [c.stem for n, c in feito if n == "_compactar_arquivo"] == (list("abc") if sim else []) and not casa._pedidos and not casa._aceitos; feito.clear()


def test_erro_em_um_pedido_nao_prende_os_seguintes(casa, monkeypatch):
    foi = []; monkeypatch.setattr(casa, "_compactar_arquivo", lambda c: 1 / 0); monkeypatch.setattr(casa, "exportar", foi.append); casa._pedidos = [("compactar", Path("a.pdf")), ("imagens", Path("b.pdf"))]
    with pytest.raises(ZeroDivisionError): casa._atender()
    assert ate(lambda: foi, 3) and not casa._atendendo


def test_funcoes_usam_o_arquivo_pedido_e_nao_o_da_tela(casa, tmp_path, monkeypatch):
    casa.abrir_arquivo(str(pdf(tmp_path / "tela.pdf"))); pedido = pdf(tmp_path / "pedido.pdf", 2); veio = []; monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: pytest.fail("não era para perguntar"))
    for n in ("_compactar", "_exportar", "_extrair_imagens", "_converter"): monkeypatch.setattr(casa, n, lambda a, *r, n=n: veio.append((n, a.nome, len(a.estado.pags))))
    for a in pedidos.ACOES[1:]: casa.pedir(a, pedido); n = len(veio); assert ate(lambda: len(veio) > n, 3)
    assert veio == [(n, "pedido.pdf", 2) for n in ("_compactar", "_exportar", "_extrair_imagens", "_converter")[:len(pedidos.ACOES) - 1]] and len(casa.guias) == 1 and casa.aba.nome == "tela.pdf"


def test_so_imagens_vao_para_a_janela_de_imagens(casa, tmp_path, monkeypatch):
    veio = []; monkeypatch.setattr(casa, "imagens_para_pdf", veio.append); casa._juntar_arquivos([tmp_path / "a.png", tmp_path / "b.JPG"]); assert veio == [[tmp_path / "a.png", tmp_path / "b.JPG"]]


# ---------------------------------------------------------------- a janela de juntar
def foto(c, cor=(200, 30, 30)): Image.new("RGB", (300, 200), cor).save(c); return Path(c)


def abrir(pai, *cs, senha=lambda nome, errou: None):
    d = juntar.DialogoJuntar(cs, pai.sessao.abas_dir, senha, pai); d.setAttribute(Qt.WA_DontShowOnScreen); d.show(); QApplication.setActiveWindow(d); d.lista.setFocus(); assert ate(lambda: not d.lendo, 20); return d


nomes = lambda d: [x.caminho.name for x in d.pecas()]
def acabar(d): d.b_ir.click(); assert ate(lambda: not d.montagem, 20); return d.aba
texto = lambda a: [a.acervo.docs[p.src][p.idx].get_text().split("\n")[0] for p in a.estado.pags]
@pytest.fixture
def avisos(monkeypatch): foi = []; monkeypatch.setattr(QMessageBox, "warning", lambda *a: foi.append(a[2])); return foi


def test_juntar_na_ordem_da_lista(casa, tmp_path):
    cs = [pdf(tmp_path / f"{n}.pdf", k) for n, k in (("parte 10", 1), ("parte 2", 2), ("parte 1", 1))]; antes = [c.read_bytes() for c in cs]; d = abrir(casa, *cs)
    assert nomes(d) == ["parte 1.pdf", "parte 2.pdf", "parte 10.pdf"] and d.total.text() == "3 arquivos, 4 páginas"
    d.lista.setCurrentRow(2); QTest.keyClick(d.lista, Qt.Key_Up, Qt.AltModifier); assert nomes(d) == ["parte 1.pdf", "parte 10.pdf", "parte 2.pdf"]
    a = acabar(d); assert d.result() == QDialog.Accepted and texto(a) == ["parte 1 pagina 1 palavra", "parte 10 pagina 1 palavra", "parte 2 pagina 1 palavra", "parte 2 pagina 2 palavra"]
    assert a.nome == "parte 1 (juntado).pdf" and a.caminho is None and a.sujo and a.lugar == tmp_path and [c.read_bytes() for c in cs] == antes
    casa._nova_guia(a); novo = tmp_path / "salvo.pdf"; assert casa._gravar(a, novo, None) and [p.get_text().split("\n")[0] for p in pymupdf.open(novo)] == texto(a)


def test_salvar_sugere_a_pasta_dos_originais(casa, tmp_path, monkeypatch):
    a = acabar(abrir(casa, pdf(tmp_path / "a.pdf"), pdf(tmp_path / "b.pdf"))); casa._nova_guia(a); veio = []; monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *x: (veio.append(x[2]), ("", ""))[1]); casa.salvar(); assert veio == [str(tmp_path / "a (juntado).pdf")]


def test_pdf_com_imagem_primeiro(casa, tmp_path):
    d = abrir(casa, foto(tmp_path / "a.png"), pdf(tmp_path / "b.pdf", 2)); a = acabar(d); assert len(a.estado.pags) == 3 and len(a.acervo.docs["base"][0].get_images()) == 1 and a.nome == "a (juntado).pdf" and not list(casa.sessao.abas_dir.glob("~*"))


def test_senha(casa, tmp_path):
    a, b = pdf(tmp_path / "a.pdf", 1, "x1"), pdf(tmp_path / "b.pdf", 2, "x2"); ped = []
    def senha(nome, errou): ped.append((nome, errou)); return "x1" if nome == "a.pdf" else "x2" if errou else "errada"
    d = abrir(casa, a, b, senha=senha); assert d.total.text() == "2 arquivos" and "fica sem senha" in d.nota.text() and not d.aviso.isVisibleTo(d) and d.lista.item(0).data(Qt.AccessibleTextRole) == "a.pdf, com senha"
    f = acabar(d); assert ped == [("a.pdf", False), ("b.pdf", False), ("b.pdf", True)] and len(f.estado.pags) == 3; casa._nova_guia(f); assert casa._gravar(f, tmp_path / "s.pdf", None); r = pymupdf.open(tmp_path / "s.pdf"); assert not r.needs_pass and len(r) == 3


def test_desistir_da_senha_nao_cria_nada(casa, tmp_path):
    d = abrir(casa, pdf(tmp_path / "a.pdf"), pdf(tmp_path / "b.pdf", 1, "x")); assert acabar(d) is None and d.isVisible() and nomes(d) == ["a.pdf", "b.pdf"] and d.b_ir.isEnabled() and not list(casa.sessao.abas_dir.glob("*")); d.reject()


def test_arquivo_estragado_fica_de_fora_com_aviso(casa, tmp_path):
    (tmp_path / "b.pdf").write_bytes(b"nada"); (tmp_path / "c.png").write_bytes(b"nada"); d = abrir(casa, pdf(tmp_path / "a.pdf"), tmp_path / "b.pdf", tmp_path / "c.png", tmp_path / "sumiu.pdf")
    assert nomes(d) == ["a.pdf"] and all(n in d.aviso.text() for n in ("b.pdf", "c.png", "sumiu.pdf")) and d.aviso.isVisibleTo(d) and not d.b_ir.isEnabled() and d.nota.text() == "Adicione outro arquivo para juntar."; d.reject()


def test_some_entre_a_lista_e_o_botao(casa, tmp_path, avisos):
    """Um arquivo que falta não pode passar despercebido: nada é criado."""
    d = abrir(casa, pdf(tmp_path / "a.pdf"), pdf(tmp_path / "b.pdf"), pdf(tmp_path / "c.pdf")); (tmp_path / "b.pdf").unlink(); assert acabar(d) is None and len(avisos) == 1 and "b.pdf" in avisos[0] and not list(casa.sessao.abas_dir.glob("*"))
    d.lista.setCurrentRow(1); QTest.keyClick(d.lista, Qt.Key_Delete); assert len(acabar(d).estado.pags) == 10


def test_atrasados_entram_no_lugar_certo(casa, tmp_path):
    cs = {n: pdf(tmp_path / f"{n}.pdf", 1) for n in ("1", "2", "3", "10")}; d = abrir(casa, cs["10"], cs["2"]); d.adicionar(d.faltam([cs["1"], cs["2"]])); assert ate(lambda: not d.lendo, 9) and nomes(d) == ["1.pdf", "2.pdf", "10.pdf"]
    d.lista.setCurrentRow(0); QTest.keyClick(d.lista, Qt.Key_Down, Qt.AltModifier); d.adicionar([cs["3"]]); assert ate(lambda: not d.lendo, 9) and nomes(d) == ["2.pdf", "1.pdf", "10.pdf", "3.pdf"]; d.reject()  # a ordem que a pessoa deu fica


def test_pedido_que_chega_com_a_janela_aberta_entra_nela(casa, tmp_path, monkeypatch):
    a, b, c = (pdf(tmp_path / f"{n}.pdf", 1) for n in "abc"); veio = []
    def exec_(d):
        d.setAttribute(Qt.WA_DontShowOnScreen); d.setModal(True); d.show(); assert ate(lambda: not d.lendo, 9); casa.pedir("juntar", c); casa.pedir("juntar", a); assert ate(lambda: d.lista.count() == 3, 5); esperar(200); veio.append(nomes(d)); d.reject(); return 0
    monkeypatch.setattr(juntar.DialogoJuntar, "exec", exec_); casa.pedir("juntar", b); casa.pedir("juntar", a); assert ate(lambda: veio, 8) and veio == [["a.pdf", "b.pdf", "c.pdf"]]; esperar(ja.ESPERA + 200); assert len(veio) == 1 and not casa._pedidos


def test_so_avisa_da_assinatura_se_houver_uma(casa, tmp_path):
    """Um lugar para assinar, ainda vazio, também liga a marca de assinaturas do PDF."""
    d = pymupdf.open(); p = d.new_page(); w = pymupdf.Widget(); w.field_type, w.field_name, w.rect = pymupdf.PDF_WIDGET_TYPE_SIGNATURE, "a", pymupdf.Rect(50, 50, 200, 90); p.add_widget(w); d.xref_set_key(d.pdf_catalog(), "AcroForm/SigFlags", "3"); c = tmp_path / "vazia.pdf"; d.save(str(c)); d.close()
    assert pymupdf.open(c).get_sigflags() > 0 and not juntar.ler(c).assinado; j = abrir(casa, c); j._leu(juntar.Peca(tmp_path / "x.pdf", 1, assinado=True)); assert "perde a validade" in j.nota.text(); j.reject()


def test_lista_vazia_diz_o_que_fazer(casa, tmp_path):
    d = abrir(casa, pdf(tmp_path / "a.pdf")); QTest.keyClick(d.lista, Qt.Key_Delete); assert d.nota.text() == "Adicione os arquivos que quer juntar." and d.total.text() == "" and not d.b_ir.isEnabled(); d.reject()


def test_fechando_nao_recebe_mais(casa):
    foi = []; casa.ao_fechar = lambda: foi.append(casa.isVisible()); casa._pedidos.append(("compactar", Path("a.pdf"))); casa._espera_pedidos.start(50); casa.close(); esperar(150); assert foi == [True] and casa._pedidos


def test_cancelar_no_meio(casa, tmp_path):
    d = abrir(casa, *(pdf(tmp_path / f"{n}.pdf") for n in "abcd")); mais = []; d.barra.valueChanged.connect(lambda v: v == 2 and (mais.append(d.b_mais.isEnabled()), QTimer.singleShot(0, d.reject)))
    d.b_ir.click(); assert ate(lambda: mais, 5); esperar(60); assert mais == [False] and d.isVisible() and d.aba is None and d.b_ir.isEnabled() and not list(casa.sessao.abas_dir.glob("*")); d.reject(); assert not d.isVisible()


def test_favoritos_e_volta_na_proxima_abertura(casa, tmp_path):
    for n in "ab": d = pymupdf.open(); [d.new_page() for _ in range(2)]; d.set_toc([[1, f"cap {n}", 2]]); d.save(str(tmp_path / f"{n}.pdf")); d.close()
    a = acabar(abrir(casa, tmp_path / "a.pdf", tmp_path / "b.pdf")); casa._nova_guia(a); casa.close(); w = jan.Janela(Sessao(casa.sessao.dados)); w.setAttribute(Qt.WA_DontShowOnScreen); w.restaurar_sessao(); w.show(); assert w.aba.nome == "a (juntado).pdf" and w.guia.sujo and len(w.aba.estado.pags) == 4; w.close()


def test_nada_a_desfazer_em_um_pdf_novo(casa, tmp_path):
    a = acabar(abrir(casa, pdf(tmp_path / "a.pdf", 1), pdf(tmp_path / "b.pdf", 1))); casa._nova_guia(a); assert not a.hist.pode_desfazer and len(casa.vista.itens) == 2


def test_juntar_pelo_menu(casa, tmp_path, monkeypatch):
    """O mesmo do Explorador, sem sair do app."""
    a, b = pdf(tmp_path / "a.pdf"), pdf(tmp_path / "b.pdf"); veio = []; monkeypatch.setattr(casa, "_juntar_arquivos", veio.append)
    m = QMenu(); casa._menu_casa(m); do_menu = [x for y in (m, casa.b_converter.menu()) for x in y.actions() if x.text() == "Juntar em um PDF…"]; assert len(do_menu) == 2
    for x in do_menu: monkeypatch.setattr(ja.QFileDialog, "getOpenFileNames", lambda *_: ([str(a), str(b)], "")); x.trigger()
    assert veio == [[Path(a), Path(b)]] * 2; monkeypatch.setattr(ja.QFileDialog, "getOpenFileNames", lambda *_: ([], "")); casa.juntar_em_um(); assert len(veio) == 2
