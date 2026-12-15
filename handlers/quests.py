"""📋 Kunlik vazifalar va 🏅 yutuqlar.

/vazifa — bugungi 3 ta vazifa (o'yin o'ynash, viktorina, xabar yozish). Bajarilgach «Olish» tugmasi chiqadi.
Uchalasi bajarilsa qo'shimcha mukofot. Vazifalar har kuni (Toshkent vaqti bilan 00:00) yangilanadi.
/yutuq — nishonlar ro'yxati va qancha qolgani.
"""
from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
import economy
from database import ensure_user
from extras import ach_check, ach_new_text, ach_text

router = Router()


def quest_view(chat_id, user, back=False):
    """(matn, tugmalar) — vazifalar oynasi. Tugmalar faqat shu odam uchun ishlaydi."""
    data = economy.quests_data(chat_id, user)
    lines = ["📋 <b>Kunlik vazifalar</b>\n"]
    kb = InlineKeyboardBuilder()
    for i, s in enumerate(data["items"], 1):
        mark = "✅" if s["claimed"] else ("🎁" if s["done"] else "▫️")
        lines.append(f"{mark} {s['text']}\n     {s['cnt']}/{s['target']} • mukofot: {s['reward']} 🪙")
        if s["done"] and not s["claimed"]:
            kb.button(text=f"🎁 {i}-vazifa: +{s['reward']} 🪙", callback_data=f"qc:{user.id}:{s['key']}")
    if data["all_done"]:
        lines.append(f"\n🎉 Hammasi bajarildi! Qo'shimcha mukofot olindi (+{config.QUEST_ALL_BONUS} 🪙).")
    else:
        lines.append(f"\n💡 Uchalasini bajarsangiz, qo'shimcha +{config.QUEST_ALL_BONUS} 🪙.")
    lines.append(f"🪙 Hisobingiz: <b>{data['coins']}</b>")
    if back:
        kb.button(text="⬅️ Menyu", callback_data="menu:home")
    kb.adjust(1)
    return "\n".join(lines), kb.as_markup()


@router.message(Command("vazifa", "vazifalar"), F.chat.type.in_({"group", "supergroup"}))
async def cmd_quests(m: Message):
    text, kb = quest_view(m.chat.id, m.from_user)
    await m.reply(text, reply_markup=kb)


@router.callback_query(F.data.startswith("qc:"))
async def cb_claim(cb: CallbackQuery):
    try:
        _, uid_s, key = cb.data.split(":")
        owner = int(uid_s)
    except ValueError:
        return await cb.answer()
    if cb.from_user.id != owner:
        return await cb.answer("Bu sizning vazifangiz emas. O'zingiznikini /vazifa bilan oching.", show_alert=True)
    chat = cb.message.chat
    res = economy.claim_quest(chat.id, cb.from_user, key)
    if res.get("reason") == "already":
        return await cb.answer("Bu mukofot allaqachon olingan.", show_alert=True)
    if not res["ok"]:
        return await cb.answer("Vazifa hali bajarilmagan.", show_alert=True)
    back = any(b.callback_data == "menu:home" for row in (cb.message.reply_markup.inline_keyboard if cb.message.reply_markup else []) for b in row)
    text, kb = quest_view(chat.id, cb.from_user, back=back)
    extra = "".join(
        f"\n🏆 Yangi yutuq: {a['emoji']} {a['name']} (+{a['reward']} 🪙)"
        for a in res.get("new_achievements", [])
    )
    try:
        await cb.message.edit_text(text + extra, reply_markup=kb)
    except TelegramBadRequest:
        pass
    await cb.answer(f"🎁 +{res['reward']} 🪙 olindi!")


@router.message(Command("yutuq", "yutuqlar"), F.chat.type.in_({"group", "supergroup"}))
async def cmd_achievements(m: Message):
    ensure_user(m.chat.id, m.from_user)
    new = ach_check(m.chat.id, m.from_user.id)
    await m.reply(ach_text(m.chat.id, m.from_user.id) + ach_new_text(new))
