# -*- coding: utf-8 -*-
"""🎭 Yakka rejim: Mafia va Taxtlar o'yini — botlarga qarshi (shaxsiy chatda).

Har o'yinda 1 ta yovuz, 1 ta shifokor, 1 ta ko'ruvchi va tinch aholi bo'ladi.
O'yinchi tasodifiy rol oladi. Stavka yo'q, g'alaba uchun +50 🪙 beriladi.
"""
import random
import secrets
import time

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database import add_coins, ensure_user
from state import games
from utils import safe_edit

router = Router()

ROLES = {
    "mafia": {
        "villain": ("🕵️", "Mafiya", "bad"),
        "doctor": ("💉", "Doktor", "good"),
        "seer": ("🔎", "Komissar", "good"),
        "civil": ("👤", "Tinch aholi", "good"),
    },
    "taxt": {
        "villain": ("👑", "Tun Qiroli", "bad"),
        "doctor": ("📜", "Maester", "good"),
        "seer": ("🕷", "Varys", "good"),
        "civil": ("⚔️", "Sodiq askar", "good"),
    },
}
TITLES = {"mafia": "🎭 Mafia", "taxt": "🏰 Taxtlar o'yini"}
PLAYERS = ["Siz", "🤖 Bot 1", "🤖 Bot 2", "🤖 Bot 3", "🤖 Bot 4"]


# ----------------------------------------------------------------- yordamchilar
def role_of(g, i):
    return ROLES[g["kind"]][g["players"][i]["role"]]


def alive_ids(g):
    return [i for i, p in enumerate(g["players"]) if p["alive"]]


def alive_names(g):
    return ", ".join(g["players"][i]["name"] for i in alive_ids(g))


def index_alive(g, role):
    for i, p in enumerate(g["players"]):
        if p["alive"] and p["role"] == role:
            return i
    return None


def villain_alive(g):
    return index_alive(g, "villain") is not None


def end_side(g):
    """O'yin tugagan bo'lsa 'town' yoki 'mafia', aks holda None."""
    if not villain_alive(g):
        return "town"
    if len(alive_ids(g)) <= 2:
        return "mafia"
    return None


def night_text(g) -> str:
    em, title, _ = role_of(g, 0)
    me = g["players"][0]
    lines = [
        f"{TITLES[g['kind']]} · yakka rejim",
        f"Rolingiz: {em} <b>{title}</b>",
        f"Tiriklar: {alive_names(g)}",
        "",
        f"🌙 <b>{g['night']}-tun</b>",
    ]
    if me["role"] == "villain":
        lines.append("Kimni o'ldirasiz?")
    elif me["role"] == "doctor":
        lines.append("Kimni davolaysiz?")
    elif me["role"] == "seer":
        lines.append("Kimni tekshirasiz?")
    else:
        lines.append("Tunda hech qanday amalingiz yo'q. 😴 Uxlang.")
    return "\n".join(lines)


def night_kb(gid, g) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    me = g["players"][0]
    if me["role"] in ("villain", "doctor", "seer"):
        targets = [i for i in alive_ids(g) if me["role"] == "doctor" or i != 0]
        for i in targets:
            kb.button(text=g["players"][i]["name"], callback_data=f"sl:{gid}:n:{i}")
        kb.adjust(2)
    kb.row(InlineKeyboardButton(text="😴 Uxlash", callback_data=f"sl:{gid}:sleep:0"))
    return kb.as_markup()


def day_text(g) -> str:
    return (
        f"{TITLES[g['kind']]} · yakka rejim\n"
        f"☀️ <b>{g['night']}-kun</b>\n\n"
        f"{g.get('day_log', '')}\n\n"
        f"Tiriklar: {alive_names(g)}\n\n"
        "Kimni ovoz bilan chiqaramiz?"
    )


