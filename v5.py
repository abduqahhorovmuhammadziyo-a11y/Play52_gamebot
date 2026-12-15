# -*- coding: utf-8 -*-
"""
v5.py — GAMEBOT kengaytmalari (TUZATILGAN versiya)
==================================================
Asosiy farqlar (DeepSeek versiyasiga nisbatan):

* Hech bir handler boshqa routerlarning xabarlarini "yutib yubormaydi".
  Faollik hisobi, referal va guruhga qo'shilish kuzatuvi — middleware orqali.
* To'lovlar faqat "v5vip:" payloadlarni ushlaydi (filtr darajasida), premium.py
  va donate.py to'lovlariga tegmaydi.
* VIP / Premium / Pro mavjud tizimga ulangan: extras.add_premium,
  extras.add_group_premium, v3.add_pro (alohida "v5_vip" jadvallari yo'q).
* Mafia/Taxt lobbi pin watchdogi to'g'rilangan (kalit xatosi, flood yo'q).
* Rassilka va admin panel tugmalari haqiqatan ishlaydi.
* Do'kon: faqat REAL ishlaydigan buyumlar (Mute, Sirli Sandiq).
* Qora Bozor: haftalik zaxira, atomar sotib olish (ikki marta sotilmaydi).
* Referal: har bir taklif qilingan odam uchun BIR marta mukofot.
* /spin: kunlik limit atomar, klanlar eski yf_clans dan ko'chiriladi.

O'rnatish: v5_ornatish.py ni ishga tushiring (yoki README oxiriga qarang).
"""
from errlog import swallow
import asyncio
import html
import logging
import random
import re
import time
from collections import defaultdict, deque
from datetime import timedelta

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    ChatPermissions,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
import economy
from database import DB, add_coins, db, ensure_user, get_coins, take_coins, use_limit
from extras import (
    add_group_premium,
    add_premium,
    fmt,
    group_until,
    is_group_premium,
    left_text,
    premium_until,
    record_payment,
)
from state import games
from timeutils import now_tz, today_str
from utils import is_admin, mention, spawn

router = Router()

GROUPS = {"group", "supergroup"}
ADMIN_ID = getattr(config, "ADMIN_ID", 0)
START_COINS = getattr(config, "START_COINS", 0)


# ============================================================
# UMUMIY YORDAMCHILAR
# ============================================================
def esc(s):
    return html.escape(str(s if s is not None else ""))


def now_ts():
    return int(time.time())


def pro_until(chat_id):
    r = db("SELECT until FROM pro_groups WHERE chat_id=?", (chat_id,)).fetchone()
    return r["until"] if r else 0


def add_pro(chat_id, days):
    if days <= 0:
        db("UPDATE pro_groups SET until=0 WHERE chat_id=?", (chat_id,))
        return 0
    until = max(now_ts(), pro_until(chat_id)) + days * 86400
    db(
        "INSERT INTO pro_groups(chat_id,until) VALUES(?,?) "
        "ON CONFLICT(chat_id) DO UPDATE SET until=excluded.until",
        (chat_id, until),
    )
    return until


def _ensure_row(chat_id, uid, name="Foydalanuvchi"):
    """users jadvalida qator bo'lmasa yaratadi (add_coins faqat UPDATE qiladi)."""
    db(
        "INSERT OR IGNORE INTO users(chat_id,user_id,name,coins) VALUES(?,?,?,?)",
        (chat_id, uid, name, START_COINS),
    )


# ============================================================
# v5 JADVALLAR
# ============================================================
DB.executescript(
    """
CREATE TABLE IF NOT EXISTS v5_meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS v5_pins(
    chat_id INTEGER, msg_id INTEGER, kind TEXT, ts INTEGER,
    PRIMARY KEY(chat_id, msg_id)
);
CREATE TABLE IF NOT EXISTS v5_receipts(
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, target INTEGER, user_id INTEGER,
    name TEXT, plan TEXT, file_id TEXT, status TEXT DEFAULT 'pending', ts INTEGER
);
CREATE TABLE IF NOT EXISTS v5_noactivity(chat_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS v5_inventory(
    chat_id INTEGER, user_id INTEGER, code TEXT, qty INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, user_id, code)
);
CREATE TABLE IF NOT EXISTS v5_clans(
    chat_id INTEGER, name_key TEXT, name TEXT, owner_id INTEGER, icon TEXT DEFAULT '🏰',
    created INTEGER, PRIMARY KEY(chat_id, name_key), UNIQUE(chat_id, owner_id)
);
CREATE TABLE IF NOT EXISTS v5_clan_members(
    chat_id INTEGER, clan_key TEXT, user_id INTEGER, name TEXT, joined INTEGER,
    PRIMARY KEY(chat_id, clan_key, user_id)
);
CREATE TABLE IF NOT EXISTS v5_wheel(
    user_id INTEGER, day TEXT, spins INTEGER DEFAULT 0, PRIMARY KEY(user_id, day)
);
CREATE TABLE IF NOT EXISTS v5_ref(
    user_id INTEGER PRIMARY KEY, inviter INTEGER, ts INTEGER, rewarded INTEGER DEFAULT 0,
    chat_id INTEGER DEFAULT 0, paid_ts INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS v5_ref_rewards(
    user_id INTEGER, milestone INTEGER, ts INTEGER,
    PRIMARY KEY(user_id, milestone)
);
CREATE TABLE IF NOT EXISTS v5_market(
    chat_id INTEGER, week TEXT, lot INTEGER, sold INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, week, lot)
);
"""
)
DB.commit()

for _sql in (  # eski v5_ref jadvalini yangilash (ustun bo'lsa e'tibor berilmaydi)
    "ALTER TABLE v5_ref ADD COLUMN chat_id INTEGER DEFAULT 0",
    "ALTER TABLE v5_ref ADD COLUMN paid_ts INTEGER DEFAULT 0",
):
    try:
        DB.execute(_sql)
        DB.commit()
    except Exception:
        pass


def _migrate_old():
    """Eski yangi_funksiyalar.py dagi klanlarni v5 ga ko'chiradi (bir marta, xavfsiz)."""
    try:
        rows = DB.execute("SELECT chat_id,name_key,name,owner_id FROM yf_clans").fetchall()
    except Exception:
        return
    for r in rows:
        try:
            DB.execute(
                "INSERT OR IGNORE INTO v5_clans(chat_id,name_key,name,owner_id,icon,created) "
                "VALUES(?,?,?,?,?,?)",
                (r[0], re.sub(r"\s+", " ", (r[1] or "").strip().lower())[:40], r[2], r[3], "🏰", now_ts()),
            )
            nm = DB.execute("SELECT name FROM users WHERE chat_id=? AND user_id=?", (r[0], r[3])).fetchone()
            DB.execute(
                "INSERT OR IGNORE INTO v5_clan_members(chat_id,clan_key,user_id,name,joined) VALUES(?,?,?,?,?)",
                (r[0], re.sub(r"\s+", " ", (r[1] or "").strip().lower())[:40], r[3], nm[0] if nm else "—", now_ts()),
            )
        except Exception:
            logging.exception("v5 migratsiya (klan)")
    DB.commit()


_migrate_old()

DEFAULT_AD_TEXT = (
    "🎮 <b>Bu bot sizning guruhingizda ham ishlaydi!</b>\n"
    "O'yinlar, viktorinalar, mafia va ko'proq — bepul qo'shing 👇"
)


def ad_text():
    r = db("SELECT value FROM v5_meta WHERE key='ad_text'").fetchone()
    return r["value"] if r and r["value"] else DEFAULT_AD_TEXT


def set_ad_text(text):
    db(
        "INSERT INTO v5_meta(key,value) VALUES('ad_text',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (text[:800],),
    )


# ============================================================
# MIDDLEWARE: faollik, referal, referal bonusi (hech narsani yutmaydi)
# ============================================================
REF_COINS = getattr(config, "REF_REWARD", 500)
REF_VIP_DAYS = getattr(config, "REF_PREMIUM_DAYS", 3)
REF_POINTS = getattr(config, "REF_POINTS", 30)
REF_INVITEE_GIFT = getattr(config, "REF_INVITEE_GIFT", 50)
REF_MILESTONES = getattr(config, "REF_MILESTONES", (1, 3, 5, 10))
REF_PREMIUM_AT = getattr(config, "REF_PREMIUM_AT", 3)
REF_TIER_COINS = getattr(config, "REF_TIER_COINS", {5: 2000, 10: 5000})
REF_TIER_PREMIUM = getattr(config, "REF_TIER_PREMIUM", {10: 7})


def _ref_paid(uid):
    # Faqat o'z `users` qatorida emas — global: har bir odam uchun bir marta
    return db("SELECT COUNT(*) c FROM v5_ref WHERE inviter=? AND rewarded=1", (uid,)).fetchone()["c"]


def _ref_pending(uid):
    return db("SELECT COUNT(*) c FROM v5_ref WHERE inviter=? AND rewarded=0", (uid,)).fetchone()["c"]


def _ref_next_milestone(paid):
    for m in REF_MILESTONES:
        if paid < m:
            return m
    return None


def _ref_tier_line(paid):
    nxt = _ref_next_milestone(paid)
    if nxt is None:
        return "🏆 Barcha darajalar tugallandi! Eng yuqori darajadasiz."
    reward = []
    if nxt == REF_PREMIUM_AT:
        reward.append(f"💎 {REF_VIP_DAYS} kun Premium")
    if nxt in REF_TIER_COINS:
        reward.append(f"🪙 {fmt(REF_TIER_COINS[nxt])}")
    if nxt in REF_TIER_PREMIUM:
        reward.append(f"💎 {REF_TIER_PREMIUM[nxt]} kun Premium")
    tail = f" — {', '.join(reward)}" if reward else ""
    return f"🎯 Keyingi daraja: <b>{nxt}</b> taklif{tail} — yana <b>{nxt - paid}</b> ta"


def _ref_progress_block(paid):
    lines = ["🏅 <b>Darajalar:</b>"]
    for m in REF_MILESTONES:
        got = "✅" if paid >= m else "▫️"
        reward = []
        if m == REF_PREMIUM_AT:
            reward.append(f"💎 {REF_VIP_DAYS} kun Premium")
        if m in REF_TIER_COINS:
            reward.append(f"🪙 {fmt(REF_TIER_COINS[m])}")
        if m in REF_TIER_PREMIUM:
            reward.append(f"💎 {REF_TIER_PREMIUM[m]} kun Premium")
        tail = f" — {', '.join(reward)}" if reward else ""
        lines.append(f"{got} {m} taklif{tail}")
    return "\n".join(lines)


