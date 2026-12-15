"""Bot egasi paneli: statistika va barcha guruhlarga reklama yuborish."""
import asyncio
import html

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from database import db
from extras import active_today, ad_chats, premium_counts
from state import admin_state, known_groups
from utils import fmt
from v3 import panel_extra
from game_addons import get_ad_badge, set_ad_badge

router = Router()


def _clear_ad_state():
    admin_state.pop("mode", None)
    admin_state.pop("ad", None)


def panel_text():
    groups = db("SELECT COUNT(*) c FROM groups").fetchone()["c"]
    users = db("SELECT COUNT(DISTINCT user_id) c FROM users").fetchone()["c"]
    don = db("SELECT COALESCE(SUM(amount),0) s, COUNT(*) c FROM donations").fetchone()
    pend = db("SELECT COUNT(*) c FROM receipts WHERE status='pending'").fetchone()["c"]
    act_users, act_groups = active_today()
    p_users, p_groups, p_stars = premium_counts()
    return (
        "🛠 <b>Admin panel</b>\n\n"
        f"👥 Guruhlar: <b>{groups}</b>\n"
        f"👤 Foydalanuvchilar: <b>{users}</b>\n"
        f"💖 Donatlar: <b>{don['c']}</b> ta, jami <b>{fmt(don['s'])}</b> so'm\n"
        f"🧾 Kutilayotgan cheklar: <b>{pend}</b>\n\n"
        f"📈 <b>Bugun</b>: faol guruhlar <b>{act_groups}</b>, faol odamlar <b>{act_users}</b>\n"
        f"💎 Premium: odam <b>{p_users}</b>, guruh <b>{p_groups}</b> • jami <b>{fmt(p_stars)}</b> ⭐\n"f"🏷 O'yin reklama tugmasi: <b>Reklama. {html.escape(get_ad_badge())}</b>"
        + panel_extra()
    )


def panel_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="📢 Reklama yuborish", callback_data="ad:new")
    kb.button(text="🏷 Reklama tugmasini o'zgartirish (5k+)", callback_data="ad:badge")
    kb.button(text="👥 Guruhlar ro'yxati", callback_data="ad:groups")
    kb.button(text="🔄 Yangilash", callback_data="ad:refresh")
    kb.adjust(1)
    return kb.as_markup()


@router.callback_query(F.data.startswith("ad:"))
async def cb_admin(cb: CallbackQuery, bot: Bot):
    if cb.from_user.id != config.ADMIN_ID:
        return await cb.answer("Faqat bot egasi uchun.", show_alert=True)
    action = cb.data.split(":")[1]

    if action == "refresh":
        _clear_ad_state()
        try:
            await cb.message.edit_text(panel_text(), reply_markup=panel_kb())
        except TelegramBadRequest:
            pass
        return await cb.answer("Yangilandi")

    if action == "groups":
        rows = db("SELECT chat_id, title FROM groups ORDER BY title LIMIT 40").fetchall()
        text = "👥 <b>Guruhlar</b>\n\n" + (
            "\n".join(f"• {html.escape(r['title'] or '—')}" for r in rows) or "Hali yo'q."
        )
        await cb.message.answer(text)
        return await cb.answer()

    if action == "badge":
        admin_state["mode"] = "badge"
        kb = InlineKeyboardBuilder()
        kb.button(text="❌ Bekor qilish", callback_data="ad:cancel")
        await cb.message.answer(
            f"🏷 Hozirgi matn: <b>{html.escape(get_ad_badge())}</b>\nYangi matnni yuboring (masalan: 10k+):",
            reply_markup=kb.as_markup(),
        )
        return await cb.answer()

    if action == "new":
        admin_state["mode"] = "ad"
        kb = InlineKeyboardBuilder()
        kb.button(text="❌ Bekor qilish", callback_data="ad:cancel")
        await cb.message.answer(
            "📢 Reklamani shu yerga yuboring (matn, rasm, video, havola... istalgani).",
            reply_markup=kb.as_markup(),
        )
        return await cb.answer()

    if action == "cancel":
        _clear_ad_state()
        try:
            await cb.message.edit_text("❌ Bekor qilindi.")
        except TelegramBadRequest:
            pass
        return await cb.answer()

    if action == "go":
        ad = admin_state.get("ad")
        if not ad or admin_state.get("mode") != "confirm":
            return await cb.answer("Reklama topilmadi. Qaytadan boshlang.", show_alert=True)
        admin_state["mode"] = None
        await cb.answer()
        chats = ad_chats()  # 💎 premium guruhlarga reklama yuborilmaydi
        await cb.message.edit_text(f"⏳ Yuborilmoqda... 0/{len(chats)}")
        ok = bad = 0
        for i, cid in enumerate(chats, 1):
            try:
                await bot.copy_message(cid, ad[0], ad[1])
                ok += 1
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
                try:
                    await bot.copy_message(cid, ad[0], ad[1])
                    ok += 1
                except Exception:
                    bad += 1
            except TelegramForbiddenError:
                db("DELETE FROM groups WHERE chat_id=?", (cid,))
                known_groups.discard(cid)
                bad += 1
            except TelegramBadRequest as e:
                if "chat not found" in str(e).lower():
                    db("DELETE FROM groups WHERE chat_id=?", (cid,))
                    known_groups.discard(cid)
                bad += 1
            except Exception:
                bad += 1
            await asyncio.sleep(0.1)
            if i % 20 == 0:
                try:
                    await cb.message.edit_text(f"⏳ Yuborilmoqda... {i}/{len(chats)}")
                except TelegramBadRequest:
                    pass
        _clear_ad_state()
        await cb.message.edit_text(
            f"✅ <b>Reklama tarqatildi</b>\n\nYetib bordi: <b>{ok}</b>\nXato: <b>{bad}</b>"
        )


async def ad_mode(m: Message) -> bool:
    return bool(
        m.from_user
        and m.from_user.id == config.ADMIN_ID
        and m.chat.type == "private"
        and admin_state.get("mode") in ("ad", "badge")
        and not (m.text or "").startswith("/")
    )


@router.message(ad_mode)
async def on_ad_message(m: Message):
    if admin_state.get("mode") == "badge":
        val = (m.text or "").strip()
        if not val:
            return await m.reply("Matn yuboring.")
        set_ad_badge(val)
        _clear_ad_state()
        return await m.reply(f"✅ Yangilandi: <b>Reklama. {html.escape(get_ad_badge())}</b>", reply_markup=panel_kb())
    admin_state["mode"] = "confirm"
    admin_state["ad"] = (m.chat.id, m.message_id)
    n = len(ad_chats())
    kb = InlineKeyboardBuilder()
    kb.button(text=f"✅ Yuborish ({n} ta guruh)", callback_data="ad:go")
    kb.button(text="❌ Bekor qilish", callback_data="ad:cancel")
    kb.adjust(1)
    await m.reply(
        f"📢 Shu xabar <b>{n}</b> ta guruhga yuboriladi. Tasdiqlaysizmi?",
        reply_markup=kb.as_markup(),
    )
