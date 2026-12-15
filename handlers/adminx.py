"""🛠 Adminlar uchun: tungi rejim, so'z filtri, rasmli salom, qoidalar va kanal tugmasi."""
import html
import re

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, Message

import config
import v3
import v3ui
from guardplus import drop_words_cache
from handlers.premium import _admin_premium_guard

router = Router()
GROUPS = {"group", "supergroup"}


# ------------------------------------------------------------------ tungi rejim (💎)
@router.message(Command("tungi"), F.chat.type.in_(GROUPS))
async def cmd_night(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    args = (command.args or "").split()
    cur = v3.night_cfg(m.chat.id)
    if args and args[0].lower() in ("off", "yoq", "ochir"):
        v3.night_set(m.chat.id, "", "")
        return await m.reply("🌙 Tungi rejim o'chirildi (guruh yopiq bo'lsa, bir daqiqada ochiladi).")
    if len(args) != 2 or not (v3.parse_hhmm(args[0]) and v3.parse_hhmm(args[1])):
        now = f"\nHozirgi: <b>{cur[0]} – {cur[1]}</b>" if cur else ""
        return await m.reply(
            "🌙 <b>Tungi rejim</b>: belgilangan soatlarda guruh yopiladi va ochiladi.\n"
            "<code>/tungi 23:00 07:00</code> • o'chirish: <code>/tungi off</code>\n"
            f"Botga «A'zolarni cheklash» huquqi kerak (Toshkent vaqti).{now}"
        )
    s, e = v3.parse_hhmm(args[0]), v3.parse_hhmm(args[1])
    if s == e:
        return await m.reply("Boshlanish va tugash vaqti bir xil bo'lmasin.")
    v3.night_set(m.chat.id, s, e)
    await m.reply(f"🌙 Tungi rejim: har kuni <b>{s}</b> da yopiladi, <b>{e}</b> da ochiladi.")


# ------------------------------------------------------------------ taqiqlangan so'zlar
@router.message(Command("soz"), F.chat.type.in_(GROUPS))
async def cmd_word(m: Message, command: CommandObject, bot: Bot):
    if not await v3ui.admin_guard(m, bot):
        return
    parts = (command.args or "").split(maxsplit=1)
    if len(parts) != 2 or parts[0].lower() not in ("qosh", "ochir"):
        return await m.reply(
            "🚫 <b>So'z filtri</b>\n<code>/soz qosh so'z</code> — taqiqlash\n<code>/soz ochir so'z</code> — olib tashlash\n"
            "Ro'yxat: /sozlar. Taqiqlangan so'z yozilgan xabar o'chadi (adminlarniki o'chmaydi)."
        )
    w = v3.norm_text(parts[1]).strip()
    if not 2 <= len(w) <= 40:
        return await m.reply("So'z 2–40 belgi bo'lsin.")
    if parts[0].lower() == "qosh":
        if not v3.word_add(m.chat.id, w):
            return await m.reply(f"Qo'shilmadi (allaqachon bor yoki {config.WORDS_MAX} tadan oshdi).")
        res = f"🚫 «{html.escape(w)}» taqiqlandi."
    else:
        res = "✅ Olib tashlandi." if v3.word_del(m.chat.id, w) else "Bunday so'z ro'yxatda yo'q."
    drop_words_cache(m.chat.id)
    await m.reply(res)


@router.message(Command("sozlar"), F.chat.type.in_(GROUPS))
async def cmd_words(m: Message, bot: Bot):
    if not await v3ui.admin_guard(m, bot):
        return
    ws = v3.words(m.chat.id)
    await m.reply("🚫 <b>Taqiqlangan so'zlar</b>\n" + (", ".join(html.escape(w) for w in ws) if ws else "Ro'yxat bo'sh. /soz qosh so'z"))


# ------------------------------------------------------------------ rasmli salom (💎)
@router.message(Command("kartochka"), F.chat.type.in_(GROUPS))
async def cmd_card(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    arg = (command.args or "").strip().lower()
    if arg in ("on", "off"):
        v3.set_group_col(m.chat.id, "card_on", 1 if arg == "on" else 0)
        return await m.reply("🖼 Rasmli salom yoqildi. Namuna: /kartochka sinov" if arg == "on" else "🖼 Rasmli salom o'chirildi.")
    if arg == "sinov":
        try:
            from card import render_card

            png = render_card(m.from_user.full_name, m.chat.title or "")
            return await m.reply_photo(BufferedInputFile(png, filename="welcome.png"), caption="🖼 Salomlashuv kartochkasi namunasi")
        except Exception:
            return await m.reply("Rasm chizilmadi. <code>pip install Pillow</code> kerak.")
    await m.reply(
        "🖼 <b>Rasmli salom</b>: <code>/kartochka on</code> / <code>off</code> • namuna: <code>/kartochka sinov</code>\n"
        "Tugmalar: /qoidalar matn — «📜 Qoidalar», /kanal @kanal — «📢 Kanal»."
    )


@router.message(Command("qoidalar"), F.chat.type.in_(GROUPS))
async def cmd_rules(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    arg = (command.args or "").strip()
    if not arg:
        return await m.reply("Format: <code>/qoidalar Qoidalar matni</code> (o'chirish: <code>/qoidalar yoq</code>)")
    if arg.lower() in ("yoq", "off"):
        v3.set_group_col(m.chat.id, "rules_text", "")
        return await m.reply("Qoidalar o'chirildi.")
    if len(arg) > 900:
        return await m.reply("Qoidalar 900 belgidan oshmasin.")
    v3.set_group_col(m.chat.id, "rules_text", arg)
    await m.reply("📜 Qoidalar saqlandi. Rasmli salomda «📜 Qoidalar» tugmasi chiqadi.")


@router.message(Command("kanal"), F.chat.type.in_(GROUPS))
async def cmd_channel(m: Message, command: CommandObject, bot: Bot):
    if not await _admin_premium_guard(m, bot):
        return
    arg = (command.args or "").strip()
    if arg.lower() in ("yoq", "off"):
        v3.set_group_col(m.chat.id, "channel_url", "")
        return await m.reply("Kanal tugmasi o'chirildi.")
    mt = re.fullmatch(r"@([A-Za-z0-9_]{4,32})|(?:https?://)?t\.me/([A-Za-z0-9_+/-]{4,64})", arg)
    if not mt:
        return await m.reply("Format: <code>/kanal @kanal_nomi</code> yoki <code>/kanal https://t.me/kanal</code>")
    url = f"https://t.me/{mt.group(1)}" if mt.group(1) else f"https://t.me/{mt.group(2)}"
    v3.set_group_col(m.chat.id, "channel_url", url)
    await m.reply(f"📢 Kanal tugmasi saqlandi: {url}")
