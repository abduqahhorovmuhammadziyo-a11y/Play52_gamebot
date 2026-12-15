"""💎 Premium: odam premiumi va guruh premiumi (faqat ⭐ Telegram Stars bilan sotiladi).

Odam:   /premium, /unvon, /mafiabolmayman
Guruh:  /guruhpremium, va (guruh adminlari uchun) /kunlikvaqt /kunlikmatn /salom /captcha
        /savolqosh /savollar /savolochir /hisobot
Bot egasi: /premiumber <user_id> [kun], /gpremiumber <chat_id> [kun]  (kun=0 — premiumni o'chiradi)

To'lov ikki xil: «30 kunga bir martalik» (har safar qayta to'laysiz) va «har oy avtomatik obuna»
(Telegram har 30 kunda o'zi yechadi; bekor qilish — Telegram sozlamalarida).
"""
from errlog import swallow
import asyncio
import html
import logging
import random
import time

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    ChatPermissions,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
)

import config
from database import db, ensure_user
from extras import (
    add_group_premium,
    add_premium,
    cap_add,
    cap_del,
    cap_expired,
    cap_get,
    clean_title,
    cq_add,
    cq_del,
    cq_list,
    get_title,
    group_cfg,
    group_until,
    is_group_premium,
    is_premium,
    fmt,
    left_text,
    parse_question,
    premium_until,
    record_payment,
    render_welcome_text,
    report_data,
    set_group_field,
    set_title,
    toggle_no_mafia,
    top_hours,
    wants_no_mafia,
)
from handlers.moderation import FULL_PERMS, default_perms
from utils import delete_later, is_admin, spawn

router = Router()
GROUPS = {"group", "supergroup"}
SUB_SECONDS = 30 * 24 * 60 * 60  # Telegram obunalari uchun faqat shu qiymat ruxsat etiladi


# ================================================================ TAKLIF MATNLARI
def user_offer_text(uid):
    st = (
        f"✅ Premium faol: <b>{left_text(premium_until(uid))}</b>\n\n"
        if is_premium(uid)
        else ""
    )
    return (
        f"💎 <b>Premium</b> — {config.PREMIUM_USER_STARS} ⭐ / 30 kun\n\n{st}"
        "Nimalar beradi:\n"
        "• 💎 belgi va o'zingiz tanlagan unvon (<code>/unvon matn</code>)\n"
        f"• Kunlik bonus +{config.PREMIUM_BONUS_PCT}%\n"
        f"• Zar/dart/slot limiti {config.DICE_DAILY_LIMIT} o'rniga {config.PREMIUM_DICE_LIMIT}\n"
        "• Maxsus profil kartochkasi va to'liq o'yin statistikasi\n"
        "• /hamma va /adminlar da kutish (cooldown) yo'q\n"
        "• Stavkasiz mafia o'yinlarida «mafia bo'lmayman» (/mafiabolmayman)\n\n"
        "Premium coin bermaydi va o'yinda kuchli ustunlik bermaydi — faqat ko'rinish va qulaylik. "
        "U faqat ⭐ Stars bilan sotiladi, coinga emas."
    )


def group_offer_text(chat_id, title):
    st = (
        f"✅ Guruh premiumi faol: <b>{left_text(group_until(chat_id))}</b>\n\n"
        if is_group_premium(chat_id)
        else ""
    )
    return (
        f"💎 <b>Guruh premiumi</b> — {config.PREMIUM_GROUP_STARS} ⭐ / 30 kun\n"
        f"👥 Guruh: <b>{html.escape(title or str(chat_id))}</b>\n\n{st}"
        "Nimalar beradi:\n"
        "• Kunlik g'olibni e'lon qilish vaqti va matni\n"
        "• Salomlashuv xabari va captcha (yangi a'zo robot emasligini tekshirish)\n"
        "• Guruhning o'z viktorina savollari\n"
        "• Kengaytirilgan statistika: eng faol soatlar, haftalik/oylik hisobot rasmi\n"
        "• Bot reklamalari bu guruhga yuborilmaydi\n\n"
        "To'lovni guruhning istalgan a'zosi qila oladi. Faqat ⭐ Stars bilan.\n\n"
        f"👑 Yana ko'proq: <b>Pro</b> ({config.PRO_GROUP_STARS} ⭐) — turnir, lotereya, taklif tizimi, global reyting: /guruhpro\n"
        f"🎁 Sinab ko'rish: /sinov ({config.TRIAL_DAYS} kun bepul, bir marta)"
    )


