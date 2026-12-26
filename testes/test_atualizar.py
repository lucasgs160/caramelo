"""Atualização: só vale o que foi assinado com a chave certa, para este uso, e nunca uma versão antiga. Tudo em um servidor local."""
import base64
import hashlib
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace as N

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QPushButton

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "empacotar"))
import assinar  # noqa: E402
from editor import VERSAO, atualizar, dialogos, janela as jan  # noqa: E402
from editor.local import do_windows  # noqa: E402
from editor.sessao import Sessao  # noqa: E402
from test_tela import ate  # noqa: E402

GEN = do_windows(r"OpenSSH\ssh-keygen.exe")
INSTALADOR = b"instalador novo" * 20000


@pytest.fixture(scope="session")
def chaves(tmp_path_factory):
    """Duas chaves descartáveis: a do projeto e a de um invasor."""
    d = tmp_path_factory.mktemp("chaves")
    for n in ("boa", "ma"):
        subprocess.run([GEN, "-q", "-t", "ecdsa", "-b", "256", "-C", "teste", "-N", "", "-f", str(d / n)], check=True)
    return {n: (d / n, (d / f"{n}.pub").read_text().split()[1]) for n in ("boa", "ma")}


@pytest.fixture
def aviso(chaves, tmp_path, monkeypatch):
    """aviso(versao, chave, uso, instalador) -> o arquivo que o site serviria."""
    def faz(versao="9.0.0", chave="boa", uso=atualizar.USO, instalador=INSTALADOR, texto="Mais rápido"):
        f = tmp_path / "inst.exe"
        f.write_bytes(instalador)
        with monkeypatch.context() as m:
            m.setattr(atualizar, "USO", uso)
            m.setattr(atualizar, "CHAVES", (chaves[chave][1],))
            return assinar.assinar(chaves[chave][0], f, versao, texto)
    monkeypatch.setattr(atualizar, "CHAVES", (chaves["boa"][1],))
    return faz


