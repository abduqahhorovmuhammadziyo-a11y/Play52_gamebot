"""X-O o'yini (2 kishi yoki 🤖 botga qarshi, stavka bilan).

Qo'shilish tugmasi YO'Q: o'yinni ochgan odam raqib kutadi, katakni birinchi bosgan boshqa odam
avtomatik raqib bo'ladi (stavkasi o'sha zahoti yechiladi) va birinchi yurish uni (❌).
Yoki lobbida «🤖 Botga qarshi» tugmasi bosilsa, bot ⭕ bo'lib o'ynaydi.

Stavka bazadagi escrow jadvalida ushlab turiladi: g'olib ikkala stavkani oladi,
durang yoki bekor bo'lsa hamma o'z stavkasini qaytarib oladi.
Raqib topilmasa (2 daqiqa) o'yin bekor bo'ladi; yurish vaqti 60 soniya.
"""
import asyncio
import random
import secrets
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
import dm_stats
from database import ensure_user, escrow_pay, escrow_take
from extras import record_result
from state import games, get_game
from utils import display, parse_bet, refund_game, safe_edit, spawn
from game_addons import get_ad_badge, with_game_ad

router = Router()

LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]
XO_SYM = {None: "⬜", 0: "❌", 1: "⭕"}
BOT_ID = 0  # bot o'yinchining ID si (odamlar ID si har doim musbat)


def xo_kb(gid, board, finished=False, lobby=False):
    kb = InlineKeyboardBuilder()
    for i, c in enumerate(board):
        kb.button(text=XO_SYM[c], callback_data="noop" if finished else f"xo:{gid}:{i}")
    kb.adjust(3)
    if lobby:
        kb.row(InlineKeyboardButton(text="🤖 Botga qarshi", callback_data=f"xb:{gid}"))
        kb.row(InlineKeyboardButton(text="❌ Bekor qilish", callback_data=f"xc:{gid}"))
    if finished:
        badge = get_ad_badge()
        kb.row(InlineKeyboardButton(text=f"Reklama. {badge}", url="https://t.me/uuubek01"))
        kb.row(InlineKeyboardButton(text="🎲 Yangi o'yin boshlash", callback_data="g:xo"))
    return kb.as_markup()


def xo_winner(board):
    for a, b, c in LINES:
        if board[a] is not None and board[a] == board[b] == board[c]:
            return board[a]
    return None


def xo_head(g):
    p1, p2 = g["players"]
    return f"❌ <b>{g['names'][p1]}</b> vs <b>{g['names'][p2]}</b> ⭕\n"


def bet_line(g):
    return f"💰 Stavka: <b>{g['bet']}</b> 🪙\n" if g["bet"] else ""


def lobby_text(g):
    host = g["names"][g["host"]]
    return (
        "❌⭕ <b>X-O o'yini</b>\n"
        f"{host} raqib qidiryapti!\n{bet_line(g)}"
        "👇 Istalgan katakni bosing: birinchi bosgan odam raqib bo'ladi va birinchi yuradi.\n"
        "🤖 Yoki «Botga qarshi» tugmasini bosing — yolg'iz mashq qilasiz.\n"
        f"⏱ {config.XO_LOBBY_EXPIRE} soniyada raqib topilmasa, o'yin bekor bo'ladi."
    )


def xo_pay(g, win_id):
    """G'olibga to'lov. Botga qarshi: odam yutsa 2x oladi, yutqazsa stavka yo'qoladi."""
    if g.get("vs_bot"):
        human = g["host"]
        total = 0
        if win_id == BOT_ID:
            escrow_pay(g["gid"], g["chat"], None)  # odamning stavkasi botga ketdi
            dm_stats.record(human, "xo", "bot", False)
            record_result(g["chat"], "xo", [human], [])
        else:
            total = escrow_pay(g["gid"], g["chat"], win_id, extra=g["bet"])
            dm_stats.record(human, "xo", "bot", True)
            record_result(g["chat"], "xo", [human], [human])
        g["paid"].clear()
        return total

    total = escrow_pay(g["gid"], g["chat"], win_id)
    g["paid"].clear()
    record_result(g["chat"], "xo", list(g["players"]), [win_id])  # statistika, vazifa, yutuqlar
    return total


