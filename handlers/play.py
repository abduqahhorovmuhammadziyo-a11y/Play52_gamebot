# -*- coding: utf-8 -*-
"""🎮 Shaxsiy chatdagi o'yin markazi.

Bu modul faqat lichkada ishlaydi: barcha o'yinlar botning o'zi bilan o'ynaladi,
Tosh-Qaychi-Qog'oz va X-O esa «Do'stlar bilan o'ynash» orqali inline havola
bilan istalgan chatga yuboriladi — botni guruhga qo'shish shart emas.
"""
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import dm_stats

router = Router()

GAME_INFO = {
    "tqq": {
        "title": "✊✌️✋ <b>Tosh-Qaychi-Qog'oz</b>",
        "short": "✊✌️✋ Tosh-Qaychi-Qog'oz",
        "inline": "rps2",
        "command": "tqq",
        "stat": "rps",
        "rules": "🪨 Tosh qaychini yutadi, ✂️ qaychi qog'ozni, 📄 qog'oz toshni.",
    },
    "xo": {
        "title": "❌⭕ <b>X-O</b>",
        "short": "❌⭕ X-O",
        "inline": "xo",
        "command": "xo",
        "stat": "xo",
        "rules": "3 ta bir xil belgini qator, ustun yoki diagonalda birinchi terga g'alaba.",
    },
}

HUB_TEXT = (
    "🎮 <b>O'yinlar</b>\n\n"
    "Hamma o'yin shu chatda ishlaydi — guruhga qo'shish shart emas.\n"
    "🤖 Botga qarshi o'ynang yoki 👥 do'stingizni taklif qiling.\n\n"
    "O'yinni tanlang 👇"
)


def hub_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✊✌️✋ Tosh-Qaychi-Qog'oz", callback_data="pg:tqq")
    kb.button(text="❌⭕ X-O", callback_data="pg:xo")
    kb.button(text="🎭 Mafia", callback_data="g:mafia")
    kb.button(text="🏰 Taxtlar o'yini", callback_data="g:taxt")
    kb.button(text="🧠 Viktorina", callback_data="g:quiz")
    kb.button(text="🌸 Anime viktorina", callback_data="g:anime_quiz")
    kb.button(text="🔢 Son topish", callback_data="g:son")
    kb.button(text="🎬 Kino viktorina", callback_data="g:kino")
    kb.button(text="🎲 Zar", callback_data="g:d:zar")
    kb.button(text="🎯 Dart", callback_data="g:d:dart")
    kb.button(text="🏀 Basketbol", callback_data="g:d:basket")
    kb.button(text="⚽ Futbol", callback_data="g:d:futbol")
    kb.button(text="🎳 Bowling", callback_data="g:d:bowling")
    kb.button(text="🎰 Slot", callback_data="g:d:slot")
    kb.button(text="🎭 Haqiqat", callback_data="g:truth")
    kb.button(text="🔥 Jasorat", callback_data="g:dare")
    kb.button(text="⬅️ Orqaga", callback_data="menu:home")
    kb.adjust(2, 2, 2, 2, 2, 2, 2, 2, 1)
    return kb.as_markup()


def card_text(kind: str) -> str:
    info = GAME_INFO[kind]
    return (
        f"{info['title']}\n\n"
        f"{info['rules']}\n\n"
        "🤖 <b>Bot bilan</b> — darhol o'ynaysiz.\n"
        "👥 <b>Do'stlar bilan</b> — o'yinni havola orqali do'stingizga yuborasiz, "
        "botni guruhga qo'shish shart emas.\n\n"
        f"💰 Stavkali o'ynash uchun: <code>/{info['command']} 50</code>"
    )


def card_kb(kind: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🎮 O'yinni boshlash", callback_data=f"pg:bot:{kind}")
    kb.button(text="👥 Do'stlar bilan o'ynash", callback_data=f"pg:friend:{kind}")
    kb.button(text="📊 Statistika", callback_data=f"pg:stats:{kind}")
    kb.button(text="⬅️ Orqaga", callback_data="pg:home")
    kb.adjust(1)
    return kb.as_markup()


def friend_text(kind: str) -> str:
    info = GAME_INFO[kind]
    return (
        f"👥 {info['title']} — do'stlar bilan\n\n"
        "1️⃣ «Do'stga yuborish» tugmasini bosing.\n"
        "2️⃣ Do'stingizni tanlang va o'yinni yuboring.\n"
        "3️⃣ Siz ham, do'stingiz ham o'yin xabaridagi tugmalarni bosing.\n\n"
        "✅ Botni guruhga qo'shish shart emas — o'yin istalgan chatda ishlaydi."
    )


def friend_kb(kind: str) -> InlineKeyboardMarkup:
    info = GAME_INFO[kind]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📤 Do'stga yuborish",
                    switch_inline_query=info["inline"],
                )
            ],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"pg:{kind}")],
        ]
    )


