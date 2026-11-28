"""Desenha os fundos das páginas do relatório (PNG) a partir de report_layout.py.

O desenho faz o papel do Figma: cabeçalho escuro com abas e introdução, painel de KPIs,
perguntas de seção, cartões brancos com sombra e a pergunta de cada visual, rodapé com navegação.
Os visuais do Power BI ficam transparentes por cima.

Requer as fontes Segoe UI (Windows). Saída: powerbi/theme/backgrounds/<pagina>.png

Uso: uv run python scripts/make_backgrounds.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_layout as L  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "powerbi" / "theme" / "backgrounds"
SCALE = 1.5  # 1920 unidades -> 2880 px: nítido sem arquivo pesado
FONTS = Path("C:/Windows/Fonts")


def font(weight: str, size: float) -> ImageFont.FreeTypeFont:
    name = {"regular": "segoeui.ttf", "semibold": "seguisb.ttf", "bold": "segoeuib.ttf"}[weight]
    return ImageFont.truetype(str(FONTS / name), int(size * SCALE))


def s(v: float) -> int:
    return int(round(v * SCALE))


def rect(r: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x, y, w, h = r
    return s(x), s(y), s(x + w), s(y + h)


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def shadow(img: Image.Image, r, radius: int, blur: int = 18, alpha: int = 28) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    x0, y0, x1, y1 = rect(r)
    ImageDraw.Draw(layer).rounded_rectangle((x0, y0 + s(4), x1, y1 + s(4)), s(radius), fill=(15, 42, 54, alpha))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(s(blur))))


def header_gradient(img: Image.Image) -> None:
    """Cabeçalho escuro com um brilho diagonal em teal: o impacto visual da página."""
    x0, y0, x1, y1 = rect(L.HEADER_RECT)
    w, h = x1 - x0, y1 - y0
    grad = Image.new("RGBA", (w, h))
    c1, c2 = hex_rgb(L.HEADER), hex_rgb(L.HEADER_2)
    px = grad.load()
    for x in range(w):
        t = x / max(w - 1, 1)
        col = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
        for y in range(h):
            px[x, y] = (*col, 255)
    # brilho desenhado numa tela maior e depois recortado: o desfoque não deixa borda dura
    pad = s(200)
    glow = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    acc = hex_rgb(L.ACCENT)
    gd.ellipse((pad + int(w * 0.62), pad - int(h * 0.9), pad + int(w * 1.25), pad + int(h * 1.1)), fill=(*acc, 70))
    gd.ellipse((pad + int(w * 0.80), pad + int(h * 0.35), pad + int(w * 1.10), pad + int(h * 1.6)), fill=(*acc, 45))
    glow = glow.filter(ImageFilter.GaussianBlur(s(80))).crop((pad, pad, pad + w, pad + h))
    grad.alpha_composite(glow)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w, h), s(24), fill=255)
    img.paste(grad, (x0, y0), mask)


def rich_line(draw: ImageDraw.ImageDraw, x: float, y: float, runs, size: float, color: str) -> None:
    cx = s(x)
    for text, bold in runs:
        f = font("bold" if bold else "regular", size)
        draw.text((cx, s(y)), text, font=f, fill=color)
        cx += int(draw.textlength(text, font=f))


def draw_page(key: str) -> Image.Image:
    spec = L.PAGES[key]
    img = Image.new("RGBA", (s(L.WIDTH), s(L.PAGE_HEIGHT)), hex_rgb(L.BG) + (255,))
    shadow(img, L.HEADER_RECT, 24, blur=24, alpha=40)
    header_gradient(img)
    d = ImageDraw.Draw(img)

    # abas de navegação
    for page_key, label, x, w in L.NAV_TABS:
        f = font("semibold" if page_key == key else "regular", L.FS_NAV)
        tw = d.textlength(label, font=f)
        tx = s(x) + (s(w) - tw) / 2
        d.text((tx, s(L.NAV_Y + 10)), label, font=f, fill=L.ON_DARK if page_key == key else L.ON_DARK_SOFT)
        if page_key == key:
            d.rounded_rectangle((s(x + 16), s(L.NAV_Y + L.NAV_H - 6), s(x + w - 16), s(L.NAV_Y + L.NAV_H - 2)), s(2), fill=L.ACCENT)
    brand = font("semibold", 20)
    label = "Escola Horizonte"
    d.text((s(1880) - d.textlength(label, font=brand), s(L.NAV_Y + 9)), label, font=brand, fill=L.ON_DARK)

    # introdução
    for i, runs in enumerate(spec["intro"]):
        rich_line(d, 48, L.INTRO_Y + i * 34, runs, L.FS_INTRO, L.ON_DARK)

    # painel de KPIs (o cardVisual fica transparente por cima)
    d.rounded_rectangle(rect(L.KPI_PANEL_RECT), s(18), fill=L.KPI_PANEL)

    # caixas dos segmentadores
    for r in L.FILTER_RECTS:
        shadow(img, r, 14, blur=10, alpha=22)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle(rect(r), s(14), fill=L.CARD)

    # resumo do período (tom claro + barra de destaque) e ações sugeridas
    (rr, rtitle), (ar, atitle) = L.RESUMO_RECT, L.ACOES_RECT
    for r, fill in ((rr, L.RESUMO_TINT), (ar, L.CARD)):
        shadow(img, r, 20)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle(rect(r), s(20), fill=fill)
    x, y, w, h = rr
    d.rounded_rectangle((s(x), s(y + 24), s(x + 6), s(y + h - 24)), s(3), fill=L.ACCENT)
    d.text((s(x + 24), s(y + 20)), rtitle, font=font("semibold", L.FS_CARD), fill=L.INK)
    x, y, w, h = ar
    d.ellipse((s(x + 22), s(y + 25), s(x + 42), s(y + 45)), fill=L.ACCENT)
    d.text((s(x + 27), s(y + 20)), "!", font=font("bold", 17), fill=L.ON_DARK)
    d.text((s(x + 54), s(y + 20)), atitle, font=font("semibold", L.FS_CARD), fill=L.INK)

    # perguntas de seção
    for text, y in spec["sections"]:
        d.text((s(18), s(y)), text, font=font("bold", L.FS_SECTION), fill=L.INK)
        d.rounded_rectangle((s(18), s(y + 56), s(18 + 72), s(y + 60)), s(2), fill=L.ACCENT)

    # cartões com a pergunta de cada visual
    for card_rect, question in spec["cards"].values():
        shadow(img, card_rect, 20)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle(rect(card_rect), s(20), fill=L.CARD)
        x, y, _, _ = card_rect
        d.text((s(x + 22), s(y + 18)), question, font=font("semibold", L.FS_CARD), fill=L.INK)

    # rodapé com navegação
    d.rounded_rectangle(rect(L.FOOTER_RECT), s(20), fill=L.HEADER)
    prev_key, next_key = spec["footer"]
    for r, target, arrow_left in ((L.FOOTER_PREV_RECT, prev_key, True), (L.FOOTER_NEXT_RECT, next_key, False)):
        if not target:
            continue
        d.rounded_rectangle(rect(r), s(10), fill=L.ACCENT)
        txt = f"←  Voltar para {L.label_of(target).lower()}" if arrow_left else f"Próxima: {L.label_of(target).lower()}  →"
        f = font("semibold", 17)
        x0, y0, x1, y1 = rect(r)
        d.text((x0 + (x1 - x0 - d.textlength(txt, font=f)) / 2, y0 + s(11)), txt, font=f, fill=L.ON_DARK)
    f = font("semibold", 19)
    txt = "Escola Horizonte · dados fictícios"
    d.text(((s(L.WIDTH) - d.textlength(txt, font=f)) / 2, s(L.FOOTER_RECT[1] + 28)), txt, font=f, fill=L.ON_DARK_SOFT)
    return img


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for key in L.PAGE_ORDER:
        path = OUT / f"{key}.png"
        draw_page(key).convert("RGB").save(path, optimize=True)
        print(f"  {path.relative_to(ROOT)}: {path.stat().st_size / 1024:,.0f} KB")


if __name__ == "__main__":
    main()
