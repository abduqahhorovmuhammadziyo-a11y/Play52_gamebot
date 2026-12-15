"""Tosh-Qaychi-Qog'oz (2-8 kishi).

Oqim: /tqq -> boshlovchi kishi sonini tanlaydi -> 🪨✂️📄 tugmalari chiqadi.
«Qo'shilish» tugmasi YO'Q: tugmani birinchi bosgan odam o'zi o'yinchi bo'ladi (stavkasi shu zahoti
ushlab turiladi) va tanlovi yashirin saqlanadi. Son to'lgach hamma tanlovi e'lon qilinadi.
Boshlovchi 👑 bilan belgilanadi. Stavkalar bazadagi escrow jadvalida turadi.
"""
import asyncio
import random
import secrets
import time

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
import dm_stats
from database import ensure_user, escrow_pay, escrow_take
from extras import record_result
from state import games, get_game
from utils import display, parse_bet, refund_game, safe_edit, spawn
from game_addons import end_game_kb, with_game_ad

router = Router()

RPS_EMOJI = {"r": "🪨", "s": "✂️", "p": "📄"}
RPS_BEATS = {"r": "s", "s": "p", "p": "r"}
BOT_ID = 0


def rps_name(g, p):
    """O'yinchi ismi; boshlovchi yonida 👑."""
    return g["names"][p] + (" 👑" if p == g["host"] else "")


def rps_bet_line(g):
    return f"\n💰 Stavka: <b>{g['bet']}</b> 🪙 (har bir o'yinchidan)" if g["bet"] else ""


def rps_size_text(g):
    return (
        "✊✌️✋ <b>Tosh-Qaychi-Qog'oz</b>\n"
        f"👑 Boshlovchi: <b>{g['names'][g['host']]}</b>{rps_bet_line(g)}\n\n"
        "Necha kishilik o'yin bo'lsin? Tanlang 👇"
    )


def rps_size_kb(gid):
    kb = InlineKeyboardBuilder()
    for n in range(2, config.RPS_MAX + 1):
        kb.button(text=f"👥 {n} kishi", callback_data=f"rn:{gid}:{n}")
    kb.button(text="🤖 Botga qarshi", callback_data=f"rb:{gid}")
    kb.button(text="❌ Bekor qilish", callback_data=f"rx:{gid}")
    kb.adjust(4, 3, 1, 1)
    return kb.as_markup()


def rps_lobby_text(g):
    lines = "\n".join(
        f"{'✅' if p in g['choice'] else '⏳'} {i}. {rps_name(g, p)}" for i, p in enumerate(g["players"], 1)
    )
    need = g["size"] - len(g["players"])
    return (
        f"✊✌️✋ <b>Tosh-Qaychi-Qog'oz</b> — {g['size']} kishilik\n"
        f"👑 Boshlovchi: <b>{g['names'][g['host']]}</b>{rps_bet_line(g)}\n\n"
        f"👥 O'yinchilar ({len(g['players'])}/{g['size']}):\n{lines}\n\n"
        f"Yana <b>{need}</b> kishi kerak. Tugmani bossangiz, o'yinga qo'shilasiz — tanlov yashirin!\n"
        f"⏱ {config.RPS_EXPIRE} soniyada to'lmasa o'yin bekor bo'ladi."
    )


def rps_lobby_kb(gid):
    kb = InlineKeyboardBuilder()
    kb.button(text="🪨 Tosh", callback_data=f"rp:{gid}:r")
    kb.button(text="✂️ Qaychi", callback_data=f"rp:{gid}:s")
    kb.button(text="📄 Qog'oz", callback_data=f"rp:{gid}:p")
    kb.button(text="❌ Bekor qilish", callback_data=f"rx:{gid}")
    kb.adjust(3, 1)
    return kb.as_markup()


def rps_pick_kb(gid):
    kb = InlineKeyboardBuilder()
    kb.button(text="🪨 Tosh", callback_data=f"rp:{gid}:r")
    kb.button(text="✂️ Qaychi", callback_data=f"rp:{gid}:s")
    kb.button(text="📄 Qog'oz", callback_data=f"rp:{gid}:p")
    return kb.as_markup()


