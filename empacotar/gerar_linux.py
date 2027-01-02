"""Gera o programa e os dois instaladores do Caramelo para Linux: o .deb e o AppImage. Só roda em Linux.

    python empacotar/idiomas_ocr.py && python empacotar/gerar_linux.py

O resultado fica na pasta instalador. Gere no sistema mais antigo que o Caramelo aceita (Ubuntu 22.04): o que é
feito em um novo não abre nos anteriores. A rotina está em .github/workflows/gerar-linux.yml.
"""
import fnmatch
import hashlib
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

import gerar
from gerar import AUTOR, BUILD, CODIGO, PROG, RAIZ, SAIDA, VERSAO, rodar, tamanho

DENTRO = PROG / "_internal"
SITE = "https://pdfcaramelo.com.br"
CONTATO = "289532223+lucasgs160@users.noreply.github.com"  # o mesmo endereço que já assina o código público
RUNTIME = ("https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64", "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d")

# Sobras que o PyInstaller leva junto e o Caramelo não carrega. A lista do Windows não serve: aqui, platforminputcontexts
# são os acentos do teclado, qopensslbackend é a conexão segura, e o Qt precisa do libQt6OpenGL para abrir a janela.
SOBRAS = ["pymupdf/layout", "pymupdf/mupdf-devel", "PySide6/Qt/qml", *(f"PySide6/Qt/lib/libQt6{n}*" for n in ("Pdf", "Qml", "Quick", "VirtualKeyboard", "EglFS", "EglFs")),
          *(f"PySide6/Qt/plugins/{n}" for n in ("generic", "networkinformation", "egldeviceintegrations", "imageformats/libqpdf.so", "tls/libqcertonlybackend.so",
                                                "platforminputcontexts/libqtvirtualkeyboardplugin.so", "platforms/libqeglfs.so", "platforms/libqlinuxfb.so",
                                                "platforms/libqminimal*.so", "platforms/libqvnc.so", "platforms/libqvkkhrdisplay.so"))]
# Bibliotecas que têm de ser as do sistema: conversam com a placa de vídeo, a impressora, as letras e a tela de cada um,
# ou recebem correções de segurança dele. À direita, o pacote que as traz no Debian e no Ubuntu.
SISTEMA = {
    "ld-linux-x86-64.so.2": "libc6 (>= 2.35)", **{f"lib{n}": "libc6 (>= 2.35)" for n in ("c.so.6", "m.so.6", "dl.so.2", "rt.so.1", "pthread.so.0", "util.so.1", "resolv.so.2")},
    "libstdc++.so.6": "libstdc++6 (>= 12)", "libgcc_s.so.1": "libgcc-s1", "libz.so.1": "zlib1g",
    "libGL.so.1": "libgl1", "libEGL.so.1": "libegl1", "libOpenGL.so.0": "libopengl0", "libGLX.so.0": "libglx0",
    "libX11.so.6": "libx11-6", "libX11-xcb.so.1": "libx11-xcb1", "libxcb.so.1": "libxcb1",
    **{f"libwayland-{n}": p for n, p in (("client.so.0", "libwayland-client0"), ("cursor.so.0", "libwayland-cursor0"), ("egl.so.1", "libwayland-egl1"))},
    "libfontconfig.so.1": "libfontconfig1", "libfreetype.so.6": "libfreetype6", "libdbus-1.so.3": "libdbus-1-3",
    **{f"lib{n}-2.0.so.0": "libglib2.0-0 | libglib2.0-0t64" for n in ("glib", "gobject", "gio", "gthread", "gmodule")},
    "libcups.so.2": "libcups2 | libcups2t64", "libssl.so.3": "libssl3 | libssl3t64", "libcrypto.so.3": "libssl3 | libssl3t64",
}
SEMPRE = {"libssl3 | libssl3t64", "ca-certificates"}  # o Qt os procura ao abrir a conexão, e por isso não aparecem na conferência
# No AppImage, estas vão dentro: o Fedora 45, por exemplo, não traz mais a versão 3, e o Qt não usa outra.
OPENSSL = ("libssl.so.3", "libcrypto.so.3")
OPCIONAIS = ("*/platformthemes/libqgtk3.so",)  # usa o GTK se o sistema tiver; sem ele, o Qt desenha as janelas de arquivo


def elfs(pasta: Path):
    for f in sorted(pasta.rglob("*")):
        if f.is_file() and not f.is_symlink():
            with open(f, "rb") as a:
                if a.read(4) == b"\x7fELF":
                    yield f


