"""🗓 /hafta — haftalik avtomatik tadbirlarni yoqish/o'chirish va sozlash."""
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
import v3
import weekly as wk
from database import db, get_setting, save_group
from extras import fmt
from utils import is_admin

router = Router()
GROUPS = {"group", "supergroup"}


def card(chat_id):
    on = bool(get_setting(chat_id, "weekly_on"))
    pro = v3.is_group_pro(chat_id)
    price = wk.lottery_price(chat_id)
    text = (
        "🗓 <b>Haftalik avtomatik tadbirlar</b>\n"
        f"Holat: {'✅ yoqilgan' if on else '❌ o‘chirilgan'}\n\n"
        "Dushanba — 🏆 haftalik reyting (o'tgan hafta TOP-10)\n"
        "Chorshanba — 🎟 24 soatlik lotereya\n"
        "Juma — 🎭 mafia kechasi\n"
        "Yakshanba — 🎁 konkurs (💎 Premium)\n\n"
        f"⏰ Vaqt: <b>{config.WEEKLY_HOUR}:00</b> (Toshkent), kuniga ko'pi bilan 1 ta e'lon.\n"
        "Shu kuni 20:00 dagi odatdagi kunlik e'lon tashlanmaydi.\n\n"
        f"🎟 Lotereya narxi: <b>{fmt(price)}</b> 🪙"
        + (" — Pro guruh, o'zingiz tanlashingiz mumkin." if pro else " — oddiy guruhlar uchun qat'iy.")
        + "\n\n"
        "Yoqish: <code>/hafta on</code> • O'chirish: <code>/hafta off</code>"
        + ("\nNarx: <code>/hafta lotereya 100</code>" if pro else "")
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❌ O'chirish" if on else "✅ Yoqish",
                    callback_data="wk:toggle",
                )
            ]
        ]
    )
    return text, kb


@router.message(Command("hafta"), F.chat.type.in_(GROUPS))
async def cmd_weekly(m: Message, command: CommandObject, bot: Bot):
    if not await is_admin(bot, m.chat.id, m.from_user.id):
        return await m.reply("⛔ Faqat guruh adminlari uchun.")
    save_group(m.chat)
    cid = m.chat.id
    arg = (command.args or "").strip().lower()
    if arg in ("on", "yoq", "1"):
        db("UPDATE groups SET weekly_on=1 WHERE chat_id=?", (cid,))
        text, kb = card(cid)
        return await m.answer("✅ Haftalik tadbirlar yoqildi.\n\n" + text, reply_markup=kb)
    if arg in ("off", "o'chir", "ochir", "0"):
        db("UPDATE groups SET weekly_on=0 WHERE chat_id=?", (cid,))
        text, kb = card(cid)
        return await m.answer("❌ Haftalik tadbirlar o'chirildi.\n\n" + text, reply_markup=kb)
    if arg.startswith(("lotereya", "narx")):
        if not v3.is_group_pro(cid):
            return await m.reply(
                "🎟 Oddiy guruhlarda lotereya narxi qat'iy "
                f"<b>{fmt(config.WEEKLY_LOTTERY_PRICE)}</b> 🪙.\n"
                "O'z narxini tanlash uchun guruh Pro bo'lishi kerak."
            )
        parts = arg.split()
        try:
            price = int(parts[1])
        except (IndexError, ValueError):
            return await m.reply("Format: <code>/hafta lotereya 100</code>")
        if not config.LOTTERY_MIN_PRICE <= price <= config.LOTTERY_MAX_PRICE:
            return await m.reply(
                f"Narx {config.LOTTERY_MIN_PRICE}–{config.LOTTERY_MAX_PRICE} 🪙 oralig'ida bo'lsin."
            )
        wk.cfg(cid)
        db(
            "UPDATE weekly_cfg SET lottery_price=?, updated_ts=? WHERE chat_id=?",
            (price, int(time.time()), cid),
        )
        return await m.reply(f"✅ Haftalik lotereya narxi: <b>{fmt(price)}</b> 🪙")
    text, kb = card(cid)
    await m.answer(text, reply_markup=kb)


@router.callback_query(F.data == "wk:toggle")
async def cb_toggle(cb: CallbackQuery, bot: Bot):
    chat = cb.message.chat
    if chat.type not in GROUPS:
        return await cb.answer("Faqat guruhda.", show_alert=True)
    if not await is_admin(bot, chat.id, cb.from_user.id):
        return await cb.answer("Faqat adminlar o'zgartira oladi.", show_alert=True)
    save_group(chat)
    new = 0 if get_setting(chat.id, "weekly_on") else 1
    db("UPDATE groups SET weekly_on=? WHERE chat_id=?", (new, chat.id))
    text, kb = card(chat.id)
    try:
        await cb.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest:
        pass
    await cb.answer("✅ Yoqildi" if new else "❌ O'chirildi")


@router.callback_query(F.data.startswith("wk:mafia:"))
async def cb_mafia(cb: CallbackQuery, bot: Bot):
    try:
        cid = int(cb.data.split(":")[2])
    except (IndexError, ValueError):
        return await cb.answer("Xato tugma.", show_alert=True)
    if cb.message.chat.id != cid:
        return await cb.answer("Bu tugma boshqa guruh uchun.", show_alert=True)
    from handlers.mafia import start_mafia

    err = await start_mafia(bot, cid, cb.from_user, 0)
    if err:
        return await cb.answer(err, show_alert=True)
    await cb.answer("🎭 Lobbi ochildi! Qo'shiling.")
