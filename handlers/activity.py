"""Faollikni hisoblash, havola filtri va "son topish" javoblari. ENG OXIRGI handler!"""
import re
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message

import config
from database import add_coins, ensure_user, get_setting, record_message
from state import guess, last_msg, last_text
from utils import delete_later, display, is_admin, spawn
from guardplus import enforce_filters
from v3 import on_point
from game_addons import track_reply, with_game_ad

router = Router()

GROUPS = {"group", "supergroup"}
URL_RE = re.compile(r"(https?://|t\.me/|telegram\.me/|www\.)", re.I)


def has_link(m: Message):
    ents = (m.entities or []) + (m.caption_entities or [])
    if any(e.type in ("url", "text_link") for e in ents):
        return True
    return bool(URL_RE.search(m.text or m.caption or ""))


def is_real_user(m: Message):
    """Oddiy foydalanuvchi xabarimi? Bot, anonim admin, kanal posti va kanaldan avto-forward emas."""
    u = m.from_user
    if not u or u.is_bot or u.id == 777000:
        return False
    return not m.sender_chat and not m.is_automatic_forward


async def enforce_links(m: Message, bot: Bot) -> bool:
    """Havola taqiqlangan bo'lsa va yozgan oddiy a'zo bo'lsa, xabarni o'chiradi. Ushlansa True."""
    cid = m.chat.id
    if not (get_setting(cid, "links_off") and has_link(m)):
        return False
    if await is_admin(bot, cid, m.from_user.id):
        return False
    try:
        await m.delete()
        note = await bot.send_message(
            cid, f"🔗 {display(cid, m.from_user)}, bu guruhda havola yuborish taqiqlangan."
        )
        spawn(delete_later(note, 10))
    except TelegramBadRequest:
        pass
    return True


def give_point(cid, uid, text=None):
    """Faollik ballini hisoblaydi (spamdan himoya: cooldown, qisqa va takroriy matn hisoblanmaydi)."""
    now = time.time()
    key = (cid, uid)
    counted = now - last_msg.get(key, 0) >= config.POINT_COOLDOWN
    if text is not None:
        norm = text.lower()
        counted = counted and len(text) >= config.MIN_TEXT_LEN and norm != last_text.get(key)
        last_text[key] = norm
    if counted:
        last_msg[key] = now
    record_message(cid, uid, counted)
    if counted:
        on_point(cid, uid)  # 🏰 uylar jangi


@router.message(F.text, F.chat.type.in_(GROUPS))
async def on_text(m: Message, bot: Bot):
    if not is_real_user(m):
        return
    cid, uid = m.chat.id, m.from_user.id
    ensure_user(cid, m.from_user)
    if m.reply_to_message and m.reply_to_message.from_user and not m.reply_to_message.from_user.is_bot:
        track_reply(cid, uid, m.reply_to_message.from_user.id)

    if await enforce_links(m, bot):
        return
    if await enforce_filters(m, bot):  # so'z filtri va anti-flood
        return

    text = m.text.strip()
    g = guess.get(cid)
    if g and text.isascii() and text.isdigit() and len(text) <= 3 and 1 <= int(text) <= 100:
        n = int(text)
        used = g["tries"].get(uid, 0)
        if used < config.SON_TRIES:
            g["tries"][uid] = used + 1
            if n == g["n"]:
                guess.pop(cid, None)
                add_coins(cid, uid, 30)
                await m.reply(with_game_ad(f"🎉 To'g'ri! Son {n} edi. +30 🪙"))
            else:
                left = config.SON_TRIES - used - 1
                hint = "⬆️ Kattaroq" if n < g["n"] else "⬇️ Kichikroq"
                await m.reply(hint + (f" (qolgan urinish: {left})" if left else " — urinishlaringiz tugadi"))

    give_point(cid, uid, text)


@router.message(
    F.chat.type.in_(GROUPS),
    F.photo | F.video | F.voice | F.video_note | F.sticker | F.animation | F.document | F.audio,
)
async def on_media(m: Message, bot: Bot):
    """Rasm, stiker, ovozli xabar va h.k. ham faollik hisoblanadi (cooldown bilan)."""
    if not is_real_user(m):
        return
    ensure_user(m.chat.id, m.from_user)
    if await enforce_links(m, bot):  # izohdagi havolalar ham tekshiriladi
        return
    if await enforce_filters(m, bot):
        return
    give_point(m.chat.id, m.from_user.id)


@router.edited_message(F.text | F.caption, F.chat.type.in_(GROUPS))
async def on_edit(m: Message, bot: Bot):
    """Xabarni tahrirlab havola qo'shib qo'yishni ham ushlaymiz."""
    if is_real_user(m):
        await enforce_links(m, bot)