def vote_kb(gid, g) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for i in alive_ids(g):
        if i == 0:
            continue
        kb.button(text=g["players"][i]["name"], callback_data=f"sl:{gid}:v:{i}")
    kb.adjust(2)
    kb.row(InlineKeyboardButton(text="🤷 Hech kim", callback_data=f"sl:{gid}:skip:0"))
    return kb.as_markup()


# ------------------------------------------------------------------ o'yin oqimi
async def start_solo(bot: Bot, chat_id, user, kind):
    """Yangi yakka o'yin ochadi. Xato bo'lsa matn, muvaffaqiyat bo'lsa None qaytaradi."""
    if kind not in ROLES:
        return "O'yin topilmadi."
    if chat_id != user.id:
        return "Bu rejim faqat shaxsiy chatda ishlaydi."
    for gid, old in list(games.items()):
        if old.get("type") == "solo" and old.get("chat") == chat_id:
            games.pop(gid, None)

    ensure_user(chat_id, user)
    size = 4 if kind == "mafia" else 5
    deck = ["villain", "doctor", "seer"] + ["civil"] * (size - 3)
    random.shuffle(deck)
    players = [{"name": PLAYERS[i], "role": deck[i], "alive": True} for i in range(size)]
    gid = secrets.token_hex(4)
    g = {
        "type": "solo",
        "gid": gid,
        "chat": chat_id,
        "user": user.id,
        "kind": kind,
        "players": players,
        "night": 1,
        "phase": "night",
        "day_log": "",
        "msg": None,
        "created": time.time(),
    }
    games[gid] = g
    try:
        sent = await bot.send_message(chat_id, night_text(g), reply_markup=night_kb(gid, g))
    except Exception:
        games.pop(gid, None)
        raise
    g["msg"] = sent.message_id
    return None


async def _finish(cb, bot, g, gid, side, log):
    games.pop(gid, None)
    player_bad = role_of(g, 0)[2] == "bad"
    won = (side == "mafia") == player_bad
    if won:
        add_coins(g["chat"], g["user"], 50)

    lines = [
        "🏁 <b>O'yin tugadi!</b>",
        log,
        "",
        f"🏆 G'olib: {'🔴 Tun xizmati' if side == 'mafia' else '🟢 Tinch aholi'}",
        "",
        "<b>Rollar:</b>",
    ]
    for i, p in enumerate(g["players"]):
        em, title, _ = role_of(g, i)
        mark = " ☠️" if not p["alive"] else ""
        lines.append(f"{p['name']} — {em} {title}{mark}")
    lines += ["", "🎉 Siz yutdingiz! <b>+50 🪙</b>" if won else "😔 Siz yutqazdingiz. Yana urinib ko'ring!"]

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔁 Yana o'ynash", callback_data=f"pg:solo:{g['kind']}")],
            [InlineKeyboardButton(text="⬅️ O'yinlar", callback_data="pg:home")],
        ]
    )
    await safe_edit(bot, g, "\n".join(lines), kb)
    await cb.answer("🎉 G'alaba!" if won else "😔 Mag'lubiyat")


def _night_actions(g, target):
    """(kim o'ldiriladi, kim davolanadi) — o'yinchi va botlarning harakatlari."""
    me = g["players"][0]
    kill = heal = None

    if me["role"] == "villain":
        kill = target
    else:
        v = index_alive(g, "villain")
        if v is not None:
            pool = [i for i in alive_ids(g) if i != v]
            kill = random.choice(pool) if pool else None

    if me["role"] == "doctor":
        heal = target
    else:
        d = index_alive(g, "doctor")
        if d is not None:
            heal = random.choice(alive_ids(g))

    return kill, heal