def _known_user(uid):
    """Taklif qiluvchi haqiqiy bot foydalanuvchimi (guruhda yoki botga /start bosgan)."""
    if db("SELECT 1 FROM users WHERE user_id=?", (uid,)).fetchone():
        return True
    try:
        return bool(db("SELECT 1 FROM bot_users WHERE user_id=?", (uid,)).fetchone())
    except Exception:
        return False


def _ref_mint_left(cid, amount):
    cap = config.MINT_DAILY_CAP.get("referral")
    if cap is None:
        return True
    r = db(
        "SELECT amount FROM mint_log WHERE chat_id=? AND day=? AND kind='referral'",
        (cid, today_str()),
    ).fetchone()
    used = r["amount"] if r else 0
    return used + amount <= cap


def _ref_mint_add(cid, amount):
    db(
        "INSERT INTO mint_log(chat_id,day,kind,amount) VALUES(?,?,'referral',?) "
        "ON CONFLICT(chat_id,day,kind) DO UPDATE SET amount=amount+excluded.amount",
        (cid, today_str(), amount),
    )


def _ref_anchor(invitee, inviter, current_chat):
    """Mukofot beriladigan guruh: invitee REF_POINTS to'plagan va inviter ham bor.
    (chat_id, points) yoki (None, 0)."""
    rows = db(
        "SELECT a.chat_id, COALESCE(SUM(a.points),0) p FROM activity a "
        "JOIN users u ON u.chat_id=a.chat_id AND u.user_id=? "
        "WHERE a.user_id=? GROUP BY a.chat_id ORDER BY p DESC",
        (inviter, invitee),
    ).fetchall()
    valid = [r for r in rows if r["p"] >= REF_POINTS]
    if valid:
        for r in valid:
            if r["chat_id"] == current_chat:
                return r["chat_id"], r["p"]
        return valid[0]["chat_id"], valid[0]["p"]
    # inviter bu guruhlarda yo'q, lekin langar guruhda ball yetarli bo'lsa — shu yerda
    if current_chat:
        r = db(
            "SELECT COALESCE(SUM(points),0) p FROM activity WHERE chat_id=? AND user_id=?",
            (current_chat, invitee),
        ).fetchone()
        if r and r["p"] >= REF_POINTS:
            return current_chat, r["p"]
    return None, 0


def _grant_tiers(inviter, paid, cid):
    """Yangi darajaga yetganda bir martalik sovg'alar. Natija: xabar qatorlari."""
    if paid not in REF_MILESTONES:
        return []
    if db("SELECT 1 FROM v5_ref_rewards WHERE user_id=? AND milestone=?", (inviter, paid)).fetchone():
        return []
    db("INSERT OR IGNORE INTO v5_ref_rewards(user_id,milestone,ts) VALUES(?,?,?)", (inviter, paid, now_ts()))
    out = []
    if paid == REF_PREMIUM_AT:
        until = add_premium(inviter, REF_VIP_DAYS)
        out.append(f"💎 <b>{REF_VIP_DAYS} kun Premium</b> sovg'a qilindi ({left_text(until)})")
    if paid in REF_TIER_COINS:
        add_coins(cid, inviter, REF_TIER_COINS[paid])
        out.append(f"🪙 <b>+{fmt(REF_TIER_COINS[paid])}</b> bonus coin")
    if paid in REF_TIER_PREMIUM:
        until = add_premium(inviter, REF_TIER_PREMIUM[paid])
        out.append(f"💎 <b>{REF_TIER_PREMIUM[paid]} kun Premium</b> sovg'a qilindi ({left_text(until)})")
    return out

ACTIVITY_WINDOW = 600
ACTIVITY_THRESHOLD = 5
ACTIVITY_COOLDOWN = 3600
_act_msgs = defaultdict(deque)  # chat_id -> deque[(ts, uid)]
_act_last = {}


def _games_menu_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="🎮 O'yinlar menyusi", callback_data="menu:games")
    kb.button(text="🧠 Viktorina", callback_data="g:quiz")
    kb.button(text="✊✌️✋ TQQ", callback_data="g:tqq")
    kb.button(text="❌⭕ X-O", callback_data="g:xo")
    kb.button(text="🎭 Mafia", callback_data="g:mafia")
    kb.button(text="🏰 Taxtlar", callback_data="g:taxt")
    kb.adjust(1, 2, 2, 1)
    return kb.as_markup()


def _chat_has_game(cid):
    for g in list(games.values()):
        if g.get("chat") == cid and g.get("state") not in ("cancelled", "end", None):
            return True
    return False


async def _send_activity(bot: Bot, cid):
    try:
        await bot.send_message(
            cid,
            "🎮 <b>Guruh jonlandi!</b>\nO'yin o'ynab, tanga va reyting yig'ing 👇",
            reply_markup=_games_menu_kb(),
        )
    except Exception:
        swallow()


def _count_activity(m: Message, bot: Bot):
    cid, t = m.chat.id, now_ts()
    dq = _act_msgs[cid]
    dq.append((t, m.from_user.id))
    while dq and t - dq[0][0] > ACTIVITY_WINDOW:
        dq.popleft()
    if len(dq) < ACTIVITY_THRESHOLD or len({u for _, u in dq}) < 2:
        return
    if t - _act_last.get(cid, 0) < ACTIVITY_COOLDOWN:
        return
    if db("SELECT 1 FROM v5_noactivity WHERE chat_id=?", (cid,)).fetchone() or _chat_has_game(cid):
        return
    _act_last[cid] = t
    dq.clear()
    spawn(_send_activity(bot, cid))


async def _register_ref(m: Message, bot: Bot):
    args = (m.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].startswith("ref_"):
        return
    try:
        inviter = int(args[1][4:])
    except ValueError:
        return
    invitee = m.from_user.id
    if inviter == invitee:
        return
    if db("SELECT 1 FROM v5_ref WHERE user_id=?", (invitee,)).fetchone():
        return
    # faqat HAQIQIY yangi odam: hali hech bir guruhda o'ynamagan
    if db("SELECT 1 FROM users WHERE user_id=?", (invitee,)).fetchone():
        return
    # taklif qiluvchi haqiqiy bot foydalanuvchisi bo'lsin
    if not _known_user(inviter):
        return
    db("INSERT OR IGNORE INTO v5_ref(user_id,inviter,ts) VALUES(?,?,?)", (invitee, inviter, now_ts()))


async def _ref_bonus_on_join(m: Message, bot: Bot):
    """Yangi a'zo guruhga qo'shildi: langar guruhni belgilaymiz. Mukofot faollashganda beriladi."""
    cid = m.chat.id
    for u in m.new_chat_members or []:
        if u.is_bot:
            continue
        r = db("SELECT inviter, chat_id FROM v5_ref WHERE user_id=? AND rewarded=0", (u.id,)).fetchone()
        if not r:
            continue
        if not r["chat_id"]:  # birinchi guruh — mukofot shu guruhda beriladi
            db("UPDATE v5_ref SET chat_id=? WHERE user_id=? AND chat_id=0", (cid, u.id))
            try:
                await bot.send_message(
                    r["inviter"],
                    f"🎉 <b>Taklifingiz qabul qilindi!</b>\n"
                    f"{esc(u.full_name)} guruhga qo'shildi.\n"
                    f"U <b>{REF_POINTS} faollik ball</b> to'plagach sizga "
                    f"<b>+{fmt(REF_COINS)} 🪙</b> beriladi.",
                )
            except Exception:
                swallow()


async def job_ref_rewards(bot: Bot):
    """Kutilayotgan referallar: invitee faollashsa, taklif qiluvchi mukofot oladi.

    Anti-fraud: faqat yangi odam, o'ziga taklif yo'q, faollik sharti, kunlik limit.
    """
    old = now_ts() - config.REF_EXPIRE_DAYS * 86400
    db("UPDATE v5_ref SET rewarded=2 WHERE rewarded=0 AND ts<?", (old,))  # muddati o'tdi
    rows = db("SELECT user_id, inviter, chat_id FROM v5_ref WHERE rewarded=0 ORDER BY ts LIMIT 300").fetchall()
    done = []
    for r in rows:
        invitee, inviter = r["user_id"], r["inviter"]
        cid, _pts = _ref_anchor(invitee, inviter, r["chat_id"])
        if not cid:
            continue
        kind = f"ref:{inviter}"
        got = db(
            "SELECT COALESCE(amount,0) a FROM mint_log WHERE chat_id=? AND day=? AND kind=?",
            (cid, today_str(), kind),
        ).fetchone()
        if got and got["a"] >= config.REF_DAILY_CAP:
            continue  # bir odamning kunlik limiti — ertaga
        if not _ref_mint_left(cid, REF_COINS):
            continue  # guruhning kunlik referal limiti tugadi — ertaga
        # atomar: bir marta
        cur = db(
            "UPDATE v5_ref SET rewarded=1, chat_id=?, paid_ts=? WHERE user_id=? AND rewarded=0",
            (cid, now_ts(), invitee),
        )
        if cur.rowcount != 1:
            continue
        _ref_mint_add(cid, REF_COINS)
        # taklif qiluvchiga coin
        nm = db("SELECT name FROM users WHERE user_id=? LIMIT 1", (inviter,)).fetchone()
        inviter_name = nm["name"] if nm and nm["name"] else "Do‘st"
        _ensure_row(cid, inviter, inviter_name)
        add_coins(cid, inviter, REF_COINS)
        # taklif qilingan odamga kichik sovg'a
        inm = db("SELECT name FROM users WHERE chat_id=? AND user_id=?", (cid, invitee)).fetchone()
        invitee_name = inm["name"] if inm and inm["name"] else "a’zo"
        _ensure_row(cid, invitee, invitee_name)
        add_coins(cid, invitee, REF_INVITEE_GIFT)
        # kunlik hisob (bir odam kuniga REF_DAILY_CAP tagacha)
        db(
            "INSERT INTO mint_log(chat_id,day,kind,amount) VALUES(?,?,?,1) "
            "ON CONFLICT(chat_id,day,kind) DO UPDATE SET amount=amount+1",
            (cid, today_str(), kind),
        )
        paid = _ref_paid(inviter)
        tier_msgs = _grant_tiers(inviter, paid, cid)
        # guruhga e'lon
        try:
            await bot.send_message(
                cid,
                f"🤝 {mention(inviter, inviter_name)} taklif qilgan "
                f"{mention(invitee, invitee_name)} faol bo'ldi!\n"
                f"Taklif mukofoti: <b>+{fmt(REF_COINS)} 🪙</b>",
            )
            await asyncio.sleep(config.BCAST_DELAY)
        except Exception:
            swallow()
        # taklif qiluvchiga hisobot
        try:
            await bot.send_message(
                inviter,
                "\n".join(
                    [
                        "✅ <b>Referal mukofoti!</b>",
                        f"Taklifingiz tasdiqlandi: <b>+{fmt(REF_COINS)} 🪙</b>",
                        f"Jami tasdiqlangan: <b>{paid}</b>",
                        _ref_tier_line(paid),
                    ]
                    + tier_msgs
                ),
            )
        except Exception:
            swallow()
        try:
            await bot.send_message(
                invitee,
                f"🎁 <b>Taklif sovg'asi!</b>\nSizga <b>+{fmt(REF_INVITEE_GIFT)} 🪙</b> berildi.",
            )
        except Exception:
            swallow()
        done.append((cid, inviter, invitee))
    return done


