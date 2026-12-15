"""/start, /menu, /help, yangi a'zo kutib olish va asosiy menyu tugmalari."""
import asyncio
import html

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from errlog import swallow
from database import db, ensure_user, get_setting, save_group
from handlers.donate import STARS_TEXT, send_donat, stars_kb
from handlers.games import games_kb
from handlers.growth import send_pro_offer
from handlers.premium import premium_welcome, send_group_offer, send_user_offer
from handlers.profile import give_bonus, profile_text, top_kb, top_text
from handlers.quests import quest_view
from handlers.shop import shop_main_kb as shop_kb, shop_text
from state import known_groups, pending
from utils import delete_later, fmt, spawn
from game_addons import log_new_bot_user, build_week_report

router = Router()

HELP = (
    "🎮 <b>O'yin boti</b>\n\n"
    "O'yinlar lichkada ham, guruhda ham ishlaydi. Lichkada «🎮 O'yinlar» tugmasini bosing.\n\n"
    "/menu — asosiy menyu (tugmalar bilan)\n\n"
    "🎮 <b>O'yinlar</b>\n"
    "/tqq [stavka] — tosh-qaychi-qog'oz (guruhda 2-8 kishi; lichkada 🤖 botga qarshi)\n"
    "/xo [stavka] — X-O (guruhda 2 kishi; lichkada 🤖 botga qarshi)\n"
    "/mafia [stavka] — 🎭 Mafia (4-20 kishi), /mafiaqoida — qoidalar, /mafiatugat — to'xtatish\n"
    "/taxt [stavka] — 🏰 Mafiya: Taxtlar o'yini (5-12 kishi), /taxtqoida, /taxttugat, /uy — uyni tanlash\n"
    "/viktorina — savol-javob, /kino — 🎬 kino viktorina\n"
    "/son — sonni top (1-100)\n"
    "/zar /dart /basket /futbol /bowling /slot\n/haqiqat /jasorat — haqiqat yoki jasorat\n\n"
    "👥 <b>Do'stlar bilan</b>: «🎮 O'yinlar» → o'yin → «Do'stlar bilan o'ynash» "
    "(botni guruhga qo'shmasdan, inline havola orqali)\n\n"
    "📊 /top — eng faollar\n"
    "👤 /profil — profilim\n"
    "🎁 /bonus — kunlik bonus (streak bilan)\n🛒 /dokon — unvonlar do'koni\n"
    "📋 /vazifa — kunlik vazifalar (mukofot bilan), 🏆 /yutuq — yutuqlar\n"
    "💎 /premium — shaxsiy premium, /guruhpremium — guruh premiumi, /guruhpro — 👑 Pro (⭐ Stars bilan), /sinov — 3 kun bepul\n"
    "🏰 /uylar — uylar jangi, 🏆 /shon — mavsum g'oliblari, 🎂 /tugilgan 25.12, /tugilganlar\n"
    "🎁 /konkurs (admin), 🎟 /lotereya, 🗓 /hafta — haftalik avto-tadbirlar (admin), 🥊 /turnir, 🤝 /taklif, 🌍 /guruhlar, 🛒 /gdokon\n"
    "📢 /hamma [izoh] — hammani chaqirish (adminlar), /adminlar [izoh] — adminlarni chaqirish, "
    "/chaqirma — o'zimni chaqiriqlardan chiqarish\n"
    "⚙️ /sozlama — guruh sozlamalari (adminlar)\n"
    "💖 /donat — donat (⭐ Stars yoki karta), /donatchilar — eng saxiylar\n\n"
    "👮 <b>Adminlar uchun</b> (xabarga reply qilib):\n"
    "<code>.mute 1h</code>  <code>.unmute</code>  <code>.ban</code>  <code>.unban</code>  "
    "<code>.kick</code>  <code>.warn</code>  <code>.unwarn</code>  <code>.admin</code>  <code>.unadmin</code>\n"
    "Vaqt: 30s, 10m, 1h, 2d, 1w. 3 ta .warn = 1 kun mute.\n\n"
    f"📅 Har kuni soat {config.DAILY_HOUR:02d}:00 da kunning eng faoli e'lon qilinadi.\n"
    "(Shundan keyingi faollik ertangi kunga hisoblanadi.)"
)
MENU_TEXT = "🤖 <b>Asosiy menyu</b>\nKerakli bo'limni tanlang 👇"


def main_menu_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="🎮 O'yinlar", callback_data="menu:games")
    kb.button(text="📊 Reyting va Faollik", callback_data="menu:stats_hub")
    kb.button(text="👥 Referal", callback_data="menu:ref")
    kb.button(text="👤 Profil va Bonus", callback_data="menu:profile_hub")
    kb.button(text="🛒 Do'kon va Xizmatlar", callback_data="menu:shop_hub")
    kb.button(text="🛡 Yordam va Boshqaruv", callback_data="menu:help_hub")
    kb.adjust(2, 2, 2)
    return kb.as_markup()


