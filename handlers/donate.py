# -*- coding: utf-8 -*-
"""donate.py — Donat: Telegram Stars (avtomatik) va Karta + chek (admin tasdiqlaydi)."""
import html
import re
import time

from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from database import add_coins, db, ensure_user
from state import pending, admin_state
from utils import fmt, vip

router = Router()

def bar(total):
    goal = config.DONATION_GOAL
    filled = min(10, int(total / goal * 10)) if goal else 0
    return "█" * filled + "░" * (10 - filled)

async def send_donat(bot: Bot, chat_id):
    me = await bot.me()
    total = db(
        "SELECT COALESCE(SUM(amount),0) s FROM donations WHERE chat_id=?", (chat_id,)
    ).fetchone()["s"]
    rows = [
        [
            InlineKeyboardButton(
                text="⭐ Telegram Stars orqali",
                url=f"https://t.me/{me.username}?start=stars{chat_id}",
            )
        ]
    ]
    card_text = ""
    if config.CARD_NUMBER:
        rows.append(
            [
                InlineKeyboardButton(
                    text="📸 Karta + chek orqali",
                    url=f"https://t.me/{me.username}?start=chek{chat_id}",
                )
            ]
        )
        owner = f" ({html.escape(config.CARD_OWNER)})" if config.CARD_OWNER else ""
        card_text = (
            f"💳 <b>Karta</b> — <code>{config.CARD_NUMBER}</code>{owner}, "
            "keyin chek rasmini yuborasiz (admin tasdiqlaydi).\n"
        )
    await bot.send_message(
        chat_id,
        "💖 <b>Botni qo'llab-quvvatlang!</b>\n\n"
        f"🎯 Maqsad: {fmt(config.DONATION_GOAL)} so'm\n"
        f"{bar(total)} {fmt(total)}/{fmt(config.DONATION_GOAL)}\n\n"
        "⭐ <b>Stars</b> — bir zumda, chek kerak emas, avtomatik hisoblanadi.\n"
        f"{card_text}\n"
        f"✨ {fmt(config.VIP_AMOUNT)}+ so'm donat qilganlar ismi yonida ⭐ belgisi oladi.\n"
        f"🎁 Har {config.COIN_PER_SOM} so'mga 1 🪙 bonus beriladi!",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )

@router.message(Command("donat", "danat"))
async def cmd_donat(m: Message, bot: Bot):
    if m.chat.type == "private":
        from handlers.donat_pack import get_packs_text, packs_kb
        return await m.answer(get_packs_text(), reply_markup=packs_kb())
    await send_donat(bot, m.chat.id)

# ---------------------------------------------------------------- STARS (⭐)
STARS_TEXT = (
    "⭐ <b>Telegram Stars orqali donat</b>\n\n"
    "Summani tanlang — Telegram to'lov oynasi ochiladi. "
    "To'lov o'tgach donatingiz avtomatik hisoblanadi va guruhda e'lon qilinadi. 💖"
)

def stars_kb(target_chat):
    kb = InlineKeyboardBuilder()
    for n in config.STARS_PACKS:
        kb.button(
            text=f"⭐ {n}  (~{fmt(n * config.STAR_SOM)} so'm)",
            callback_data=f"sp:{target_chat}:{n}",
        )
    kb.adjust(2)
    return kb.as_markup()

@router.callback_query(F.data.startswith("sp:"))
async def cb_stars_pick(cb: CallbackQuery, bot: Bot):
    try:
        _, chat_s, stars_s = cb.data.split(":")
        target, stars = int(chat_s), int(stars_s)
    except ValueError:
        return await cb.answer()
    if stars not in config.STARS_PACKS:
        return await cb.answer("Noto'g'ri summa.", show_alert=True)
    if not db("SELECT 1 FROM groups WHERE chat_id=?", (target,)).fetchone():
        return await cb.answer("Bu guruh topilmadi. Donatni guruhdagi /donat orqali boshlang.", show_alert=True)
    coins = stars * config.STAR_SOM // config.COIN_PER_SOM
    await bot.send_invoice(
        chat_id=cb.from_user.id,
        title="💖 Bot uchun donat",
        description=f"{stars} ⭐ donat. Evaziga {coins} 🪙 olasiz.",
        payload=f"stars:{target}",
        currency="XTR",
        prices=[LabeledPrice(label="Donat", amount=stars)],
    )
    await cb.answer()

