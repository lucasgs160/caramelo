"""A folha de papel dentro de uma foto: achar os quatro cantos, endireitar e clarear o fundo.

Só cálculo, neste computador. Os cantos são frações da foto (0 a 1), na ordem: alto à esquerda, alto à direita,
baixo à direita, baixo à esquerda.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QImage, QPainter, QPolygonF, QTransform

from .recorte import matriz
from .tardio import np

LADO = 480  # a foto é reduzida a isto para procurar a folha
MAIOR = 4000  # pontos de imagem no lado maior da página pronta: um A4 a mais de 300 por polegada
PAPEIS = ((595.276, 841.89), (612, 792), (612, 1008))  # A4, Carta e Ofício, em pontos
INTEIRA = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
MODOS = ("clarear", "cinza", "original")


# ---------------------------------------------------------------- achar
def _bordas(img: QImage):
    """(força, ângulo da normal) de cada ponto. O texto some antes: só o contorno do papel interessa."""
    from PIL import Image, ImageFilter
    p = img.scaled(LADO, LADO, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    x = Image.fromarray(matriz(p)).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9)).filter(ImageFilter.GaussianBlur(1.4))
    a = np.asarray(x).astype(np.float32)
    gx, gy = np.zeros_like(a), np.zeros_like(a)
    gx[:, 1:-1], gy[1:-1] = a[:, 2:] - a[:, :-2], a[2:] - a[:-2]
    f = np.hypot(gx, gy)
    k = f.argmax(2)[..., None]
    pega = lambda m: np.take_along_axis(m, k, 2)[..., 0]  # noqa: E731
    return pega(f), np.arctan2(pega(gy), pega(gx)) % math.pi


def _retas(f, ang, corte):
    """As retas mais fortes: [(ângulo da normal, distância da origem)]. Cada ponto só vota perto do seu próprio ângulo."""
    y, x = np.nonzero(f > corte)
    if len(y) < 40:
        return []
    peso, a0 = np.minimum(f[y, x], corte * 4), np.round(np.degrees(ang[y, x])).astype(int)
    diag = int(math.hypot(*f.shape)) + 2
    votos = np.zeros((180, 2 * diag), np.float32)
    for d in range(-4, 5):
        g = (a0 + d) % 180
        r = np.radians(g)
        np.add.at(votos, (g, np.round(x * np.cos(r) + y * np.sin(r)).astype(int) + diag), peso)
    votos[:, 1:-1] = votos[:, :-2] + 2 * votos[:, 1:-1] + votos[:, 2:]
    achadas, piso = [], votos.max() * .08
    while len(achadas) < 26:
        g, r = divmod(int(votos.argmax()), votos.shape[1])
        if votos[g, r] <= piso:
            break
        achadas.append((math.radians(g), r - diag))
        for d in range(-6, 7):  # a mesma reta, em ângulos vizinhos; ao passar de 180°, a distância troca de sinal
            q, s = g + d, r
            if not 0 <= q < 180:
                q, s = q % 180, 2 * diag - r
            votos[q, max(0, s - 7):s + 8] = 0
    return achadas


def _cruzam(a, b):
    """O ponto em comum de duas retas, para vetores de retas."""
    det = np.cos(a[0]) * np.sin(b[0]) - np.sin(a[0]) * np.cos(b[0])
    det = np.where(np.abs(det) < 1e-6, 1e-6, det)
    return (a[1] * np.sin(b[0]) - b[1] * np.sin(a[0])) / det, (np.cos(a[0]) * b[1] - np.cos(b[0]) * a[1]) / det


def _apoio(f, ang, corte, p, q, n=48):
    """Quanto de cada lado, de p a q, tem mesmo uma borda na direção dele: 0 a 1."""
    t = np.linspace(.04, .96, n)[None, :]
    (px, py), (qx, qy) = p, q
    x, y = px[:, None] + (qx - px)[:, None] * t, py[:, None] + (qy - py)[:, None] * t
    normal = (np.arctan2(qy - py, qx - px) + math.pi / 2)[:, None]
    melhor = np.zeros_like(x)
    for d in (-2, -1, 0, 1, 2):
        i, j = np.round(y + d * np.sin(normal)).astype(int), np.round(x + d * np.cos(normal)).astype(int)
        dentro = (i >= 0) & (j >= 0) & (i < f.shape[0]) & (j < f.shape[1])
        i, j = np.clip(i, 0, f.shape[0] - 1), np.clip(j, 0, f.shape[1] - 1)
        certo = np.abs(np.sin(ang[i, j] - normal)) < .3
        melhor = np.maximum(melhor, np.where(dentro & certo, np.minimum(f[i, j] / corte, 1), 0))
    return melhor.mean(1)


def _dentro(f, corte, X, Y, n=14):
    """Quanto do interior tem bordas: quase nada em uma folha, muito em uma toalha estampada."""
    u, v = (g.ravel()[None, :] for g in np.meshgrid(np.linspace(.08, .92, n), np.linspace(.08, .92, n)))
    ponto = lambda C: (C[:, 0:1] * (1 - u) + C[:, 1:2] * u) * (1 - v) + (C[:, 3:4] * (1 - u) + C[:, 2:3] * u) * v  # noqa: E731
    i, j = (np.clip(np.round(ponto(C)).astype(int), 0, m - 1) for C, m in ((Y, f.shape[0]), (X, f.shape[1])))
    return np.minimum(f[i, j] / corte, 1).mean(1)


def _ajustada(f, ang, corte, p, q):
    """A reta que melhor passa pelos pontos de borda entre p e q."""
    comp = math.hypot(q[0] - p[0], q[1] - p[1])
    ux, uy = (q[0] - p[0]) / comp, (q[1] - p[1]) / comp
    y, x = np.nonzero(f > corte * .6)
    ao_longo, longe = (x - p[0]) * ux + (y - p[1]) * uy, -(x - p[0]) * uy + (y - p[1]) * ux
    m = (np.abs(longe) < 4) & (ao_longo > comp * .03) & (ao_longo < comp * .97) & (np.abs(np.sin(ang[y, x] - math.atan2(ux, -uy))) < .3)
    if m.sum() < 20:
        n = math.atan2(ux, -uy)
        return n, p[0] * math.cos(n) + p[1] * math.sin(n)
    s, d, w = ao_longo[m], longe[m], f[y, x][m]
    b, a = np.polyfit(s, d, 1, w=np.sqrt(w))
    n = math.atan2(ux + b * -uy, -(uy + b * ux))  # a normal da reta já inclinada
    return n, (p[0] - uy * a) * math.cos(n) + (p[1] + ux * a) * math.sin(n)


def achar(img: QImage):
    """Os quatro cantos da folha, ou None se não houver um contorno claro."""
    if img.isNull() or min(img.width(), img.height()) < 40:
        return None
    f, ang = _bordas(img)
    alt, larg = f.shape
    corte = max(7.0, float(np.percentile(f, 90)) * .6)
    retas = _retas(f, ang, corte)
    deitadas = [r for r in retas if math.sin(r[0]) >= math.sqrt(.5)][:9]
    em_pe = [r for r in retas if math.sin(r[0]) < math.sqrt(.5)][:9]
    # a folha pode sair da foto por um dos lados: a beira da foto serve de lado, com pouco valor
    deitadas += [(math.pi / 2, 0), (math.pi / 2, alt - 1)]
    em_pe += [(0.0, 0), (0.0, larg - 1)]
    beira_d, beira_p = len(deitadas) - 2, len(em_pe) - 2
    par = lambda n: [(i, j) for i in range(n) for j in range(i + 1, n)]  # noqa: E731
    comb = np.array([(*a, *b) for a in par(len(deitadas)) for b in par(len(em_pe))])
    D, P = np.array(deitadas, float).T, np.array(em_pe, float).T
    a, b, c, d = D[:, comb[:, 0]], D[:, comb[:, 1]], P[:, comb[:, 2]], P[:, comb[:, 3]]
    meio = lambda r, vert: (r[1] - (larg / 2 * np.cos(r[0]) if vert else alt / 2 * np.sin(r[0]))) / (np.sin(r[0]) if vert else np.cos(r[0]))  # noqa: E731
    troca = meio(a, True) > meio(b, True)  # a de cima primeiro, e a da esquerda também
    a, b = np.where(troca, b, a), np.where(troca, a, b)
    troca = meio(c, False) > meio(d, False)
    c, d = np.where(troca, d, c), np.where(troca, c, d)
    q = [_cruzam(a, c), _cruzam(a, d), _cruzam(b, d), _cruzam(b, c)]
    X, Y = np.array([v[0] for v in q]).T, np.array([v[1] for v in q]).T
    vx, vy = np.roll(X, -1, 1) - X, np.roll(Y, -1, 1) - Y
    lado = np.hypot(vx, vy) + 1e-6
    giro = (vx * np.roll(vy, -1, 1) - vy * np.roll(vx, -1, 1)) / (lado * np.roll(lado, -1, 1))  # seno do canto
    area = .5 * np.abs((X * np.roll(Y, -1, 1) - np.roll(X, -1, 1) * Y).sum(1)) / (alt * larg)
    folga = .03 * max(alt, larg)
    serve = ((giro > .72).all(1) & (area > .1) & (X > -folga).all(1) & (X < larg + folga).all(1) & (Y > -folga).all(1) & (Y < alt + folga).all(1)
             & (lado.min(1) > .2 * min(alt, larg)))
    if not serve.any():
        return None
    X, Y, area, comb = X[serve], Y[serve], area[serve], comb[serve]
    ap = np.stack([_apoio(f, ang, corte, (X[:, i], Y[:, i]), (X[:, (i + 1) % 4], Y[:, (i + 1) % 4])) for i in range(4)], 1)
    na_beira = (comb[:, :2] >= beira_d).sum(1) + (comb[:, 2:] >= beira_p).sum(1)
    reais = np.sort(ap, 1)
    # com lados na beira da foto, os outros é que têm de convencer
    minimo = np.where(na_beira == 0, reais[:, 0], np.where(na_beira == 1, reais[:, 1], 0))
    nota = ap.mean(1) + .22 * np.sqrt(area) - .1 * na_beira - 1.8 * _dentro(f, corte, X, Y)
    nota[(minimo < .5) | (na_beira > 1)] = -1
    k = int(nota.argmax())
    if nota[k] < .55:
        return None
    pts = [(float(X[k, i]), float(Y[k, i])) for i in range(4)]
    lados = [_ajustada(f, ang, corte, pts[i], pts[(i + 1) % 4]) if ap[k, i] > .5 else None for i in range(4)]
    for i in range(4):
        if lados[i] is None:  # a beira da foto fica como está
            (px, py), (qx, qy) = pts[i], pts[(i + 1) % 4]
            n = math.atan2(qx - px, -(qy - py))
            lados[i] = n, px * math.cos(n) + py * math.sin(n)
    fim = [_cruzam(np.array(lados[i - 1]), np.array(lados[i])) for i in range(4)]
    if any(math.dist(p, r) > 14 for p, r in zip(fim, pts)):
        fim = pts
    cx, cy = (sum(float(p[i]) for p in fim) / 4 for i in (0, 1))
    fim = [(x + (cx - x) * .012, y + (cy - y) * .012) for x, y in fim]  # uns 2 mm para dentro, para a mesa não aparecer na beirada
    return tuple((min(1.0, max(0.0, (float(x) + .5) / larg)), min(1.0, max(0.0, (float(y) + .5) / alt))) for x, y in fim)


# ---------------------------------------------------------------- endireitar
def valida(cantos) -> bool:
    """Quatro cantos na ordem, sem lados que se cruzem nem um canto para dentro."""
    v = [(cantos[(i + 1) % 4][0] - cantos[i][0], cantos[(i + 1) % 4][1] - cantos[i][1]) for i in range(4)]
    return all(v[i][0] * v[(i + 1) % 4][1] - v[i][1] * v[(i + 1) % 4][0] > 2e-4 for i in range(4))


def proporcao(cantos, w, h) -> float:
    """Largura dividida pela altura do papel. Os lados medidos na foto enganam: o que está longe parece menor."""
    p = [np.array([(x - .5) * w, (y - .5) * h, 1.0]) for x, y in cantos]
    m1, m2, m4, m3 = p  # a ordem da conta de Zhang e He: os dois de cima, depois os dois de baixo
    lado = lambda i, j: math.hypot(*(p[i] - p[j])[:2])  # noqa: E731
    simples = (lado(0, 1) + lado(2, 3)) / max(1e-6, lado(1, 2) + lado(3, 0))
    try:
        k2 = np.dot(np.cross(m1, m4), m3) / np.dot(np.cross(m2, m4), m3)
        k3 = np.dot(np.cross(m1, m4), m2) / np.dot(np.cross(m3, m4), m2)
        n2, n3 = k2 * m2 - m1, k3 * m3 - m1
        if abs(n2[2]) < .03 or abs(n3[2]) < .03:  # quase sem perspectiva em uma direção: a conta não se sustenta
            return simples
        f2 = -(n2[0] * n3[0] + n2[1] * n3[1]) / (n2[2] * n3[2])
        if not .3 < math.sqrt(max(0, f2)) / max(w, h) < 4:
            return simples
        r = math.sqrt((n2[0] ** 2 / f2 + n2[1] ** 2 / f2 + n2[2] ** 2) / (n3[0] ** 2 / f2 + n3[1] ** 2 / f2 + n3[2] ** 2))
        return r if abs(math.log(r / simples)) < .5 else simples
    except (ZeroDivisionError, ValueError, FloatingPointError):
        return simples


def papel(razao: float, folga=.045):
    """(largura, altura) em pontos: a do papel comum mais parecido ou, sem nenhum, com o lado maior do A4.

    A folga cobre o erro de medir a folha em perspectiva. Na foto inteira não há esse erro: uma foto comum, de 3 por 4,
    passaria por Carta e sairia mais estreita."""
    alta = min(razao, 1 / razao)
    w, h = min(PAPEIS, key=lambda t: abs(math.log(alta * t[1] / t[0])))
    if abs(math.log(alta * h / w)) > folga:
        w, h = PAPEIS[0][1] * alta, PAPEIS[0][1]
    return (w, h) if razao <= 1 else (h, w)


def endireitar(img: QImage, cantos) -> tuple[QImage, tuple]:
    """(a folha vista de frente, o tamanho dela em pontos). Sem corte (`INTEIRA`), a foto fica como está."""
    w, h = img.width(), img.height()
    if tuple(cantos) == INTEIRA:
        return (img if max(w, h) <= MAIOR else img.scaled(MAIOR, MAIOR, Qt.KeepAspectRatio, Qt.SmoothTransformation)), papel(w / h, .01)
    folha = papel(proporcao(cantos, w, h))
    p = [QPointF(x * w, y * h) for x, y in cantos]
    lado = lambda i, j: math.hypot(p[i].x() - p[j].x(), p[i].y() - p[j].y())  # noqa: E731
    por_ponto = max(max(lado(0, 1), lado(2, 3)) / folha[0], max(lado(1, 2), lado(3, 0)) / folha[1])  # nada do que a foto tem se perde
    k = min(por_ponto, MAIOR / max(folha))
    tam = QSize(max(1, round(folha[0] * k)), max(1, round(folha[1] * k)))
    t = QTransform.quadToQuad(QPolygonF(p), QPolygonF([QPointF(0, 0), QPointF(tam.width(), 0), QPointF(tam.width(), tam.height()), QPointF(0, tam.height())]))
    if not isinstance(t, QTransform):
        raise ValueError("cantos")
    saida = QImage(tam, QImage.Format_RGB32)
    saida.fill(Qt.white)
    q = QPainter(saida)
    q.setRenderHint(QPainter.SmoothPixmapTransform)
    q.setTransform(t)
    q.drawImage(0, 0, img)
    q.end()
    return saida, folha


# ---------------------------------------------------------------- clarear
def _papel_em(a):
    """A cor do papel em cada parte da página: a sombra da mão e a luz amarela ficam nela."""
    from PIL import Image, ImageFilter
    alt, larg = a.shape[:2]
    n = max(1, round(max(alt, larg) / 640))
    p = a[::n, ::n]
    b = max(6, max(p.shape[:2]) // 40)  # o lado de cada parte
    ny, nx = max(1, p.shape[0] // b), max(1, p.shape[1] // b)
    q = p[:ny * b, :nx * b] if p.shape[0] >= b and p.shape[1] >= b else p
    if q.shape[0] < ny * b or q.shape[1] < nx * b:
        return np.full((1, 1, 3), np.percentile(p, 90), np.float32)
    g = np.percentile(q.reshape(ny, b, nx, b, 3).transpose(0, 2, 1, 3, 4).reshape(ny, nx, b * b, 3), 88, axis=2).astype(np.float32)
    im = lambda x: Image.fromarray(np.clip(x, 0, 255).astype(np.uint8))  # noqa: E731
    volta = np.asarray(im(g).filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(5))).astype(np.float32)
    figura = (g / np.maximum(volta, 1)).min(2, keepdims=True) < .72  # a sombra muda aos poucos; o que cai de repente está impresso
    return np.asarray(im(np.where(figura, volta, g)).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.2))).astype(np.float32)


def tratar(img: QImage, modo: str) -> QImage:
    """"clarear": papel branco e cores mantidas. "cinza": o mesmo, sem cor, com letras mais escuras."""
    if modo == "original":
        return img
    from PIL import Image
    a = matriz(img)
    alt, larg = a.shape[:2]
    fundo = _papel_em(a)
    fundo = np.stack([np.asarray(Image.fromarray(fundo[..., c]).resize((max(1, larg // 8), max(1, alt // 8)), Image.BICUBIC)) for c in range(3)], 2)
    saida = np.empty((alt, larg, 3) if modo == "clarear" else (alt, larg), np.uint8)
    linhas = np.clip((np.arange(alt) * fundo.shape[0]) // alt, 0, fundo.shape[0] - 1)
    cols = np.clip((np.arange(larg) * fundo.shape[1]) // larg, 0, fundo.shape[1] - 1)
    baixo, alto = (.18, .93) if modo == "clarear" else (.3, .9)
    for y in range(0, alt, 256):  # em faixas: uma foto grande não ocupa a memória toda
        f = a[y:y + 256].astype(np.float32) / np.maximum(fundo[linhas[y:y + 256]][:, cols], 24)
        if modo == "cinza":
            f = f @ np.array([.299, .587, .114], np.float32)
        saida[y:y + 256] = np.clip((f - baixo) / (alto - baixo) * 255, 0, 255).astype(np.uint8)
    fmt = QImage.Format_RGB888 if modo == "clarear" else QImage.Format_Grayscale8
    return QImage(saida.tobytes(), larg, alt, saida.strides[0], fmt).copy()
