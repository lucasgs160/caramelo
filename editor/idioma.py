"""O idioma da interface. O texto em português, como está no código, é a chave da tradução.

As traduções ficam em idiomas/en.json, es.json e fr.json. Um texto sem tradução aparece em português.
Este módulo é lido antes dos que têm textos: muitos são montados na carga, e por isso trocar o idioma pede abrir de novo.
"""
import json
import os
from pathlib import Path

from .local import DADOS, WINDOWS

NOMES = {"pt": "Português", "en": "English", "es": "Español", "fr": "Français"}
AUTO = "auto"
_DO_WINDOWS = {0x16: "pt", 0x09: "en", 0x0A: "es", 0x0C: "fr"}  # a parte do código do Windows que diz a língua, sem o país


def do_sistema() -> str:
    """O idioma em que o Windows ou o Linux aparece para a pessoa. Inglês, se o Caramelo não fala o dela."""
    if not WINDOWS:
        from .linux import idiomas
        return next((i for i in idiomas() if i in NOMES), "en")
    import ctypes
    return _DO_WINDOWS.get(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF, "en")


def escolhido(config: dict) -> str:
    """"auto" ou um idioma. Quem já usava o Caramelo antes de haver escolha continua em português."""
    e = config.get("idioma", "pt" if config else AUTO)
    return e if isinstance(e, str) and e in NOMES else AUTO


def efetivo(escolha: str) -> str:
    return do_sistema() if escolha == AUTO else escolha


def _da_configuracao() -> str:
    try:
        c = json.loads((DADOS / "config.json").read_text("utf-8"))
    except (OSError, ValueError):
        c = {}
    return efetivo(escolhido(c if isinstance(c, dict) else {}))


def ler(idioma: str) -> dict[str, str]:
    return {} if idioma == "pt" else json.loads((Path(__file__).with_name("idiomas") / f"{idioma}.json").read_text("utf-8"))


ATUAL = os.environ.get("CARAMELO_IDIOMA") or _da_configuracao()  # a variável é para os testes
if ATUAL not in NOMES:
    ATUAL = "pt"
try:
    _textos = ler(ATUAL)
except (OSError, ValueError):  # arquivo que falta ou estragado não impede de abrir o app
    ATUAL, _textos = "pt", {}


def tr(texto: str, *valores) -> str:
    """O texto no idioma da pessoa. `valores` entram em {0}, {1}…

    Depois de "|" vem o sentido, que não aparece: "Agrupar|cópias" não é o "Agrupar" dos objetos."""
    s = _textos.get(texto) or texto.partition("|")[0]
    return s.format(*valores) if valores else s


def trn(n: int, um: str, varios: str, *valores) -> str:
    """Singular ou plural, conforme `n`, que entra em {0}; `valores`, em {1}, {2}…"""
    return tr(um if n == 1 or n == 0 and ATUAL == "fr" else varios, n, *valores)
