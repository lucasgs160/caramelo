"""Compacta um PDF em um processo à parte, para a janela não travar e poder cancelar.

Uso: python -m editor --compactar entrada saída nível   (a senha, se houver, vem pela entrada padrão)
"""

import pymupdf

NIVEIS = {"leve": (330, 220, 85), "media": (200, 150, 75), "forte": (130, 100, 60)}  # reduz acima de, para, qualidade


def compactar(entrada, saida, nivel, senha=None):
    d = pymupdf.open(entrada)
    if d.needs_pass and not d.authenticate(senha or ""):
        raise ValueError("senha")
    limite, alvo, q = NIVEIS[nivel]
    d.rewrite_images(dpi_threshold=limite, dpi_target=alvo, quality=q, bitonal=False)
    if not d.is_form_pdf:  # o campo pode precisar de letras que ainda não aparecem no documento
        d.subset_fonts()
    for i in range(d.page_count):
        if d.xref_get_key(d.page_xref(i), "Thumb")[0] != "null":
            d.xref_set_key(d.page_xref(i), "Thumb", "null")
    n = d.page_count
    d.save(saida, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, use_objstms=1, encryption=pymupdf.PDF_ENCRYPT_KEEP)
    d.close()
    c = pymupdf.open(saida)
    if c.needs_pass:
        c.authenticate(senha or "")
    if c.page_count != n:
        raise ValueError("páginas")


def principal(args) -> int:
    try:
        with open(0, "rb", closefd=False) as f:  # sem console, sys.stdin pode não existir
            senha = f.read().decode("utf-8")
    except OSError:
        senha = ""
    try:
        compactar(*args[:3], senha or None)
    except Exception as e:
        with open(2, "wb", closefd=False) as f:  # sem console, sys.stderr também não existe
            f.write(f"{type(e).__name__}: {e}\n".encode("utf-8"))
        return 1
    return 0
