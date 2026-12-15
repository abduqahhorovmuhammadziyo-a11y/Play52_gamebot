# -*- coding: utf-8 -*-
"""donat_pack.py — Karta orqali donat qilish uchun tayyor paketlar."""
import time
import html
from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.types import CallbackQuery, Message, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from database import db, add_coins
from extras import add_premium
from state import admin_state

router = Router()

PACKS = {
    "p1": {"name": "🥉 Boshlang'ich", "price": 5000, "coins": 2000, "vip_days": 0, "items": []},
    "p2": {"name": "🥈 Faol", "price": 15000, "coins": 7000, "vip_days": 3, "items": ["bust_shield"]},
    "p3": {"name": "🥇 Oltin", "price": 30000, "coins": 15000, "vip_days": 7, "items": ["bust_2x", "title_qirol"]},
    "p4": {"name": "💎 Premium", "price": 50000, "coins": 30000, "vip_days": 14, "items": ["bust_dice", "bust_passport"]},
    "p5": {"name": "👑 Qirollik", "price": 100000, "coins": 75000, "vip_days": 30, "items": ["title_olmos", "bust_shield", "bust_2x", "soc_mute"]},
}

# Takroriy tasdiqlashdan himoya: bitta chek/promokod faqat bir marta beriladi.
_PACK_DONE = {}
PROMO_TTL = 600  # promokod kutish muddati (soniya)


def _claim(key, ttl=86400):
    """True — birinchi marta; False — shu kalit yaqinda ishlatilgan."""
    now = time.time()
    for k, t in list(_PACK_DONE.items()):
        if now - t > ttl:
            _PACK_DONE.pop(k, None)
    if key in _PACK_DONE:
        return False
    _PACK_DONE[key] = now
    return True


def _pending_promo(exclude=None):
    """Kutilayotgan promokod so'rovini qaytaradi; eskirganlarini tozalaydi."""
    now = time.time()
    for k in list(admin_state.keys()):
        if not k.startswith("promo_for_"):
            continue
        e = admin_state.get(k)
        if not isinstance(e, dict) or now - e.get("ts", 0) > PROMO_TTL:
            admin_state.pop(k, None)
            continue
        if k != exclude:
            return k
    return None


async def _deliver_pack(bot, uid, code, promo):
    """Paketni beradi va foydalanuvchiga promokod bilan xabar yuboradi."""
    p = PACKS[code]
    chats = db("SELECT chat_id FROM users WHERE user_id=?", (uid,)).fetchall()
    for r in chats:
        add_coins(r["chat_id"], uid, p["coins"])
    if p["vip_days"] > 0:
        add_premium(uid, p["vip_days"])
    cid = chats[0]["chat_id"] if chats else 0
    for item in p["items"]:
        db(
            "INSERT INTO v5_inventory(chat_id, user_id, code, qty) VALUES(?,?,?,1) "
            "ON CONFLICT(chat_id,user_id,code) DO UPDATE SET qty=qty+1",
            (cid, uid, item),
        )

    text = (
        f"🎉 <b>To'lovingiz tasdiqlandi!</b>\n\n"
        f"📦 Paket: <b>{p['name']}</b>\n"
        f"💰 {p['coins']} 🪙 hisobingizga qo'shildi.\n"
    )
    if p["vip_days"] > 0:
        text += f"👑 {p['vip_days']} kunlik VIP faollashdi.\n"
    if p["items"]:
        text += f"🎁 Buyumlar: {', '.join(p['items'])}\n"
    text += (
        f"\n🎁 <b>Sizning chegirma promokodingiz:</b>\n"
        f"<code>{html.escape(promo)}</code>\n\n"
        "Anime va Kino botlari uchun 50% chegirma."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌸 Anime botga o'tish", url="https://t.me/Uzanime52_bot")],
        [InlineKeyboardButton(text="🎬 Kino botga o'tish", url="https://t.me/uzfilm52_bot")],
    ])
    await bot.send_message(uid, text, reply_markup=kb)

def packs_kb():
    kb = InlineKeyboardBuilder()
    for code, p in PACKS.items():
        price_formatted = f"{p['price']:,}".replace(",", " ")
        desc = f"{p['coins']} 🪙"
        if p['vip_days']: desc += f" + {p['vip_days']} kun VIP"
        if p['items']:
            try:
                from handlers.shop import SHOP_ITEMS
                item_names = [SHOP_ITEMS[i]["name"].split()[0] for i in p['items'] if i in SHOP_ITEMS]
                if item_names: desc += f" + {', '.join(item_names)}"
            except ImportError: pass
        kb.button(text=f"{p['name']} — {price_formatted} so'm\n({desc})", callback_data=f"pack:{code}")
    kb.button(text="🌸 Anime bot (50% chegirma)", url="https://t.me/Uzanime52_bot")
    kb.button(text="🎬 Kino bot (50% chegirma)", url="https://t.me/uzfilm52_bot")
    kb.adjust(1)
    return kb.as_markup()