def buy_kb(kind, target, sub_url=None):
    price = config.PREMIUM_USER_STARS if kind == "u" else config.PREMIUM_GROUP_STARS
    rows = [[InlineKeyboardButton(text=f"⭐ {price} — 30 kunga (bir martalik)", callback_data=f"pb:{kind}:{target}")]]
    if sub_url:
        rows.append([InlineKeyboardButton(text=f"🔁 {price} ⭐ / oy — avtomatik obuna", url=sub_url)])
    if config.CARD_NUMBER:
        som = config.PREMIUM_USER_SOM if kind == "u" else config.PREMIUM_GROUP_SOM
        rows.append([InlineKeyboardButton(text=f"💳 Karta orqali — {fmt(som)} so'm", callback_data=f"pc:{kind}:{target}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def sub_link(bot: Bot, kind, target):
    """Har oy avtomatik yechiladigan Stars obunasi uchun to'lov havolasi. Bo'lmasa None (tugma ko'rsatilmaydi)."""
    try:
        if kind == "u":
            title, desc = "💎 Premium — obuna", "Har 30 kunda avtomatik yangilanadi. Bekor qilish: Telegram sozlamalari."
            payload, price = f"prem:{target}", config.PREMIUM_USER_STARS
        else:
            title, desc = "💎 Guruh premiumi — obuna", "Har 30 kunda avtomatik yangilanadi. Bekor qilish: Telegram sozlamalari."
            payload, price = f"gprem:{target}", config.PREMIUM_GROUP_STARS
        return await bot.create_invoice_link(
            title=title,
            description=desc,
            payload=payload,
            currency="XTR",
            prices=[LabeledPrice(label="30 kun", amount=price)],
            subscription_period=SUB_SECONDS,
        )
    except Exception:
        logging.warning("Obuna havolasi yaratilmadi (bir martalik to'lov ishlayveradi)", exc_info=True)
        return None


# ================================================================ TAKLIFNI KO'RSATISH
async def send_user_offer(bot: Bot, m: Message):
    """Shaxsiy chatda (yoki /start prem orqali) odam premiumi taklifi."""
    uid = m.from_user.id
    await m.answer(user_offer_text(uid), reply_markup=buy_kb("u", uid, await sub_link(bot, "u", uid)))


async def send_group_offer(bot: Bot, m: Message, chat_id):
    row = db("SELECT title FROM groups WHERE chat_id=?", (chat_id,)).fetchone()
    if not row:
        return await m.answer("Bu guruh topilmadi. Avval botni guruhga qo'shib, guruhda /guruhpremium yozing.")
    await m.answer(
        group_offer_text(chat_id, row["title"]),
        reply_markup=buy_kb("g", chat_id, await sub_link(bot, "g", chat_id)),
    )


@router.message(Command("premium"))
async def cmd_premium(m: Message, bot: Bot):
    if m.chat.type == "private":
        return await send_user_offer(bot, m)
    me = await bot.me()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="💎 Premium olish", url=f"https://t.me/{me.username}?start=prem")]]
    )
    await m.reply(user_offer_text(m.from_user.id), reply_markup=kb)


@router.message(Command("guruhpremium", "gpremium"), F.chat.type.in_(GROUPS))
async def cmd_group_premium(m: Message, bot: Bot):
    me = await bot.me()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💎 Guruh premiumi", url=f"https://t.me/{me.username}?start=gprem{m.chat.id}")]
        ]
    )
    text = group_offer_text(m.chat.id, m.chat.title)
    if is_group_premium(m.chat.id):
        text += (
            "\n\n⚙️ <b>Sozlamalar</b> (adminlar uchun):\n"
            "<code>/kunlikvaqt 21</code> — g'olibni e'lon qilish soati (12-23)\n"
            "<code>/kunlikmatn matn</code> — e'lon matni ({ism}, {ball} ishlatish mumkin)\n"
            "<code>/salom matn</code> — salomlashuv ({ism}, {guruh})\n"
            "<code>/captcha on</code> yoki <code>off</code> — yangi a'zoni tekshirish\n"
            "<code>/savolqosh savol | to'g'ri | xato | xato</code> — o'z savolingiz, /savollar, /savolochir\n"
            "<code>/hisobot</code> yoki <code>/hisobot oy</code> — hisobot rasmi (yakshanba kuni o'zi ham keladi)\n"
            "<code>/kartochka on</code> — rasmli salom, <code>/qoidalar</code>, <code>/kanal</code> — uning tugmalari\n"
            "<code>/tungi 23:00 07:00</code> — tungi rejim (guruh avtomatik yopiladi)"
        )
    await m.reply(text, reply_markup=kb)


