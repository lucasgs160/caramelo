"""Entrada do aplicativo. Uma segunda abertura entrega o arquivo à janela que já existe."""
import sys
from pathlib import Path

from .local import CANAL, entregar, marcar_aberto, receber, sair_da_pasta_do_pdf


def principal():
    if sys.argv[1:2] == ["--compactar"]:  # o próprio programa, chamado pela janela de compactar
        from .compactar import principal as compactar
        return compactar(sys.argv[2:])
    arquivos = [str(Path(a).resolve()) for a in sys.argv[1:] if a.lower().endswith(".pdf")]
    if entregar(arquivos):
        return 0
    sair_da_pasta_do_pdf()
    marcar_aberto()
    # só daqui em diante vale carregar a interface
    from PySide6.QtCore import QEventLoop, QLibraryInfo, QTimer, QTranslator
    from PySide6.QtGui import QIcon
    from PySide6.QtNetwork import QLocalServer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from . import tardio, tema
    from .idioma import ATUAL, tr
    from .janela import Janela
    from .pecas import sem_formato
    from .sessao import Sessao

    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Caramelo.LeitorPDF")
    app = QApplication(sys.argv)
    app.setApplicationName(tema.NOME)
    icone = Path(__file__).with_name("icone.ico")
    app.setWindowIcon(QIcon(str(icone)))
    trad = QTranslator(app)
    if trad.load({"pt": "qtbase_pt_BR"}.get(ATUAL, f"qtbase_{ATUAL}"), QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(trad)

    sessao = Sessao()
    tema.aplicar(sessao.config["escuro"])
    j = Janela(sessao)

    def falha(tipo, valor, tb):
        import traceback
        from datetime import datetime
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        with open(sessao.dados / "erros.log", "a", encoding="utf-8") as f:
            f.write(f"--- {datetime.now():%d/%m/%Y %H:%M:%S}\n{texto}\n")
        if sys.stderr:
            sys.stderr.write(texto)
        QMessageBox.critical(j, tema.NOME, sem_formato(tr("Algo deu errado: {0}\n\nSuas edições continuam guardadas. "
                             "Os detalhes estão em:\n{1}", valor, sessao.dados / 'erros.log')))
    sys.excepthook = falha

    QLocalServer.removeServer(CANAL)
    servidor = QLocalServer()
    servidor.listen(CANAL)

    def chegou(recado):
        for a in recado.splitlines():
            if a != "mostrar":
                j.abrir_arquivo(a)
        j.setWindowState(j.windowState() & ~j.windowState().WindowMinimized)
        j.show()
        j.raise_()
        j.activateWindow()
    receber(servidor, chegou)

    j.aplicar_tema()
    if j.preparar(arquivos):  # a janela aparece antes de o motor de PDF ser carregado
        j.show()
        app.processEvents(QEventLoop.ExcludeUserInputEvents | QEventLoop.ExcludeSocketNotifiers)
        j.restaurar_sessao(arquivos)
    else:
        j.restaurar_sessao()
        j.show()
        QTimer.singleShot(200, tardio.pymupdf.carregar)  # adianta o que o primeiro PDF vai precisar
        QTimer.singleShot(400, tardio.np.carregar)
    QTimer.singleShot(5000, lambda: j.isVisible() and j.atualizador.todo_dia())  # depois de tudo aberto, para não atrasar
    saida = app.exec()
    if j.instalar:
        from .atualizar import instalar
        servidor.close()
        if not instalar(j.instalar):
            QMessageBox.warning(None, tema.NOME, tr("Não foi possível abrir o instalador da versão nova. O Caramelo continua como estava; abra-o de novo e tente outra vez."))
    elif j.reabrir:  # para trocar o idioma
        from .local import reabrir
        servidor.close()
        reabrir()
    return saida


if __name__ == "__main__":
    sys.exit(principal())