def xo_draw(g):
    """Durang: stavkalar qaytariladi va statistika yoziladi."""
    refund_game(g)
    if g.get("vs_bot"):
        dm_stats.record(g["host"], "xo", "bot", None)
        record_result(g["chat"], "xo", [g["host"]], [])
    else:
        record_result(g["chat"], "xo", list(g["players"]), [])


def _score(board, player, depth=0):
    """Minimax bahosi: bot (1) uchun musbat, odam (0) uchun manfiy."""
    w = xo_winner(board)
    if w == 1:
        return 10 - depth
    if w == 0:
        return depth - 10
    if all(c is not None for c in board):
        return 0
    scores = []
    for i, c in enumerate(board):
        if c is None:
            board[i] = player
            scores.append(_score(board, 1 - player, depth + 1))
            board[i] = None
    return max(scores) if player == 1 else min(scores)


def _bot_cell(board):
    """Bot uchun eng yaxshi katak (yutish, to'sish yoki markaz)."""
    best, cells = -99, []
    for i, c in enumerate(board):
        if c is None:
            board[i] = 1
            s = _score(board, 0, 1)
            board[i] = None
            if s > best:
                best, cells = s, [i]
            elif s == best:
                cells.append(i)
    if not cells:
        return None
    # markaz va burchaklarni biroz afzal ko'ramiz (o'yin qiziqarli bo'lsin)
    for prefer in (4, 0, 2, 6, 8):
        if prefer in cells:
            return prefer
    return random.choice(cells)


def xo_arm(bot: Bot, gid, g, seconds):
    g["stamp"] = g.get("stamp", 0) + 1
    spawn(xo_expire(bot, gid, g, g["stamp"], seconds))


async def xo_expire(bot: Bot, gid, g, stamp, seconds):
    """Raqib kelmasa — o'yin bekor; yurish vaqti o'tsa — texnik mag'lubiyat."""
    await asyncio.sleep(seconds)
    if games.get(gid) is not g or g.get("stamp") != stamp:
        return
    if not g["started"]:  # hali raqib kelmagan
        refund_game(g)
        games.pop(gid, None)
        await safe_edit(
            bot, g, "⌛ Raqib topilmadi, o'yin bekor qilindi." + (" Stavka qaytarildi." if g["bet"] else "")
        )
        return
    p1, p2 = g["players"]
    loser = g["players"][g["turn"]]
    winner = p2 if loser == p1 else p1
    xo_pay(g, winner)
    games.pop(gid, None)
    text = (
        xo_head(g)
        + f"⌛ {g['names'][loser]} vaqtida yurmadi.\n🏆 Yutdi: <b>{g['names'][winner]}</b>"
    )
    if g["bet"]:
        if g.get("vs_bot") and winner == BOT_ID:
            text += f"  (stavka: -{g['bet']} 🪙)"
        else:
            text += f" (+{g['bet']} 🪙)"
    await safe_edit(bot, g, with_game_ad(text), xo_kb(gid, g["board"], True))


