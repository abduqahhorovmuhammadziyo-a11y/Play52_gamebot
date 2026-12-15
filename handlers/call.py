"""Chaqirish: /hamma (hammani) va /adminlar (adminlarni) «atmetka» qiladi.

Chaqirmoqchi bo'lgan odam buyruqdan keyin xabarini yozadi:   /hamma Soat 8 da yig'ilamiz
(yoki biror xabarga reply qilib yozadi). Bot bitta qisqa xabar yuboradi, hamma odam esa
ko'rinmas «mention» bilan belgilanadi: guruhda uzun ismlar ro'yxati chiqmaydi, lekin
har kimga bildirishnoma boradi. /chaqirma — o'zingizni chaqiriqlardan chiqarish/qaytarish.

Eslatma: Telegram botlarga guruhning BARCHA a'zolari ro'yxatini bermaydi. Shuning uchun /hamma
adminlarni va bot guruhda ko'rgan (yozgan yoki o'ynagan) odamlarni chaqiradi.
"""
from errlog import swallow
import asyncio
import html
import re
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import Message

import config
from database import db, toggle_nocall
from extras import is_premium
from utils import delete_later, is_admin, mention, spawn

router = Router()

CMD_RE = re.compile(r"(?i)^[/.!](hamma|all|adminlar|admins|chaqirma)(?:@(\w+))?(?:\s+(.*))?$", re.S)
call_last = {}  # (chat_id, kind) -> oxirgi chaqiriq vaqti


def hidden(uid):
    """Ko'rinmas mention: matn yo'q, lekin odamga bildirishnoma boradi."""
    return f'<a href="tg://user?id={uid}">{config.CALL_MARK}</a>'


async def collect(bot: Bot, chat_id, kind, caller_id):
    """Chaqiriladigan odamlar id ro'yxati (bot, chaqiruvchi va /chaqirma qilganlarsiz)."""
    ids = []
    try:
        for a in await bot.get_chat_administrators(chat_id):
            if not a.user.is_bot:
                ids.append(a.user.id)
    except Exception:
        swallow()
    if kind == "all":
        rows = db("SELECT user_id FROM users WHERE chat_id=?", (chat_id,)).fetchall()
        ids += [r["user_id"] for r in rows]
    skip = {r["user_id"] for r in db("SELECT user_id FROM nocall WHERE chat_id=?", (chat_id,)).fetchall()}
    seen, out = set(), []
    for i in ids:
        if i not in seen and i != caller_id and i not in skip:
            seen.add(i)
            out.append(i)
    return out[: config.CALL_MAX]


async def send_safe(bot: Bot, chat_id, text, reply_to=None):
    for attempt in (1, 2):
        try:
            return await bot.send_message(
                chat_id, text, reply_to_message_id=reply_to, allow_sending_without_reply=True
            )
        except TelegramRetryAfter as e:
            if attempt == 2:
                return None
            await asyncio.sleep(min(e.retry_after, 10))
        except (TelegramBadRequest, TelegramForbiddenError):
            return None


@router.message(F.text.regexp(CMD_RE), F.chat.type.in_({"group", "supergroup"}))
async def on_call(m: Message, bot: Bot):
    mt = CMD_RE.match(m.text.strip())
    cmd, suffix, rest = mt.group(1).lower(), mt.group(2), (mt.group(3) or "").strip()
    if suffix and suffix.lower() != (await bot.me()).username.lower():
        return  # boshqa botga yozilgan buyruq
    chat_id = m.chat.id
    anonymous = bool(m.sender_chat and m.sender_chat.id == chat_id)
    if m.sender_chat and not anonymous:
        return  # kanal nomidan yozilgan xabar
    if not anonymous and (not m.from_user or m.from_user.is_bot):
        return
    uid = 0 if anonymous else m.from_user.id

    if cmd == "chaqirma":
        if anonymous:
            return
        off = toggle_nocall(chat_id, uid)
        return await m.reply("🔕 Endi sizni chaqiriqlarda belgilamayman." if off else "🔔 Chaqiriqlar yoqildi.")

    kind = "all" if cmd in ("hamma", "all") else "admins"
    caller_admin = anonymous or await is_admin(bot, chat_id, uid)
    if kind == "all" and config.CALL_ALL_ADMIN_ONLY and not caller_admin:
        return await m.reply("⛔ Hammani faqat adminlar chaqira oladi. Adminlarni chaqirish: /adminlar")

    if not caller_admin and not is_premium(uid):  # oddiy a'zo uchun spamdan himoya (💎 premiumga cooldown yo'q)
        wait = config.CALL_COOLDOWN - (time.time() - call_last.get((chat_id, kind), 0))
        if wait > 0:
            return await m.reply(f"⏳ Yaqinda chaqirilgan. {int(wait) + 1} soniyadan keyin urinib ko'ring.")

    ids = await collect(bot, chat_id, kind, uid)
    if not ids:
        return await m.reply("Chaqiradigan odam topilmadi.")
    call_last[(chat_id, kind)] = time.time()

    who = "Admin" if anonymous else m.from_user.full_name
    caller = html.escape(who) if anonymous else mention(uid, who)
    note = rest[: config.CALL_TEXT_MAX]
    if len(rest) > config.CALL_TEXT_MAX:
        note += "…"
    target = m.reply_to_message.message_id if m.reply_to_message else None
    icon = "📢" if kind == "all" else "🛡"
    head = f"{icon} {caller}" + (f": {html.escape(note)}" if note else (" chaqirdi" if kind == "all" else " adminlarni chaqirdi"))

    try:
        await m.delete()  # buyruq xabari o'chadi (bot huquqi bo'lsa) — guruh toza qoladi
    except Exception:
        swallow()

    chunks = [ids[i : i + config.CALL_CHUNK] for i in range(0, len(ids), config.CALL_CHUNK)]
    for n, chunk in enumerate(chunks):
        marks = "".join(hidden(i) for i in chunk)
        sent = await send_safe(bot, chat_id, (head if n == 0 else icon) + marks, target if n == 0 else None)
        if n and sent:
            spawn(delete_later(sent, 60))  # davomidagi texnik xabarlar tez o'chadi
        await asyncio.sleep(0.6)
