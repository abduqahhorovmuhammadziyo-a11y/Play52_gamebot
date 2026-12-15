"""🏰 Taxtlar viktorinasi (Game of Thrones) — guruh adminlari uchun ommaviy viktorina.

Qanday ishlaydi:
  1. Admin (yoki bot egasi) /taxtviktorina yozadi va nechta savol bo'lishini tanlaydi
     (yoki darrov: /taxtviktorina 25).
  2. Bot 10 soniya ichida guruhni yopadi (oddiy a'zolar yozolmaydi, adminlar yoza oladi).
  3. Bot taxt_savollar.py dagi 250 ta savoldan tanlangan sonini ARALASH holda ketma-ket
     Telegram viktorina (quiz poll) ko'rinishida yuboradi.
  4. Tugagach guruh avvalgi holatiga qaytariladi va @QuizBot kabi natijalar e'lon qilinadi:
     eng ko'p to'g'ri javob, teng bo'lsa — eng tez javob bergan yuqorida.

/taxtstop — viktorinani to'xtatish (adminlar).

/guruhlinklar — (faqat bot egasi, shaxsiy chatda) bot ishlatilayotgan barcha guruhlar ro'yxati va havolalari.
"""
from errlog import swallow
import asyncio
import html
import logging
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramRetryAfter
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, CallbackQuery, ChatPermissions, Message, PollAnswer
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from database import DB, db
from handlers.moderation import FULL_PERMS
from state import games
from taxt_savollar import SAVOLLAR, savollar_tanla
from utils import is_admin, spawn

router = Router()

OPEN = getattr(config, "GT_OPEN", 20)  # soniya: bitta savolga javob berish vaqti (5–600)
GAP = getattr(config, "GT_GAP", 2)  # soniya: savollar orasidagi tanaffus
PRELUDE = getattr(config, "GT_PRELUDE", 10)  # soniya: e'londan boshlanishigacha (shu vaqtda guruh yopiladi)
PENDING_TTL = 120  # tanlov tugmalari shuncha soniyadan keyin eskiradi
MAX_ROWS = 30  # natijada ko'rsatiladigan eng ko'p o'yinchi

DB.execute("CREATE TABLE IF NOT EXISTS gtq_lock(chat_id INTEGER PRIMARY KEY, perms TEXT, ts REAL)")
DB.execute("CREATE TABLE IF NOT EXISTS gtq_links(chat_id INTEGER PRIMARY KEY, link TEXT, ts REAL)")
DB.commit()

sessions = {}  # chat_id -> viktorina holati
poll_map = {}  # poll_id -> {"cid", "i", "correct", "ts", "seen"}

CLOSED = ChatPermissions(
    can_send_messages=False, can_send_audios=False, can_send_documents=False, can_send_photos=False,
    can_send_videos=False, can_send_video_notes=False, can_send_voice_notes=False, can_send_polls=False,
    can_send_other_messages=False, can_add_web_page_previews=False,
)


# ------------------------------------------------------------- guruhni yopish / ochish
async def lock_chat(bot: Bot, cid) -> bool:
    """Guruhni yopadi. Eski ruxsatlar bazaga yoziladi (bot qulasa ham tiklanadi)."""
    try:
        chat = await bot.get_chat(cid)
        p = chat.permissions
        if p is None:
            saved = ""
        elif p.can_send_messages is False:
            saved = "KEEP"  # guruh viktorinadan oldin ham yopiq edi — oxirida ochmaymiz
        else:
            saved = p.model_dump_json()
        db("INSERT OR REPLACE INTO gtq_lock(chat_id, perms, ts) VALUES(?,?,?)", (cid, saved, time.time()))
        try:
            await bot.set_chat_permissions(cid, CLOSED)
        except Exception:
            db("DELETE FROM gtq_lock WHERE chat_id=?", (cid,))
            raise
        return True
    except Exception:
        logging.warning("Taxt viktorina: %s guruhini yopib bo'lmadi", cid, exc_info=True)
        return False


