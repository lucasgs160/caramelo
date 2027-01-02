# Receita do PyInstaller. Use empacotar/gerar.py ou, no Linux, empacotar/gerar_linux.py, que conferem e cortam o resultado.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

raiz, windows = Path(SPECPATH).parent, sys.platform == "win32"
a = Analysis(
    [str(raiz / "empacotar" / "entrada.py")],
    pathex=[str(raiz), str(raiz / "empacotar")],
    datas=[(str(raiz / "editor" / n), d) for n, d in (("icone.ico", "editor"), ("documento.ico", "editor"), ("icones", "editor/icones"), ("marca", "editor/marca"), ("idiomas", "editor/idiomas"))],
    binaries=collect_dynamic_libs("winrt") if windows else [],
    hiddenimports=collect_submodules("winrt") if windows else [],
    # O Caramelo não usa: análise de layout do PyMuPDF, ferramentas de teste e o que vem junto com elas.
    excludes=["pymupdf_layout", "pymupdf.layout", "pymupdf4llm", "networkx", "yaml", "tabulate", "pytest", "_pytest", "pygments",
              "psutil", "tkinter", "unittest", "pydoc", "setuptools", "pip", "ssl", "_ssl", "sqlite3", "PIL.ImageTk", "PIL._avif",
              "matplotlib", "pandas", "onnx", "onnxruntime.quantization", "onnxruntime.tools", "onnxruntime.transformers"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Caramelo" if windows else "caramelo", console=False, upx=False,
          **({"icon": str(raiz / "editor" / "icone.ico"), "version": str(raiz / "build" / "versao.txt")} if windows else {}))
COLLECT(exe, a.binaries, a.datas, name="Caramelo", upx=False)
