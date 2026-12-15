"""🗓 Haftalik avtomatik tadbirlar (guruh ixtiyoriga ko'ra).

Kalendar (Toshkent):
  Dushanba  — haftalik reyting (o'tgan hafta TOP-10, g'olibga coin)
  Chorshanba— 24 soatlik lotereya (Pro guruh o'z narxini tanlashi mumkin)
  Juma      — mafia kechasi (bir tugma bilan lobbi ochiladi)
  Yakshanba — konkurs (💎 Premium yoki coin) + e'lon

Qoidalar:
* standart holatda O'CHIRILGAN (`groups.weekly_on=0`), admin `/hafta on` bilan yoqadi;
* kuniga ko'pi bilan 1 ta avto-e'lon (`weekly_events` PK) va shu kuni 20:00 kunlik e'lon tashlanadi;
* eng yangi e'lon pin qilinadi, eski avto-e'lon o'chiriladi;
* qayta ishga tushishga chidamli: yozuv faqat xabar yuborilgach qo'yiladi,
  yarim qolgan lotereya/konkurs keyingi daqiqada qayta e'lon qilinadi.
"""
import asyncio
import html
import logging
import time
from datetime import timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

import config
import eventlog
import v3
import v3ui
from database import DB, db
from errlog import swallow
from extras import fmt
from timeutils import now_tz, today_str
from utils import mention, vip

DB.executescript(
    """
CREATE TABLE IF NOT EXISTS weekly_events(
    chat_id INTEGER, day TEXT, kind TEXT, event_id INTEGER DEFAULT 0,
    msg_id INTEGER DEFAULT 0, ts INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, day)
);
CREATE TABLE IF NOT EXISTS weekly_cfg(
    chat_id INTEGER PRIMARY KEY, lottery_price INTEGER DEFAULT 0,
    last_msg_id INTEGER DEFAULT 0, last_kind TEXT DEFAULT '',
    updated_ts INTEGER DEFAULT 0
);
"""
)
DB.commit()

for _sql in (  # eski bazani yangilash: avto-tadbir belgilari
    "ALTER TABLE lotteries ADD COLUMN auto INTEGER DEFAULT 0",
    "ALTER TABLE contests ADD COLUMN auto INTEGER DEFAULT 0",
    "ALTER TABLE contests ADD COLUMN premium_days INTEGER DEFAULT 0",
):
    try:
        DB.execute(_sql)
        DB.commit()
    except Exception:
        pass

EVENTS = {0: "rank", 2: "lottery", 4: "mafia", 6: "contest"}
KIND_LABEL = {
    "rank": "🏆 Haftalik reyting",
    "lottery": "🎟 Lotereya",
    "mafia": "🎭 Mafia kechasi",
    "contest": "🎁 Konkurs",
}


def cfg(chat_id):
    row = db("SELECT * FROM weekly_cfg WHERE chat_id=?", (chat_id,)).fetchone()
    if row:
        return row
    db("INSERT OR IGNORE INTO weekly_cfg(chat_id) VALUES(?)", (chat_id,))
    return db("SELECT * FROM weekly_cfg WHERE chat_id=?", (chat_id,)).fetchone()


def lottery_price(chat_id):
    """Pro guruh o'z narxini tanlagan bo'lsa — o'sha; aks holda qat'iy standart."""
    if not v3.is_group_pro(chat_id):
        return config.WEEKLY_LOTTERY_PRICE
    p = cfg(chat_id)["lottery_price"]
    if config.LOTTERY_MIN_PRICE <= p <= config.LOTTERY_MAX_PRICE:
        return p
    return config.WEEKLY_LOTTERY_PRICE


def today_event(now=None):
    now = now or now_tz()
    return EVENTS.get(now.weekday())


def _range_top(chat_id, since, until, limit=10):
    return db(
        "SELECT a.user_id, u.name, SUM(a.points) p FROM activity a "
        "JOIN users u ON u.chat_id=a.chat_id AND u.user_id=a.user_id "
        "WHERE a.chat_id=? AND a.day BETWEEN ? AND ? "
        "GROUP BY a.user_id HAVING p>0 ORDER BY p DESC LIMIT ?",
        (chat_id, since, until, limit),
    ).fetchall()


def _top_lines(chat_id, rows):
    medals = ["🥇", "🥈", "🥉"]
    out = []
    for i, r in enumerate(rows):
        mark = medals[i] if i < 3 else f"{i + 1}."
        out.append(f"{mark} {vip(chat_id, r['user_id'])}{html.escape(r['name'] or '—')} • {r['p']}")
    return out