# ================================================================ TO'LOV
@router.callback_query(F.data.startswith("pb:"))
async def cb_buy(cb: CallbackQuery, bot: Bot):
    try:
        _, kind, target_s = cb.data.split(":")
        target = int(target_s)
    except ValueError:
        return await cb.answer()
    if kind == "u":
        if target != cb.from_user.id:  # boshqa odamning taklifi: o'zi uchun /premium yozsin
            return await cb.answer("Bu tugma boshqa odam uchun. O'zingiz uchun /premium yozing.", show_alert=True)
        title, price, payload = "💎 Premium — 30 kun", config.PREMIUM_USER_STARS, f"prem:{target}"
        desc = "Premium 30 kunga: 💎 belgi, shaxsiy unvon, +50% bonus va boshqa qulayliklar."
    elif kind == "g":
        if not db("SELECT 1 FROM groups WHERE chat_id=?", (target,)).fetchone():
            return await cb.answer("Guruh topilmadi.", show_alert=True)
        title, price, payload = "💎 Guruh premiumi — 30 kun", config.PREMIUM_GROUP_STARS, f"gprem:{target}"
        desc = "Guruh premiumi 30 kunga: kunlik e'lon sozlamalari, captcha, o'z savollari, hisobotlar."
    else:
        return await cb.answer()
    await bot.send_invoice(
        chat_id=cb.from_user.id,
        title=title,
        description=desc,
        payload=payload,
        currency="XTR",
        prices=[LabeledPrice(label="30 kun", amount=price)],
    )
    await cb.answer()


# ================================================================ KARTA + CHEK
card_pending = {}  # user_id -> (kind, target, vaqt): chek rasmini kutayotgan odamlar
CARD_WAIT = 1800  # soniya


@router.callback_query(F.data.startswith("pc:"))
async def cb_card(cb: CallbackQuery):
    try:
        _, kind, target_s = cb.data.split(":")
        target = int(target_s)
    except ValueError:
        return await cb.answer()
    if not config.CARD_NUMBER:
        return await cb.answer("Karta orqali to'lov hozir o'chiq.", show_alert=True)
    if kind == "u":
        if target != cb.from_user.id:
            return await cb.answer("Bu tugma boshqa odam uchun. O'zingiz uchun /premium yozing.", show_alert=True)
        what, som = "💎 Premium (30 kun)", config.PREMIUM_USER_SOM
    elif kind == "g":
        row = db("SELECT title FROM groups WHERE chat_id=?", (target,)).fetchone()
        if not row:
            return await cb.answer("Guruh topilmadi.", show_alert=True)
        what, som = f"💎 Guruh premiumi (30 kun): {row['title'] or target}", config.PREMIUM_GROUP_SOM
    else:
        return await cb.answer()
    card_pending[cb.from_user.id] = (kind, target, time.time())
    owner = f" ({html.escape(config.CARD_OWNER)})" if config.CARD_OWNER else ""
    await cb.message.answer(
        f"💳 <b>Karta orqali to'lov</b>\n{html.escape(what)}\n\n"
        f"Summa: <b>{fmt(som)}</b> so'm\n"
        f"Karta: <code>{config.CARD_NUMBER}</code>{owner}\n\n"
        "To'lang va <b>chek rasmini shu yerga yuboring</b>. Admin chekni ko'rib, premiumni yoqadi "
        "(odatda tez). Karta orqali to'lov avtomatik yangilanmaydi — keyingi oy chekni yana yuborasiz."
    )
    await cb.answer()


def has_card_pending(m: Message) -> bool:
    p = card_pending.get(m.from_user.id) if m.from_user else None
    return bool(p and time.time() - p[2] < CARD_WAIT)


@router.message(F.photo, F.chat.type == "private", has_card_pending)
async def on_card_receipt(m: Message, bot: Bot):
    uid = m.from_user.id
    kind, target, _ = card_pending[uid]
    if not config.ADMIN_ID:
        return await m.answer("Bot hali sozlanmagan (ADMIN_ID yo'q).")
    waiting = db("SELECT COUNT(*) c FROM premium_receipts WHERE user_id=? AND status='pending'", (uid,)).fetchone()["c"]
    if waiting >= 3:
        return await m.answer("Sizning 3 ta chekingiz hali ko'rib chiqilmagan. Biroz kuting.")
    file_id = m.photo[-1].file_id
    rid = db(
        "INSERT INTO premium_receipts(kind,target,user_id,name,file_id,ts) VALUES(?,?,?,?,?,?)",
        (kind, target, uid, m.from_user.full_name, file_id, int(time.time())),
    ).lastrowid
    card_pending.pop(uid, None)
    if kind == "u":
        what, som = "👤 Odam premiumi", config.PREMIUM_USER_SOM
    else:
        row = db("SELECT title FROM groups WHERE chat_id=?", (target,)).fetchone()
        what, som = f"👥 Guruh premiumi: {html.escape((row['title'] if row else '') or str(target))}", config.PREMIUM_GROUP_SOM
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ 30 kun", callback_data=f"pr_ok:{rid}:1"),
                InlineKeyboardButton(text="✅ 60 kun", callback_data=f"pr_ok:{rid}:2"),
                InlineKeyboardButton(text="✅ 90 kun", callback_data=f"pr_ok:{rid}:3"),
            ],
            [InlineKeyboardButton(text="❌ Rad etish", callback_data=f"pr_no:{rid}")],
        ]
    )
    await bot.send_photo(
        config.ADMIN_ID,
        file_id,
        caption=(
            f"💎 <b>Premium cheki #{rid}</b>\n{what}\n"
            f"👤 {html.escape(m.from_user.full_name)} (<code>{uid}</code>)\n"
            f"💰 1 oy narxi: <b>{fmt(som)}</b> so'm\n"
            "Chekdagi summaga qarab oy sonini tanlang."
        ),
        reply_markup=kb,
    )
    await m.answer("✅ Chek yuborildi. Admin tasdiqlashini kuting.")


