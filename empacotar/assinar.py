"""Assina a versão gerada. Pede a senha da chave.

    .venv\\Scripts\\python.exe empacotar\\assinar.py "caminho da chave"

Cria instalador\\versao.json, que vai junto com os instaladores na página de versões. O texto do aviso vem de
NOVIDADES.md, da parte desta versão, e das traduções em novidades/. Sem este arquivo, nenhum Caramelo instalado fica sabendo da versão nova.
"""
import base64
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from editor import CODIGO, VERSAO, atualizar  # noqa: E402
from editor.local import do_windows  # noqa: E402

SAIDA = RAIZ / "instalador"


def novidades(texto: str, versao: str, onde: str = "NOVIDADES.md") -> str:
    m = re.search(rf"^## {re.escape(versao)}(?![.0-9])[^\n]*\n(.*?)(?=^## |\Z)", texto, re.M | re.S)
    if not m or not m[1].strip():
        sys.exit(f"Falta a parte \"## {versao}\" em {onde}.")
    return m[1].strip()


def publicavel():
    """Sem o endereço do projeto, a versão nunca procuraria a seguinte, e isso não se conserta depois de instalada."""
    if not CODIGO.startswith("https://"):
        sys.exit("Falta o endereço do projeto em CODIGO, em editor/__init__.py. Preencha, gere a versão de novo e só então assine.")


def assinar(chave: Path, instalador: Path, versao: str, texto: str, outros: dict[str, str] | None = None) -> bytes:
    """`outros`: as novidades em outros idiomas. O Caramelo anterior aos idiomas não olha para elas."""
    recado = json.dumps({"versao": versao, "tamanho": instalador.stat().st_size, "sha256": hashlib.sha256(instalador.read_bytes()).hexdigest(),
                         "novidades": texto, **{f"novidades_{i}": t for i, t in (outros or {}).items()}}, ensure_ascii=False)
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "recado"
        f.write_bytes(recado.encode())
        subprocess.run([do_windows(r"OpenSSH\ssh-keygen.exe"), "-Y", "sign", "-n", atualizar.USO.decode(), "-f", str(chave), str(f)], check=True)
        linhas = Path(f"{f}.sig").read_text().split()
    b = "".join(x for x in linhas if x not in ("-----BEGIN", "-----END", "SSH", "SIGNATURE-----"))
    aviso = json.dumps({"recado": recado, "assinatura": b}, ensure_ascii=False).encode()
    base64.b64decode(b, validate=True)
    atualizar.ler_aviso(aviso)  # como o app fará; uma chave diferente da que está nele para aqui
    return aviso


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    publicavel()
    chave = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Chaves do Caramelo" / "caramelo"
    inst = SAIDA / f"Caramelo-{VERSAO}.exe"
    for f in (chave, inst):
        if not f.exists():
            sys.exit(f"Não encontrei {f}")
    texto = novidades((RAIZ / "NOVIDADES.md").read_text("utf-8"), VERSAO)
    outros = {f.stem: novidades(f.read_text("utf-8"), VERSAO, f"novidades/{f.name}") for f in sorted((RAIZ / "novidades").glob("*.md"))}
    (SAIDA / atualizar.AVISO).write_bytes(assinar(chave, inst, VERSAO, texto, outros))
    print(f"Pronto: {SAIDA / atualizar.AVISO}, conferido com a chave que está no app.")