def rps_round_text(g):
    lines = [f"{'✅' if p in g['choice'] else '⏳'} {rps_name(g, p)}" for p in g["active"]]
    bet = f"  💰 {g['bet']} 🪙" if g["bet"] else ""
    return (
        f"{g.get('prefix', '')}✊✌️✋ <b>{g['round']}-raund</b>{bet}\n"
        f"👑 Boshlovchi: <b>{g['names'][g['host']]}</b>\n\n"
        + "\n".join(lines)
        + f"\n\n⏱ Tanlash uchun {config.RPS_TIMEOUT} soniya. Tanlov yashirin — "
        "hamma tanlagach bot natijani aytadi!"
    )


async def rps_expire(bot: Bot, gid, stamp):
    """Kishi to'lmasa yoki boshlovchi son tanlamasa o'yinni yopadi."""
    g = games.get(gid)
    await asyncio.sleep(config.RPS_EXPIRE)
    if g and games.get(gid) is g and g.get("stamp") == stamp and g["state"] in ("size", "lobby"):
        refund_game(g)  # ushlab turilgan stavkalar qaytariladi
        games.pop(gid, None)
        await safe_edit(bot, g, "⌛ Vaqt tugadi, o'yin bekor qilindi." + (" Stavkalar qaytarildi." if g["bet"] else ""))


def rps_arm_expire(bot: Bot, gid, g):
    g["stamp"] = time.time()
    spawn(rps_expire(bot, gid, g["stamp"]))


async def start_tqq(bot: Bot, chat_id, user, bet, vs_bot=False):
    """O'yin ochadi. vs_bot=True bo'lsa darhol botga qarshi boshlanadi."""
    if vs_bot and bet > config.BOT_MAX_BET:
        return f"🤖 Botga qarshi eng ko'pi {config.BOT_MAX_BET} 🪙 stavka qo'yiladi."
    ensure_user(chat_id, user)
    gid = secrets.token_hex(3)
    if not escrow_take(gid, chat_id, user.id, bet):  # stavka o'yin ochilganda ushlab turiladi
        return "❌ Coin yetarli emas."
    g = {
        "type": "rps",
        "gid": gid,
        "chat": chat_id,
        "bet": bet,
        "host": user.id,
        "size": 0,
        "players": [user.id],
        "paid": {user.id},  # stavkasi ushlab turilgan o'yinchilar
        "names": {user.id: display(chat_id, user), BOT_ID: "🤖 Bot"},
        "state": "size",
        "round": 1,
        "choice": {},
        "msg": None,
        "created": time.time(),
    }
    games[gid] = g
    if vs_bot:
        g["size"] = 2
        g["players"].append(BOT_ID)
        try:
            await rps_start_play(bot, gid)
        except Exception:
            refund_game(g)
            games.pop(gid, None)
            raise
        return None
    try:
        sent = await bot.send_message(chat_id, rps_size_text(g), reply_markup=rps_size_kb(gid))
    except Exception:
        refund_game(g)
        games.pop(gid, None)
        raise
    g["msg"] = sent.message_id
    rps_arm_expire(bot, gid, g)
    return None


@router.message(Command("tqq"))
async def cmd_tqq(m: Message, command: CommandObject, bot: Bot):
    # lichkada darhol botga qarshi o'yin boshlanadi
    err = await start_tqq(bot, m.chat.id, m.from_user, parse_bet(command), vs_bot=m.chat.type == "private")
    if err:
        await m.reply(err)


@router.callback_query(F.data.startswith("rn:"))
async def rps_choose_size(cb: CallbackQuery, bot: Bot):
    _, gid, n = cb.data.split(":")
    g = get_game(gid, "rps")
    if not g or g["state"] != "size":
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Kishi sonini faqat boshlovchi tanlaydi.", show_alert=True)
    g["size"] = max(2, min(int(n), config.RPS_MAX))
    g["state"] = "lobby"
    g["round"] = 1
    g["choice"] = {}
    rps_arm_expire(bot, gid, g)
    await safe_edit(bot, g, rps_lobby_text(g), rps_lobby_kb(gid))
    await cb.answer(f"{g['size']} kishilik o'yin!")


@router.callback_query(F.data.startswith("rx:"))
async def rps_cancel(cb: CallbackQuery, bot: Bot):
    gid = cb.data.split(":")[1]
    g = get_game(gid, "rps")
    if not g or g["state"] not in ("size", "lobby"):
        return await cb.answer("O'yin topilmadi.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Faqat boshlovchi bekor qila oladi.", show_alert=True)
    refund_game(g)
    games.pop(gid, None)
    await safe_edit(bot, g, "❌ O'yin bekor qilindi." + (" Stavka qaytarildi." if g["bet"] else ""))
    await cb.answer()


