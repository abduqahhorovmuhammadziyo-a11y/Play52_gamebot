"""💎 Guruh premiumi: haftalik/oylik hisobot rasmi (Pillow kerak: pip install Pillow)."""
import io
import os
import re

from PIL import Image, ImageDraw, ImageFont

W, H = 1000, 720
BG, CARD, TXT, SUB = (18, 24, 38), (30, 40, 62), (236, 240, 250), (150, 162, 190)
ACC, ACC2, GOLD = (84, 160, 255), (255, 170, 60), (255, 205, 90)

FONT_FILES = (
    "DejaVuSans.ttf",
    "arial.ttf",
    "Arial.ttf",
    "segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
)
BOLD_FILES = (
    "DejaVuSans-Bold.ttf",
    "arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
)


def _font(size, bold=False):
    for name in BOLD_FILES if bold else FONT_FILES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)  # Pillow 10.1+: o'lchamli ichki shrift
    except TypeError:
        return ImageFont.load_default()


def _clean(text, limit):
    """Rasmda emoji va g'alati belgilar quti bo'lib chiqmasligi uchun faqat harf/raqam/tinish belgilari qoladi."""
    t = re.sub(r"[^\w\s'.\-’ʻʼ]", "", str(text)).strip() or "—"
    return t if len(t) <= limit else t[: limit - 1] + "…"


def _fit(draw, text, font, max_w):
    if draw.textlength(text, font=font) <= max_w:
        return text
    while len(text) > 1 and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text + "…"


def render_report(title, data):
    """data — extras.report_data(...) natijasi. PNG baytlarini qaytaradi."""
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    f_title, f_big, f_mid, f_small = _font(34, True), _font(40, True), _font(22), _font(17)

    d.text((40, 28), _fit(d, _clean(title, 60), f_title, W - 80), font=f_title, fill=TXT)
    d.text((40, 76), f"{data['start']}  —  {data['end']}", font=f_small, fill=SUB)

    # ---- ikkita katta raqam
    for i, (label, value) in enumerate((("Xabarlar", data["total"]), ("Faol odamlar", data["active"]))):
        x = 40 + i * 300
        d.rounded_rectangle((x, 110, x + 270, 210), radius=16, fill=CARD)
        d.text((x + 20, 120), f"{value:,}".replace(",", " "), font=f_big, fill=GOLD)
        d.text((x + 20, 172), label, font=f_small, fill=SUB)

    # ---- kunlik xabarlar (ustunlar)
    series = data["series"]
    d.rounded_rectangle((40, 230, 640, 450), radius=16, fill=CARD)
    d.text((60, 242), "Kunlar bo'yicha xabarlar", font=f_mid, fill=TXT)
    _bars(d, series and [v for _, v in series], (60, 280, 620, 430), ACC, f_small,
          labels=[s[0][8:] for s in series] if len(series) <= 10 else None)

    # ---- soatlar bo'yicha (24 ustun)
    d.rounded_rectangle((40, 470, 960, 690), radius=16, fill=CARD)
    d.text((60, 482), "Eng faol soatlar", font=f_mid, fill=TXT)
    hours = data["hours"]
    _bars(d, hours, (60, 520, 940, 660), ACC2, f_small, labels=[f"{h:02d}" if h % 3 == 0 else "" for h in range(24)],
          highlight_max=True)

    # ---- top 5
    d.rounded_rectangle((660, 230, 960, 450), radius=16, fill=CARD)
    d.text((680, 242), "Top 5", font=f_mid, fill=TXT)
    y = 284
    for i, (name, pts) in enumerate(data["top"][:5], 1):
        d.text((680, y), f"{i}.", font=f_small, fill=GOLD if i == 1 else SUB)
        d.text((708, y), _fit(d, _clean(name, 18), f_small, 170), font=f_small, fill=TXT)
        pt = str(pts)
        d.text((940 - d.textlength(pt, font=f_small), y), pt, font=f_small, fill=ACC)
        y += 32
    if not data["top"]:
        d.text((680, y), "Hali faollik yo'q", font=f_small, fill=SUB)

    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _bars(d, values, box, color, font, labels=None, highlight_max=False):
    x0, y0, x1, y1 = box
    if not values:
        return
    top = max(values) or 1
    n = len(values)
    gap = 6 if n <= 31 else 2
    bw = max(2, (x1 - x0 - gap * (n - 1)) // n)
    label_h = 22 if labels else 0
    chart_h = (y1 - y0) - label_h
    best = values.index(max(values)) if highlight_max and max(values) > 0 else -1
    for i, v in enumerate(values):
        h = int(chart_h * v / top)
        x = x0 + i * (bw + gap)
        c = GOLD if i == best else color
        if h > 0:
            d.rounded_rectangle((x, y0 + chart_h - h, x + bw, y0 + chart_h), radius=min(4, bw // 2), fill=c)
        else:
            d.rectangle((x, y0 + chart_h - 2, x + bw, y0 + chart_h), fill=SUB)
        if labels and labels[i]:
            d.text((x, y0 + chart_h + 3), labels[i], font=font, fill=SUB)
