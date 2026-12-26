"""Gera o programa e os instaladores do Caramelo.

    .venv\\Scripts\\python.exe empacotar\\gerar.py            programa e instalador sem os modelos
    .venv\\Scripts\\python.exe empacotar\\gerar.py completo   também o instalador com os modelos
    .venv\\Scripts\\python.exe empacotar\\gerar.py programa   só o programa, em build\\Caramelo

O resultado fica na pasta instalador. A versão está em editor/__init__.py.
"""
import hashlib
import importlib.metadata as md
import os
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from editor import AUTOR, CODIGO, VERSAO  # noqa: E402

BUILD, SAIDA = RAIZ / "build", RAIZ / "instalador"
PROG = BUILD / "Caramelo"
MINIATURAS = BUILD / "miniaturas"
# Sobras que o PyInstaller leva junto e o Caramelo não carrega.
SOBRAS = ["pymupdf/layout", "pymupdf/mupdf-devel", "PySide6/opengl32sw.dll", "PySide6/Qt6Pdf.dll", "PySide6/Qt6Qml*.dll", "PySide6/Qt6Quick*.dll", "PySide6/Qt6OpenGL.dll",
          "PySide6/Qt6VirtualKeyboard.dll", "PySide6/plugins/imageformats/qpdf.dll", "PySide6/plugins/platforminputcontexts",
          "PySide6/plugins/tls/qopensslbackend.dll", "PySide6/plugins/tls/qcertonlybackend.dll", "PySide6/plugins/platforms/qminimal.dll",
          "PySide6/plugins/platforms/qdirect2d.dll", "PySide6/plugins/generic", "PySide6/plugins/networkinformation", "libcrypto-3*.dll",
          "libssl-3*.dll", "PySide6/translations"]
LEVADAS = ["PySide6_Essentials", "shiboken6", "pymupdf", "numpy", "pillow", "onnxruntime", "winrt-runtime", "pyinstaller"]


