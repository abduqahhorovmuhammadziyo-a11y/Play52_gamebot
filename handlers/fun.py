"""🏰 Uylar jangi, 🏆 mavsumlar, 🎁 konkurs, 🎟 lotereya, 🥊 haftalik turnir."""
import re
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message

import config
import v3
import v3ui
from database import ensure_user
from extras import fmt
from utils import parse_duration

router = Router()
GROUPS = {"group", "supergroup"}


@router.message(Command("uylar", "uyjang"), F.chat.type.in_(GROUPS))
async def cmd_houses(m: Message):
    await m.reply(v3.houses_text(m.chat.id))


@router.message(Command("shon", "shonzal"), F.chat.type.in_(GROUPS))
async def cmd_hall(m: Message):
    await m.reply(v3.hall_text(m.chat.id))


# ================================================================== KONKURS
def parse_contest(args):
    """'2h x3 500' / '30m Premium obuna' -> (soniya, g'oliblar, sovg'a_matni) yoki xato matni."""
    parts = (args or "").split(maxsplit=2)
    if len(parts) < 2:
        return None
    sec = parse_duration(parts[0])
    if sec is None:
        return "Vaqtni to'g'ri yozing: 30m, 2h, 1d (masalan: /konkurs 2h 500)."
    if not config.CONTEST_MIN_SEC <= sec <= config.CONTEST_MAX_SEC:
        return f"Konkurs {config.CONTEST_MIN_SEC // 60} daqiqadan 7 kungacha davom etishi mumkin."
    winners, rest = 1, parts[1] if len(parts) == 2 else parts[1] + " " + parts[2]
    mt = re.match(r"^[xX×](\d{1,2})\s+(.+)$", rest)
    if mt:
        winners, rest = int(mt.group(1)), mt.group(2)
    if not 1 <= winners <= config.CONTEST_MAX_WINNERS:
        return f"G'oliblar soni 1 dan {config.CONTEST_MAX_WINNERS} gacha bo'lsin."
    return sec, winners, rest.strip()


CONTEST_HELP = (
    "🎁 <b>Konkurs</b> (adminlar)\n"
    "<code>/konkurs 2h 500</code> — 2 soat, 500 🪙 (sizning hisobingizdan olinadi)\n"
    "<code>/konkurs 1d x3 1000</code> — 3 g'olib, 1000 🪙 teng bo'linadi\n"
    "<code>/konkurs 3h Premium obuna</code> — matnli sovg'a (siz o'zingiz berasiz)\n"
    "Bekor qilish: /konkursbekor"
)


@router.message(Command("konkurs"), F.chat.type.in_(GROUPS))
async def cmd_contest(m: Message, command: CommandObject, bot: Bot):
    if not await v3ui.admin_guard(m, bot):
        return
    cid = m.chat.id
    if v3.contest_open(cid):
        return await m.reply("🎁 Guruhda konkurs allaqachon davom etmoqda. Bekor qilish: /konkursbekor")
    p = parse_contest(command.args)
    if p is None:
        return await m.reply(CONTEST_HELP)
    if isinstance(p, str):
        return await m.reply(p)
    sec, winners, rest = p
    coins, prize = v3.parse_prize(rest)
    if not prize or len(prize) > 100:
        return await m.reply("Sovg'a matnini yozing (100 belgigacha).")
    if coins and (coins > config.CONTEST_MAX_COINS or v3ui.is_anonymous(m)):
        return await m.reply(
            f"Coin sovg'a {config.CONTEST_MAX_COINS} 🪙 gacha va anonim bo'lmagan admindan bo'lishi kerak."
        )
    if coins and coins < winners:
        return await m.reply("Coin g'oliblar sonidan kam bo'lmasin.")
    host = m.from_user
    ensure_user(cid, host)
    cons = v3.contest_create(cid, host.id, host.full_name, prize, coins, winners, int(time.time()) + sec)
    if not cons:
        return await m.reply(f"Sizda {fmt(coins)} 🪙 yo'q. Coin sovg'a boshlovchining hisobidan olinadi.")
    c = v3.contest_get(cons)
    sent = await m.answer(v3ui.contest_text(c, 0), reply_markup=v3ui.contest_kb(cons, 0))
    from database import db

    db("UPDATE contests SET msg_id=? WHERE id=?", (sent.message_id, cons))


@router.message(Command("konkursbekor"), F.chat.type.in_(GROUPS))
async def cmd_contest_cancel(m: Message, bot: Bot):
    if not await v3ui.admin_guard(m, bot):
        return
    c = v3.contest_open(m.chat.id)
    if not c:
        return await m.reply("Faol konkurs yo'q.")
    v3.contest_cancel(c["id"])
    await m.reply("❌ Konkurs bekor qilindi." + (" Coin boshlovchiga qaytarildi." if c["coins"] else ""))


@router.callback_query(F.data.startswith("kq:"))
async def cb_contest(cb: CallbackQuery):
    try:
        cid = int(cb.data.split(":")[1])
    except ValueError:
        return await cb.answer()
    c = v3.contest_get(cid)
    if not c or c["chat_id"] != cb.message.chat.id:
        return await cb.answer("Konkurs topilmadi.", show_alert=True)
    ensure_user(c["chat_id"], cb.from_user)
    st = v3.contest_join(cid, cb.from_user.id, cb.from_user.full_name)
    if st == "closed":
        return await cb.answer("Konkurs yakunlangan.", show_alert=True)
    if st == "dup":
        return await cb.answer("Siz allaqachon qatnashyapsiz ✅", show_alert=True)
    await cb.answer("🎉 Qatnashyapsiz! Omad!")
    try:
        await cb.message.edit_reply_markup(reply_markup=v3ui.contest_kb(cid, v3.contest_count(cid)))
    except TelegramBadRequest:
        pass


