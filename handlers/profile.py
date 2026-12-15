"""Profil, kunlik bonus va reyting (top)."""
import html
from datetime import date, timedelta

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
import economy
from database import add_coins, db, donated, ensure_user, get_coins
from extras import (
    ach_check,
    ach_count,
    ach_new_text,
    bonus_pct,
    is_premium,
    left_text,
    premium_until,
    quests_done_total,
    stat_get,
    stat_totals,
)
from timeutils import activity_day, now_tz, today_str
from utils import display, fmt, vip
from handlers.taxt import house_line
from v3 import house_bonus

router = Router()


def profile_text(chat_id, user):
    d = economy.profile_data(chat_id, user)
    base = (
        f"{house_line(d['user_id'])}🪙 Coin: <b>{d['coins']}</b>\n"
        f"💬 Bugungi faollik: <b>{d['today']}</b>\n"
        f"📈 Jami ball: <b>{d['total']}</b>\n"
        f"🏅 Daraja: <b>{d['level']}</b>\n"
        f"💖 Donat: <b>{fmt(d['donated'])}</b> so'm\n"
        f"🔥 Streak: <b>{d['streak']}</b> kun\n"
        f"👑 Kun faoli: <b>{d['day_wins']}</b> marta\n"
    )
    new = d["new_achievements"]
    if not d["premium"]:
        return (
            f"👤 <b>{d['display']}</b>\n{base}"
            f"🏆 Yutuqlar: <b>{d['achievements_got']}/{d['achievements_total']}</b> (/yutuq)\n"
            "💎 Premium: /premium" + (ach_new_text(new) if new else "")
        )
    plays, wins = d["games"]["plays"], d["games"]["wins"]
    pct = f" ({wins * 100 // plays}%)" if plays else ""
    mafia_p, mafia_w = d["stats"]["mafia"]["plays"], d["stats"]["mafia"]["wins"]
    xo_p, xo_w = d["stats"]["xo"]["plays"], d["stats"]["xo"]["wins"]
    rps_p, rps_w = d["stats"]["rps"]["plays"], d["stats"]["rps"]["wins"]
    quiz_ok = d["stats"]["quiz"]["wins"]
    kino_ok = d["stats"]["kino"]["wins"]
    line = "━━━━━━━━━━━━━━"
    return (
        "💎 <b>PREMIUM PROFIL</b> 💎\n"
        f"{line}\n"
        f"👤 <b>{d['display']}</b>\n"
        f"💎 Premium: <b>{d['premium_left']}</b>\n"
        f"{line}\n{base}{line}\n"
        f"🎮 O'yinlar: <b>{plays}</b> ta, g'alaba: <b>{wins}</b>{pct}\n"
        f"🎭 Mafia g'alabalari: <b>{mafia_w}</b> / {mafia_p}\n"
        f"🏰 Taxtlar: <b>{d['stats']['taxt']['wins']}</b> / {d['stats']['taxt']['plays']}\n"
        f"❌ X-O: <b>{xo_w}</b> / {xo_p}   ✂️ TQQ: <b>{rps_w}</b> / {rps_p}\n"
        f"🧠 Viktorina: <b>{quiz_ok}</b> to'g'ri   🎬 Kino: <b>{kino_ok}</b>\n"
        f"📋 Bajarilgan vazifalar: <b>{d['quests_done']}</b>\n"
        f"🏆 Yutuqlar: <b>{d['achievements_got']}/{d['achievements_total']}</b> (/yutuq)"
        + (ach_new_text(new) if new else "")
    )


def give_bonus(chat_id, user):
    """Kunlik bonus — qoidalar `economy.claim_bonus` da (Mini App ham shuni chaqiradi)."""
    return economy.claim_bonus(chat_id, user)["text"]


@router.message(Command("profil"))
async def cmd_profil(m: Message):
    await m.reply(profile_text(m.chat.id, m.from_user))


@router.message(Command("bonus"))
async def cmd_bonus(m: Message):
    await m.reply(give_bonus(m.chat.id, m.from_user))


# ------------------------------------------------------------------------ TOP
PERIODS = {0: "Umumiy", 1: "Bugungi", 7: "Haftalik", 30: "Oylik"}


def top_text(chat_id, days):
    data = economy.top_data(chat_id, days)
    rows = data["rows"]
    if not rows:
        return f"🏆 <b>{data['label']} reyting</b>\n\nHali faollik yo'q. Yozishni boshlang! 💬"
    medals = ["🥇", "🥈", "🥉"]
    lines = [f"🏆 <b>{data['label']} REYTING</b>\n"]
    for i, r in enumerate(rows):
        mark = medals[i] if i < 3 else f"{i + 1}."
        badges = (r["badges"] + " ") if r["badges"] else ""
        lines.append(f"{mark} {badges}{html.escape(r['name'])} • {r['points']}")
    lines.append(f"\n✉️ Jami xabarlar: <b>{fmt(data['messages'])}</b>")
    return "\n".join(lines)


def top_kb(active):
    kb = InlineKeyboardBuilder()
    for d, label in ((0, "Umumiy"), (1, "Bugun"), (7, "Hafta"), (30, "Oy")):
        kb.button(text=("✅ " if d == active else "") + label, callback_data=f"top:{d}")
    kb.button(text="⬅️ Menyu", callback_data="menu:home")
    kb.adjust(1, 3, 1)
    return kb.as_markup()


@router.message(Command("top"))
async def cmd_top(m: Message):
    await m.answer(top_text(m.chat.id, 0), reply_markup=top_kb(0))


@router.callback_query(F.data.startswith("top:"))
async def cb_top(cb: CallbackQuery):
    days = int(cb.data.split(":")[1])
    try:
        await cb.message.edit_text(top_text(cb.message.chat.id, days), reply_markup=top_kb(days))
    except TelegramBadRequest:
        pass
    await cb.answer()
