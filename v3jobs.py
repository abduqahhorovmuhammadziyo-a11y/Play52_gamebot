"""v3 fon vazifalari (scheduler har daqiqa chaqiradi). Har bir vazifa alohida himoyalangan:
birining xatosi boshqalarini to'xtatmaydi. Ommaviy xabarlar Telegram limitiga tushmasligi uchun sekin yuboriladi."""
from errlog import swallow
import asyncio
import html
import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import BufferedInputFile, ChatPermissions

import config
import v3
import v3ui
from database import db
from extras import fmt, is_group_premium
from timeutils import now_tz
from utils import mention

SLOW_EVERY = 240  # soniya: og'ir tekshiruvlar (hafta/oy yakuni, tug'ilgan kun, taklif, hisobot)
_last = {"slow": 0.0}


async def say(bot: Bot, chat_id, text, **kw):
    """Xavfsiz yuborish: limitga tushsa kutadi, bot chiqarib yuborilgan bo'lsa jim o'tadi. Keyin kichik pauza."""
    for attempt in (1, 2):
        try:
            sent = await bot.send_message(chat_id, text, **kw)
            await asyncio.sleep(config.BCAST_DELAY)
            return sent
        except TelegramRetryAfter as e:
            if attempt == 2:
                return None
            await asyncio.sleep(min(e.retry_after, 20))
        except (TelegramForbiddenError, TelegramBadRequest):
            return None
        except Exception:
            logging.exception("v3jobs.say xatosi (%s)", chat_id)
            return None


async def _guard(name, coro):
    try:
        await coro
    except Exception:
        logging.exception("v3jobs: %s xatosi", name)


# ------------------------------------------------------------------ konkurs
async def job_contests(bot: Bot):
    for c in v3.contests_due():
        res = v3.contest_finish(c["id"])
        if not res:
            continue
        c, winners = res
        if c["msg_id"]:
            try:
                await bot.edit_message_text(
                    v3ui.contest_text(c, v3.contest_count(c["id"])) + "\n\n🏁 <b>Konkurs yakunlandi.</b>",
                    chat_id=c["chat_id"], message_id=c["msg_id"],
                )
            except Exception:
                swallow()
        if not winners:
            await say(bot, c["chat_id"], f"🎁 Konkurs yakunlandi, lekin hech kim qatnashmadi. "
                      + ("Coin sovg'a boshlovchiga qaytarildi." if c["coins"] else ""))
            continue
        lines = [f"🎉 <b>KONKURS YAKUNLANDI!</b>\n🏆 Sovg'a: <b>{v3ui.esc(c['prize'])}</b>\n\nG'oliblar:"]
        for uid, name, got in winners:
            lines.append(f"🥳 {mention(uid, name)}" + (f" — +{fmt(got)} 🪙" if got else ""))
        try:
            pdays = c["premium_days"] or 0
        except (IndexError, KeyError):
            pdays = 0
        if pdays:
            lines.append(f"\n💎 Har bir g'olibga <b>{pdays} kun Premium</b> avtomatik berildi.")
        elif not c["coins"]:
            lines.append(f"\nSovg'ani olish uchun {mention(c['host'], c['host_name'])} bilan bog'laning.")
        await say(bot, c["chat_id"], "\n".join(lines), reply_to_message_id=c["msg_id"] or None,
                  allow_sending_without_reply=True)


# ------------------------------------------------------------------ lotereya
async def job_lotteries(bot: Bot):
    for lot in v3.lotteries_due():
        res = v3.lottery_finish(lot["id"])
        if not res:
            continue
        lot, winner, prize, pool, fee = res
        if lot["msg_id"]:
            try:
                await bot.edit_message_text(
                    v3ui.lottery_text(lot) + "\n\n🏁 <b>Lotereya yakunlandi.</b>",
                    chat_id=lot["chat_id"], message_id=lot["msg_id"],
                )
            except Exception:
                swallow()
        if not winner:
            await say(bot, lot["chat_id"], "🎟 Lotereya yakunlandi: ishtirokchilar yetarli emas (kamida 2 kishi). Coinlar qaytarildi.")
            continue
        await say(
            bot, lot["chat_id"],
            f"🎟 <b>LOTEREYA YAKUNLANDI!</b>\n\n🏆 G'olib: {mention(*winner)}\n"
            f"💰 Yutuq: <b>+{fmt(prize)}</b> 🪙 (jami {fmt(pool)}, komissiya {fmt(fee)})\nYangi lotereya: /lotereya",
        )


# ------------------------------------------------------------------ do'kon buyurtmalari
async def job_shop(bot: Bot):
    for o in v3.shop_stale_orders():
        if v3.shop_order_refund(o["id"]):
            await say(bot, o["chat_id"], f"🛒 {mention(o['user_id'], o['user_name'])}, «{v3ui.esc(o['item_name'])}» "
                      f"buyurtmasi {config.SHOP_REFUND_HOURS} soat ichida bajarilmadi: {fmt(o['price'])} 🪙 qaytarildi.")


# ------------------------------------------------------------------ tungi rejim
CLOSED = ChatPermissions(
    can_send_messages=False, can_send_audios=False, can_send_documents=False, can_send_photos=False,
    can_send_videos=False, can_send_video_notes=False, can_send_voice_notes=False, can_send_polls=False,
    can_send_other_messages=False, can_add_web_page_previews=False,
)