class V5Middleware(BaseMiddleware):
    """Xabarlarni kuzatadi va DOIM keyingi handlerga o'tkazadi."""

    async def __call__(self, handler, event, data):
        try:
            bot = data.get("bot")
            if isinstance(event, Message) and event.from_user and not event.from_user.is_bot:
                if event.chat.type == "private":
                    if (event.text or "").startswith("/start"):
                        await _register_ref(event, bot)
                elif event.chat.type in GROUPS:
                    if event.new_chat_members:
                        await _ref_bonus_on_join(event, bot)
                    elif event.text and not event.text.startswith("/"):
                        _count_activity(event, bot)
            elif isinstance(event, Message) and event.new_chat_members and event.chat.type in GROUPS:
                await _ref_bonus_on_join(event, data.get("bot"))
        except Exception:
            logging.exception("v5 middleware xatosi")
        return await handler(event, data)


router.message.outer_middleware(V5Middleware())


@router.message(Command("jonlanish"), F.chat.type.in_(GROUPS))
async def cmd_activity_toggle(m: Message, command: CommandObject, bot: Bot):
    if not await is_admin(bot, m.chat.id, m.from_user.id):
        return await m.reply("⛔ Faqat adminlar uchun.")
    a = (command.args or "").strip().lower()
    if a == "off":
        db("INSERT OR IGNORE INTO v5_noactivity(chat_id) VALUES(?)", (m.chat.id,))
        return await m.reply("🔕 Avto o'yin taklifi o'chirildi.")
    if a == "on":
        db("DELETE FROM v5_noactivity WHERE chat_id=?", (m.chat.id,))
        return await m.reply("🔔 Avto o'yin taklifi yoqildi.")
    await m.reply("Foydalanish: /jonlanish on yoki /jonlanish off")


# ============================================================
# 1: MAFIA / TAXT LOBBI AVTO-PIN
# ============================================================
PIN_INTERVAL = 3
_pinned = {}  # (chat_id, msg_id) -> kind


async def _pin(bot: Bot, chat_id, msg_id, kind):
    _pinned[(chat_id, msg_id)] = kind  # muvaffaqiyatsiz bo'lsa ham qayta urinmaymiz (flood yo'q)
    try:
        await bot.pin_chat_message(chat_id, message_id=msg_id, disable_notification=True)
        db(
            "INSERT OR REPLACE INTO v5_pins(chat_id,msg_id,kind,ts) VALUES(?,?,?,?)",
            (chat_id, msg_id, kind, now_ts()),
        )
    except Exception as e:
        logging.info("v5 pin bo'lmadi (%s): %s", chat_id, e)


async def _unpin(bot: Bot, chat_id, msg_id):
    try:
        await bot.unpin_chat_message(chat_id, message_id=msg_id)
    except Exception:
        swallow()
    db("DELETE FROM v5_pins WHERE chat_id=? AND msg_id=?", (chat_id, msg_id))
    _pinned.pop((chat_id, msg_id), None)


def _lobbies():
    out = {}
    for g in list(games.values()):
        if g.get("type") in ("mafia", "taxt") and g.get("state") == "lobby" and g.get("msg") and g.get("chat"):
            out[(g["chat"], g["msg"])] = g.get("type")
    return out


async def pin_watchdog(bot: Bot):
    # bot qulab tushgan bo'lsa, qolib ketgan pinlarni yechamiz
    try:
        for r in db("SELECT chat_id,msg_id FROM v5_pins").fetchall():
            await _unpin(bot, r["chat_id"], r["msg_id"])
    except Exception:
        logging.exception("v5 pin tiklash")
    while True:
        try:
            lob = _lobbies()
            for key, kind in lob.items():
                if key not in _pinned:
                    await _pin(bot, key[0], key[1], kind)
            for key in list(_pinned):
                if key not in lob:
                    await _unpin(bot, key[0], key[1])
        except Exception:
            logging.exception("v5 pin_watchdog xatosi")
        await asyncio.sleep(PIN_INTERVAL)


@router.startup()
async def _v5_startup(bot: Bot):
    spawn(pin_watchdog(bot))
    logging.info("v5 ishga tushdi (pin watchdog).")


@router.message(Command("pinmafia"), F.chat.type.in_(GROUPS))
async def cmd_pin_mafia(m: Message, bot: Bot):
    if not await is_admin(bot, m.chat.id, m.from_user.id):
        return await m.reply("⛔ Faqat adminlar uchun.")
    for (cid, mid), kind in _lobbies().items():
        if cid == m.chat.id:
            await _pin(bot, cid, mid, kind)
            return await m.reply("📌 Lobbi pin qilindi.")
    await m.reply("Bu guruhda faol lobbi topilmadi.")


@router.message(Command("unpinmafia"), F.chat.type.in_(GROUPS))
async def cmd_unpin_mafia(m: Message, bot: Bot):
    if not await is_admin(bot, m.chat.id, m.from_user.id):
        return await m.reply("⛔ Faqat adminlar uchun.")
    for (cid, mid) in list(_pinned):
        if cid == m.chat.id:
            await _unpin(bot, cid, mid)
    await m.reply("📌 Pinlar yechildi.")


# ============================================================
# 2: TUGMALI ADMIN PANEL (/admin)
# ============================================================
ADMIN_MAIN_TEXT = "🛠 <b>Admin panel v5</b>\n\nBo'limni tanlang:"
_wait = {}  # ADMIN_ID -> {"mode": ..., ...}


def admin_main_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="📋 Guruhlar", callback_data="v5a:groups:0")
    kb.button(text="📢 Rassilka", callback_data="v5a:bcast")
    kb.button(text="👑 VIP berish", callback_data="v5a:vip")
    kb.button(text="📊 Statistika", callback_data="v5a:stats")
    kb.button(text="🔗 Referal", callback_data="v5a:ref")
    kb.button(text="📝 Mini-reklama matni", callback_data="v5a:adtext")
    kb.adjust(2, 2, 2)
    return kb.as_markup()


def _back_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Admin panel", callback_data="v5a:main")]]
    )


def _is_admin_cb(cb: CallbackQuery):
    return bool(cb.from_user) and cb.from_user.id == ADMIN_ID


@router.message(Command("admin"), F.chat.type == "private")
async def cmd_admin(m: Message):
    if not m.from_user or m.from_user.id != ADMIN_ID:
        return
    _wait.pop(ADMIN_ID, None)
    await m.answer(ADMIN_MAIN_TEXT, reply_markup=admin_main_kb())


