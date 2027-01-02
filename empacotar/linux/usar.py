"""Usa o Caramelo instalado em Linux como uma pessoa usaria, com teclado, gerenciador de arquivos, duas telas e impressora.

    python3 empacotar/linux/usar.py gnome|x11

Nada aqui fala com o Caramelo por dentro: só teclas, janelas, área de transferência e o papel que sai. "gnome" abre a área de
trabalho do Ubuntu (Wayland), sem monitor; "x11" usa o Thunar e o Openbox. Só para a rotina do GitHub: muda preferências da conta.

O que fica de fora, por já ter prova própria: as funções (prova_interna.py), desligar uma tela no meio e as anotações
(testes/test_apresentar.py) e as opções de impressão (testes/test_sistema.py). O que só existe fora daqui: o papel e o projetor.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops

BASE = Path("/tmp/usar")
FOTOS = Path("/tmp/provas")
TELAS = ((1366, 768), (1280, 720))
# códigos das teclas no teclado brasileiro, com acentos que esperam a letra seguinte
T = {"esc": 1, "e": 18, "o": 24, "p": 25, "´": 26, "enter": 28, "ctrl": 29, "a": 30, "f": 33, "ç": 39, "~": 40, "shift": 42, "c": 46, "espaco": 57, "f5": 63, "direita": 106}
resultado = {}


def rodar(*a, **k):
    return subprocess.run([str(x) for x in a], capture_output=True, text=True, timeout=30, **k).stdout.strip()


def preparar(*a):
    """Um preparo que falha em silêncio faria a prova acusar o Caramelo, ou passar sem provar nada."""
    r = subprocess.run([str(x) for x in a], capture_output=True, text=True, timeout=30)
    if r.returncode:
        sys.exit(f"::error::preparo: {a[0]} saiu com {r.returncode}: {r.stderr[-400:]}")


def ate(cond, seg=20):
    fim = time.time() + seg
    while not (r := cond()) and time.time() < fim:
        time.sleep(.3)
    return r


def pdf(arq: Path, paginas):
    """Um PDF pequeno e correto: em cada página, uma frase e um bloco em outra altura, que a distingue no papel mesmo com margens."""
    n = len(paginas)
    objs = ["<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count {n}/Kids[{' '.join(f'{4 + 2 * i} 0 R' for i in range(n))}]>>",
            "<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding>>"]
    for i, t in enumerate(paginas):
        s = f"BT /F 40 Tf 60 730 Td ({t}) Tj ET 320 {520 - 200 * i} 180 120 re f"
        objs += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F 3 0 R>>>>/Contents {5 + 2 * i} 0 R>>", f"<</Length {len(s)}>>stream\n{s}\nendstream"]
    b, onde = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        onde.append(len(b))
        b += f"{i} 0 obj{o}endobj\n".encode("latin-1")
    x = len(b)
    b += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010} 00000 n \n" for o in onde) + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{x}\n%%EOF").encode()
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_bytes(b)


class X11:
    arquivos = "thunar"

    def __init__(self):
        (l1, a1), (l2, a2) = TELAS
        os.environ["DISPLAY"] = ":9"
        subprocess.Popen(["Xvfb", ":9", "-screen", "0", f"{l1 + l2}x{max(a1, a2)}x24", "+extension", "RANDR", "-noreset"], stderr=subprocess.DEVNULL)
        time.sleep(2)
        preparar("xrandr", "--setmonitor", "uma", f"{l1}/361x{a1}/203+0+0", "screen")
        preparar("xrandr", "--setmonitor", "outra", f"{l2}/338x{a2}/190+{l1}+0", "none")
        print(rodar("xrandr", "--listmonitors"))
        preparar("setxkbmap", "br")
        subprocess.Popen(["openbox"], stderr=subprocess.DEVNULL)
        time.sleep(1)

    def tecla(self, codigo, desce):
        rodar("xdotool", "keydown" if desce else "keyup", "Escape" if codigo == 1 else codigo + 8)  # "9" seria o algarismo, não a tecla

    def frente(self, j):
        rodar("wmctrl", "-ia", j["id"])

    def clicar(self, j, vezes):
        """No primeiro arquivo da pasta."""
        rodar("xdotool", "mousemove", "--window", j["id"], 240, 110)
        rodar("xdotool", "click", "--repeat", vezes, "--delay", 90, 1)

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
                                      ("org.gnome.desktop.interface", "enable-hot-corners", "false"),  # o mouse nasce no canto que abre a visão geral
                                      ("org.gnome.shell", "welcome-dialog-last-shown-version", "'999'"), ("org.gnome.desktop.session", "idle-delay", "0")):
            preparar("gsettings", "set", esquema, chave, valor)
        telas = [x for larg, alt in TELAS for x in ("--virtual-monitor", f"{larg}x{alt}")]
        subprocess.Popen(["gnome-shell", "--headless", "--wayland", "--wayland-display=wayland-9", "--unsafe-mode", *telas], stdout=open("/tmp/gnome.txt", "w"), stderr=subprocess.STDOUT)
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        if not ate(lambda: self.js("1") == 1, 60):
            print(Path("/tmp/gnome.txt").read_text()[-5000:])
            sys.exit("::error::o GNOME não abriu")
        print(rodar("gnome-shell", "--version"), "telas:", self.js("global.display.get_n_monitors()"))
        fechada, fim = 0, time.time() + 40
        while fechada < 4:  # seguidas: a visão geral abre sozinha no começo, às vezes depois de o GNOME se dizer pronto, e cobriria tudo
            if time.time() > fim:
                sys.exit("::error::preparo: a visão geral do GNOME não fechou")
            time.sleep(1)
            fechada = fechada + 1 if self.js("!Main.layoutManager._startingUp && !Main.overview.visible && !Main.overview.animationInProgress") else 0
            if not fechada:
                self.js("Main.overview.hide(); 1")
        os.environ.pop("DISPLAY", None)
        self.sessao, = self.chamar("org.gnome.Mutter.RemoteDesktop", "/org/gnome/Mutter/RemoteDesktop", "org.gnome.Mutter.RemoteDesktop", "CreateSession")
        self.chamar("org.gnome.Mutter.RemoteDesktop", self.sessao, "org.gnome.Mutter.RemoteDesktop.Session", "Start")
        for desce in (True, False):  # o teclado só passa a existir na primeira tecla, que nenhum programa recebe
            self.tecla(T["shift"], desce)
        self.js("global.rato = (global.stage.context?.get_backend?.() ?? imports.gi.Clutter.get_default_backend()).get_default_seat().create_virtual_device(imports.gi.Clutter.InputDeviceType.POINTER_DEVICE); 1")
        self.mover(5, 400)
        time.sleep(1)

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

    def frente(self, j):
        self.js(f"Main.activateWindow(global.get_window_actors().map(a => a.meta_window).find(w => w.get_id() == {j['id']})); 1")

    def mover(self, x, y):
        self.js(f"global.rato.notify_absolute_motion(imports.gi.GLib.get_monotonic_time(), {x}, {y}); 1")

    def clicar(self, j, vezes):
        x, y = self.js(f"const r = global.get_window_actors().map(a => a.meta_window).find(w => w.get_id() == {j['id']}).get_frame_rect(); [r.x, r.y]")
        self.mover(x + 280, y + 130)
        time.sleep(.3)
        for _ in range(vezes):
            for estado in ("PRESSED", "RELEASED"):
                self.js(f"global.rato.notify_button(imports.gi.GLib.get_monotonic_time(), 1, imports.gi.Clutter.ButtonState.{estado}); 1")
                time.sleep(.03)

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
    """`com`: as teclas que ficam apertadas. São soltas mesmo se algo falhar, para não estragar as provas seguintes."""
    try:
        for c in com:
            m.tecla(T[c], True)
        for t in ts:
            m.tecla(T[t], True)
            time.sleep(.04)
            m.tecla(T[t], False)
            time.sleep(.08)
    finally:
        for c in reversed(com):
            m.tecla(T[c], False)
    time.sleep(.3)


def tintas(arq: Path, folhas: int) -> list[list[float]]:
    """Cada folha em 12 x 17 quadrados, com quanto de tinta há em cada um: dá para comparar o papel com o PDF."""
    saida = []
    for n in range(1, folhas + 1):
        b = subprocess.run(["pdftoppm", "-r", "36", "-gray", "-f", str(n), "-l", str(n), "-singlefile", str(arq)], capture_output=True, timeout=60, check=True).stdout
        (larg, alt), pontos = map(int, b.split(b"\n", 2)[1].split()), b.split(b"\n", 3)[3]
        quadros = [[0, 0] for _ in range(12 * 17)]
        for k, v in enumerate(pontos):
            q = quadros[min(16, k // larg * 17 // alt) * 12 + k % larg * 12 // larg]
            q[0] += 255 - v
            q[1] += 255
        saida.append([a / b for a, b in quadros])
    return saida


def diferenca(a, b) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / max(sum(a), sum(b), 1e-9)  # 0: iguais; perto de 2: nada em comum


def caramelo(**quer):
    return [j for j in m.janelas() if j["classe"] == "caramelo" and all(j[k] == v for k, v in quer.items())]


def item(nome):
    def faz(fn):
        try:
            resultado[nome] = fn() or "ok"
        except Exception as e:
            resultado[nome] = f"{type(e).__name__}: {e}"
            try:
                print("janelas:", m.janelas())
            except Exception as e2:
                print("janelas: não responde,", e2)
            for x in rodar("ps", "-eo", "pid,etimes,args").splitlines():
                if "aramelo" in x and "usar.py" not in x:
                    print("processo:", x[:160])
            if Path("/tmp/pasta.txt").exists():
                ditos = [x for x in Path("/tmp/pasta.txt").read_text(errors="replace").splitlines() if x and not re.search("CRITICAL|WARNING|warning|xkbcommon|Tracker", x)]
                print("\n".join(f"pasta: {x}" for x in ditos[-8:]))
        try:
            m.foto(f"{ambiente}-{len(resultado):02}")
        except Exception as e:
            print("sem foto:", e)
        print("  " if resultado[nome].startswith("ok") else "!!", f"{nome}: {resultado[nome]}", flush=True)
    return faz


def abrir_pela_pasta(arq: Path):
    """Com dois cliques. Se a pasta tem mais de um arquivo, escolhe todos e aperta Enter."""
    antes = {j["id"] for j in m.janelas()}
    with open("/tmp/pasta.txt", "a") as f:  # o que a pasta e o Caramelo aberto por ela escrevem
        subprocess.Popen(["nautilus", "--new-window", str(arq.parent)] if ambiente == "gnome" else ["thunar", str(arq.parent)], stdout=f, stderr=f)
    pasta = ate(lambda: [j for j in m.janelas() if j["classe"] == m.arquivos and j["id"] not in antes])
    assert pasta, "a pasta não abriu"
    time.sleep(1)
    m.frente(pasta[0])  # aberta por um comando, e não por um clique, ela pode ficar atrás; isso não é do Caramelo
    assert ate(lambda: [j for j in m.janelas() if j["id"] == pasta[0]["id"] and j["foco"]], 5), "a pasta não veio para a frente"
    time.sleep(3)
    varios = len(list(arq.parent.iterdir())) > 1
    m.clicar(pasta[0], 1 if varios else 2)
    if varios:
        time.sleep(.7)
        teclar("a", com=("ctrl",))
        time.sleep(.7)
        m.foto(f"{ambiente}-pasta")
        teclar("enter")


if __name__ == "__main__":
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("Isto muda preferências e fecha programas: só roda na rotina do GitHub.")
    ambiente = sys.argv[1]
    subprocess.run(["rm", "-rf", BASE])
    FOTOS.mkdir(exist_ok=True)
    primeiro, segundo = BASE / "uma pasta" / "primeiro 100% #1 ação.pdf", BASE / "outra" / "segundo.pdf"
    pdf(primeiro, ["Primeiro", "Nada", "A ação é aqui"])
    pdf(segundo, ["Folha um", "Folha dois, mais comprida", "III"])
    for n in ("terceiro", "quarto"):
        pdf(BASE / "dupla" / f"{n}.pdf", [n])
    m = Gnome() if ambiente == "gnome" else X11()
    rodar("gio", "mime", "application/pdf", "caramelo.desktop")  # a pessoa escolheu o Caramelo para abrir PDFs

    @item("abrir um PDF pelo gerenciador de arquivos")
    def _():
        abrir_pela_pasta(primeiro)
        assert ate(lambda: [j for j in caramelo(foco=True) if j["titulo"].startswith(primeiro.name)]), "o Caramelo não abriu na frente com o PDF"

    @item("acentos do teclado")
    def _():
        assert caramelo(foco=True), "não deu para testar: o Caramelo não está na frente"
        time.sleep(1)
        teclar("f", com=("ctrl",))
        teclar("a", "ç", "~", "a", "o", "espaco", "´", "e", "espaco", "~")
        teclar("a", com=("shift",))  # Ã
        teclar("a", com=("ctrl",))
        teclar("c", com=("ctrl",))
        t = m.copiado()
        assert t == "ação é Ã", f"digitei 'ação é Ã' e saiu {t!r}"

    @item("segundo PDF: a janela aberta vem para a frente")
    def _():
        abrir_pela_pasta(segundo)
        assert ate(lambda: [j for j in caramelo() if j["titulo"].startswith("segundo.pdf")]), "o segundo PDF não abriu"
        assert len(caramelo()) == 1, "abriu outra janela"
        assert ate(lambda: caramelo(foco=True), 5), "abriu, mas ficou atrás da outra janela"

    @item("apresentar em duas telas")
    def _():
        assert [j for j in caramelo(foco=True) if j["titulo"].startswith("segundo.pdf")], "não deu para testar: o segundo PDF não está na frente"
        aqui = caramelo()[0]["tela"]
        teclar("f5", com=("shift",))
        cheias = ate(lambda: len(c := caramelo(cheia=True)) == 2 and c, 10)
        assert cheias, "não abriu uma janela inteira em cada tela"
        assert {j["tela"] for j in cheias} == {0, 1}, f"as duas ficaram na mesma tela: {cheias}"
        onde = {j["titulo"].split(" - ")[0]: j["tela"] for j in cheias}
        assert onde == {"Tela do apresentador": aqui, "Apresentação": 1 - aqui}, f"a plateia veria as anotações, ou as telas estão trocadas: {onde}"
        # no GNOME, quem escolhe qual das duas recebe o teclado é o sistema; as duas obedecem às mesmas teclas
        assert ate(lambda: caramelo(cheia=True, foco=True), 5), f"nenhuma das duas recebe as teclas: {cheias}"

        def plateia(nome):
            time.sleep(1.5)
            m.foto(f"{ambiente}-plateia-{nome}")
            x = TELAS[0][0] * (1 - aqui)
            larg, alt = TELAS[1 - aqui]
            return Image.open(FOTOS / f"{ambiente}-plateia-{nome}.png").convert("L").crop((x, 0, x + larg, alt))
        antes = plateia("1")
        teclar("direita")
        depois = plateia("2")
        branco = sum(depois.histogram()[250:]) / (depois.width * depois.height)
        mudou = sum(ImageChops.difference(antes, depois).histogram()[60:]) / (depois.width * depois.height)
        assert branco > .2 and mudou > .01, f"a plateia não viu a página virar: {branco:.0%} de branco, {mudou:.1%} mudou"
        return f"ok (a página virou: {mudou:.1%} da tela da plateia mudou)"

    @item("sair da apresentação")
    def _():
        teclar("esc")
        assert ate(lambda: len(c := caramelo()) == 1 and not c[0]["cheia"] and c[0]["foco"], 8), "não voltou à janela do Caramelo"

    @item("abrir a janela de imprimir")
    def _():
        teclar("p", com=("ctrl",))
        assert ate(lambda: [j for j in caramelo(foco=True) if j["titulo"].split(" - ")[0].strip() == "Imprimir"], 8), "a janela de imprimir não abriu"
        time.sleep(2)

    @item("imprimir três folhas")
    def _():
        papeis = lambda: set((Path.home() / "PDF").glob("*.pdf"))  # noqa: E731
        antes = papeis()
        teclar("enter")
        saiu = list(ate(lambda: papeis() - antes, 40) or ())
        assert saiu, "nada saiu da impressora. Fila: " + rodar("lpstat", "-o")
        time.sleep(3)
        info = rodar("pdfinfo", saiu[0])
        n = int(re.search(r"Pages:\s+(\d+)", info)[1])
        assert n == 3, f"saíram {n} folhas"
        assert "A4" in info, info
        rodar("pdftoppm", "-r", "40", "-png", "-f", "1", "-l", "1", saiu[0], FOTOS / f"{ambiente}-papel")
        papel, certo = tintas(saiu[0], 3), tintas(segundo, 3)
        d = [[round(diferenca(p, c), 2) for c in certo] for p in papel]
        for i, linha in enumerate(d):  # parecida com a página dela e diferente das outras: sem isto, três folhas iguais passariam
            assert linha[i] < .8 and all(x > linha[i] + .6 for k, x in enumerate(linha) if k != i), f"a folha {i + 1} não é a página {i + 1}: {d}"
        return f"ok (diferença para o PDF: {max(linha[i] for i, linha in enumerate(d))})"

    @item("dois PDFs de uma vez, com a janela já aberta")
    def _():
        abas = lambda: len(list((Path.home() / ".local/share/caramelo/dados/abas").glob("*/base.pdf")))  # noqa: E731
        antes = abas()
        abrir_pela_pasta(BASE / "dupla" / "terceiro.pdf")
        assert ate(lambda: abas() == antes + 2), f"abriram {abas() - antes} de 2"
        assert len([j for j in caramelo() if "Caramelo" in j["titulo"]]) == 1, "abriu outra janela"

    @item("nenhum erro anotado")
    def _():
        f = Path.home() / ".local/share/caramelo/dados/erros.log"
        assert not f.exists(), f.read_text("utf-8")[-1500:]

    ruins = [k for k, v in resultado.items() if not v.startswith("ok")]
    print("TUDO CERTO" if not ruins else f"FALHAS: {ruins}")
    subprocess.run(["pkill", "-f", "/usr/lib/caramelo"])
    subprocess.run(["pkill", "-x", "gnome-shell" if ambiente == "gnome" else "Xvfb"])
    sys.exit(bool(ruins))
