"""Baixar os modelos no primeiro uso: aviso, conferência, cancelamento e falha. Tudo em um servidor local."""
import hashlib, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from PySide6.QtWidgets import QApplication, QDialog
from editor import recorte
from editor.baixar import DialogoModelo
from editor.imagem import EditorImagem
from test_recorte import ate, cena

app = QApplication.instance() or QApplication([])

@pytest.fixture
def site(monkeypatch, tmp_path):
    """Dois arquivos pequenos no lugar dos modelos; `modo` escolhe como o servidor se comporta."""
    dados = {"a.onnx": b"A" * 300_000, "b.onnx": b"B" * 100_000}; s = type("Site", (), {"modo": "certo", "pedidos": [], "dados": dados, "pasta": tmp_path / "modelos"})()
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            n = self.path.rsplit("/", 1)[1]; s.pedidos.append(n)
            if s.modo == "404": self.send_error(404); return
            if self.path.startswith("/ir/"): self.send_response(302); self.send_header("Location", f"/v/{n}"); self.end_headers(); return
            b = dados[n]; self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers()
            try:
                if s.modo == "errado": b = b[:-1] + b"X"
                if s.modo == "cai": self.wfile.write(b[:1000]); return
                self.wfile.write(b[:5000]); self.wfile.flush()
                if s.modo == "lento": time.sleep(3)
                self.wfile.write(b[5000:])
            except OSError: pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); srv.daemon_threads = True; threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(recorte, "ORIGEM", f"http://127.0.0.1:{srv.server_port}/ir/"); monkeypatch.setattr(recorte, "PASTAS", (s.pasta,)); monkeypatch.setattr(recorte, "ARQUIVOS", {n: (len(b), hashlib.sha256(b).hexdigest()) for n, b in dados.items()}); yield s; srv.shutdown()

def aberto(*nomes): d = DialogoModelo(nomes); d.show(); return d

def test_baixa_confere_e_guarda(site):
    d = aberto("a.onnx", "b.onnx"); assert not site.pedidos  # nada antes do sim
    d.b_ir.click(); ate(lambda: d.result() == QDialog.Accepted); assert {f.name: f.read_bytes() for f in site.pasta.iterdir()} == site.dados

def test_so_baixa_o_que_falta(site): site.pasta.mkdir(); (site.pasta / "a.onnx").write_bytes(site.dados["a.onnx"]); d = aberto("a.onnx", "b.onnx"); d.b_ir.click(); ate(lambda: d.result() == QDialog.Accepted); assert set(site.pedidos) == {"b.onnx"}

@pytest.mark.parametrize("trocado", [b"ja", b"A" * 299_999 + b"X"])
def test_modelo_trocado_nao_e_usado_e_e_baixado_de_novo(site, trocado):
    site.pasta.mkdir(); (site.pasta / "a.onnx").write_bytes(trocado); (site.pasta / "b.onnx").write_bytes(b"outro")
    with pytest.raises(recorte.FaltaModelo) as e: recorte.exigir("a.onnx", "b.onnx")
    assert e.value.nomes == ["a.onnx", "b.onnx"]
    d = aberto(*e.value.nomes); d.b_ir.click(); ate(lambda: d.result() == QDialog.Accepted); assert {f.name: f.read_bytes() for f in site.pasta.iterdir()} == site.dados

@pytest.mark.parametrize("modo,texto", [("404", "internet"), ("cai", "internet"), ("errado", "não é o esperado")])
def test_falha_nao_deixa_resto_e_da_para_tentar_de_novo(site, modo, texto):
    site.modo = modo; d = aberto("a.onnx"); d.b_ir.click(); ate(lambda: d.b_ir.isEnabled()); assert texto in d.recado.text() and not list(site.pasta.iterdir()) and d.isVisible()
    site.modo = "certo"; d.b_ir.click(); ate(lambda: d.result() == QDialog.Accepted); assert (site.pasta / "a.onnx").read_bytes() == site.dados["a.onnx"]

def test_cancelar_no_meio(site): site.modo = "lento"; d = aberto("a.onnx"); d.b_ir.click(); ate(lambda: d.barra.value() > 0); d.b_nao.click(); assert d.result() == QDialog.Rejected and not list(site.pasta.iterdir())

def test_pasta_sem_permissao(site): site.pasta.write_text("arquivo no lugar da pasta"); d = aberto("a.onnx"); d.b_ir.click(); assert d.b_ir.isEnabled() and "gravar" in d.recado.text() and not site.pedidos

def test_depois_de_baixar_o_recorte_continua_sozinho(monkeypatch):
    vezes = []; monkeypatch.setattr(EditorImagem, "_baixar", lambda s, nomes: vezes.append(nomes) or True)
    def fn():
        if not vezes: raise recorte.FaltaModelo([recorte.FUNDO])
        return "feito"
    fim = []; d = EditorImagem(cena()); d._ocupar(True); d._rodar("Retirando…", fn, fim.append); ate(lambda: fim); assert fim == ["feito"] and vezes == [[recorte.FUNDO]] and d.tela.isEnabled(); d.reject()

def test_os_modelos_daqui_sao_os_oficiais():
    for n, (tam, soma) in recorte.ARQUIVOS.items():
        f = recorte.PASTAS[0] / n
        if f.exists(): assert f.stat().st_size == tam and hashlib.sha256(f.read_bytes()).hexdigest() == soma
