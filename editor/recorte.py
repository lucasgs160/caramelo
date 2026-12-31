"""Retirar o fundo e isolar um elemento da imagem, com modelos que rodam no computador, sem internet.

- Fundo: ISNet (isnet-general-use). Em fundo liso, como papel ou gráfico, uma conta simples de cor
  é mais rápida e preserva letras e traços finos, que o modelo costuma perder.
- Elemento: MobileSAM, a versão leve do Segment Anything. A imagem é lida uma vez (1 a 2 s); cada clique é imediato.
"""
from __future__ import annotations

import hashlib
import os
import threading

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter

from .idioma import tr
from .local import MODELOS, RAIZ
from .pacotes import DLL, DLL_TAMANHO, PACOTE, SOMA, TAMANHO
from .pacotes import ORIGEM as ORIGEM_PACOTE
from .tardio import np

PASTAS = tuple(dict.fromkeys((MODELOS, RAIZ / "modelos")))  # onde procurar; o que é baixado vai para a primeira
FUNDO = "isnet-general-use.onnx"
OLHO, MAO = "mobile_sam.encoder.onnx", "sam_vit_h_4b8939.decoder.quant.onnx"
_ALT, _LARG = 684, 1024  # tamanho de entrada fixo do modelo de elementos
_sessoes, _trava = {}, threading.Lock()


# De onde os modelos são baixados, com o tamanho e a impressão digital (SHA-256) de cada um.
ORIGEM = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
ARQUIVOS = {
    FUNDO: (178648008, "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a"),
    OLHO: (28157098, "413d0cde1c77c02405cd82a8e12c15f22fbf8e844c0fb3ef927cf04df9f586e5"),
    MAO: (8755382, "c4781fd309ec4a9ca8613aa632e8886e3c6a80a9d1d1f2d9cccd85402423c6b9"),
    PACOTE: (TAMANHO, SOMA),  # não é um modelo: é o Ghostscript, para PDF/A e PDF/X
}
OUTRAS_ORIGENS = {PACOTE: ORIGEM_PACOTE}
DEPOIS = {PACOTE: (DLL, DLL_TAMANHO)}  # o que fica no lugar do arquivo baixado, depois do primeiro uso


def endereco(nome) -> str:
    return OUTRAS_ORIGENS.get(nome, ORIGEM) + nome


class FaltaModelo(Exception):
    """Modelos que ainda não foram baixados, ou que não são iguais aos originais."""

    def __init__(self, nomes):
        super().__init__(tr("Esta função precisa de {0} MB que ainda não foram baixados.", round(sum(ARQUIVOS[n][0] for n in nomes) / 1e6)))
        self.nomes = nomes


def ler_modelo(nome) -> bytes | None:
    """O arquivo inteiro, só se for igual ao original. Ele pode ter vindo de outra pasta ou ter sido trocado depois de baixado."""
    tam, soma = ARQUIVOS[nome]
    for p in PASTAS:
        try:
            if (p / nome).stat().st_size != tam:
                continue
            b = (p / nome).read_bytes()
        except OSError:
            continue
        if hashlib.sha256(b).hexdigest() == soma:
            return b
    return None


def exigir(*nomes):
    """Deixa os modelos prontos para uso. O aviso traz de uma vez todos os que faltam."""
    falta = []
    for n in nomes:
        try:
            _sessao(n)
        except FaltaModelo:
            falta.append(n)
    if falta:
        raise FaltaModelo(falta)


def _sessao(nome):
    with _trava:
        if nome not in _sessoes:
            modelo = ler_modelo(nome)  # o que foi conferido é o que se usa: o arquivo não é lido de novo
            if modelo is None:
                raise FaltaModelo([nome])
            os.environ["ORT_DISABLE_TELEMETRY"] = "1"  # antes de carregar: o app não coleta nem envia dados de uso
            import onnxruntime as ort
            ort.disable_telemetry_events()
            o = ort.SessionOptions()
            o.log_severity_level = 3
            o.enable_mem_pattern = False
            _sessoes[nome] = ort.InferenceSession(modelo, o, providers=["CPUExecutionProvider"])
        return _sessoes[nome]


