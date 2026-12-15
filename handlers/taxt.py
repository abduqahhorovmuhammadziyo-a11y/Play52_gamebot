from errlog import swallow
from game_addons import end_game_kb, with_game_ad
"""🏰 MAFIYA: TAXTLAR O'YINI — 5-12 kishilik guruh o'yini (eski «Mafia» yonida turadi).

Tomonlar:
  Yetti Qirollik sodiqlari: Oddiy xalq, Maester, Varys, Qirol Qo'li, Tungi Qorovul, Qarg'a xabarchisi
  Tun Qiroli qo'shini:      Tun Qiroli (boshliq), Oq yurar
  Yakka o'yinchi:           Ajdarlar malikasi

Oqim: /taxt [stavka] -> «Qo'shilish» -> rollar LICHKADA yuboriladi -> TUN (lichkada tugma bilan harakat) ->
KUN: natija, muhokama, Temir Taxt kengashida ovoz berish -> g'olib aniqlanguncha takrorlanadi.
Stavka (ixtiyoriy) escrow da turadi: g'oliblar jamg'armani teng bo'lishadi, bekor/durang bo'lsa hamma qaytarib oladi.
Uylar: /uy — o'yinchi uyini tanlaydi (Stark 🐺, Lannister 🦁, ...), lobbida va profilda ko'rinadi.
"""
import asyncio
import html
import logging
import random
import secrets
import time
from collections import Counter

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from database import DB, db, ensure_user, escrow_refund_one, escrow_split, escrow_take
import cards
import taxtshop
import taxtui
from state import games, get_game
from utils import display, is_admin, parse_bet, refund_game, safe_edit, spawn

router = Router()


def cfg(name, default):
    """Sozlama config.py da bo'lmasa, standart qiymat ishlatiladi."""
    return getattr(config, name, default)


# ================================================================== UYLAR
HOUSES = {
    "stark": ("🐺", "Stark"),
    "lannister": ("🦁", "Lannister"),
    "targaryen": ("🐉", "Targaryen"),
    "baratheon": ("🦌", "Baratheon"),
    "tyrell": ("🌹", "Tyrell"),
    "martell": ("☀️", "Martell"),
    "greyjoy": ("🦑", "Greyjoy"),
    "arryn": ("🦅", "Arryn"),
    "tully": ("🐟", "Tully"),
    "mormont": ("🐻", "Mormont"),
}

DB.execute("CREATE TABLE IF NOT EXISTS houses(user_id INTEGER PRIMARY KEY, house TEXT)")
DB.commit()


def get_house(uid):
    r = db("SELECT house FROM houses WHERE user_id=?", (uid,)).fetchone()
    return r["house"] if r and r["house"] in HOUSES else None


def set_house(uid, key):
    db(
        "INSERT INTO houses(user_id,house) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET house=excluded.house",
        (uid, key),
    )


def house_icon(uid):
    h = get_house(uid)
    return HOUSES[h][0] if h else ""


def house_line(uid):
    """Profil uchun: «🏰 Uy: 🐺 Stark» yoki bo'sh."""
    h = get_house(uid)
    frame, title = taxtshop.used(uid, "frame") or "", taxtshop.used(uid, "title")
    line = f"🏰 Uy: <b>{frame}{HOUSES[h][0]}{frame} {HOUSES[h][1]}</b>\n" if h else ""
    return line + (f"🎖 Unvon: <b>{title}</b>\n" if title else "")


def houses_kb(uid):
    kb = InlineKeyboardBuilder()
    for key, (icon, name) in HOUSES.items():
        kb.button(text=f"{icon} {name}", callback_data=f"uy:{uid}:{key}")
    kb.adjust(2)
    return kb.as_markup()


@router.message(Command("uy"))
async def cmd_house(m: Message, command: CommandObject):
    arg = (command.args or "").strip().lower()
    if arg in HOUSES:
        set_house(m.from_user.id, arg)
        return await m.reply(f"🏰 Sizning uyingiz: <b>{HOUSES[arg][0]} {HOUSES[arg][1]}</b>")
    cur = get_house(m.from_user.id)
    now = f"Hozirgi uyingiz: <b>{HOUSES[cur][0]} {HOUSES[cur][1]}</b>\n" if cur else ""
    await m.reply(f"🏰 <b>Uyingizni tanlang</b>\n{now}Gerb Taxtlar o'yini lobbisida va profilda ko'rinadi.", reply_markup=houses_kb(m.from_user.id))


@router.callback_query(F.data.startswith("uy:"))
async def cb_house(cb: CallbackQuery):
    try:
        _, uid_s, key = cb.data.split(":")
        owner = int(uid_s)
    except ValueError:
        return await cb.answer()
    if cb.from_user.id != owner:
        return await cb.answer("Bu tugma boshqa odam uchun. O'zingiz /uy yozing.", show_alert=True)
    if key not in HOUSES:
        return await cb.answer()
    set_house(owner, key)
    try:
        await cb.message.edit_text(f"🏰 Sizning uyingiz: <b>{HOUSES[key][0]} {HOUSES[key][1]}</b>")
    except TelegramBadRequest:
        pass
    await cb.answer("Uy tanlandi!")