@router.pre_checkout_query()
async def on_pre_checkout(q: PreCheckoutQuery):
    await q.answer(ok=True)

@router.message(F.successful_payment)
async def on_stars_paid(m: Message, bot: Bot):
    sp = m.successful_payment
    if sp.currency != "XTR" or not sp.invoice_payload.startswith("stars:"):
        return
    try:
        target = int(sp.invoice_payload.split(":", 1)[1])
    except ValueError:
        return
    if db("SELECT 1 FROM donations WHERE charge_id=?", (sp.telegram_payment_charge_id,)).fetchone():
        return
    stars = sp.total_amount
    amount = stars * config.STAR_SOM
    coins = amount // config.COIN_PER_SOM
    ensure_user(target, m.from_user)
    db(
        "INSERT INTO donations(chat_id,user_id,amount,ts,method,charge_id) VALUES(?,?,?,?,?,?)",
        (target, m.from_user.id, amount, int(time.time()), "stars", sp.telegram_payment_charge_id),
    )
    add_coins(target, m.from_user.id, coins)
    name = f"{vip(target, m.from_user.id)}{html.escape(m.from_user.full_name)}"
    await m.answer(f"✅ Rahmat! {stars} ⭐ qabul qilindi. Sizga {coins} 🪙 berildi. 💖")
    try:
        await bot.send_message(
            target,
            f"🎉 <b>Rahmat, {name}!</b>\n"
            f"Siz {stars} ⭐ donat qildingiz va {coins} 🪙 oldingiz.\n"
            "Siz tufayli bot yashaydi! 💖",
        )
    except Exception:
        pass
    if config.ADMIN_ID:
        try:
            await bot.send_message(
                config.ADMIN_ID,
                f"⭐ Yangi Stars donat: <b>{stars}</b> ⭐ ({html.escape(m.from_user.full_name)}, "
                f"<code>{m.from_user.id}</code>)",
            )
        except Exception:
            pass

# ------------------------------------------------------------ CHEK ORQALI
@router.message(F.photo, F.chat.type == "private")
async def on_receipt(m: Message, bot: Bot):
    uid = m.from_user.id
    
    # 1. Paket uchun chek yuborilayotganini tekshiramiz
    pack_info = admin_state.get(f"pack_{uid}")
    if pack_info and time.time() - pack_info.get("ts", 0) > 3600:  # 1 soatdan eski holat
        admin_state.pop(f"pack_{uid}", None)
        pack_info = None
    
    if pack_info:
        if not config.ADMIN_ID:
            return await m.answer("Bot hali sozlanmagan (ADMIN_ID yo'q).")
        file_id = m.photo[-1].file_id
        promo_text = "\n\n🎁 <b>DIQQAT: Promokod yuborishingiz kerak!</b>"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Paketni tasdiqlash", callback_data=f"adm_pack_ok:{uid}:{pack_info.get('code')}")]
        ])
        
        await bot.send_photo(
            config.ADMIN_ID,
            file_id,
            caption=(
                f"🧾 <b>Yangi paket cheki!</b>\n"
                f"👤 Foydalanuvchi: <b>{html.escape(m.from_user.full_name)}</b>\n"
                f"🆔 ID: <code>{uid}</code>\n"
                f"📦 Paket: <b>{pack_info.get('code', 'Noma`lum')}</b>" + promo_text
            ),
            reply_markup=kb
        )
        await m.answer("✅ Chek adminga yuborildi. Tez orada tasdiqlanadi!")
        admin_state.pop(f"pack_{uid}", None)
        return

    # 2. Oddiy guruh donati uchun chek
    chat_id = pending.get(uid)
    if not chat_id:
        raise SkipHandler  # donat boshlanmagan: tasodifiy rasmlarga javob bermaymiz
    
    found = re.search(r"\d[\d \u00a0.,]*", m.caption or "")
    digits = re.sub(r"\D", "", found.group()) if found else ""
    if not digits or not (0 < int(digits) <= config.MAX_RECEIPT):
        return await m.answer(
            "❗ Rasm izohiga to'lagan summani yozib, qayta yuboring. Masalan: <code>20000</code>\n"
            f"(eng ko'pi {fmt(config.MAX_RECEIPT)} so'm)"
        )
    if not config.ADMIN_ID:
        return await m.answer("Bot hali sozlanmagan (ADMIN_ID yo'q).")
    amount = int(digits)
    ensure_user(chat_id, m.from_user)
    file_id = m.photo[-1].file_id
    rid = db(
        "INSERT INTO receipts(chat_id,user_id,name,amount,file_id) VALUES(?,?,?,?,?)",
        (chat_id, uid, m.from_user.full_name, amount, file_id),
    ).lastrowid
    try:
        group = (await bot.get_chat(chat_id)).title
    except Exception:
        group = str(chat_id)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"rc_ok:{rid}"),
                InlineKeyboardButton(text="❌ Rad etish", callback_data=f"rc_no:{rid}"),
            ]
        ]
    )
    await bot.send_photo(
        config.ADMIN_ID,
        file_id,
        caption=(
            f"🧾 <b>Yangi chek #{rid}</b>\n"
            f"👤 {html.escape(m.from_user.full_name)} (<code>{uid}</code>)\n"
            f"👥 Guruh: {html.escape(str(group))}\n"
            f"💰 Summa: <b>{fmt(amount)}</b> so'm"
        ),
        reply_markup=kb,
    )
    pending.pop(uid, None)
    await m.answer("✅ Chek yuborildi. Admin tasdiqlashini kuting.")

