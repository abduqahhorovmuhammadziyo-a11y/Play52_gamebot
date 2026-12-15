# -*- coding: utf-8 -*-
"""subscription.py — Majburiy obuna (faqat lichkada).

Admin panelda 0..10 ta kanal qo'shiladi. Kanal @username yoki forward orqali
qo'shiladi; bot kanalda admin bo'lishi shart. Foydalanuvchi lichkada yozganda
(masalan /start) obuna tekshiriladi. Nechta kishi obuna bo'lgani sanaladi.
"""
import html
import logging
import time

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
from database import DB, db

# ------------------------------------------------------------------ baza
DB.executescript("""
CREATE TABLE IF NOT EXISTS mandatory_channels(
    chat_id INTEGER PRIMARY KEY,
    title TEXT DEFAULT '',
    username TEXT DEFAULT '',
    invite_link TEXT DEFAULT '',
    added_ts INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sub_users(
    user_id INTEGER,
    chat_id INTEGER,
    status TEXT DEFAULT '',
    checked_ts INTEGER DEFAULT 0,
    PRIMARY KEY(user_id, chat_id)
);
""")
DB.commit()

MAX_CHANNELS = 10
CACHE_TTL = 600  # obuna bo'lgani 10 daqiqa eslab qolinadi (API chaqiruvlarini kamaytiradi)
NEGATIVE_TTL = 30  # obuna bo'lmaganiga 30 soniya (tez qayta tekshirish uchun)
_cache = {}  # user_id -> (expires_ts, ok: bool)


# ------------------------------------------------------------------ kanal CRUD
def get_channels():
    return db("SELECT * FROM mandatory_channels ORDER BY added_ts, chat_id").fetchall()


def add_channel(chat_id, title, username, invite_link):
    db(
        "INSERT OR REPLACE INTO mandatory_channels(chat_id,title,username,invite_link,added_ts) "
        "VALUES(?,?,?,?,?)",
        (chat_id, title or "", username or "", invite_link or "", int(time.time())),
    )


def remove_channel(chat_id):
    db("DELETE FROM mandatory_channels WHERE chat_id=?", (chat_id,))
    db("DELETE FROM sub_users WHERE chat_id=?", (chat_id,))


def channel_link(row):
    if row["invite_link"]:
        return row["invite_link"]
    if row["username"]:
        return f"https://t.me/{row['username']}"
    return ""


def count_subs(chat_id):
    r = db("SELECT COUNT(*) c FROM sub_users WHERE chat_id=? AND status='member'", (chat_id,)).fetchone()
    return r["c"] if r else 0


async def channel_invite(bot: Bot, chat):
    """Kanalga kirish havolasi: ommaviy bo'lsa @username, aks holda invite link."""
    username = getattr(chat, "username", None)
    if username:
        return f"https://t.me/{username}"
    try:
        link = await bot.create_chat_invite_link(chat.id)
        return link.invite_link
    except Exception:
        logging.warning("Kanal uchun invite link yaratilmadi: %s", getattr(chat, "id", "?"))
        return ""


async def resolve_channel(bot: Bot, m: Message):
    """Forward yoki @username dan kanalni aniqlaydi. (chat, xato_matni) qaytaradi."""
    chat = None
    origin = getattr(m, "forward_origin", None)  # Bot API 7.0+
    if origin is not None:
        chat = getattr(origin, "chat", None)
    if chat is None:  # eski aiogram/Bot API uchun
        chat = getattr(m, "forward_from_chat", None)

    if chat is None and m.text:
        text = m.text.strip()
        uname = None
        if text.startswith("@"):
            uname = text[1:]
        elif "t.me/" in text:
            tail = text.split("t.me/")[-1]
            uname = tail.split("/")[0].split("?")[0].lstrip("@")
        elif text.isalnum():
            uname = text
        if uname:
            try:
                chat = await bot.get_chat("@" + uname)
            except Exception:
                return None, "Kanal topilmadi. @username ni to'g'ri yozing yoki kanaldan xabar forward qiling."
    return chat, None


# ------------------------------------------------------------------ tekshirish
async def _is_member(bot: Bot, chat_id, user_id):
    """True — a'zo; False — a'zo emas; None — aniqlab bo'lmadi (kanal o'chgan, bot admin emas)."""
    try:
        member = await bot.get_chat_member(chat_id, user_id)
    except TelegramBadRequest as e:
        low = str(e).lower()
        if "user not found" in low or "participant" in low:
            return False
        logging.warning("Obuna tekshiruvi (chat %s): %s", chat_id, e)
        return None
    except Exception as e:
        logging.warning("Obuna tekshiruvi xatosi (chat %s): %s", chat_id, e)
        return None
    return getattr(member, "status", "left") not in ("left", "kicked")


async def missing_channels(bot: Bot, user_id):
    """Foydalanuvchi obuna bo'lmagan kanallar ro'yxati. Natijani bazaga yozadi."""
    rows = get_channels()
    if not rows:
        return []
    missing = []
    now = int(time.time())
    for row in rows:
        ok = await _is_member(bot, row["chat_id"], user_id)
        if ok is None:  # aniqlab bo'lmadi — aybdor foydalanuvchi emas, bloklamaymiz
            continue
        db(
            "INSERT INTO sub_users(user_id, chat_id, status, checked_ts) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id, chat_id) DO UPDATE SET status=excluded.status, checked_ts=excluded.checked_ts",
            (user_id, row["chat_id"], "member" if ok else "left", now),
        )
        if not ok:
            missing.append(row)
    return missing