def _mint_left(chat_id, kind, amount):
    """Coin yaratish limiti yetadimi (yozmasdan tekshiradi)."""
    cap = config.MINT_DAILY_CAP.get(kind)
    if cap is None:
        return True
    r = db(
        "SELECT amount FROM mint_log WHERE chat_id=? AND day=? AND kind=?",
        (chat_id, now_tz().date().isoformat(), kind),
    ).fetchone()
    return (r["amount"] if r else 0) + amount <= cap


async def _send(bot: Bot, chat_id, text, kb=None):
    """Xavfsiz yuborish: limitda kutadi, bot chiqarilgan bo'lsa jimgina to'xtaydi."""
    for attempt in (1, 2):
        try:
            return await bot.send_message(chat_id, text, reply_markup=kb)
        except TelegramRetryAfter as e:
            if attempt == 2:
                return None
            await asyncio.sleep(min(e.retry_after, 20))
        except TelegramForbiddenError:
            db("DELETE FROM groups WHERE chat_id=?", (chat_id,))
            try:
                from state import known_groups

                known_groups.discard(chat_id)
            except Exception:
                swallow()
            return None
        except Exception:
            logging.exception("Haftalik e'lon yuborilmadi (%s)", chat_id)
            return None
    return None


# ------------------------------------------------------------------ tadbirlar
async def _post_rank(bot: Bot, chat_id):
    today = now_tz().date()
    since = (today - timedelta(days=7)).isoformat()
    until = (today - timedelta(days=1)).isoformat()
    rows = _range_top(chat_id, since, until)
    total = db(
        "SELECT COUNT(DISTINCT user_id) c FROM activity "
        "WHERE chat_id=? AND day BETWEEN ? AND ? AND points>0",
        (chat_id, since, until),
    ).fetchone()["c"]
    if not rows:
        sent = await _send(
            bot,
            chat_id,
            "🏆 <b>Haftalik reyting</b>\n\nO'tgan hafta faollik bo'lmadi.\n"
            "O'yinlarni boshlang: /oyinlar — va keyingi hafta reytingda birinchi bo'ling!",
        )
        if sent:
            eventlog.log("rank", chat_id, 0, ref=f"rank:{chat_id}:{until}")
        return (sent, None) if sent else None
    lines = [
        "🏆 <b>HAFTALIK REYTING</b> 🏆",
        "",
        "📊 <b>O'tgan hafta TOP-10</b>",
        *_top_lines(chat_id, rows),
    ]
    w = rows[0]
    sunday = (today - timedelta(days=1)).isoformat()
    daily_ran = db(
        "SELECT 1 FROM daily_posts WHERE chat_id=? AND day=?", (chat_id, sunday)
    ).fetchone()
    pay = not daily_ran and _mint_left(chat_id, "weekly", config.WEEKLY_PRIZE)
    if pay:
        lines += [
            "",
            f"🎁 Hafta g'olibi: {mention(w['user_id'], w['name'] or '—')} — "
            f"<b>+{fmt(config.WEEKLY_PRIZE)} 🪙</b>",
        ]
    else:
        lines += ["", f"👑 Hafta g'olibi: {mention(w['user_id'], w['name'] or '—')}"]
    lines += ["", "🗓 Chorshanba: lotereya • Juma: mafia • Yakshanba: konkurs"]
    sent = await _send(bot, chat_id, "\n".join(lines))
    if not sent:
        return None
    eventlog.log("rank", chat_id, total, ref=f"rank:{chat_id}:{until}")
    payout = (w["user_id"], config.WEEKLY_PRIZE) if pay else None
    return sent, payout


async def _post_lottery(bot: Bot, chat_id):
    lot = db(
        "SELECT * FROM lotteries WHERE chat_id=? AND status='open' AND auto=1 "
        "ORDER BY id DESC LIMIT 1",
        (chat_id,),
    ).fetchone()
    if lot and lot["ends"] <= int(time.time()):
        return None  # tugagan avto-lotereyani job_lotteries yakunlaydi
    if not lot:
        price = lottery_price(chat_id)
        ends = int(time.time()) + config.WEEKLY_LOTTERY_HOURS * 3600
        lid = db(
            "INSERT INTO lotteries(chat_id,host,price,ends,auto) VALUES(?,0,?,?,1)",
            (chat_id, price, ends),
        ).lastrowid
        lot = v3.lottery_get(lid)
        eventlog.log("lottery", chat_id, 0, ref=f"lottery:{lid}")  # 📊 tadbirlar jurnali
    text = (
        "🗓 <b>Haftalik tadbir — lotereya!</b>\n\n"
        + v3ui.lottery_text(lot)
        + "\n\n⏰ <b>24 soat</b> ichida chipta oling."
    )
    sent = await _send(bot, chat_id, text, v3ui.lottery_kb(lot))
    if not sent:
        return None
    if not lot["msg_id"]:
        db("UPDATE lotteries SET msg_id=? WHERE id=?", (sent.message_id, lot["id"]))
    return lot["id"], sent


