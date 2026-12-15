"""v3: matnlar, tugmalar va umumiy tekshiruvlar (aiogram bilan)."""
import html
from datetime import datetime

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
import v3
from extras import fmt, is_group_premium
from utils import is_admin


def esc(s):
    return html.escape(s or "")


def when(ts):
    return datetime.fromtimestamp(ts, config.TZ).strftime("%d.%m %H:%M")


# ------------------------------------------------------------------ tekshiruvlar
def is_anonymous(m: Message):
    return bool(m.sender_chat and m.sender_chat.id == m.chat.id)


async def admin_guard(m: Message, bot: Bot):
    """Guruh adminimi? Bo'lmasa javob yozadi va False qaytaradi."""
    if not is_anonymous(m) and (not m.from_user or not await is_admin(bot, m.chat.id, m.from_user.id)):
        await m.reply("⛔ Bu buyruq faqat guruh adminlari uchun.")
        return False
    return True


async def pro_guard(m: Message, bot: Bot, feature):
    """Admin va guruhda Pro daraja borligini tekshiradi."""
    if not await admin_guard(m, bot):
        return False
    if not v3.is_group_pro(m.chat.id):
        await m.reply(v3.pro_upsell_text(m.chat.id, feature))
        return False
    return True


def group_only(m: Message):
    return m.chat.type in ("group", "supergroup")


# ------------------------------------------------------------------ konkurs
def contest_text(c, n):
    return (
        "🎁 <b>KONKURS!</b>\n\n"
        f"🏆 Sovg'a: <b>{esc(c['prize'])}</b>\n"
        f"👥 G'oliblar soni: <b>{c['winners']}</b>\n"
        f"⏰ Tugaydi: <b>{when(c['ends'])}</b> (Toshkent)\n"
        f"👤 Boshlovchi: {esc(c['host_name'])}\n\n"
        "Qatnashish uchun tugmani bosing 👇 (g'oliblar tasodifiy tanlanadi)"
    )


def contest_kb(cid, n):
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=f"🎉 Qatnashish ({n})", callback_data=f"kq:{cid}")]]
    )


# ------------------------------------------------------------------ lotereya
def lottery_text(lot):
    t, p, pool = v3.lottery_stats(lot["id"])
    return (
        "🎟 <b>LOTEREYA!</b>\n\n"
        f"🎫 Chipta narxi: <b>{fmt(lot['price'])}</b> 🪙 (bir odam ko'pi bilan {config.LOTTERY_MAX_TICKETS} ta)\n"
        f"💰 Jackpot: <b>{fmt(pool - pool * config.LOTTERY_FEE_PCT // 100)}</b> 🪙 "
        f"(jami {fmt(pool)}, komissiya {config.LOTTERY_FEE_PCT}%)\n"
        f"👥 Ishtirokchilar: <b>{p}</b> • chiptalar: <b>{t}</b>\n"
        f"⏰ Tugaydi: <b>{when(lot['ends'])}</b> (Toshkent)\n\n"
        "Chipta qancha ko'p bo'lsa, yutish imkoniyati shuncha yuqori. Kamida 2 ishtirokchi kerak, aks holda coin qaytariladi."
    )


def lottery_kb(lot):
    row = [
        InlineKeyboardButton(text=f"🎟 {n} ta ({fmt(lot['price'] * n)} 🪙)", callback_data=f"lt:{lot['id']}:{n}")
        for n in (1, 5, 10)
    ]
    return InlineKeyboardMarkup(inline_keyboard=[row])


def tourn_kb(chat_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🥊 Turnirga yozilish", callback_data=f"gt:{chat_id}")]]
    )