@router.callback_query(F.data.startswith(("pr_ok:", "pr_no:")))
async def cb_card_review(cb: CallbackQuery, bot: Bot):
    if cb.from_user.id != config.ADMIN_ID:
        return await cb.answer("Faqat bot egasi tasdiqlay oladi.", show_alert=True)
    parts = cb.data.split(":")
    try:
        rid = int(parts[1])
        months = int(parts[2]) if parts[0] == "pr_ok" else 0
    except (ValueError, IndexError):
        return await cb.answer()
    new_status = "approved" if months else "rejected"
    cur = db("UPDATE premium_receipts SET status=? WHERE id=? AND status='pending'", (new_status, rid))
    if cur.rowcount == 0:
        return await cb.answer("Bu chek allaqachon ko'rib chiqilgan.", show_alert=True)
    r = db("SELECT * FROM premium_receipts WHERE id=?", (rid,)).fetchone()
    if months:
        days = config.PREMIUM_DAYS * months
        record_payment(f"card:{rid}", "gprem" if r["kind"] == "g" else "prem", r["target"], r["user_id"], 0)
        if r["kind"] == "u":
            until = add_premium(r["target"], days)
            text = f"✅ Premium faollashdi! 💎 {left_text(until).capitalize()}.\nUnvon: /unvon matn"
        else:
            until = add_group_premium(r["target"], days)
            text = f"✅ Guruh premiumi faollashdi! 💎 {left_text(until).capitalize()}."
            try:
                await bot.send_message(
                    r["target"], f"💎 <b>Guruh premiumi faollashdi!</b>\n{left_text(until).capitalize()}.\nSozlamalar: /guruhpremium"
                )
            except Exception:
                swallow()
        verdict = f"✅ Tasdiqlandi: {months * config.PREMIUM_DAYS} kun"
    else:
        text = "❌ Chekingiz tasdiqlanmadi. Muammo bo'lsa, admin bilan bog'laning."
        verdict = "❌ Rad etildi"
    try:
        await bot.send_message(r["user_id"], text)
    except Exception:
        swallow()
    try:
        await cb.message.edit_caption(caption=f"{cb.message.html_text}\n\n<b>{verdict}</b>", reply_markup=None)
    except Exception:
        swallow()
    await cb.answer(verdict)


def is_premium_payment(m: Message) -> bool:
    sp = m.successful_payment
    return bool(sp and sp.currency == "XTR" and sp.invoice_payload.startswith(("prem:", "gprem:")))


@router.message(is_premium_payment)
async def on_premium_paid(m: Message, bot: Bot):
    sp = m.successful_payment
    kind, _, target_s = sp.invoice_payload.partition(":")
    try:
        target = int(target_s)
    except ValueError:
        return
    recurring = bool(getattr(sp, "is_recurring", False))
    if not record_payment(sp.telegram_payment_charge_id, kind, target, m.from_user.id, sp.total_amount, recurring):
        return  # shu to'lov allaqachon hisoblangan
    renew = recurring and not getattr(sp, "is_first_recurring", False)
    if kind == "prem":
        until = add_premium(target, config.PREMIUM_DAYS)
        who = "Premium obunangiz yangilandi" if renew else "Premium faollashdi"
        await m.answer(f"✅ {who}! 💎\n{left_text(until).capitalize()}.\nUnvon qo'yish: /unvon matn")
    else:
        until = add_group_premium(target, config.PREMIUM_DAYS)
        await m.answer(f"✅ Guruh premiumi {'yangilandi' if renew else 'faollashdi'}! 💎\n{left_text(until).capitalize()}.")
        try:
            await bot.send_message(
                target,
                f"💎 <b>Guruh premiumi {'yangilandi' if renew else 'faollashdi'}!</b>\n"
                f"{html.escape(m.from_user.full_name)} rahmat! {left_text(until).capitalize()}.\n"
                "Sozlamalar: /guruhpremium",
            )
        except Exception:
            swallow()
    if config.ADMIN_ID:
        try:
            await bot.send_message(
                config.ADMIN_ID,
                f"💎 Yangi premium to'lov: <b>{sp.total_amount}</b> ⭐ "
                f"({'guruh' if kind == 'gprem' else 'odam'} <code>{target}</code>, "
                f"{html.escape(m.from_user.full_name)}{', obuna' if recurring else ''})",
            )
        except Exception:
            swallow()


