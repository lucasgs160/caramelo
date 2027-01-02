"""O que o Caramelo faz de outro jeito no Linux. O que não depende do sistema é conferido também no Windows."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from editor import aparelhos, digitalizar, idioma, linux, local, pedidos

so_linux = pytest.mark.skipif(sys.platform == "win32", reason="só do Linux")
RAIZ = Path(__file__).resolve().parent.parent
VARIAVEIS = ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "XDG_ACTIVATION_TOKEN")


@pytest.fixture(autouse=True)
def limpo(monkeypatch):
    for v in VARIAVEIS:
        monkeypatch.setenv(v, "")  # assim, o que o teste mudar também volta ao que era


@pytest.mark.parametrize("amb, certo", [
    ({"LANG": "pt_BR.UTF-8"}, "pt"), ({"LANG": "es_AR.UTF-8"}, "es"), ({"LANG": "fr"}, "fr"), ({"LANG": "de_DE.UTF-8"}, "en"),
    ({"LANG": "en_US.UTF-8", "LC_ALL": "fr_FR.UTF-8"}, "fr"), ({"LANG": "en_US.UTF-8", "LC_MESSAGES": "es_ES@euro"}, "es"),
    ({"LANG": "de_DE.UTF-8", "LANGUAGE": "de:pt_BR:en"}, "pt"),  # a primeira que o Caramelo fala
    ({"LANG": "C.UTF-8", "LANGUAGE": "pt_BR"}, "en"), ({"LANG": "POSIX"}, "en"), ({}, "en")])
def test_idioma_do_sistema(monkeypatch, amb, certo):
    monkeypatch.setattr(idioma, "WINDOWS", False)
    for k, v in amb.items():
        monkeypatch.setenv(k, v)
    assert idioma.do_sistema() == certo


def test_pasta_dos_dados(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert linux.pasta_pessoal() == tmp_path / ".local" / "share" / "caramelo"
    monkeypatch.setenv("XDG_DATA_HOME", "relativa")
    assert linux.pasta_pessoal() == tmp_path / ".local" / "share" / "caramelo"
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "outra"))
    assert linux.pasta_pessoal() == tmp_path / "outra" / "caramelo"


def test_permissao_de_vir_a_frente(monkeypatch):
    assert linux.com_a_vez("a.pdf\nb.pdf") == "a.pdf\nb.pdf"
    monkeypatch.setenv("XDG_ACTIVATION_TOKEN", "abc-1")
    recado = linux.com_a_vez("a.pdf\nb.pdf")
    monkeypatch.setenv("XDG_ACTIVATION_TOKEN", "")
    assert linux.guardar_a_vez(recado) == "a.pdf\nb.pdf" and os.environ["XDG_ACTIVATION_TOKEN"] == "abc-1"
    assert linux.guardar_a_vez("mostrar") == "mostrar"


def test_digitalizar_so_com_a_galeria(app, tmp_path, monkeypatch):
    monkeypatch.setattr(aparelhos, "FONTES", ("galeria",))
    monkeypatch.setattr(aparelhos, "listar", lambda: [])
    d = digitalizar.DialogoDigitalizar(tmp_path / "abas")
    d.show()
    app.processEvents()
    assert d.fonte == "galeria" and d.telas.currentIndex() == 1 and d.b_imagens.isVisible()
    assert not any(b.isVisible() for b in (*d.b_fontes.values(), d.b_procurar, d.t_busca, d.b_webcams, d.t_sem))
    d.done(0)


@so_linux
def test_dados_do_programa_instalado(tmp_path):
    c = "import sys; sys.frozen = True\nfrom editor import local\nprint(local.DADOS, local.MODELOS, sep='|')"
    amb = {k: v for k, v in os.environ.items() if k != "EDITOR_PDF_DADOS"} | {"XDG_DATA_HOME": str(tmp_path)}
    s = subprocess.run([sys.executable, "-c", c], cwd=RAIZ, env=amb, capture_output=True, text=True, timeout=30).stdout.strip()
    assert s == f"{tmp_path / 'caramelo' / 'dados'}|{tmp_path / 'caramelo' / 'modelos'}"


@so_linux
def test_canal_em_pasta_so_da_pessoa(monkeypatch, tmp_path):
    aberta, fechada = tmp_path / "aberta", tmp_path / "fechada"
    aberta.mkdir()
    aberta.chmod(0o777)
    fechada.mkdir()
    fechada.chmod(0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(fechada))
    assert linux.pasta_do_canal() == fechada
    atalho = tmp_path / "atalho"
    atalho.symlink_to(fechada)
    for ruim in (aberta, atalho, tmp_path / "falta", "relativa"):
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(ruim))
        p = linux.pasta_do_canal()
        assert p != Path(ruim) and p.stat().st_uid == os.getuid() and not p.stat().st_mode & 0o077


@so_linux
def test_canal_leva_o_recado_e_a_permissao(app, monkeypatch, tmp_path):
    from PySide6.QtNetwork import QLocalServer
    monkeypatch.setattr(local, "CANAL", str(tmp_path / "canal"))
    monkeypatch.setenv("XDG_ACTIVATION_TOKEN", "abc-2")
    assert local.entregar(["x"]) is False
    s, veio, r = QLocalServer(), [], []
    assert s.listen(local.CANAL)
    local.receber(s, veio.append)
    t = threading.Thread(target=lambda: r.append(local.entregar(["/a/ação.pdf", "/b/\udcff.pdf"])))  # o Linux aceita nomes que não são texto
    t.start()
    fim = time.time() + 5
    while not veio and time.time() < fim:
        app.processEvents()
        time.sleep(.005)
    t.join()
    assert r == [True] and veio == ["/a/ação.pdf\n/b/\udcff.pdf"]
    s.close()


@so_linux
def test_canal_que_sobrou_de_uma_queda(monkeypatch, tmp_path):
    import socket
    with socket.socket(socket.AF_UNIX) as s:
        s.bind(str(tmp_path / "canal"))
    monkeypatch.setattr(local, "CANAL", str(tmp_path / "canal"))
    assert (tmp_path / "canal").exists() and local.entregar(["x"]) is False and local.so_uma(["x"]) is False


@so_linux
def test_a_vez_volta_quando_o_programa_termina(monkeypatch, tmp_path):
    canal = str(tmp_path / "canal")
    c = f"from editor import linux\nprint(linux.tomar_a_vez({canal!r}), flush=True)\ninput()"
    p = subprocess.Popen([sys.executable, "-c", c], cwd=RAIZ, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "True" and not linux.tomar_a_vez(canal)
    p.kill()
    p.wait()
    assert linux.tomar_a_vez(canal)


def test_capa_de_arquivos_que_so_mudam_na_maiuscula(monkeypatch, tmp_path):
    """No Linux, A.pdf e a.pdf são dois arquivos, e cada um tem a sua capa na tela inicial."""
    from types import SimpleNamespace as NS
    from editor import janela
    capa = lambda c: janela.Janela._arq_capa(NS(sessao=NS(dados=tmp_path)), tmp_path / c)  # noqa: E731
    monkeypatch.setattr(janela, "WINDOWS", False); assert capa("A.pdf") != capa("a.pdf")
    monkeypatch.setattr(janela, "WINDOWS", True); assert capa("A.pdf") == capa("a.pdf")


def test_nome_de_arquivo_nao_faz_pedido(monkeypatch):
    """No Linux, um nome pode ter quebra de linha e tabulação, e o recado usa as duas."""
    monkeypatch.setattr(pedidos, "WINDOWS", False)
    for nome in ("a\nfazer\tcompactar\t/x/outro.pdf", "a\tb.pdf", "barra\\n.pdf", "fim\\\\\n.pdf", "comum.pdf"):
        certo = str(Path(nome).resolve()) if os.name != "nt" else None
        if certo:
            r = pedidos.dos_argumentos([nome])
            assert [pedidos.separar(x) for x in "\n".join(r).split("\n")] == [("", certo)]
            r = pedidos.dos_argumentos(["--fazer", "juntar", nome])
            assert [pedidos.separar(x) for x in "\n".join(r).split("\n")] == [("juntar", certo)]
        r = pedidos._proteger(nome)
        assert "\n" not in r and "\t" not in r and pedidos._desproteger(r) == nome


@so_linux
def test_pasta_dos_dados_so_da_pessoa(tmp_path):
    from editor.sessao import Sessao
    (tmp_path / "dados").mkdir(mode=0o755)
    Sessao(tmp_path / "dados")
    assert (tmp_path / "dados").stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("windows", (True, False))
def test_ctrl_p_e_enter_imprime(app, tmp_path, monkeypatch, windows):
    """No GNOME, o Enter aciona o campo em foco. Com o foco na lista de impressoras, ela abria e nada era impresso."""
    from PySide6.QtCore import Qt
    from editor import impressao, janela
    from editor.sessao import Sessao
    monkeypatch.setattr(impressao, "WINDOWS", windows)
    j = janela.Janela(Sessao(tmp_path / "dados"))
    j.setAttribute(Qt.WA_DontShowOnScreen)
    j.show()
    j.abrir_arquivo(None)
    for d in (impressao.DialogoImpressao(j.aba, 0, j), impressao.DialogoExportar(j.aba, 0, j)):
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        f = d.focusWidget()
        assert bool(f and f.objectName() == "principal") is not windows
        assert windows or d.marcas.width() >= d.marcas.sizeHint().width()  # ficava cortada no Linux
        d.reject()
    j.close()


@pytest.mark.parametrize("tem", (True, False))
def test_formatos_so_onde_o_conversor_serve(app, tmp_path, monkeypatch, tem):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMenu
    from editor import extras, janela
    from editor.sessao import Sessao
    monkeypatch.setattr(janela, "TEM_FORMATOS", tem)
    monkeypatch.setattr(extras, "TEM_FORMATOS", tem)
    j = janela.Janela(Sessao(tmp_path / "dados"))
    j.setAttribute(Qt.WA_DontShowOnScreen)
    j.show()
    def tem_no_menu():
        m = QMenu()
        j._menu_casa(m)
        return [a.text() for x in (m, j.b_converter.menu(), j.b_salvar.menu()) for a in x.actions() if "PDF/A" in a.text()]
    vazia = tem_no_menu()
    j.abrir_arquivo(None)
    assert len(vazia) == (3 if tem else 0) and len(tem_no_menu()) == (3 if tem else 0)
    assert len(extras.DialogoExtras(j).linhas) == (3 if tem else 2)
    j.close()


def test_reabrir_pelo_appimage(tmp_path, monkeypatch):
    """O AppImage se abre em uma pasta que some quando o primeiro processo termina: quem reabre tem de chamar o arquivo."""
    arq, dentro = tmp_path / "Caramelo.AppImage", tmp_path / "montado"
    (dentro / "usr" / "lib" / "caramelo").mkdir(parents=True)
    arq.touch()
    raiz = dentro / "usr" / "lib" / "caramelo"
    monkeypatch.delenv("APPIMAGE", raising=False)
    monkeypatch.delenv("APPDIR", raising=False)
    assert linux.appimage(raiz) == ""
    monkeypatch.setenv("APPIMAGE", str(arq))
    monkeypatch.setenv("APPDIR", str(dentro))
    assert linux.appimage(raiz) == str(arq)
    assert linux.appimage(tmp_path / "usr" / "lib" / "caramelo") == ""  # as variáveis são de outro AppImage, que abriu o Caramelo
    chamados = []
    monkeypatch.setattr(subprocess, "Popen", lambda c, **k: chamados.append(c[0]))
    monkeypatch.setattr(local, "WINDOWS", False)
    monkeypatch.setattr(local, "linux", linux, raising=False)
    monkeypatch.setattr(local, "RAIZ", raiz)
    local.reabrir()
    monkeypatch.setenv("APPDIR", "")
    local.reabrir()
    assert chamados == [str(arq), sys.executable]
    arq.unlink()
    monkeypatch.setenv("APPDIR", str(dentro))
    assert linux.appimage(raiz) == ""


def test_atalho_do_menu():
    """O nome do arquivo e o da janela são o que o sistema usa para ligar a janela ao ícone."""
    linhas = (RAIZ / "empacotar" / "linux" / "caramelo.desktop").read_bytes().decode().split("\n")
    campos = dict(x.split("=", 1) for x in linhas if "=" in x)
    assert campos["MimeType"] == "application/pdf;" and campos["Exec"] == "caramelo %F" and campos["Icon"] == "caramelo" and campos["StartupWMClass"] == "Caramelo"
    assert all(f"Comment[{i}]" in campos for i in ("pt", "es", "fr")) and not any("\r" in x for x in linhas)
    assert 'setDesktopFileName("caramelo")' in (RAIZ / "editor" / "__main__.py").read_text("utf-8")
