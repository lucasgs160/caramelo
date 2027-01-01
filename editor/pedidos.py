"""O que o botão direito do Explorador pede ao Caramelo: --fazer <ação> <arquivo>, ou --fazer <ação> --lista <lista>.

O Windows abre o programa uma vez para cada arquivo escolhido. Quem ele abre é o CarameloMenu.exe
(empacotar/menu/Menu.cs), que reúne os arquivos em uma lista e abre o Caramelo uma vez. Se ele não puder, os arquivos
chegam um a um, e a janela os reúne. Os itens do menu estão em empacotar/menu.iss.
Este módulo é lido antes da interface: não pode carregar nada pesado.
"""
import os
import re
import tempfile
from pathlib import Path

from .local import TEM_FORMATOS, WINDOWS

ACOES = ("juntar", "compactar", "imagens", "extrair", *(["formato"] if TEM_FORMATOS else []))
IMAGENS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff")  # as mesmas de imagem.FILTRO


def serve(acao: str, caminho: str) -> bool:
    fim = Path(caminho).suffix.lower()
    return acao in ACOES and (fim == ".pdf" or acao == "juntar" and fim in IMAGENS)


def _da_lista(lista: str) -> list[str]:
    """Os arquivos que o CarameloMenu.exe anotou, na forma em que o Windows guarda os nomes. A lista é lida uma vez só."""
    lista = Path(lista)
    if not re.fullmatch(r"lista-[0-9a-f]{32}\.txt", lista.name):
        return []  # o que é lido aqui é apagado depois: só vale o que ele mesmo escreve
    try:
        # a mesma pasta pode vir com dois nomes: o Windows abrevia a temporária (C:\Users\NOMECO~1) e o ajudante a escreve inteira
        if not os.path.samefile(lista.parent, Path(tempfile.gettempdir()) / "CarameloMenu"):
            return []
        nomes = lista.read_bytes().decode("utf-16-le", "surrogatepass").split("\n")
        lista.unlink()
        return nomes
    except (OSError, UnicodeDecodeError):
        return []


def _proteger(caminho: str) -> str:
    """O Linux aceita tabulação e quebra de linha em nomes: sem isto, um nome de arquivo poderia fazer um pedido."""
    return caminho if WINDOWS else caminho.replace("\\", "\\\\").replace("\n", "\\n").replace("\t", "\\t")


def _desproteger(caminho: str) -> str:
    return caminho if WINDOWS else re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), caminho)


def dos_argumentos(args) -> list[str]:
    """Uma linha para cada arquivo: só o caminho, para abrir, ou "fazer", a ação e o caminho, separados por tabulação."""
    if args[:1] == ["--fazer"]:
        arquivos = args[2:] if len(args) == 3 else _da_lista(args[3]) if len(args) == 4 and args[2] == "--lista" else []
        return [f"fazer\t{args[1]}\t{_proteger(os.path.abspath(a))}" for a in arquivos if serve(args[1], a)]
    return [_proteger(str(Path(a).resolve())) for a in args if a.lower().endswith(".pdf")]


def separar(linha: str) -> tuple[str, str]:
    """(ação ou "", caminho). Os dois vazios se o pedido não serve. O caminho não tem tabulação: no Windows, não pode; no Linux, veja _proteger."""
    partes = linha.split("\t")
    if len(partes) == 1:
        return "", _desproteger(linha)
    if len(partes) != 3 or partes[0] != "fazer":
        return "", ""
    acao, caminho = partes[1], _desproteger(partes[2])
    return (acao, caminho) if serve(acao, caminho) else ("", "")