async def _post_mafia(bot: Bot, chat_id):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎭 Mafia boshlash", callback_data=f"wk:mafia:{chat_id}")]
        ]
    )
    text = (
        "🎭 <b>MAFIA KECHASI!</b>\n\n"
        "Bugun juma — do'stlaringizni yig'ing va mafia o'ynang.\n"
        f"Kamida <b>{config.MAFIA_MIN}</b> kishi kerak, rollar lichkada beriladi.\n\n"
        "Boshlash uchun tugmani bosing yoki <code>/mafia</code> yozing.\n"
        "Qoidalar: /mafiaqoida"
    )
    return await _send(bot, chat_id, text, kb)


async def _post_contest(bot: Bot, chat_id):
    c = db(
        "SELECT * FROM contests WHERE chat_id=? AND status='open' AND auto=1 "
        "ORDER BY id DESC LIMIT 1",
        (chat_id,),
    ).fetchone()
    if c and c["ends"] <= int(time.time()):
        return None
    if not c:
        days = getattr(config, "WEEKLY_CONTEST_PREMIUM_DAYS", 0)
        premium, coins = 0, 0
        if days > 0:
            prize, premium = f"💎 {days} kun Premium", days
        else:
            coins = config.WEEKLY_CONTEST_COINS
            prize = f"{coins} 🪙"
            if not v3.mint(chat_id, "weekly", coins):
                return None
        ends = int(time.time()) + config.WEEKLY_CONTEST_HOURS * 3600
        cid = db(
            "INSERT INTO contests(chat_id,host,host_name,prize,coins,winners,ends,auto,premium_days) "
            "VALUES(?,0,'Bot 🎁',?,?,1,?,1,?)",
            (chat_id, prize, coins, ends, premium),
        ).lastrowid
        c = v3.contest_get(cid)
        eventlog.log("contest", chat_id, 0, ref=f"contest:{cid}")  # 📊 tadbirlar jurnali
    text = (
        "🗓 <b>Yakshanba konkursi!</b>\n\n"
        + v3ui.contest_text(c, v3.contest_count(c["id"]))
        + "\n\n🍀 Omad!"
    )
    sent = await _send(
        bot, chat_id, text, v3ui.contest_kb(c["id"], v3.contest_count(c["id"]))
    )
    if not sent:
        return None
    if not c["msg_id"]:
        db("UPDATE contests SET msg_id=? WHERE id=?", (sent.message_id, c["id"]))
    return c["id"], sent


async def _dispatch(bot: Bot, chat_id, kind):
    if kind == "rank":
        res = await _post_rank(bot, chat_id)
        return (0, res[0], res[1]) if res else None
    if kind == "lottery":
        res = await _post_lottery(bot, chat_id)
        return (res[0], res[1], None) if res else None
    if kind == "mafia":
        sent = await _post_mafia(bot, chat_id)
        return (0, sent, None) if sent else None
    if kind == "contest":
        res = await _post_contest(bot, chat_id)
        return (res[0], res[1], None) if res else None
    return None


