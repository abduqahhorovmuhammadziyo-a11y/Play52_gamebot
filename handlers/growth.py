"""📈 Guruh o'sishi va savdo: taklif tizimi, global reyting, tug'ilgan kunlar, 3 kunlik sinov, 👑 Pro daraja."""
from errlog import swallow
import html
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
)

import config
import v3
import v3ui
from database import db, ensure_user
from extras import fmt, left_text, record_payment
from utils import delete_later, is_admin, spawn

router = Router()
GROUPS = {"group", "supergroup"}
SUB_SECONDS = 30 * 24 * 60 * 60


# ================================================================== TAKLIF TIZIMI (v5.py da: /referal, /taklif, /taklifreyting)
@router.chat_member()
async def on_member_update(ev: ChatMemberUpdated):
    """Taklif havolasi orqali kirganlarni yozadi (bot guruhda admin bo'lishi kerak)."""
    if ev.chat.type not in GROUPS:
        return
    if ev.new_chat_member.status != "member" or ev.old_chat_member.status not in ("left", "kicked"):
        return
    link = ev.invite_link.invite_link if ev.invite_link else None
    if link and not ev.new_chat_member.user.is_bot:
        try:
            v3.ref_register(ev.chat.id, link, ev.new_chat_member.user.id)
        except Exception:
            logging.exception("Taklif yozilmadi")


# ================================================================== GLOBAL REYTING
@router.message(Command("guruhlar", "globalreyting"), F.chat.type.in_(GROUPS | {"private"}))
async def cmd_global(m: Message, command: CommandObject, bot: Bot):
    arg = (command.args or "").strip().lower()
    if arg in ("on", "off") and m.chat.type in GROUPS:
        if not await v3ui.admin_guard(m, bot):
            return
        v3.set_group_col(m.chat.id, "global_on", 1 if arg == "on" else 0)
        return await m.reply(
            "🌍 Guruh global reytingga qo'shildi. Ko'rish: /guruhlar" if arg == "on" else "🌍 Guruh global reytingdan chiqarildi."
        )
    await m.reply(v3.global_text(m.chat.id if m.chat.type in GROUPS else None))


# ================================================================== TUG'ILGAN KUNLAR
@router.message(Command("tugilgan"))
async def cmd_birthday(m: Message, command: CommandObject):
    arg = (command.args or "").strip()
    uid = m.from_user.id
    if arg.lower() in ("ochir", "o'chir", "off", "yoq"):
        return await m.reply("🗑 Tug'ilgan kuningiz o'chirildi." if v3.bday_clear(uid) else "Siz tug'ilgan kun kiritmagansiz.")
    p = v3.bday_parse(arg)
    if not p:
        cur = v3.bday_get(uid)
        now = f"\nHozirgi: <b>{cur[0]:02d}.{cur[1]:02d}</b>" if cur else ""
        return await m.reply(
            "🎂 Tug'ilgan kuningizni <b>o'z xohishingiz bilan</b> kiriting: <code>/tugilgan 25.12</code> (kun.oy).\n"
            "Faqat kun va oy saqlanadi; bot guruhda sizni tabriklaydi va sovg'a beradi. "
            f"O'chirish: <code>/tugilgan ochir</code>{now}"
        )
    v3.bday_set(uid, *p)
    await m.reply(f"🎂 Saqlandi: <b>{p[0]:02d}.{p[1]:02d}</b>. Shu kuni sizni guruhda tabriklaymiz! 🎉")


@router.message(Command("tugilganlar"), F.chat.type.in_(GROUPS))
async def cmd_birthdays(m: Message):
    rows = v3.bday_upcoming(m.chat.id)
    if not rows:
        return await m.reply("🎂 Hali hech kim tug'ilgan kunini kiritmagan. Kiritish: /tugilgan 25.12")
    lines = ["🎂 <b>Yaqin tug'ilgan kunlar</b>\n"]
    for days, r in rows:
        when = "bugun! 🎉" if days == 0 else f"{days} kundan keyin"
        lines.append(f"• {html.escape(r['name'] or '—')} — {r['day']:02d}.{r['month']:02d} ({when})")
    await m.reply("\n".join(lines))