async def unlock_chat(bot: Bot, cid) -> bool:
    r = db("SELECT perms FROM gtq_lock WHERE chat_id=?", (cid,)).fetchone()
    if not r:
        return True
    saved = r["perms"]
    if saved != "KEEP":
        try:
            perms = ChatPermissions.model_validate_json(saved) if saved else FULL_PERMS
            await bot.set_chat_permissions(cid, perms)
        except Exception:
            try:
                await bot.set_chat_permissions(cid, FULL_PERMS)
            except Exception:
                logging.warning("Taxt viktorina: %s guruhini ochib bo'lmadi", cid, exc_info=True)
                return False
    db("DELETE FROM gtq_lock WHERE chat_id=?", (cid,))
    return True


async def recover(bot: Bot):
    """Bot viktorina o'rtasida qulab tushgan bo'lsa, yopiq qolgan guruhlarni ochadi (ishga tushganda)."""
    for r in db("SELECT chat_id FROM gtq_lock").fetchall():
        if r["chat_id"] in sessions:
            continue
        if await unlock_chat(bot, r["chat_id"]):
            try:
                await bot.send_message(r["chat_id"], "🔓 Taxt viktorinasi to'xtagan edi — guruh qayta ochildi.")
            except Exception:
                swallow()


# ------------------------------------------------------------------------ yordamchilar
async def allowed(bot: Bot, m: Message) -> bool:
    if m.sender_chat and m.sender_chat.id == m.chat.id:  # anonim admin
        return True
    return bool(m.from_user) and await is_admin(bot, m.chat.id, m.from_user.id)


def fmt_time(sec):
    sec = int(round(sec))
    return f"{sec // 60}m {sec % 60}s" if sec >= 60 else f"{sec}s"


def results_text(s, asked, stopped=False):
    rows = sorted(s["players"].values(), key=lambda p: (-p["ok"], p["t"]))
    head = "🏁 <b>Taxtlar viktorinasi " + ("to'xtatildi!" if stopped else "yakunlandi!") + "</b>\n"
    head += f"📝 Berilgan savollar: <b>{asked}</b>"
    if s["total"] != asked:
        head += f" (rejada {s['total']} ta edi)"
    head += f"\n👥 Qatnashganlar: <b>{len(rows)}</b>\n"
    if not rows:
        return head + "\nHech kim javob bermadi 😴"
    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for i, p in enumerate(rows[:MAX_ROWS], 1):
        mark = medals[i - 1] if i <= 3 else f"{i}."
        lines.append(f"{mark} <b>{html.escape(p['name'])}</b> — {p['ok']}/{asked} ✅ · ⏱ {fmt_time(p['t'])}")
    if len(rows) > MAX_ROWS:
        lines.append(f"… va yana {len(rows) - MAX_ROWS} kishi")
    top = html.escape(rows[0]["name"])
    return f"{head}\n" + "\n".join(lines) + f"\n\n👑 G'olib: <b>{top}</b>! Tabriklaymiz! 🎉"


async def wait_or_stop(s, seconds):
    try:
        await asyncio.wait_for(s["stop_ev"].wait(), seconds)
    except asyncio.TimeoutError:
        pass


