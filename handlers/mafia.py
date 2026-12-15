from errlog import swallow
from game_addons import end_game_kb, with_game_ad
"""🎭 MAFIA — 4-20 kishilik guruh o'yini.

Oqim: /mafia [stavka] -> odamlar «Qo'shilish» ni bosadi -> bot hammaga LICHKADA rolini yuboradi ->
TUN: mafia o'ldiradi, doktor davolaydi, komissar tekshiradi, kaniz bitta odamni band qiladi (hammasi lichkada) ->
KUN: bot natijani e'lon qiladi, muhokama, ovoz berish, eng ko'p ovoz olgan chiqib ketadi ->
mafia soni qolganlarga tenglashsa mafia, mafia qolmasa tinch aholi yutadi.

Stavka (ixtiyoriy) escrow da turadi: g'oliblar jamg'armani teng bo'lishadi, bekor bo'lsa hamma qaytarib oladi.
Lichkada yozish uchun odam botni bir marta ishga tushirgan (/start) bo'lishi kerak: «Qo'shilish» bosilganda
bot buni tekshiradi va kerak bo'lsa botga o'tish havolasini beradi.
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
import eventlog
from database import ensure_user, escrow_refund_one, escrow_split, escrow_take
from extras import record_result, wants_no_mafia
from state import games, get_game
from utils import display, is_admin, parse_bet, refund_game, safe_edit, spawn

router = Router()

ROLES = {
    "mafia": ("🔪", "Mafia"),
    "doctor": ("👨‍⚕️", "Doktor"),
    "kom": ("🕵️", "Komissar"),
    "kaniz": ("💃", "Kaniz"),
    "civ": ("👤", "Tinch aholi"),
}
ACTORS = ("mafia", "doctor", "kom", "kaniz")  # tunda harakat qiladigan rollar
ROLE_INFO = {
    "mafia": "Har tun bitta odamni o'ldirasiz. Boshqa mafialar bilan kelishib oling — ko'pchilik tanlagan odam o'ladi.",
    "doctor": "Har tun bitta odamni davolaysiz (o'zingizni ham). Ketma-ket ikki tun bir odamni davolay olmaysiz.",
    "kom": "Har tun bitta odamni tekshirasiz: u mafiami yoki yo'qmi, bilib olasiz. Topganingizni ehtiyotkorlik bilan aytib bering!",
    "kaniz": "Har tun bitta odamni «band qilasiz»: u shu tunda harakat qila olmaydi. Ketma-ket ikki tun bir odamni band qila olmaysiz.",
    "civ": "Sizda tungi harakat yo'q. Kunduzi muhokama qiling va mafiani toping — ovoz berishda hal qiluvchi kuch sizda!",
}


def rname(role):
    e, n = ROLES[role]
    return f"{e} {n}"


# ====================================================== sof mantiq (Telegramsiz)
def role_plan(n):
    """n ta o'yinchi uchun rollar ro'yxati (aralashtirilmagan)."""
    roles = ["mafia"] * max(1, n // 3) + ["kom", "doctor"]
    if n >= 8:
        roles.append("kaniz")
    roles += ["civ"] * max(0, n - len(roles))
    return roles[:n]


def assign_roles(players):
    plan = role_plan(len(players))
    random.shuffle(plan)
    return dict(zip(players, plan))


def honor_no_mafia(roles, bet):
    """💎 Premium odam «mafia bo'lmayman» deb belgilagan bo'lsa va o'yinda stavka YO'Q bo'lsa,
    mafia roli oddiy tinch aholi bilan almashtiriladi (rollar soni o'zgarmaydi, kuchli rol berilmaydi)."""
    if bet:
        return roles
    wants = [p for p, r in roles.items() if r == "mafia" and wants_no_mafia(p)]
    swap = [p for p, r in roles.items() if r == "civ" and not wants_no_mafia(p)]
    random.shuffle(swap)
    for p in wants:
        if not swap:
            break
        q = swap.pop()
        roles[p], roles[q] = roles[q], roles[p]
    return roles


def check_win(roles, alive):
    """'mafia' / 'civ' / None."""
    maf = sum(1 for p in alive if roles[p] == "mafia")
    if maf == 0:
        return "civ"
    if maf >= len(alive) - maf:
        return "mafia"
    return None


def resolve_night(roles, alive, actions):
    """Tun natijasi. actions: {harakat qilgan odam: nishon}.
    Qaytaradi: kill (o'lgan odam yoki None), attempted (mafia nishoni), saved, checked, blocked."""
    blocked = None
    for u, t in actions.items():
        if u in alive and roles[u] == "kaniz" and t in alive:
            blocked = t

    def ok(u, role):
        return u in alive and roles[u] == role and u != blocked and actions.get(u) in alive

    votes = {u: t for u, t in actions.items() if ok(u, "mafia")}
    attempted = None
    if votes:
        c = Counter(votes.values())
        top = max(c.values())
        attempted = random.choice([t for t, v in c.items() if v == top])
    heal = next((t for u, t in actions.items() if ok(u, "doctor")), None)
    saved = attempted is not None and heal == attempted
    checked = None
    for u, t in actions.items():
        if ok(u, "kom"):
            checked = (u, t, roles[t] == "mafia")
    return {
        "kill": None if saved else attempted,
        "attempted": attempted,
        "saved": saved,
        "checked": checked,
        "blocked": blocked,
    }


def tally(votes):
    """votes: {ovoz beruvchi: nishon yoki 0 (hech kim)}. Chiqib ketadigan odam yoki None."""
    c = Counter(votes.values())
    if not c:
        return None
    top = max(c.values())
    leaders = [t for t, v in c.items() if v == top]
    if len(leaders) != 1 or leaders[0] == 0:
        return None
    return leaders[0]


# ============================================================ yordamchilar
def nm(g, uid):
    return g["names"].get(uid, "?")


def alive_lines(g):
    return "\n".join(f"{i}. {nm(g, p)}" for i, p in enumerate(g["alive"], 1))


def bet_line(g):
    return f"\n💰 Stavka: <b>{g['bet']}</b> 🪙 (g'oliblar jamg'armani bo'lishadi)" if g["bet"] else ""


def live(g):
    """O'yin hali ham shu xotira obyektida va bekor qilinmaganmi."""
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


# ================================================================ LOBBI
def lobby_text(g):
    names = "\n".join(f"{i}. {nm(g, p)}" + (" 👑" if p == g["host"] else "") for i, p in enumerate(g["players"], 1))
    left = max(0, int(g["deadline"] - time.time()))
    return (
        "🎭 <b>MAFIA</b> — shahar uxlamaydi!\n"
        f"👑 Boshlovchi: <b>{nm(g, g['host'])}</b>{bet_line(g)}\n\n"
        f"👥 O'yinchilar ({len(g['players'])}/{config.MAFIA_MAX}), kamida {config.MAFIA_MIN} kishi kerak:\n{names}\n\n"
        "«Qo'shilish» ni bosing. Rollar <b>lichkada</b> yuboriladi, shuning uchun botni oldindan "
        "ishga tushirgan bo'lishingiz kerak (bot o'zi yo'l ko'rsatadi).\n"
        f"⏱ Taxminan {left // 60}:{left % 60:02d} dan keyin o'yin o'zi boshlanadi."
    )


def lobby_kb(gid):
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Qo'shilish", callback_data=f"mj:{gid}")
    kb.button(text="🚪 Chiqish", callback_data=f"ml:{gid}")
    kb.button(text="▶️ Boshlash", callback_data=f"ms:{gid}")
    kb.button(text="❌ Bekor qilish", callback_data=f"mx:{gid}")
    kb.button(text="⏱ +1 daqiqa", callback_data=f"me:{gid}")
    kb.adjust(2)
    return kb.as_markup()


async def refresh_lobby(bot: Bot, g):
    if g["state"] == "lobby":
        await safe_edit(bot, g, lobby_text(g), lobby_kb(g["gid"]))


async def start_mafia(bot: Bot, chat_id, user, bet):
    if any(x["type"] == "mafia" and x["chat"] == chat_id for x in games.values()):
        return "🎭 Bu guruhda mafia o'yini allaqachon bor."
    if bet > config.MAFIA_MAX_BET:
        return f"❌ Mafiada eng ko'p stavka {config.MAFIA_MAX_BET} 🪙."
    ensure_user(chat_id, user)
    gid = secrets.token_hex(3)
    if not escrow_take(gid, chat_id, user.id, bet):
        return "❌ Coin yetarli emas."
    g = {
        "type": "mafia",
        "gid": gid,
        "chat": chat_id,
        "bet": bet,
        "host": user.id,
        "players": [user.id],
        "names": {user.id: display(chat_id, user)},
        "roles": {},
        "alive": [],
        "state": "lobby",
        "round": 0,
        "actions": {},
        "votes": {},
        "skip": set(),
        "afk": {},
        "last_heal": None,
        "last_block": None,
        "prompts": {},
        "ev": asyncio.Event(),
        "start_ev": asyncio.Event(),
        "deadline": time.time() + config.MAFIA_LOBBY,
        "msg": None,
        "created": time.time(),
    }
    games[gid] = g
    try:
        sent = await bot.send_message(chat_id, lobby_text(g), reply_markup=lobby_kb(gid))
    except Exception:
        refund_game(g)
        games.pop(gid, None)
        raise
    g["msg"] = sent.message_id
    spawn(run_game(bot, gid))
    return None


@router.message(Command("mafia"))
async def cmd_mafia(m: Message, command: CommandObject, bot: Bot):
    if m.chat.type == "private":
        from handlers.solo import start_solo

        err = await start_solo(bot, m.chat.id, m.from_user, "mafia")
        if err:
            await m.answer(err)
        return
    err = await start_mafia(bot, m.chat.id, m.from_user, parse_bet(command))
    if err:
        await m.reply(err)


RULES = (
    "🎭 <b>Mafia qoidalari</b>\n\n"
    f"👥 {config.MAFIA_MIN}-{config.MAFIA_MAX} kishi. Har kim yashirin rol oladi (lichkada):\n"
    "🔪 <b>Mafia</b> — tunda bitta odamni o'ldiradi\n"
    "👨‍⚕️ <b>Doktor</b> — tunda bitta odamni davolaydi\n"
    "🕵️ <b>Komissar</b> — tunda bitta odamni tekshiradi (mafiami?)\n"
    "💃 <b>Kaniz</b> (8+ kishida) — tunda bitta odamni band qiladi, u harakat qila olmaydi\n"
    "👤 <b>Tinch aholi</b> — kunduzi mafiani topadi\n\n"
    "🌙 <b>Tun:</b> rollar lichkada tugma bilan tanlaydi.\n"
    "☀️ <b>Kun:</b> bot natijani aytadi, muhokama bo'ladi, keyin guruhda ovoz beriladi. "
    "Eng ko'p ovoz olgan chiqib ketadi (teng bo'lsa yoki «hech kim» yutsa — hech kim).\n"
    "🏆 Mafia hamma mafiani topsa — tinch aholi yutadi; mafia soni qolganlarga tenglashsa — mafia yutadi.\n"
    f"😴 {config.MAFIA_AFK_NIGHTS} tun ketma-ket harakat qilmagan rol egasi o'yindan chiqariladi.\n\n"
    "💰 Stavka bilan: <code>/mafia 50</code> — g'oliblar jamg'armani teng bo'lishadi.\n"
    "🛑 Admin yoki boshlovchi o'yinni <code>/mafiatugat</code> bilan to'xtata oladi (stavkalar qaytadi)."
)


@router.message(Command("mafiaqoida"))
async def cmd_rules(m: Message):
    await m.answer(RULES)


@router.message(Command("mafiatugat"))
async def cmd_stop(m: Message, bot: Bot):
    g = next((x for x in games.values() if x["type"] == "mafia" and x["chat"] == m.chat.id), None)
    if not g:
        return await m.reply("Bu guruhda mafia o'yini yo'q.")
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


@router.callback_query(F.data.startswith("mj:"))
async def cb_join(cb: CallbackQuery, bot: Bot):
    g = get_game(cb.data.split(":")[1], "mafia")
    if not g or g["state"] != "lobby":
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    uid = cb.from_user.id
    if uid in g["players"]:
        return await cb.answer("Siz allaqachon qo'shilgansiz.", show_alert=True)
    if len(g["players"]) >= config.MAFIA_MAX:
        return await cb.answer("O'yin to'lgan.", show_alert=True)
    # rol lichkaga yuboriladi: avval bot odamga yoza olishini tekshiramiz (stavka yechilmasdan oldin)
    ok = await dm(bot, uid, "✅ Siz 🎭 Mafia o'yiniga qo'shilyapsiz. Rolingiz shu yerga yuboriladi.")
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
    g["names"][uid] = display(g["chat"], cb.from_user)
    await cb.answer("Qo'shildingiz! 🎭")
    await refresh_lobby(bot, g)


@router.callback_query(F.data.startswith("ml:"))
async def cb_leave(cb: CallbackQuery, bot: Bot):
    g = get_game(cb.data.split(":")[1], "mafia")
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


@router.callback_query(F.data.startswith("ms:"))
async def cb_start(cb: CallbackQuery):
    g = get_game(cb.data.split(":")[1], "mafia")
    if not g or g["state"] != "lobby":
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Faqat boshlovchi boshlay oladi.", show_alert=True)
    if len(g["players"]) < config.MAFIA_MIN:
        return await cb.answer(f"Kamida {config.MAFIA_MIN} kishi kerak.", show_alert=True)
    g["start_ev"].set()
    await cb.answer("Boshlanmoqda!")


@router.callback_query(F.data.startswith("me:"))
async def cb_extend(cb: CallbackQuery, bot: Bot):
    g = get_game(cb.data.split(":")[1], "mafia")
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


@router.callback_query(F.data.startswith("mx:"))
async def cb_cancel(cb: CallbackQuery, bot: Bot):
    g = get_game(cb.data.split(":")[1], "mafia")
    if not g or g["state"] != "lobby":
        return await cb.answer("O'yin topilmadi yoki boshlangan.", show_alert=True)
    if cb.from_user.id != g["host"]:
        return await cb.answer("Faqat boshlovchi bekor qila oladi.", show_alert=True)
    g["state"] = "cancelled"
    refund_game(g)
    games.pop(g["gid"], None)
    g["start_ev"].set()
    await safe_edit(bot, g, "❌ Mafia o'yini bekor qilindi." + (" Stavkalar qaytarildi." if g["bet"] else ""))
    await cb.answer()


# ================================================================ O'YIN
async def run_game(bot: Bot, gid):
    g = games.get(gid)
    if not g:
        return
    try:
        # --- lobbi: boshlovchi bosguncha yoki vaqt tugaguncha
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
        if len(g["players"]) < config.MAFIA_MIN:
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
        if live(g) and winner:
            await finish(bot, g, winner)
    except asyncio.CancelledError:
        raise
    except Exception:
        logging.exception("Mafia o'yinida xato (%s)", gid)
        if games.get(gid) is g:
            g["state"] = "cancelled"
            refund_game(g)
            games.pop(gid, None)
            try:
                await say(bot, g, "⚠️ O'yinda xatolik yuz berdi. O'yin to'xtatildi" + (", stavkalar qaytarildi." if g["bet"] else "."))
            except Exception:
                swallow()


async def begin(bot: Bot, g):
    g["state"] = "night"  # lobbi tugmalari endi ishlamaydi
    g["roles"] = honor_no_mafia(assign_roles(list(g["players"])), g["bet"])
    g["alive"] = list(g["players"])
    eventlog.log("mafia", g["chat"], len(g["players"]), ref=f"mafia:{g['gid']}")  # 📊 tadbirlar jurnali
    mafias = [p for p in g["players"] if g["roles"][p] == "mafia"]
    cnt = Counter(g["roles"].values())
    summary = ", ".join(f"{rname(r)} ×{cnt[r]}" for r in ROLES if cnt.get(r))
    await safe_edit(
        bot, g,
        f"🎭 <b>MAFIA boshlandi!</b> {len(g['players'])} o'yinchi{bet_line(g)}\n\n"
        f"Rollar: {summary}\n\n👥 O'yinchilar:\n" + "\n".join(f"• {nm(g, p)}" for p in g["players"])
        + "\n\n📩 Rolingiz <b>lichkangizga</b> yuborildi.",
    )
    for p in g["players"]:
        role = g["roles"][p]
        text = f"🎭 <b>Sizning rolingiz: {rname(role)}</b>\n\n{ROLE_INFO[role]}"
        if role == "mafia" and len(mafias) > 1:
            text += "\n\n🔪 Mafia jamoasi: " + ", ".join(nm(g, x) for x in mafias if x != p)
        await dm(bot, p, text)
        await asyncio.sleep(0.05)
    await asyncio.sleep(3)


def targets_for(g, uid):
    role = g["roles"][uid]
    out = []
    for t in g["alive"]:
        if role == "mafia" and g["roles"][t] == "mafia":
            continue
        if role in ("kom", "kaniz") and t == uid:
            continue
        if role == "doctor" and t == g["last_heal"]:
            continue
        if role == "kaniz" and t == g["last_block"]:
            continue
        out.append(t)
    return out


PROMPTS = {
    "mafia": "🔪 Kimni o'ldiramiz?",
    "doctor": "👨‍⚕️ Kimni davolaysiz?",
    "kom": "🕵️ Kimni tekshirasiz?",
    "kaniz": "💃 Kimni band qilasiz?",
}


async def night_phase(bot: Bot, g):
    g["state"] = "night"
    g["round"] += 1
    rnd = g["round"]
    g["actions"] = {}
    g["prompts"] = {}
    g["ev"] = asyncio.Event()
    actors = [u for u in g["alive"] if g["roles"][u] in ACTORS]
    await say(
        bot, g,
        f"🌙 <b>{rnd}-tun.</b> Shahar uyquga ketdi…\nMafia, doktor, komissar va boshqalar lichkada harakat qilmoqda.\n"
        f"⏱ {config.MAFIA_NIGHT} soniya.\n\n👥 Tirik o'yinchilar ({len(g['alive'])}):\n{alive_lines(g)}",
    )
    for u in actors:
        kb = InlineKeyboardBuilder()
        for t in targets_for(g, u):
            kb.button(text=nm(g, t)[:40], callback_data=f"mn:{g['gid']}:{rnd}:{t}")
        kb.adjust(1)
        sent = await dm(bot, u, f"🌙 <b>{rnd}-tun</b>\n{PROMPTS[g['roles'][u]]}", kb.as_markup())
        if sent:
            g["prompts"][u] = sent.message_id
    await wait_ev(g, config.MAFIA_NIGHT)
    if not live(g):
        return None
    g["state"] = "resolve"

    # tugmalarni yopamiz
    for u, mid in g["prompts"].items():
        if u not in g["actions"]:
            try:
                await bot.edit_message_text("⌛ Vaqt tugadi.", chat_id=u, message_id=mid)
            except Exception:
                swallow()

    res = resolve_night(g["roles"], g["alive"], g["actions"])
    # keyingi tunga cheklovlar
    g["last_heal"] = next((t for u, t in g["actions"].items() if g["roles"][u] == "doctor"), None)
    g["last_block"] = next((t for u, t in g["actions"].items() if g["roles"][u] == "kaniz"), None)

    if res["checked"]:
        u, t, mf = res["checked"]
        await dm(bot, u, f"🕵️ Tekshiruv natijasi: <b>{nm(g, t)}</b> — " + ("🔪 MAFIA!" if mf else "mafia emas ✅"))
    if res["blocked"] is not None and g["roles"][res["blocked"]] in ACTORS:
        await dm(bot, res["blocked"], "💃 Kaniz bu tun sizni band qildi — harakatingiz bekor bo'ldi.")

    lines = []
    if res["kill"] is not None:
        k = res["kill"]
        g["alive"].remove(k)
        lines.append(f"💀 Bu tunda <b>{nm(g, k)}</b> o'ldirildi. U {rname(g['roles'][k])} edi.")
    elif res["saved"]:
        lines.append("🛡 Mafia hujum qildi, lekin doktor qutqarib qoldi — hech kim o'lmadi!")
    else:
        lines.append("😴 Bu tun tinch o'tdi, hech kim o'lmadi.")

    for u in actors:  # uxlab qolganlar
        if u in g["actions"]:
            g["afk"][u] = 0
        else:
            g["afk"][u] = g["afk"].get(u, 0) + 1
            if g["afk"][u] >= config.MAFIA_AFK_NIGHTS and u in g["alive"]:
                g["alive"].remove(u)
                lines.append(f"😴 <b>{nm(g, u)}</b> {config.MAFIA_AFK_NIGHTS} tun harakat qilmadi va o'yindan chiqdi. U {rname(g['roles'][u])} edi.")

    await say(bot, g, f"☀️ <b>{rnd}-kun. Tong otdi!</b>\n\n" + "\n".join(lines))
    return check_win(g["roles"], g["alive"])


async def day_phase(bot: Bot, g):
    rnd = g["round"]
    g["state"] = "day"
    g["skip"] = set()
    g["ev"] = asyncio.Event()
    need = len(g["alive"]) // 2 + 1

    def skip_kb():
        kb = InlineKeyboardBuilder()
        kb.button(text=f"🗳 Ovozberishga o'tish ({len(g['skip'])}/{need})", callback_data=f"md:{g['gid']}:{rnd}")
        return kb.as_markup()

    sent = await say(
        bot, g,
        f"💬 <b>Muhokama</b> ({config.MAFIA_DAY} soniya). Kim mafia? Gaplashing!\n\n👥 Tirik ({len(g['alive'])}):\n{alive_lines(g)}",
        skip_kb(),
    )
    g["day_msg"] = sent.message_id
    g["skip_kb"] = skip_kb
    await wait_ev(g, config.MAFIA_DAY)
    if not live(g):
        return None
    try:
        await bot.edit_message_reply_markup(chat_id=g["chat"], message_id=sent.message_id, reply_markup=None)
    except Exception:
        swallow()

    # ---- ovoz berish
    g["state"] = "vote"
    g["votes"] = {}
    g["ev"] = asyncio.Event()
    vmsg = await say(bot, g, vote_text(g), vote_kb(g))
    g["vote_msg"] = vmsg.message_id
    await wait_ev(g, config.MAFIA_VOTE)
    if not live(g):
        return None
    g["state"] = "resolve"
    victim = tally(g["votes"])
    cnt = Counter(g["votes"].values())
    summary = "\n".join(
        f"• {nm(g, t) if t else '🤷 Hech kim'} — {n}" for t, n in cnt.most_common()
    ) or "Hech kim ovoz bermadi."
    if victim is None:
        text = f"🗳 <b>Ovoz berish tugadi</b>\n{summary}\n\n🤝 Bir to'xtamga kelinmadi — hech kim chiqib ketmadi."
    else:
        g["alive"].remove(victim)
        text = (
            f"🗳 <b>Ovoz berish tugadi</b>\n{summary}\n\n"
            f"⚖️ Shahar qarori: <b>{nm(g, victim)}</b> chiqib ketdi. U {rname(g['roles'][victim])} edi."
        )
    await safe_edit(bot, {"chat": g["chat"], "msg": g["vote_msg"]}, text)
    return check_win(g["roles"], g["alive"])


def vote_text(g):
    cnt = Counter(g["votes"].values())
    return (
        f"🗳 <b>Ovoz berish!</b> Kim chiqib ketsin? ({len(g['votes'])}/{len(g['alive'])} ovoz berdi)\n"
        f"⏱ {config.MAFIA_VOTE} soniya. Ovozni o'zgartirish mumkin.\n\n"
        + "\n".join(f"• {nm(g, t)} — {cnt[t]}" for t in g["alive"] if cnt.get(t))
    )


def vote_kb(g):
    cnt = Counter(g["votes"].values())
    kb = InlineKeyboardBuilder()
    for t in g["alive"]:
        n = cnt.get(t, 0)
        kb.button(text=nm(g, t)[:40] + (f" — {n}" if n else ""), callback_data=f"mv:{g['gid']}:{g['round']}:{t}")
    n0 = cnt.get(0, 0)
    kb.button(text="🤷 Hech kim" + (f" — {n0}" if n0 else ""), callback_data=f"mv:{g['gid']}:{g['round']}:0")
    kb.adjust(1)
    return kb.as_markup()


async def finish(bot: Bot, g, winner):
    g["state"] = "end"
    team = [p for p in g["players"] if (g["roles"][p] == "mafia") == (winner == "mafia")]
    title = "🔪 <b>MAFIA YUTDI!</b>" if winner == "mafia" else "🏆 <b>TINCH AHOLI YUTDI!</b> Mafia tugatildi."
    reveal = "\n".join(
        f"{'✅' if p in g['alive'] else '💀'} {nm(g, p)} — {rname(g['roles'][p])}" for p in g["players"]
    )
    record_result(g["chat"], "mafia", list(g["players"]), team)  # statistika, vazifa, yutuqlar
    prize = ""
    if g["bet"]:
        per = escrow_split(g["gid"], g["chat"], team)
        prize = f"\n\n💰 Har bir g'olibga: <b>+{per}</b> 🪙 (jamg'arma teng bo'lindi)"
    games.pop(g["gid"], None)
    await say(bot, g, with_game_ad(f"{title}\n\n🎭 Rollar:\n{reveal}{prize}"), reply_markup=end_game_kb("g:mafia"))


# ============================================== tungi tanlov va ovoz callbacklari
@router.callback_query(F.data.startswith("mn:"))
async def cb_night(cb: CallbackQuery, bot: Bot):
    _, gid, rnd, target = cb.data.split(":")
    g = get_game(gid, "mafia")
    if not g or g["state"] != "night" or g["round"] != int(rnd):
        return await cb.answer("Bu tunning vaqti o'tib ketgan.", show_alert=True)
    uid, target = cb.from_user.id, int(target)
    if uid not in g["alive"] or g["roles"].get(uid) not in ACTORS:
        return await cb.answer("Sizning bu tunda harakatingiz yo'q.", show_alert=True)
    if uid in g["actions"]:
        return await cb.answer("Siz allaqachon tanlagansiz.", show_alert=True)
    if target not in targets_for(g, uid):
        return await cb.answer("Bu odamni tanlab bo'lmaydi.", show_alert=True)
    g["actions"][uid] = target
    role = g["roles"][uid]
    try:
        await cb.message.edit_text(f"✅ Tanlov qabul qilindi: <b>{nm(g, target)}</b>")
    except TelegramBadRequest:
        pass
    await cb.answer()
    if role == "mafia":  # boshqa mafialar ko'radi
        for x in g["alive"]:
            if x != uid and g["roles"][x] == "mafia":
                await dm(bot, x, f"🔪 {nm(g, uid)} → <b>{nm(g, target)}</b>")
    actors = [u for u in g["alive"] if g["roles"][u] in ACTORS]
    if all(u in g["actions"] for u in actors):
        g["ev"].set()


@router.callback_query(F.data.startswith("md:"))
async def cb_skip(cb: CallbackQuery, bot: Bot):
    _, gid, rnd = cb.data.split(":")
    g = get_game(gid, "mafia")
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
        try:
            await cb.message.edit_reply_markup(reply_markup=g["skip_kb"]())
        except TelegramBadRequest:
            pass


@router.callback_query(F.data.startswith("mv:"))
async def cb_vote(cb: CallbackQuery, bot: Bot):
    _, gid, rnd, target = cb.data.split(":")
    g = get_game(gid, "mafia")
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
        await safe_edit(bot, {"chat": g["chat"], "msg": g["vote_msg"]}, vote_text(g), vote_kb(g))