# ---------------------------------------------------- GURUHGA QO'SHILISH/CHIQISH
@router.my_chat_member()
async def on_my_member(ev: ChatMemberUpdated):
    if ev.chat.type not in ("group", "supergroup"):
        return
    status = ev.new_chat_member.status
    if status in ("member", "administrator"):
        known_groups.add(ev.chat.id)
        save_group(ev.chat)
    elif status in ("left", "kicked"):
        known_groups.discard(ev.chat.id)
        db("DELETE FROM groups WHERE chat_id=?", (ev.chat.id,))


# --------------------------------------------------------------- START / MENU
async def ref_arrival(bot: Bot, args: str):
    """Referal havolasi orqali kelgan odamga to'liq qabul xabari va tugma."""
    who = ""
    try:
        inv = int(args[4:])
    except ValueError:
        inv = 0
    if inv:
        name = None
        row = db("SELECT name FROM bot_users WHERE user_id=?", (inv,)).fetchone()
        if row and row["name"]:
            name = row["name"]
        if not name:
            row = db("SELECT name FROM users WHERE user_id=? AND name<>'' LIMIT 1", (inv,)).fetchone()
            if row and row["name"]:
                name = row["name"]
        if name:
            who = f"<b>{html.escape(name)}</b> "
    greet = f"👋 Sizni {who}taklif qildi!" if who else "👋 Siz taklif havolasi orqali keldingiz!"
    me = await bot.me()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Guruhga qo'shish",
                    url=f"https://t.me/{me.username}?startgroup=true",
                )
            ]
        ]
    )
    pts = getattr(config, "REF_POINTS", 30)
    rew = getattr(config, "REF_REWARD", 500)
    gift = getattr(config, "REF_INVITEE_GIFT", 50)
    text = (
        f"{greet}\n"
        "Botni guruhingizga qo'shing — ikkalangiz ham mukofot olasiz 🎁\n"
        f"Guruhda <b>{pts} faollik ball</b> to'plangach: taklif qilgan do'stingizga "
        f"<b>+{fmt(rew)} 🪙</b>, sizga <b>+{fmt(gift)} 🪙</b> beriladi.\n"
        "Ichkarida o'yinlar, tangalar va reyting sizni kutmoqda."
    )
    return text, kb


@router.message(Command("start"))
async def cmd_start(m: Message, command: CommandObject, bot: Bot):
    args = command.args or ""
    if m.chat.type == "private":
        await log_new_bot_user(bot, m.from_user, args)
        if args.startswith("mafia"):
            return await m.answer("✅ Tayyor! Endi guruhga qaytib, mafia o'yinidagi «Qo'shilish» tugmasini bosing. 🎭")
        if args.startswith("chek"):
            try:
                pending[m.from_user.id] = int(args[4:])
            except ValueError:
                pass
            else:
                return await m.answer(
                    "📸 Endi to'lov chekining rasmini yuboring.\n"
                    "<b>Rasm izohiga</b> to'lagan summangizni yozing, masalan: <code>20000</code>"
                )
        if args == "prem" or args.startswith("grp_"):
            return await send_user_offer(bot, m)
        if args.startswith("gpro"):
            try:
                target = int(args[4:])
            except ValueError:
                pass
            else:
                return await send_pro_offer(bot, m, target)
        if args.startswith("gprem"):
            try:
                target = int(args[5:])
            except ValueError:
                pass
            else:
                return await send_group_offer(bot, m, target)
        if args.startswith("stars"):
            try:
                target = int(args[5:])
            except ValueError:
                pass
            else:
                return await m.answer(STARS_TEXT, reply_markup=stars_kb(target))
        if args.startswith("ref_"):
            # Referal havolasi orqali kelgan odamga aniq maqsad ko'rsatamiz
            text, kb = await ref_arrival(bot, args)
            return await m.answer(text, reply_markup=kb)
        me = await bot.me()
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="➕ Guruhga qo'shish",
                        url=f"https://t.me/{me.username}?startgroup=true",
                    )
                ]
            ]
        )
        extra = "\n\n🛠 Admin panel: /panel" if m.from_user.id == config.ADMIN_ID else ""
        return await m.answer(HELP + extra, reply_markup=kb)
    await m.answer(MENU_TEXT, reply_markup=main_menu_kb())


@router.message(Command("menu", "game"))
async def cmd_menu(m: Message):
    await m.answer(MENU_TEXT, reply_markup=main_menu_kb())