# ------------------------------------------------------------------ xabar
def _prompt_text_and_kb(rows):
    lines = []
    kb = []
    for i, row in enumerate(rows, 1):
        title = html.escape(row["title"] or "Kanal")
        link = channel_link(row)
        if link:
            lines.append(f'{i}. <a href="{link}">{title}</a>')
            kb.append([InlineKeyboardButton(text=f"📢 {title[:28]}", url=link)])
        else:
            lines.append(f"{i}. {title}")
    kb.append([InlineKeyboardButton(text="✅ Tekshirish", callback_data="sub:check")])
    text = (
        "🔒 <b>Botdan foydalanish uchun obuna bo'ling</b>\n\n"
        "Quyidagi kanallarga obuna bo'ling:\n\n"
        + "\n".join(lines)
        + "\n\nObuna bo'lgach «✅ Tekshirish» tugmasini bosing."
    )
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


async def send_prompt(bot: Bot, chat_id, user_id):
    rows = get_channels()
    if not rows:
        return
    text, kb = _prompt_text_and_kb(rows)
    try:
        await bot.send_message(chat_id, text, reply_markup=kb)
    except Exception:
        logging.exception("Obuna xabari yuborilmadi (%s)", user_id)


# ------------------------------------------------------------------ middleware
_pending_start = {}  # user_id -> (payload, ts): obuna tugagach /start oqimini davom ettirish
PENDING_TTL = 2 * 60 * 60  # 2 soat


def _pending_put(user_id, payload):
    now = time.time()
    if len(_pending_start) > 5000:  # eskirganlarini tozalash
        for uid, (_p, ts) in list(_pending_start.items()):
            if now - ts > PENDING_TTL:
                _pending_start.pop(uid, None)
    _pending_start[user_id] = (payload, now)


def _pending_pop(user_id):
    item = _pending_start.pop(user_id, None)
    if not item:
        return ""
    payload, ts = item
    return payload if time.time() - ts <= PENDING_TTL else ""


async def _capture_start(event, bot):
    """Obuna tufayli /start bloklansa ham havola (referal) va oqim saqlanadi (yo'qolmasin)."""
    text = (event.text or "").strip()
    if not text.startswith("/start"):
        return
    parts = text.split(maxsplit=1)
    if len(parts) < 2:
        return
    payload = parts[1]
    _pending_put(event.from_user.id, payload)
    if not payload.startswith("ref_"):
        return
    try:
        from v5 import _register_ref

        await _register_ref(event, bot)
    except Exception:
        logging.exception("Referalni saqlash xatosi")


class CheckSubscription(BaseMiddleware):
    """Lichkadagi xabarlarni obuna bo'lmaguncha to'xtatib turadi. Guruhga tegmaydi."""

    async def __call__(self, handler, event, data):
        if not isinstance(event, Message):
            return await handler(event, data)
        chat = getattr(event, "chat", None)
        if not chat or chat.type != "private":
            return await handler(event, data)
        if not get_channels():
            return await handler(event, data)

        user = getattr(event, "from_user", None)
        if not user or user.is_bot:
            return await handler(event, data)
        if config.ADMIN_ID and user.id == config.ADMIN_ID:  # egasi hech qachon bloklanmaydi
            return await handler(event, data)

        now = time.time()
        cached = _cache.get(user.id)
        if cached and cached[0] > now:
            if cached[1]:
                return await handler(event, data)
            await _capture_start(event, data["bot"])
            await send_prompt(data["bot"], chat.id, user.id)
            return

        missing = await missing_channels(data["bot"], user.id)
        if not missing:
            _cache[user.id] = (now + CACHE_TTL, True)
            return await handler(event, data)

        _cache[user.id] = (now + NEGATIVE_TTL, False)
        await _capture_start(event, data["bot"])
        await send_prompt(data["bot"], chat.id, user.id)


# ------------------------------------------------------------------ "Tekshirish"
router = Router()


@router.callback_query(F.data == "sub:check")
async def cb_sub_check(cb: CallbackQuery, bot: Bot):
    missing = await missing_channels(bot, cb.from_user.id)
    if missing:
        await cb.answer("❌ Hali barcha kanallarga obuna bo'lmagansiz.", show_alert=True)
        return
    _cache[cb.from_user.id] = (time.time() + CACHE_TTL, True)
    await cb.answer("✅ Obuna tasdiqlandi!")
    chat_id = cb.message.chat.id
    try:
        await cb.message.edit_text("✅ <b>Obuna tasdiqlandi!</b>")
    except Exception:
        pass

    # Bloklangan /start oqimini to'liq davom ettiramiz: referal xabari + menyu
    payload = _pending_pop(cb.from_user.id)
    if payload.startswith("ref_"):
        try:
            from handlers.menu import ref_arrival

            text, kb = await ref_arrival(bot, payload)
            await bot.send_message(chat_id, text, reply_markup=kb)
        except Exception:
            logging.exception("Referal qabul xabari yuborilmadi")
    elif payload.startswith("chek"):
        try:
            from state import pending as pending_receipts

            pending_receipts[cb.from_user.id] = int(payload[4:])
            await bot.send_message(
                chat_id,
                "📸 Endi to'lov chekining rasmini yuboring.\n"
                "<b>Rasm izohiga</b> to'lagan summangizni yozing, masalan: <code>20000</code>",
            )
        except ValueError:
            pass
        except Exception:
            logging.exception("Chek oqimi davom etmadi")
    elif payload.startswith("mafia"):
        try:
            await bot.send_message(
                chat_id,
                "✅ Tayyor! Endi guruhga qaytib, mafia o'yinidagi «Qo'shilish» tugmasini bosing. 🎭",
            )
        except Exception:
            logging.exception("Mafia oqimi davom etmadi")

    try:
        from handlers.personal_menu import send_start_menu

        await send_start_menu(bot, chat_id)
    except Exception:
        logging.exception("Start menyusi yuborilmadi")