# ================================================================== LOTEREYA
@router.message(Command("lotereya"), F.chat.type.in_(GROUPS))
async def cmd_lottery(m: Message, command: CommandObject, bot: Bot):
    cid = m.chat.id
    args = (command.args or "").split()
    if args and args[0].lower() in ("ochish", "och", "yangi"):
        if not await v3ui.pro_guard(m, bot, "Lotereya"):
            return
        if v3.lottery_open(cid):
            return await m.reply("🎟 Lotereya allaqachon davom etmoqda.")
        try:
            price, sec = int(args[1]), parse_duration(args[2] if len(args) > 2 else "24h")
            assert sec is not None
        except (IndexError, ValueError, AssertionError):
            return await m.reply("Format: <code>/lotereya ochish 50 24h</code> (chipta narxi va davomiyligi)")
        if not config.LOTTERY_MIN_PRICE <= price <= config.LOTTERY_MAX_PRICE:
            return await m.reply(f"Chipta narxi {config.LOTTERY_MIN_PRICE}–{config.LOTTERY_MAX_PRICE} 🪙 bo'lsin.")
        if not 3600 <= sec <= 7 * 86400:
            return await m.reply("Lotereya 1 soatdan 7 kungacha davom etishi mumkin.")
        lid = v3.lottery_create(cid, m.from_user.id if m.from_user else 0, price, int(time.time()) + sec)
        lot = v3.lottery_get(lid)
        sent = await m.answer(v3ui.lottery_text(lot), reply_markup=v3ui.lottery_kb(lot))
        from database import db

        db("UPDATE lotteries SET msg_id=? WHERE id=?", (sent.message_id, lid))
        return
    lot = v3.lottery_open(cid)
    if not lot:
        return await m.reply(
            "🎟 Hozir lotereya yo'q.\nAdmin (👑 Pro): <code>/lotereya ochish 50 24h</code> — chipta narxi va davomiyligi."
        )
    sent = await m.answer(v3ui.lottery_text(lot), reply_markup=v3ui.lottery_kb(lot))
    from database import db

    db("UPDATE lotteries SET msg_id=? WHERE id=?", (sent.message_id, lot["id"]))  # tugmali xabar yangilanadi


@router.callback_query(F.data.startswith("lt:"))
async def cb_lottery(cb: CallbackQuery):
    try:
        _, lid_s, n_s = cb.data.split(":")
        lid, n = int(lid_s), int(n_s)
    except ValueError:
        return await cb.answer()
    lot = v3.lottery_get(lid)
    if not lot or lot["chat_id"] != cb.message.chat.id or n not in (1, 5, 10):
        return await cb.answer("Lotereya topilmadi.", show_alert=True)
    ensure_user(lot["chat_id"], cb.from_user)
    st, msg = v3.lottery_buy(lid, cb.from_user.id, cb.from_user.full_name, n)
    await cb.answer(msg, show_alert=st != "ok")
    if st == "ok":
        try:
            await cb.message.edit_text(v3ui.lottery_text(v3.lottery_get(lid)), reply_markup=v3ui.lottery_kb(lot))
        except TelegramBadRequest:
            pass


# ================================================================== TURNIR
@router.message(Command("turnir"), F.chat.type.in_(GROUPS))
async def cmd_tourn(m: Message, command: CommandObject, bot: Bot):
    cid = m.chat.id
    args = (command.args or "").split()
    if args and args[0].lower() in ("on", "yoq", "off", "ochir"):
        if not await v3ui.pro_guard(m, bot, "Haftalik turnir"):
            return
        if args[0].lower() in ("off", "ochir"):
            v3.tourn_set(cid, v3.tourn_cfg(cid)[0], False)
            return await m.reply("🥊 Turnir o'chirildi (yozilganlar to'lovi hafta yakunida qaytariladi).")
        try:
            fee = int(args[1])
            assert 10 <= fee <= config.TOURN_MAX_FEE
        except (IndexError, ValueError, AssertionError):
            return await m.reply(f"Format: <code>/turnir on 50</code> (kirish 10–{config.TOURN_MAX_FEE} 🪙)")
        v3.tourn_set(cid, fee, True)
        return await m.reply(
            f"🥊 Haftalik turnir yoqildi! Kirish: {fee} 🪙.\nYozilish: /turnir", reply_markup=v3ui.tourn_kb(cid)
        )
    await m.reply(v3.tourn_text(cid), reply_markup=v3ui.tourn_kb(cid) if v3.tourn_cfg(cid)[1] else None)


@router.callback_query(F.data.startswith("gt:"))
async def cb_tourn(cb: CallbackQuery):
    try:
        cid = int(cb.data.split(":")[1])
    except ValueError:
        return await cb.answer()
    if cid != cb.message.chat.id:
        return await cb.answer()
    ensure_user(cid, cb.from_user)
    st, msg = v3.tourn_join(cid, cb.from_user.id, cb.from_user.full_name)
    await cb.answer(msg, show_alert=True)