def soltar():
    """Libera a memória dos modelos."""
    with _trava:
        _sessoes.clear()


def matriz(img: QImage) -> np.ndarray:
    """RGB, com as partes transparentes sobre branco."""
    f = QImage(img.size(), QImage.Format_RGB32)
    f.fill(Qt.white)
    p = QPainter(f)
    p.drawImage(0, 0, img)
    p.end()
    a = np.frombuffer(f.constBits(), np.uint8).reshape(f.height(), f.bytesPerLine())[:, :f.width() * 4]
    return a.reshape(f.height(), f.width(), 4)[:, :, 2::-1].copy()


def _escalar(a: np.ndarray, w: int, h: int) -> np.ndarray:
    from PIL import Image
    if a.dtype != np.uint8:
        return np.asarray(Image.fromarray(a.astype(np.float32), "F").resize((w, h), Image.BILINEAR))
    return np.asarray(Image.fromarray(a).resize((w, h), Image.LANCZOS))


# ---------------------------------------------------------------- fundo
def fundo_liso(rgb: np.ndarray):
    """Cor do fundo em cada ponto, quando a borda é quase toda de uma cor só; senão, None.

    A cor pode variar aos poucos, como a sombra em uma foto de papel.
    """
    h, w = rgb.shape[:2]
    e = max(1, min(h, w) // 100)
    y, x = np.mgrid[:h, :w].astype(np.float32)
    b = np.ones((h, w), bool)
    b[e:-e, e:-e] = False
    pts = np.stack([np.ones(b.sum(), np.float32), x[b] / w, y[b] / h], 1)
    cores = rgb[b].astype(np.float32)
    if len(pts) > 40000:
        k = len(pts) // 20000
        pts, cores = pts[::k], cores[::k]
    bons = np.abs(cores - np.median(cores, 0)).max(1) < 60
    for _ in range(3):
        if bons.mean() < .6:
            return None
        c = np.linalg.lstsq(pts[bons], cores[bons], rcond=None)[0]
        bons = np.abs(cores - pts @ c).max(1) < 18
    if bons.mean() < .93:
        return None
    return c[0] + (x / w)[..., None] * c[1] + (y / h)[..., None] * c[2]


def _espalhar(livre: np.ndarray, ja: np.ndarray, voltas: int) -> np.ndarray:
    """Preenche a partir de `ja`, por linhas e colunas inteiras, sem atravessar o que não é livre."""
    ja = ja & livre
    for _ in range(voltas):
        antes = np.count_nonzero(ja)
        for eixo in (1, 0):
            n = livre.shape[eixo]
            idx = np.arange(1, n + 1, dtype=np.int32)
            idx = idx[None, :] if eixo else idx[:, None]
            for volta in (1, -1):
                l = np.flip(livre, eixo) if volta < 0 else livre
                g = np.flip(ja, eixo) if volta < 0 else ja
                m = l & (np.maximum.accumulate(g * idx, eixo) > np.maximum.accumulate(~l * idx, eixo))
                ja = ja | (np.flip(m, eixo) if volta < 0 else m)
        if np.count_nonzero(ja) == antes:
            break
    return ja


def _ligado_a_borda(m: np.ndarray) -> np.ndarray:
    """Partes de `m` que alcançam a borda: o branco dentro de um desenho não é fundo."""
    h, w = m.shape
    borda = np.zeros_like(m)
    borda[0] = borda[-1] = borda[:, 0] = borda[:, -1] = True
    k = max(1, max(h, w) // 700)
    if k > 1:  # primeiro em tamanho reduzido, só onde o bloco todo é livre
        a, b = h // k, w // k
        bloco = m[:a * k, :b * k].reshape(a, k, b, k).all((1, 3))
        ini = np.zeros_like(bloco)
        ini[0] = ini[-1] = ini[:, 0] = ini[:, -1] = True
        g = _espalhar(bloco, ini, 200)
        borda[:a * k, :b * k] |= np.repeat(np.repeat(g, k, 0), k, 1)
        return _espalhar(m, borda, 12)
    return _espalhar(m, borda, 200)


def _mascara_lisa(rgb, cor, dentro):
    """Máscara pela cor do fundo, ou None quando o fundo só parecia liso."""
    from PIL import Image, ImageFilter
    d = np.abs(rgb - cor).max(2)
    fora = d < 26
    if not dentro:
        fora = _ligado_a_borda(fora)
    m = np.where(fora, 0, 255).astype(np.uint8)
    # contorno suave: junto ao fundo, a opacidade acompanha a diferença de cor
    viz = fora.copy()
    viz[1:] |= fora[:-1]
    viz[:-1] |= fora[1:]
    viz[:, 1:] |= fora[:, :-1]
    viz[:, :-1] |= fora[:, 1:]
    beira = viz & ~fora
    # em papel ou gráfico, o desenho começa de repente; em foto com fundo em degradê, a cor muda aos poucos
    perto = np.asarray(Image.fromarray(np.clip(d, 0, 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(9)))
    if beira.any() and (perto[beira] < 48).mean() > .12:
        return None
    m[beira] = np.clip(d[beira] * 2.2, 60, 255).astype(np.uint8)
    return m


def sem_fundo(rgb: np.ndarray, dentro=False) -> tuple[np.ndarray, bool]:
    """Máscara de 0 (fundo) a 255 (elemento principal) e se o fundo era liso.

    `dentro`: em fundo liso, tira também a cor do fundo das áreas fechadas, como o miolo de uma letra.
    """
    cor = fundo_liso(rgb)
    if cor is not None:
        m = _mascara_lisa(rgb, cor, dentro)
        if m is not None:
            return m, True
    exigir(FUNDO)
    h, w = rgb.shape[:2]
    x = _escalar(rgb, 1024, 1024).astype(np.float32)
    x = (x / max(x.max(), 1e-6) - .5).transpose(2, 0, 1)[None]
    s = _sessao(FUNDO)
    m = s.run([s.get_outputs()[0].name], {s.get_inputs()[0].name: x})[0][0, 0]
    return np.clip(_escalar(m, w, h) * 255, 0, 255).astype(np.uint8), False


# ---------------------------------------------------------------- elemento
class Elementos:
    """Imagem lida uma vez, para responder a vários cliques."""

    def __init__(self, rgb: np.ndarray):
        exigir(OLHO, MAO)
        self.h, self.w = rgb.shape[:2]
        self.k = min(_LARG / self.w, _ALT / self.h)
        w, h = max(1, round(self.w * self.k)), max(1, round(self.h * self.k))
        x = np.zeros((_ALT, _LARG, 3), np.float32)
        x[:h, :w] = _escalar(rgb, w, h)
        self.area = h, w
        s = _sessao(OLHO)
        self.leitura = s.run(None, {s.get_inputs()[0].name: x})[0]
        _sessao(MAO)

    def em(self, pontos) -> np.ndarray:
        """`pontos`: [(x, y, dentro?)]. Máscara do elemento, de 0 a 255, do tamanho da imagem."""
        c = np.array([[x * self.k, y * self.k] for x, y, _ in pontos] + [[0, 0]], np.float32)[None]
        r = np.array([1 if d else 0 for *_, d in pontos] + [-1], np.float32)[None]
        m = _sessao(MAO).run(None, {
            "image_embeddings": self.leitura, "point_coords": c, "point_labels": r,
            "mask_input": np.zeros((1, 1, 256, 256), np.float32), "has_mask_input": np.zeros(1, np.float32),
            "orig_im_size": np.array([_ALT, _LARG], np.float32)})[0]
        h, w = self.area
        m = _escalar(m[0, 0][:h, :w], self.w, self.h)
        return np.clip(m * 200 + 128, 0, 255).astype(np.uint8)