# ================================================================ BOT EGASI: qo'lda berish
@router.message(Command("premiumber", "gpremiumber"))
async def cmd_grant(m: Message, command: CommandObject):
    if not m.from_user or m.from_user.id != config.ADMIN_ID:
        return
    parts = (command.args or "").split()
    if not parts or not parts[0].lstrip("-").isdigit():
        return await m.reply(
            "Foydalanish:\n<code>/premiumber USER_ID [kun]</code>\n<code>/gpremiumber CHAT_ID [kun]</code>\n"
            "kun=0 — premiumni o'chiradi (standart: 30)."
        )
    target = int(parts[0])
    days = int(parts[1]) if len(parts) > 1 and parts[1].lstrip("-").isdigit() else config.PREMIUM_DAYS
    if command.command == "premiumber":
        until = add_premium(target, days)
    else:
        until = add_group_premium(target, days)
    await m.reply("✅ Premium o'chirildi." if days <= 0 else f"✅ Berildi: {left_text(until)}.")


# ================================================================ ODAM: unvon, mafia
@router.message(Command("unvon"))
async def cmd_title(m: Message, command: CommandObject):
    uid = m.from_user.id
    if not is_premium(uid):
        return await m.reply("💎 Shaxsiy unvon — premium imkoniyati. Batafsil: /premium")
    arg = (command.args or "").strip()
    if not arg:
        cur = get_title(uid)
        return await m.reply(
            (f"Hozirgi unvoningiz: <b>{html.escape(cur)}</b>\n" if cur else "Unvoningiz yo'q.\n")
            + f"O'zgartirish: <code>/unvon Kino ustasi</code> (eng ko'pi {config.PREMIUM_TITLE_MAX} belgi). "
            "O'chirish: <code>/unvon o'chir</code>"
        )
    if arg.lower() in ("o'chir", "ochir", "o'chirish", "off"):
        set_title(uid, "")
        return await m.reply("🗑 Unvon olib tashlandi.")
    ok, res = clean_title(arg)
    if not ok:
        return await m.reply(f"❌ {res}")
    set_title(uid, res)
    await m.reply(f"✅ Unvon qo'yildi: 💎 {html.escape(res)}")


@router.message(Command("mafiabolmayman"))
async def cmd_no_mafia(m: Message):
    uid = m.from_user.id
    if not is_premium(uid):
        return await m.reply("💎 Bu — premium imkoniyati. Batafsil: /premium")
    on = toggle_no_mafia(uid)
    await m.reply(
        "🎭 Endi <b>stavkasiz</b> mafia o'yinlarida mafia roli tushmaydi (komissar/doktor kabi kuchli rollar ham berilmaydi)."
        "\nStavkali o'yinlarda hamma uchun teng. O'chirish: yana /mafiabolmayman."
        if on
        else "🎭 Qayta oddiy tartib: mafia roli ham tushishi mumkin."
    )


# ================================================================ GURUH SOZLAMALARI
async def _admin_premium_guard(m: Message, bot: Bot):
    """Guruh adminimi va guruh premiummi tekshiradi. Bo'lmasa javob yozadi va False qaytaradi."""
    anonymous_admin = bool(m.sender_chat and m.sender_chat.id == m.chat.id)  # anonim admin
    if not anonymous_admin and (not m.from_user or not await is_admin(bot, m.chat.id, m.from_user.id)):
        await m.reply("⛔ Bu buyruq faqat guruh adminlari uchun.")
        return False
    if not is_group_premium(m.chat.id):
        from v3 import upsell_text  # «sotuv lahzasi»: nima ochilishini qisqa ko'rsatadi

        await m.reply(upsell_text(m.chat.id, m.text or ""))
        return False
    return True