@router.callback_query(F.data.startswith("rb:"))
async def rps_vs_bot(cb: CallbackQuery, bot: Bot):
    gid = cb.data.split(":")[1]
    g = get_game(gid, "rps")
    if not g or g["state"] not in ("size", "lobby"):
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Faqat boshlovchi tanlay oladi.", show_alert=True)
    if len(g["players"]) != 1:
        return await cb.answer("Botga qarshi faqat yolg'iz o'ynash mumkin.", show_alert=True)
    if g["bet"] > config.BOT_MAX_BET:
        return await cb.answer(
            f"Botga qarshi eng ko'pi {config.BOT_MAX_BET} 🪙 stavka qo'yiladi. "
            "O'yinni bekor qilib (stavka qaytadi), kichikroq stavka bilan qayta oching.",
            show_alert=True,
        )
    g["size"] = 2
    g["players"].append(BOT_ID)
    await cb.answer()
    await rps_start_play(bot, gid)


async def rps_start_play(bot: Bot, gid):
    """Son to'ldi (yoki botga qarshi): 1-raund boshlanadi. Lobbidagi yashirin tanlovlar saqlanadi."""
    g = games.get(gid)
    if not g or g["state"] == "play":
        return
    g["state"] = "play"
    g["active"] = list(g["players"])
    if BOT_ID in g["active"]:
        g["choice"][BOT_ID] = random.choice("rsp")
    g["prefix"] = ""
    spawn(rps_timeout(bot, gid, g["round"]))
    if all(p in g["choice"] for p in g["active"]):
        return await rps_resolve(bot, gid)
    if g.get("msg"):
        await safe_edit(bot, g, rps_round_text(g), rps_pick_kb(gid))
    else:
        sent = await bot.send_message(g["chat"], rps_round_text(g), reply_markup=rps_pick_kb(gid))
        g["msg"] = sent.message_id


async def rps_new_round(bot: Bot, gid, prefix):
    g = games.get(gid)
    if not g:
        return
    g["round"] += 1
    g["choice"] = {}
    g["prefix"] = prefix
    if BOT_ID in g["active"]:
        g["choice"][BOT_ID] = random.choice("rsp")
    rnd = g["round"]
    spawn(rps_timeout(bot, gid, rnd))
    await safe_edit(bot, g, rps_round_text(g), rps_pick_kb(gid))


async def rps_timeout(bot: Bot, gid, rnd):
    await asyncio.sleep(config.RPS_TIMEOUT)
    g = games.get(gid)
    if g and g["state"] == "play" and g["round"] == rnd:
        await rps_resolve(bot, gid)


@router.callback_query(F.data.startswith("rp:"))
async def rps_pick(cb: CallbackQuery, bot: Bot):
    _, gid, pick = cb.data.split(":")
    g = get_game(gid, "rps")
    if not g or g["state"] not in ("lobby", "play"):
        return await cb.answer("O'yin tugagan.", show_alert=True)
    uid = cb.from_user.id

    if g["state"] == "lobby":
        if uid not in g["players"]:  # tugmani birinchi bosgan odam o'yinchi bo'ladi
            if len(g["players"]) >= g["size"]:
                return await cb.answer("O'yin to'lgan.", show_alert=True)
            ensure_user(g["chat"], cb.from_user)
            if not escrow_take(gid, g["chat"], uid, g["bet"]):  # stavka shu zahoti ushlab turiladi
                return await cb.answer("Coin yetarli emas.", show_alert=True)
            g["players"].append(uid)
            g["paid"].add(uid)
            g["names"][uid] = display(g["chat"], cb.from_user)
        if uid in g["choice"]:
            return await cb.answer("Siz allaqachon tanlagansiz.", show_alert=True)
        g["choice"][uid] = pick
        await cb.answer(f"Siz tanladingiz: {RPS_EMOJI[pick]}")
        if len(g["players"]) >= g["size"]:
            await rps_start_play(bot, gid)
        else:
            await safe_edit(bot, g, rps_lobby_text(g), rps_lobby_kb(gid))
        return

    if uid not in g["active"]:
        return await cb.answer("Siz bu raundda ishtirok etmayapsiz.", show_alert=True)
    if uid in g["choice"]:
        return await cb.answer("Siz allaqachon tanlagansiz.", show_alert=True)
    g["choice"][uid] = pick
    complete = all(p in g["choice"] for p in g["active"])
    await cb.answer(f"Siz tanladingiz: {RPS_EMOJI[pick]}")
    if complete:
        await rps_resolve(bot, gid)  # hamma tanladi — bot javoblarni e'lon qiladi
    else:
        await safe_edit(bot, g, rps_round_text(g), rps_pick_kb(gid))