def precisa(f: Path) -> list[str]:
    return re.findall(r"\(NEEDED\).*\[(.+?)\]", rodar("readelf", "-dW", f))


def cortar():
    print(f"gerado: {tamanho(PROG):.0f} MB")
    trad = DENTRO / "PySide6" / "Qt" / "translations"
    for f in trad.iterdir():
        if f.name not in ("qtbase_pt_BR.qm", "qtbase_es.qm", "qtbase_fr.qm"):  # o inglês já vem no Qt
            f.unlink()
    for s in SOBRAS:
        for p in list(DENTRO.glob(s)):
            shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
    for p in list(DENTRO.rglob("*")):
        if p.name in SISTEMA:
            p.unlink()
    for p in list(DENTRO.rglob("*")):
        if p.is_symlink() and not p.exists():  # apontava para algo cortado
            p.unlink()
    for p in DENTRO.glob("libpython3*.so*"):  # mais da metade são dados para depurar o Python
        if not p.is_symlink():
            rodar("strip", "--strip-unneeded", p)
    while True:  # as bibliotecas que vieram do sistema de quem gera por causa de algo cortado
        usadas = {n for f in elfs(PROG) for n in precisa(f)}
        sobras = [f for f in elfs(DENTRO) if f.parent == DENTRO and f.name not in usadas and not f.name.startswith("libpython")]  # esta, o próprio programa carrega
        if not sobras:
            break
        for f in sobras:
            print("tirada:", f.name)
            f.unlink()


def conferir() -> set[str]:
    """Tudo o que o programa pede está dentro dele ou na lista do sistema? Devolve os pacotes que o .deb tem de exigir."""
    nomes, pacotes, falta = {p.name for p in PROG.rglob("*")}, set(SEMPRE), []
    for f in elfs(PROG):
        opcional = any(fnmatch.fnmatch(f.as_posix(), o) for o in OPCIONAIS)
        for n in precisa(f):
            if n in SISTEMA:
                pacotes.add(SISTEMA[n])
            elif n not in nomes and not opcional:
                falta.append(f"{f.relative_to(PROG)} pede {n}")
    if falta:
        sys.exit("Faltam bibliotecas no programa:\n" + "\n".join(falta))
    return pacotes


def licencas():
    gerar.licencas(PROG / "licencas", [n for n in gerar.LEVADAS if n != "winrt-runtime"],
                   ["- Arquivos de idioma do reconhecimento de texto (tessdata_fast, do projeto Tesseract): Apache 2.0, de https://github.com/tesseract-ocr/tessdata_fast, com uma linha de configuração a mais",
                    "- No AppImage, a parte que abre o arquivo: type2-runtime, MIT, de https://github.com/AppImage/type2-runtime",
                    "- Os textos que começam com \"sistema\" são das bibliotecas do Ubuntu que vão dentro do programa."])
    for f in elfs(DENTRO):
        if f.parent != DENTRO:
            continue
        r = subprocess.run(["dpkg", "-S", f"*/{f.name}"], capture_output=True, text=True)
        for pacote in {x.split(":")[0] for x in r.stdout.splitlines()}:
            licenca_do_sistema(pacote, PROG / "licencas")


def licenca_do_sistema(pacote: str, pasta: Path):
    if (c := Path("/usr/share/doc") / pacote / "copyright").is_file():
        shutil.copyfile(c, pasta / f"sistema - {pacote}.txt")


def arvore(raiz: Path):
    """usr/ como os dois formatos a levam."""
    from PIL import Image
    shutil.rmtree(raiz, ignore_errors=True)
    usr = raiz / "usr"
    shutil.copytree(PROG, usr / "lib" / "caramelo", symlinks=True)
    (usr / "bin").mkdir()
    (usr / "bin" / "caramelo").symlink_to("../lib/caramelo/caramelo")
    (usr / "share" / "applications").mkdir(parents=True)
    shutil.copyfile(RAIZ / "empacotar" / "linux" / "caramelo.desktop", usr / "share" / "applications" / "caramelo.desktop")
    ico = Image.open(RAIZ / "editor" / "icone.ico")
    for lado in (16, 24, 32, 48, 64, 128, 256):
        d = usr / "share" / "icons" / "hicolor" / f"{lado}x{lado}" / "apps"
        d.mkdir(parents=True)
        ico.ico.getimage((lado, lado)).save(d / "caramelo.png")
    for p in [raiz, *raiz.rglob("*")]:  # o que vale é isto, e não a permissão de quem gerou
        if not p.is_symlink():
            p.chmod(0o755 if p.is_dir() or p.name == "caramelo" or ".so" in p.name else 0o644)
    return usr