# --------------------------------------------------------------------------- sessiya
async def run_session(bot: Bot, cid, s):
    qs = savollar_tanla(s["total"])
    total = len(qs)
    s["total"] = total
    asked = 0
    locked = False
    stopped = False
    last_poll = None
    try:
        locked = await lock_chat(bot, cid)
        intro = (
            "🏰 <b>TAXTLAR VIKTORINASI!</b>\n\n"
            f"📝 Savollar: <b>{total}</b> ta (aralash)\n"
            f"⏱ Har bir savolga: <b>{OPEN}</b> soniya\n"
            "🏆 Eng ko'p to'g'ri va eng tez javob bergan g'olib bo'ladi.\n\n"
            + ("🔇 Guruh viktorina davomida yopildi (adminlar yoza oladi).\n" if locked else
               "⚠️ Guruhni yopib bo'lmadi. Botni admin qilib, «A'zolarni cheklash» huquqini bering.\n")
            + f"\n▶️ <b>{PRELUDE} soniyadan keyin boshlanadi — tayyor bo'ling!</b>"
        )
        await bot.send_message(cid, intro)
        await wait_or_stop(s, PRELUDE)

        for i, q in enumerate(qs, 1):
            if s["stop_ev"].is_set():
                break
            try:
                sent = await bot.send_poll(
                    cid,
                    question=f"{i}/{total}. {q['savol']}",
                    options=q["variantlar"],
                    type="quiz",
                    correct_option_id=q["togri_index"],
                    is_anonymous=False,
                    open_period=OPEN,
                )
            except Exception:
                logging.exception("Taxt viktorina: savol yuborilmadi (%s, %s-savol)", cid, i)
                await bot.send_message(cid, "⚠️ Savol yuborishda xatolik. Viktorina to'xtatildi.")
                break
            asked += 1
            last_poll = sent
            poll_map[sent.poll.id] = {
                "cid": cid, "i": i, "correct": q["togri_index"], "ts": time.time(), "seen": set(),
            }
            await wait_or_stop(s, OPEN + GAP)

        stopped = s["stop_ev"].is_set()
        if stopped and last_poll:  # ochiq qolgan oxirgi savolni yopamiz
            try:
                await bot.stop_poll(cid, last_poll.message_id)
            except Exception:
                swallow()
        await asyncio.sleep(1)  # oxirgi javoblar kelib tushsin
    except Exception:
        logging.exception("Taxt viktorina xatosi (%s)", cid)
    finally:
        ok = await unlock_chat(bot, cid) if locked else True
        for pid in [p for p, v in poll_map.items() if v["cid"] == cid]:
            poll_map.pop(pid, None)
        sessions.pop(cid, None)
        try:
            await bot.send_message(cid, "🔓 Guruh ochildi." if locked and ok else
                                   ("⚠️ Guruhni avtomatik ochib bo'lmadi — iltimos, qo'lda oching." if not ok else "🔓"))
            if asked:
                await bot.send_message(cid, results_text(s, asked, stopped))
        except Exception:
            logging.exception("Taxt viktorina: natija yuborilmadi (%s)", cid)


def launch(bot: Bot, cid, s, total):
    s.update(
        state="run", total=total, players={}, stop_ev=asyncio.Event(), started=time.time(),
    )
    spawn(run_session(bot, cid, s))


# ----------------------------------------------------------------------- buyruqlar
def busy_reason(cid):
    s = sessions.get(cid)
    if s and (s["state"] == "run" or time.time() - s["ts"] < PENDING_TTL):
        return "🏰 Bu guruhda taxt viktorinasi allaqachon boshlangan (yoki savol soni tanlanmoqda)."
    if any(x.get("chat") == cid and x.get("type") in ("taxt", "mafia") for x in games.values()):
        return "🎭 Bu guruhda mafia/taxt o'yini ketyapti. Tugagach viktorinani boshlang."
    return None


@router.message(Command("taxtviktorina", "gotviktorina"), F.chat.type.in_({"group", "supergroup"}))
async def cmd_start(m: Message, command: CommandObject, bot: Bot):
    if not await allowed(bot, m):
        return await m.reply("⛔ Taxt viktorinasini faqat guruh adminlari boshlay oladi.")
    cid = m.chat.id
    err = busy_reason(cid)
    if err:
        return await m.reply(err)

    host = m.from_user.id if m.from_user else 0
    arg = (command.args or "").split()
    if arg and arg[0].isdecimal():
        n = int(arg[0])
        if not 1 <= n <= len(SAVOLLAR):
            return await m.reply(f"❌ Savol soni 1 dan {len(SAVOLLAR)} gacha bo'lishi kerak.")
        s = sessions[cid] = {"state": "choose", "ts": time.time(), "host": host, "msg": 0}
        return launch(bot, cid, s, n)

    kb = InlineKeyboardBuilder()
    for n in (5, 10, 15, 20, 25, 30, 50, 100):
        if n <= len(SAVOLLAR):
            kb.button(text=str(n), callback_data=f"gtq:{n}")
    kb.button(text=f"Hammasi ({len(SAVOLLAR)})", callback_data=f"gtq:{len(SAVOLLAR)}")
    kb.button(text="❌ Bekor qilish", callback_data="gtq:x")
    kb.adjust(4, 4, 1, 1)
    sent = await m.answer(
        "🏰 <b>Taxtlar viktorinasi</b>\n\nNechta savol berilsin? Savollar "
        f"{len(SAVOLLAR)} tadan aralash tanlanadi.\n"
        "Tanlanganidan so'ng guruh 10 soniya ichida yopiladi.\n\n"
        "<i>Boshqa son uchun: /taxtviktorina 37</i>",
        reply_markup=kb.as_markup(),
    )
    sessions[cid] = {"state": "choose", "ts": time.time(), "host": host, "msg": sent.message_id}