def rps_settle(g, winner):
    """G'olibga to'lov (escrow dan). G'olibning sof foydasini qaytaradi.
    Botga qarshi: odam yutsa stavkasi 2 baravar qaytadi (bot coin to'lamaydi, shuning uchun
    stavka BOT_MAX_BET bilan cheklangan); bot yutsa odamning stavkasi yo'qoladi."""
    bet = g["bet"]
    if not bet:
        return 0
    vs_bot = BOT_ID in g["players"]
    g["paid"].clear()
    if winner == BOT_ID:
        escrow_pay(g["gid"], g["chat"], None)  # odamning stavkasi botga ketdi
        return 0
    total = escrow_pay(g["gid"], g["chat"], winner, extra=bet if vs_bot else 0)
    return total - bet


async def rps_resolve(bot: Bot, gid):
    g = games.get(gid)
    if not g or g["state"] != "play" or g.get("done_round") == g["round"]:
        return
    g["done_round"] = g["round"]
    active = g["active"]
    picked = [p for p in active if p in g["choice"]]
    dropped = [p for p in active if p not in g["choice"]]
    if not picked:
        refund_game(g)
        games.pop(gid, None)
        return await safe_edit(
            bot, g, "⌛ Hech kim tanlamadi. O'yin bekor qilindi." + (" Stavkalar qaytarildi." if g["bet"] else "")
        )

    picks = {p: g["choice"][p] for p in picked}
    result = f"📊 <b>{g['round']}-raund natijasi</b>\n👑 Boshlovchi: <b>{g['names'][g['host']]}</b>\n\n"
    result += "\n".join(f"{rps_name(g, p)}: {RPS_EMOJI[c]}" for p, c in picks.items()) + "\n"
    if dropped:
        result += "\n".join(f"⌛ {rps_name(g, p)}: tanlamadi" for p in dropped) + "\n"
    result += "\n"

    losers = list(dropped)
    kinds = set(picks.values())
    if len(kinds) == 2:
        a, b = sorted(kinds)
        win = a if RPS_BEATS[a] == b else b
        lose = RPS_BEATS[win]
        losers += [p for p, c in picks.items() if c == lose]
        result += f"{RPS_EMOJI[win]} yutdi!\n"
    elif len(picked) > 1:
        result += "🤝 Durang!\n"
    if losers:
        result += "❌ Chiqdi: " + ", ".join(rps_name(g, p) for p in losers) + "\n"

    remaining = [p for p in active if p not in losers]
    if len(remaining) == 1:
        winner = remaining[0]
        prize = rps_settle(g, winner)
        if BOT_ID in g["players"]:  # 🤖 botga qarshi shaxsiy statistika
            dm_stats.record(g["host"], "rps", "bot", winner != BOT_ID)
        else:  # faqat odamlar o'rtasidagi o'yin statistikaga yoziladi
            record_result(g["chat"], "rps", list(g["players"]), [winner])
        games.pop(gid, None)
        text = result + f"\n🏆 <b>G'olib: {rps_name(g, winner)}</b>"
        if winner == BOT_ID:
            if g["bet"]:
                text += f"  (stavka: -{g['bet']} 🪙)"
        elif prize:
            text += f"  (+{prize} 🪙)"
        return await safe_edit(bot, g, with_game_ad(text), end_game_kb("g:tqq"))
    if not remaining:
        refund_game(g)
        games.pop(gid, None)
        return await safe_edit(bot, g, with_game_ad(result + "O'yin tugadi."))
    g["active"] = remaining
    tail = "➡️ Keyingi raund!\n\n" if losers else "🔁 Qayta o'ynaymiz!\n\n"
    await rps_new_round(bot, gid, result + tail)