# ================================================================== ROLLAR
ROLES = {
    "nk": ("❄️", "Tun Qiroli"),
    "walker": ("🧊", "Oq yurar"),
    "maester": ("⚕️", "Maester"),
    "varys": ("🕸", "Varys"),
    "hand": ("👑", "Qirol Qo'li"),
    "watch": ("🛡", "Tungi Qorovul"),
    "raven": ("🐦‍⬛", "Qarg'a xabarchisi"),
    "civ": ("🏘", "Oddiy xalq"),
    "dragon": ("🐉", "Ajdarlar malikasi"),
}
ARMY = ("nk", "walker")
ACT = ("nk", "walker", "maester", "varys", "watch", "raven", "dragon")  # tunda harakat qiladigan rollar
OPTIONAL = ("raven", "dragon")  # «o'tkazib yuborish» mumkin, kutilmasa jazolanmaydi
SIDE_NAMES = {
    "loyal": "Yetti Qirollik sodiqlari",
    "army": "Tun Qiroli qo'shini",
    "dragon": "Yakka o'yinchi (Ajdarlar malikasi)",
}
ROLE_INFO = {
    "nk": "Har tun qurbonni tanlaysiz. Oq yurarlar ham ovoz beradi; ovozlar teng bo'lsa, sizning tanlovingiz hal qiladi.",
    "walker": "Tun Qiroli bilan birga har tun qurbon tanlashda ovoz berasiz.",
    "maester": "Har tun bittani davolaysiz: unga hujum bo'lsa, u o'lmaydi. O'zingizni ham davolay olasiz, lekin ketma-ket ikki tun bir odamni emas.",
    "varys": "Har tun bittaning qaysi tomonligini bilib olasiz (sodiqlar, Tun qo'shini yoki yakka o'yinchi).",
    "hand": "Bir marta Temir Taxt kengashida ovozingiz 2 baravar hisoblanadi. Ovoz berish boshlanganda sizdan lichkada so'raladi.",
    "watch": "Har tun bittani himoya qilasiz (o'zingizni emas): unga hujum bo'lsa, uning o'rniga siz halok bo'lasiz.",
    "raven": "Har tun bittaga yashirin xabar yuborasiz (200 belgigacha). Jo'natuvchi noma'lum qoladi.",
    "civ": "Tungi harakatingiz yo'q. Kunduzi muhokama qiling va Temir Taxt kengashida ovoz bering.",
    "dragon": "Yakka o'ynaysiz: faqat o'zingiz tirik qolsangiz yutasiz. Har tun bittani «Dracarys» bilan yoqishingiz mumkin (butun o'yinda {burns} marta).",
}
PROMPTS = {
    "nk": "❄️ Kim bu tunda halok bo'ladi?",
    "walker": "🧊 Qurbon uchun ovoz bering:",
    "maester": "⚕️ Kimni davolaysiz?",
    "varys": "🕸 Kimning tomonini bilmoqchisiz?",
    "watch": "🛡 Kimni himoya qilasiz?",
    "raven": "🐦‍⬛ Kimga yashirin xabar yuborasiz?",
    "dragon": "🔥 «Dracarys»! Kimni yoqasiz?",
}

PLAN = {
    5: ["nk", "maester", "varys", "civ", "civ"],
    6: ["nk", "maester", "varys", "hand", "civ", "civ"],
    7: ["nk", "walker", "maester", "varys", "hand", "civ", "civ"],
    8: ["nk", "walker", "dragon", "maester", "varys", "hand", "civ", "civ"],
    9: ["nk", "walker", "dragon", "maester", "varys", "hand", "watch", "civ", "civ"],
    10: ["nk", "walker", "walker", "dragon", "maester", "varys", "hand", "watch", "raven", "civ"],
    11: ["nk", "walker", "walker", "dragon", "maester", "varys", "hand", "watch", "raven", "civ", "civ"],
    12: ["nk", "walker", "walker", "walker", "dragon", "maester", "varys", "hand", "watch", "raven", "civ", "civ"],
}


def rname(role):
    e, n = ROLES[role]
    return f"{e} {n}"


def side_of(role):
    return "army" if role in ARMY else ("dragon" if role == "dragon" else "loyal")


# ====================================================== sof mantiq (Telegramsiz)
def role_plan(n):
    if n < 5:
        return PLAN[5][:n]
    return list(PLAN[min(n, 12)])


def assign_roles(players):
    plan = role_plan(len(players))
    random.shuffle(plan)
    return dict(zip(players, plan))


def resolve_night(roles, alive, actions):
    """Tun natijasi. actions: {harakat qilgan: nishon (0 — o'tkazib yuborgan)}.
    Qaytaradi: deaths [(o'lgan, sabab, himoyalangan)], healed (kimdir davolandi), victim, burn, checks [(varys, nishon, tomon)].
    Sabab: army | dragon | guard (Tungi Qorovul boshqa odam o'rniga halok bo'ldi)."""
    A = set(alive)

    def tgt(u):
        t = actions.get(u)
        return t if t in A else None

    heals = {tgt(u) for u in alive if roles[u] == "maester" and tgt(u)}
    guards = {u: tgt(u) for u in alive if roles[u] == "watch" and tgt(u) and tgt(u) != u}
    votes, nk_vote = Counter(), None
    for u in alive:
        if roles[u] in ARMY and tgt(u):
            votes[tgt(u)] += 1
            if roles[u] == "nk":
                nk_vote = tgt(u)
    victim = None
    if votes:
        top = max(votes.values())
        leaders = [t for t, v in votes.items() if v == top]
        victim = nk_vote if nk_vote in leaders else random.choice(leaders)
    burn = next((tgt(u) for u in alive if roles[u] == "dragon" and tgt(u)), None)

    deaths, dead, healed = [], set(), False
    for cause, t in (("army", victim), ("dragon", burn)):
        if t is None:
            continue
        if t in heals:
            healed = True
            continue
        guard = next((g for g, gt in guards.items() if gt == t and g not in dead), None)
        if guard is not None:
            dead.add(guard)
            deaths.append((guard, "guard", t))
            continue
        if t not in dead:
            dead.add(t)
            deaths.append((t, cause, None))
    checks = [(u, tgt(u), side_of(roles[tgt(u)])) for u in alive if roles[u] == "varys" and tgt(u)]
    return {"deaths": deaths, "healed": healed, "victim": victim, "burn": burn, "checks": checks}


def tally(votes, weights=None):
    """votes: {ovoz beruvchi: nishon yoki 0}. Chiqarib yuboriladigan odam yoki None. Ikkinchi qiymat — hisob."""
    c = Counter()
    for voter, t in votes.items():
        c[t] += (weights or {}).get(voter, 1)
    if not c:
        return None, c
    top = max(c.values())
    leaders = [t for t, v in c.items() if v == top]
    if len(leaders) != 1 or leaders[0] == 0:
        return None, c
    return leaders[0], c


def check_win(roles, alive, burns_left=1):
    """'loyal' / 'army' / 'dragon' / 'draw' / None."""
    army = [p for p in alive if roles[p] in ARMY]
    drag = [p for p in alive if roles[p] == "dragon"]
    if not army and not drag:
        return "loyal"
    if len(alive) == 1 and drag:
        return "dragon"
    if army and len(army) >= len(alive) - len(army):
        return "army"
    if drag and not army and len(alive) == 2 and burns_left <= 0:
        return "draw"  # ajdar qurolsiz, ikkovi qoldi: hech kim yuta olmaydi
    return None


