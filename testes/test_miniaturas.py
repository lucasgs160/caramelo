"""A miniatura dos PDFs no Explorador: o desenho e as falhas que levam ao ícone. Nada é registrado no Windows."""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "empacotar"))
import gerar  # noqa: E402

CARAMELO = (0xDB, 0x9A, 0x50)
ISS = (RAIZ / "empacotar" / "caramelo.iss").read_text("utf-8")


def perto(a, b, folga=6):
    return all(abs(x - y) <= folga for x, y in zip(a, b))


@pytest.fixture(scope="module")
def componente(tmp_path_factory):
    return gerar.miniaturas(tmp_path_factory.mktemp("m") / "José e #1 %20")  # a pasta da pessoa pode ter acento, espaço, # e %


@pytest.fixture(scope="module")
def chamar(tmp_path_factory):
    exe = tmp_path_factory.mktemp("c") / "chamar.exe"
    csc = Path(os.environ["SystemRoot"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    r = subprocess.run([csc, "/nologo", "/platform:x64", "/utf8output", f"/out:{exe}", "/r:System.Drawing.dll", RAIZ / "testes" / "ChamarMiniatura.cs"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout
    return exe


def pdf(caminho, l=595, a=842, **k):
    d = pymupdf.open()
    p = d.new_page(width=l, height=a)
    p.draw_rect((0, 0, l, a / 4), fill=(0, 0, 1), color=None)
    d.new_page().draw_rect((0, 0, 595, 842), fill=(1, 0, 0), color=None)
    d.save(caminho, **k)
    return caminho


def pedir(chamar, componente, arq, lado, sai):
    r = subprocess.run([chamar, componente, arq, str(lado), sai], capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout.strip()


def test_primeira_pagina_com_o_cachorro(chamar, componente, tmp_path):
    casos = [("retrato", 595, 842, 256), ("paisagem", 960, 540, 256), ("retrato", 595, 842, 48), ("retrato", 595, 842, 96), ("retrato", 595, 842, 1024)]
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda c: pedir(chamar, componente, pdf(tmp_path / f"{c[0]}{c[3]}.pdf", c[1], c[2]), c[3], tmp_path / f"{c[0]}{c[3]}.png"), casos))
    for (nome, l, a, lado), r in zip(casos, rs):
        assert r == (0, "transparencia 2"), nome
        im = Image.open(tmp_path / f"{nome}{lado}.png").convert("RGBA")
        assert im.size == (lado, lado)
        assert im.getpixel((0, 0))[3] == 0, "o fundo é transparente"
        k = .94 * lado / max(l, a)
        x, y = (lado - l * k) / 2, (lado - a * k) / 2
        meio = [im.getpixel((i, int(y + a * k * .3))) for i in range(lado)]
        fim = max(i for i, c in enumerate(meio) if c[3] == 255)
        assert perto(meio[fim], (0xBF, 0xA8, 0x8A, 255), 12), f"{nome} {lado}: a borda não fecha a página, {meio[fim]}"
        azul = im.getpixel((int(x + l * k * .3), int(y + a * k * .12)))
        assert perto(azul, (0, 0, 255, 255)), f"{nome} {lado}: faltou o alto da primeira página, {azul}"
        col = [i for i in range(lado) if any(perto(im.getpixel((i, j))[:3], CARAMELO) for j in range(lado // 3, lado, max(1, lado // 64)))]
        # a cabeça toma 160 dos 222 do desenho, e o desenho, 57% da miniatura
        assert col and abs((col[-1] - col[0]) / lado - .57 * 160 / 222) < .06, f"{nome} {lado}: tamanho do cachorro"


def test_letra_pequena_nao_vira_borrao(chamar, componente, tmp_path):
    """Desenhada direto no tamanho da miniatura, uma página comum de texto saía quase toda preta."""
    d = pymupdf.open()
    p = d.new_page()
    for i in range(70):
        p.insert_text((50, 60 + i * 11), "O relatorio descreve a consulta, os exames pedidos e a conduta. " * 2, fontsize=8)
    d.save(tmp_path / "texto.pdf")
    for lado in (48, 96, 256):
        assert pedir(chamar, componente, tmp_path / "texto.pdf", lado, tmp_path / "t.png")[0] == 0
        im = Image.open(tmp_path / "t.png").convert("L")
        alto = im.crop((int(lado * .24), int(lado * .1), int(lado * .76), int(lado * .4)))
        pontos = list(alto.getdata())
        assert sum(x < 60 for x in pontos) / len(pontos) < .02, f"{lado}: borrão preto"
        assert 120 < sum(pontos) / len(pontos) < 250, f"{lado}: o texto deveria aparecer cinza"


def test_sem_miniatura_fica_o_icone(chamar, componente, tmp_path):
    ruins = {"senha": pdf(tmp_path / "senha.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y"),
             "vazio": tmp_path / "vazio.pdf", "estragado": tmp_path / "estragado.pdf", "outra coisa": tmp_path / "outra.pdf"}
    ruins["vazio"].write_bytes(b"")
    ruins["estragado"].write_bytes(b"%PDF-1.7\n" + os.urandom(5000))
    ruins["outra coisa"].write_bytes(b"MZ" + bytes(5000))
    with ThreadPoolExecutor(4) as ex:
        rs = dict(zip(ruins, ex.map(lambda p: pedir(chamar, componente, p, 256, tmp_path / "nao.png"), ruins.values())))
    assert {k: r[0] for k, r in rs.items()} == dict.fromkeys(ruins, 3) and not (tmp_path / "nao.png").exists(), rs


def test_programa_termina_sem_cair(componente, tmp_path):
    """O leitor de PDF do Windows derruba o processo ao encerrar: o programa tem de sair antes."""
    b = pdf(tmp_path / "a.pdf").read_bytes()

    def um(entrada):
        r = subprocess.run([componente, "256"], input=entrada, capture_output=True, timeout=30)
        return r.returncode, r.stdout[:4]
    with ThreadPoolExecutor(4) as ex:
        assert set(ex.map(um, [b] * 8)) == {(0, b"\x89PNG")}
        assert set(ex.map(um, [b"", b"nada"])) == {(1, b"")}
    assert subprocess.run([componente], input=b"", timeout=10).returncode == 1


def test_mesmos_identificadores():
    cs = (RAIZ / "empacotar" / "miniaturas" / "Miniaturas.cs").read_text("utf-8")
    clsid = re.search(r'Guid\("([^"]+)"\)\]\s+public class Miniatura', cs)[1]
    do_windows = re.search(r'Guid\("([^"]+)"\)[^\n]+\s+interface IThumbnailProvider', cs)[1]
    assert f'#define Miniatura "{{{{{clsid}}}"' in ISS and f'#define TipoMiniatura "{{{{{do_windows.upper()}}}"' in ISS
    assert "Miniaturas, Version=1.0.0.0," in ISS and 'AssemblyVersion("1.0.0.0")' in cs


def test_icone_do_documento():
    im = Image.open(RAIZ / "editor" / "documento.ico")
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= im.info["sizes"]
    assert r"_internal\editor\documento.ico" in ISS and '"documento.ico"' in (RAIZ / "empacotar" / "caramelo.spec").read_text("utf-8")