@router.message(Command("kunlikvaqt"), F.chat.type.in_(GROUPS))
async def cmd_daily_hour(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    arg = (command.args or "").strip().split(":")[0]
    lo, hi = config.GROUP_DAILY_HOUR_MIN, config.GROUP_DAILY_HOUR_MAX
    if arg == "0":  # standartga qaytarish
        set_group_field(m.chat.id, "daily_hour", None)
        return await m.reply(f"✅ E'lon vaqti standartga qaytdi: {config.DAILY_HOUR:02d}:00.")
    if not arg.isdigit() or not lo <= int(arg) <= hi:
        cur = group_cfg(m.chat.id)["daily_hour"]
        cur = config.DAILY_HOUR if cur is None else cur
        return await m.reply(
            f"Hozirgi e'lon vaqti: <b>{cur:02d}:00</b>\n"
            f"O'zgartirish: <code>/kunlikvaqt 21</code> ({lo} dan {hi} gacha). Standart holatga: <code>/kunlikvaqt 0</code>"
        )
    set_group_field(m.chat.id, "daily_hour", int(arg))
    await m.reply(
        f"✅ Kunning eng faoli har kuni soat <b>{int(arg):02d}:00</b> da e'lon qilinadi.\n"
        "Shu soatdan keyingi faollik ertangi kunga hisoblanadi."
    )


@router.message(Command("kunlikmatn"), F.chat.type.in_(GROUPS))
async def cmd_daily_text(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    arg = (command.args or "").strip()
    if not arg:
        cur = group_cfg(m.chat.id)["daily_text"]
        return await m.reply(
            "Kunlik e'lon matni: " + (f"\n<code>{html.escape(cur)}</code>\n" if cur else "standart.\n")
            + "O'zgartirish: <code>/kunlikmatn Bugungi yulduz {ism}! ({ball} ball) 🎉</code>\n"
            "{ism} — g'olib, {ball} — uning bali. O'chirish: <code>/kunlikmatn o'chir</code>"
        )
    if arg.lower() in ("o'chir", "ochir", "off"):
        set_group_field(m.chat.id, "daily_text", "")
        return await m.reply("✅ Standart matn qaytarildi.")
    if len(arg) > 500:
        return await m.reply("❌ Matn 500 belgidan oshmasin.")
    set_group_field(m.chat.id, "daily_text", arg)
    await m.reply("✅ Saqlandi. Sinab ko'rish: /kunlik")


@router.message(Command("salom"), F.chat.type.in_(GROUPS))
async def cmd_welcome_text(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    arg = (command.args or "").strip()
    if not arg:
        cur = group_cfg(m.chat.id)["welcome_text"]
        return await m.reply(
            "Salomlashuv matni: " + (f"\n<code>{html.escape(cur)}</code>\n" if cur else "standart.\n")
            + "O'zgartirish: <code>/salom Xush kelibsiz, {ism}! {guruh} oilasiga 🤗</code>\n"
            "O'chirish: <code>/salom o'chir</code>"
        )
    if arg.lower() in ("o'chir", "ochir", "off"):
        set_group_field(m.chat.id, "welcome_text", "")
        return await m.reply("✅ Standart salomlashuv qaytarildi.")
    if len(arg) > 500:
        return await m.reply("❌ Matn 500 belgidan oshmasin.")
    set_group_field(m.chat.id, "welcome_text", arg)
    await m.reply("✅ Saqlandi. Keyingi yangi a'zo shu matn bilan kutib olinadi.")


@router.message(Command("captcha"), F.chat.type.in_(GROUPS))
async def cmd_captcha(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    arg = (command.args or "").strip().lower()
    if arg in ("on", "yoq", "yoqish"):
        set_group_field(m.chat.id, "captcha_on", 1)
        return await m.reply(
            "✅ Captcha yoqildi. Yangi a'zo avval tugmani bosishi kerak, "
            f"{config.CAPTCHA_TIMEOUT} soniyada bosmasa guruhdan chiqariladi.\n"
            "⚠️ Bot adminlar ro'yxatida bo'lishi va «A'zolarni cheklash» huquqiga ega bo'lishi shart."
        )
    if arg in ("off", "ochir", "o'chir"):
        set_group_field(m.chat.id, "captcha_on", 0)
        return await m.reply("✅ Captcha o'chirildi.")
    state = "yoqilgan" if group_cfg(m.chat.id)["captcha_on"] else "o'chiq"
    await m.reply(f"Captcha hozir: <b>{state}</b>\n<code>/captcha on</code> yoki <code>/captcha off</code>")


# ---- guruhning o'z viktorina savollari
@router.message(Command("savolqosh"), F.chat.type.in_(GROUPS))
async def cmd_add_question(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    res = parse_question(command.args)
    if isinstance(res, str):
        return await m.reply(
            f"❌ {res}\nMisol:\n<code>/savolqosh Eng baland tog' qaysi? | Everest | K2 | Elbrus</code>"
        )
    q, right, wrong = res
    qid = cq_add(m.chat.id, q, right, wrong)
    if qid is None:
        return await m.reply(f"❌ Eng ko'pi {config.GROUP_PREMIUM_QUIZ_MAX} ta savol qo'shish mumkin. /savolochir bilan eskisini o'chiring.")
    await m.reply(f"✅ Savol #{qid} qo'shildi. U /viktorina da tez-tez chiqadi.")


@router.message(Command("savollar"), F.chat.type.in_(GROUPS))
async def cmd_list_questions(m: Message, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    rows = cq_list(m.chat.id)
    if not rows:
        return await m.reply("Hali o'z savolingiz yo'q. Qo'shish: /savolqosh")
    lines = [f"📚 <b>Guruh savollari</b> ({len(rows)}/{config.GROUP_PREMIUM_QUIZ_MAX})\n"]
    for r in rows[:40]:
        lines.append(f"#{r['id']} — {html.escape(r['q'][:70])} → <i>{html.escape(r['ans'][:30])}</i>")
    lines.append("\nO'chirish: <code>/savolochir ID</code>")
    await m.reply("\n".join(lines))


@router.message(Command("savolochir"), F.chat.type.in_(GROUPS))
async def cmd_del_question(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    arg = (command.args or "").strip().lstrip("#")
    if not arg.isdigit():
        return await m.reply("Foydalanish: <code>/savolochir ID</code> (raqamni /savollar da ko'rasiz)")
    await m.reply("🗑 O'chirildi." if cq_del(m.chat.id, int(arg)) else "Bunday savol topilmadi.")


# ---- hisobot (rasm)
@router.message(Command("hisobot"), F.chat.type.in_(GROUPS))
async def cmd_report(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    month = (command.args or "").strip().lower() in ("oy", "oylik", "month", "30")
    days = 30 if month else 7
    data = report_data(m.chat.id, days)
    title = f"{m.chat.title or 'Guruh'} — {'oylik' if month else 'haftalik'} hisobot"
    hrs = top_hours(data["hours"])
    caption = (
        f"📊 <b>{'Oylik' if month else 'Haftalik'} hisobot</b>\n"
        f"✉️ Xabarlar: <b>{data['total']}</b> • 👥 Faol odamlar: <b>{data['active']}</b>"
        + (f"\n🕒 Eng faol soatlar: <b>{', '.join(f'{h:02d}:00' for h in hrs)}</b>" if hrs else "")
    )
    try:
        from report import render_report

        png = await asyncio.to_thread(render_report, title, data)
        await m.reply_photo(BufferedInputFile(png, filename="hisobot.png"), caption=caption)
    except Exception:
        logging.exception("Hisobot rasmi chizilmadi, matn yuboriladi")
        await m.reply(caption + "\n\n(Rasm uchun: <code>pip install Pillow</code>)")


# ================================================================ SALOMLASHUV VA CAPTCHA
EMOJIS = ["🍎", "🚗", "🐶", "⚽", "🌙", "🎸", "🍕", "🚀", "🐱", "🌳", "☂️", "🎈"]
NAMES = {
    "🍎": "olma", "🚗": "mashina", "🐶": "it", "⚽": "to'p", "🌙": "oy", "🎸": "gitara",
    "🍕": "pitsa", "🚀": "raketa", "🐱": "mushuk", "🌳": "daraxt", "☂️": "soyabon", "🎈": "sharcha",
}


_warned = {}  # chat_id -> "bot huquqi yo'q" ogohlantirishi oxirgi marta qachon yuborilgani


def default_welcome(name, chat_title):
    return f"👋 Xush kelibsiz, <b>{html.escape(name)}</b>!\nMenyu: /menu"


async def _send_welcome(bot: Bot, chat_id, user, chat_title, cfg):
    if cfg["welcome_text"]:
        text = render_welcome_text(cfg["welcome_text"], user.full_name, chat_title)
    else:
        text = default_welcome(user.full_name, chat_title)
    from card import send_card_welcome  # 🖼 rasmli kartochka (yoqilgan bo'lsa)

    if await send_card_welcome(bot, chat_id, user, chat_title, text):
        return
    sent = await bot.send_message(chat_id, text)
    spawn(delete_later(sent, 300))


async def premium_welcome(bot: Bot, m: Message) -> bool:
    """Yangi a'zolarga premium guruhning salomi/captchasi. True — shu yerda hal bo'ldi (standart salom kerak emas)."""
    chat = m.chat
    if not is_group_premium(chat.id):
        return False
    cfg = group_cfg(chat.id)
    from v3 import card_on

    if not cfg["welcome_text"] and not cfg["captcha_on"] and not card_on(chat.id):
        return False
    for u in m.new_chat_members or []:
        if u.is_bot:
            continue
        ensure_user(chat.id, u)
        if cfg["captcha_on"] and await _start_captcha(bot, chat, u):
            continue
        await _send_welcome(bot, chat.id, u, chat.title, cfg)
    return True


async def _start_captcha(bot: Bot, chat, user) -> bool:
    """Yangi a'zoni jim qiladi va tugmali savol yuboradi. Bot huquqi yo'q bo'lsa False (captcha o'tkazib yuboriladi)."""
    if await is_admin(bot, chat.id, user.id):  # adminlar va bot egasi captchadan o'tmaydi
        return False
    try:
        await bot.restrict_chat_member(chat.id, user.id, ChatPermissions(can_send_messages=False))
    except Exception:
        logging.warning("Captcha: %s guruhida a'zoni cheklab bo'lmadi", chat.id)
        if time.time() - _warned.get(chat.id, 0) > 3600:  # ogohlantirish soatiga bir martadan ko'p emas
            _warned[chat.id] = time.time()
            try:
                await bot.send_message(
                    chat.id,
                    "⚠️ Captcha ishlashi uchun botni admin qiling va «A'zolarni cheklash» huquqini bering.",
                )
            except Exception:
                swallow()
        return False
    options = random.sample(EMOJIS, 4)
    answer = random.choice(options)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=e, callback_data=f"cp:{user.id}:{e}") for e in options]
        ]
    )
    try:
        sent = await bot.send_message(
            chat.id,
            f"🤖 <b>{html.escape(user.full_name)}</b>, robot emasligingizni tasdiqlang:\n"
            f"👉 <b>{NAMES[answer]}</b> tugmasini bosing ({config.CAPTCHA_TIMEOUT} soniya).",
            reply_markup=kb,
        )
    except Exception:
        await _release(bot, chat.id, user.id)
        return False
    cap_add(chat.id, user.id, int(time.time()) + config.CAPTCHA_TIMEOUT, sent.message_id, answer)
    spawn(_captcha_timeout(bot, chat.id, user.id))
    return True


async def _release(bot: Bot, chat_id, uid):
    try:
        await bot.restrict_chat_member(chat_id, uid, await default_perms(bot, chat_id))
    except Exception:
        try:
            await bot.restrict_chat_member(chat_id, uid, FULL_PERMS)
        except Exception:
            swallow()


@router.callback_query(F.data.startswith("cp:"))
async def cb_captcha(cb: CallbackQuery, bot: Bot):
    try:
        _, uid_s, emoji = cb.data.split(":", 2)
        uid = int(uid_s)
    except ValueError:
        return await cb.answer()
    if cb.from_user.id != uid:
        return await cb.answer("Bu tugma siz uchun emas.", show_alert=True)
    chat = cb.message.chat
    row = cap_get(chat.id, uid)
    if not row:
        return await cb.answer("Vaqt tugagan yoki allaqachon tasdiqlangansiz.", show_alert=True)
    if emoji != row["ans"]:
        return await cb.answer(f"❌ Noto'g'ri. «{NAMES.get(row['ans'], row['ans'])}» tugmasini bosing.", show_alert=True)
    cap_del(chat.id, uid)
    await _release(bot, chat.id, uid)
    try:
        await cb.message.delete()
    except Exception:
        swallow()
    await cb.answer("✅ Tasdiqlandi!")
    if is_group_premium(chat.id):
        try:
            await _send_welcome(bot, chat.id, cb.from_user, chat.title, group_cfg(chat.id))
        except Exception:
            swallow()


async def _kick_pending(bot: Bot, chat_id, uid, msg_id):
    """Captchani yechmagan a'zoni guruhdan chiqaradi (ban va darrov unban — qaytib kira oladi)."""
    if not cap_del(chat_id, uid):
        return  # allaqachon tasdiqlangan
    try:
        await bot.ban_chat_member(chat_id, uid)
        await bot.unban_chat_member(chat_id, uid, only_if_banned=True)
    except Exception:
        await _release(bot, chat_id, uid)  # chiqarib bo'lmasa, hech bo'lmasa jim qoldirmaymiz
    try:
        await bot.delete_message(chat_id, msg_id)
    except Exception:
        swallow()


async def _captcha_timeout(bot: Bot, chat_id, uid):
    await asyncio.sleep(config.CAPTCHA_TIMEOUT + 2)
    row = cap_get(chat_id, uid)
    if row:
        await _kick_pending(bot, chat_id, uid, row["msg_id"])


async def captcha_sweep(bot: Bot):
    """Bot qayta yongan bo'lsa ham, vaqti o'tgan captchalar tozalanadi (scheduler chaqiradi)."""
    for r in cap_expired():
        await _kick_pending(bot, r["chat_id"], r["user_id"], r["msg_id"])