async def _night(cb, bot, g, gid, target):
    check = ""
    if g["players"][0]["role"] == "seer" and target is not None:
        t = g["players"][target]
        bad = role_of(g, target)[2] == "bad"
        check = f"🔎 Tekshiruv: {t['name']} — " + ("🔴 Dahshatli!" if bad else "🟢 Tinch")

    kill, heal = _night_actions(g, target)
    protected = kill is not None and heal == kill
    if kill is not None and not protected:
        g["players"][kill]["alive"] = False
        log = f"💀 {g['players'][kill]['name']} o'ldirildi."
    elif kill is not None:
        log = "🩺 Bu tun qurbon bo'lmadi — kimdir davolandi."
    else:
        log = "🌙 Tun tinch o'tdi."
    if check:
        log += "\n" + check

    if not g["players"][0]["alive"]:
        return await _finish(cb, bot, g, gid, "mafia", log)

    side = end_side(g)
    if side:
        return await _finish(cb, bot, g, gid, side, log)

    g["phase"] = "day"
    g["day_log"] = log
    await safe_edit(bot, g, day_text(g), vote_kb(gid, g))
    await cb.answer()


async def _vote(cb, bot, g, gid, target):
    alive = alive_ids(g)
    votes = {}
    if target is not None:
        votes[target] = 1
    for i in alive:
        if i == 0:
            continue
        pool = [j for j in alive if j != i]
        if not pool:
            continue
        pick = random.choice(pool)
        votes[pick] = votes.get(pick, 0) + 1

    log = "🤷 Hech kim chiqarilmadi."
    if votes:
        top = max(votes.values())
        leaders = [k for k, v in votes.items() if v == top]
        if len(leaders) == 1:
            out = leaders[0]
            g["players"][out]["alive"] = False
            em, title, _ = role_of(g, out)
            log = f"⚖️ {g['players'][out]['name']} chiqarildi. U — {em} <b>{title}</b>."
            if not g["players"][0]["alive"]:
                side = "mafia" if role_of(g, 0)[2] == "good" else "town"
                return await _finish(cb, bot, g, gid, side, log)
        else:
            log = "⚖️ Ovozlar teng bo'ldi — hech kim chiqarilmadi."

    side = end_side(g)
    if side:
        return await _finish(cb, bot, g, gid, side, log)

    g["night"] += 1
    g["phase"] = "night"
    g["day_log"] = log
    await safe_edit(bot, g, night_text(g), night_kb(gid, g))
    await cb.answer()


@router.callback_query(F.data.startswith("sl:"))
async def cb_solo(cb: CallbackQuery, bot: Bot):
    parts = cb.data.split(":")
    if len(parts) != 4:
        return await cb.answer()
    _, gid, act, idx_s = parts
    g = games.get(gid)
    if not g or g.get("type") != "solo":
        return await cb.answer("O'yin tugagan.", show_alert=True)
    if cb.from_user.id != g["user"]:
        return await cb.answer("Bu o'yin sizniki emas.", show_alert=True)

    try:
        idx = int(idx_s)
    except ValueError:
        idx = -1

    if act in ("n", "v") and idx not in alive_ids(g):
        return await cb.answer("Bu o'yinchi endi yo'q.", show_alert=True)

    me = g["players"][0]
    if act == "n":
        if me["role"] == "civil":
            return await cb.answer("Sizning tunda amalingiz yo'q.", show_alert=True)
        if me["role"] in ("villain", "seer") and idx == 0:
            return await cb.answer("O'zingizni tanlay olmaysiz.", show_alert=True)
        if g["phase"] != "night":
            return await cb.answer("Tun allaqachon tugagan.", show_alert=True)
        return await _night(cb, bot, g, gid, idx)

    if act == "sleep":
        if g["phase"] != "night":
            return await cb.answer("Tun allaqachon tugagan.", show_alert=True)
        return await _night(cb, bot, g, gid, None)

    if act == "v":
        if g["phase"] != "day":
            return await cb.answer("Hozir ovoz berish vaqti emas.", show_alert=True)
        return await _vote(cb, bot, g, gid, idx)

    if act == "skip":
        if g["phase"] != "day":
            return await cb.answer("Hozir ovoz berish vaqti emas.", show_alert=True)
        return await _vote(cb, bot, g, gid, None)

    return await cb.answer()
