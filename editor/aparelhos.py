"""De onde vêm as páginas a digitalizar: scanner, câmera e as fotos do celular vinculado. Só do Windows: no Linux, por enquanto, fica
a galeria, com as fotos do computador (`FONTES`).

Nada aqui liga um aparelho sozinho: listar só pergunta os nomes. As câmeras ligam em `Camera.start` e desligam ao parar.
"""
from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from .idioma import tr
from .local import WINDOWS

FOTOS = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")  # as HEIC não abrem, mas a pessoa precisa saber
DPIS = (150, 200, 300, 600)
FONTES = ("galeria", "camera", "scanner") if WINDOWS else ("galeria",)  # de onde a janela Digitalizar aceita páginas
CORES = ("cor", "cinza", "pb")
SEM_IMAGEM = tr("Esta câmera não mostrou imagem. Confira a conexão e ligue de novo.")


_soltas = set()


def encerrar(*tarefas: QThread, espera=2000):
    """Pede para acabarem e espera um pouco, ao todo. Um aparelho que não responde não pode prender a janela: a tarefa acaba sozinha depois."""
    for t in tarefas:
        t.requestInterruption()
    fim = time.monotonic() + espera / 1000
    for t in tarefas:
        if not t.wait(max(0, round((fim - time.monotonic()) * 1000))):
            _soltar(t)


def _soltar(t):
    def acabou():
        t.wait()
        _soltas.discard(t)
    t.setParent(None)
    _soltas.add(t)
    t.finished.connect(acabou)
    if t.isFinished():
        acabou()


def presas() -> bool:
    """Na saída do programa: ainda há tarefa esperando um aparelho que não responde? O Qt derrubaria o programa ao desmontá-la."""
    fim = time.monotonic() + 2
    return not all([t.wait(max(0, round((fim - time.monotonic()) * 1000))) for t in [*_soltas]])


@dataclass(frozen=True)
class Aparelho:
    tipo: str  # "scanner", "camera" ou "celular"
    id: str  # o do Windows; no celular, a pasta das fotos
    nome: str
    responde: bool = field(default=True, compare=False)  # False: celular vinculado, mas desligado ou longe


class Falha(Exception):
    """Com uma mensagem que já pode ir para a tela."""


def _raiz_do_celular() -> Path:
    """Onde o Windows 11 mostra o celular Android vinculado (Vincular ao Celular)."""
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "CrossDevice"


def celulares(espera=6) -> list[Aparelho]:
    """Os vinculados, primeiro os que respondem em `espera` segundos: um celular mudo não pode esconder o scanner."""
    achados = {}
    t = threading.Thread(target=_celulares, args=(achados,), daemon=True)
    t.start()
    t.join(espera)
    return sorted([*achados.values()], key=lambda a: not a.responde)


def _celulares(achados: dict):
    try:
        pastas = [p for p in _raiz_do_celular().iterdir() if p.is_dir()]
    except OSError:
        return
    onde = {p.name: p / "storage" / "DCIM" / "Camera" for p in pastas}
    achados.update({n: Aparelho("celular", str(f), n, False) for n, f in onde.items()})  # antes de perguntar: a resposta pode não vir
    for n, f in onde.items():
        try:
            if f.is_dir():
                achados[n] = Aparelho("celular", str(f), n)
        except OSError:
            pass


def ao_vivo(celular: Aparelho | None, cameras: list[Aparelho]) -> Aparelho | None:
    """A câmera que o Windows cria para o celular leva o nome dele: "A55 (Câmera Virtual do Windows)"."""
    return next((c for c in cameras if celular and re.fullmatch(re.escape(celular.nome) + r" \([^()]*\)", c.nome)), None)  # "A55" não é "A55 (2)"


def _do_windows(classe) -> list:
    from winrt.windows.devices.enumeration import DeviceClass, DeviceInformation
    return [d for d in DeviceInformation.find_all_async(getattr(DeviceClass, classe)).get() if d.is_enabled]


