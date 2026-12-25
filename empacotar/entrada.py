"""Por onde o programa instalado começa."""
import sys

if sys.argv[1:2] == ["--provar"]:  # usado por provar.py depois de gerar o programa
    from prova_interna import provar
    sys.exit(provar(sys.argv[2]))

from editor.__main__ import principal

sys.exit(principal())
