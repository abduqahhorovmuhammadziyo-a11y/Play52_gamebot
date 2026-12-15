"""🛒 Guruh do'koni: admin o'z mahsulotlarini coin narxida qo'shadi (unvon yoki xizmat)."""
import html

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
import v3
import v3ui
from database import ensure_user, get_coins
from extras import fmt
from utils import is_admin, mention

router = Router()
GROUPS = {"group", "supergroup"}
KIND_NAME = {"unvon": "🏷 unvon", "xizmat": "🎁 xizmat"}

ADD_HELP = (
    "🛒 <b>Guruh do'koniga mahsulot qo'shish</b> (adminlar)\n"
    "<code>/gdokonqosh unvon 800 🌟 Yulduz</code> — sotib olgan odamning unvoni avtomatik o'zgaradi\n"
    "<code>/gdokonqosh xizmat 300 Xabarni 1 kunga pin qilish | Tavsif</code> — admin bajaradi\n"
    "O'chirish: <code>/gdokonochir ID</code>"
)


def shop_text(chat_id):
    items = v3.shop_items(chat_id)
    if not items:
        return "🛒 <b>Guruh do'koni</b>\n\nHali mahsulot yo'q. Adminlar: /gdokonqosh"
    lines = ["🛒 <b>Guruh do'koni</b>\n"]
    for it in items:
        d = f"\n   <i>{html.escape(it['descr'])}</i>" if it["descr"] else ""
        lines.append(f"<b>#{it['id']}</b> {KIND_NAME.get(it['kind'], '')} {html.escape(it['name'])} — <b>{fmt(it['price'])}</b> 🪙{d}")
    return "\n".join(lines)


def shop_kb(chat_id):
    rows = [
        [InlineKeyboardButton(text=f"#{it['id']} {it['name'][:20]} — {fmt(it['price'])} 🪙", callback_data=f"gs:{it['id']}")]
        for it in v3.shop_items(chat_id)[:20]
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


@router.message(Command("gdokon"), F.chat.type.in_(GROUPS))
async def cmd_shop(m: Message):
    await m.answer(shop_text(m.chat.id), reply_markup=shop_kb(m.chat.id))


@router.message(Command("gdokonqosh"), F.chat.type.in_(GROUPS))
async def cmd_add(m: Message, command: CommandObject, bot: Bot):
    if not await v3ui.admin_guard(m, bot):
        return
    parts = (command.args or "").split(maxsplit=2)
    if len(parts) < 3 or parts[0].lower() not in KIND_NAME or not parts[1].isdigit():
        return await m.reply(ADD_HELP)
    kind, price = parts[0].lower(), int(parts[1])
    if not 1 <= price <= config.SHOP_MAX_PRICE:
        return await m.reply(f"Narx 1 dan {config.SHOP_MAX_PRICE} 🪙 gacha bo'lsin.")
    name, _, descr = parts[2].partition("|")
    name, why = v3.clean_item_name(name, kind)
    if not name:
        return await m.reply(why)
    iid = v3.shop_add(m.chat.id, kind, price, name, descr.strip(), m.from_user.id if m.from_user else 0)
    if not iid:
        return await m.reply(f"Do'konda eng ko'pi {v3.shop_limit(m.chat.id)} ta mahsulot bo'ladi (premium guruhda ko'proq).")
    await m.reply(f"✅ Mahsulot #{iid} qo'shildi. Ko'rish: /gdokon")


@router.message(Command("gdokonochir"), F.chat.type.in_(GROUPS))
async def cmd_del(m: Message, command: CommandObject, bot: Bot):
    if not await v3ui.admin_guard(m, bot):
        return
    try:
        iid = int((command.args or "").strip().lstrip("#"))
    except ValueError:
        return await m.reply("Format: <code>/gdokonochir 3</code>")
    await m.reply("🗑 O'chirildi." if v3.shop_del(m.chat.id, iid) else "Bunday mahsulot topilmadi.")


@router.callback_query(F.data.startswith("gs:"))
async def cb_buy(cb: CallbackQuery, bot: Bot):
    try:
        iid = int(cb.data.split(":")[1])
    except ValueError:
        return await cb.answer()
    cid = cb.message.chat.id
    ensure_user(cid, cb.from_user)
    st, msg, oid = v3.shop_buy(cid, iid, cb.from_user.id, cb.from_user.full_name)
    await cb.answer(msg, show_alert=True)
    if st == "order":
        o = v3.shop_order(oid)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(text="✅ Bajarildi", callback_data=f"go:{oid}:ok"),
                InlineKeyboardButton(text="↩️ Qaytarish", callback_data=f"go:{oid}:no"),
            ]]
        )
        await bot.send_message(
            cid,
            f"🛒 {mention(cb.from_user.id, cb.from_user.full_name)} «<b>{html.escape(o['item_name'])}</b>» "
            f"ni sotib oldi ({fmt(o['price'])} 🪙).\nAdminlar, bajarib «✅» ni bosing yoki «↩️» bilan coinni qaytaring "
            f"({config.SHOP_REFUND_HOURS} soatda bajarilmasa, avtomatik qaytadi).",
            reply_markup=kb,
        )


@router.callback_query(F.data.startswith("go:"))
async def cb_order(cb: CallbackQuery, bot: Bot):
    try:
        _, oid_s, act = cb.data.split(":")
        oid = int(oid_s)
    except ValueError:
        return await cb.answer()
    o = v3.shop_order(oid)
    if not o or o["chat_id"] != cb.message.chat.id:
        return await cb.answer("Buyurtma topilmadi.", show_alert=True)
    if not await is_admin(bot, o["chat_id"], cb.from_user.id):
        return await cb.answer("Faqat adminlar.", show_alert=True)
    ok = v3.shop_order_done(oid) if act == "ok" else v3.shop_order_refund(oid)
    if not ok:
        return await cb.answer("Bu buyurtma allaqachon yopilgan.", show_alert=True)
    verdict = "✅ Bajarildi" if act == "ok" else "↩️ Coin qaytarildi"
    try:
        await cb.message.edit_text(
            f"🛒 {mention(o['user_id'], o['user_name'])} — «{html.escape(o['item_name'])}»: <b>{verdict}</b> "
            f"({html.escape(cb.from_user.full_name)})"
        )
    except TelegramBadRequest:
        pass
    await cb.answer(verdict)
