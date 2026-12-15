"""Guruh boshqaruvi: .mute .ban .warn .admin ... va /sozlama."""
from errlog import swallow
import html
from datetime import datetime, timedelta, timezone

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, ChatPermissions, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from database import SETTING_KEYS, add_warn, db, get_setting, reset_swear_strikes, reset_warns, save_group
from utils import fmt_dur, has_right, is_admin, parse_duration

router = Router()

FULL_PERMS = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True,
    can_invite_users=True,
)


async def default_perms(bot: Bot, cid):
    """Guruhning odatiy a'zo ruxsatlari (olinmasa — to'liq ruxsat)."""
    try:
        chat = await bot.get_chat(cid)
        if chat.permissions:
            return chat.permissions
    except Exception:
        swallow()
    return FULL_PERMS


@router.message(
    F.text.regexp(r"(?i)^\.(mute|unmute|ban|unban|kick|warn|unwarn|admin|unadmin)\b"),
    F.chat.type.in_({"group", "supergroup"}),
)
async def mod_cmd(m: Message, bot: Bot):
    parts = m.text.strip().split(maxsplit=1)
    cmd = parts[0][1:].lower()
    arg = parts[1] if len(parts) > 1 else ""
    need = "promote" if cmd in ("admin", "unadmin") else "restrict"

    anonymous = bool(m.sender_chat and m.sender_chat.id == m.chat.id)
    if not anonymous and not await has_right(bot, m.chat.id, m.from_user.id, need):
        return await m.reply("⛔ Bu buyruq faqat adminlar uchun.")

    if not m.reply_to_message or not m.reply_to_message.from_user:
        return await m.reply(
            f"↩️ Buyruqni odamning xabariga <b>reply</b> qilib yozing.\nMasalan: <code>.{cmd}"
            f"{' 1h' if cmd == 'mute' else ''}</code>"
        )
    t = m.reply_to_message.from_user
    if t.id == bot.id:
        return
    tname = html.escape(t.full_name)
    cid = m.chat.id

    try:
        if cmd == "mute":
            secs = parse_duration(arg or "1h")
            if secs is None:
                return await m.reply(
                    "❓ Vaqt noto'g'ri. Masalan: <code>.mute 30m</code>, "
                    "<code>.mute 2h</code>, <code>.mute 1d</code>"
                )
            secs = max(30, min(secs, 365 * 86400))
            until = datetime.now(timezone.utc) + timedelta(seconds=secs)
            await bot.restrict_chat_member(
                cid, t.id, ChatPermissions(can_send_messages=False), until_date=until
            )
            await m.reply(f"🔇 <b>{tname}</b> {fmt_dur(secs)}ga ovozsiz qilindi.")
        elif cmd == "unmute":
            await bot.restrict_chat_member(cid, t.id, await default_perms(bot, cid))
            await m.reply(f"🔊 <b>{tname}</b> ovozi qaytarildi.")
        elif cmd == "ban":
            await bot.ban_chat_member(cid, t.id)
            await m.reply(f"🚫 <b>{tname}</b> guruhdan haydaldi (ban).")
        elif cmd == "unban":
            await bot.unban_chat_member(cid, t.id, only_if_banned=True)
            await m.reply(f"✅ <b>{tname}</b> bandan chiqarildi.")
        elif cmd == "kick":
            await bot.ban_chat_member(cid, t.id)
            await bot.unban_chat_member(cid, t.id, only_if_banned=True)
            await m.reply(f"👢 <b>{tname}</b> guruhdan chiqarildi.")
        elif cmd == "warn":
            n = add_warn(cid, t.id)
            if n >= config.MAX_WARNS:
                reset_warns(cid, t.id)
                until = datetime.now(timezone.utc) + timedelta(days=1)
                await bot.restrict_chat_member(
                    cid, t.id, ChatPermissions(can_send_messages=False), until_date=until
                )
                await m.reply(
                    f"⚠️ <b>{tname}</b> {config.MAX_WARNS}/{config.MAX_WARNS} ogohlantirish oldi va "
                    "1 kunga ovozsiz qilindi."
                )
            else:
                await m.reply(f"⚠️ <b>{tname}</b> ogohlantirildi ({n}/{config.MAX_WARNS}).")
        elif cmd == "unwarn":
            reset_warns(cid, t.id)
            reset_swear_strikes(cid, t.id)
            await m.reply(f"✅ <b>{tname}</b> ogohlantirishlari tozalandi.")
        elif cmd == "admin":
            me_member = await bot.get_chat_member(cid, bot.id)
            await bot.promote_chat_member(
                cid, t.id,
                can_manage_chat=True,
                can_delete_messages=bool(getattr(me_member, "can_delete_messages", False)),
                can_restrict_members=bool(getattr(me_member, "can_restrict_members", False)),
                can_pin_messages=bool(getattr(me_member, "can_pin_messages", False)),
                can_invite_users=bool(getattr(me_member, "can_invite_users", False)),
                can_manage_video_chats=bool(getattr(me_member, "can_manage_video_chats", False)),
            )
            await m.reply(f"👮 <b>{tname}</b> admin qilindi.")
        elif cmd == "unadmin":
            await bot.promote_chat_member(
                cid, t.id,
                can_manage_chat=False,
                can_delete_messages=False,
                can_restrict_members=False,
                can_promote_members=False,
                can_change_info=False,
                can_invite_users=False,
                can_pin_messages=False,
                can_manage_video_chats=False,
            )
            await m.reply(f"➖ <b>{tname}</b> adminlikdan olindi.")
    except TelegramBadRequest as e:
        await m.reply(
            "❌ Bajarilmadi. Bot guruhda <b>admin</b> bo'lishi va kerakli huquqi bo'lishi kerak "
            "(guruh egasi yoki boshqa adminlarga ta'sir qilib bo'lmaydi).\n"
            f"<i>{html.escape(str(e.message))}</i>"
        )
    except TelegramForbiddenError:
        await m.reply("❌ Botda bu amal uchun huquq yo'q.")