@router.callback_query(F.data == "v5a:main")
async def cb_admin_main(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    _wait.pop(ADMIN_ID, None)
    try:
        await cb.message.edit_text(ADMIN_MAIN_TEXT, reply_markup=admin_main_kb())
    except TelegramBadRequest:
        pass
    await cb.answer()


# --- Guruhlar
GROUPS_PER_PAGE = 8


@router.callback_query(F.data.startswith("v5a:groups:"))
async def cb_groups(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    page = max(0, int(cb.data.split(":")[2]))
    total = db("SELECT COUNT(*) c FROM groups").fetchone()["c"]
    rows = db(
        "SELECT chat_id,title FROM groups ORDER BY title LIMIT ? OFFSET ?",
        (GROUPS_PER_PAGE, page * GROUPS_PER_PAGE),
    ).fetchall()
    if not rows:
        return await cb.answer("Guruh yo'q.", show_alert=True)
    kb = InlineKeyboardBuilder()
    lines = [f"📋 <b>Guruhlar</b> ({page * GROUPS_PER_PAGE + 1}–{page * GROUPS_PER_PAGE + len(rows)} / {total})\n"]
    for r in rows:
        title = esc(r["title"] or "—")
        lines.append(f"• <b>{title}</b>  <code>{r['chat_id']}</code>")
        kb.button(text=f"⚙️ {(r['title'] or '—')[:22]}", callback_data=f"v5a:g:{r['chat_id']}:{page}")
    kb.adjust(1)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"v5a:groups:{page - 1}"))
    if (page + 1) * GROUPS_PER_PAGE < total:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"v5a:groups:{page + 1}"))
    if nav:
        kb.row(*nav)
    kb.row(InlineKeyboardButton(text="⬅️ Admin panel", callback_data="v5a:main"))
    try:
        await cb.message.edit_text("\n".join(lines), reply_markup=kb.as_markup())
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.callback_query(F.data.startswith("v5a:g:"))
async def cb_group_detail(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    _, _, cid_s, page_s = cb.data.split(":")
    cid = int(cid_s)
    row = db("SELECT title FROM groups WHERE chat_id=?", (cid,)).fetchone()
    gu, pr = group_until(cid), pro_until(cid)
    text = (
        f"⚙️ <b>{esc(row['title'] if row else '—')}</b>\n<code>{cid}</code>\n\n"
        f"💎 Premium: {left_text(gu) if gu > now_ts() else 'yo‘q'}\n"
        f"👑 Pro: {left_text(pr) if pr > now_ts() else 'yo‘q'}"
    )
    kb = InlineKeyboardBuilder()
    kb.button(text="📢 Shu guruhga xabar", callback_data=f"v5a:bg:{cid}")
    kb.button(text="🔗 Invite link", callback_data=f"v5a:inv:{cid}")
    kb.button(text="🗑 Ro'yxatdan o'chirish", callback_data=f"v5a:gdel:{cid}")
    kb.button(text="⬅️ Orqaga", callback_data=f"v5a:groups:{page_s}")
    kb.adjust(1)
    try:
        await cb.message.edit_text(text, reply_markup=kb.as_markup())
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.callback_query(F.data.startswith("v5a:inv:"))
async def cb_invite(cb: CallbackQuery, bot: Bot):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    cid = int(cb.data.split(":")[2])
    try:
        link = await bot.export_chat_invite_link(cid)  # doimiy link, har safar yangi yaratilmaydi
        await cb.message.answer(f"🔗 <code>{esc(link)}</code>")
        await cb.answer()
    except Exception as e:
        await cb.answer(f"Xato: {str(e)[:150]}", show_alert=True)


@router.callback_query(F.data.startswith("v5a:gdel:"))
async def cb_gdel(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    db("DELETE FROM groups WHERE chat_id=?", (int(cb.data.split(":")[2]),))
    await cb.answer("O'chirildi", show_alert=True)
    try:
        await cb.message.edit_text("🗑 Guruh ro'yxatdan o'chirildi.", reply_markup=_back_kb())
    except TelegramBadRequest:
        pass


# --- Rassilka: matn → ko'rib chiqish → tasdiq → yuborish
@router.callback_query(F.data == "v5a:bcast")
async def cb_bcast(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    _wait[ADMIN_ID] = {"mode": "bcast", "targets": None}
    await cb.message.answer(
        "📢 <b>Rassilka</b>\n\nXabarni yuboring (matn, rasm yoki video — izohi bilan).\n"
        "Hamma guruhlarga boradi. Bekor qilish: /admin",
    )
    await cb.answer()


@router.callback_query(F.data.startswith("v5a:bg:"))
async def cb_bcast_one(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    cid = int(cb.data.split(":")[2])
    _wait[ADMIN_ID] = {"mode": "bcast", "targets": [cid]}
    await cb.message.answer("📢 Xabarni yuboring (faqat shu guruhga). Bekor qilish: /admin")
    await cb.answer()


@router.callback_query(F.data == "v5a:adtext")
async def cb_adtext(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    _wait[ADMIN_ID] = {"mode": "adtext"}
    await cb.message.answer(
        f"📝 Joriy matn:\n\n{ad_text()}\n\nYangi matnni yuboring (HTML ruxsat, 800 belgigacha). Bekor: /admin"
    )
    await cb.answer()


def _admin_waiting(m: Message) -> bool:
    return bool(
        m.from_user
        and m.from_user.id == ADMIN_ID
        and m.chat.type == "private"
        and _wait.get(ADMIN_ID, {}).get("mode") in ("bcast", "adtext")
        and not (m.text or "").startswith("/")
    )


@router.message(_admin_waiting)
async def on_admin_input(m: Message, bot: Bot):
    st = _wait.get(ADMIN_ID) or {}
    if st.get("mode") == "adtext":
        if not m.text:
            return await m.answer("Faqat matn yuboring.")
        set_ad_text(m.html_text)
        _wait.pop(ADMIN_ID, None)
        return await m.answer("✅ Mini-reklama matni saqlandi.", reply_markup=_back_kb())
    # bcast: ko'rib chiqish
    targets = st.get("targets")
    if targets is None:
        targets = [r["chat_id"] for r in db("SELECT chat_id FROM groups").fetchall()]
    st.update(mode="bcast_confirm", targets=targets, src=(m.chat.id, m.message_id))
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=f"✅ Yuborish ({len(targets)} ta)", callback_data="v5a:bsend"),
                InlineKeyboardButton(text="❌ Bekor", callback_data="v5a:main"),
            ]
        ]
    )
    await m.answer("👆 Shu xabar yuboriladi. Tasdiqlaysizmi?", reply_markup=kb)


async def _do_bcast(bot: Bot, targets, src, report_to):
    ok = fail = 0
    for cid in targets:
        try:
            try:
                await bot.copy_message(cid, src[0], src[1])
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
                await bot.copy_message(cid, src[0], src[1])
            ok += 1
        except (TelegramForbiddenError, TelegramBadRequest):
            fail += 1
        except Exception:
            fail += 1
            logging.exception("v5 rassilka xatosi")
        await asyncio.sleep(0.07)
    try:
        await bot.send_message(report_to, f"📢 Rassilka tugadi.\n✅ Yuborildi: <b>{ok}</b>\n❌ Xato: <b>{fail}</b>")
    except Exception:
        swallow()


@router.callback_query(F.data == "v5a:bsend")
async def cb_bsend(cb: CallbackQuery, bot: Bot):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    st = _wait.pop(ADMIN_ID, None)
    if not st or st.get("mode") != "bcast_confirm":
        return await cb.answer("Eskirgan. Qaytadan boshlang.", show_alert=True)
    spawn(_do_bcast(bot, st["targets"], st["src"], cb.from_user.id))
    try:
        await cb.message.edit_text(f"⏳ Yuborilmoqda… ({len(st['targets'])} ta guruh)")
    except TelegramBadRequest:
        pass
    await cb.answer()


# --- Statistika / Referal / VIP berish
@router.callback_query(F.data == "v5a:stats")
async def cb_stats(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    n = now_ts()

    def c(sql, a=()):
        return db(sql, a).fetchone()[0]

    pending = c("SELECT COUNT(*) FROM v5_receipts WHERE status='pending'")
    text = (
        "📊 <b>Statistika</b>\n\n"
        f"👥 Guruhlar: <b>{c('SELECT COUNT(*) FROM groups')}</b>\n"
        f"🙋 O'yinchilar (noyob): <b>{c('SELECT COUNT(DISTINCT user_id) FROM users')}</b>\n"
        f"💎 Premium odamlar: <b>{c('SELECT COUNT(*) FROM premium_users WHERE until>?', (n,))}</b>\n"
        f"💎 Premium guruhlar: <b>{c('SELECT COUNT(*) FROM premium_groups WHERE until>?', (n,))}</b>\n"
        f"👑 Pro guruhlar: <b>{c('SELECT COUNT(*) FROM pro_groups WHERE until>?', (n,))}</b>\n"
        f"🧾 Kutilayotgan cheklar: <b>{pending}</b>\n"
        f"🏰 Klanlar: <b>{c('SELECT COUNT(*) FROM v5_clans')}</b>"
    )
    try:
        await cb.message.edit_text(text, reply_markup=_back_kb())
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.callback_query(F.data == "v5a:ref")
async def cb_admin_ref(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    tot = db(
        "SELECT COUNT(*) c, "
        "COALESCE(SUM(CASE WHEN rewarded=1 THEN 1 ELSE 0 END),0) r, "
        "COALESCE(SUM(CASE WHEN rewarded=0 THEN 1 ELSE 0 END),0) p "
        "FROM v5_ref"
    ).fetchone()
    top = db(
        "SELECT inviter, COUNT(*) c FROM v5_ref WHERE rewarded=1 GROUP BY inviter ORDER BY c DESC LIMIT 5"
    ).fetchall()
    lines = [
        "🔗 <b>Referal</b>\n",
        f"Har bir taklif: <b>{fmt(REF_COINS)} 🪙</b> (sizga) + <b>{fmt(REF_INVITEE_GIFT)} 🪙</b> (do'stga)",
        f"Shart: do'st <b>{REF_POINTS} ball</b> to'plashi. Kunlik: {config.REF_DAILY_CAP} ta / odam",
        f"Darajalar: {', '.join(str(m) for m in REF_MILESTONES)} (3 — 💎 {REF_VIP_DAYS} kun)\n",
        f"Ro'yxatga olingan: <b>{tot['c']}</b> • tasdiqlangan: <b>{tot['r']}</b> • kutilmoqda: <b>{tot['p']}</b>\n",
        "<b>Top taklif qiluvchilar:</b>",
    ]
    lines += [f"• <code>{r['inviter']}</code> — {r['c']}" for r in top] or ["—"]
    lines.append("\nSozlama: config.py (REF_*)")
    try:
        await cb.message.edit_text("\n".join(lines), reply_markup=_back_kb())
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.callback_query(F.data == "v5a:vip")
async def cb_admin_vip(cb: CallbackQuery):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    try:
        await cb.message.edit_text(
            "👑 <b>VIP berish</b>\n\nShaxsiy chatda yozing:\n"
            "<code>/vipber user ID KUN</code> — odamga Premium\n"
            "<code>/vipber group ID KUN</code> — guruhga Premium\n"
            "<code>/vipber pro ID KUN</code> — guruhga Pro\n\n"
            "KUN = 0 bo'lsa o'chiriladi.",
            reply_markup=_back_kb(),
        )
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.message(Command("vipber"), F.chat.type == "private")
async def cmd_vipber(m: Message, command: CommandObject):
    if not m.from_user or m.from_user.id != ADMIN_ID:
        return
    a = (command.args or "").split()
    try:
        kind, target, days = a[0].lower(), int(a[1]), int(a[2])
        assert kind in ("user", "group", "pro") and 0 <= days <= 3650
    except Exception:
        return await m.reply("Format: /vipber user|group|pro ID KUN")
    until = _grant(kind, target, days)
    await m.reply(f"✅ Bajarildi. {left_text(until) if until else 'O‘chirildi'}")


# ============================================================
# 3: VIP / PREMIUM / PRO (mavjud tizimga ulangan)
# ============================================================
VIP_PLANS = {"7": (7, 0.35), "30": (30, 1.0), "90": (90, 2.5)}  # kun, narx koeffitsienti (30 kun = 1.0)
KINDS = {
    "user": ("💎 Shaxsiy Premium", "PREMIUM_USER_STARS", 75),
    "group": ("💎 Guruh Premium", "PREMIUM_GROUP_STARS", 300),
    "pro": ("👑 Guruh Pro", "PRO_GROUP_STARS", 600),
}


def _stars(kind, plan):
    base = getattr(config, KINDS[kind][1], KINDS[kind][2])
    return max(1, round(base * VIP_PLANS[plan][1]))


def _som(kind, plan):
    return _stars(kind, plan) * getattr(config, "STAR_SOM", 200)


def _grant(kind, target, days):
    if kind == "user":
        return add_premium(target, days)
    if kind == "group":
        return add_group_premium(target, days)
    return add_pro(target, days)


def _vip_main_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="💎 Shaxsiy Premium", callback_data="vip:show:user")
    kb.button(text="💎 Guruh Premium", callback_data="vip:show:group")
    kb.button(text="👑 Guruh Pro", callback_data="vip:show:pro")
    kb.adjust(1)
    return kb.as_markup()


VIP_MAIN_TEXT = (
    "💎 <b>Premium va Pro paketlar</b>\n\n"
    "• <b>Shaxsiy Premium</b> — bonus, unvon, ko'proq kunlik limitlar\n"
    "• <b>Guruh Premium</b> — guruh uchun qo'shimcha sozlamalar va hisobotlar\n"
    "• <b>Guruh Pro</b> — Premium + turnir, lotereya va boshqa Pro imkoniyatlar\n\n"
    "To'lov: ⭐ Stars yoki 💳 karta (chek orqali)."
)


@router.message(Command("vip"), F.chat.type.in_(GROUPS | {"private"}))
async def cmd_vip(m: Message):
    await m.answer(VIP_MAIN_TEXT, reply_markup=_vip_main_kb())


@router.callback_query(F.data == "vip:main")
async def cb_vip_main(cb: CallbackQuery):
    try:
        await cb.message.edit_text(VIP_MAIN_TEXT, reply_markup=_vip_main_kb())
    except TelegramBadRequest:
        pass
    await cb.answer()


def _target_for(cb: CallbackQuery, kind):
    """(target, xato_matni). Guruh paketlari faqat guruhda sotib olinadi."""
    if kind == "user":
        return cb.from_user.id, None
    if cb.message.chat.type not in GROUPS:
        return None, "Guruh paketlari uchun guruhda /vip yozing."
    return cb.message.chat.id, None


@router.callback_query(F.data.startswith("vip:show:"))
async def cb_vip_show(cb: CallbackQuery):
    kind = cb.data.split(":")[2]
    if kind not in KINDS:
        return await cb.answer()
    target, err = _target_for(cb, kind)
    if err:
        return await cb.answer(err, show_alert=True)
    cur = {"user": premium_until, "group": group_until, "pro": pro_until}[kind](target)
    st = f"✅ Faol: <b>{left_text(cur)}</b>\n\n" if cur > now_ts() else ""
    kb = InlineKeyboardBuilder()
    for plan, (days, _) in VIP_PLANS.items():
        kb.button(text=f"{days} kun — {_stars(kind, plan)} ⭐", callback_data=f"vip:buy:{kind}:{plan}")
    if getattr(config, "CARD_NUMBER", ""):
        kb.button(text="💳 Karta orqali", callback_data=f"vip:card:{kind}")
    kb.button(text="⬅️ Orqaga", callback_data="vip:main")
    kb.adjust(1)
    try:
        await cb.message.edit_text(f"<b>{KINDS[kind][0]}</b>\n\n{st}Muddatni tanlang:", reply_markup=kb.as_markup())
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.callback_query(F.data.startswith("vip:buy:"))
async def cb_vip_buy(cb: CallbackQuery, bot: Bot):
    _, _, kind, plan = cb.data.split(":")
    if kind not in KINDS or plan not in VIP_PLANS:
        return await cb.answer("Noto'g'ri paket.", show_alert=True)
    target, err = _target_for(cb, kind)
    if err:
        return await cb.answer(err, show_alert=True)
    days = VIP_PLANS[plan][0]
    try:
        await bot.send_invoice(
            chat_id=cb.from_user.id,
            title=f"{KINDS[kind][0]} — {days} kun",
            description=f"{KINDS[kind][0]} {days} kunga",
            payload=f"v5vip:{kind}:{target}:{plan}",
            currency="XTR",
            prices=[LabeledPrice(label=f"{days} kun", amount=_stars(kind, plan))],
        )
        await cb.answer("To'lov oynasi shaxsiy chatga yuborildi.")
    except TelegramForbiddenError:
        await cb.answer("Avval botga shaxsiy chatda /start bosing, keyin qayta urining.", show_alert=True)
    except Exception as e:
        await cb.answer(f"Xato: {str(e)[:150]}", show_alert=True)


def _parse_payload(p):
    try:
        tag, kind, target, plan = p.split(":")
        if tag != "v5vip" or kind not in KINDS or plan not in VIP_PLANS:
            return None
        return kind, int(target), plan
    except Exception:
        return None


@router.pre_checkout_query(F.invoice_payload.startswith("v5vip:"))
async def on_pre_checkout_v5(q: PreCheckoutQuery):
    parsed = _parse_payload(q.invoice_payload)
    if not parsed or q.total_amount != _stars(parsed[0], parsed[2]):
        return await q.answer(ok=False, error_message="Paket narxi o'zgargan. Qaytadan urinib ko'ring.")
    await q.answer(ok=True)


@router.message(F.successful_payment.invoice_payload.startswith("v5vip:"))
async def on_paid_v5(m: Message, bot: Bot):
    sp = m.successful_payment
    parsed = _parse_payload(sp.invoice_payload)
    if not parsed:
        return
    kind, target, plan = parsed
    if not record_payment(sp.telegram_payment_charge_id, f"v5{kind}", target, m.from_user.id, sp.total_amount):
        return  # takroriy
    days = VIP_PLANS[plan][0]
    until = _grant(kind, target, days)
    await m.answer(f"✅ {KINDS[kind][0]} faollashdi!\n{left_text(until)}")
    if kind != "user":
        try:
            await bot.send_message(target, f"{KINDS[kind][0]} faollashdi!\n{left_text(until)}")
        except Exception:
            swallow()
    if ADMIN_ID:
        try:
            await bot.send_message(
                ADMIN_ID,
                f"💰 v5 to'lov: <b>{sp.total_amount}</b> ⭐ • {KINDS[kind][0]} {days} kun\n"
                f"Target: <code>{target}</code> • User: <code>{m.from_user.id}</code>",
            )
        except Exception:
            swallow()


# --- Karta orqali
_card_pending = {}  # uid -> (kind, target, plan, ts)


@router.callback_query(F.data.startswith("vip:card:"))
async def cb_vip_card(cb: CallbackQuery):
    kind = cb.data.split(":")[2]
    if kind not in KINDS or not getattr(config, "CARD_NUMBER", ""):
        return await cb.answer("Karta to'lovi o'chirilgan.", show_alert=True)
    target, err = _target_for(cb, kind)
    if err:
        return await cb.answer(err, show_alert=True)
    kb = InlineKeyboardBuilder()
    for plan, (days, _) in VIP_PLANS.items():
        kb.button(text=f"{days} kun — {fmt(_som(kind, plan))} so'm", callback_data=f"vip:cp:{kind}:{plan}")
    kb.button(text="⬅️ Orqaga", callback_data=f"vip:show:{kind}")
    kb.adjust(1)
    try:
        await cb.message.edit_text("💳 Qaysi paket?", reply_markup=kb.as_markup())
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.callback_query(F.data.startswith("vip:cp:"))
async def cb_vip_cardplan(cb: CallbackQuery):
    _, _, kind, plan = cb.data.split(":")
    if kind not in KINDS or plan not in VIP_PLANS:
        return await cb.answer("Noto'g'ri paket.", show_alert=True)
    target, err = _target_for(cb, kind)
    if err:
        return await cb.answer(err, show_alert=True)
    _card_pending[cb.from_user.id] = (kind, target, plan, now_ts())
    owner = f" ({esc(config.CARD_OWNER)})" if getattr(config, "CARD_OWNER", "") else ""
    me_text = (
        f"💳 <b>Karta orqali to'lov</b>\n\n"
        f"Paket: <b>{KINDS[kind][0]} — {VIP_PLANS[plan][0]} kun</b>\n"
        f"Summa: <b>{fmt(_som(kind, plan))}</b> so'm\n"
        f"Karta: <code>{esc(config.CARD_NUMBER)}</code>{owner}\n\n"
        "To'lab, <b>chek rasmini botga shaxsiy chatda yuboring</b>. Admin tasdiqlagach faollashadi."
    )
    try:
        await cb.bot.send_message(cb.from_user.id, me_text)
        await cb.answer("Ko'rsatma shaxsiy chatga yuborildi.")
    except TelegramForbiddenError:
        _card_pending.pop(cb.from_user.id, None)
        await cb.answer("Avval botga shaxsiy chatda /start bosing.", show_alert=True)


def _has_card_pending(m: Message) -> bool:
    p = _card_pending.get(m.from_user.id) if m.from_user else None
    return bool(p and now_ts() - p[3] < 3600)


@router.message(F.photo, F.chat.type == "private", _has_card_pending)
async def on_vip_receipt(m: Message, bot: Bot):
    uid = m.from_user.id
    kind, target, plan, _ = _card_pending.pop(uid)
    if not ADMIN_ID:
        return await m.answer("Admin sozlanmagan.")
    file_id = m.photo[-1].file_id
    rid = db(
        "INSERT INTO v5_receipts(kind,target,user_id,name,plan,file_id,ts) VALUES(?,?,?,?,?,?,?)",
        (kind, target, uid, m.from_user.full_name, plan, file_id, now_ts()),
    ).lastrowid
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"vip:rok:{rid}"),
                InlineKeyboardButton(text="❌ Rad", callback_data=f"vip:rno:{rid}"),
            ]
        ]
    )
    await bot.send_photo(
        ADMIN_ID,
        file_id,
        caption=(
            f"💰 <b>Chek #{rid}</b>\n{KINDS[kind][0]} • {VIP_PLANS[plan][0]} kun • {fmt(_som(kind, plan))} so'm\n"
            f"👤 {esc(m.from_user.full_name)} (<code>{uid}</code>)\nTarget: <code>{target}</code>"
        ),
        reply_markup=kb,
    )
    await m.answer("✅ Chek yuborildi. Admin tasdiqlashini kuting.")