# ============================================================ yordamchilar
def nm(g, uid):
    return g["names"].get(uid, "?")


def alive_lines(g):
    return "\n".join(f"{i}. {nm(g, p)}" for i, p in enumerate(g["alive"], 1))


def bet_line(g):
    return f"\n💰 Stavka: <b>{g['bet']}</b> 🪙 (g'oliblar jamg'armani bo'lishadi)" if g["bet"] else ""


def live(g):
    return games.get(g["gid"]) is g and g["state"] != "cancelled"


async def say(bot: Bot, g, text, kb=None):
    return await bot.send_message(g["chat"], text, reply_markup=kb)


async def dm(bot: Bot, uid, text, kb=None):
    try:
        return await bot.send_message(uid, text, reply_markup=kb)
    except (TelegramForbiddenError, TelegramBadRequest):
        return None


async def wait_ev(g, seconds):
    try:
        await asyncio.wait_for(g["ev"].wait(), seconds)
    except asyncio.TimeoutError:
        pass


async def photo(bot, chat_id, title, lines=(), caption=None, kb=None, **style):
    """Rasm yuboradi; xato bo'lsa False (o'yin to'xtamaydi)."""
    try:
        image = await asyncio.to_thread(cards.card, title, lines, **style)
        await bot.send_photo(chat_id, image, caption=caption, reply_markup=kb)
        return True
    except Exception:
        logging.warning("Rasm yuborilmadi", exc_info=True)
        return False


def role_short(g, uid):
    role = g["roles"][uid]
    goal, act = taxtui.SHORT[role]
    text = f"Siz: {rname(role)}\nMaqsad: {goal}\nIsh: {act}"
    if role in ARMY:
        mates = [nm(g, x) for x in g["alive"] if x != uid and g["roles"][x] in ARMY]
        if mates:
            text += "\nSherik: " + ", ".join(mates)
    return text


async def board(bot: Bot, g):
    async with g["lock"]:
        if live(g) and g["state"] != "end":
            await safe_edit(bot, g, taxtui.board_text(g, rname, actors_now(g)), taxtui.board_kb(g))


async def new_board(bot: Bot, g, seconds):
    """Faza almashganda doska chatning pastiga qayta yuboriladi, eskisi o'chiriladi."""
    async with g["lock"]:
        g["end"] = time.time() + seconds
        old = g["msg"]
        try:
            sent = await bot.send_message(g["chat"], taxtui.board_text(g, rname, actors_now(g)), reply_markup=taxtui.board_kb(g))
            g["msg"] = sent.message_id
            await bot.delete_message(g["chat"], old)
        except Exception:
            logging.warning("Doska yangilanmadi", exc_info=True)


# ================================================================ LOBBI
def lobby_text(g):
    names = "\n".join(f"{i}. {nm(g, p)}" + (" 👑" if p == g["host"] else "") for i, p in enumerate(g["players"], 1))
    left = max(0, int(g["deadline"] - time.time()))
    return (
        f"🏰 <b>{html.escape(g.get('title') or "MAFIYA: TAXTLAR O'YINI")}</b>\n"
        "Yetti Qirollik, Tun Qiroli va Ajdarlar malikasi jang qilmoqda!\n"
        f"👑 Boshlovchi: <b>{nm(g, g['host'])}</b>{bet_line(g)}\n\n"
        f"👥 O'yinchilar ({len(g['players'])}/{cfg('TAXT_MAX', 12)}), kamida {cfg('TAXT_MIN', 5)} kishi kerak:\n{names}\n\n"
        "«Qo'shilish» ni bosing. Rollar <b>lichkada</b> yuboriladi, shuning uchun botni oldindan ishga tushirgan "
        "bo'lishingiz kerak (bot o'zi yo'l ko'rsatadi). Uyingizni tanlash: /uy, qoidalar: /taxtqoida\n"
        f"⏱ Taxminan {left // 60}:{left % 60:02d} dan keyin o'yin o'zi boshlanadi."
    )


def lobby_kb(gid):
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Qo'shilish", callback_data=f"tj:{gid}")
    kb.button(text="🚪 Chiqish", callback_data=f"tl:{gid}")
    kb.button(text="▶️ Boshlash", callback_data=f"ts:{gid}")
    kb.button(text="❌ Bekor qilish", callback_data=f"tx:{gid}")
    kb.button(text="⏱ +1 daqiqa", callback_data=f"te:{gid}")
    kb.button(text="📖 Qo'llanma", callback_data="tg:new")
    kb.adjust(2)
    return kb.as_markup()


async def refresh_lobby(bot: Bot, g):
    if g["state"] == "lobby":
        await safe_edit(bot, g, lobby_text(g), lobby_kb(g["gid"]))


def pname(chat_id, user):
    icon = house_icon(user.id)
    frame, title = taxtshop.used(user.id, "frame"), taxtshop.used(user.id, "title")
    if frame:
        icon = f"{frame}{icon}{frame}"
    return (icon + " " if icon else "") + display(chat_id, user) + (f" «{title}»" if title else "")