@router.callback_query(F.data.startswith("gtq:"))
async def cb_choose(cb: CallbackQuery, bot: Bot):
    cid = cb.message.chat.id
    if not await is_admin(bot, cid, cb.from_user.id):
        return await cb.answer("⛔ Faqat adminlar tanlay oladi.", show_alert=True)
    s = sessions.get(cid)
    if not s or s["state"] != "choose" or s["msg"] != cb.message.message_id:
        return await cb.answer("Bu tugmalar eskirgan. /taxtviktorina ni qaytadan yozing.", show_alert=True)
    val = cb.data[4:]
    if val == "x":
        sessions.pop(cid, None)
        await cb.message.edit_text("❌ Viktorina bekor qilindi.")
        return await cb.answer()
    n = int(val)
    if not 1 <= n <= len(SAVOLLAR):
        return await cb.answer()
    err = busy_reason_run(cid)
    if err:
        sessions.pop(cid, None)
        await cb.message.edit_text(err)
        return await cb.answer()
    await cb.message.edit_text(f"✅ {n} ta savol tanlandi. Viktorina tayyorlanmoqda…")
    await cb.answer()
    launch(bot, cid, s, n)


def busy_reason_run(cid):
    """Tanlov paytida mafia/taxt o'yini boshlanib qolmaganini tekshiradi."""
    if any(x.get("chat") == cid and x.get("type") in ("taxt", "mafia") for x in games.values()):
        return "🎭 Bu guruhda mafia/taxt o'yini boshlandi. Viktorina bekor qilindi."
    return None


@router.message(Command("taxtstop", "gotstop"), F.chat.type.in_({"group", "supergroup"}))
async def cmd_stop(m: Message, bot: Bot):
    if not await allowed(bot, m):
        return await m.reply("⛔ Faqat guruh adminlari to'xtata oladi.")
    s = sessions.get(m.chat.id)
    if not s:
        return await m.reply("Hozir taxt viktorinasi ketmayapti.")
    if s["state"] == "choose":
        sessions.pop(m.chat.id, None)
        return await m.reply("❌ Viktorina bekor qilindi.")
    s["stop_ev"].set()
    await m.reply("⏹ Viktorina to'xtatilmoqda…")


# ----------------------------------------------------------------- javoblarni yig'ish
@router.poll_answer(lambda pa: pa.poll_id in poll_map)
async def on_answer(pa: PollAnswer):
    info = poll_map.get(pa.poll_id)
    s = sessions.get(info["cid"]) if info else None
    if not s or s.get("state") != "run" or pa.user is None or not pa.option_ids:
        return
    uid = pa.user.id
    if uid in info["seen"]:
        return
    info["seen"].add(uid)
    elapsed = time.time() - info["ts"]
    if elapsed > OPEN + 3:  # vaqt tugagan
        return
    p = s["players"].setdefault(uid, {"name": pa.user.full_name, "ok": 0, "t": 0.0, "n": 0})
    p["name"] = pa.user.full_name
    p["n"] += 1
    p["t"] += min(elapsed, OPEN)
    if pa.option_ids[0] == info["correct"]:
        p["ok"] += 1


# ------------------------------------------------- bot ishlatilayotgan guruhlar havolalari
async def _tg(coro_fn, *a, **k):
    """Telegram so'rovini bajaradi; tezlik chegarasi bo'lsa, kutib bir marta qayta urinadi."""
    try:
        return await coro_fn(*a, **k)
    except TelegramRetryAfter as e:
        await asyncio.sleep(min(e.retry_after, 30) + 1)
        return await coro_fn(*a, **k)