def listar() -> list[Aparelho]:
    """Scanners, celulares e câmeras, nesta ordem. Demora: não chame na linha principal."""
    import warnings
    achados = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        for tipo, classe in (("scanner", "IMAGE_SCANNER"), ("camera", "VIDEO_CAPTURE")):
            try:
                achados += [Aparelho(tipo, d.id, d.name.replace("\xa0", " ")) for d in _do_windows(classe)]
            except Exception:
                pass  # um Windows sem esse serviço ainda tem os outros
            if tipo == "scanner":
                achados += celulares()
    return achados


class Busca(QThread):
    achou = Signal(list)

    def run(self):
        self.achou.emit(listar())


# ---------------------------------------------------------------- scanner
@dataclass(frozen=True)
class Recursos:
    """O que o scanner aceita."""
    vidro: bool
    alimentador: bool
    duplex: bool
    cores: tuple
    dpis: tuple


def _origens(s):
    from winrt.windows.devices.scanners import ImageScannerScanSource as O
    return {"vidro": (O.FLATBED, s.flatbed_configuration) if s.is_scan_source_supported(O.FLATBED) else None,
            "alimentador": (O.FEEDER, s.feeder_configuration) if s.is_scan_source_supported(O.FEEDER) else None,
            "automatico": (O.AUTO_CONFIGURED, s.auto_configuration) if s.is_scan_source_supported(O.AUTO_CONFIGURED) else None}


def _modos():
    from winrt.windows.devices.scanners import ImageScannerColorMode as M
    return {"cor": M.COLOR, "cinza": M.GRAYSCALE, "pb": M.MONOCHROME}


def _abrir(id):
    from winrt.windows.devices.scanners import ImageScanner
    return ImageScanner.from_id_async(id).get()


def _recursos(s) -> Recursos:
    o = _origens(s)
    cfgs = [x[1] for k, x in o.items() if x and k != "automatico"]
    if not cfgs:
        return Recursos(False, False, False, (), ())  # ele mesmo escolhe tudo
    a, b = max(c.min_resolution.dpi_x for c in cfgs), min(c.max_resolution.dpi_x for c in cfgs)
    return Recursos(bool(o["vidro"]), bool(o["alimentador"]), bool(o["alimentador"]) and o["alimentador"][1].can_scan_duplex,
                    tuple(k for k, m in _modos().items() if all(c.is_color_mode_supported(m) for c in cfgs)),
                    tuple(d for d in DPIS if a <= d <= b) or (round(cfgs[0].desired_resolution.dpi_x),))


def motivo(e, camera=False) -> str:
    """O que dizer de um erro do scanner ou da câmera do Windows."""
    n = (getattr(e, "winerror", None) or 0) & 0xFFFFFFFF
    if n == 0x80070005 and not camera:  # o mesmo número serve a qualquer recusa: só na câmera a causa é a privacidade
        return str(e).strip()
    return {0x80210002: tr("O papel atolou no scanner."), 0x80210003: tr("Não há papel no alimentador."),
            0x80210004: tr("O scanner teve um problema com o papel."), 0x80210005: tr("O scanner está desligado ou desconectado."),
            0x80210006: tr("O scanner está ocupado. Feche o outro programa que o usa e tente de novo."), 0x80210007: tr("O scanner ainda está aquecendo. Espere um pouco e tente de novo."),
            0x8021000A: tr("O computador perdeu a conexão com o scanner."), 0x8021000D: tr("O scanner está travado. Destrave-o e tente de novo."),
            0x80210016: tr("A tampa do scanner está aberta."), 0x80210015: tr("O scanner está desligado ou desconectado."),
            0x80070005: tr("O Windows não deixou usar a câmera. Em Configurações, abra Privacidade e segurança, depois Câmera, e permita os aplicativos da área de trabalho."),
            0xC00D3704: tr("A câmera está em uso por outro programa. Feche-o e tente de novo."), 0xC00D3EA3: tr("A câmera está em uso por outro programa. Feche-o e tente de novo."),
            0xC00D3EA2: tr("A câmera foi desligada ou desconectada.")}.get(n) or str(e).strip() or type(e).__name__