def get_packs_text():
    return (
        "💖 <b>Donat Paketlari (Karta orqali)</b>\n\n"
        "Quyidagi paketlardan birini tanlang. <b>Diqqat:</b> Har qanday paketni sotib olganingizda, "
        "<b>Anime bot</b> va <b>Kino bot</b> uchun 50% chegirmali Promokodga ega bo'lasiz!\n\n"
        "🎁 <i>Paketlar tarkibida coin, VIP va maxsus buyumlar bor.</i>\n"
        "👉 <i>Stars orqali faqat coin olish uchun /danat buyrug'ini bosing.</i>"
    )

@router.callback_query(F.data == "pack:back")
async def cb_pack_back(cb: CallbackQuery):
    try: await cb.message.edit_text(get_packs_text(), reply_markup=packs_kb())
    except Exception: pass
    await cb.answer()

@router.callback_query(F.data.startswith("pack:"))
async def cb_pack(cb: CallbackQuery):
    if cb.data == "pack:back": return
    code = cb.data.split(":")[1]
    p = PACKS.get(code)
    if not p: return await cb.answer("Paket topilmadi.", show_alert=True)
    
    items_text = ""
    if p["items"]:
        try:
            from handlers.shop import SHOP_ITEMS
            names = [SHOP_ITEMS[i]["name"] for i in p["items"] if i in SHOP_ITEMS]
            if names: items_text = "\n🎁 <b>Buyumlar:</b>\n" + "\n".join(f"  ✔️ {n}" for n in names)
        except ImportError: pass
    
    vip_text = f"\n👑 <b>VIP obuna:</b> {p['vip_days']} kun" if p["vip_days"] else ""
    coins_formatted = f"{p['coins']:,}".replace(",", " ")
    price_formatted = f"{p['price']:,}".replace(",", " ")
    
    text = (
        f"📦 <b>{p['name']} paketi</b>\n\n"
        f"💰 <b>Coin:</b> {coins_formatted} 🪙" + vip_text + items_text + "\n\n"
        f"🎁 <b>Qo'shimcha bonus:</b>\n  ✔️ Anime bot uchun 50% chegirma\n  ✔️ Kino bot uchun 50% chegirma\n\n"
        f"💵 <b>Narxi:</b> {price_formatted} so'm\n\nChek orqali to'lang va adminga yuboring."
    )
    
    me = await cb.bot.me()
    kb = InlineKeyboardBuilder()
    kb.button(text="💳 Sotib olish (Botga o'tish)", url=f"https://t.me/{me.username}?start=pack_{code}")
    kb.button(text="⬅️ Orqaga", callback_data="pack:back")
    kb.adjust(1)
    try: await cb.message.edit_text(text, reply_markup=kb.as_markup())
    except Exception: pass
    await cb.answer()

@router.message(Command("start"))
async def cmd_start_pack(m: Message, command: CommandObject):
    if m.chat.type != "private": raise SkipHandler  # boshqa /start handlerlari ishlasin
    args = command.args or ""
    if not args.startswith("pack_"): raise SkipHandler  # oddiy /start ni YUTMASIN
    code = args[5:]
    p = PACKS.get(code)
    if not p: return await m.answer("Paket topilmadi.")
    
    items_text = ""
    if p["items"]:
        try:
            from handlers.shop import SHOP_ITEMS
            names = [SHOP_ITEMS[i]["name"] for i in p["items"] if i in SHOP_ITEMS]
            if names: items_text = "\n🎁 <b>Buyumlar:</b>\n" + "\n".join(f"  ✔️ {n}" for n in names)
        except ImportError: pass
            
    vip_text = f"\n👑 <b>VIP obuna:</b> {p['vip_days']} kun" if p["vip_days"] else ""
    coins_formatted = f"{p['coins']:,}".replace(",", " ")
    price_formatted = f"{p['price']:,}".replace(",", " ")
    
    text = (
        f"📦 <b>{p['name']} paketi</b>\n\n"
        f"💰 <b>Coin:</b> {coins_formatted} 🪙" + vip_text + items_text + "\n\n"
        f"💵 <b>Narxi:</b> {price_formatted} so'm\n\n"
        "To'lovni amalga oshirish uchun quyidagi tugmani bosing va chekni yuboring:"
    )
    
    # Endi faqat bitta tugma: Chekni yuborish
    kb = InlineKeyboardBuilder()
    kb.button(text="💳 To'lov qilish (Chek yuborish)", callback_data=f"pack_pay:{code}")
    kb.adjust(1)
    
    await m.answer(text, reply_markup=kb.as_markup())