def _remember_sync(chat_id, day, kind, event_id, sent, payout):
    """Belgi + mukofot BITTA tranzaksiyada: restart/uzilishda na dublikat, na yo'qolgan coin.

    Tartib muhim: xabar avval yuboriladi, keyin shu tranzaksiya. Uzilish bo'lsa qayta urinish
    xabarni takrorlashi mumkin, lekin pul faqat bir marta beriladi.
    """
    ts = int(time.time())
    first = not DB.execute(
        "SELECT 1 FROM weekly_events WHERE chat_id=? AND day=?", (chat_id, day)
    ).fetchone()
    DB.execute(
        "INSERT INTO weekly_events(chat_id,day,kind,event_id,msg_id,ts) VALUES(?,?,?,?,?,?) "
        "ON CONFLICT(chat_id,day) DO UPDATE SET kind=excluded.kind, event_id=excluded.event_id, "
        "msg_id=excluded.msg_id, ts=excluded.ts",
        (chat_id, day, kind, event_id, sent.message_id, ts),
    )
    DB.execute(
        "INSERT INTO weekly_cfg(chat_id,last_msg_id,last_kind,updated_ts) VALUES(?,?,?,?) "
        "ON CONFLICT(chat_id) DO UPDATE SET last_msg_id=excluded.last_msg_id, "
        "last_kind=excluded.last_kind, updated_ts=excluded.updated_ts",
        (chat_id, sent.message_id, kind, ts),
    )
    if payout and first:
        uid, amount = payout
        day_s = today_str()
        r = DB.execute(
            "SELECT amount FROM mint_log WHERE chat_id=? AND day=? AND kind='weekly'",
            (chat_id, day_s),
        ).fetchone()
        used = r["amount"] if r else 0
        cap = config.MINT_DAILY_CAP.get("weekly")
        if cap is None or used + amount <= cap:
            DB.execute(
                "INSERT INTO mint_log(chat_id,day,kind,amount) VALUES(?,?,'weekly',?) "
                "ON CONFLICT(chat_id,day,kind) DO UPDATE SET amount=amount+excluded.amount",
                (chat_id, day_s, amount),
            )
            DB.execute(
                "UPDATE users SET coins=MAX(coins+?,0) WHERE chat_id=? AND user_id=?",
                (amount, chat_id, uid),
            )
    DB.commit()


async def _remember(bot: Bot, chat_id, day, kind, event_id, sent, payout=None):
    """Yozuv faqat muvaffaqiyatli yuborilgandan keyin: qayta urinishlarda dublikat bo'lmaydi."""
    old = cfg(chat_id)["last_msg_id"]
    _remember_sync(chat_id, day, kind, event_id, sent, payout)
    if old and old != sent.message_id:  # eski avto-e'lonni o'chiramiz
        try:
            await bot.unpin_chat_message(chat_id, old)
        except Exception:
            swallow()
        try:
            await bot.delete_message(chat_id, old)
        except Exception:
            swallow()
    try:  # eng yangi avto-e'lon pin qilinadi (huquq bo'lmasa jimgina o'tkazamiz)
        await bot.pin_chat_message(chat_id, sent.message_id, disable_notification=True)
    except Exception:
        swallow()


_clean_day = [""]


def _cleanup():
    """Eski (90 kundan oshgan) tadbir belgilarini tozalaymiz: kuniga bir marta."""
    day = today_str()
    if _clean_day[0] == day:
        return
    _clean_day[0] = day
    cutoff = (now_tz().date() - timedelta(days=90)).isoformat()
    db("DELETE FROM weekly_events WHERE day < ?", (cutoff,))
    eventlog.prune(180)  # 📊 tadbirlar jurnali: eski yozuvlarni tozalaymiz


async def run(bot: Bot):
    """Scheduler har daqiqada chaqiradi. Faqat bugungi tadbirni, kuniga bir marta yuboradi."""
    _cleanup()
    now = now_tz()
    kind = today_event(now)
    if not kind:
        return
    if not (config.WEEKLY_HOUR <= now.hour < config.WEEKLY_HOUR + config.WEEKLY_RETRY_HOURS):
        return
    day = now.date().isoformat()
    rows = db("SELECT chat_id FROM groups WHERE weekly_on=1").fetchall()
    for r in rows:
        chat_id = r["chat_id"]
        if db("SELECT 1 FROM weekly_events WHERE chat_id=? AND day=?", (chat_id, day)).fetchone():
            continue  # bugun allaqachon e'lon qilindi (restartga chidamli)
        if db("SELECT 1 FROM daily_posts WHERE chat_id=? AND day=?", (chat_id, day)).fetchone():
            continue  # bugungi kunlik e'lon ketgan: kuniga 1 ta avto-e'londan oshirmaymiz
        try:
            res = await _dispatch(bot, chat_id, kind)
        except Exception:
            logging.exception("Haftalik tadbir xatosi (%s, %s)", chat_id, kind)
            res = None
        if res:
            event_id, sent, payout = res
            try:
                await _remember(bot, chat_id, day, kind, event_id, sent, payout)
            except Exception:
                logging.exception("Haftalik yozuv xatosi (%s)", chat_id)
        await asyncio.sleep(0.5)