class Exame(QThread):
    """Pergunta ao scanner o que ele aceita."""
    pronto = Signal(str, object)
    falhou = Signal(str, str)

    def __init__(self, id, pai):
        super().__init__(pai)
        self.id = id

    def run(self):
        try:
            self.pronto.emit(self.id, _recursos(_abrir(self.id)))
        except Exception as e:
            self.falhou.emit(self.id, motivo(e))


class Digitalizacao(QThread):
    """Uma passada do scanner: grava as imagens em `pasta` e avisa a cada página."""
    andou = Signal(int)

    def __init__(self, id, pasta, origem, duplex, cor, dpi, pai):
        super().__init__(pai)
        self.args, self.feitas, self.erro, self.parada = (id, Path(pasta), origem, duplex, cor, dpi), [], "", False

    def run(self):
        try:
            self._rodar(*self.args)
        except Exception as e:
            self.erro = str(e) if isinstance(e, Falha) else motivo(e)

    def _rodar(self, id, pasta, origem, duplex, cor, dpi):
        from winrt.windows.devices.scanners import ImageScannerFormat as F, ImageScannerResolution
        from winrt.windows.foundation import AsyncStatus
        from winrt.windows.storage import StorageFolder
        s = _abrir(id)
        o = _origens(s)
        fonte, cfg = o[origem] or o["automatico"] or next(x for x in o.values() if x)
        # sem perda quando o scanner deixa; o TIFF e o BMP trazem a resolução, e a janela Imagens para PDF já os lê
        cfg.format = next((f for f in (F.PNG, F.TIFF, F.DEVICE_INDEPENDENT_BITMAP, F.JPEG) if cfg.is_format_supported(f)), cfg.default_format)
        if o["automatico"] is None or fonte != o["automatico"][0]:
            if cor:
                cfg.color_mode = _modos()[cor]
            if dpi:
                cfg.desired_resolution = ImageScannerResolution(float(dpi), float(dpi))
            if origem == "alimentador" and o["alimentador"]:
                cfg.max_number_of_pages = 0  # até acabar o papel
                cfg.duplex = bool(duplex and cfg.can_scan_duplex)
        pasta.mkdir(parents=True, exist_ok=True)
        antes = set(pasta.iterdir())
        op = s.scan_files_to_folder_async(fonte, StorageFolder.get_folder_from_path_async(str(pasta)).get())
        op.progress = lambda _, n: self.andou.emit(int(n))
        while op.status == AsyncStatus.STARTED:
            if self.isInterruptionRequested() and not self.parada:
                self.parada = True
                op.cancel()
            time.sleep(.05)
        try:
            if op.status != AsyncStatus.CANCELED:
                op.get_results()
        finally:  # se o papel atolar na quinta folha, as quatro primeiras valem
            novas = sorted(set(pasta.iterdir()) - antes, key=lambda p: (p.stat().st_mtime_ns, p.name))
            self.feitas = [p for p in novas if p.stat().st_size]


