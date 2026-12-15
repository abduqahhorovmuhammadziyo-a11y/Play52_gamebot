"""Fon vazifalari: kunlik/haftalik eng faolni e'lon qilish va bazaning zaxira nusxasi."""
from errlog import swallow
import asyncio
import html
import logging
import os
import sqlite3
import tempfile
import time
from datetime import timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup

import config
import timeutils
from database import DB, add_coins, db, get_setting
from extras import cleanup_old, group_cfg, is_group_premium, refresh_hours, render_daily_text
from state import games, known_groups, last_msg, last_text, polls, quiz_last
from timeutils import daily_hour, now_tz, today_str
from utils import fmt, mention, refund_game, vip

import weekly  # 🗓 haftalik avto-tadbirlar
import owner_report  # 📊 bot egasiga haftalik DM hisobot


def range_top(chat_id, since, until, limit=10):
    return db(
        "SELECT a.user_id, u.name, SUM(a.points) p FROM activity a "
        "JOIN users u ON u.chat_id=a.chat_id AND u.user_id=a.user_id "
        "WHERE a.chat_id=? AND a.day BETWEEN ? AND ? "
        "GROUP BY a.user_id HAVING p>0 ORDER BY p DESC LIMIT ?",
        (chat_id, since, until, limit),
    ).fetchall()


def msgs_in(chat_id, since, until):
    return db(
        "SELECT COALESCE(SUM(msgs),0) s FROM activity WHERE chat_id=? AND day BETWEEN ? AND ?",
        (chat_id, since, until),
    ).fetchone()["s"]


def top_lines(chat_id, rows):
    medals = ["🥇", "🥈", "🥉"]
    out = []
    for i, r in enumerate(rows):
        mark = medals[i] if i < 3 else f"{i + 1}."
        out.append(f"{mark} {vip(chat_id, r['user_id'])}{html.escape(r['name'])} • {r['p']}")
    return out


async def post_daily(bot: Bot, chat_id, test=False):
    day = today_str()
    rows = range_top(chat_id, day, day)
    if not rows:
        if test:
            await bot.send_message(chat_id, "Bugun hali faollik yo'q.")
        return
    w = rows[0]
    winner = f"{vip(chat_id, w['user_id'])}{mention(w['user_id'], w['name'])}"
    custom = group_cfg(chat_id)["daily_text"] if is_group_premium(chat_id) else ""
    if custom:  # 💎 premium guruhning o'z matni
        head = (
            render_daily_text(custom, winner, w["p"]) + "\n"
            + ("" if test else f"🎁 Sovg'a: +{config.DAILY_PRIZE} 🪙\n")
        )
    else:
        head = (
            "🎉 <b>KUNNING ENG FAOLI!</b> 🎉\n\n"
            + f"👑 {winner} — <b>{w['p']}</b> ball\n"
            + "Bugun guruhni eng ko'p jonlantirgan odam! Tabriklaymiz! 🥳👏\n"
            + ("" if test else f"🎁 Sovg'a: +{config.DAILY_PRIZE} 🪙\n")
        )
    text = (
        ("🧪 <i>(sinov)</i>\n" if test else "")
        + head
        + "\n📊 <b>Bugungi TOP 10</b>\n"
        + "\n".join(top_lines(chat_id, rows))
        + f"\n\n✉️ Bugungi xabarlar: <b>{fmt(msgs_in(chat_id, day, day))}</b>\n"
        + "💖 Ertaga ham faol bo'ling!"
    )
    sent = await bot.send_message(chat_id, text)
    if test:
        return
    add_coins(chat_id, w["user_id"], config.DAILY_PRIZE)
    db(
        "UPDATE users SET day_wins=day_wins+1 WHERE chat_id=? AND user_id=?",
        (chat_id, w["user_id"]),
    )
    if get_setting(chat_id, "pin_on"):
        try:
            await bot.pin_chat_message(chat_id, sent.message_id, disable_notification=True)
        except Exception:
            swallow()
    if now_tz().weekday() == 6:  # yakshanba: haftalik g'olib
        await post_weekly(bot, chat_id)