def _block(title: str, stats) -> str:
    plays, wins, draws, losses = stats
    return (
        f"{title}\n"
        f"🏆 G'alaba: <b>{wins}</b>\n"
        f"🤝 Durang: <b>{draws}</b>\n"
        f"💔 Mag'lubiyat: <b>{losses}</b>\n"
        f"🎮 Jami: <b>{plays}</b>\n"
    )


def stats_text(uid: int, kind: str) -> str:
    info = GAME_INFO[kind]
    sk = info["stat"]
    return (
        f"📊 {info['title']} — statistika\n\n"
        + _block("🤖 <b>Bot bilan o'yinlar</b>", dm_stats.get(uid, sk, "bot"))
        + "\n"
        + _block("👥 <b>Do'stlar bilan o'yinlar</b>", dm_stats.get(uid, sk, "friend"))
        + "\n<i>Do'stlar bilan o'yinlar inline havola orqali o'ynalganda hisoblanadi.</i>"
    )


def stats_kb(kind: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Orqaga", callback_data=f"pg:{kind}")
    return kb.as_markup()


async def _edit(cb: CallbackQuery, text: str, kb) -> None:
    try:
        await cb.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest:
        await cb.message.answer(text, reply_markup=kb)


async def show_hub_cb(cb: CallbackQuery, bot: Bot) -> None:
    await _edit(cb, HUB_TEXT, hub_kb())
    await cb.answer()


async def show_card(cb: CallbackQuery, bot: Bot, kind: str) -> None:
    await _edit(cb, card_text(kind), card_kb(kind))
    await cb.answer()


async def show_group_only(cb: CallbackQuery, bot: Bot, kind: str) -> None:
    """Mafia/Taxt lichkada: yakka rejim (botlarga qarshi) yoki guruhda o'ynash."""
    me = await bot.me()
    name = "🎭 Mafia" if kind == "mafia" else "🏰 Taxtlar o'yini"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🤖 Bot bilan o'ynash", callback_data=f"pg:solo:{kind}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="➕ Guruhda o'ynash",
                    url=f"https://t.me/{me.username}?startgroup=true",
                )
            ],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="pg:home")],
        ]
    )
    await _edit(
        cb,
        f"{name}\n\n"
        "🤖 <b>Yakka rejim:</b> botlarga qarshi o'ynang — bepul, g'alaba uchun +50 🪙.\n"
        "👥 <b>Guruhda:</b> botni guruhingizga qo'shib, do'stlaringiz bilan o'ynang.\n\n"
        f"Guruhda boshlash uchun <code>/{'mafia' if kind == 'mafia' else 'taxt'}</code> buyrug'i ishlatiladi.",
        kb,
    )
    await cb.answer()


@router.message(F.text == "🎮 O'yinlar", F.chat.type == "private")
async def btn_games(m: Message, bot: Bot):
    await m.answer(HUB_TEXT, reply_markup=hub_kb())


@router.callback_query(F.data == "pg:home")
async def cb_hub_home(cb: CallbackQuery, bot: Bot):
    await show_hub_cb(cb, bot)


@router.callback_query(F.data.startswith("pg:"))
async def cb_play(cb: CallbackQuery, bot: Bot):
    if cb.message.chat.type != "private":
        return await cb.answer("Bu bo'lim shaxsiy chatda ishlaydi.", show_alert=True)

    parts = cb.data.split(":")
    act = parts[1]
    kind = parts[2] if len(parts) > 2 else ""

    if act in GAME_INFO:  # pg:tqq / pg:xo — o'yin kartasi
        await _edit(cb, card_text(act), card_kb(act))
        return await cb.answer()

    if act == "solo" and kind in ("mafia", "taxt"):
        from handlers.solo import start_solo

        err = await start_solo(bot, cb.message.chat.id, cb.from_user, kind)
        return await cb.answer(err or "🎭 O'yin boshlandi!", show_alert=bool(err))

    if kind not in GAME_INFO:
        return await cb.answer("O'yin topilmadi.", show_alert=True)

    if act == "bot":
        from handlers.rps import start_tqq
        from handlers.xo import xo_diff_pick_kb

        if kind == "tqq":
            err = await start_tqq(bot, cb.message.chat.id, cb.from_user, 0, vs_bot=True)
            return await cb.answer(err or "🎮 O'yin boshlandi!", show_alert=bool(err))

        await _edit(
            cb,
            "❌⭕ <b>X-O</b>\n\nQiyinlikni tanlang:\n"
            "🙂 Oson — bot ko'proq xato qiladi, yutsangiz kamroq coin\n"
            "😐 O'rtacha — muvozanatli\n"
            "🔥 Qiyin — bot kuchli, yutsangiz ko'proq coin",
            xo_diff_pick_kb(0),
        )
        return await cb.answer()

    if act == "friend":
        await _edit(cb, friend_text(kind), friend_kb(kind))
        return await cb.answer()

    if act == "stats":
        await _edit(cb, stats_text(cb.from_user.id, kind), stats_kb(kind))
        return await cb.answer()

    return await cb.answer()