async def _review(cb: CallbackQuery, bot: Bot, ok: bool):
    if not _is_admin_cb(cb):
        return await cb.answer("⛔", show_alert=True)
    rid = int(cb.data.split(":")[2])
    cur = db(
        "UPDATE v5_receipts SET status=? WHERE id=? AND status='pending'",
        ("approved" if ok else "rejected", rid),
    )
    if cur.rowcount != 1:
        return await cb.answer("Allaqachon ko'rib chiqilgan.", show_alert=True)
    r = db("SELECT * FROM v5_receipts WHERE id=?", (rid,)).fetchone()
    if ok:
        until = _grant(r["kind"], r["target"], VIP_PLANS[r["plan"]][0])
        msg = f"✅ Chekingiz tasdiqlandi! {KINDS[r['kind']][0]}: {left_text(until)}"
    else:
        msg = "❌ Chekingiz rad etildi. Savol bo'lsa adminga yozing."
    try:
        await bot.send_message(r["user_id"], msg)
    except Exception:
        swallow()
    try:
        await cb.message.edit_caption(
            caption=f"{cb.message.html_text}\n\n{'✅ Tasdiqlandi' if ok else '❌ Rad etildi'}", reply_markup=None
        )
    except Exception:
        swallow()
    await cb.answer("Bajarildi")