# ================================================================== SINOV
@router.message(Command("sinov"), F.chat.type.in_(GROUPS))
async def cmd_trial(m: Message, bot: Bot):
    if not await v3ui.admin_guard(m, bot):
        return
    ok, why = v3.trial_state(m.chat.id)
    if not ok:
        return await m.reply("🎁 " + why + "\nGuruh premiumi: /guruhpremium")
    until = v3.start_trial(m.chat.id)
    await m.reply(
        f"🎁 <b>{config.TRIAL_DAYS} kunlik bepul premium yoqildi!</b> {left_text(until).capitalize()}.\n\n"
        "Sinab ko'ring:\n"
        "• /salom — o'z salomlashuv matningiz, /kartochka on — rasmli salom\n"
        "• /captcha on — robotlardan himoya\n"
        "• /kunlikvaqt, /kunlikmatn — kunlik g'olib e'loni\n"
        "• /savolqosh — guruhning o'z viktorina savollari\n"
        "• /tungi 23:00 07:00 — tungi rejim, /hisobot — hisobot rasmi\n\n"
        "Yoqsa — davom ettirish: /guruhpremium"
    )


# ================================================================== 👑 PRO
def pro_offer_text(chat_id, title):
    st = f"✅ Pro faol: <b>{left_text(v3.pro_until(chat_id))}</b>\n\n" if v3.is_group_pro(chat_id) else ""
    return (
        f"👑 <b>Guruh Pro</b> — {config.PRO_GROUP_STARS} ⭐ / 30 kun\n"
        f"👥 Guruh: <b>{html.escape(title or str(chat_id))}</b>\n\n{st}"
        "Hamma <b>Guruh premiumi</b> imkoniyatlari + qo'shimcha:\n"
        "• 🥊 Haftalik turnir (kirish to'lovi, mukofot fondi) — /turnir\n"
        "• 🎟 Lotereya (coin sarflash, jackpot) — /lotereya\n"
        "• 🤝 Taklif tizimi: har bir a'zoga shaxsiy havola va reyting — /taklif\n"
        "• 🌍 Global reytingda 👑 belgisi bilan ajralib turish — /guruhlar\n\n"
        "To'lovni guruhning istalgan a'zosi qila oladi. Faqat ⭐ Stars bilan."
    )


def pro_kb(chat_id, sub_url=None):
    rows = [[InlineKeyboardButton(text=f"⭐ {config.PRO_GROUP_STARS} — 30 kunga (bir martalik)", callback_data=f"pv:{chat_id}")]]
    if sub_url:
        rows.append([InlineKeyboardButton(text=f"🔁 {config.PRO_GROUP_STARS} ⭐ / oy — avtomatik obuna", url=sub_url)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def pro_sub_link(bot: Bot, chat_id):
    try:
        return await bot.create_invoice_link(
            title="👑 Guruh Pro — obuna",
            description="Har 30 kunda avtomatik yangilanadi. Bekor qilish: Telegram sozlamalari.",
            payload=f"gpro:{chat_id}",
            currency="XTR",
            prices=[LabeledPrice(label="30 kun", amount=config.PRO_GROUP_STARS)],
            subscription_period=SUB_SECONDS,
        )
    except Exception:
        logging.warning("Pro obuna havolasi yaratilmadi (bir martalik to'lov ishlayveradi)", exc_info=True)
        return None


async def send_pro_offer(bot: Bot, m: Message, chat_id):
    row = db("SELECT title FROM groups WHERE chat_id=?", (chat_id,)).fetchone()
    if not row:
        return await m.answer("Bu guruh topilmadi. Guruhda /guruhpro yozing.")
    await m.answer(pro_offer_text(chat_id, row["title"]), reply_markup=pro_kb(chat_id, await pro_sub_link(bot, chat_id)))


@router.message(Command("guruhpro", "pro"), F.chat.type.in_(GROUPS))
async def cmd_pro(m: Message, bot: Bot):
    me = await bot.me()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="👑 Pro olish", url=f"https://t.me/{me.username}?start=gpro{m.chat.id}")]]
    )
    await m.reply(pro_offer_text(m.chat.id, m.chat.title), reply_markup=kb)


