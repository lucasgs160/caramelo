"""Prova o programa gerado, de fora, como a pessoa usaria. Uso: provar.py caminho\\Caramelo.exe

Cada parte roda com dados próprios e temporários. As funções internas são exercidas por --provar, que
só existe para isto e só age sobre a pasta indicada.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

exe = Path(sys.argv[1]).resolve()
base = Path(tempfile.mkdtemp(prefix="caramelo-prova-"))
FALSOS = ["rundll32.exe", "Caramelo.exe", "python314.dll", "python3.dll", "Qt6Core.dll", "Qt6Gui.dll", "version.dll", "dwmapi.dll", "uxtheme.dll", "winmm.dll",
          "netapi32.dll", "userenv.dll", "wtsapi32.dll", "d3d11.dll", "dxgi.dll", "cryptbase.dll", "profapi.dll", "vcruntime140.dll", "msvcp140.dll", "onnxruntime.dll"]


def ambiente(nome):
    d = base / nome
    d.mkdir()
    # sem nada do Python deste computador no caminho
    e = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV", "QT_"))}
    return d, {**e, "PATH": r"C:\Windows\System32;C:\Windows", "LOCALAPPDATA": str(d), "EDITOR_PDF_DADOS": str(d / "dados"), "CARAMELO_IDIOMA": "pt"}


def funcoes():
    d, e = ambiente("funcoes")
    modelos = Path(__file__).resolve().parent.parent / "modelos"
    if modelos.exists():
        (d / "Caramelo" / "modelos").mkdir(parents=True)
        for m in (*modelos.glob("*.onnx"), *modelos.glob("gsdll64-*.dll")):
            shutil.copyfile(m, d / "Caramelo" / "modelos" / m.name)
    r = subprocess.run([str(exe), "--provar", str(d)], env=e, cwd=d, timeout=100)
    f = d / "resultado.json"
    itens = json.loads(f.read_text("utf-8")) if f.exists() else {"abriu": "não respondeu"}
    return {**itens, "saída": "ok" if r.returncode == 0 else str(r.returncode)}


def segunda_abertura():
    """Um PDF aberto pelo Windows com o Caramelo já aberto vai para a mesma janela."""
    d, e = ambiente("segunda")
    # a pasta de onde o PDF é aberto traz programas e bibliotecas falsos, com nomes que o Windows costuma procurar
    baixados = d / "baixados"
    baixados.mkdir()
    for falso in FALSOS:
        (baixados / falso).write_bytes(b"MZ falso")
    pdfs = []
    for n in ("um", "dois"):
        p = baixados / f"{n} ação.pdf"
        p.write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj "
                      b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]>>endobj trailer<</Root 1 0 R>>")
        pdfs.append(str(p))

    def abas():
        return len([x for x in (d / "dados" / "abas").glob("*") if (x / "base.pdf").exists()]) if (d / "dados" / "abas").exists() else 0

    def espera(cond):
        t = time.time()
        while not cond() and time.time() - t < 30:
            time.sleep(.1)
        return cond()
    p = subprocess.Popen([str(exe), pdfs[0]], env=e, cwd=baixados)
    try:
        if not espera(lambda: abas() == 1):
            return {"primeiro PDF": "não abriu"}
        t = time.time()
        q = subprocess.run([str(exe), pdfs[1]], env=e, cwd=baixados, timeout=30)
        t = time.time() - t
        ok = espera(lambda: abas() == 2)

        def saiu():  # o Windows não deixa mudar o nome da pasta em que um programa está
            if baixados.exists():
                try:
                    baixados.rename(d / "outra")
                except OSError:
                    return False
            return True
        return {"segundo PDF na mesma janela": "ok" if ok and q.returncode == 0 and p.poll() is None else "falhou", "tempo da entrega": f"ok ({t:.1f} s)",
                "ataque: arquivos falsos na pasta do PDF": "ok" if espera(saiu) else "o app continua usando a pasta do PDF",
                "erros.log": "ok" if not (d / "dados" / "erros.log").exists() else (d / "dados" / "erros.log").read_text("utf-8")}
    finally:
        p.kill()
        p.wait()


def janelas(pid) -> list[str]:
    """Os títulos das janelas que o processo está mostrando."""
    u, achados = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def ver(h, _):
        n, t = ctypes.c_ulong(), ctypes.create_unicode_buffer(200)
        u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(n))
        u.GetWindowTextW(ctypes.c_void_p(h), t, 200)
        if n.value == pid and u.IsWindowVisible(ctypes.c_void_p(h)):
            achados.append(t.value)
        return True
    u.EnumWindows(ver, None)
    return achados


def programas() -> list[int]:
    """Os processos deste Caramelo que está sendo provado, pelo caminho: a pessoa pode estar usando o dela."""
    k, ids, n, achados = ctypes.windll.kernel32, (ctypes.c_ulong * 4096)(), ctypes.c_ulong(), []
    k.OpenProcess.restype = ctypes.c_void_p
    ctypes.windll.psapi.EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(n))
    for pid in ids[:n.value // 4]:
        if h := k.OpenProcess(0x1000, False, pid):  # só consulta
            b, tam = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
            if k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, b, ctypes.byref(tam)) and b.value.lower() == str(exe).lower():
                achados.append(pid)
            k.CloseHandle(ctypes.c_void_p(h))
    return achados


def botao_direito():
    """Juntar oito PDFs pelo Explorador com o Caramelo fechado: o Windows chama o ajudante oito vezes, e o Caramelo abre uma vez."""
    d, e = ambiente("direito")
    pdfs = []
    for n in range(8):
        p = d / f"parte {n} & ação.pdf"
        p.write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj "
                      b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]>>endobj trailer<</Root 1 0 R>>")
        pdfs.append(p)
    # com o nome abreviado, como o Windows dá a quem tem nome de usuário comprido (C:\\Users\\NOMECO~1)
    curta = ctypes.create_unicode_buffer(1024)
    temp = curta.value if ctypes.windll.kernel32.GetShortPathNameW(str(d), curta, 1024) else str(d)
    e |= {"TEMP": temp, "TMP": temp}
    antes = programas()
    t = time.time()
    ps = [subprocess.Popen([str(exe.parent / "_internal" / "CarameloMenu.exe"), "--fazer", "juntar", str(p)], env=e, cwd=d) for p in pdfs]
    nossos = []
    try:
        abertas = []
        while time.time() - t < 40 and not abertas:
            time.sleep(.2)
            nossos = [p for p in programas() if p not in antes]
            abertas = [p for p in nossos if "Juntar em um PDF" in janelas(p)]
        t = time.time() - t
        certo = len(abertas) == 1 and all(p.wait(10) == 0 for p in ps) and not list((d / "CarameloMenu").iterdir())
        return {"botão direito: oito arquivos, uma janela": f"ok ({t:.1f} s)" if certo else f"janelas de juntar: {len(abertas)}",
                "botão direito: erros.log": "ok" if not (d / "dados" / "erros.log").exists() else (d / "dados" / "erros.log").read_text("utf-8")}
    finally:
        for p in ps:
            p.kill()
            p.wait()
        for p in nossos:
            if p in programas():
                os.kill(p, 9)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    with ThreadPoolExecutor() as ex:
        partes = [ex.submit(f) for f in (funcoes, segunda_abertura)]
        tudo = {k: v for p in partes for k, v in p.result().items()}
    tudo |= botao_direito()  # sozinha: ela conta os programas abertos
    for k, v in tudo.items():
        print(f"{'  ' if v.startswith('ok') else '!!'} {k}: {v}")
    ruins = [k for k, v in tudo.items() if not v.startswith("ok")]
    print("TUDO CERTO" if not ruins else f"FALHAS: {ruins}")
    shutil.rmtree(base, ignore_errors=True)
    sys.exit(bool(ruins))
