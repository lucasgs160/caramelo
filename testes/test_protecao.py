"""Senha, compactação, numeração e marca-d'água."""
import io
from dataclasses import replace
import numpy as np, pymupdf, pytest
from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox
from editor import dialogos as D, fixos as X
from editor.modelo import Estado
from editor.pdfio import compor
from editor.sessao import Aba
from test_tela import ate, esperar, j, objs  # noqa: F401

def test_senha_protege_troca_e_retira(j, pdf, tmp_path, monkeypatch):
    v = j.vista; j.aba.somar_objs(j.aba.estado.pags[0].uid, [v.novo_objeto("grifo", quads=[[100, 180, 200, 180, 100, 205, 200, 205]])]); resp = {"como": "aqui", "senha": "maçã-1234"}
    class Falso(D.DialogoSenha):
        def exec(self): self.como, self.senha = resp["como"], resp["senha"]; return QDialog.Accepted
    import editor.janela_arquivos as arqs; monkeypatch.setattr(arqs, "DialogoSenha", Falso); j.proteger(); d = pymupdf.open(pdf); assert d.needs_pass and not d.authenticate("x") and d.authenticate("maçã-1234") and "AES" in d.metadata["encryption"]; d.close()
    assert len(objs(j)) == 1 and pymupdf.open(j.aba.pasta / "base.pdf").needs_pass and not j.aba.sujo and not j._arq_capa(pdf).exists()  # nem a cópia de trabalho nem a capa ficam abertas
    j.aba.somar_objs(j.aba.estado.pags[1].uid, [j.vista.novo_objeto("grifo", quads=[[100, 180, 200, 180, 100, 205, 200, 205]])]); assert j.salvar(); assert pymupdf.open(pdf).needs_pass  # salvar mantém a senha
    c = tmp_path / "c.pdf"; monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(c), "")); resp.update(como="copia", senha="outra-senha"); j.proteger(); assert pymupdf.open(c).authenticate("outra-senha") and pymupdf.open(pdf).authenticate("maçã-1234") and j.aba.caminho == c
    resp.update(como="aqui", senha=""); j.proteger(); d = pymupdf.open(c); assert not d.needs_pass and len(list(d[0].annots())) == 1

def test_dialogo_da_senha_confere(app):
    d = D.DialogoSenha(False, True); assert not any(b.isEnabled() for b in d.acoes); d.um.setText("abcdefgh"); d.dois.setText("abcdefgX"); assert not d.acoes[0].isEnabled() and "diferentes" in d.aviso.text()
    d.dois.setText("abcdefgh"); assert all(b.isEnabled() for b in d.acoes) and len(d.acoes) == 2

@pytest.mark.parametrize("senha", [None, "chave"])
def test_compactar(app, tmp_path, senha):
    r = np.random.default_rng(1).normal(128, 40, (300, 300, 3)).clip(0, 255).astype("uint8"); f = io.BytesIO(); Image.fromarray(r).resize((2400, 2400)).save(f, "PNG"); d = pymupdf.open(); p = d.new_page(width=600, height=600); p.insert_image(p.rect, stream=f.getvalue()); p.insert_text((50, 50), "texto fica")
    c = tmp_path / "g.pdf"; d.save(str(c), **({"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": senha, "owner_pw": senha} if senha else {})); r = tmp_path / "ab"; r.mkdir(); a = Aba.nova(r, c, senha); g = D.DialogoCompactar(a); g.show(); g._ir()
    assert ate(lambda: g.feito, 30), g.recado.text(); assert "% menor" in g.recado.text() and g.feito.stat().st_size < c.stat().st_size / 3; d = pymupdf.open(g.feito); assert bool(d.needs_pass) == bool(senha) and (not senha or d.authenticate(senha)); assert "texto fica" in d[0].get_text(); d.close()
    k = g.feito; g.reject(); assert not k.exists() and not g.entrada.exists(); a.fechar(True)

def test_numeros_e_marca_iguais_na_tela_e_no_pdf(app, tmp_path, pdf):
    r = tmp_path / "ab"; r.mkdir(); a = Aba.nova(r, pdf); a.aplicar(replace(a.estado, fixos={"num": {**X.NUM, "formato": "Página {n} de {t}", "da": 2, "primeiro": 5, "tam": 20.0}, "marca": {**X.MARCA, "texto": "Não copiar", "opac": .5}}), set()); telas = []
    for i in range(3): q = compor(a.acervo, a.estado, i, .5, a.imagens, "tela"); telas.append(np.array(Image.frombytes("RGBA", (q.width(), q.height()), bytes(q.constBits()), "raw", "BGRA").convert("L"), float))
    s = tmp_path / "s.pdf"; a.salvar(s); d = pymupdf.open(s); assert [("Página" in p.get_text()) for p in d] == [False, True, True] and "Página 6 de 6" in d[2].get_text() and all("Não copiar" in p.get_text() for p in d) and d[1].rotation == 90
    for t, p in zip(telas, d): x = np.array(Image.open(io.BytesIO(p.get_pixmap(matrix=pymupdf.Matrix(.5, .5)).tobytes("png"))).convert("L"), float); assert abs(x[:t.shape[0], :t.shape[1]] - t[:x.shape[0], :x.shape[1]]).mean() < 2.5
    d.close(); e = a.estado; assert Estado.de_json(e.para_json()).fixos == e.fixos; a.fechar(True); a = Aba.nova(r, s); assert a.estado.fixos == e.fixos and "Página" not in a.acervo.docs["base"][2].get_text() and not a.sujo
    a.salvar(tmp_path / "s2.pdf"); assert "Página 6 de 6" in pymupdf.open(tmp_path / "s2.pdf")[2].get_text(); a.acervo.gravar(a.estado, tmp_path / "s3.pdf", a.imagens, [2]); a.fechar(True)
    a = Aba.nova(r, tmp_path / "s3.pdf"); assert not a.estado.fixos and "Página 6 de 6" in a.acervo.docs["base"][0].get_text(); a.fechar(True)

def test_dialogos_de_numero_e_marca(j):
    d = D.DialogoNumeros(j.aba, 0, j); d._mudou(formato="{r}"); d._mostrar(); assert not d.previa.pixmap().isNull(); d._aplicar(); assert d.fixos["num"]["formato"] == "{r}" and [X.romano(n) for n in (4, 9, 14, 40)] == ["iv", "ix", "xiv", "xl"]
    m = D.DialogoMarca(j.aba, 0, j); m.texto.setCurrentText("日本"); m._mostrar(); assert not m.b_ok.isEnabled() and m.aviso.text(); m.texto.setCurrentText("CÓPIA"); m._mostrar(); assert m.b_ok.isEnabled()
    import editor.janela as jan; j._fixo(type("F", (), {"__init__": lambda s, *a: setattr(s, "fixos", d.fixos), "exec": lambda s: QDialog.Accepted})); assert j.aba.estado.fixos and j.aba.sujo; j.desfazer(); assert not j.aba.estado.fixos