# ------------------------------------------------------- GURUH SOZLAMALARI
SETTINGS = {
    "daily_on": "📅 Kunlik tabrik (20:00)",
    "pin_on": "📌 E'lonni pin qilish",
    "links_off": "🔗 Havolalarni o'chirish",
    "flood_on": "🌊 Anti-flood (spamni o'chirish)",
    "clean_service": "🧹 Kirdi/chiqdi xabarlarini o'chirish",
    "welcome_on": "👋 Yangi a'zoga salom",
    "weekly_on": "🗓 Haftalik tadbirlar (19:00)",
    "swear_mute": "🤬 So'kinganlarni mute qilish",
}
assert tuple(SETTINGS) == SETTING_KEYS


def settings_kb(chat_id):
    kb = InlineKeyboardBuilder()
    for key, label in SETTINGS.items():
        mark = "✅" if get_setting(chat_id, key) else "❌"
        kb.button(text=f"{mark} {label}", callback_data=f"st:{key}")
    kb.adjust(1)
    return kb.as_markup()


SETTINGS_TEXT = (
    "⚙️ <b>Guruh sozlamalari</b>\nTugmani bosib yoqing yoki o'chiring.\n"
    "<i>Havola filtri va pin ishlashi uchun botga admin huquqi kerak.</i>"
)


@router.message(Command("sozlama"), F.chat.type.in_({"group", "supergroup"}))
async def cmd_settings(m: Message, bot: Bot):
    if not await is_admin(bot, m.chat.id, m.from_user.id):
        return await m.reply("⛔ Faqat guruh adminlari uchun.")
    save_group(m.chat)
    await m.answer(SETTINGS_TEXT, reply_markup=settings_kb(m.chat.id))


@router.callback_query(F.data.startswith("st:"))
async def cb_settings(cb: CallbackQuery, bot: Bot):
    key = cb.data.split(":")[1]
    if key not in SETTINGS:
        return await cb.answer()
    chat = cb.message.chat
    if not await is_admin(bot, chat.id, cb.from_user.id):
        return await cb.answer("Faqat adminlar o'zgartira oladi.", show_alert=True)
    db(f"UPDATE groups SET {key}=1-{key} WHERE chat_id=?", (chat.id,))
    try:
        await cb.message.edit_text(SETTINGS_TEXT, reply_markup=settings_kb(chat.id))
    except TelegramBadRequest:
        pass
    await cb.answer("Saqlandi")