@pytest.fixture
def site(monkeypatch, tmp_path):
    s = N(aviso=b"", instalador=INSTALADOR, pedidos=[], agentes=[])

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            s.pedidos.append(self.path)
            s.agentes.append(self.headers["User-Agent"])
            b = s.aviso if self.path.endswith("versao.json") else s.instalador
            if b is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            try:
                self.wfile.write(b)
            except OSError:
                pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(atualizar, "CODIGO", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setattr(atualizar, "INSTALADO", True)
    monkeypatch.setattr(atualizar, "PASTA", tmp_path / "atualizacao")
    yield s
    srv.shutdown()


def consultar(sessao, como="consultar"):
    a, r = atualizar.Atualizador(sessao), []
    a.respondeu.connect(r.append)
    getattr(a, como)()
    if a.resposta:
        assert ate(lambda: r)
    return a, r


def test_chave_do_app_e_uma_so():
    assert len(atualizar.CHAVES) == 1 and len(base64.b64decode(atualizar.CHAVES[0])) == 104


def test_aviso_certo(aviso):
    v = atualizar.ler_aviso(aviso())
    assert (v.numero, v.tamanho, v.soma, v.novidades) == ("9.0.0", len(INSTALADOR), hashlib.sha256(INSTALADOR).hexdigest(), "Mais rápido")


def adulterar(b, **k):
    d = json.loads(b)
    d["recado"] = json.dumps({**json.loads(d["recado"]), **k})
    return json.dumps(d).encode()


def test_avisos_falsos_sao_recusados(aviso, chaves):
    bom = aviso()
    d = json.loads(bom)
    sig = base64.b64decode(d["assinatura"])
    maus = [aviso(chave="ma"), aviso(uso=b"file"), adulterar(bom, sha256="0" * 64), adulterar(bom, versao="9.0.1"),
            json.dumps({**d, "assinatura": ""}).encode(), json.dumps({"recado": d["recado"]}).encode(), b"", b"[]", b"null", b"<html>", b"[" * 60000,
            *(json.dumps({**d, "assinatura": base64.b64encode(x).decode()}).encode() for x in
              (sig[:-1], sig[:40], sig + b"\0", sig[:-1] + bytes([sig[-1] ^ 1]), b"SSHSIG\0\0\0\1" + b"\xff" * 50, sig[:-70] + bytes(70)))]
    for m in maus:
        with pytest.raises(ValueError):
            atualizar.ler_aviso(m)


@pytest.mark.parametrize("versao", ["../../x", "9.0", "9.0.0.exe", "9.0.0\n", "٩.0.0"])
def test_numero_estranho_nao_passa_nem_assinado(aviso, versao):
    with pytest.raises(ValueError):
        atualizar.ler_aviso(aviso(versao=versao))


def test_consulta_avisa_e_se_identifica_so_como_caramelo(app, site, aviso, tmp_path):
    site.aviso = aviso()
    a, r = consultar(Sessao(tmp_path / "d"))
    assert r[0].numero == "9.0.0" and a.nova is r[0] and site.pedidos == ["/releases/latest/download/versao.json"] and site.agentes == ["Caramelo"]


@pytest.mark.parametrize("versao", [VERSAO, "0.9.0"])
def test_versao_igual_ou_antiga_nao_e_oferecida(app, site, aviso, tmp_path, versao):
    site.aviso = aviso(versao=versao)
    a, r = consultar(Sessao(tmp_path / "d"))
    assert r == [None] and a.nova is None


def test_site_invadido_ou_fora_do_ar(app, site, aviso, tmp_path):
    for b, texto in ((aviso(chave="ma"), "não veio do Caramelo"), (None, "internet"), (b"x" * 200_000, "internet")):
        site.aviso = b
        a, r = consultar(Sessao(tmp_path / "d"))
        assert texto in r[0] and a.nova is None and not a.cfg["versao_consultada"]


def test_uma_vez_por_dia_e_so_se_a_pessoa_quiser(app, site, aviso, tmp_path, monkeypatch):
    site.aviso = aviso(versao=VERSAO)
    s = Sessao(tmp_path / "d")
    consultar(s, "do_dia")
    consultar(s, "do_dia")
    assert len(site.pedidos) == 1
    s.config["versao_consultada"] = "2020-01-01"
    s.config["avisar_versao"] = False
    consultar(s, "do_dia")
    assert len(site.pedidos) == 1
    s.config["avisar_versao"] = True
    monkeypatch.setattr(atualizar, "CODIGO", "")  # antes da publicação
    consultar(s, "do_dia")
    assert len(site.pedidos) == 1


def test_versao_anunciada_volta_a_aparecer_no_mesmo_dia(app, site, aviso, tmp_path):
    site.aviso = aviso()
    consultar(Sessao(tmp_path / "d"), "do_dia")
    a, r = consultar(Sessao(tmp_path / "d"), "do_dia")
    assert len(site.pedidos) == 2 and a.nova


def baixar(aviso):
    d = atualizar.DialogoAtualizar(atualizar.ler_aviso(aviso))
    d.show()
    d.b_ir.click()
    assert ate(lambda: d.result() == QDialog.Accepted or d.b_ir.isEnabled())
    return d


def test_baixa_confere_e_instala(app, site, aviso, monkeypatch):
    d = baixar(aviso())
    assert d.result() == QDialog.Accepted and d.pronto.read_bytes() == INSTALADOR and site.pedidos == ["/releases/download/v9.0.0/Caramelo-9.0.0.exe"]
    chamado = []
    monkeypatch.setattr(atualizar, "INSTALADO", False)
    monkeypatch.setattr(atualizar.subprocess, "Popen", lambda a, **k: chamado.append(a))
    assert atualizar.instalar(d.versao) and chamado[0][0] == str(d.pronto) and "/ATUALIZAR=1" in chamado[0]
    assert chamado[0][-1] == f"/PROGRAMA={sys.executable}"  # para reabrir se a atualização falhar
    d.pronto.write_bytes(b"trocado depois de baixado")
    assert not atualizar.instalar(d.versao) and len(chamado) == 1


@pytest.mark.parametrize("veio", [INSTALADOR[:-1] + b"X", INSTALADOR[:-5], INSTALADOR + b"mais", None])
def test_instalador_alterado_no_caminho(app, site, aviso, veio):
    site.instalador = veio
    d = baixar(aviso())
    assert d.isVisible() and d.b_ir.text() == "Tentar de novo" and not list(atualizar.PASTA.iterdir())
    site.instalador = INSTALADOR
    d.b_ir.click()
    assert ate(lambda: d.result() == QDialog.Accepted)


def test_na_janela(app, site, aviso, tmp_path, monkeypatch):
    j = jan.Janela(Sessao(tmp_path / "d"))
    j.setAttribute(Qt.WA_DontShowOnScreen)
    j.show()
    assert not j.b_versao.isVisible()
    site.aviso = aviso(texto="<img src=x>")
    j._ofereceu = True  # aqui, só o botão
    j.atualizador.do_dia()
    assert ate(lambda: j.b_versao.isVisible()) and "9.0.0" in j.b_versao.toolTip()
    monkeypatch.setattr(atualizar.DialogoAtualizar, "exec", lambda d: 0)
    j.b_versao.click()
    assert j.isVisible() and not j.instalar  # "Agora não"
    monkeypatch.setattr(atualizar.DialogoAtualizar, "exec", lambda d: 1)
    j.b_versao.click()
    assert not j.isVisible() and j.instalar.numero == "9.0.0"


def test_sobre_busca_e_desliga(app, site, aviso, tmp_path):
    s = Sessao(tmp_path / "d")
    a = atualizar.Atualizador(s)
    d = dialogos.DialogoSobre(None, a)
    site.aviso = aviso(versao=VERSAO)
    d.b_buscar.click()
    assert ate(lambda: "mais nova" in d.situacao.text()) and d.b_buscar.isEnabled()
    d.findChild(dialogos.QCheckBox).click()
    assert Sessao(s.dados).config["avisar_versao"] is False
    assert not [b for b in dialogos.DialogoSobre().findChildren(QPushButton) if b.text() == "Buscar agora"]


def test_novidades_da_versao():
    t = "# Novidades\n\n## 1.1.0 (24/12/2026)\n\n- Um\n- Dois\n\n## 1.0.1\n- Três\n"
    assert assinar.novidades(t, "1.1.0") == "- Um\n- Dois" and assinar.novidades(t, "1.0.1") == "- Três"
    with pytest.raises(SystemExit):
        assinar.novidades(t, "1.1")


def test_novidades_no_idioma_da_pessoa(chaves, tmp_path, monkeypatch):
    monkeypatch.setattr(atualizar, "CHAVES", (chaves["boa"][1],))
    f = tmp_path / "inst.exe"
    f.write_bytes(INSTALADOR)
    b = assinar.assinar(chaves["boa"][0], f, "9.0.0", "Mais rápido", {"en": "Faster"})
    for i, certo in (("pt", "Mais rápido"), ("en", "Faster"), ("fr", "Mais rápido")):
        monkeypatch.setattr(atualizar, "ATUAL", i)
        assert atualizar.ler_aviso(b).novidades == certo


def test_app_aberto_por_dias_volta_a_consultar(app, site, aviso, tmp_path):
    site.aviso = aviso(versao=VERSAO)
    s = Sessao(tmp_path / "d")
    a, _ = consultar(s, "todo_dia")
    assert a.relogio.isActive() and 3600_000 <= a.relogio.interval() <= 6 * 3600_000 and len(site.pedidos) == 1
    a.relogio.timeout.emit()
    assert len(site.pedidos) == 1  # ainda é o mesmo dia
    s.config["versao_consultada"] = "2020-01-01"
    site.aviso = aviso()
    a.relogio.timeout.emit()
    assert ate(lambda: a.nova) and len(site.pedidos) == 2
    a.relogio.timeout.emit()
    assert not a.resposta  # já anunciada: não consulta de novo a cada vez
    a.relogio.stop()


def test_nao_assina_versao_que_nao_se_atualiza(monkeypatch):
    monkeypatch.setattr(assinar, "CODIGO", "")
    with pytest.raises(SystemExit, match="CODIGO"):
        assinar.publicavel()
    monkeypatch.setattr(assinar, "CODIGO", "https://github.com/x/y")
    assinar.publicavel()


def test_so_o_programa_instalado_segura_o_instalador():
    """O Caramelo aberto pelo código não pode impedir a atualização do instalado."""
    r = subprocess.run([sys.executable, "-B", "-c", "import ctypes\nfrom editor import local\nk = ctypes.windll.kernel32\n"
                        "def ha():\n h = k.OpenMutexW(0x100000, False, local.SINAL)\n return bool(h and k.CloseHandle(h))\n"
                        "local.SINAL += '-teste'\nlocal.marcar_aberto(); a = ha()\nlocal.INSTALADO = True\nlocal.marcar_aberto(); print(a, ha())"],
                       cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True, timeout=30)
    assert r.stdout.split() == ["False", "True"], r.stderr


@pytest.fixture
def abrir(app, site, tmp_path, monkeypatch):
    """Abre o app como quem volta a ele: mesmas configurações. As janelas da versão nova vão para `vistas`."""
    vistas, janelas, resposta = [], [], {"marcar": False, "aceitar": 0}

    def exec_(d):
        vistas.append((d.versao.numero, d.dispensar.isVisibleTo(d), d.b_ir.isDefault()))
        d.dispensar.setChecked(resposta["marcar"])
        return resposta["aceitar"]
    monkeypatch.setattr(atualizar.DialogoAtualizar, "exec", exec_)

    def nova(consulta=True):
        j = jan.Janela(Sessao(tmp_path / "d"))
        j.setAttribute(Qt.WA_DontShowOnScreen)
        j._espera.setInterval(30)
        j.show()
        janelas.append(j)
        if consulta:
            j.atualizador.do_dia()
            assert ate(lambda: not j.atualizador.resposta)
        return j
    nova.vistas, nova.resposta = vistas, resposta
    yield nova
    for j in janelas:
        j.close()


def test_abre_sozinha_uma_vez_por_abertura(abrir, site, aviso):
    site.aviso = aviso()
    j = abrir()
    assert abrir.vistas == [("9.0.0", True, False)] and j.isVisible() and not j.instalar and j.b_versao.isVisible()  # "Agora não"
    j.atualizador.consultar(pedida=False)
    assert ate(lambda: not j.atualizador.resposta) and len(abrir.vistas) == 1
    j.b_versao.click()
    assert abrir.vistas[1:] == [("9.0.0", False, True)]  # a pessoa pediu: sem a caixa
    j.close()
    abrir()
    assert len(abrir.vistas) == 3  # na abertura seguinte, volta


def test_dispensar_vale_so_para_aquela_versao(abrir, site, aviso):
    site.aviso, abrir.resposta["marcar"] = aviso(), True
    abrir().close()
    j = abrir()
    assert len(abrir.vistas) == 1 and j.b_versao.isVisible()  # não abre, mas o botão continua
    j.close()
    site.aviso = aviso(versao="9.0.1")
    abrir()
    assert [v[0] for v in abrir.vistas] == ["9.0.0", "9.0.1"]


def test_atualizar_pela_janela_que_abriu_sozinha(abrir, site, aviso):
    site.aviso, abrir.resposta["aceitar"] = aviso(), 1
    j = abrir()
    assert not j.isVisible() and j.instalar.numero == "9.0.0" and not j.cfg["versao_dispensada"]


def test_nao_abre_sozinha(abrir, site, aviso):
    site.aviso = None
    j = abrir()  # a consulta falhou
    site.aviso = aviso()
    j.atualizador.consultar()  # a pessoa pediu, em "Sobre o Caramelo": o botão basta
    assert ate(lambda: j.b_versao.isVisible()) and not abrir.vistas
    j.cfg["avisar_versao"] = False
    j.sessao.salvar_config()
    j.close()
    j = abrir()
    assert not abrir.vistas and not j.b_versao.isVisible()


def test_espera_a_pessoa_terminar(abrir, site, aviso):
    site.aviso = aviso()
    j = abrir(consulta=False)
    outra = QDialog(j)
    outra.setAttribute(Qt.WA_DontShowOnScreen)
    outra.setModal(True)
    outra.show()
    j.atualizador.do_dia()
    assert ate(lambda: j.b_versao.isVisible())
    ate(lambda: False, .3)
    assert not abrir.vistas  # nunca por cima de outra janela
    outra.close()
    assert ate(lambda: abrir.vistas)