async def start_taxt(bot: Bot, chat_id, user, bet):
    if any(x["type"] in ("taxt", "mafia") and x["chat"] == chat_id for x in games.values()):
        return "🎭 Bu guruhda mafia o'yini allaqachon bor."
    if bet > cfg("TAXT_MAX_BET", 500):
        return f"❌ Taxtlar o'yinida eng ko'p stavka {cfg('TAXT_MAX_BET', 500)} 🪙."
    ensure_user(chat_id, user)
    gid = secrets.token_hex(3)
    if not escrow_take(gid, chat_id, user.id, bet):
        return "❌ Coin yetarli emas."
    g = {
        "type": "taxt",
        "gid": gid,
        "chat": chat_id,
        "bet": bet,
        "host": user.id,
        "players": [user.id],
        "names": {user.id: pname(chat_id, user)},
        "roles": {},
        "alive": [],
        "state": "lobby",
        "round": 0,
        "actions": {},
        "raven_wait": {},
        "votes": {},
        "skip": set(),
        "afk": {},
        "last_heal": None,
        "burns_left": cfg("TAXT_BURNS", 3),
        "hand_used": False,
        "hand_double": False,
        "score": Counter(),
        "news": "",
        "flavor": "",
        "end": 0,
        "lock": asyncio.Lock(),
        "prompts": {},
        "ev": asyncio.Event(),
        "start_ev": asyncio.Event(),
        "deadline": time.time() + cfg("TAXT_LOBBY", 120),
        "msg": None,
        "created": time.time(),
    }
    games[gid] = g
    g["title"] = taxtshop.used(user.id, "lobby") if taxtshop.owns(user.id, "lobby") else None
    try:
        await photo(bot, chat_id, g["title"] or "Taxtlar o'yini", ["Jangga qo'shiling!"], house=get_house(user.id), height=400)
        sent = await bot.send_message(chat_id, lobby_text(g), reply_markup=lobby_kb(gid))
    except Exception:
        refund_game(g)
        games.pop(gid, None)
        raise
    g["msg"] = sent.message_id
    spawn(run_game(bot, gid))
    return None


@router.message(Command("taxt", "taxtlar"))
async def cmd_taxt(m: Message, command: CommandObject, bot: Bot):
    if m.chat.type == "private":
        from handlers.solo import start_solo

        err = await start_solo(bot, m.chat.id, m.from_user, "taxt")
        if err:
            await m.answer(err)
        return
    err = await start_taxt(bot, m.chat.id, m.from_user, parse_bet(command))
    if err:
        await m.reply(err)


def rules_text():
    return (
        "🏰 <b>Mafiya: Taxtlar o'yini — qoidalar</b>\n\n"
        f"👥 {cfg('TAXT_MIN', 5)}-{cfg('TAXT_MAX', 12)} kishi. Hamma yashirin rol oladi (lichkada).\n\n"
        "<b>Yetti Qirollik sodiqlari</b> 🏘\n"
        "🏘 Oddiy xalq — kunduzi ovoz beradi\n"
        "⚕️ Maester — har tun bittani davolaydi (o'limdan saqlaydi)\n"
        "🕸 Varys — har tun bittaning qaysi tomonligini aniqlaydi\n"
        "👑 Qirol Qo'li — bir marta ovozi 2 baravar hisoblanadi\n"
        "🛡 Tungi Qorovul — har tun bittani himoya qiladi (o'zini emas), hujumda uning o'rniga halok bo'ladi\n"
        "🐦‍⬛ Qarg'a xabarchisi — bittaga yashirin xabar yuboradi\n\n"
        "<b>Tun Qiroli qo'shini</b> ❄️\n"
        "❄️ Tun Qiroli — boshliq, har tun qurbonni tanlaydi\n"
        "🧊 Oq yurar — qurbon tanlashda ovoz beradi\n\n"
        "<b>Yakka o'yinchi</b>\n"
        f"🐉 Ajdarlar malikasi — faqat o'zi qolsagina yutadi; «Dracarys» bilan bittani yoqadi (o'yinda {cfg('TAXT_BURNS', 3)} marta)\n\n"
        f"🌙 Tun {cfg('TAXT_NIGHT', 45)} soniya (lichkada). ☀️ Kun: {cfg('TAXT_DISCUSS', 60)} soniya muhokama, keyin "
        f"{cfg('TAXT_VOTE', 30)} soniya Temir Taxt kengashida ovoz berish.\n"
        "🏆 Sodiqlar: Tun qo'shini va Ajdarlar malikasi yo'q qilinsa yutadi. Tun qo'shini: soni qolganlarga tenglashsa yutadi.\n"
        f"😴 {cfg('TAXT_AFK_NIGHTS', 2)} tun ketma-ket harakat qilmagan rol egasi chiqariladi.\n"
        "💰 Stavka: <code>/taxt 50</code> — g'oliblar jamg'armani teng bo'lishadi.\n"
        "🏰 Uy tanlash: /uy. To'xtatish: /taxttugat (boshlovchi yoki admin)."
    )


@router.message(Command("taxtqoida"))
async def cmd_rules(m: Message):
    await m.answer(rules_text())


@router.message(Command("taxttugat"))
async def cmd_stop(m: Message, bot: Bot):
    g = next((x for x in games.values() if x["type"] == "taxt" and x["chat"] == m.chat.id), None)
    if not g:
        return await m.reply("Bu guruhda Taxtlar o'yini yo'q.")
    if m.from_user.id != g["host"] and not await is_admin(bot, m.chat.id, m.from_user.id):
        return await m.reply("⛔ Faqat boshlovchi yoki admin to'xtata oladi.")
    await abort(bot, g, "🛑 O'yin to'xtatildi." + (" Stavkalar qaytarildi." if g["bet"] else ""))


async def abort(bot: Bot, g, text):
    if g["state"] == "cancelled":
        return
    g["state"] = "cancelled"
    refund_game(g)
    games.pop(g["gid"], None)
    g["ev"].set()
    g["start_ev"].set()
    try:
        await say(bot, g, text)
    except Exception:
        swallow()


@router.callback_query(F.data.startswith("tj:"))
async def cb_join(cb: CallbackQuery, bot: Bot):
    g = get_game(cb.data.split(":")[1], "taxt")
    if not g or g["state"] != "lobby":
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    uid = cb.from_user.id
    if uid in g["players"]:
        return await cb.answer("Siz allaqachon qo'shilgansiz.", show_alert=True)
    if len(g["players"]) >= cfg("TAXT_MAX", 12):
        return await cb.answer("O'yin to'lgan.", show_alert=True)
    # rol lichkaga yuboriladi: avval bot odamga yoza olishini tekshiramiz (stavka yechilmasdan oldin)
    ok = await dm(bot, uid, "✅ Siz 🏰 Taxtlar o'yiniga qo'shilyapsiz. Rolingiz shu yerga yuboriladi.")
    if not ok:
        me = await bot.me()
        return await cb.answer(
            "Avval botni ishga tushiring, keyin «Qo'shilish» ni qayta bosing.",
            show_alert=False,
            url=f"https://t.me/{me.username}?start=mafia",
        )
    ensure_user(g["chat"], cb.from_user)
    if not escrow_take(g["gid"], g["chat"], uid, g["bet"]):
        return await cb.answer("Coin yetarli emas.", show_alert=True)
    g["players"].append(uid)
    g["names"][uid] = pname(g["chat"], cb.from_user)
    await cb.answer("Qo'shildingiz! 🏰")
    await refresh_lobby(bot, g)