async def start_xo(bot: Bot, chat_id, user, bet, vs_bot=False):
    """X-O ochadi. vs_bot=True bo'lsa darhol 🤖 botga qarshi boshlanadi."""
    if vs_bot and bet > config.BOT_MAX_BET:
        return f"🤖 Botga qarshi eng ko'pi {config.BOT_MAX_BET} 🪙 stavka qo'yiladi."
    ensure_user(chat_id, user)
    gid = secrets.token_hex(3)
    if not escrow_take(gid, chat_id, user.id, bet):  # stavka o'yin ochilganda ushlab turiladi
        return "❌ Coin yetarli emas."
    g = {
        "type": "xo",
        "gid": gid,
        "chat": chat_id,
        "bet": bet,
        "host": user.id,
        "players": [user.id],
        "paid": {user.id},
        "names": {user.id: display(chat_id, user)},
        "board": [None] * 9,
        "turn": 0,
        "started": False,
        "msg": None,
        "created": time.time(),
    }
    games[gid] = g

    if vs_bot:
        g["players"] = [user.id, BOT_ID]
        g["names"][BOT_ID] = "🤖 Bot"
        g["started"] = True
        g["vs_bot"] = True
        g["turn"] = 0
        try:
            sent = await bot.send_message(
                chat_id,
                xo_head(g)
                + bet_line(g)
                + f"Navbat: <b>{g['names'][user.id]}</b> (❌)  ⏱ {config.XO_TURN_TIMEOUT} s",
                reply_markup=xo_kb(gid, g["board"]),
            )
        except Exception:
            refund_game(g)
            games.pop(gid, None)
            raise
        g["msg"] = sent.message_id
        xo_arm(bot, gid, g, config.XO_TURN_TIMEOUT)
        return None

    try:
        sent = await bot.send_message(chat_id, lobby_text(g), reply_markup=xo_kb(gid, g["board"], lobby=True))
    except Exception:
        refund_game(g)
        games.pop(gid, None)
        raise
    g["msg"] = sent.message_id
    xo_arm(bot, gid, g, config.XO_LOBBY_EXPIRE)
    return None


@router.message(Command("xo"))
async def cmd_xo(m: Message, command: CommandObject, bot: Bot):
    # lichkada darhol 🤖 botga qarshi o'yin boshlanadi
    err = await start_xo(bot, m.chat.id, m.from_user, parse_bet(command), vs_bot=m.chat.type == "private")
    if err:
        await m.reply(err)


@router.callback_query(F.data.startswith("xc:"))
async def cb_cancel(cb: CallbackQuery, bot: Bot):
    gid = cb.data.split(":")[1]
    g = get_game(gid, "xo")
    if not g or g["started"]:
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Faqat o'yin ochgan odam bekor qila oladi.", show_alert=True)
    refund_game(g)
    games.pop(gid, None)
    await safe_edit(bot, g, "❌ O'yin bekor qilindi." + (" Stavka qaytarildi." if g["bet"] else ""))
    await cb.answer()


@router.callback_query(F.data.startswith("xb:"))
async def cb_xo_bot(cb: CallbackQuery, bot: Bot):
    """🤖 Lobbidan botga qarshi o'ynash."""
    gid = cb.data.split(":")[1]
    g = get_game(gid, "xo")
    if not g or g["started"]:
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Faqat o'yin ochgan odam tanlay oladi.", show_alert=True)
    if g["bet"] > config.BOT_MAX_BET:
        return await cb.answer(
            f"Botga qarshi eng ko'pi {config.BOT_MAX_BET} 🪙 stavka qo'yiladi. "
            "O'yinni bekor qilib (stavka qaytadi), kichikroq stavka bilan qayta oching.",
            show_alert=True,
        )
    g["players"] = [g["host"], BOT_ID]
    g["names"][BOT_ID] = "🤖 Bot"
    g["started"] = True
    g["vs_bot"] = True
    g["turn"] = 0
    xo_arm(bot, gid, g, config.XO_TURN_TIMEOUT)
    try:
        await cb.message.edit_text(
            xo_head(g)
            + bet_line(g)
            + f"Navbat: <b>{g['names'][g['host']]}</b> (❌)  ⏱ {config.XO_TURN_TIMEOUT} s",
            reply_markup=xo_kb(gid, g["board"]),
        )
    except TelegramBadRequest:
        pass
    await cb.answer("🤖 Botga qarshi o'yin boshlandi!")


@router.callback_query(F.data == "noop")
async def cb_noop(cb: CallbackQuery):
    await cb.answer()


