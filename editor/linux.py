"""O que no Linux é feito de outro jeito: as pastas, o idioma e o recado para a janela que já está aberta.

Quem chama é local.py e idioma.py, e só fora do Windows. Este módulo é lido antes da interface: nada pesado aqui.
"""
import os
import re
import socket
import stat
import struct
import tempfile
from pathlib import Path

VEZ = "vez\t"  # começa a linha do recado que traz a permissão de vir à frente
_travas = []  # ficam abertas até o programa terminar


def pasta_pessoal() -> Path:
    """Onde ficam os dados, pelo padrão XDG, que manda ignorar um caminho relativo."""
    x = os.environ.get("XDG_DATA_HOME", "")
    return (Path(x) if os.path.isabs(x) else Path.home() / ".local" / "share") / "caramelo"


def appimage(raiz) -> str:
    """O arquivo .AppImage de onde este Caramelo saiu, ou "". A variável também chega de outro AppImage que o tenha aberto."""
    arq, dentro = os.environ.get("APPIMAGE", ""), os.environ.get("APPDIR", "")
    return arq if dentro and os.path.isfile(arq) and Path(raiz).resolve().is_relative_to(Path(dentro).resolve()) else ""


def idiomas() -> list[str]:
    """As línguas da pessoa, em ordem de preferência e sem o país: ["pt", "en"]. Vazia se o sistema não diz."""
    e = os.environ.get
    base = e("LC_ALL") or e("LC_MESSAGES") or e("LANG") or ""
    lingua = lambda x: re.split(r"[_.@]", x)[0].lower()  # noqa: E731
    if lingua(base) in ("", "c", "posix"):  # com estes, LANGUAGE não vale
        return []
    return [i for x in [*(e("LANGUAGE") or "").split(":"), base] if (i := lingua(x))]


# ---------------------------------------------------------------- uma janela só
def _so_minha(pasta) -> bool:
    """É uma pasta de verdade, desta conta, em que mais ninguém entra?"""
    try:
        s = os.lstat(pasta)
    except OSError:
        return False
    return stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077


def pasta_do_canal() -> Path:
    """Onde fica o canal entre as aberturas. Em uma pasta de todos, outra conta poderia pôr o dela no lugar."""
    x = os.environ.get("XDG_RUNTIME_DIR", "")
    if os.path.isabs(x) and _so_minha(x):
        return Path(x)
    p = Path("/tmp") / f"caramelo-{os.getuid()}"  # curto: o endereço de um canal tem no máximo 107 letras
    try:
        p.mkdir(0o700)
    except OSError:
        pass  # já existe, ou não pode: a conferência abaixo decide
    if _so_minha(p):
        return p
    p = pasta_pessoal()
    p.mkdir(parents=True, exist_ok=True)
    return p


def _endereco(canal: str) -> str:
    return os.path.join(tempfile.gettempdir(), canal)  # só o nome: vale a mesma regra do Qt


def ligar(canal: str):
    """O canal da janela aberta, para escrever. FileNotFoundError se não há janela; outro OSError se ela está ocupada."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        try:
            s.connect(_endereco(canal))
        except ConnectionRefusedError:  # sobrou de uma janela que caiu
            raise FileNotFoundError(canal) from None
        s.settimeout(None)
        return s.makefile("wb")  # continua ligado até este arquivo ser fechado


def e_meu(canal) -> bool:
    """A janela do outro lado é desta conta? Quem responde é o sistema."""
    try:
        with socket.socket(fileno=os.dup(canal.fileno())) as s:
            _, conta, _ = struct.unpack("3i", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return conta == os.getuid()
    except OSError:
        return False


def tomar_a_vez(canal: str) -> bool:
    """True se nenhuma outra abertura está com a vez. O sistema a devolve quando o programa termina, mesmo se ele cair."""
    import fcntl
    try:
        f = os.open(_endereco(canal) + ".trava", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError:
        return True
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(f)
        return False
    except OSError:  # um disco que não tem travas
        os.close(f)
        return True
    _travas.append(f)
    return True


def com_a_vez(recado: str) -> str:
    """No Wayland, só vem à frente quem tem a permissão que o sistema deu a quem recebeu o clique: ela vai junto."""
    t = os.environ.get("XDG_ACTIVATION_TOKEN")
    return f"{recado}\n{VEZ}{t}" if t else recado


def guardar_a_vez(recado: str) -> str:
    """Tira a permissão do recado e a deixa onde o Qt a procura ao trazer a janela para a frente."""
    linhas = recado.split("\n")
    for x in linhas:
        if x.startswith(VEZ):
            os.environ["XDG_ACTIVATION_TOKEN"] = x[len(VEZ):]
    return "\n".join(x for x in linhas if not x.startswith(VEZ))
