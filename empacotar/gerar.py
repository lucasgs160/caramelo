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
import sysconfig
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


def menu(pasta: Path = PROG / "_internal") -> Path:
    """Compila, com o que já vem no Windows, o que reúne os arquivos escolhidos no Explorador (menu\\Menu.cs)."""
    feito = pasta / "CarameloMenu.exe"
    versao = BUILD / "versao-menu.cs"
    versao.write_text(f'[assembly: System.Reflection.AssemblyVersion("{VERSAO}")]\n', encoding="utf-8")
    rodar(Path(os.environ["SystemRoot"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe", "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/utf8output",
          f"/out:{feito}", f"/win32icon:{RAIZ / 'editor' / 'icone.ico'}", RAIZ / "empacotar" / "menu" / "Menu.cs", versao)
    return feito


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
    licencas(PROG / "licencas", LEVADAS, ["- Ghostscript, para PDF/A e PDF/X: AGPL 3, da Artifex, baixado de https://github.com/ArtifexSoftware/ghostpdl-downloads"])
    print(f"depois dos cortes: {tamanho(PROG):.0f} MB em {PROG}")


def licencas(lic: Path, levadas, mais=()):
    """Junta os textos das licenças do que vai no programa. `mais`: linhas para o LEIA-ME."""
    lic.mkdir(exist_ok=True)
    python = next(p for p in (Path(sys.base_prefix) / "LICENSE.txt", Path(sysconfig.get_path("stdlib")) / "LICENSE.txt") if p.exists())
    for de, para in ((RAIZ / "LICENSE", "Caramelo - AGPL 3.txt"), (RAIZ / "MARCA.md", "Caramelo - nome e desenho.txt"),
                     (python, "Python - LICENSE.txt"), *((f, f.name) for f in (RAIZ / "licencas").glob("*.txt"))):
        shutil.copyfile(de, lic / para)
    linhas = [f"Caramelo {VERSAO}, © 2026 {AUTOR}, sob a licença GNU AGPL 3.", *([f"Código-fonte: {CODIGO}"] if CODIGO else []), "",
              "O Caramelo usa estes projetos. O texto de cada licença está nesta pasta.", ""]
    for nome in levadas:
        d = md.distribution(nome)
        linhas.append(f"- {nome} {d.version}: {d.metadata.get('License-Expression') or (d.metadata.get('License') or '').splitlines()[:1] or 'ver o texto'}")
        for f in d.files or []:
            if any(x in f.as_posix().upper() for x in ("LICENSE", "LICENCE", "COPYING", "NOTICE", "THIRDPARTY")) and f.suffix.lower() in ("", ".txt", ".md", ".rst"):
                if (o := Path(d.locate_file(f))).is_file():
                    shutil.copyfile(o, lic / f"{nome} - {f.name}{'' if f.suffix else '.txt'}")
    linhas += ["- Qt, PySide6 e shiboken6 são usados sob a LGPL 3; os arquivos deles estão em _internal/PySide6 e podem ser trocados.", "- Fontes Boldonse e Bricolage Grotesque: SIL Open Font License, em _internal/editor/marca", "- Python: PSF License", "- Modelos ISNet e MobileSAM: Apache 2.0, baixados de https://github.com/danielgatis/rembg", *mais]
    (lic / "LEIA-ME.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8-sig" if os.name == "nt" else "utf-8")


def lista_de_extras(destino: Path, arquivos=None, origem=None):
    """Escreve para o instalador o que está em editor/extras.py e recorte.py: nomes nos quatro idiomas, endereços e SHA-256."""
    os.environ["CARAMELO_IDIOMA"] = "pt"  # o texto em português é a chave das traduções
    from editor import extras, idioma, recorte
    arquivos = arquivos or recorte.ARQUIVOS
    textos, casos, enderecos, depois, copias, n = [], [], [], [], [], 0
    for k, e in enumerate(extras.EXTRAS):
        mb = round(sum(arquivos[a][0] for a in e.arquivos) / 1e6)
        textos += [f"{i}.Extra{k}={idioma.ler(i).get(e.nome, e.nome)} ({mb} {'Mo' if i == 'fr' else 'MB'})" for i in idioma.NOMES]
        for a in e.arquivos:
            tam, soma = arquivos[a]
            casos.append(f"    {n}: begin Extra := {k}; Nome := '{a}'; Tamanho := {tam}; Soma := '{soma}'; end;")
            enderecos.append(f"    {n}: Result := '{origem + a if origem else recorte.endereco(a)}';")
            if a in recorte.DEPOIS:
                depois.append("    {}: begin Nome := '{}'; Tamanho := {}; end;".format(n, *recorte.DEPOIS[a]))
            copias.append(f'Source: "{{tmp}}\\{a}"; DestDir: "{{#PastaDosExtras}}"; Flags: external ignoreversion skipifsourcedoesntexist uninsneveruninstall')
            n += 1
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("\n".join([
        "[CustomMessages]", "; Gerado por empacotar\\gerar.py a partir de editor\\extras.py e recorte.py. Não edite.", *textos, "[Files]", *copias, "[Code]", "const",
        f"  EXTRAS = {len(extras.EXTRAS)};", f"  ARQUIVOS = {n};", "",
        "function ChaveDoExtra(E: Integer): String;", "begin", "  case E of", *(f"    {k}: Result := '{e.chave}';" for k, e in enumerate(extras.EXTRAS)), "  end;", "end;", "",
        "procedure ArquivoDoExtra(A: Integer; var Extra: Integer; var Nome: String; var Tamanho: Int64; var Soma: String);", "begin", "  case A of", *casos, "  end;", "end;", "",
        "function EnderecoDoArquivo(A: Integer): String;", "begin", "  case A of", *enderecos, "  end;", "end;", "",
        "// o que fica no lugar do arquivo baixado depois do primeiro uso; vazio se é ele mesmo",
        "procedure DepoisDoArquivo(A: Integer; var Nome: String; var Tamanho: Int64);", "begin", "  Nome := '';", "  Tamanho := 0;", "  case A of", *depois, "  else", "  end;", "end;", ""]),
        encoding="utf-8-sig")


def instalador(completo: bool):
    iscc = next((p for p in (Path(os.environ[v]) / s / "Inno Setup 6" / "ISCC.exe" for v, s in
                 (("LOCALAPPDATA", "Programs"), ("ProgramFiles(x86)", ""), ("ProgramFiles", ""))) if p.exists()), None)
    if not iscc:
        sys.exit("Falta o Inno Setup 6: https://jrsoftware.org/isdl.php")
    SAIDA.mkdir(exist_ok=True)
    lista_de_extras(BUILD / "extras-lista.iss")
    mini, = MINIATURAS.glob("Miniaturas-*.exe")
    return subprocess.Popen([str(iscc), "/Qp", f"/DVersao={VERSAO}", f"/DMiniaturas={mini.name}", f"/DListaDeExtras={BUILD / 'extras-lista.iss'}", *(["/DCompleto"] if completo else []), str(RAIZ / "empacotar" / "caramelo.iss")], cwd=RAIZ)


if __name__ == "__main__":
    oque = sys.argv[1:]
    if "so-instalador" not in oque:
        programa()
        cortar()
        menu()
        miniaturas()
    if "programa" not in oque:
        ps = [instalador(False)] + ([instalador(True)] if "completo" in oque else [])
        if any([p.wait() for p in ps]):
            sys.exit("O instalador não foi gerado.")
        for f in SAIDA.glob("*.exe"):
            print(f"{f.name}: {f.stat().st_size / 1e6:.0f} MB")
    if not CODIGO:
        print("ATENÇÃO: CODIGO está vazio em editor/__init__.py. Esta versão não procura atualizações: não a publique.")
