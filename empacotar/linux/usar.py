"""Usa o Caramelo instalado em Linux como uma pessoa usaria, com teclado, gerenciador de arquivos, duas telas e impressora.

    python3 empacotar/linux/usar.py gnome|x11

Nada aqui fala com o Caramelo por dentro: só teclas, janelas, área de transferência e o papel que sai. "gnome" abre a área de
trabalho do Ubuntu (Wayland), sem monitor; "x11" usa o Thunar e o Openbox. Só para a rotina do GitHub: muda preferências da conta.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

BASE = Path("/tmp/usar")
FOTOS = Path("/tmp/provas")
TELAS = ((1366, 768), (1280, 720))
# códigos das teclas no teclado brasileiro, com acentos que esperam a letra seguinte
T = {"esc": 1, "e": 18, "o": 24, "p": 25, "´": 26, "enter": 28, "ctrl": 29, "a": 30, "f": 33, "ç": 39, "~": 40, "shift": 42, "c": 46, "espaco": 57, "f5": 63, "direita": 106}
resultado = {}


def rodar(*a, **k):
    return subprocess.run([str(x) for x in a], capture_output=True, text=True, timeout=30, **k).stdout.strip()


def ate(cond, seg=20):
    fim = time.time() + seg
    while not (r := cond()) and time.time() < fim:
        time.sleep(.3)
    return r


def pdf(arq: Path, paginas):
    """Um PDF pequeno e correto, com uma frase por página."""
    n = len(paginas)
    objs = ["<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count {n}/Kids[{' '.join(f'{4 + 2 * i} 0 R' for i in range(n))}]>>",
            "<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding>>"]
    for i, t in enumerate(paginas):
        s = f"BT /F 40 Tf 60 600 Td ({t}) Tj ET"
        objs += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F 3 0 R>>>>/Contents {5 + 2 * i} 0 R>>", f"<</Length {len(s)}>>stream\n{s}\nendstream"]
    b, onde = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        onde.append(len(b))
        b += f"{i} 0 obj{o}endobj\n".encode("latin-1")
    x = len(b)
    b += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010} 00000 n \n" for o in onde) + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{x}\n%%EOF").encode()
    arq.parent.mkdir(parents=True)
    arq.write_bytes(b)


class X11:
    arquivos = "thunar"

    def __init__(self):
        (l1, a1), (l2, a2) = TELAS
        os.environ["DISPLAY"] = ":9"
        subprocess.Popen(["Xvfb", ":9", "-screen", "0", f"{l1 + l2}x{max(a1, a2)}x24", "+extension", "RANDR"], stderr=subprocess.DEVNULL)
        time.sleep(2)
        rodar("xrandr", "--setmonitor", "uma", f"{l1}/361x{a1}/203+0+0", "screen")
        rodar("xrandr", "--setmonitor", "outra", f"{l2}/338x{a2}/190+{l1}+0", "none")
        print(rodar("xrandr", "--listmonitors"))
        rodar("setxkbmap", "br")
        subprocess.Popen(["openbox"], stderr=subprocess.DEVNULL)
        time.sleep(1)

    def tecla(self, codigo, desce):
        rodar("xdotool", "keydown" if desce else "keyup", codigo + 8)

    def janelas(self):
        ativa = int(rodar("xdotool", "getactivewindow") or 0)
        r = []
        for x in rodar("wmctrl", "-lGx").splitlines():
            i, _, x0, _, larg, _, classe, _, *titulo = x.split(None, 8)
            estado = rodar("xprop", "-id", i, "_NET_WM_STATE")
            r.append({"id": i, "classe": classe.split(".")[-1].lower(), "titulo": " ".join(titulo), "tela": int(int(x0) + int(larg) // 2 >= TELAS[0][0]), "cheia": "FULLSCREEN" in estado, "foco": int(i, 16) == ativa})
        return r

    def copiado(self):
        return rodar("xclip", "-selection", "clipboard", "-o")

    def foto(self, nome):
        rodar("import", "-window", "root", FOTOS / f"{nome}.png")


class Gnome:
    arquivos = "org.gnome.nautilus"

    def __init__(self):
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        os.environ |= {"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "WAYLAND_DISPLAY": "wayland-9", "GDK_BACKEND": "wayland"}
        for esquema, chave, valor in (("org.gnome.desktop.input-sources", "sources", "[('xkb', 'br')]"), ("org.gnome.desktop.interface", "enable-animations", "false"),
                                      ("org.gnome.shell", "welcome-dialog-last-shown-version", "'999'"), ("org.gnome.desktop.session", "idle-delay", "0")):
            rodar("gsettings", "set", esquema, chave, valor)
        telas = [x for larg, alt in TELAS for x in ("--virtual-monitor", f"{larg}x{alt}")]
        subprocess.Popen(["gnome-shell", "--headless", "--wayland", "--wayland-display=wayland-9", "--unsafe-mode", *telas], stdout=open("/tmp/gnome.txt", "w"), stderr=subprocess.STDOUT)
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        if not ate(lambda: self.js("1") == 1, 60):
            print(Path("/tmp/gnome.txt").read_text()[-5000:])
            sys.exit("::error::o GNOME não abriu")
        print(rodar("gnome-shell", "--version"), "telas:", self.js("global.display.get_n_monitors()"))
        self.js("Main.overview.hide()")
        os.environ.pop("DISPLAY", None)
        self.sessao, = self.chamar("org.gnome.Mutter.RemoteDesktop", "/org/gnome/Mutter/RemoteDesktop", "org.gnome.Mutter.RemoteDesktop", "CreateSession")
        self.chamar("org.gnome.Mutter.RemoteDesktop", self.sessao, "org.gnome.Mutter.RemoteDesktop.Session", "Start")

    def chamar(self, nome, obj, interface, metodo, args=None):
        return self.bus.call_sync(nome, obj, interface, metodo, args, None, self.Gio.DBusCallFlags.NONE, 10000, None).unpack()

    def js(self, codigo):
        """O que o próprio GNOME responde sobre as janelas."""
        try:
            ok, r = self.chamar("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", self.GLib.Variant("(s)", (codigo,)))
        except self.GLib.Error:
            return None
        if not ok:
            print("o GNOME recusou:", codigo[:80], r[:200])
        return json.loads(r) if ok and r else None

    def tecla(self, codigo, desce):
        self.chamar("org.gnome.Mutter.RemoteDesktop", self.sessao, "org.gnome.Mutter.RemoteDesktop.Session", "NotifyKeyboardKeycode", self.GLib.Variant("(ub)", (codigo, desce)))

    def janelas(self):
        return self.js("global.get_window_actors().map(a => a.meta_window).map(w => ({id: w.get_id(), classe: (w.get_wm_class() || '').toLowerCase(), titulo: w.get_title() || '', "
                       "tela: w.get_monitor(), cheia: w.is_fullscreen(), foco: w.has_focus()}))") or []

    def copiado(self):
        self.js("const S = imports.gi.St; global.copiado = ''; S.Clipboard.get_default().get_text(S.ClipboardType.CLIPBOARD, (_, t) => { global.copiado = t; }); 1")
        time.sleep(.5)
        return self.js("global.copiado") or ""

    def foto(self, nome):
        self.chamar("org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot", "Screenshot", self.GLib.Variant("(bbs)", (False, False, str(FOTOS / f"{nome}.png"))))


def teclar(*ts, com=()):
    for c in com:
        m.tecla(T[c], True)
    for t in ts:
        m.tecla(T[t], True)
        time.sleep(.04)
        m.tecla(T[t], False)
        time.sleep(.08)
    for c in reversed(com):
        m.tecla(T[c], False)
    time.sleep(.3)


def caramelo(**quer):
    return [j for j in m.janelas() if j["classe"] == "caramelo" and all(j[k] == v for k, v in quer.items())]


def item(nome):
    def faz(fn):
        try:
            resultado[nome] = fn() or "ok"
        except Exception as e:
            resultado[nome] = f"{type(e).__name__}: {e}"
            print("janelas:", m.janelas())
        try:
            m.foto(f"{ambiente}-{len(resultado):02}")
        except Exception as e:
            print("sem foto:", e)
        print("  " if resultado[nome].startswith("ok") else "!!", f"{nome}: {resultado[nome]}", flush=True)
    return faz


def abrir_pela_pasta(arq: Path):
    """Como quem dá dois cliques: abre a pasta, escolhe o arquivo e aperta Enter."""
    antes = {j["id"] for j in m.janelas()}
    subprocess.Popen(["nautilus", "--new-window", str(arq.parent)] if ambiente == "gnome" else ["thunar", str(arq.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert ate(lambda: [j for j in m.janelas() if j["classe"] == m.arquivos and j["foco"] and j["id"] not in antes]), "a pasta não abriu na frente"
    time.sleep(2)
    teclar("a", com=("ctrl",))
    teclar("enter")


if __name__ == "__main__":
    ambiente = sys.argv[1]
    subprocess.run(["rm", "-rf", BASE])
    FOTOS.mkdir(exist_ok=True)
    primeiro, segundo = BASE / "uma pasta" / "primeiro ação.pdf", BASE / "outra" / "segundo.pdf"
    pdf(primeiro, ["Primeiro", "Nada", "A ação é aqui"])
    pdf(segundo, ["Folha um", "Folha dois", "Folha tres"])
    m = Gnome() if ambiente == "gnome" else X11()
    rodar("gio", "mime", "application/pdf", "caramelo.desktop")  # a pessoa escolheu o Caramelo para abrir PDFs

    @item("abrir um PDF pelo gerenciador de arquivos")
    def _():
        abrir_pela_pasta(primeiro)
        assert ate(lambda: [j for j in caramelo(foco=True) if j["titulo"].startswith("primeiro ação.pdf")]), "o Caramelo não abriu na frente com o PDF"

    @item("acentos do teclado")
    def _():
        time.sleep(1)
        teclar("f", com=("ctrl",))
        teclar("a", "ç", "~", "a", "o", "espaco", "´", "e")
        teclar("a", com=("ctrl",))
        teclar("c", com=("ctrl",))
        t = m.copiado()
        assert t == "ação é", f"digitei 'ação é' e saiu {t!r}"

    @item("segundo PDF: a janela aberta vem para a frente")
    def _():
        abrir_pela_pasta(segundo)
        assert ate(lambda: [j for j in caramelo() if j["titulo"].startswith("segundo.pdf")]), "o segundo PDF não abriu"
        assert len(caramelo()) == 1, "abriu outra janela"
        assert ate(lambda: caramelo(foco=True), 5), "abriu, mas ficou atrás da outra janela"

    @item("apresentar em duas telas")
    def _():
        if not caramelo(foco=True):
            return "não deu para testar: a janela ficou atrás"
        teclar("f5", com=("shift",))
        cheias = ate(lambda: len(c := caramelo(cheia=True)) == 2 and c, 10)
        assert cheias, "não abriu uma janela inteira em cada tela"
        assert {j["tela"] for j in cheias} == {0, 1}, f"as duas ficaram na mesma tela: {cheias}"
        teclar("direita")
        time.sleep(1.5)

    @item("sair da apresentação")
    def _():
        teclar("esc")
        assert ate(lambda: len(c := caramelo()) == 1 and not c[0]["cheia"] and c[0]["foco"], 8), "não voltou à janela do Caramelo"

    @item("abrir a janela de imprimir")
    def _():
        teclar("p", com=("ctrl",))
        assert ate(lambda: [j for j in caramelo(foco=True) if not j["titulo"].startswith("segundo.pdf")], 8), "a janela de imprimir não abriu"
        time.sleep(2)

    @item("imprimir três folhas")
    def _():
        teclar("enter")
        saiu = ate(lambda: list((Path.home() / "PDF").glob("*.pdf")), 40)
        assert saiu, "nada saiu da impressora. Fila: " + rodar("lpstat", "-o")
        time.sleep(3)
        info = rodar("pdfinfo", saiu[0])
        n = int(re.search(r"Pages:\s+(\d+)", info)[1])
        assert n == 3, f"saíram {n} folhas"
        assert "A4" in info, info
        rodar("pdftoppm", "-r", "20", "-gray", saiu[0], BASE / "papel")
        rodar("pdftoppm", "-r", "40", "-png", "-f", "1", "-l", "1", saiu[0], FOTOS / f"{ambiente}-papel")
        for f in sorted(BASE.glob("papel*.pgm")):
            pontos = f.read_bytes().split(b"255\n", 1)[1]
            tinta = sum(x < 160 for x in pontos) / len(pontos)
            assert .002 < tinta < .2, f"{f.name}: {tinta:.2%} de tinta"

    @item("nenhum erro anotado")
    def _():
        f = Path.home() / ".local/share/caramelo/dados/erros.log"
        assert not f.exists(), f.read_text("utf-8")[-1500:]

    ruins = [k for k, v in resultado.items() if not v.startswith("ok")]
    print("TUDO CERTO" if not ruins else f"FALHAS: {ruins}")
    subprocess.run(["pkill", "-f", "/usr/lib/caramelo"])
    subprocess.run(["pkill", "-x", "gnome-shell" if ambiente == "gnome" else "Xvfb"])
    sys.exit(bool(ruins))