@router.callback_query(F.data.startswith("vip:rok:"))
async def cb_rok(cb: CallbackQuery, bot: Bot):
    await _review(cb, bot, True)


@router.callback_query(F.data.startswith("vip:rno:"))
async def cb_rno(cb: CallbackQuery, bot: Bot):
    await _review(cb, bot, False)


# ============================================================
# 4: 15 SONIYALIK TAXT QUIZ (+ g'oliblarga tanga, reklama)
# ============================================================
QUIZ_SECONDS = 15
QUIZ_COOLDOWN = 120
QUIZ_REWARD = 25
QUIZ_DAILY_REWARDS = 10
QUIZ_POOL = [
    ("Starklar uyining shiori?", ["Qish yaqinlashmoqda", "Olov va qon", "Biz yolg'on gapirmaymiz"], 0),
    ("Temir Taxtga kim o'tirgan (serialning boshida)?", ["Robert Baratheon", "Tywin Lannister", "Ned Stark"], 0),
    ("Ajdarlar onasi kim?", ["Sersei", "Daenerys", "Arya"], 1),
    ("Qizil to'y qayerda bo'lgan?", ["Winterfell", "The Twins", "King's Landing"], 1),
    ("Vesterosning poytaxti?", ["Old Town", "King's Landing", "Braavos"], 1),
    ("Tyrion Lannisterning laqabi?", ["Kichik sher", "Buyuk", "Dono"], 0),
    ("Arya Starkning ro'yxati nima haqida?", ["O'lim ro'yxati", "Do'stlar", "Xazina"], 0),
    ("Jon Snow'ning qilichi nomi?", ["Muzlik", "Dumli yulduz", "Najot"], 0),
]
_quiz = {}  # chat_id -> dict
_quiz_last = {}


async def send_ad_after_game(bot: Bot, chat_id):
    """Reklamasiz (Premium) guruhlarda yuborilmaydi."""
    if is_group_premium(chat_id):
        return
    try:
        me = await bot.me()
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="➕ Botni guruhga qo'shish", url=f"https://t.me/{me.username}?startgroup=true")]
            ]
        )
        await bot.send_message(chat_id, ad_text(), reply_markup=kb)
    except Exception:
        swallow()


@router.message(Command("quiz15"), F.chat.type.in_(GROUPS))
async def cmd_quiz15(m: Message, bot: Bot):
    cid = m.chat.id
    if cid in _quiz:
        return await m.reply("⏳ Avvalgi quiz tugamagan.")
    wait = QUIZ_COOLDOWN - (now_ts() - _quiz_last.get(cid, 0))
    if wait > 0:
        return await m.reply(f"⏳ Keyingi quiz {wait} soniyadan keyin.")
    q, options, correct = random.choice(QUIZ_POOL)
    order = list(range(len(options)))
    random.shuffle(order)
    shuffled = [options[i] for i in order]
    right = order.index(correct)
    kb = InlineKeyboardBuilder()
    for i, opt in enumerate(shuffled):
        kb.button(text=f"{'ABCD'[i]}) {opt}", callback_data=f"q15:{i}")
    kb.adjust(1)
    sent = await m.answer(
        f"🏰 <b>TAXT QUIZ — {QUIZ_SECONDS} SONIYA!</b>\n\n❓ {esc(q)}\n\nTezroq javob bering!",
        reply_markup=kb.as_markup(),
    )
    _quiz_last[cid] = now_ts()
    _quiz[cid] = {"msg": sent.message_id, "opts": shuffled, "right": right, "answers": {}, "names": {}}
    spawn(_quiz_finish(bot, cid, sent.message_id))


async def _quiz_finish(bot: Bot, cid, msg_id):
    await asyncio.sleep(QUIZ_SECONDS)
    q = _quiz.pop(cid, None)
    if not q or q["msg"] != msg_id:
        return
    winners = [u for u, a in q["answers"].items() if a == q["right"]]
    lines = ["🏁 <b>TAXT QUIZ YAKUNLANDI!</b>\n", f"✅ To'g'ri javob: <b>{esc(q['opts'][q['right']])}</b>\n"]
    if winners:
        lines.append(f"🏆 <b>G'oliblar ({len(winners)}):</b>")
        for uid in winners:
            paid = use_limit(cid, uid, "v5q15", QUIZ_DAILY_REWARDS) is not None
            if paid:
                add_coins(cid, uid, QUIZ_REWARD)
            lines.append(f"🥇 {mention(uid, q['names'].get(uid, 'O‘yinchi'))}" + (f" +{QUIZ_REWARD} 🪙" if paid else ""))
    else:
        lines.append("😴 Hech kim to'g'ri javob bermadi.")
    lines.append(f"\n👥 Qatnashdi: <b>{len(q['answers'])}</b>")
    try:
        await bot.edit_message_text("\n".join(lines), chat_id=cid, message_id=msg_id, reply_markup=None)
    except Exception:
        swallow()
    await send_ad_after_game(bot, cid)


@router.callback_query(F.data.startswith("q15:"))
async def cb_quiz15(cb: CallbackQuery):
    cid = cb.message.chat.id
    q = _quiz.get(cid)
    if not q or q["msg"] != cb.message.message_id:
        return await cb.answer("Quiz tugagan.", show_alert=True)
    uid = cb.from_user.id
    if uid in q["answers"]:
        return await cb.answer("Siz allaqachon javob bergansiz.", show_alert=True)
    idx = int(cb.data.split(":")[1])
    ensure_user(cid, cb.from_user)
    q["answers"][uid] = idx
    q["names"][uid] = cb.from_user.full_name
    await cb.answer("✅ Javob qabul qilindi. Natijani kuting.")


# ============================================================
# 5: TANGA DO'KONI (faqat REAL ishlaydigan buyumlar)
# ============================================================
SHOP = {
    "mute_2m": ("🔇 2 daqiqalik Mute", "Biror kishining xabariga reply qilib /jim yozing — u 2 daqiqa jim bo'ladi (adminlarga ta'sir qilmaydi).", 300),
    "mystery_box": ("🎁 Sirli Sandiq", "Tasodifiy sovg'a: 100–1000 🪙 yoki Mute buyumi.", 300),
}
BOX_PRIZES = [("c100", 40), ("c200", 30), ("c400", 18), ("c1000", 4), ("mute", 8)]


def _inv_add(chat_id, uid, code, n=1):
    db(
        "INSERT INTO v5_inventory(chat_id,user_id,code,qty) VALUES(?,?,?,?) "
        "ON CONFLICT(chat_id,user_id,code) DO UPDATE SET qty=qty+excluded.qty",
        (chat_id, uid, code, n),
    )


def _inv_take(chat_id, uid, code):
    """Atomar: bitta buyum sarflaydi. Bo'lmasa False."""
    cur = db(
        "UPDATE v5_inventory SET qty=qty-1 WHERE chat_id=? AND user_id=? AND code=? AND qty>0",
        (chat_id, uid, code),
    )
    return cur.rowcount == 1


def _shop_kb():
    kb = InlineKeyboardBuilder()
    for code, (name, _, price) in SHOP.items():
        kb.button(text=f"{name} — {fmt(price)} 🪙", callback_data=f"v5shop:item:{code}")
    kb.button(text="🎒 Mening sumkam", callback_data="v5shop:inv")
    kb.adjust(1)
    return kb.as_markup()


@router.message(Command("tanga_shop", "tangadokon"), F.chat.type.in_(GROUPS))
async def cmd_shop(m: Message):
    ensure_user(m.chat.id, m.from_user)
    await m.answer(
        f"🛒 <b>Tanga Do'koni</b>\n\n💰 Hisobingiz: <b>{fmt(get_coins(m.chat.id, m.from_user.id))}</b> 🪙",
        reply_markup=_shop_kb(),
    )


@router.callback_query(F.data == "v5shop:main")
async def cb_shop_main(cb: CallbackQuery):
    try:
        await cb.message.edit_text(
            f"🛒 <b>Tanga Do'koni</b>\n\n💰 Hisobingiz: <b>{fmt(get_coins(cb.message.chat.id, cb.from_user.id))}</b> 🪙",
            reply_markup=_shop_kb(),
        )
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.callback_query(F.data.startswith("v5shop:item:"))
async def cb_shop_item(cb: CallbackQuery):
    code = cb.data.split(":")[2]
    it = SHOP.get(code)
    if not it:
        return await cb.answer("Topilmadi.", show_alert=True)
    kb = InlineKeyboardBuilder()
    kb.button(text=f"✅ Sotib olish — {fmt(it[2])} 🪙", callback_data=f"v5shop:buy:{code}")
    kb.button(text="⬅️ Orqaga", callback_data="v5shop:main")
    kb.adjust(1)
    try:
        await cb.message.edit_text(f"<b>{it[0]}</b>\n\n{esc(it[1])}\n\n💰 Narxi: <b>{fmt(it[2])}</b> 🪙", reply_markup=kb.as_markup())
    except TelegramBadRequest:
        pass
    await cb.answer()


def _pick_box():
    r = random.randint(1, sum(w for _, w in BOX_PRIZES))
    acc = 0
    for p, w in BOX_PRIZES:
        acc += w
        if r <= acc:
            return p
    return "c100"