# ---------------------------------------------------------------- câmera ao vivo
class Camera(QThread):
    """A imagem da câmera, do momento em que começa até `parar`."""
    quadro = Signal(QImage)
    falhou = Signal(str)

    def __init__(self, id, pai):
        super().__init__(pai)
        self.id, self.livre = id, True

    def run(self):
        try:
            self._rodar()
        except Exception as e:
            if not self.isInterruptionRequested():
                self.falhou.emit(str(e) if isinstance(e, Falha) else motivo(e, True))

    def _rodar(self):
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.capture import MediaCapture, MediaCaptureInitializationSettings, MediaCaptureMemoryPreference, StreamingCaptureMode
        from winrt.windows.media.capture.frames import MediaFrameReaderStartStatus, MediaFrameSourceKind
        from winrt.windows.storage.streams import Buffer
        cap, op = MediaCapture(), MediaCaptureInitializationSettings()
        op.video_device_id, op.streaming_capture_mode, op.memory_preference = self.id, StreamingCaptureMode.VIDEO, MediaCaptureMemoryPreference.CPU
        leitor = None
        try:
            cap.initialize_with_settings_async(op).get()
            if self.isInterruptionRequested():  # a pessoa desistiu enquanto o aparelho respondia
                return
            fontes = [f for f in cap.frame_sources.values() if f.info.source_kind == MediaFrameSourceKind.COLOR]
            if not fontes:
                raise Falha(SEM_IMAGEM)
            fonte = fontes[0]
            formatos = [f for f in fonte.supported_formats if f.video_format]
            if formatos:  # a maior imagem que não seja lenta demais
                taxa = lambda f: f.frame_rate.numerator / max(1, f.frame_rate.denominator)  # noqa: E731
                fonte.set_format_async(max(formatos, key=lambda f: (taxa(f) >= 4, f.video_format.width * f.video_format.height, -abs(taxa(f) - 15)))).get()
            leitor = cap.create_frame_reader_async(fonte).get()
            if leitor.start_async().get() != MediaFrameReaderStartStatus.SUCCESS:
                raise Falha(SEM_IMAGEM)
            ultimo = time.monotonic()
            while not self.isInterruptionRequested():
                r = leitor.try_acquire_latest_frame() if self.livre else None
                v = r.video_media_frame if r else None
                b = v.software_bitmap if v else None
                if b is None:
                    if time.monotonic() - ultimo > 20 and self.livre:
                        raise Falha(SEM_IMAGEM)
                    time.sleep(.02)
                    continue
                c = SoftwareBitmap.convert(b, BitmapPixelFormat.BGRA8, BitmapAlphaMode.IGNORE)
                w, h = c.pixel_width, c.pixel_height
                dados = Buffer(w * h * 4)
                c.copy_to_buffer(dados)
                for x in (c, b, r):
                    x.close()
                self.livre, ultimo = False, time.monotonic()  # a janela avisa quando acabar de mostrar: sem fila de imagens
                self.quadro.emit(QImage(bytes(memoryview(dados)), w, h, w * 4, QImage.Format_RGB32).copy())
        finally:
            if leitor:
                try:
                    leitor.stop_async().get()
                except Exception:
                    pass  # o aparelho já foi embora
                leitor.close()
            cap.close()


# ---------------------------------------------------------------- fotos do celular
def fotos_em(pasta) -> dict:
    """{caminho: (tamanho, data)} das fotos. OSError se o celular não responder."""
    with os.scandir(pasta) as d:
        return {e.path: (s.st_size, s.st_mtime) for e in d if e.name.lower().endswith(FOTOS) and not e.name.startswith(".") for s in [e.stat()]}


class Chegada(QThread):
    """Avisa das fotos tiradas depois que ela começou, uma vez cada, quando já chegaram inteiras."""
    chegou = Signal(str)
    alcance = Signal(bool)  # o celular responde ou não

    def __init__(self, pasta, pai, cada=1.5):
        super().__init__(pai)
        self.pasta, self.cada = pasta, cada

    def run(self):
        ja, antes, ligado = None, {}, None
        while not self.isInterruptionRequested():
            try:
                agora = fotos_em(self.pasta)
            except OSError:
                agora = None
            if (agora is not None) != ligado:
                ligado = agora is not None
                self.alcance.emit(ligado)
            if agora is not None:
                if ja is None:
                    ja = set(agora)  # as que já estavam lá não interessam
                for c in sorted((c for c in agora if c not in ja and agora[c][0] and antes.get(c) == agora[c]), key=lambda c: agora[c][1]):
                    ja.add(c)
                    self.chegou.emit(c)
                antes = agora
            fim = time.monotonic() + self.cada
            while time.monotonic() < fim and not self.isInterruptionRequested():
                time.sleep(.05)