@router.callback_query(F.data.startswith("tl:"))
async def cb_leave(cb: CallbackQuery, bot: Bot):
    g = get_game(cb.data.split(":")[1], "taxt")
    if not g or g["state"] != "lobby":
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    uid = cb.from_user.id
    if uid == g["host"]:
        return await cb.answer("Boshlovchi chiqa olmaydi. «Bekor qilish» ni bosing.", show_alert=True)
    if uid not in g["players"]:
        return await cb.answer("Siz o'yinda emassiz.", show_alert=True)
    g["players"].remove(uid)
    escrow_refund_one(g["gid"], uid)
    await cb.answer("Chiqdingiz. Stavka qaytarildi." if g["bet"] else "Chiqdingiz.")
    await refresh_lobby(bot, g)


@router.callback_query(F.data.startswith("ts:"))
async def cb_start(cb: CallbackQuery):
    g = get_game(cb.data.split(":")[1], "taxt")
    if not g or g["state"] != "lobby":
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Faqat boshlovchi boshlay oladi.", show_alert=True)
    if len(g["players"]) < cfg("TAXT_MIN", 5):
        return await cb.answer(f"Kamida {cfg('TAXT_MIN', 5)} kishi kerak.", show_alert=True)
    g["start_ev"].set()
    await cb.answer("Boshlanmoqda!")


@router.callback_query(F.data.startswith("te:"))
async def cb_extend(cb: CallbackQuery, bot: Bot):
    g = get_game(cb.data.split(":")[1], "taxt")
    if not g or g["state"] != "lobby" or g["start_ev"].is_set():
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Faqat boshlovchi vaqt qo'sha oladi.", show_alert=True)
    if g.get("extended", 0) >= 5:
        return await cb.answer("Eng ko'pi 5 marta qo'shish mumkin.", show_alert=True)
    g["extended"] = g.get("extended", 0) + 1
    g["deadline"] += 60
    await cb.answer("1 daqiqa qo'shildi ⏱")
    await refresh_lobby(bot, g)


@router.callback_query(F.data.startswith("tx:"))
async def cb_cancel(cb: CallbackQuery, bot: Bot):
    g = get_game(cb.data.split(":")[1], "taxt")
    if not g or g["state"] != "lobby":
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Faqat boshlovchi bekor qila oladi.", show_alert=True)
    g["state"] = "cancelled"
    refund_game(g)
    games.pop(g["gid"], None)
    g["start_ev"].set()
    await safe_edit(bot, g, "❌ O'yin bekor qilindi." + (" Stavkalar qaytarildi." if g["bet"] else ""))
    await cb.answer()


# ================================================================ O'YIN
async def run_game(bot: Bot, gid):
    g = games.get(gid)
    if not g:
        return
    try:
        while g["state"] == "lobby":
            left = g["deadline"] - time.time()
            if left <= 0 or g["start_ev"].is_set():
                break
            try:
                await asyncio.wait_for(g["start_ev"].wait(), min(15, left))
            except asyncio.TimeoutError:
                await refresh_lobby(bot, g)
        if not live(g):
            return
        if len(g["players"]) < cfg("TAXT_MIN", 5):
            g["state"] = "cancelled"
            refund_game(g)
            games.pop(gid, None)
            return await safe_edit(
                bot, g, "⌛ Odam yetmadi, o'yin bekor qilindi." + (" Stavkalar qaytarildi." if g["bet"] else "")
            )
        await begin(bot, g)
        winner = None
        while live(g) and not winner:
            winner = await night_phase(bot, g)
            if not live(g) or winner:
                break
            winner = await day_phase(bot, g)
            if not winner and g["round"] >= cfg("TAXT_MAX_ROUNDS", 12):
                winner = "draw"
        if live(g) and winner:
            await finish(bot, g, winner)
    except asyncio.CancelledError:
        raise
    except Exception:
        logging.exception("Taxtlar o'yinida xato (%s)", gid)
        if games.get(gid) is g:
            g["state"] = "cancelled"
            refund_game(g)
            games.pop(gid, None)
            try:
                await say(bot, g, "⚠️ O'yinda xatolik yuz berdi. O'yin to'xtatildi" + (", stavkalar qaytarildi." if g["bet"] else "."))
            except Exception:
                swallow()


async def begin(bot: Bot, g):
    g["state"] = "night"
    g["roles"] = assign_roles(list(g["players"]))
    g["alive"] = list(g["players"])
    taxtshop.take_lobby(g["host"])
    cnt = Counter(g["roles"].values())
    g["news"] = "Rollar: " + ", ".join(f"{rname(r)} ×{cnt[r]}" for r in ROLES if cnt.get(r)) + ". Rolingiz lichkada."
    await say(bot, g, "⚔️ <b>O'yin boshlandi!</b>\n" + g["news"] + "\n\nMaqsad: sodiqlar xoinlarni topadi, xoinlar esa yashirinadi.")
    for p in g["players"]:
        kb = InlineKeyboardBuilder()
        kb.button(text="ℹ️ Batafsil", callback_data=f"ti:{g['roles'][p]}")
        role = g["roles"][p]
        if not await photo(bot, p, ROLES[role][1], [nm(g, p), *taxtui.SHORT[role]], role_short(g, p), kb.as_markup(),
                           theme=taxtshop.used(p, "theme"), house=get_house(p)):
            await dm(bot, p, role_short(g, p), kb.as_markup())
        await asyncio.sleep(0.05)


def actors_now(g):
    return [
        u for u in g["alive"]
        if g["roles"][u] in ACT and (g["roles"][u] != "dragon" or g["burns_left"] > 0)
    ]


def targets_for(g, uid):
    role = g["roles"][uid]
    out = []
    for t in g["alive"]:
        if role in ARMY and g["roles"][t] in ARMY:
            continue
        if role in ("varys", "watch", "raven", "dragon") and t == uid:
            continue
        if role == "maester" and t == g["last_heal"]:
            continue
        out.append(t)
    return out