@router.callback_query(F.data.startswith("v5shop:buy:"))
async def cb_shop_buy(cb: CallbackQuery):
    code = cb.data.split(":")[2]
    it = SHOP.get(code)
    if not it:
        return await cb.answer("Topilmadi.", show_alert=True)
    cid, uid = cb.message.chat.id, cb.from_user.id
    ensure_user(cid, cb.from_user)
    if not take_coins(cid, uid, it[2]):
        return await cb.answer(f"Tanga yetmaydi. Kerak: {fmt(it[2])} 🪙", show_alert=True)
    if code == "mystery_box":
        p = _pick_box()
        if p == "mute":
            _inv_add(cid, uid, "mute_2m")
            txt = "🎁 Sandiqdan: 🔇 Mute buyumi chiqdi!"
        else:
            n = int(p[1:])
            add_coins(cid, uid, n)
            txt = f"🎁 Sandiqdan: +{fmt(n)} 🪙 chiqdi!"
        return await cb.answer(txt, show_alert=True)
    _inv_add(cid, uid, code)
    await cb.answer(f"✅ {it[0]} sotib olindi! Ishlatish: /jim", show_alert=True)


def _inventory_text(cid, uid):
    rows = db("SELECT code,qty FROM v5_inventory WHERE chat_id=? AND user_id=? AND qty>0", (cid, uid)).fetchall()
    lines = ["🎒 <b>Sumkangiz</b>\n"]
    for r in rows:
        if r["code"] in SHOP:
            lines.append(f"• {SHOP[r['code']][0]} ×{r['qty']}")
        elif r["code"].startswith("market_"):
            lot = int(r["code"].split("_")[1])
            nm = next((x[1] for x in MARKET_ITEMS if x[0] == lot), r["code"])
            lines.append(f"• {nm} ×{r['qty']} (kolleksiya)")
    return "\n".join(lines) if len(lines) > 1 else "🎒 Sumkangiz bo'sh."


@router.callback_query(F.data == "v5shop:inv")
async def cb_shop_inv(cb: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Do'kon", callback_data="v5shop:main")]])
    try:
        await cb.message.edit_text(_inventory_text(cb.message.chat.id, cb.from_user.id), reply_markup=kb)
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.message(Command("sumka"), F.chat.type.in_(GROUPS))
async def cmd_inv(m: Message):
    await m.reply(_inventory_text(m.chat.id, m.from_user.id))


@router.message(Command("jim"), F.chat.type.in_(GROUPS))
async def cmd_mute(m: Message, bot: Bot):
    cid, uid = m.chat.id, m.from_user.id
    tgt = m.reply_to_message.from_user if m.reply_to_message else None
    if not tgt:
        return await m.reply("Kimnidir xabariga reply qilib /jim yozing.")
    if tgt.is_bot or tgt.id == uid:
        return await m.reply("Bu odamga ishlatib bo'lmaydi.")
    if await is_admin(bot, cid, tgt.id):
        return await m.reply("Adminlarga ishlatib bo'lmaydi.")
    if not _inv_take(cid, uid, "mute_2m"):
        return await m.reply("Sizda 🔇 Mute buyumi yo'q. /tanga_shop")
    try:
        await bot.restrict_chat_member(
            cid, tgt.id, ChatPermissions(can_send_messages=False), until_date=timedelta(minutes=2)
        )
    except Exception:
        _inv_add(cid, uid, "mute_2m")  # qaytaramiz
        return await m.reply("Bajarilmadi (botda 'a'zolarni cheklash' huquqi yo'q). Buyum qaytarildi.")
    await m.reply(f"🔇 {mention(tgt.id, tgt.full_name)} 2 daqiqaga jim qilindi!")


# ============================================================
# 6: KLANLAR
# ============================================================
CLAN_PRICE = 500
CLAN_MAX = 30


def _clan_key(name):
    return re.sub(r"\s+", " ", (name or "").strip().lower())[:40]


def _my_clan(cid, uid):
    return db(
        "SELECT c.* FROM v5_clans c JOIN v5_clan_members m "
        "ON m.chat_id=c.chat_id AND m.clan_key=c.name_key WHERE c.chat_id=? AND m.user_id=?",
        (cid, uid),
    ).fetchone()


@router.message(Command("klan_och", "klan"), F.chat.type.in_(GROUPS))
async def cmd_clan_open(m: Message, command: CommandObject):
    cid, uid = m.chat.id, m.from_user.id
    name = " ".join((command.args or "").split())
    if not 3 <= len(name) <= 30:
        return await m.reply("Klan nomi 3–30 belgi bo'lsin.\nMisol: /klan_och Starklar")
    ensure_user(cid, m.from_user)
    if _my_clan(cid, uid):
        return await m.reply("Siz allaqachon klandasiz. Avval /klan_chiq.")
    key = _clan_key(name)
    if db("SELECT 1 FROM v5_clans WHERE chat_id=? AND name_key=?", (cid, key)).fetchone():
        return await m.reply("Bu nom band.")
    if not take_coins(cid, uid, CLAN_PRICE):
        return await m.reply(f"Klan ochish {CLAN_PRICE} 🪙 turadi.")
    icon = random.choice(["🐺", "🦁", "🐉", "🦌", "🌹", "☀️", "🦑", "🦅", "🐟", "🐻"])
    try:
        db(
            "INSERT INTO v5_clans(chat_id,name_key,name,owner_id,icon,created) VALUES(?,?,?,?,?,?)",
            (cid, key, name, uid, icon, now_ts()),
        )
        db(
            "INSERT INTO v5_clan_members(chat_id,clan_key,user_id,name,joined) VALUES(?,?,?,?,?)",
            (cid, key, uid, m.from_user.full_name, now_ts()),
        )
    except Exception:
        add_coins(cid, uid, CLAN_PRICE)  # tanga qaytariladi
        return await m.reply("Klan ochilmadi, tanga qaytarildi. Qayta urinib ko'ring.")
    await m.reply(f"{icon} <b>{esc(name)}</b> klani ochildi!\nAsoschi: {mention(uid, m.from_user.full_name)}")


@router.message(Command("klan_qosh"), F.chat.type.in_(GROUPS))
async def cmd_clan_join(m: Message, command: CommandObject):
    cid, uid = m.chat.id, m.from_user.id
    name = " ".join((command.args or "").split())
    if not name:
        return await m.reply("Qaysi klanga? /klan_qosh KlanNomi")
    if _my_clan(cid, uid):
        return await m.reply("Siz allaqachon klandasiz.")
    key = _clan_key(name)
    c = db("SELECT * FROM v5_clans WHERE chat_id=? AND name_key=?", (cid, key)).fetchone()
    if not c:
        return await m.reply("Bunday klan yo'q. /klanlar")
    n = db("SELECT COUNT(*) c FROM v5_clan_members WHERE chat_id=? AND clan_key=?", (cid, key)).fetchone()["c"]
    if n >= CLAN_MAX:
        return await m.reply(f"Klan to'lgan ({CLAN_MAX} a'zo).")
    ensure_user(cid, m.from_user)
    db(
        "INSERT OR IGNORE INTO v5_clan_members(chat_id,clan_key,user_id,name,joined) VALUES(?,?,?,?,?)",
        (cid, key, uid, m.from_user.full_name, now_ts()),
    )
    await m.reply(f"{c['icon']} Siz <b>{esc(c['name'])}</b> klaniga qo'shildingiz!")


@router.message(Command("klan_chiq"), F.chat.type.in_(GROUPS))
async def cmd_clan_leave(m: Message):
    cid, uid = m.chat.id, m.from_user.id
    c = _my_clan(cid, uid)
    if not c:
        return await m.reply("Siz klanda emassiz.")
    if c["owner_id"] == uid:
        db("DELETE FROM v5_clan_members WHERE chat_id=? AND clan_key=?", (cid, c["name_key"]))
        db("DELETE FROM v5_clans WHERE chat_id=? AND name_key=?", (cid, c["name_key"]))
        return await m.reply(f"{c['icon']} <b>{esc(c['name'])}</b> tarqatildi (asoschi chiqdi).")
    db("DELETE FROM v5_clan_members WHERE chat_id=? AND clan_key=? AND user_id=?", (cid, c["name_key"], uid))
    await m.reply(f"{c['icon']} Siz <b>{esc(c['name'])}</b> klanidan chiqdingiz.")


def _clan_rank(cid):
    return db(
        "SELECT c.name, c.icon, COUNT(m.user_id) cnt FROM v5_clans c "
        "LEFT JOIN v5_clan_members m ON m.chat_id=c.chat_id AND m.clan_key=c.name_key "
        "WHERE c.chat_id=? GROUP BY c.name_key ORDER BY cnt DESC, c.created LIMIT 10",
        (cid,),
    ).fetchall()


@router.message(Command("klanlar"), F.chat.type.in_(GROUPS))
async def cmd_clan_list(m: Message):
    rows = _clan_rank(m.chat.id)
    if not rows:
        return await m.reply("Hali klan yo'q. Birinchi bo'ling: /klan_och KlanNomi")
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>Klanlar reytingi</b>\n"]
    for i, r in enumerate(rows, 1):
        lines.append(f"{medals[i - 1] if i <= 3 else f'{i}.'} {r['icon']} <b>{esc(r['name'])}</b> — {r['cnt']} a'zo")
    lines.append("\nQo'shilish: /klan_qosh KlanNomi")
    await m.reply("\n".join(lines))


@router.message(Command("klanim"), F.chat.type.in_(GROUPS))
async def cmd_my_clan(m: Message):
    c = _my_clan(m.chat.id, m.from_user.id)
    if not c:
        return await m.reply("Siz klanda emassiz. /klanlar")
    mem = db(
        "SELECT user_id,name FROM v5_clan_members WHERE chat_id=? AND clan_key=? ORDER BY joined",
        (m.chat.id, c["name_key"]),
    ).fetchall()
    owner = next((x["name"] for x in mem if x["user_id"] == c["owner_id"]), "—")
    lines = [f"{c['icon']} <b>{esc(c['name'])}</b>\nAsoschi: {mention(c['owner_id'], owner)}\n\nA'zolar ({len(mem)}):"]
    lines += [f"• {mention(x['user_id'], x['name'])}" for x in mem]
    await m.reply("\n".join(lines))


# ============================================================
# 7: OMAD G'ILDIRAGI (qoidalar `economy` da — Mini App ham shuni chaqiradi)
# ============================================================
WHEEL_SPINS_PER_DAY = economy.WHEEL_SPINS_PER_DAY
WHEEL_PRIZES = economy.WHEEL_PRIZES


def _wheel_left(uid):
    return economy.wheel_state(uid)["left"]


@router.message(Command("spin", "gildirak"), F.chat.type.in_(GROUPS))
async def cmd_spin(m: Message):
    st = economy.wheel_state(m.from_user.id)
    rem = st["left"]
    if rem <= 0:
        return await m.reply("🎡 Bugun g'ildirak limitingiz tugadi. Ertaga qaytib keling!")
    kb = InlineKeyboardBuilder()
    kb.button(text=f"🎡 Aylantirish ({rem} ta qoldi)", callback_data="wheel:go")
    await m.reply(
        f"🎡 <b>Omad G'ildiragi</b>\n\nBugun qolgan: <b>{rem}</b>\nYutuq: 20–500 🪙\n\nTugmani bosing 👇",
        reply_markup=kb.as_markup(),
    )


@router.callback_query(F.data == "wheel:go")
async def cb_wheel(cb: CallbackQuery):
    cid, uid = cb.message.chat.id, cb.from_user.id
    res = economy.spin_wheel(cid, cb.from_user)
    if not res["ok"]:
        return await cb.answer("Bugun limit tugagan.", show_alert=True)
    await cb.answer(f"🎡 {res['label']}")
    try:
        await cb.message.edit_text(
            f"🎡 {mention(uid, cb.from_user.full_name)} g'ildirak aylantirdi!\n\n"
            f"🎉 Yutuq: <b>{res['label']}</b>\nQolgan urinish: {res['left']}"
        )
    except TelegramBadRequest:
        pass


# ============================================================
# 8: QORA BOZOR (haftalik zaxira) + REFERAL + YAGONA MENYU
# ============================================================
MARKET_ITEMS = [  # (lot, nom, bazaviy narx, zaxira)
    (1, "🐉 Ajdarho Tuxumi", 1500, 3),
    (2, "⚔️ Valiriya Qilichi", 1200, 5),
    (3, "🧥 Tungi Qorovul Plashi", 900, 10),
    (4, "👑 Qirollik Toji", 2500, 2),
    (5, "🔮 Sehrli Kristal", 1800, 4),
]


def _week():
    y, w, _ = now_tz().date().isocalendar()
    return f"{y}-W{w:02d}"


def _market(cid):
    rnd = random.Random(f"{cid}:{_week()}")  # global random'ga tegmaydi
    out = []
    for lot, name, base, stock in MARKET_ITEMS:
        out.append((lot, name, int(base * rnd.uniform(0.9, 1.1)), stock))
    return out


def _sold(cid, lot):
    r = db("SELECT sold FROM v5_market WHERE chat_id=? AND week=? AND lot=?", (cid, _week(), lot)).fetchone()
    return r["sold"] if r else 0


def _market_text(cid):
    lines = [f"🕶 <b>Qora Bozor</b> (hafta {_week()})\n<i>Kolleksiya buyumlari</i>\n"]
    for lot, name, price, stock in _market(cid):
        lines.append(f"<b>[{lot}]</b> {name} — {fmt(price)} 🪙 (qoldi: {max(0, stock - _sold(cid, lot))}/{stock})")
    lines.append("\nXarid: /bozor_ol 1  • Har dushanba yangilanadi")
    return "\n".join(lines)


def _market_buy(cid, user, lot):
    found = next((p for p in _market(cid) if p[0] == lot), None)
    if not found:
        return "Bunday lot yo'q."
    _, name, price, stock = found
    ensure_user(cid, user)
    wk = _week()
    db("INSERT OR IGNORE INTO v5_market(chat_id,week,lot,sold) VALUES(?,?,?,0)", (cid, wk, lot))
    # 1) zaxirani atomar band qilamiz
    cur = db(
        "UPDATE v5_market SET sold=sold+1 WHERE chat_id=? AND week=? AND lot=? AND sold<?",
        (cid, wk, lot, stock),
    )
    if cur.rowcount != 1:
        return "Bu buyum tugagan."
    # 2) tanga yechamiz, bo'lmasa zaxirani qaytaramiz
    if not take_coins(cid, user.id, price):
        db("UPDATE v5_market SET sold=sold-1 WHERE chat_id=? AND week=? AND lot=?", (cid, wk, lot))
        return f"Tanga yetmaydi. Narxi: {fmt(price)} 🪙"
    _inv_add(cid, user.id, f"market_{lot}")
    return f"✅ <b>{name}</b> sotib olindi ({fmt(price)} 🪙)! /sumka"


@router.message(Command("qora_bozor", "qorabozor"), F.chat.type.in_(GROUPS))
async def cmd_market(m: Message):
    await m.reply(_market_text(m.chat.id))


@router.message(Command("bozor_ol"), F.chat.type.in_(GROUPS))
async def cmd_market_buy(m: Message, command: CommandObject):
    arg = (command.args or "").strip()
    if not arg.isdigit():
        return await m.reply("Format: /bozor_ol 1 (lot raqami)")
    await m.reply(_market_buy(m.chat.id, m.from_user, int(arg)))


@router.callback_query(F.data.startswith("v5mk:buy:"))
async def cb_market_buy(cb: CallbackQuery):
    txt = _market_buy(cb.message.chat.id, cb.from_user, int(cb.data.split(":")[2]))
    await cb.answer(re.sub(r"<[^>]+>", "", txt), show_alert=True)


# --- Referal
async def ref_card(bot: Bot, uid: int):
    """Referal kartasi: havola, tasdiqlangan/kutilayotgan, daraja va progress."""
    me = await bot.me()
    link = f"https://t.me/{me.username}?start=ref_{uid}"
    paid, pending = _ref_paid(uid), _ref_pending(uid)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📤 Do'stlarga ulashish", url=f"https://t.me/share/url?url={link}")],
        ]
    )
    text = (
        "👥 <b>Referal tizimi</b>\n\n"
        f"Havolangiz:\n<code>{link}</code>\n\n"
        f"✅ Tasdiqlangan: <b>{paid}</b>\n"
        f"⏳ Kutilmoqda: <b>{pending}</b>\n\n"
        "Har bir tasdiqlangan taklif uchun:\n"
        f"• Sizga <b>+{fmt(REF_COINS)} 🪙</b>\n"
        f"• Do'stingizga <b>+{fmt(REF_INVITEE_GIFT)} 🪙</b>\n\n"
        f"Do'stingiz guruhda <b>{REF_POINTS} faollik ball</b> to'plagach mukofot beriladi.\n\n"
        f"{_ref_progress_block(paid)}\n\n"
        f"{_ref_tier_line(paid)}"
    )
    return text, kb


