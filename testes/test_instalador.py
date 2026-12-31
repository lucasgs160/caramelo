"""A troca do programa pelo instalador: ou a versão nova fica inteira, ou a antiga volta. Nada é instalado no Windows."""
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
ISCC = next((p for v, s in (("LOCALAPPDATA", "Programs"), ("ProgramFiles(x86)", ""), ("ProgramFiles", ""))
             if (p := Path(os.environ.get(v, "")) / s / "Inno Setup 6" / "ISCC.exe").exists()), None)
EXIGIR = os.environ.get("CARAMELO_EXIGIR_INSTALADOR") == "1"  # no GitHub: lá, um teste pulado conta como falha
pytestmark = pytest.mark.skipif(not ISCC and not EXIGIR, reason="sem o Inno Setup")


def programa(d, versao, *so_dela):
    (d / "_internal").mkdir(parents=True)
    (d / "licencas").mkdir()
    for n in ("Caramelo.exe", "_internal/base.dll", "licencas/a.txt", *so_dela):
        (d / n).write_text(versao)
    return d


def ver(d):
    return {f.relative_to(d).as_posix(): f.read_text() for f in d.rglob("*") if f.is_file()}


@pytest.fixture(scope="module")
def troca(tmp_path_factory):
    d = tmp_path_factory.mktemp("troca")
    novo = programa(d / "novo", "nova", "_internal/nova.dll")
    r = subprocess.run([str(ISCC), "/Qp", f"/DNovo={novo}", f"/O{d}", str(RAIZ / "testes" / "troca_teste.iss")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return d / "troca.exe"


def instalar(troca, app, *args):
    try:
        return subprocess.run([str(troca), "/SP-", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={app}", *args], timeout=60).returncode
    except PermissionError:
        if EXIGIR:
            raise
        pytest.skip("o Windows ou o antivírus não deixou abrir o instalador de teste: a troca NÃO foi conferida")


@pytest.fixture
def app_antigo(tmp_path):
    a = programa(tmp_path / "app", "antiga", "_internal/sobra.dll")
    (a / "modelos").mkdir()
    (a / "modelos" / "m.onnx").write_text("modelo")
    return a


NOVA = {"Caramelo.exe": "nova", "_internal/base.dll": "nova", "_internal/nova.dll": "nova", "licencas/a.txt": "nova"}


def test_troca_inteira(troca, app_antigo, tmp_path):
    assert instalar(troca, app_antigo) == 0
    assert ver(app_antigo) == {**NOVA, "modelos/m.onnx": "modelo"} and not (app_antigo / "anterior").exists()
    assert instalar(troca, tmp_path / "primeira") == 0 and ver(tmp_path / "primeira") == NOVA


def test_falha_no_meio_devolve_a_antiga_e_abre(troca, app_antigo, tmp_path):
    antes, abriu = ver(app_antigo), tmp_path / "abriu.txt"
    prog = tmp_path / "abrir o app.cmd"
    prog.write_text(f'@echo x> "{abriu}"')
    assert instalar(troca, app_antigo, "/FALHAR=1", "/ATUALIZAR=1", f"/PROGRAMA={prog}") != 0
    assert ver(app_antigo) == antes and not (app_antigo / "anterior").exists()
    fim = time.time() + 10
    while not abriu.exists() and time.time() < fim:
        time.sleep(.1)
    assert abriu.exists()


def test_desistir_antes_de_comecar_abre_o_app(troca, app_antigo, tmp_path):
    antes, abriu = ver(app_antigo), tmp_path / "abriu.txt"
    prog = tmp_path / "abrir.cmd"
    prog.write_text(f'@echo x> "{abriu}"')
    assert instalar(troca, app_antigo, "/DESISTIR=1", "/ATUALIZAR=1", f"/PROGRAMA={prog}") != 0
    fim = time.time() + 10
    while not abriu.exists() and time.time() < fim:
        time.sleep(.1)
    assert abriu.exists() and ver(app_antigo) == antes


def test_arquivo_preso_nao_estraga_a_antiga(troca, app_antigo):
    antes = ver(app_antigo)
    with open(app_antigo / "_internal" / "base.dll"):  # aberto por outro programa
        assert instalar(troca, app_antigo) != 0
    assert ver(app_antigo) == antes


def test_arquivo_novo_preso_enquanto_a_antiga_volta(troca, app_antigo):
    """O antivírus prende um arquivo recém-copiado, e a instalação falha: a antiga volta assim que ele solta."""
    antes, novo, preso, fim = ver(app_antigo), app_antigo / "licencas" / "a.txt", [], threading.Event()

    def prender():
        while not fim.is_set() and not preso:
            if (app_antigo / "anterior" / "Caramelo.exe").exists():
                try:
                    novo.parent.mkdir(exist_ok=True)
                    preso.append(open(novo, "a"))  # o Python não deixa apagar enquanto está aberto
                    threading.Timer(8, preso[0].close).start()
                except OSError:
                    pass
            time.sleep(.001)

    t = threading.Thread(target=prender)
    t.start()
    try:
        codigo = instalar(troca, app_antigo, "/FALHAR=1")
    finally:
        fim.set()
        t.join()
    assert preso and codigo != 0
    assert ver(app_antigo) == antes and not (app_antigo / "anterior").exists()


def test_sobra_da_troca_anterior_nao_volta(troca, app_antigo):
    """A última troca terminou, mas o programa antigo estava preso e ficou para trás: ele não é a versão a devolver."""
    antes, sobra = ver(app_antigo), app_antigo / "anterior"
    sobra.mkdir()
    (sobra / "Caramelo.exe").write_text("mais antiga")
    (sobra / "terminou.txt").write_text("")
    assert instalar(troca, app_antigo, "/FALHAR=1") != 0
    assert ver(app_antigo) == antes and not sobra.exists()


def test_depois_de_faltar_energia(troca, app_antigo):
    """A troca anterior parou no meio: a versão antiga está guardada, e a nova, pela metade."""
    guardada = app_antigo / "anterior"
    guardada.mkdir()
    for n in ("_internal", "licencas", "Caramelo.exe"):
        (app_antigo / n).rename(guardada / n)
    (app_antigo / "_internal").mkdir()
    (app_antigo / "_internal" / "base.dll").write_text("pela metade")
    assert instalar(troca, app_antigo, "/FALHAR=1") != 0
    assert ver(app_antigo)["_internal/base.dll"] == "antiga" and not guardada.exists()
    assert instalar(troca, app_antigo) == 0 and ver(app_antigo) == {**NOVA, "modelos/m.onnx": "modelo"}