async def post_weekly(bot: Bot, chat_id):
    today = now_tz().date()
    since = (today - timedelta(days=6)).isoformat()
    until = today.isoformat()
    rows = range_top(chat_id, since, until)
    if not rows:
        return
    w = rows[0]
    add_coins(chat_id, w["user_id"], config.WEEKLY_PRIZE)
    await bot.send_message(
        chat_id,
        "🏆 <b>HAFTANING ENG FAOLI!</b> 🏆\n\n"
        f"👑 {vip(chat_id, w['user_id'])}{mention(w['user_id'], w['name'])} — <b>{w['p']}</b> ball\n"
        f"Butun hafta davomida eng faol bo'ldi! 🎁 +{config.WEEKLY_PRIZE} 🪙\n\n"
        "📊 <b>Haftalik TOP 10</b>\n"
        + "\n".join(top_lines(chat_id, rows))
        + f"\n\n✉️ Haftalik xabarlar: <b>{fmt(msgs_in(chat_id, since, until))}</b>",
    )


async def run_daily_posts(bot: Bot):
    day = today_str()
    hour = now_tz().hour
    for g in db("SELECT chat_id FROM groups WHERE daily_on=1").fetchall():
        cid = g["chat_id"]
        if hour < daily_hour(cid):  # 💎 premium guruh o'z soatini tanlagan bo'lishi mumkin
            continue
        if db("SELECT 1 FROM daily_posts WHERE chat_id=? AND day=?", (cid, day)).fetchone():
            continue
        if db("SELECT 1 FROM weekly_events WHERE chat_id=? AND day=?", (cid, day)).fetchone():
            continue  # 🗓 bugun haftalik tadbir e'loni bo'ldi: kuniga 1 tadan oshmaydi
        # Belgini e'lon MUVAFFAQIYATLI yuborilgandan keyin qo'yamiz: internet uzilsa,
        # keyingi daqiqada qayta uriniladi (avval belgi qo'yilsa, e'lon butunlay yo'qolardi).
        try:
            await post_daily(bot, cid)
        except TelegramRetryAfter as e:
            await asyncio.sleep(min(e.retry_after, 30))
            try:
                await post_daily(bot, cid)
            except Exception:
                logging.exception("Kunlik e'lon xatosi (%s)", cid)
                await asyncio.sleep(1)
                continue
        except TelegramForbiddenError:
            db("DELETE FROM groups WHERE chat_id=?", (cid,))
            known_groups.discard(cid)
            continue
        except Exception:
            logging.exception("Kunlik e'lon xatosi (%s)", cid)
            await asyncio.sleep(1)
            continue
        db("INSERT INTO daily_posts(chat_id,day) VALUES(?,?)", (cid, day))
        await asyncio.sleep(1)


async def run_backup(bot: Bot):
    """Bazani har `BACKUP_EVERY_HOURS` soatda adminga (lichkaga) fayl qilib yuboradi.

    Har bir soat-slot uchun faqat bir marta yuboriladi (masalan 06:00–11:59 oralig'ida
    bir marta), shuning uchun bot qayta ishga tushsa ham takror yubormaydi. Slot tugamay
    tarmoq xatosi bo'lsa, keyingi daqiqada qayta uriniladi.
    """
    if not config.ADMIN_ID:
        return
    every = config.BACKUP_EVERY_HOURS if config.BACKUP_EVERY_HOURS > 0 else 24
    now = now_tz()
    day = today_str()
    # nechta slot: 6 soat -> 0,1,2,3 (00-05, 06-11, 12-17, 18-23)
    slot = now.hour // every
    key = f"{day}_{slot}"
    r = db("SELECT value FROM meta WHERE key='backup'").fetchone()
    if r and r["value"] == key:
        return
    stamp = f"{day} {slot * every:02d}:00"
    path = os.path.join(tempfile.gettempdir(), f"bot-backup-{day}-{slot}.db")
    try:
        dst = sqlite3.connect(path)
        try:
            DB.backup(dst)  # online backup: WAL bilan ham izchil nusxa oladi
        finally:
            dst.close()
        try:
            await bot.send_document(
                config.ADMIN_ID,
                FSInputFile(path),
                caption=f"🗄 Zaxira nusxa: {stamp}\n📅 Har {every} soatda avtomatik yuboriladi.",
            )
            # Faqat yuborilgandan keyin belgilaymiz: tarmoq xatosi bo'lsa,
            # keyingi daqiqada qayta uriniladi.
            db(
                "INSERT INTO meta(key,value) VALUES('backup',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key,),
            )
        except TelegramRetryAfter as e:
            logging.warning("Zaxira: Telegram limiti, %s soniyadan keyin qayta urinamiz", e.retry_after)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