def deb(pacotes) -> Path:
    raiz = BUILD / "deb"
    usr = arvore(raiz)
    doc = usr / "share" / "doc" / "caramelo"
    doc.mkdir(parents=True)
    (doc / "copyright").write_text(f"Caramelo, © 2026 {AUTOR}, sob a licença GNU AGPL 3.\nCódigo-fonte: {CODIGO}\n\n"
                                   "As licenças do Caramelo e de tudo o que vai dentro dele estão em /usr/lib/caramelo/licencas.\n", encoding="utf-8")
    (raiz / "DEBIAN").mkdir()
    kb = sum(f.stat().st_size for f in usr.rglob("*") if f.is_file() and not f.is_symlink()) // 1024
    (raiz / "DEBIAN" / "control").write_text(
        f"Package: caramelo\nVersion: {VERSAO}\nArchitecture: amd64\nMaintainer: {AUTOR} <{CONTATO}>\nInstalled-Size: {kb}\n"
        f"Depends: {', '.join(sorted(pacotes))}\nSection: text\nPriority: optional\nHomepage: {SITE}\n"
        "Description: PDF reader and editor\n Reads, edits, signs and recognizes text in PDF files.\n Files stay on your computer.\n", encoding="utf-8")
    for p in (raiz / "DEBIAN", doc):
        p.chmod(0o755)
        for f in p.iterdir():
            f.chmod(0o644)
    feito = SAIDA / f"caramelo_{VERSAO}_amd64.deb"
    rodar("dpkg-deb", "--root-owner-group", "-Zxz", "--build", raiz, feito)
    return feito


def appimage() -> Path:
    """Um AppImage é o programa que o abre (o runtime) seguido de um disco comprimido com o Caramelo."""
    endereco, soma = RUNTIME
    runtime = urllib.request.urlopen(endereco, timeout=60).read()
    if hashlib.sha256(runtime).hexdigest() != soma:
        sys.exit("o runtime do AppImage não confere")
    raiz = BUILD / "AppDir"
    usr = arvore(raiz)
    programa = usr / "lib" / "caramelo"
    for n in OPENSSL:
        shutil.copyfile(Path("/usr/lib/x86_64-linux-gnu") / n, programa / "_internal" / n)
        (programa / "_internal" / n).chmod(0o755)
    licenca_do_sistema("libssl3", programa / "licencas")
    (raiz / "AppRun").symlink_to("usr/lib/caramelo/caramelo")
    shutil.copyfile(usr / "share" / "applications" / "caramelo.desktop", raiz / "caramelo.desktop")
    shutil.copyfile(usr / "share" / "icons" / "hicolor" / "256x256" / "apps" / "caramelo.png", raiz / "caramelo.png")
    (raiz / ".DirIcon").symlink_to("caramelo.png")
    disco = BUILD / "caramelo.squashfs"
    rodar("mksquashfs", raiz, disco, "-noappend", "-root-owned", "-comp", "zstd", "-Xcompression-level", "19", "-no-progress")
    feito = SAIDA / f"Caramelo-{VERSAO}-x86_64.AppImage"
    feito.write_bytes(runtime + disco.read_bytes())
    feito.chmod(0o755)
    return feito


if __name__ == "__main__":
    if sys.platform != "linux":
        sys.exit("Este gerador só roda em Linux. O do Windows é empacotar/gerar.py.")
    idiomas = RAIZ / "build" / "tessdata"
    if len(list(idiomas.glob("*.traineddata"))) != 4:
        sys.exit("Faltam os idiomas do reconhecimento de texto: rode antes empacotar/idiomas_ocr.py")
    os.umask(0o022)
    gerar.programa()
    cortar()
    pacotes = conferir()
    shutil.copytree(idiomas, PROG / "tessdata", dirs_exist_ok=True)
    licencas()
    print(f"depois dos cortes: {tamanho(PROG):.0f} MB em {PROG}\nexige: {', '.join(sorted(pacotes))}")
    for f in sorted((p for p in PROG.rglob("*") if p.is_file() and not p.is_symlink()), key=lambda p: -p.stat().st_size)[:12]:
        print(f"  {f.stat().st_size / 1e6:6.1f} MB {f.relative_to(PROG)}")
    SAIDA.mkdir(exist_ok=True)
    for f in (deb(pacotes), appimage()):
        print(f"{f.name}: {f.stat().st_size / 1e6:.0f} MB, SHA-256 {hashlib.sha256(f.read_bytes()).hexdigest()}")
