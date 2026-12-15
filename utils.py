"""Hamma joyda ishlatiladigan yordamchi funksiyalar."""
from errlog import swallow
import asyncio
import html
import logging
import re

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import CommandObject

import config
from database import db, donated, escrow_refund
from extras import premium_badge


def fmt(n):
    return f"{n:,}".replace(",", " ")


def vip(chat_id, uid):
    r = db("SELECT title FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone()
    title = r["title"] if r and r["title"] else ""
    star = "⭐ " if donated(chat_id, uid) >= config.VIP_AMOUNT else ""
    gem, custom = premium_badge(uid)  # 💎 premium belgisi va shaxsiy unvon
    try:
        from v3 import badges  # 🏰 Hafta uyi, 🥇 mavsum chempioni

        extra = badges(chat_id, uid)
    except Exception:
        extra = ""
    return star + gem + extra + (title + " " if title else "") + custom


def display(chat_id, user):
    return f"{vip(chat_id, user.id)}{html.escape(user.full_name)}"


def mention(uid, name):
    return f'<a href="tg://user?id={uid}">{html.escape(name)}</a>'


def parse_bet(command: CommandObject):
    try:
        return max(int(command.args.split()[0]), 0)
    except Exception:
        return 0


# ----------------------------------------------------------- fon vazifalari
bg_tasks = set()


def spawn(coro):
    """Fon vazifasini ishga tushiradi va xatosini logga yozadi (jimgina yo'qolmasin)."""
    t = asyncio.create_task(coro)
    bg_tasks.add(t)

    def _done(task):
        bg_tasks.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logging.error("Fon vazifasi xatosi", exc_info=exc)

    t.add_done_callback(_done)


async def safe_edit(bot: Bot, g, text, kb=None):
    for attempt in (1, 2):
        try:
            await bot.edit_message_text(text, chat_id=g["chat"], message_id=g["msg"], reply_markup=kb)
            return
        except TelegramRetryAfter as e:  # Telegram tezlik chegarasi: biroz kutib, bir marta qayta urinamiz
            if attempt == 2:
                return
            await asyncio.sleep(min(e.retry_after, 5))
        except (TelegramBadRequest, TelegramForbiddenError):
            return


def refund_game(g):
    """O'yin bekor bo'lsa, ushlab turilgan stavkalarni hamma o'yinchiga qaytaradi."""
    if g.get("gid"):
        escrow_refund(g["gid"])
    paid = g.get("paid")
    if paid is not None:
        paid.clear()


async def delete_later(msg, sec):
    await asyncio.sleep(sec)
    try:
        await msg.delete()
    except Exception:
        swallow()


# --------------------------------------------------------- admin huquqlari
async def is_admin(bot: Bot, chat_id, uid):
    if uid == config.ADMIN_ID:
        return True
    try:
        cm = await bot.get_chat_member(chat_id, uid)
    except Exception:
        return False
    return cm.status in ("creator", "administrator")


async def has_right(bot: Bot, chat_id, uid, need):
    if uid == config.ADMIN_ID:
        return True
    try:
        cm = await bot.get_chat_member(chat_id, uid)
    except Exception:
        return False
    if cm.status == "creator":
        return True
    if cm.status == "administrator":
        return bool(cm.can_promote_members) if need == "promote" else bool(cm.can_restrict_members)
    return False


# ------------------------------------------------------------ vaqt (.mute)
UNITS = {
    "s": 1, "sek": 1, "m": 60, "min": 60, "daq": 60,
    "h": 3600, "soat": 3600, "d": 86400, "kun": 86400, "w": 604800, "hafta": 604800,
}


def parse_duration(arg):
    if not arg:
        return 3600
    mt = re.fullmatch(r"(\d+)\s*([a-zA-Z']*)", arg.strip())
    if not mt:
        return None
    unit = (mt.group(2) or "m").lower()
    if unit not in UNITS:
        return None
    return int(mt.group(1)) * UNITS[unit]


def fmt_dur(sec):
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    mi, s = divmod(r, 60)
    parts = []
    for val, label in ((d, "kun"), (h, "soat"), (mi, "daqiqa"), (s, "soniya")):
        if val:
            parts.append(f"{val} {label}")
    return " ".join(parts) or "0 soniya"