@router.message(Command("referal", "ref", "taklif"), F.chat.type.in_(GROUPS | {"private"}))
async def cmd_ref(m: Message, bot: Bot):
    text, kb = await ref_card(bot, m.from_user.id)
    await m.answer(text, reply_markup=kb)


@router.message(Command("taklifreyting", "referalreyting"), F.chat.type.in_(GROUPS | {"private"}))
async def cmd_ref_top(m: Message):
    rows = db(
        "SELECT inviter, COUNT(*) c FROM v5_ref WHERE rewarded=1 GROUP BY inviter ORDER BY c DESC LIMIT 10"
    ).fetchall()
    if not rows:
        return await m.answer("🏆 Hali tasdiqlangan taklif yo'q.\nHavolangizni olish: /referal")
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = ["🏆 <b>Eng ko'p taklif qilganlar</b>\n"]
    for i, r in enumerate(rows, 1):
        nm = db("SELECT name FROM users WHERE user_id=? LIMIT 1", (r["inviter"],)).fetchone()
        name = nm["name"] if nm and nm["name"] else f"ID {r['inviter']}"
        lines.append(f"{medals.get(i, f'{i}.')} {esc(name)} — <b>{r['c']}</b>")
    await m.answer("\n".join(lines))


# --- Yagona menyu
def _menu_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="🎮 O'yinlar", callback_data="menu:games")
    kb.button(text="💎 Premium / Pro", callback_data="vip:main")
    kb.button(text="🛒 Tanga Do'koni", callback_data="v5shop:main")
    kb.button(text="🏰 Klanlar", callback_data="v5menu:clans")
    kb.button(text="🎡 Omad G'ildiragi", callback_data="v5menu:wheel")
    kb.button(text="🕶 Qora Bozor", callback_data="v5menu:market")
    kb.button(text="👥 Referal", callback_data="v5menu:ref")
    kb.adjust(2)
    return kb.as_markup()


MENU_TEXT = "🎮 <b>Kengaytirilgan menyu</b>\n\nBo'limni tanlang 👇"
_BACK = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Menyu", callback_data="v5menu:main")]])


@router.message(Command("menyu", "v5menu"), F.chat.type.in_(GROUPS))
async def cmd_menu(m: Message):
    await m.answer(MENU_TEXT, reply_markup=_menu_kb())


@router.callback_query(F.data.startswith("v5menu:"))
async def cb_menu(cb: CallbackQuery, bot: Bot):
    sec = cb.data.split(":")[1]
    cid = cb.message.chat.id
    kb = _BACK
    if sec == "main":
        text, kb = MENU_TEXT, _menu_kb()
    elif sec == "clans":
        rows = _clan_rank(cid)
        lines = ["🏰 <b>Klanlar</b>\n"] + (
            [f"{i}. {r['icon']} <b>{esc(r['name'])}</b> — {r['cnt']} a'zo" for i, r in enumerate(rows, 1)]
            or ["Hali klan yo'q."]
        )
        lines.append("\n/klan_och Nom • /klan_qosh Nom • /klanim")
        text = "\n".join(lines)
    elif sec == "wheel":
        text = (
            f"🎡 <b>Omad G'ildiragi</b>\n\nBugun qolgan: <b>{_wheel_left(cb.from_user.id)}</b> / {WHEEL_SPINS_PER_DAY}\n\n/spin"
        )
    elif sec == "market":
        text = _market_text(cid)
        b = InlineKeyboardBuilder()
        for lot, name, price, _ in _market(cid):
            b.button(text=f"[{lot}] {name} — {fmt(price)}🪙", callback_data=f"v5mk:buy:{lot}")
        b.button(text="⬅️ Menyu", callback_data="v5menu:main")
        b.adjust(1)
        kb = b.as_markup()
    elif sec == "ref":
        text, kb = await ref_card(bot, cb.from_user.id)
    else:
        return await cb.answer()
    try:
        await cb.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest:
        pass
    await cb.answer()