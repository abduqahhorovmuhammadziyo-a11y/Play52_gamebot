"""🖼 Rasmli «Xush kelibsiz» kartochkasi (Pillow) va uni yuborish. Pillow yo'q bo'lsa oddiy matn yuboriladi."""
import asyncio
import io
import logging

from aiogram import Bot
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup

import v3
from utils import delete_later, spawn

W, H = 900, 440


def _clean(s):
    """Emoji va g'alati belgilar rasmda kvadrat bo'lib chiqadi — olib tashlaymiz."""
    return ("".join(ch for ch in (s or "") if ord(ch) < 0x2070).strip()) or "Do'st"


def _font(size, bold=False):
    from PIL import ImageFont

    try:
        import report

        names = (report.BOLD_FILES if bold else report.FONT_FILES)
    except Exception:
        names = ()
    for p in tuple(names) + ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def render_card(name, group):
    """PNG bayt qaytaradi."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):  # gradient
        for x in range(0, W):
            t = (x / W + y / H) / 2
            px[x, y] = (int(20 + 60 * t), int(28 + 20 * t), int(70 + 60 * t))
    dr = ImageDraw.Draw(img)
    for cx, cy, r, a in ((120, 90, 60, 40), (790, 360, 90, 35), (700, 70, 30, 50), (60, 380, 40, 45)):
        dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255), width=2)
    nm, gr = _clean(name), _clean(group)
    # doira ichida bosh harf
    dr.ellipse([60, 130, 260, 330], fill=(255, 205, 90))
    f_big = _font(110, True)
    ch = nm[0].upper()
    bb = dr.textbbox((0, 0), ch, font=f_big)
    dr.text((160 - (bb[2] - bb[0]) / 2 - bb[0], 230 - (bb[3] - bb[1]) / 2 - bb[1]), ch, font=f_big, fill=(40, 30, 70))
    dr.text((300, 120), "XUSH KELIBSIZ!", font=_font(54, True), fill=(255, 255, 255))
    f_name = _font(44, True)
    while dr.textlength(nm, font=f_name) > W - 340 and len(nm) > 3:
        nm = nm[:-2]
    dr.text((300, 200), nm, font=f_name, fill=(255, 205, 90))
    dr.text((300, 275), "guruhimizga qo'shildi", font=_font(28), fill=(220, 225, 245))
    dr.text((300, 325), gr[:34], font=_font(32, True), fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def card_kb(chat_id, row):
    rows = []
    if (row["rules_text"] or "").strip():
        rows.append(InlineKeyboardButton(text="📜 Qoidalar", callback_data=f"bw:{chat_id}"))
    url = (row["channel_url"] or "").strip()
    if url:
        rows.append(InlineKeyboardButton(text="📢 Kanal", url=url))
    return InlineKeyboardMarkup(inline_keyboard=[rows]) if rows else None


async def send_card_welcome(bot: Bot, chat_id, user, chat_title, text):
    """Premium guruhda kartochka yoqilgan bo'lsa, rasm yuboradi va True qaytaradi."""
    if not v3.card_on(chat_id):
        return False
    row = v3.group_row(chat_id)
    try:
        png = await asyncio.to_thread(render_card, user.full_name, chat_title or "")
        sent = await bot.send_photo(
            chat_id, BufferedInputFile(png, filename="welcome.png"), caption=text, reply_markup=card_kb(chat_id, row)
        )
    except Exception:
        logging.exception("Salomlashuv kartochkasi yuborilmadi, oddiy matn yuboriladi")
        return False
    spawn(delete_later(sent, 600))
    return True