async def job_night(bot: Bot):
    from handlers.moderation import FULL_PERMS

    cfgs = {r["chat_id"]: (r["s"], r["e"]) for r in db(
        "SELECT chat_id, night_start s, night_end e FROM groups WHERE night_start!='' AND night_end!=''"
    ).fetchall()}
    active = {r["chat_id"] for r in db("SELECT chat_id FROM night_state WHERE active=1").fetchall()}
    for cid in set(cfgs) | active:
        want_closed = cid in cfgs and is_group_premium(cid) and v3.in_night(*cfgs[cid])
        is_active, saved = v3.night_active(cid)
        if want_closed and not is_active:
            try:
                chat = await bot.get_chat(cid)
                perms = chat.permissions.model_dump_json() if chat.permissions else ""
                await bot.set_chat_permissions(cid, CLOSED)
            except Exception:
                key = f"night_warn:{cid}"
                if v3.meta_get(key) != now_tz().date().isoformat():
                    v3.meta_set(key, now_tz().date().isoformat())
                    await say(bot, cid, "⚠️ Tungi rejim ishlashi uchun botni admin qiling va «A'zolarni cheklash» huquqini bering.")
                continue
            v3.night_mark(cid, True, perms)
            await say(bot, cid, f"🌙 <b>Tungi rejim.</b> Guruh soat {cfgs[cid][1]} gacha yopildi. Xayrli tun! 😴")
        elif not want_closed and is_active:
            try:
                perms = ChatPermissions.model_validate_json(saved) if saved else FULL_PERMS
                await bot.set_chat_permissions(cid, perms)
            except Exception:
                try:
                    await bot.set_chat_permissions(cid, FULL_PERMS)
                except Exception:
                    logging.warning("Tungi rejim: %s guruhini ochib bo'lmadi", cid)
                    continue
            v3.night_mark(cid, False)
            await say(bot, cid, "☀️ <b>Xayrli tong!</b> Guruh ochildi.")


# ------------------------------------------------------------------ hafta/oy yakunlari
async def job_settle(bot: Bot):
    for g in db("SELECT chat_id FROM groups").fetchall():
        cid = g["chat_id"]
        for fn in (v3.settle_houses, v3.settle_season, v3.settle_tourn):
            try:
                text = fn(cid)
            except Exception:
                logging.exception("%s xatosi (%s)", fn.__name__, cid)
                continue
            if text:
                await say(bot, cid, text)


# ------------------------------------------------------------------ tug'ilgan kunlar
async def job_birthdays(bot: Bot):
    if now_tz().hour < config.BDAY_HOUR:
        return
    for r in v3.bdays_today():
        cid, uid = r["chat_id"], r["user_id"]
        v3.bday_mark(cid, uid)  # avval belgilaymiz: xato bo'lsa ham ikki marta tabriklamaymiz
        try:
            st = (await bot.get_chat_member(cid, uid)).status
        except Exception:
            continue
        if st in ("left", "kicked"):
            continue
        gift = v3.bday_gift(cid, uid)
        await say(
            bot, cid,
            f"🎂 <b>Tug'ilgan kuningiz bilan, {mention(uid, r['name'])}!</b> 🎉\n"
            "Guruh nomidan eng yaxshi tilaklar! 🥳🎁" + (f"\nSovg'a: <b>+{gift}</b> 🪙" if gift else ""),
        )


# ------------------------------------------------------------------ taklif mukofotlari (v5 bilan birlashtirilgan)
async def job_referrals(bot: Bot):
    import v5

    await v5.job_ref_rewards(bot)


# ------------------------------------------------------------------ haftalik avtomatik hisobot
async def send_weekly_report(bot: Bot, chat_id, title):
    from extras import report_data, top_hours

    data = await asyncio.to_thread(report_data, chat_id, 7)
    hrs = top_hours(data["hours"])
    caption = (
        "📊 <b>Haftalik hisobot</b>\n"
        f"✉️ Xabarlar: <b>{data['total']}</b> • 👥 Faol odamlar: <b>{data['active']}</b>"
        + (f"\n🕒 Eng faol soatlar: <b>{', '.join(f'{h:02d}:00' for h in hrs)}</b>" if hrs else "")
    )
    try:
        from report import render_report

        png = await asyncio.to_thread(render_report, f"{title or 'Guruh'} — haftalik hisobot", data)
        await bot.send_photo(chat_id, BufferedInputFile(png, filename="hisobot.png"), caption=caption)
        await asyncio.sleep(config.BCAST_DELAY)
    except Exception:
        logging.exception("Haftalik hisobot rasmi chizilmadi")
        await say(bot, chat_id, caption)


async def job_weekly_reports(bot: Bot):
    n = now_tz()
    if n.weekday() != 6 or n.hour < config.WEEKLY_REPORT_HOUR:
        return
    wk = v3.week_id()
    for g in db("SELECT chat_id, title FROM groups").fetchall():
        cid = g["chat_id"]
        if not is_group_premium(cid) or v3.meta_get(f"wr:{cid}") == wk:
            continue
        v3.meta_set(f"wr:{cid}", wk)
        await _guard("weekly_report", send_weekly_report(bot, cid, g["title"]))


# ------------------------------------------------------------------ asosiy kirish nuqtasi
async def run(bot: Bot):
    await _guard("konkurs", job_contests(bot))
    await _guard("lotereya", job_lotteries(bot))
    await _guard("do'kon", job_shop(bot))
    await _guard("tungi rejim", job_night(bot))
    v3.flood_cleanup()
    if time.time() - _last["slow"] >= SLOW_EVERY:
        _last["slow"] = time.time()
        await _guard("yakunlar", job_settle(bot))
        await _guard("tug'ilgan kunlar", job_birthdays(bot))
        await _guard("takliflar", job_referrals(bot))
        await _guard("haftalik hisobot", job_weekly_reports(bot))