async def group_info(bot: Bot, cid, title):
    """-> (nom, a'zolar soni yoki None, havola yoki None, holat belgisi)."""
    try:
        chat = await _tg(bot.get_chat, cid)
    except Exception:
        return title, None, None, "❌ bot guruhda yo'q (yoki chiqarib yuborilgan)"
    name = chat.title or title or str(cid)
    try:
        members = await _tg(bot.get_chat_member_count, cid)
    except Exception:
        members = None
    if chat.username:  # ochiq guruh
        return name, members, f"https://t.me/{chat.username}", ""
    r = db("SELECT link FROM gtq_links WHERE chat_id=?", (cid,)).fetchone()
    if r and r["link"]:
        return name, members, r["link"], ""
    if getattr(chat, "invite_link", None):
        return name, members, chat.invite_link, ""
    try:  # yangi qo'shimcha havola yaratamiz (eski havolalar bekor bo'lmaydi)
        inv = await _tg(bot.create_chat_invite_link, cid, name="Bot egasi")
        db("INSERT OR REPLACE INTO gtq_links(chat_id, link, ts) VALUES(?,?,?)", (cid, inv.invite_link, time.time()))
        return name, members, inv.invite_link, ""
    except Exception:
        return name, members, None, "🔒 havola olinmadi (botga admin va «Foydalanuvchilarni taklif qilish» huquqi kerak)"


@router.message(Command("guruhlinklar", "guruhlarlinki"))
async def cmd_group_links(m: Message, bot: Bot):
    if not m.from_user or m.from_user.id != config.ADMIN_ID:
        return  # faqat bot egasi (boshqalarga jim)
    if m.chat.type != "private":
        return await m.reply("🔒 Havolalar maxfiy: bu buyruqni botning shaxsiy chatida yozing.")
    rows = db("SELECT chat_id, title FROM groups ORDER BY title").fetchall()
    if not rows:
        return await m.answer("Hali birorta guruh yozilmagan.")
    wait = await m.answer(f"⏳ {len(rows)} ta guruh tekshirilmoqda…")
    items, no_link, gone = [], 0, 0
    for r in rows:
        name, members, link, note = await group_info(bot, r["chat_id"], r["title"])
        items.append((name, members, link, note, r["chat_id"]))
        gone += note.startswith("❌")
        no_link += bool(note) and not note.startswith("❌")
        await asyncio.sleep(0.05)
    items.sort(key=lambda x: (x[3].startswith("❌"), -(x[1] or 0)))  # ishlayotganlar oldin, katta guruhlar tepada

    lines, txt = [], []
    for i, (name, members, link, note, cid) in enumerate(items, 1):
        mem = f" · 👥 {members}" if members else ""
        if link:
            lines.append(f"{i}. <a href=\"{html.escape(link, quote=True)}\">{html.escape(name)}</a>{mem}")
        else:
            lines.append(f"{i}. {html.escape(name)}{mem}\n    {note}")
        txt.append(f"{i}. {name}{mem.replace('👥 ', '')}\n   {link or note}\n   id: {cid}")

    head = (f"🌍 <b>Bot ishlatilayotgan guruhlar: {len(items)}</b>\n"
            f"✅ havolasi bor: {len(items) - no_link - gone} · 🔒 havolasiz: {no_link} · ❌ chiqib ketgan: {gone}\n\n")
    try:
        await wait.delete()
    except Exception:
        swallow()
    chunk = head
    for ln in lines:
        if len(chunk) + len(ln) + 1 > 3800:
            await m.answer(chunk, disable_web_page_preview=True)
            chunk = ""
        chunk += ln + "\n"
    if chunk.strip():
        await m.answer(chunk, disable_web_page_preview=True)
    await m.answer_document(
        BufferedInputFile("\n\n".join(txt).encode("utf-8"), filename="guruhlar.txt"),
        caption="📄 To'liq ro'yxat (nusxalash uchun)",
    )
