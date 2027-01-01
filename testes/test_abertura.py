"""A janela aparece antes de as bibliotecas pesadas serem carregadas, e a segunda abertura só passa o recado."""
import os, subprocess, sys, threading, time
from pathlib import Path
import pymupdf, pytest
from PySide6.QtNetwork import QLocalServer
from editor import janela as jan, local, tardio
from editor.sessao import Aba, Sessao

RAIZ = Path(jan.__file__).parent.parent
def folha(c, n=1):
    d = pymupdf.open(); [d.new_page() for _ in range(n)]; d.save(c); return c
def rodar(codigo, **amb):
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env={**os.environ, "QT_QPA_PLATFORM": "offscreen", **amb}, capture_output=True, text=True, timeout=60); assert r.returncode == 0, r.stderr[-1500:]; return r.stdout.strip()

def test_janela_pronta_sem_bibliotecas_pesadas(tmp_path):
    """Um uso no corpo de um módulo traria tudo de volta para a abertura."""
    assert rodar("import sys\nfrom PySide6.QtWidgets import QApplication\na=QApplication([])\nfrom editor.janela import Janela\nfrom editor.sessao import Sessao\nj=Janela(Sessao()); j.aplicar_tema(); j.preparar(['x.pdf']); j.show(); a.processEvents()\n"
                 "print([m for m in ('pymupdf','numpy','PIL','onnxruntime') if m in sys.modules])", EDITOR_PDF_DADOS=str(tmp_path)) == "[]"

@pytest.mark.skipif(sys.platform != "win32", reason="só do Windows")
def test_segunda_abertura_nem_carrega_o_qt(tmp_path):
    assert rodar("import sys\nfrom editor import __main__ as m\nm.so_uma=lambda a: print(a) or True\nsys.argv=['x','C:/a b.pdf','n.txt']\nassert m.principal()==0\nprint('PySide6' in sys.modules)").splitlines() == [str(["C:\\a b.pdf"]), "False"]

def test_entregar_a_janela_aberta(app, monkeypatch):
    monkeypatch.setattr(local, "CANAL", f"caramelo-teste-{os.getpid()}"); assert local.entregar(["x"]) is False
    s, veio = QLocalServer(), []; assert s.listen(local.CANAL)
    local.receber(s, veio.append); saidas = []
    for a in (["C:\\João\\ação.pdf", "b.pdf"], []):
        t = threading.Thread(target=lambda: saidas.append(local.entregar(a))); t.start(); fim = time.time() + 5
        while (t.is_alive() or len(veio) < len(saidas)) and time.time() < fim: app.processEvents(); time.sleep(.005)
    assert veio == ["C:\\João\\ação.pdf\nb.pdf", "mostrar"] and saidas == [True, True]; s.close()

def test_recado_que_demora_chega_inteiro(app, monkeypatch):
    """Num computador lento, a outra abertura pode levar mais de um segundo entre ligar e escrever."""
    s, veio = QLocalServer(), []; monkeypatch.setattr(local, "CANAL", f"caramelo-lento-{os.getpid()}"); assert s.listen(local.CANAL); local.receber(s, veio.append)
    def lento():
        with local._ligar() as c: time.sleep(1.3); c.write(b"a.pdf\n"); c.flush(); time.sleep(.2); c.write(b"b.pdf")
    threading.Thread(target=lento).start(); fim = time.time() + 6
    while not veio and time.time() < fim: app.processEvents(); time.sleep(.005)
    assert veio == ["a.pdf\nb.pdf"]; s.close()

def test_janela_travada_nao_prende_a_segunda_abertura(app, monkeypatch):
    monkeypatch.setattr(local, "CANAL", f"caramelo-trava-{os.getpid()}"); s = QLocalServer(); s.listen(local.CANAL); t = time.time(); assert local.entregar(["x"], .3) is True and time.time() - t < 2; s.close(); app.processEvents()

def test_biblioteca_tardia(monkeypatch):
    n = []; t = tardio.Tardio("json", lambda m: n.append(m)); assert not n; assert t.dumps([1]) == "[1]" and t.loads("2") == 2 and len(n) == 1
    with pytest.raises(AttributeError): t.nao_existe
    n.clear(); t = tardio.Tardio("json", lambda m: (time.sleep(.05), n.append(m))); ts = [threading.Thread(target=lambda: t.dumps(1)) for _ in range(6)]; [x.start() for x in ts]; [x.join() for x in ts]; assert len(n) == 1

@pytest.fixture
def sessao(app, tmp_path):
    s = Sessao(tmp_path / "dados"); ids = []
    for n in ("a", "b"): a = Aba.nova(s.abas_dir, folha(tmp_path / f"{n}.pdf", 2)); ids.append(a.pasta.name); a.fechar(False)
    s.salvar_abas(ids, 1); return Sessao(s.dados)

def test_volta_na_aba_que_estava_a_mostra(sessao):
    j = jan.Janela(sessao); assert j.preparar() and j.pilha.currentWidget() is j.abrindo and "b.pdf" in j.abrindo.text() and j.abas.count() == 2 and not j.vista
    j.restaurar_sessao(); assert j.aba.nome == "b.pdf" and j.vista and j.abas.count() == 2 and not j.guias[0].aba; j.close()

@pytest.mark.parametrize("nome,abas", [("c", 3), ("a", 2), ("b", 2)])
def test_pdf_pedido_abre_sem_ler_os_outros(sessao, tmp_path, nome, abas):
    c = tmp_path / f"{nome}.pdf"
    if nome == "c": folha(c)
    j = jan.Janela(sessao); assert j.preparar([str(c)]) and c.name in j.abrindo.text(); j.restaurar_sessao([str(c)])
    assert j.aba.nome == c.name and j.vista and j.abas.count() == abas and [bool(g.aba) for g in j.guias].count(True) == 1; j.close(); assert len(Sessao(sessao.dados).abas_salvas()[0]) == abas

def test_pdf_pedido_que_nao_abre_volta_para_a_aba(sessao, tmp_path, monkeypatch):
    avisos = []; monkeypatch.setattr(jan.QMessageBox, "warning", lambda *k: avisos.append(k[2])); r = tmp_path / "ruim.pdf"; r.write_bytes(b"nada"); j = jan.Janela(sessao); j.restaurar_sessao([str(r)]); assert len(avisos) == 1 and j.aba.nome == "b.pdf" and j.vista; j.close()

def test_sem_nada_a_abrir_mostra_o_inicio(app, tmp_path):
    j = jan.Janela(Sessao(tmp_path / "d")); assert not j.preparar(); j.restaurar_sessao(); assert j.pilha.currentWidget() is j.inicio; j.close()

@pytest.mark.skipif(sys.platform != "win32", reason="só do Windows")
def test_salvar_sugere_a_pasta_documentos_do_windows(app, tmp_path, monkeypatch):
    """Ela pode estar no OneDrive ou em outro disco."""
    from editor import janela_arquivos as ja
    monkeypatch.setattr(ja.QStandardPaths, "writableLocation", lambda *a: "D:/OneDrive/Documentos"); assert ja.documentos() == Path("D:/OneDrive/Documentos")
    j = jan.Janela(Sessao(tmp_path / "d")); j.abrir_arquivo(None); ini = []; monkeypatch.setattr(ja.QFileDialog, "getSaveFileName", lambda *a: (ini.append(a[2]), ("", ""))[1])
    assert not j.salvar_como() and Path(ini[0]).parent == Path("D:/OneDrive/Documentos"); j.close()