async def night_phase(bot: Bot, g):
    g["state"] = "night"
    g["round"] += 1
    rnd = g["round"]
    g["actions"] = {}
    g["raven_wait"] = {}
    g["prompts"] = {}
    g["ev"] = asyncio.Event()
    actors = actors_now(g)
    night = cfg("TAXT_NIGHT", 45)
    g["flavor"] = random.choice(taxtui.NIGHT)
    await say(bot, g, f"🌙 <b>{g['round']}-tun tushdi.</b> {g['flavor']}")
    await new_board(bot, g, night)
    for u in actors:
        role = g["roles"][u]
        kb = InlineKeyboardBuilder()
        for t in targets_for(g, u):
            kb.button(text=nm(g, t)[:40], callback_data=f"tn:{g['gid']}:{rnd}:{t}")
        if role in OPTIONAL:
            kb.button(text="⏭ O'tkazib yuborish", callback_data=f"tn:{g['gid']}:{rnd}:0")
        kb.adjust(1)
        sent = await dm(bot, u, f"🌙 <b>{rnd}-tun</b>\n{PROMPTS[role]}", kb.as_markup())
        if sent:
            g["prompts"][u] = sent.message_id
    if actors:
        await taxtui.wait_with_timer(g, night, lambda: board(bot, g))
    else:
        await asyncio.sleep(3)
    if not live(g):
        return None
    g["state"] = "resolve"

    for u, mid in g["prompts"].items():
        if u not in g["actions"]:
            try:
                await bot.edit_message_text("⌛ Vaqt tugadi.", chat_id=u, message_id=mid)
            except Exception:
                swallow()
    g["raven_wait"] = {}

    res = resolve_night(g["roles"], g["alive"], g["actions"])
    g["last_heal"] = next((t for u, t in g["actions"].items() if g["roles"][u] == "maester" and t), None)
    for u, t in g["actions"].items():  # Dracarys faqat bir necha marta
        if g["roles"][u] == "dragon" and t:
            g["burns_left"] -= 1

    for u, t, side in res["checks"]:
        await dm(bot, u, f"🕸 Chittaklar xabar berdi: <b>{nm(g, t)}</b> — {SIDE_NAMES[side]}.")

    # MVP ballari
    for u, t in g["actions"].items():
        r = g["roles"][u]
        if r == "maester" and res["healed"] and t in (res["victim"], res["burn"]):
            g["score"][u] += 2
        for dead, cause, _ in res["deaths"]:
            if t == dead and ((cause == "army" and r in ARMY) or (cause == "dragon" and r == "dragon")):
                g["score"][u] += 1
    for u, t, side in res["checks"]:
        g["score"][u] += side != "loyal"

    lines = []
    for victim, cause, protected in res["deaths"]:
        if victim in g["alive"]:
            g["alive"].remove(victim)
        role = rname(g["roles"][victim])
        if cause == "army":
            lines.append(random.choice(taxtui.ARMY_KILL).format(n=nm(g, victim)) + f" U {role} edi.")
        elif cause == "dragon":
            lines.append(f"🔥 Dracarys! <b>{nm(g, victim)}</b> kulga aylandi. U {role} edi.")
        else:
            lines.append(f"🛡 <b>{nm(g, victim)}</b> kimnidir himoya qilib halok bo'ldi. U {role} edi.")
    if res["healed"]:
        lines.append("⚕️ Bu tunda kimdir o'lim yoqasidan qaytdi!")
    if not lines:
        lines.append(random.choice(taxtui.QUIET))

    for u in actors:  # uxlab qolganlar (qarg'a va ajdar kutilmasa jazolanmaydi)
        if g["roles"][u] in OPTIONAL:
            continue
        if u in g["actions"]:
            g["afk"][u] = 0
        else:
            g["afk"][u] = g["afk"].get(u, 0) + 1
            if g["afk"][u] >= cfg("TAXT_AFK_NIGHTS", 2) and u in g["alive"]:
                g["alive"].remove(u)
                lines.append(f"😴 <b>{nm(g, u)}</b> {cfg('TAXT_AFK_NIGHTS', 2)} tun harakat qilmadi va o'yindan chiqdi. U {rname(g['roles'][u])} edi.")

    lines += [f"{nm(g, v)}:{q}" for v, _, _ in res["deaths"] if (q := taxtshop.quote(v, "death"))]
    g["news"] = f"<b>{rnd}-tun natijasi:</b>\n" + "\n".join(lines)
    await say(bot, g, "🌅 <b>Tong otdi!</b>\n\n" + g["news"])
    return check_win(g["roles"], g["alive"], g["burns_left"])


async def day_phase(bot: Bot, g):
    rnd = g["round"]
    g["state"] = "day"
    g["skip"] = set()
    g["ev"] = asyncio.Event()
    await say(bot, g, random.choice(taxtui.PHASE["day"]))
    await new_board(bot, g, cfg("TAXT_DISCUSS", 60))
    await taxtui.wait_with_timer(g, cfg("TAXT_DISCUSS", 60), lambda: board(bot, g))
    if not live(g):
        return None

    # ---- Temir Taxt kengashi
    g["state"] = "vote"
    g["votes"] = {}
    g["hand_double"] = False
    g["ev"] = asyncio.Event()
    hand = next((u for u in g["alive"] if g["roles"][u] == "hand"), None)
    if hand and not g["hand_used"]:
        kb = InlineKeyboardBuilder()
        kb.button(text="👑 Ha, ovozim ×2 (bir marta)", callback_data=f"th:{g['gid']}:{rnd}:1")
        kb.button(text="Yo'q, keyinroq", callback_data=f"th:{g['gid']}:{rnd}:0")
        kb.adjust(1)
        await dm(bot, hand, "👑 <b>Qirol Qo'li</b>, bu safar ovozingizni 2 baravar qilasizmi? Bu imkoniyat bitta.", kb.as_markup())
    await say(bot, g, random.choice(taxtui.PHASE["vote"]))
    await new_board(bot, g, cfg("TAXT_VOTE", 30))
    await taxtui.wait_with_timer(g, cfg("TAXT_VOTE", 30), lambda: board(bot, g))
    if not live(g):
        return None
    g["state"] = "resolve"
    weights = {hand: 2} if hand and g["hand_double"] else {}
    victim, cnt = tally(g["votes"], weights)
    summary = "\n".join(
        f"• {nm(g, t) if t else '🤷 Hech kim'} — {n}" for t, n in cnt.most_common()
    ) or "Hech kim ovoz bermadi."
    if victim is None:
        text = f"🗳 <b>Kengash tugadi</b>\n{summary}\n\n🤝 Bir to'xtamga kelinmadi — hech kim chiqib ketmadi."
    else:
        g["alive"].remove(victim)
        last = taxtshop.quote(victim, "death")
        for voter, t in g["votes"].items():
            if t == victim and side_of(g["roles"][voter]) != side_of(g["roles"][victim]):
                g["score"][voter] += 1
        text = (
            f"🗳 <b>Kengash tugadi</b>\n{summary}\n\n"
            f"⚖️ Kengash qarori: <b>{nm(g, victim)}</b> sirdan chiqarildi. U {rname(g['roles'][victim])} edi."
        )
    g["news"] = text + (last if victim is not None else "")
    await say(bot, g, g["news"])
    return check_win(g["roles"], g["alive"], g["burns_left"])


