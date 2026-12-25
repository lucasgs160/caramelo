"""Bibliotecas pesadas, carregadas só no primeiro uso: a janela aparece antes delas."""
import importlib
import threading

_TRAVA = threading.RLock()


class Tardio:
    """Faz as vezes do módulo. Não use no corpo de um módulo ou classe, que ele seria carregado ali."""

    def __init__(self, nome, ao_carregar=None):
        self.__dict__.update(_nome=nome, _ao_carregar=ao_carregar, _modulo=None)

    def carregar(self):
        with _TRAVA:
            if self._modulo is None:
                m = importlib.import_module(self._nome)
                if self._ao_carregar:
                    self._ao_carregar(m)
                self.__dict__["_modulo"] = m
        return self._modulo

    def __getattr__(self, k):
        v = getattr(self._modulo or self.carregar(), k)
        self.__dict__[k] = v  # da próxima vez, nem passa por aqui
        return v


def _sem_avisos(m):
    m.TOOLS.mupdf_display_errors(False)
    m.TOOLS.mupdf_display_warnings(False)


pymupdf = Tardio("pymupdf", _sem_avisos)
np = Tardio("numpy")