@router.message(Command("help"))
async def cmd_help(m: Message):
    await m.answer(HELP)


# --- Birlashtirilgan salom: bir vaqtda bir necha odam qo'shilsa, bitta xabar chiqadi
WELCOME_DELETE_AFTER = 300  # 3-5 daqiqadan keyin o'chadi (o'qishga ulguradi)
_WELCOME_PENDING = {}  # chat_id -> {"users": {uid: User}, "new": set(uid), "task": Task}


def welcome_kb():
    """Yangi a'zo uchun 3 ta katta tugma: bonus, o'yinlar, reyting."""
    kb = InlineKeyboardBuilder()
    kb.button(text="🎁 Kunlik bonus", callback_data="menu:bonus")
    kb.button(text="🎮 O'yinlar", callback_data="menu:games")
    kb.button(text="🏆 Reyting", callback_data="menu:top")
    kb.adjust(3)
    return kb.as_markup()


async def _flush_welcome(bot: Bot, chat_id):
    """4 soniya kutib, shu vaqt ichida qo'shilganlarni bitta salomga yig'adi."""
    try:
        await asyncio.sleep(4)
        data = _WELCOME_PENDING.pop(chat_id, None)
        if not data:
            return
        users = list(data["users"].values())
        if not users:
            return
        names = ", ".join(f"<b>{html.escape(u.full_name)}</b>" for u in users[:10])
        if len(users) > 10:
            names += f" va yana {len(users) - 10} kishi"
        gift = f"🎁 Yangi a'zolarga {config.START_COINS} 🪙 sovg'a!\n" if data["new"] else ""
        text = (
            f"👋 Xush kelibsiz, {names}!\n"
            f"{gift}"
            "Bu yerda: 🎁 kunlik bonus, 🎮 o'yinlar, 🏆 reyting. Boshlash uchun tugmani bosing 👇"
        )
        sent = await bot.send_message(chat_id, text, reply_markup=welcome_kb())
        spawn(delete_later(sent, WELCOME_DELETE_AFTER))
    except Exception:
        swallow()  # salom yuborilmasa ham bot ishlashda davom etadi


@router.message(F.new_chat_members)
async def welcome(m: Message, bot: Bot):
    if await premium_welcome(bot, m):  # 💎 premium guruh: o'z salomi va/yoki captcha
        return
    save_group(m.chat)  # guruh yozuvi mavjud bo'lsin (welcome_on standart = 1)
    greet = bool(get_setting(m.chat.id, "welcome_on"))
    data = _WELCOME_PENDING.setdefault(m.chat.id, {"users": {}, "new": set(), "task": None})
    for u in m.new_chat_members:
        if u.is_bot:
            continue
        existed = db("SELECT 1 FROM users WHERE chat_id=? AND user_id=?", (m.chat.id, u.id)).fetchone()
        ensure_user(m.chat.id, u)
        if not existed:
            data["new"].add(u.id)
        data["users"][u.id] = u
    if not greet:  # admin salomlashuvni o'chirgan — faqat ro'yxatga olamiz
        _WELCOME_PENDING.pop(m.chat.id, None)
        return
    task = data.get("task")
    if not task or task.done():
        data["task"] = asyncio.create_task(_flush_welcome(bot, m.chat.id))