async def finish(bot: Bot, g, winner):
    from extras import record_result  # statistika va vazifalar uchun (xato o'yinni buzmasin)

    g["state"] = "end"
    team = [p for p in g["players"] if side_of(g["roles"][p]) == winner]
    title = {
        "loyal": "🏆 <b>YETTI QIROLLIK YUTDI!</b> Tun va olov mag'lub bo'ldi.",
        "army": "❄️ <b>TUN QIROLI YUTDI!</b> Qish keldi...",
        "dragon": "🐉 <b>AJDARLAR MALIKASI YUTDI!</b> Temir Taxt uniki!",
        "draw": "🤝 <b>DURANG!</b> Hech kim yuta olmadi.",
    }[winner]
    reveal = "\n".join(f"{'✅' if p in g['alive'] else '💀'} {nm(g, p)} — {rname(g['roles'][p])}" for p in g["players"])
    extra = ""
    if winner == "draw":
        refund_game(g)
        extra = "\n\nStavkalar qaytarildi." if g["bet"] else ""
    else:
        mvp = taxtui.pick_mvp(g, team)
        extra = f"\n\n🌟 <b>MVP:</b> {nm(g, mvp)}" + "".join(f"\n{nm(g, p)}:{q}" for p in team if (q := taxtshop.quote(p, "cry")))
        taxtshop.record(g["chat"], g["names"], g["players"], team, mvp)
        points = Counter(get_house(p) for p in team if get_house(p))
        if points:
            extra += "\n\n🏰 <b>Uy ballari</b> (kunlik limit doirasida):\n" + "\n".join(
                f"{HOUSES[h][0]} {HOUSES[h][1]} +{c * config.HOUSE_WIN_POINTS}" for h, c in points.most_common()
            )
        if g["bet"]:
            per = escrow_split(g["gid"], g["chat"], team)
            extra += f"\n\n💰 Har bir g'olibga: <b>+{per}</b> 🪙"
    games.pop(g["gid"], None)
    if winner != "draw":
        try:
            record_result(g["chat"], "taxt", list(g["players"]), team)
        except Exception:
            logging.exception("Statistika yozilmadi")
    await safe_edit(bot, g, "🏁 O'yin tugadi. Natija pastda.")
    if winner != "draw":
        await photo(bot, g["chat"], "G'ALABA!", [SIDE_NAMES[winner], "MVP: " + nm(g, mvp)], theme="gold", height=400)
    await say(bot, g, with_game_ad(f"{title}\n\n🏰 Rollar:\n{reveal}{extra}"), reply_markup=end_game_kb("g:taxt"))


# ============================================== tungi tanlov, kengash va xabar callbacklari
@router.callback_query(F.data.startswith("tn:"))
async def cb_night(cb: CallbackQuery, bot: Bot):
    _, gid, rnd, target = cb.data.split(":")
    g = get_game(gid, "taxt")
    if not g or g["state"] != "night" or g["round"] != int(rnd):
        return await cb.answer("Bu tunning vaqti o'tib ketgan.", show_alert=True)
    uid, target = cb.from_user.id, int(target)
    if uid not in actors_now(g):
        return await cb.answer("Sizning bu tunda harakatingiz yo'q.", show_alert=True)
    if uid in g["actions"]:
        return await cb.answer("Siz allaqachon tanlagansiz.", show_alert=True)
    if uid in g["raven_wait"]:
        return await cb.answer("Avval xabar matnini shu chatga yozing.", show_alert=True)
    role = g["roles"][uid]
    if target == 0:
        if role not in OPTIONAL:
            return await cb.answer("Bu rolda o'tkazib yuborib bo'lmaydi.", show_alert=True)
    elif target not in targets_for(g, uid):
        return await cb.answer("Bu odamni tanlab bo'lmaydi.", show_alert=True)

    if role == "raven" and target:  # tanlov hali tugamadi: matn kutiladi
        g["raven_wait"][uid] = target
        try:
            await cb.message.edit_text(f"🐦‍⬛ Qabul qiluvchi: <b>{nm(g, target)}</b>\n✍️ Xabaringizni shu chatga yozing (200 belgigacha).")
        except TelegramBadRequest:
            pass
        return await cb.answer()

    g["actions"][uid] = target
    try:
        await cb.message.edit_text(
            "⏭ O'tkazib yuborildi." if target == 0 else f"✅ Tanlov qabul qilindi: <b>{nm(g, target)}</b>"
        )
    except TelegramBadRequest:
        pass
    await cb.answer()
    if role in ARMY and target:  # tun qo'shini bir-birining tanlovini ko'radi
        for x in g["alive"]:
            if x != uid and g["roles"][x] in ARMY:
                await dm(bot, x, f"❄️ {nm(g, uid)} → <b>{nm(g, target)}</b>")
    role = g["roles"][cb.from_user.id]
    if target and role in taxtui.ACT and (g["round"], role) not in g.setdefault("told", set()):
        g["told"].add((g["round"], role))
        await say(bot, g, taxtui.ACT[role])
    if all(u in g["actions"] for u in actors_now(g)):
        g["ev"].set()
    else:
        await board(bot, g)


