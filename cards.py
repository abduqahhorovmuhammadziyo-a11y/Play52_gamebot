"""Pillow kartochkalari. Gerblar o'zimiz chizgan oddiy shakllar."""
import html, io, math, textwrap, unicodedata
from PIL import Image, ImageDraw, ImageFont
from aiogram.types import BufferedInputFile

THEMES = {None: ((28, 28, 36), (190, 190, 200)), "ice": ((14, 40, 66), (150, 220, 255)),
          "fire": ((60, 16, 10), (255, 140, 60)), "gold": ((48, 38, 8), (255, 208, 80))}
SIDES = {"stark": 6, "lannister": 8, "targaryen": 3, "baratheon": 5, "tyrell": 12,
         "martell": 16, "greyjoy": 7, "arryn": 4, "tully": 9, "mormont": 10}


def clean(s):
    s = html.unescape(str(s))
    return "".join(c for c in s if ord(c) < 0x2500 and unicodedata.category(c)[0] != "S" or c == "'").strip()


def font(size):
    for f in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def card(title, lines=(), theme=None, house=None, height=500):
    bg, fg = THEMES.get(theme, THEMES[None])
    im = Image.new("RGB", (800, height), bg)
    d = ImageDraw.Draw(im)
    d.rectangle((14, 14, 786, height - 14), outline=fg, width=5)
    y = 40
    if house in SIDES:
        n = SIDES[house]
        pts = [(400 + 60 * math.cos(2 * math.pi * i / n - 1.57), 100 + 60 * math.sin(2 * math.pi * i / n - 1.57)) for i in range(n)]
        d.polygon(pts, outline=fg, width=6)
        d.text((400, 100), house[0].upper(), font=font(48), fill=fg, anchor="mm")
        y = 180
    for text, size in [(title, 46)] + [(x, 28) for x in lines]:
        for row in textwrap.wrap(clean(text), 1300 // size):
            d.text((400, y), row, font=font(size), fill=fg, anchor="ma")
            y += size + 14
        y += 8
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return BufferedInputFile(buf.getvalue(), "card.png")
