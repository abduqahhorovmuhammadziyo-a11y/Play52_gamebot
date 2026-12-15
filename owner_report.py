"""📊 Bot egasiga haftalik DM hisobot.

Har dushanba (config.OWNER_REPORT_HOUR) bot egasiga o'tgan to'liq hafta (dushanba–yakshanba)
bo'yicha qisqa hisobot yuboriladi:
  • yangi odamlar va ularning qanchasi referal orqali kelgani;
  • faol odamlar soni va o'tgan haftaga nisbatan o'sish;
  • tadbirlar (konkurs, lotereya, mafia, reyting) va qatnashchilar;
  • tadbirlarni o'chirib qo'ygan guruhlar.

Ma'lumotlar `event_log` (eventlog.py), `bot_users`, `v5_ref`, `activity` jadvallaridan olinadi.
Bir haftada ikki marta yuborilmasligi `meta` kaliti bilan ta'minlanadi.
"""
import asyncio
import logging
import time
from datetime import datetime, time as dtime, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

import config
import eventlog
from database import db
from extras import fmt
from timeutils import now_tz

MONTHS_SHORT = ("yanv", "fev", "mart", "apr", "may", "iyun", "iyul", "avg", "sen", "okt", "noy", "dek")


def _count(sql, args=()):
    r = db(sql, args).fetchone()
    return int(r[0]) if r and r[0] is not None else 0


def _ts(d):
    return int(datetime.combine(d, dtime.min, tzinfo=config.TZ).timestamp())


def _ddmm(d):
    return f"{d.day:02d}.{d.month:02d}"


def _growth(cur, prev):
    if prev <= 0:
        return " (yangi)" if cur > 0 else ""
    return f" ({(cur - prev) * 100 / prev:+.0f}%)"


def _meta_get(key):
    r = db("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else ""


def _meta_set(key, value):
    db(
        "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )


def build(now=None):
    """Hisobot matni (HTML). `now` — sinash uchun."""
    today = (now or now_tz()).date()
    end = today - timedelta(days=1)  # o'tgan haftaning yakshanbasi
    start = end - timedelta(days=6)  # dushanba
    p_end = start - timedelta(days=1)
    p_start = p_end - timedelta(days=6)
    d0, d1 = start.isoformat(), end.isoformat()
    t0, t1 = _ts(start), _ts(end) + 86399

    new_users = _count("SELECT COUNT(*) FROM bot_users WHERE joined_ts BETWEEN ? AND ?", (t0, t1))
    new_refs = _count("SELECT COUNT(*) FROM v5_ref WHERE ts BETWEEN ? AND ?", (t0, t1))
    if new_users:
        share = f" ({new_refs * 100 // new_users}%)"
    else:
        share = ""
    act_cur = _count(
        "SELECT COUNT(DISTINCT user_id) FROM activity WHERE day BETWEEN ? AND ?", (d0, d1)
    )
    act_prev = _count(
        "SELECT COUNT(DISTINCT user_id) FROM activity WHERE day BETWEEN ? AND ?",
        (p_start.isoformat(), p_end.isoformat()),
    )

    groups = _count("SELECT COUNT(*) FROM groups")
    weekly_on = _count("SELECT COUNT(*) FROM groups WHERE weekly_on=1")
    weekly_off = max(0, groups - weekly_on)
    daily_off = _count("SELECT COUNT(*) FROM groups WHERE daily_on=0")

    ev = eventlog.stats(d0, d1)
    ev_total = sum(n for _, n, _ in ev)
    ev_people = sum(p for _, _, p in ev)

    lines = [
        "📊 <b>Haftalik hisobot</b>",
        f"📅 {_ddmm(start)} – {_ddmm(end)}.{end.year}",
        "",
        "👥 <b>O'sish</b>",
        f"• Yangi odamlar: <b>{fmt(new_users)}</b>",
        f"• Referal orqali: <b>{fmt(new_refs)}</b>{share}",
        f"• Faol odamlar: <b>{fmt(act_cur)}</b>{_growth(act_cur, act_prev)}",
        f"  <i>o'tgan hafta: {fmt(act_prev)}</i>",
        "",
    ]
    if ev_total:
        lines.append(f"🎉 <b>Tadbirlar</b>: {fmt(ev_total)} ta, {fmt(ev_people)} qatnashchi")
        for kind, n, p in ev[:6]:
            lines.append(f"• {eventlog.KIND_LABEL.get(kind, kind)} — {n} ta ({fmt(p)} kishi)")
    else:
        lines.append("🎉 <b>Tadbirlar</b>: bu hafta o'tkazilmadi")
    lines += [
        "",
        f"🏟 <b>Guruhlar</b>: {fmt(groups)} ta",
        f"• Haftalik tadbirlar yoqilgan: <b>{fmt(weekly_on)}</b>",
        f"• Tadbirlarni o'chirgan: <b>{fmt(weekly_off)}</b> "
        f"<i>(kunlik e'loni o'chirilgan: {fmt(daily_off)})</i>",
    ]
    return "\n".join(lines)


async def send_now(bot: Bot):
    """Darhol yuborish (admin panel tugmasi). Muvaffaqiyatli bo'lsa True."""
    if not config.ADMIN_ID:
        return False
    text = build()
    for attempt in (1, 2):
        try:
            await bot.send_message(config.ADMIN_ID, text)
            return True
        except TelegramRetryAfter as e:
            if attempt == 2:
                return False
            await asyncio.sleep(min(e.retry_after, 30))
        except TelegramForbiddenError:
            logging.warning("Haftalik hisobot: egasi botni bloklagan")
            return False
        except Exception:
            logging.exception("Haftalik hisobot yuborilmadi")
            return False
    return False


async def run(bot: Bot):
    """Scheduler har daqiqada chaqiradi: faqat belgilangan kun/soatda, haftada bir marta."""
    if not config.ADMIN_ID:
        return
    now = now_tz()
    if now.weekday() != config.OWNER_REPORT_WEEKDAY or now.hour < config.OWNER_REPORT_HOUR:
        return
    y, w, _ = now.isocalendar()
    key = f"owner_rep:{y}-W{w:02d}"
    if _meta_get(key):
        return
    if await send_now(bot):
        _meta_set(key, int(time.time()))
        eventlog.prune(180)
