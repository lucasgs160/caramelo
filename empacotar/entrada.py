"""Por onde o programa instalado começa."""
import os
import sys

if sys.platform != "win32":
    # O PyInstaller aponta o sistema para as bibliotecas do Caramelo. Este processo já as achou; o navegador aberto por um link tem de usar as dele.
    antes = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    os.environ.pop("LD_LIBRARY_PATH", None)
    if antes:
        os.environ["LD_LIBRARY_PATH"] = antes

if sys.argv[1:2] == ["--provar"]:  # usado por provar.py depois de gerar o programa
    from prova_interna import provar
    sys.exit(provar(sys.argv[2]))

from editor.__main__ import principal

sys.exit(principal())