def rodar(*args):
    r = subprocess.run([str(a) for a in args], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        sys.exit(f"{r.stdout[-3000:]}\n{r.stderr[-3000:]}\nFalhou: {args[0]}")
    return r.stdout + r.stderr


def tamanho(p) -> float:
    return sum(f.stat().st_size for f in Path(p).rglob("*") if f.is_file()) / 1e6


def programa():
    BUILD.mkdir(exist_ok=True)
    n = tuple(int(x) for x in VERSAO.split(".")) + (0,)
    textos = {"FileDescription": "Caramelo", "ProductName": "Caramelo", "FileVersion": VERSAO, "ProductVersion": VERSAO,
              "OriginalFilename": "Caramelo.exe", "InternalName": "Caramelo"}
    (BUILD / "versao.txt").write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={n}, prodvers={n}), kids=[StringFileInfo([StringTable('041604B0', ["
        + ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in textos.items()) + "])]), VarFileInfo([VarStruct('Translation', [1046, 1200])])])",
        encoding="utf-8")
    # --clean: sem ele, um arquivo mudado há pouco já ficou de fora do programa
    rodar(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", BUILD, "--workpath", BUILD / "trabalho", RAIZ / "empacotar" / "caramelo.spec")


def miniaturas(pasta: Path = MINIATURAS) -> Path:
    """Compila as miniaturas dos PDFs com o que já vem no Windows.

    O nome leva um pedaço do conteúdo: o Windows pode estar usando o da versão anterior quando a nova é instalada.
    """
    win = Path(os.environ["SystemRoot"])
    net, tipos = win / "Microsoft.NET" / "Framework64" / "v4.0.30319", win / "System32" / "WinMetadata"
    fonte = RAIZ / "empacotar" / "miniaturas"
    refs = [*(tipos / f"Windows.{n}.winmd" for n in ("Data", "Foundation", "Storage", "UI")), net / "System.Runtime.WindowsRuntime.dll", "System.Drawing.dll",
            *(next((win / "Microsoft.NET" / "assembly" / "GAC_MSIL" / n).glob(f"*/{n}.dll")) for n in ("System.Runtime", "System.Runtime.InteropServices.WindowsRuntime"))]
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True)
    feito = pasta / "Miniaturas.exe"  # o nome com que o .NET o conhece, escrito também em caramelo.iss
    rodar(net / "csc.exe", "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/utf8output", f"/out:{feito}", f"/win32icon:{RAIZ / 'editor' / 'icone.ico'}",
          f"/resource:{fonte / 'cao.png'},cao.png", *(f"/reference:{r}" for r in refs), fonte / "Miniaturas.cs")
    return feito.rename(pasta / f"Miniaturas-{hashlib.sha256(feito.read_bytes()).hexdigest()[:8]}.exe")


def cortar():
    dentro = PROG / "_internal"
    print(f"gerado: {tamanho(PROG):.0f} MB")
    trad = dentro / "PySide6" / "translations"
    guarda = {n: (trad / n).read_bytes() for n in ("qtbase_pt_BR.qm", "qtbase_es.qm", "qtbase_fr.qm")}  # o inglês já vem no Qt
    for s in SOBRAS:
        for p in dentro.glob(s):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    trad.mkdir(parents=True, exist_ok=True)
    for n, b in guarda.items():
        (trad / n).write_bytes(b)
    lic = PROG / "licencas"
    lic.mkdir(exist_ok=True)
    for de, para in ((RAIZ / "LICENSE", "Caramelo - AGPL 3.txt"), (RAIZ / "MARCA.md", "Caramelo - nome e desenho.txt"),
                     (Path(sys.base_prefix) / "LICENSE.txt", "Python - LICENSE.txt"), *((f, f.name) for f in (RAIZ / "licencas").glob("*.txt"))):
        shutil.copyfile(de, lic / para)
    linhas = [f"Caramelo {VERSAO}, © 2026 {AUTOR}, sob a licença GNU AGPL 3.", *([f"Código-fonte: {CODIGO}"] if CODIGO else []), "",
              "O Caramelo usa estes projetos. O texto de cada licença está nesta pasta.", ""]
    for nome in LEVADAS:
        d = md.distribution(nome)
        linhas.append(f"- {nome} {d.version}: {d.metadata.get('License-Expression') or (d.metadata.get('License') or '').splitlines()[:1] or 'ver o texto'}")
        for f in d.files or []:
            if any(x in f.as_posix().upper() for x in ("LICENSE", "LICENCE", "COPYING", "NOTICE", "THIRDPARTY")) and f.suffix.lower() in ("", ".txt", ".md", ".rst"):
                if (o := Path(d.locate_file(f))).is_file():
                    shutil.copyfile(o, lic / f"{nome} - {f.name}{'' if f.suffix else '.txt'}")
    linhas += ["- Qt, PySide6 e shiboken6 são usados sob a LGPL 3; os arquivos deles estão em _internal\\PySide6 e podem ser trocados.", "- Fontes Boldonse e Bricolage Grotesque: SIL Open Font License, em _internal\\editor\\marca", "- Python: PSF License", "- Modelos ISNet e MobileSAM: Apache 2.0, baixados de https://github.com/danielgatis/rembg"]
    (lic / "LEIA-ME.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8-sig")
    print(f"depois dos cortes: {tamanho(PROG):.0f} MB em {PROG}")


def instalador(completo: bool):
    iscc = next((p for p in (Path(os.environ[v]) / s / "Inno Setup 6" / "ISCC.exe" for v, s in
                 (("LOCALAPPDATA", "Programs"), ("ProgramFiles(x86)", ""), ("ProgramFiles", ""))) if p.exists()), None)
    if not iscc:
        sys.exit("Falta o Inno Setup 6: https://jrsoftware.org/isdl.php")
    SAIDA.mkdir(exist_ok=True)
    mini, = MINIATURAS.glob("Miniaturas-*.exe")
    return subprocess.Popen([str(iscc), "/Qp", f"/DVersao={VERSAO}", f"/DMiniaturas={mini.name}", *(["/DCompleto"] if completo else []), str(RAIZ / "empacotar" / "caramelo.iss")], cwd=RAIZ)


if __name__ == "__main__":
    oque = sys.argv[1:]
    if "so-instalador" not in oque:
        programa()
        cortar()
        miniaturas()
    if "programa" not in oque:
        ps = [instalador(False)] + ([instalador(True)] if "completo" in oque else [])
        if any([p.wait() for p in ps]):
            sys.exit("O instalador não foi gerado.")
        for f in SAIDA.glob("*.exe"):
            print(f"{f.name}: {f.stat().st_size / 1e6:.0f} MB")
    if not CODIGO:
        print("ATENÇÃO: CODIGO está vazio em editor/__init__.py. Esta versão não procura atualizações: não a publique.")