@router.callback_query(F.data.startswith("pv:"))
async def cb_pro_buy(cb: CallbackQuery, bot: Bot):
    try:
        target = int(cb.data.split(":")[1])
    except ValueError:
        return await cb.answer()
    if not db("SELECT 1 FROM groups WHERE chat_id=?", (target,)).fetchone():
        return await cb.answer("Guruh topilmadi.", show_alert=True)
    await bot.send_invoice(
        chat_id=cb.from_user.id,
        title="👑 Guruh Pro — 30 kun",
        description="Pro: turnir, lotereya, taklif tizimi, global reyting + hamma premium imkoniyatlar.",
        payload=f"gpro:{target}",
        currency="XTR",
        prices=[LabeledPrice(label="30 kun", amount=config.PRO_GROUP_STARS)],
    )
    await cb.answer()


def is_pro_payment(m: Message) -> bool:
    sp = m.successful_payment
    return bool(sp and sp.currency == "XTR" and sp.invoice_payload.startswith("gpro:"))


@router.message(is_pro_payment)
async def on_pro_paid(m: Message, bot: Bot):
    sp = m.successful_payment
    try:
        target = int(sp.invoice_payload.split(":")[1])
    except ValueError:
        return
    recurring = bool(getattr(sp, "is_recurring", False))
    if not record_payment(sp.telegram_payment_charge_id, "gpro", target, m.from_user.id, sp.total_amount, recurring):
        return  # shu to'lov allaqachon hisoblangan
    until = v3.add_pro(target, config.PREMIUM_DAYS)
    renew = recurring and not getattr(sp, "is_first_recurring", False)
    await m.answer(f"✅ Guruh Pro {'yangilandi' if renew else 'faollashdi'}! 👑\n{left_text(until).capitalize()}.")
    try:
        await bot.send_message(
            target,
            f"👑 <b>Guruh Pro {'yangilandi' if renew else 'faollashdi'}!</b> {html.escape(m.from_user.full_name)} rahmat!\n"
            f"{left_text(until).capitalize()}.\nTurnir: /turnir • Lotereya: /lotereya • Taklif: /taklif",
        )
    except Exception:
        swallow()
    if config.ADMIN_ID:
        try:
            await bot.send_message(
                config.ADMIN_ID,
                f"👑 Yangi Pro to'lov: <b>{sp.total_amount}</b> ⭐ (guruh <code>{target}</code>, "
                f"{html.escape(m.from_user.full_name)}{', obuna' if recurring else ''})",
            )
        except Exception:
            swallow()


@router.message(Command("proberish"))
async def cmd_pro_grant(m: Message, command: CommandObject):
    """/proberish CHAT_ID [kun] — bot egasi qo'lda Pro beradi (kun=0 — o'chiradi)."""
    if m.from_user.id != config.ADMIN_ID:
        return
    a = (command.args or "").split()
    try:
        cid, days = int(a[0]), int(a[1]) if len(a) > 1 else config.PREMIUM_DAYS
    except (IndexError, ValueError):
        return await m.reply("Format: <code>/proberish CHAT_ID [kun]</code>")
    until = v3.add_pro(cid, days)
    await m.reply(f"👑 Pro: {left_text(until) if until else 'o`chirildi'}")


# ================================================================== SALOMLASHUV: «Qoidalar» tugmasi
@router.callback_query(F.data.startswith("bw:"))
async def cb_rules(cb: CallbackQuery):
    try:
        cid = int(cb.data.split(":")[1])
    except ValueError:
        return await cb.answer()
    row = v3.group_row(cid)
    rules = (row["rules_text"] or "").strip() if row else ""
    if not rules:
        return await cb.answer("Qoidalar kiritilmagan.", show_alert=True)
    if len(rules) <= 190:
        return await cb.answer(rules, show_alert=True)
    await cb.answer()
    sent = await cb.message.answer(f"📜 <b>Guruh qoidalari</b>\n\n{html.escape(rules)}")
    spawn(delete_later(sent, 120))