@router.callback_query(F.data.startswith("menu:"))
async def cb_menu(cb: CallbackQuery, bot: Bot):
    action = cb.data.split(":")[1]
    chat = cb.message.chat
    if action == "ref":  # 👥 Referal — guruhda ham, lichkada ham ishlaydi
        from v5 import ref_card

        text, kb = await ref_card(bot, cb.from_user.id)
        try:
            await cb.message.edit_text(text, reply_markup=kb)
        except TelegramBadRequest:
            await cb.message.answer(text, reply_markup=kb)
        return await cb.answer()
    if chat.type == "private":
        ensure_user(chat.id, cb.from_user)
        if action == "games":
            from handlers.play import show_hub_cb

            return await show_hub_cb(cb, bot)
        if action == "premium":
            me = await bot.me()
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="💎 Premium olish", url=f"https://t.me/{me.username}?start=prem"
                        )
                    ]
                ]
            )
            await cb.message.edit_text(
                "💎 <b>Premium</b>\n\n"
                "Shaxsiy premium: ism yonida belgi, kunlik bonus +50%, o'yin limitlari kengayadi.",
                reply_markup=kb,
            )
            return await cb.answer()
        if action in ("top", "myweek", "houses"):
            return await cb.answer(
                "Bu bo'lim guruhda ishlaydi. Botni guruhga qo'shing.", show_alert=True
            )
    try:
        if action == "stats_hub":
            kb = InlineKeyboardBuilder()
            kb.button(text="📈 Mening haftam", callback_data="menu:myweek")
            kb.button(text="🏆 Kunlik / Haftalik Top", callback_data="menu:top")
            kb.button(text="🏰 Uylar jangi", callback_data="menu:houses")
            kb.button(text="🌍 Global reyting", callback_data="menu:global")
            kb.button(text="⬅️ Orqaga", callback_data="menu:home")
            kb.adjust(2, 2, 1)
            await cb.message.edit_text("📊 <b>Reyting va Faollik bo'limi:</b>", reply_markup=kb.as_markup())
        elif action == "profile_hub":
            kb = InlineKeyboardBuilder()
            kb.button(text="👤 Mening profilim", callback_data="menu:profil")
            kb.button(text="🎁 Kunlik bonus", callback_data="menu:bonus")
            kb.button(text="📋 Kunlik vazifalar", callback_data="menu:quests")
            kb.button(text="🎂 Tug'ilgan kunlar", callback_data="menu:bdays")
            kb.button(text="⬅️ Orqaga", callback_data="menu:home")
            kb.adjust(2, 2, 1)
            await cb.message.edit_text("👤 <b>Profil va Rivojlanish bo'limi:</b>", reply_markup=kb.as_markup())
        elif action == "shop_hub":
            kb = InlineKeyboardBuilder()
            kb.button(text="🛒 Unvonlar do'koni", callback_data="menu:shop")
            kb.button(text="💎 Premium", callback_data="menu:premium")
            kb.button(text="💖 Donat qilish", callback_data="menu:donat")
            kb.button(text="⬅️ Orqaga", callback_data="menu:home")
            kb.adjust(2, 1, 1)
            await cb.message.edit_text("🛒 <b>Do'kon va Xizmatlar bo'limi:</b>", reply_markup=kb.as_markup())
        elif action == "help_hub":
            kb = InlineKeyboardBuilder()
            kb.button(text="📖 Buyruqlar ro'yxati", callback_data="menu:fullhelp")
            kb.button(text="⚙️ Guruh sozlamalari", callback_data="menu:gsettings")
            kb.button(text="⬅️ Orqaga", callback_data="menu:home")
            kb.adjust(1)
            await cb.message.edit_text("🛡 <b>Yordam va Boshqaruv:</b>", reply_markup=kb.as_markup())
        elif action == "myweek":
            await bot.send_message(chat.id, build_week_report(chat.id, chat.title, cb.from_user.id, ""))
        elif action == "houses":
            from v3 import houses_text
            await bot.send_message(chat.id, houses_text(chat.id))
        elif action == "global":
            from v3 import global_text
            await bot.send_message(chat.id, global_text(chat.id))
        elif action == "bdays":
            await bot.send_message(chat.id, "🎂 Tug'ilgan kunni kiritish: /tugilgan 25.12\nYaqin tug'ilgan kunlar: /tugilganlar")
        elif action == "fullhelp":
            await bot.send_message(chat.id, HELP)
        elif action == "gsettings":
            await bot.send_message(chat.id, "⚙️ Guruh sozlamalari: /sozlama\n🗓 Haftalik avto-tadbirlar: /hafta\nTezkor admin buyruqlari (reply): .mute 1h, .unmute, .ban, .warn, .admin")
        elif action == "home":
            await cb.message.edit_text(MENU_TEXT, reply_markup=main_menu_kb())
        elif action == "games":
            await cb.message.edit_text("🎮 <b>O'yinni tanlang:</b>", reply_markup=games_kb())
        elif action == "top":
            await cb.message.edit_text(top_text(chat.id, 0), reply_markup=top_kb(0))
        elif action == "profil":
            await bot.send_message(chat.id, profile_text(chat.id, cb.from_user))
        elif action == "bonus":
            return await cb.answer(give_bonus(chat.id, cb.from_user), show_alert=True)
        elif action == "shop":
            await cb.message.edit_text(shop_text(), reply_markup=shop_kb())
        elif action == "donat":
            await send_donat(bot, chat.id)
        elif action == "quests":
            text, kb = quest_view(chat.id, cb.from_user, back=True)
            await cb.message.edit_text(text, reply_markup=kb)
        elif action == "premium":
            me = await bot.me()
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="💎 Premium olish", url=f"https://t.me/{me.username}?start=grp_{chat.id}")],
                    [InlineKeyboardButton(text="👥 Guruh premiumi", url=f"https://t.me/{me.username}?start=gprem{chat.id}")],
                ]
            )
            await bot.send_message(chat.id, "💎 <b>Premium</b>\nShaxsiy: /premium • Guruh uchun: /guruhpremium", reply_markup=kb)
    except TelegramBadRequest:
        pass
    await cb.answer()