@router.callback_query(F.data.startswith("pack_pay:"))
async def cb_pack_pay(cb: CallbackQuery):
    code = cb.data.split(":")[1]
    if code not in PACKS:
        return await cb.answer("Paket topilmadi.", show_alert=True)

    # Eskirgan paket holatlarini tozalaymiz (xotira to'lib ketmasin)
    now = time.time()
    for k in list(admin_state.keys()):
        if k.startswith("pack_"):
            v = admin_state.get(k)
            if not isinstance(v, dict) or now - v.get("ts", 0) > 3600:
                admin_state.pop(k, None)

    # Promokod har doim majburiy bo'ladi (1 soat ichida chek yuborilishi kerak)
    admin_state[f"pack_{cb.from_user.id}"] = {"code": code, "promo": True, "ts": time.time()}
    
    await cb.message.answer(
        f"💳 Karta orqali to'lov:\n<code>{config.CARD_NUMBER}</code>\n\n"
        "To'lang va <b>chek rasmini shu yerga yuboring</b>.\n\n"
        "✅ Sizga <b>Anime</b> va <b>Kino</b> botlari uchun chegirma promokodi beriladi."
    )
    await cb.answer()

@router.message(Command("pack_ok"))
async def cmd_pack_ok(m: Message, command: CommandObject, bot: Bot):
    if m.from_user.id != config.ADMIN_ID: return
    args = (command.args or "").split()
    if len(args) < 3: return await m.reply("Format: /pack_ok USER_ID PAKET PROMOKOD")
    try:
        uid = int(args[0]); code = args[1]; promo = args[2]
    except ValueError: return await m.reply("ID xato.")
    if code not in PACKS: return await m.reply("Bunday paket yo'q.")

    key = f"cmd:{uid}:{code}:{promo.lower()}"
    if not _claim(key):
        return await m.reply("⚠️ Bu paket yaqinda berilgan — takror yuborilmadi.")
    try:
        await _deliver_pack(bot, uid, code, promo)
    except Exception as e:
        return await m.reply(f"⚠️ Paket berildi, lekin xabar yuborilmadi: {e}")
    await m.reply("✅ Paket tasdiqlandi va promokod yuborildi!")


@router.callback_query(F.data.startswith("adm_pack_ok:"))
async def cb_adm_pack_ok(cb: CallbackQuery, bot: Bot):
    """Admin chekni tasdiqlaganda ishlaydi (paket promokod kiritilgandan keyin beriladi)."""
    if cb.from_user.id != config.ADMIN_ID:
        return await cb.answer("Faqat admin uchun!", show_alert=True)

    parts = cb.data.split(":")
    if len(parts) < 3 or not parts[1].isdigit() or parts[2] not in PACKS:
        return await cb.answer("Bu eski tugma. Foydalanuvchidan chekni qayta yuborishni so'rang.", show_alert=True)
    uid = int(parts[1])
    pack_code = parts[2]

    if _pending_promo(exclude=f"promo_for_{uid}"):
        return await cb.answer("Avval joriy chek uchun promokodni kiriting.", show_alert=True)

    # Promokodni so'raymiz. Holat 10 daqiqadan keyin o'zi kuchini yo'qotadi.
    admin_state[f"promo_for_{uid}"] = {
        "code": pack_code,
        "ts": time.time(),
        "msg": cb.message.message_id,
    }
    await cb.message.answer(
        f"✅ Chek tasdiqlandi.\n"
        f"Endi foydalanuvchiga (<code>{uid}</code>) yuboriladigan <b>Promokodni yozing</b> "
        f"(10 daqiqa ichida):"
    )
    await cb.answer()

@router.message(F.chat.type == "private")
async def catch_promo_code(m: Message, bot: Bot):
    """Admin promokodni yozganda ishlaydi (agar admin paketni tasdiqlayotgan bo'lsa)."""
    if m.from_user.id != config.ADMIN_ID: raise SkipHandler  # boshqalarning xabarlarini YUTMASIN
    if not m.text or m.text.startswith("/"): raise SkipHandler  # buyruq va rasmlar o'tib ketsin

    key = _pending_promo()
    if not key:
        raise SkipHandler  # admin promokod kutilmayapti — boshqa handlerlarga o'tkazamiz

    entry = admin_state.pop(key)
    if isinstance(entry, str):  # eski formatga moslik
        entry = {"code": entry, "ts": time.time()}

    target_uid = int(key.split("_")[2])
    pack_code = entry.get("code")
    if pack_code not in PACKS:
        return await m.answer("⚠️ Paket topilmadi. Foydalanuvchidan chekni qayta yuborishni so'rang.")

    promo = m.text.strip()
    claim = f"cb:{entry.get('msg')}" if entry.get("msg") else f"promo:{target_uid}:{pack_code}"
    if not _claim(claim):
        return await m.answer("⚠️ Bu chek allaqachon tasdiqlangan.")

    try:
        await _deliver_pack(bot, target_uid, pack_code, promo)
    except Exception as e:
        # Paket bazaga yozilgan bo'lishi mumkin — qayta yuborib ikki marta bermaymiz.
        return await m.answer(f"⚠️ Paket berildi, lekin foydalanuvchiga xabar yuborilmadi: {e}")
    await m.answer(f"✅ Foydalanuvchiga promokod yuborildi: <code>{html.escape(promo)}</code>")
