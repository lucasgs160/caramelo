"""Onde ficam os dados, e o recado para o Caramelo que já está aberto.

Este módulo é lido antes de todos: não pode carregar nada pesado.
"""
import getpass
import os
import sys
import threading
import time
import zlib
from pathlib import Path

INSTALADO = bool(getattr(sys, "frozen", False))  # programa instalado, e não o código rodando no Python
RAIZ = Path(sys.executable).parent if INSTALADO else Path(__file__).resolve().parent.parent
# Instalado, o que é da pessoa fica na pasta dela: a do programa é trocada a cada atualização.
PESSOAL = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Caramelo" if INSTALADO else RAIZ
DADOS = Path(os.environ.get("EDITOR_PDF_DADOS") or PESSOAL / "dados")
MODELOS = RAIZ / "modelos" if (RAIZ / "modelos").exists() else PESSOAL / "modelos"
LEITOR_PADRAO = "ms-settings:defaultapps?registeredAppUser=Caramelo"  # o nome registrado pelo instalador
CANAL = f"editor-pdf-{getpass.getuser()}-{zlib.crc32(str(DADOS).lower().encode()):08x}"
SINAL = "CarameloAberto"  # o mesmo nome está em empacotar/caramelo.iss


def do_windows(nome: str) -> str:
    """Caminho completo de um programa do Windows. Só pelo nome, um falso na pasta do PDF seria executado no lugar."""
    import ctypes
    b = ctypes.create_unicode_buffer(260)
    if not ctypes.windll.kernel32.GetSystemDirectoryW(b, len(b)):
        raise ctypes.WinError()
    return str(Path(b.value) / nome)


def sair_da_pasta_do_pdf():
    """O Windows abre o app na pasta do PDF, que pode ter programas e bibliotecas de quem o enviou."""
    try:
        os.chdir(Path.home())
    except OSError:
        os.chdir(RAIZ)


def marcar_aberto():
    """Deixa um sinal no Windows enquanto o app estiver aberto: o instalador de uma versão nova espera ele sumir."""
    if INSTALADO:  # o que roda pelo código não usa os arquivos que o instalador troca
        import ctypes
        ctypes.windll.kernel32.CreateMutexW(None, False, SINAL)  # o Windows desfaz quando o programa termina


def _e_meu(canal) -> bool:
    """O canal foi criado por esta conta do Windows? Outra poderia usar o mesmo nome para receber os caminhos dos PDFs."""
    import ctypes
    import msvcrt
    from ctypes import byref, c_int, c_void_p as p, c_ulong
    try:
        adv, k = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
        adv.GetSecurityInfo.argtypes = [p, c_int, c_ulong, p, p, p, p, p]
        adv.OpenProcessToken.argtypes = [p, c_ulong, p]
        adv.GetTokenInformation.argtypes = [p, c_int, p, c_ulong, p]
        adv.EqualSid.argtypes = [p, p]
        k.GetCurrentProcess.restype = p
        k.CloseHandle.argtypes = k.LocalFree.argtypes = [p]
        dono, descritor, ficha, n = p(), p(), p(), c_ulong()
        if adv.GetSecurityInfo(msvcrt.get_osfhandle(canal.fileno()), 6, 1, byref(dono), None, None, None, byref(descritor)):  # objeto do sistema, dono
            return False
        try:
            if not adv.OpenProcessToken(k.GetCurrentProcess(), 8, byref(ficha)):  # só consulta
                return False
            try:
                b = ctypes.create_string_buffer(256)
                # 4: em nome de quem esta conta cria as coisas dela. Começa com o endereço do identificador
                return bool(adv.GetTokenInformation(ficha, 4, b, len(b), byref(n)) and adv.EqualSid(p.from_buffer(b), dono))
            finally:
                k.CloseHandle(ficha)
        finally:
            k.LocalFree(descritor)
    except (OSError, AttributeError):
        return False


def proprio(*args) -> tuple[str, list[str]]:
    """(programa, argumentos) para o Caramelo chamar a si mesmo em outro processo."""
    return sys.executable, [*([] if INSTALADO else ["-m", "editor"]), *args]


def reabrir():
    """Abre o Caramelo de novo, depois de esta janela ter guardado tudo e deixado de receber recados."""
    import subprocess
    programa, args = proprio()
    subprocess.Popen([programa, *args], cwd=RAIZ, close_fds=True, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def receber(servidor, fn):
    """Chama fn(recado) quando a outra abertura termina de enviar, por mais que ela demore."""
    def ligou():
        while c := servidor.nextPendingConnection():
            def fim(c=c):
                recado = bytes(c.readAll()).decode()
                c.deleteLater()
                fn(recado)
            if c.state() == c.LocalSocketState.UnconnectedState:
                fim()
            else:
                c.disconnected.connect(fim)
    servidor.newConnection.connect(ligou)


def entregar(arquivos: list[str], espera=5.0) -> bool:
    """Passa os arquivos à janela que já existe. False se não há nenhuma.

    O canal do Qt no Windows é um "named pipe", que se abre como um arquivo: assim não é preciso
    carregar o Qt só para isso.
    """
    for _ in range(20):
        try:
            canal = open(rf"\\.\pipe\{CANAL}", "r+b", buffering=0)
            break
        except FileNotFoundError:
            return False
        except OSError:  # ocupado com outra abertura
            time.sleep(.05)
    else:
        return False
    if not _e_meu(canal):
        canal.close()
        return False

    def mandar():
        try:
            with canal:
                canal.write("\n".join(arquivos or ["mostrar"]).encode())
        except OSError:
            pass  # a janela fechou neste instante
    # a escrita só termina quando a janela lê; se ela estiver travada, esta abertura não fica presa
    t = threading.Thread(target=mandar, daemon=True)
    t.start()
    t.join(espera)
    return True
