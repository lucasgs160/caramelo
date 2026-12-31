"""Validadores independentes de PDF/A e PDF/X, só para os testes. Nada é instalado no Windows.

Ficam em build/validadores, fora do Git. Para montar em outro computador, baixe para as pastas indicadas e rode este arquivo:
    java/     um Java 21 ou mais novo, descompactado (adoptium.net, pacote JRE .zip)
    verapdf/  verapdf-gf-installer.zip descompactado (software.verapdf.org)
    jhove/    jhove-1.34.jar (software.openpreservation.org)
O veraPDF confere a norma do PDF/A inteira. O JHOVE confere a estrutura do arquivo e só parte das regras do PDF/X-1a.
"""
import io
import re
import subprocess
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent / "build" / "validadores"
VERA, JHOVE = RAIZ / "verapdf" / "x", RAIZ / "jhove" / "x"
CONF = ('<?xml version="1.0" encoding="UTF-8"?><jhoveConfig version="1.0" xmlns="http://schema.openpreservation.org/ois/xml/ns/jhove/jhoveConfig">'
        "<jhoveHome>.</jhoveHome><defaultEncoding>utf-8</defaultEncoding><bufferSize>131072</bufferSize><mixVersion>2.0</mixVersion><sigBytes>1024</sigBytes>"
        "<module><class>edu.harvard.hul.ois.jhove.module.PdfModule</class></module></jhoveConfig>")


def _java():
    return next(RAIZ.glob("java/*/bin/java.exe"), None)


TEM = bool(_java() and any(VERA.glob("*.jar")) and any(JHOVE.glob("*.jar")))


def _rodar(*a) -> str:
    return subprocess.run([str(_java()), *map(str, a)], capture_output=True, timeout=100).stdout.decode("utf-8", "replace")


def pdfa(*arquivos) -> dict[str, tuple[str, str]]:
    """nome -> (nível, "" ou as regras que falharam). Todos de uma vez: abrir o Java é o que demora."""
    saida, r, nome = _rodar("-cp", VERA / "veraPDF_CLI-0.jar", "org.verapdf.apps.GreenfieldCliWrapper", "--format", "text", "-v", *arquivos), {}, ""
    for x in saida.splitlines():
        if m := re.match(r"(PASS|FAIL) (.*) (\w+)$", x):
            nome = Path(m[2]).name
            r[nome] = (m[3], "" if m[1] == "PASS" else "falhou")
        elif nome and x.startswith("  FAIL"):
            r[nome] = (r[nome][0], r[nome][1] + x[6:])
    return r


def pdfx(arquivo) -> tuple[str, str]:
    """(situação, perfis reconhecidos)."""
    conf = JHOVE.parent / "jhove.conf"
    if not conf.exists():
        conf.write_text(CONF, "utf-8")
    s = _rodar("-cp", ";".join(map(str, JHOVE.glob("*.jar"))), "edu.harvard.hul.ois.jhove.Jhove", "-c", conf, "-m", "PDF-hul", arquivo)
    pega = lambda k: (re.findall(rf"^\s*{k}: (.*?)\s*$", s, re.M) or [""])[0]  # noqa: E731
    return pega("Status"), pega("Profile")


def tirar(instalador: Path, destino: Path):
    """Os .jar de dentro de um instalador IzPack, sem executá-lo: eles estão um atrás do outro em cada pacote."""
    destino.mkdir(exist_ok=True)
    with zipfile.ZipFile(instalador) as z:
        for n in z.namelist():
            if "resources/packs/pack-" not in n:
                continue
            b, i = z.read(n), 0
            while (i := b.find(b"PK\3\4", i)) >= 0:
                fim = b.find(b"PK\5\6", i)
                while fim >= 0:
                    ate = fim + 22 + int.from_bytes(b[fim + 20:fim + 22], "little")
                    try:
                        with zipfile.ZipFile(io.BytesIO(b[i:ate])) as q:
                            if q.infolist()[0].header_offset == 0:
                                break
                    except (zipfile.BadZipFile, IndexError):
                        pass
                    fim = b.find(b"PK\5\6", fim + 4)
                if fim < 0:
                    break
                (destino / f"{n.rsplit('-', 1)[1].replace(' ', '_')}-{i}.jar").write_bytes(b[i:ate])
                i = ate


if __name__ == "__main__":
    tirar(next(RAIZ.glob("verapdf/*/verapdf-izpack-installer-*.jar")), VERA)
    tirar(next(RAIZ.glob("jhove/jhove-*.jar")), JHOVE)
    print("pronto")