# ------------------------------------------------------------------ onboarding (1/2/3-kun)
ONBOARD_MESSAGES = (
    "🎁 <b>Kunlik bonus</b>\nGuruhda <code>/bonus</code> yozib, har kuni bepul tanga oling.",
    "📋 <b>Kunlik vazifalar</b>\nGuruhda <code>/vazifa</code> ni ochib, bajaring va tanga oling.",
    "🎮 <b>O'yin vaqti!</b>\nDo'stlaringiz bilan o'ynang: <code>/tqq</code> yoki <code>/xo</code>. G'olib tanga oladi!",
)


async def run_onboarding(bot: Bot):
    """Yangi foydalanuvchiga 1/2/3-kuni bittadan qisqa maslahat yuboradi.

    Lichka yopiq (bloklangan) bo'lsa — xatoni jim yutamiz va odamni boshqa bezovta qilmaymiz.
    """
    now = int(time.time())
    rows = db(
        "SELECT user_id, step FROM onboard WHERE blocked=0 AND step<3 AND next_ts<=? "
        "ORDER BY next_ts LIMIT 25",
        (now,),
    ).fetchall()
    if not rows:
        return
    try:
        me = await bot.me()
        url = f"https://t.me/{me.username}?startgroup=true" if me and me.username else None
    except Exception:
        url = None
    kb = (
        InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="➕ Botni guruhga qo'shish", url=url)]])
        if url
        else None
    )
    for r in rows:
        uid, step = r["user_id"], r["step"]
        try:
            await bot.send_message(uid, ONBOARD_MESSAGES[step], reply_markup=kb)
        except TelegramForbiddenError:  # odam botni bloklagan — boshqa yubormaymiz
            db("UPDATE onboard SET blocked=1 WHERE user_id=?", (uid,))
            continue
        except TelegramRetryAfter as e:  # keyingi daqiqada qayta urinamiz
            logging.warning("Onboarding: Telegram limiti, %s soniya", e.retry_after)
            continue
        except Exception:
            logging.exception("Onboarding xatosi (%s)", uid)
            continue
        if step + 1 >= 3:
            db("UPDATE onboard SET step=3, next_ts=0 WHERE user_id=?", (uid,))
        else:
            db("UPDATE onboard SET step=?, next_ts=? WHERE user_id=?", (step + 1, now + 86400, uid))
        await asyncio.sleep(0.3)


_clean_day = [""]


def cleanup():
    """Xotira to'lib ketmasligi uchun eskirgan yozuvlarni tozalaydi."""
    now = time.time()
    for k in [k for k, t in last_msg.items() if now - t > 3600]:
        last_msg.pop(k, None)
    if len(last_text) > 20000:
        last_text.clear()
    for k in [k for k, p in polls.items() if now - p["ts"] > 600]:
        polls.pop(k, None)
    for k in [k for k, t in quiz_last.items() if now - t > 3600]:
        quiz_last.pop(k, None)
    for gid, g in list(games.items()):  # to'xtab qolgan o'yinlar: stavka qaytariladi
        if now - g.get("created", now) > 3 * 3600:
            refund_game(g)
            games.pop(gid, None)
    day = today_str()
    if _clean_day[0] != day:  # kuniga bir marta: eski limit yozuvlari
        _clean_day[0] = day
        old = (now_tz().date() - timedelta(days=7)).isoformat()
        db("DELETE FROM limits WHERE day < ?", (old,))
        cleanup_old()  # eski soatlik statistika va vazifalar


async def scheduler(bot: Bot):
    import jonli
    import v3jobs
    from handlers.premium import captcha_sweep  # shu yerda import: tasks va handlerlar bir-biriga bog'lanib qolmasin

    while True:
        try:
            now = now_tz()
            cleanup()
            refresh_hours()  # 💎 premium guruhlarning maxsus e'lon soatlari (tugagani avtomatik chiqib ketadi)
            await captcha_sweep(bot)  # vaqti o'tgan captchalar
            await jonli.tick(bot)  # 🎉 avto-xabarlar va eslatmalar
            await v3jobs.run(bot)  # 🏰 hafta/oy yakuni, konkurs, lotereya, turnir, tungi rejim, tug'ilgan kun...
            await weekly.run(bot)  # 🗓 haftalik avto-tadbirlar (dushanba/chorshanba/juma/yakshanba)
            await owner_report.run(bot)  # 📊 dushanba: egasiga o'tgan hafta hisoboti (DM)
            await run_onboarding(bot)  # yangi odamlarga 1/2/3-kunlik eslatmalar
            if now.hour >= min([config.DAILY_HOUR] + list(timeutils.HOURS.values())):
                await run_daily_posts(bot)
            if now.hour >= 4:
                await run_backup(bot)
        except Exception:
            logging.exception("Scheduler xatosi")
        await asyncio.sleep(60)
