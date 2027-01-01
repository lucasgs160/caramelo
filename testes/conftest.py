import gc, os, sys, tempfile
from pathlib import Path
import pytest
os.environ.setdefault("EDITOR_PDF_DADOS", str(Path(tempfile.gettempdir()) / "editor-pdf-testes"))
os.environ.setdefault("CARAMELO_IDIOMA", "pt")  # os testes conferem os textos em português, seja qual for o Windows
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pymupdf

if sys.platform != "win32":  # o instalador, as miniaturas e a atualização de hoje são do Windows; o Linux ainda terá os dele
    collect_ignore = ["test_instalador.py", "test_miniaturas.py", "test_atualizar.py"]


def pytest_configure(config): config.addinivalue_line("markers", "so_windows: usa o scanner, a câmera, o menu do Explorador ou outra parte do Windows")


def pytest_collection_modifyitems(items):
    if sys.platform != "win32":
        for i in items:
            if i.get_closest_marker("so_windows"): i.add_marker(pytest.mark.skip(reason="só do Windows"))


@pytest.fixture(scope="session")
def app():
    from PySide6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def sem_restos():
    """Cada teste abandona a sua janela. Se a limpeza de memória a destruir na linha de execução de outro teste, o Qt cai."""
    yield
    gc.collect()


@pytest.fixture
def pdf(tmp_path):
    """3 páginas: comum, girada 90° e com recorte deslocado."""
    d = pymupdf.open()
    for i in range(3):
        p = d.new_page(width=600, height=800)
        p.insert_text((100, 200), f"Texto da pagina {i + 1}", fontsize=20)
        p.insert_text((100, 240), "Segunda linha menor", fontsize=9)
    d[1].set_rotation(90)
    d[2].set_cropbox(pymupdf.Rect(50, 100, 550, 700))
    c = tmp_path / "original.pdf"
    d.save(str(c)); d.close()
    return c


@pytest.fixture
def formulario(tmp_path):
    d = pymupdf.open(); d.new_page(); d.new_page(); p, q = d[0], d[1]
    def campo(pg, tipo, nome, r, **k):
        w = pymupdf.Widget(); w.field_type = tipo; w.field_name = nome; w.rect = pymupdf.Rect(r)
        for a, v in k.items(): setattr(w, a, v)
        pg.add_widget(w)
    campo(p, pymupdf.PDF_WIDGET_TYPE_TEXT, "nome", (50, 50, 300, 70))
    campo(p, pymupdf.PDF_WIDGET_TYPE_CHECKBOX, "aceito", (50, 90, 65, 105))
    campo(p, pymupdf.PDF_WIDGET_TYPE_COMBOBOX, "uf", (50, 120, 150, 140), choice_values=["MG", "SP", "RJ"])
    campo(q, pymupdf.PDF_WIDGET_TYPE_TEXT, "obs", (50, 50, 300, 150), field_flags=4096)
    c = tmp_path / "form.pdf"
    d.save(str(c)); d.close()
    return c
