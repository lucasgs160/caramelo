# Receita do PyInstaller. Use empacotar/gerar.py, que confere e corta o resultado.
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

raiz = Path(SPECPATH).parent
a = Analysis(
    [str(raiz / "empacotar" / "entrada.py")],
    pathex=[str(raiz), str(raiz / "empacotar")],
    datas=[(str(raiz / "editor" / n), d) for n, d in (("icone.ico", "editor"), ("documento.ico", "editor"), ("icones", "editor/icones"), ("marca", "editor/marca"), ("idiomas", "editor/idiomas"))],
    binaries=collect_dynamic_libs("winrt"),
    hiddenimports=collect_submodules("winrt"),
    # O Caramelo não usa: análise de layout do PyMuPDF, ferramentas de teste e o que vem junto com elas.
    excludes=["pymupdf_layout", "pymupdf.layout", "pymupdf4llm", "networkx", "yaml", "tabulate", "pytest", "_pytest", "pygments",
              "psutil", "tkinter", "unittest", "pydoc", "setuptools", "pip", "ssl", "_ssl", "sqlite3", "PIL.ImageTk", "PIL._avif",
              "matplotlib", "pandas", "onnx", "onnxruntime.quantization", "onnxruntime.tools", "onnxruntime.transformers"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Caramelo", console=False, upx=False,
          icon=str(raiz / "editor" / "icone.ico"), version=str(raiz / "build" / "versao.txt"))
COLLECT(exe, a.binaries, a.datas, name="Caramelo", upx=False)