async def _xo_check_end(cb: CallbackQuery, bot: Bot, g, gid) -> bool:
    """O'yin tugagan bo'lsa natijani e'lon qiladi va True qaytaradi."""
    head = xo_head(g) + bet_line(g)
    w = xo_winner(g["board"])
    if w is not None:
        win_id = g["players"][w]
        xo_pay(g, win_id)
        text = head + f"🏆 Yutdi: <b>{g['names'][win_id]}</b>"
        if g["bet"]:
            if g.get("vs_bot") and win_id == BOT_ID:
                text += f"  (stavka: -{g['bet']} 🪙)"
            else:
                text += f" (+{g['bet']} 🪙)"
        games.pop(gid, None)
        try:
            await cb.message.edit_text(with_game_ad(text), reply_markup=xo_kb(gid, g["board"], True))
        except TelegramBadRequest:
            pass
        if g.get("vs_bot"):
            await cb.answer("🏆 G'alaba!" if win_id != BOT_ID else "😔 Mag'lubiyat…")
        else:
            await cb.answer()
        return True

    if all(c is not None for c in g["board"]):
        xo_draw(g)
        games.pop(gid, None)
        try:
            await cb.message.edit_text(
                with_game_ad(head + "🤝 <b>Durang!</b>" + (" Stavkalar qaytarildi." if g["bet"] else "")),
                reply_markup=xo_kb(gid, g["board"], True),
            )
        except TelegramBadRequest:
            pass
        await cb.answer("🤝 Durang!")
        return True
    return False


@router.callback_query(F.data.startswith("xo:"))
async def cb_xo(cb: CallbackQuery, bot: Bot):
    _, gid, idx = cb.data.split(":")
    idx = int(idx)
    g = get_game(gid, "xo")
    if not g or not 0 <= idx <= 8:
        return await cb.answer("O'yin tugagan.", show_alert=True)
    uid = cb.from_user.id

    if not g["started"]:
        if uid == g["host"]:
            return await cb.answer("Raqib kutilmoqda… Boshqa odam katakni bosishi kerak.", show_alert=True)
        # katakni birinchi bosgan odam raqib bo'ladi
        ensure_user(g["chat"], cb.from_user)
        if not escrow_take(gid, g["chat"], uid, g["bet"]):  # stavka shu zahoti ushlab turiladi
            return await cb.answer("Coin yetarli emas.", show_alert=True)
        g["players"] = [uid, g["host"]]  # birinchi bosgan ❌ bo'ladi va birinchi yuradi
        g["paid"].add(uid)
        g["names"][uid] = display(g["chat"], cb.from_user)
        g["started"] = True
        g["turn"] = 0
    elif uid not in g["players"]:
        return await cb.answer("Siz bu o'yinda emassiz.", show_alert=True)

    if g["players"][g["turn"]] != uid:
        return await cb.answer("Hozir sizning navbatingiz emas.", show_alert=True)
    if g["board"][idx] is not None:
        return await cb.answer("Bu katak band.", show_alert=True)

    g["board"][idx] = g["turn"]
    if await _xo_check_end(cb, bot, g, gid):
        return

    if g.get("vs_bot"):
        # 🤖 botning yurishi (minimax)
        b = _bot_cell(g["board"])
        if b is not None:
            g["board"][b] = 1
            if await _xo_check_end(cb, bot, g, gid):
                return
        g["turn"] = 0
    else:
        g["turn"] = 1 - g["turn"]

    xo_arm(bot, gid, g, config.XO_TURN_TIMEOUT)
    head = xo_head(g) + bet_line(g)
    try:
        await cb.message.edit_text(
            head + f"Navbat: {g['names'][g['players'][g['turn']]]}  (⏱ {config.XO_TURN_TIMEOUT} s)",
            reply_markup=xo_kb(gid, g["board"]),
        )
    except TelegramBadRequest:
        pass
    await cb.answer()