@router.callback_query(F.data.startswith(("rc_ok:", "rc_no:")))
async def cb_receipt(cb: CallbackQuery, bot: Bot):
    if cb.from_user.id != config.ADMIN_ID:
        return await cb.answer("Faqat admin tasdiqlay oladi.", show_alert=True)
    action, rid = cb.data.split(":")
    r = db("SELECT * FROM receipts WHERE id=?", (int(rid),)).fetchone()
    if not r or r["status"] != "pending":
        return await cb.answer("Bu chek allaqachon ko'rib chiqilgan.", show_alert=True)

    if action == "rc_ok":
        db("UPDATE receipts SET status='approved' WHERE id=?", (r["id"],))
        db(
            "INSERT INTO donations(chat_id,user_id,amount,ts,method) VALUES(?,?,?,?,?)",
            (r["chat_id"], r["user_id"], r["amount"], int(time.time()), "chek"),
        )
        coins = r["amount"] // config.COIN_PER_SOM
        add_coins(r["chat_id"], r["user_id"], coins)
        name = f"{vip(r['chat_id'], r['user_id'])}{html.escape(r['name'])}"
        try:
            await bot.send_message(
                r["chat_id"],
                f"🎉 <b>Rahmat, {name}!</b>\n"
                f"Siz {fmt(r['amount'])} so'm donat qildingiz va {coins} 🪙 oldingiz.\n"
                "Siz tufayli bot yashaydi! 💖",
            )
        except Exception:
            pass
        verdict = "✅ Tasdiqlandi"
    else:
        db("UPDATE receipts SET status='rejected' WHERE id=?", (r["id"],))
        try:
            await bot.send_message(
                r["user_id"], "❌ Chekingiz tasdiqlanmadi. Muammo bo'lsa, admin bilan bog'laning."
            )
        except Exception:
            pass
        verdict = "❌ Rad etildi"

    await cb.message.edit_caption(
        caption=f"{cb.message.html_text}\n\n<b>{verdict}</b>", reply_markup=None
    )
    await cb.answer(verdict)

@router.message(Command("donatchilar"))
async def cmd_donors(m: Message):
    rows = db(
        "SELECT d.user_id, u.name, SUM(d.amount) s FROM donations d "
        "JOIN users u ON u.chat_id=d.chat_id AND u.user_id=d.user_id "
        "WHERE d.chat_id=? GROUP BY d.user_id ORDER BY s DESC LIMIT 10",
        (m.chat.id,),
    ).fetchall()
    if not rows:
        return await m.answer("Hali donat yo'q. Birinchi bo'ling! /donat 💖")
    lines = ["💖 <b>Eng saxiy donatchilar</b>\n"]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. {vip(m.chat.id, r['user_id'])}{html.escape(r['name'])} — {fmt(r['s'])} so'm")
    await m.answer("\n".join(lines))