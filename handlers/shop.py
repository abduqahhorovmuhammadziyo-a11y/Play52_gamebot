# -*- coding: utf-8 -*-
"""shop.py — Asosiy unvonlar va o'yinga ta'sir qiluvchi buyumlar do'koni."""
import time
import random
from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database import db, ensure_user, get_coins, add_coins, take_coins
import config
import economy

router = Router()

# --- Buyumlar bazasi: qoidalar `economy` da (Mini App ham shu ro'yxatdan foydalanadi) ---
SHOP_ITEMS = economy.SHOP_ITEMS

def shop_text():
    return (
        "🛒 <b>Asosiy Do'kon</b>\n\n"
        "Bu yerda o'zingizga unvonlar, o'yinlarda ustunlik beruvchi kuchlar (Busterlar) "
        "va boshqa qiziqarli narsalarni sotib olishingiz mumkin.\n\n"
        "Kerakli bo'limni tanlang 👇"
    )

def shop_main_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="👑 Unvonlar", callback_data="shop_cat:title")
    kb.button(text="⚡ Busterlar (O'yin uchun)", callback_data="shop_cat:buster")
    kb.button(text="👥 Ijtimoiy (Mute, VIP)", callback_data="shop_cat:social")
    kb.button(text="🎒 Mening buyumlarim", callback_data="shop:inv")
    kb.button(text="ℹ️ Buyumlar haqida", callback_data="shop:info")
    kb.adjust(1)
    return kb.as_markup()

@router.message(Command("dokon"))
async def cmd_shop(m: Message):
    if m.chat.type == "private":
        return await m.answer("Do'kon guruhda ishlaydi.")
    ensure_user(m.chat.id, m.from_user)
    coins = get_coins(m.chat.id, m.from_user.id)
    await m.answer(
        shop_text() + f"\n💰 Hisobingiz: <b>{coins}</b> 🪙",
        reply_markup=shop_main_kb()
    )

@router.callback_query(F.data.startswith("shop_cat:"))
async def cb_shop_cat(cb: CallbackQuery):
    cat = cb.data.split(":")[1]
    kb = InlineKeyboardBuilder()
    text = ""
    
    if cat == "title":
        text = "👑 <b>Unvonlar</b>\nIsmingiz yonida chiqadi."
    elif cat == "buster":
        text = "⚡ <b>Busterlar</b>\nO'yinlarda ustunlik beradi."
    elif cat == "social":
        text = "👥 <b>Ijtimoiy</b>\nBoshqa odamlarga ta'sir qilish."
        
    for key, item in SHOP_ITEMS.items():
        if item["type"] == cat:
            kb.button(text=f"{item['name']} — {item['price']} 🪙", callback_data=f"shop_buy:{key}")
            
    kb.button(text="⬅️ Orqaga", callback_data="shop:main")
    kb.adjust(1)
    
    try:
        await cb.message.edit_text(text, reply_markup=kb.as_markup())
    except Exception:
        pass
    await cb.answer()

@router.callback_query(F.data == "shop:main")
async def cb_shop_main(cb: CallbackQuery):
    try:
        await cb.message.edit_text(shop_text(), reply_markup=shop_main_kb())
    except Exception:
        pass
    await cb.answer()

@router.callback_query(F.data.startswith("shop_buy:"))
async def cb_shop_buy(cb: CallbackQuery):
    key = cb.data.split(":")[1]
    chat = cb.message.chat
    res = economy.shop_buy(chat.id, cb.from_user, key)
    if not res["ok"]:
        return await cb.answer(res["error"], show_alert=True)
    await cb.answer(res["message"], show_alert=True)

# =====================================================================
# INVENTAR (MENING BUYUMLARIM)
# =====================================================================
@router.callback_query(F.data == "shop:inv")
async def cb_shop_inv(cb: CallbackQuery):
    chat = cb.message.chat
    uid = cb.from_user.id
    # v5 dagi inventar jadvalidan o'qiymiz
    rows = db("SELECT code, qty FROM v5_inventory WHERE chat_id=? AND user_id=? AND qty>0", (chat.id, uid)).fetchall()
    
    if not rows:
        return await cb.answer("Inventaringiz bo'sh.", show_alert=True)
        
    lines = ["🎒 <b>Mening buyumlarim</b>\n"]
    for r in rows:
        item = SHOP_ITEMS.get(r["code"])
        if item:
            lines.append(f"• {item['name']} ×{r['qty']}")
            
    lines.append("\n<i>Busterlarni o'yinda ishlatish uchun o'yin vaqtida maxsus tugmalar chiqadi.</i>")
    
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Orqaga", callback_data="shop:main")
    try:
        await cb.message.edit_text("\n".join(lines), reply_markup=kb.as_markup())
    except Exception:
        pass
    await cb.answer()


@router.message(Command("buyumlar"))
async def cmd_my_items(m: Message):
    if m.chat.type == "private":
        return await m.answer("Buyumlar guruhda ko'riladi.")
    rows = db("SELECT code, qty FROM v5_inventory WHERE chat_id=? AND user_id=? AND qty>0", (m.chat.id, m.from_user.id)).fetchall()
    if not rows:
        return await m.reply("🎒 Inventaringiz bo'sh. Do'kon: /dokon")
    lines = ["🎒 <b>Mening buyumlarim</b>\n"]
    for r in rows:
        item = SHOP_ITEMS.get(r["code"])
        if item:
            lines.append(f"• {item['name']} ×{r['qty']}")
    await m.reply("\n".join(lines))


@router.callback_query(F.data == "shop:info")
async def cb_shop_info(cb: CallbackQuery):
    text = (
        "ℹ️ <b>Buyumlar haqida ma'lumot</b>\n\n"
        "<b>👑 Unvonlar:</b>\n"
        "Ismingiz yonida chiqadigan va boshqalarga obro'ingizni ko'rsatadigan belgilar.\n\n"
        "<b>⚡ Busterlar (O'yin uchun):</b>\n"
        "• <b>🛡 Mafia Qalqoni:</b> Mafiyada sizni birinchi o'limdan qutqaradi.\n"
        "• <b>💰 2x Coin:</b> 24 soat davomida o'yinlarda yutgan tangalaringiz 2 barobar ko'payadi.\n"
        "• <b>🎲 Omadli Kubik:</b> Zar o'yinida ishlatilsa, har doim 6 tushishini kafolatlaydi.\n"
        "• <b>🕵️ Sirli Pasport:</b> Mafiyada sizning haqiqiy rolingizni boshqalardan yashiradi.\n\n"
        "<b>👥 Ijtimoiy:</b>\n"
        "• <b>🔇 2 daqiqalik Mute:</b> Guruhdagi istalgan odamni 2 daqiqaga jim qilish imkoniyati.\n"
        "• <b>💎 1 kunlik VIP:</b> 24 soatga VIP (Premium) imtiyozlarini beradi.\n\n"
        "<i>Busterlarni ishlatish uchun ularni sotib oling va o'yin vaqtida maxsus tugmalar orqali faollashtiring.</i>"
    )
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Orqaga", callback_data="shop:main")
    try:
        await cb.message.edit_text(text, reply_markup=kb.as_markup())
    except Exception:
        pass
    await cb.answer()
