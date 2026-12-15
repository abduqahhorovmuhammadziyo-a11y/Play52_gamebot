"""Anti-flood, taqiqlangan so'zlar filtri va kirish/chiqish xabarlarini o'chirish."""
from errlog import swallow
import html
import time

from aiogram.types import ChatPermissions, Message

import config
import v3
from database import add_swear_strike, get_setting
from profanity import find_profanity
from utils import delete_later, fmt_dur, is_admin, spawn

_words = {}  # chat_id -> (vaqt, ro'yxat): har xabarda bazaga so'rov bermaslik uchun
_notice = {}  # (chat_id, uid, tur) -> oxirgi ogohlantirish vaqti


def words_cached(chat_id):
    t = time.time()
    hit = _words.get(chat_id)
    if hit and t - hit[0] < 30:
        return hit[1]
    lst = v3.words(chat_id)
    _words[chat_id] = (t, lst)
    return lst


def drop_words_cache(chat_id):
    _words.pop(chat_id, None)


async def _note(m: Message, kind, text):
    key = (m.chat.id, m.from_user.id, kind)
    if time.time() - _notice.get(key, 0) < 30:
        return
    _notice[key] = time.time()
    try:
        sent = await m.answer(text)
        spawn(delete_later(sent, 8))
    except Exception:
        swallow()


async def enforce_filters(m: Message, bot) -> bool:
    """Taqiqlangan so'z yoki flood bo'lsa xabarni o'chiradi. O'chirilsa True (faollik ball berilmaydi)."""
    cid, uid = m.chat.id, m.from_user.id
    bad = None
    text = m.text or m.caption
    if text and words_cached(cid):
        bad = v3.find_bad(cid, text)
    flood = v3.flood_hit(cid, uid) if get_setting(cid, "flood_on") else 0
    if not bad and not flood:
        return False
    if await is_admin(bot, cid, uid):  # adminlar tekshirilmaydi (API faqat qoidabuzarlik bo'lganda chaqiriladi)
        return False
    try:
        await m.delete()
    except Exception:
        return False
    name = html.escape(m.from_user.full_name)
    if bad:
        await _note(m, "word", f"🚫 {name}, bu guruhda taqiqlangan so'z ishlatish mumkin emas.")
    elif flood == 2:
        try:
            await bot.restrict_chat_member(
                cid, uid, ChatPermissions(can_send_messages=False),
                until_date=int(time.time()) + config.FLOOD_MUTE_MIN * 60,
            )
            await _note(m, "mute", f"🌊 {name} flood uchun {config.FLOOD_MUTE_MIN} daqiqaga jim qilindi.")
        except Exception:
            await _note(m, "flood", f"🌊 {name}, iltimos, sekinroq yozing.")
    else:
        await _note(m, "flood", f"🌊 {name}, iltimos, sekinroq yozing.")
    return True


async def clean_service(m: Message):
    """Kirish/chiqish xizmat xabarlarini o'chiradi (sozlama yoqilgan bo'lsa)."""
    if get_setting(m.chat.id, "clean_service"):
        try:
            await m.delete()
        except Exception:
            swallow()


def _swear_mute_secs(cnt: int) -> int:
    steps = config.SWEAR_MUTE_STEPS
    mins = steps[min(max(cnt, 1) - 1, len(steps) - 1)]
    return mins * 60


async def enforce_profanity(m: Message, bot) -> bool:
    """So'kinish/haqorat bo'lsa xabarni o'chiradi va oshib boruvchi mute beradi."""
    chat = getattr(m, "chat", None)
    user = getattr(m, "from_user", None)
    if not chat or chat.type not in ("group", "supergroup"):
        return False
    if not user or user.is_bot or user.id == 777000 or m.sender_chat or m.is_automatic_forward:
        return False
    text = m.text or m.caption
    if not text or not find_profanity(text):
        return False
    cid, uid = chat.id, user.id
    if not get_setting(cid, "swear_mute"):
        return False
    if await is_admin(bot, cid, uid):
        return False
    try:
        await m.delete()
    except Exception:
        return False

    cnt = add_swear_strike(cid, uid)
    secs = _swear_mute_secs(cnt)
    name = html.escape(user.full_name)
    try:
        await bot.restrict_chat_member(
            cid,
            uid,
            ChatPermissions(can_send_messages=False),
            until_date=int(time.time()) + secs,
        )
        sent = await bot.send_message(
            cid,
            f"🔇 <b>{name}</b> so'kingani uchun <b>{fmt_dur(secs)}</b>ga ovozsiz qilindi ({cnt}-marta).",
        )
        spawn(delete_later(sent, 15))
    except Exception:
        await _note(
            m,
            "swear",
            f"🚫 <b>{name}</b>, guruhda so'kinish taqiqlangan! (Mute uchun botga «A'zolarni cheklash» huquqi kerak.)",
        )
    return True