def raven_waiting(m: Message):
    """Qarg'a xabarchisi matn yozishini kutayotgan bo'lsa True (lichkada, buyruq bo'lmagan matn)."""
    if m.chat.type != "private" or not m.text or m.text.startswith("/") or not m.from_user:
        return False
    return any(
        m.from_user.id in g["raven_wait"]
        for g in games.values()
        if g["type"] == "taxt" and g["state"] == "night"
    )


@router.message(raven_waiting)
async def on_raven_text(m: Message, bot: Bot):
    uid = m.from_user.id
    g = next(
        (x for x in games.values() if x["type"] == "taxt" and x["state"] == "night" and uid in x["raven_wait"]), None
    )
    if not g:
        return
    text = m.text.strip()
    if len(text) > 200:
        return await m.answer("❌ Xabar 200 belgidan oshmasin. Qisqaroq yozing.")
    target = g["raven_wait"].pop(uid)
    g["actions"][uid] = target
    sent = await dm(bot, target, f"🐦‍⬛ <b>Qarg'a xabari</b> (jo'natuvchi noma'lum):\n\n{html.escape(text)}")
    await m.answer(f"✅ Xabar {nm(g, target)} ga yuborildi." if sent else "⚠️ Xabarni yetkazib bo'lmadi.")
    if all(u in g["actions"] for u in actors_now(g)):
        g["ev"].set()


@router.callback_query(F.data.startswith("td:"))
async def cb_skip(cb: CallbackQuery, bot: Bot):
    _, gid, rnd = cb.data.split(":")
    g = get_game(gid, "taxt")
    if not g or g["state"] != "day" or g["round"] != int(rnd):
        return await cb.answer("Muhokama tugagan.", show_alert=True)
    uid = cb.from_user.id
    if uid not in g["alive"]:
        return await cb.answer("Faqat tirik o'yinchilar.", show_alert=True)
    g["skip"].add(uid)
    await cb.answer("Ovozingiz hisobga olindi.")
    if len(g["skip"]) >= len(g["alive"]) // 2 + 1:
        g["ev"].set()
    else:
        await board(bot, g)


@router.callback_query(F.data.startswith("th:"))
async def cb_hand(cb: CallbackQuery):
    _, gid, rnd, yes = cb.data.split(":")
    g = get_game(gid, "taxt")
    if not g or g["state"] != "vote" or g["round"] != int(rnd):
        return await cb.answer("Ovoz berish tugagan.", show_alert=True)
    uid = cb.from_user.id
    if uid not in g["alive"] or g["roles"].get(uid) != "hand" or g["hand_used"]:
        return await cb.answer("Bu imkoniyat sizda yo'q.", show_alert=True)
    if yes == "1":
        g["hand_double"] = True
        g["hand_used"] = True
    try:
        await cb.message.edit_text("👑 Ovozingiz bu safar 2 baravar hisoblanadi!" if yes == "1" else "👑 Bu safar oddiy ovoz. Imkoniyat saqlanib qoldi.")
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.callback_query(F.data.startswith("tv:"))
async def cb_vote(cb: CallbackQuery, bot: Bot):
    _, gid, rnd, target = cb.data.split(":")
    g = get_game(gid, "taxt")
    if not g or g["state"] != "vote" or g["round"] != int(rnd):
        return await cb.answer("Ovoz berish tugagan.", show_alert=True)
    uid, target = cb.from_user.id, int(target)
    if uid not in g["alive"]:
        return await cb.answer("Faqat tirik o'yinchilar ovoz beradi.", show_alert=True)
    if target == uid:
        return await cb.answer("O'zingizga ovoz bera olmaysiz.", show_alert=True)
    if target != 0 and target not in g["alive"]:
        return await cb.answer("Bu o'yinchi allaqachon chiqib ketgan.", show_alert=True)
    if g["votes"].get(uid) == target:
        return await cb.answer("Siz shu tanlovga ovoz bergansiz.")
    g["votes"][uid] = target
    await cb.answer("Ovoz qabul qilindi ✅")
    if all(u in g["votes"] for u in g["alive"]):
        g["ev"].set()
    else:
        await board(bot, g)


@router.callback_query(F.data.startswith("tr:"))
async def cb_remind(cb: CallbackQuery):
    g = get_game(cb.data.split(":")[1], "taxt")
    if not g or cb.from_user.id not in g["roles"]:
        return await cb.answer("Siz bu o'yinda emassiz.", show_alert=True)
    dead = "" if cb.from_user.id in g["alive"] else "\n(Siz halok bo'lgansiz)"
    await cb.answer((role_short(g, cb.from_user.id) + dead)[:200], show_alert=True)


@router.callback_query(F.data.startswith("ti:"))
async def cb_info(cb: CallbackQuery):
    role = cb.data.split(":")[1]
    if role not in ROLES:
        return await cb.answer()
    info = ROLE_INFO[role].format(burns=cfg("TAXT_BURNS", 3))
    try:
        await cb.message.answer(
            f"<b>{rname(role)}</b>\n<i>Tomon: {SIDE_NAMES[side_of(role)]}</i>\n\n{info}"
        )
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.message(Command("taxtyordam"))
async def cmd_guide(m: Message):
    await m.answer(taxtui.GUIDE[0], reply_markup=taxtui.guide_kb(0))


@router.callback_query(F.data.startswith("tg:"))
async def cb_guide(cb: CallbackQuery, bot: Bot):
    arg = cb.data.split(":")[1]
    if arg == "new":  # lobbidan: qo'llanma lichkaga, guruh to'lib ketmasin
        ok = await dm(bot, cb.from_user.id, taxtui.GUIDE[0], taxtui.guide_kb(0))
        return await cb.answer("Qo'llanma lichkangizga yuborildi." if ok else "Avval botga /start bosing.", show_alert=True)
    i = max(0, min(int(arg), len(taxtui.GUIDE) - 1))
    try:
        await cb.message.edit_text(taxtui.GUIDE[i], reply_markup=taxtui.guide_kb(i))
    except TelegramBadRequest:
        pass
    await cb.answer()
