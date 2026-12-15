"""🎉 Guruhni jonlantirish: avto-viktorina, tanga yomg'iri, so'z o'yini, duel, haftalik sarhisob, xizmatlar, eslatma."""
import asyncio, html, logging, random, re, time
from datetime import timedelta

import aiohttp
from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from errlog import swallow
from database import DB, add_coins, db, ensure_user, escrow_split, escrow_take
from game_addons import with_game_ad
from timeutils import now_tz
from utils import is_admin

router = Router()
DB.execute("CREATE TABLE IF NOT EXISTS jauto(chat_id INTEGER PRIMARY KEY, hours INTEGER, quiz_at REAL, rain_at REAL, rain INTEGER DEFAULT 1, n INTEGER DEFAULT 0, poll_day TEXT, week TEXT)")
DB.execute("CREATE TABLE IF NOT EXISTS jwin(chat_id INTEGER, user_id INTEGER, name TEXT, wins INTEGER, PRIMARY KEY(chat_id,user_id))")
DB.execute("CREATE TABLE IF NOT EXISTS jremind(id INTEGER PRIMARY KEY, chat_id INTEGER, user_id INTEGER, at REAL, text TEXT)")
DB.commit()

rains, words, duels = {}, {}, {}
WORDS = "kitob daryo maktab quyosh yulduz bahor shahar dengiz samolyot telefon qovun tarvuz sher yo'lbars paxta kompyuter muzqaymoq kapalak chiroq sayohat".split()
POLLS = [("Qaysi birini tanlaysiz?", ["Dengiz", "Tog'"]), ("Bo'sh vaqtda nima qilasiz?", ["Kino", "Kitob", "O'yin", "Uyqu"]),
         ("Qaysi fasl yaxshi?", ["Bahor", "Yoz", "Kuz", "Qish"]), ("Choymi yoki qahva?", ["Choy", "Qahva"]),
         ("Qaysi kuch kerak bo'lardi?", ["Uchish", "Ko'rinmaslik", "Fikr o'qish"])]


def win(chat_id, user, coins=0):
    ensure_user(chat_id, user)
    if coins:
        add_coins(chat_id, user.id, coins)
    db("INSERT INTO jwin VALUES(?,?,?,1) ON CONFLICT(chat_id,user_id) DO UPDATE SET wins=wins+1, name=excluded.name",
       (chat_id, user.id, user.full_name))


def rain_time():
    return time.time() + random.randint(5, 9) * 3600


@router.message(Command("avto"))
async def cmd_auto(m: Message, command: CommandObject, bot: Bot):
    if m.chat.type == "private" or not await is_admin(bot, m.chat.id, m.from_user.id):
        return await m.reply("Bu buyruq guruh adminlari uchun.")
    a = (command.args or "").lower().split()
    c = m.chat.id
    if a and a[0] in ("2", "4", "6", "12"):
        h = int(a[0])
        db("INSERT INTO jauto(chat_id,hours,quiz_at,rain_at,week) VALUES(?,?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET hours=excluded.hours, quiz_at=excluded.quiz_at",
           (c, h, time.time() + h * 3600, rain_time(), ""))
        return await m.reply(f"✅ Yoqildi: har {h} soatda savol, kunda 1 so'rovnoma, tanga yomg'iri. Tunda (23:00–08:00) jim.")
    if a == ["off"]:
        db("DELETE FROM jauto WHERE chat_id=?", (c,))
        return await m.reply("⛔ Avto-xabarlar o'chirildi.")
    if len(a) == 2 and a[0] == "yomgir" and a[1] in ("on", "off"):
        db("UPDATE jauto SET rain=? WHERE chat_id=?", (int(a[1] == "on"), c))
        return await m.reply("✅ Saqlandi.")
    await m.reply("/avto 2|4|6|12 — yoqish\n/avto yomgir on|off\n/avto off — o'chirish")


async def send_rain(bot, chat_id):
    kb = InlineKeyboardBuilder()
    kb.button(text="🪙 Ilib olish!", callback_data="jr")
    sent = await bot.send_message(chat_id, "🌧 <b>TANGA YOMG'IRI!</b> Birinchi 3 kishiga 30 tangadan!", reply_markup=kb.as_markup())
    rains[(chat_id, sent.message_id)] = set()


@router.callback_query(F.data == "jr")
async def cb_rain(cb: CallbackQuery):
    key = (cb.message.chat.id, cb.message.message_id)
    got = rains.get(key)
    if got is None or len(got) >= 3:
        return await cb.answer("Kech qoldingiz 😅")
    if cb.from_user.id in got:
        return await cb.answer("Siz oldingiz.")
    got.add(cb.from_user.id)
    win(key[0], cb.from_user, 30)
    await cb.answer("+30 🪙", show_alert=True)
    if len(got) == 3:
        await cb.message.edit_text("🌧 Yomg'ir tugadi: 3 kishi 30 tangadan oldi.")


@router.message(Command("sozoyin"))
async def cmd_word(m: Message):
    if m.chat.type == "private":
        return await m.reply("Guruhda o'ynaladi.")
    old = words.get(m.chat.id)
    if old and time.time() - old[1] < 120:
        return await m.reply(f"Avval buni toping: <b>{old[2]}</b>")
    w = random.choice(WORDS)
    mix = w
    while mix == w:
        mix = "".join(random.sample(w, len(w)))
    words[m.chat.id] = (w, time.time(), mix.upper())
    await m.answer(f"🔤 So'zni toping: <b>{mix.upper()}</b>\n2 daqiqa, mukofot 10 🪙.")


def norm(t):
    return re.sub("[‘’ʻʼ`]", "'", (t or "").strip().lower())


def is_answer(m: Message):
    g = words.get(m.chat.id)
    return bool(g and m.from_user and time.time() - g[1] < 120 and norm(m.text) == g[0])


@router.message(is_answer)
async def on_word(m: Message):
    words.pop(m.chat.id, None)
    # kuniga mukofot cheklovi: coin "fermasi" bo'lmasin
    day = (m.chat.id, m.from_user.id, now_tz().date())
    paid[day] = paid.get(day, 0) + 1
    coins = 10 if paid[day] <= 10 else 0
    win(m.chat.id, m.from_user, coins)
    await m.reply(f"🎉 To'g'ri!" + (f" +{coins} 🪙" if coins else " (bugungi mukofot limiti tugadi)"))


paid = {}


@router.message(Command("duel"))
async def cmd_duel(m: Message, command: CommandObject, bot: Bot):
    to = m.reply_to_message.from_user if m.reply_to_message else None
    arg = (command.args or "").strip()
    bet = int(arg) if arg.isdecimal() else 0
    if m.chat.type == "private" or not to or to.is_bot or to.id == m.from_user.id or not 10 <= bet <= 500:
        return await m.reply("Raqibga javoban: /duel 50 (10–500 tanga)")
    ensure_user(m.chat.id, m.from_user)
    gid = f"duel{m.chat.id}_{m.message_id}"
    duels[gid] = {"chat": m.chat.id, "p": [m.from_user.id, to.id], "bet": bet, "state": "wait", "tried": set()}
    kb = InlineKeyboardBuilder()
    kb.button(text="⚔️ Qabul qilaman", callback_data=f"ja:{gid}")
    await m.answer(f"⚔️ {html.escape(m.from_user.full_name)} → {html.escape(to.full_name)}: duel, {bet} 🪙. Kim tez hisoblaydi?", reply_markup=kb.as_markup())
    # Chaqiruv qabul qilinmasa, yozuv xotirada abadiy qolmasligi uchun muddat qo'yamiz.
    duels[gid]["task"] = asyncio.create_task(duel_wait_timeout(bot, gid))


async def duel_wait_timeout(bot, gid):
    await asyncio.sleep(60)
    d = duels.get(gid)
    if not d or d["state"] != "wait":
        return
    duels.pop(gid, None)
    try:
        await bot.send_message(d["chat"], "⌛ Duel qabul qilinmadi. Chaqiruv bekor qilindi.")
    except Exception:
        swallow()


async def duel_timeout(bot, gid):
    await asyncio.sleep(30)
    d = duels.pop(gid, None)
    if d:
        escrow_split(gid, d["chat"], d["p"])  # teng qaytariladi
        await bot.send_message(d["chat"], with_game_ad("⌛ Duel durang, tangalar qaytarildi."))


@router.callback_query(F.data.startswith("ja:"))
async def cb_accept(cb: CallbackQuery, bot: Bot):
    gid = cb.data[3:]
    d = duels.get(gid)
    if not d or d["state"] != "wait" or cb.from_user.id != d["p"][1]:
        return await cb.answer("Bu duel siz uchun emas yoki eskirgan.", show_alert=True)
    ensure_user(d["chat"], cb.from_user)
    if not escrow_take(gid, d["chat"], d["p"][0], d["bet"]):
        return await cb.answer("Chaqiruvchida tanga yetmaydi.", show_alert=True)
    if not escrow_take(gid, d["chat"], d["p"][1], d["bet"]):
        escrow_split(gid, d["chat"], [d["p"][0]])
        return await cb.answer("Sizda tanga yetmaydi.", show_alert=True)
    a, b = random.randint(11, 49), random.randint(11, 49)
    d.update(state="play", right=a + b)
    opts = random.sample([a + b, a + b + 10, a + b - 10, a + b + 2], 4)
    kb = InlineKeyboardBuilder()
    for o in opts:
        kb.button(text=str(o), callback_data=f"jd:{gid}:{o}")
    kb.adjust(4)
    await cb.message.edit_text(f"⚔️ Tez javob bering: <b>{a} + {b} = ?</b>", reply_markup=kb.as_markup())
    if d.get("task"):
        d["task"].cancel()  # kutish taymeri endi kerak emas
    d["task"] = asyncio.create_task(duel_timeout(bot, gid))
    await cb.answer()


@router.callback_query(F.data.startswith("jd:"))
async def cb_duel(cb: CallbackQuery):
    _, gid, value = cb.data.split(":")
    d, uid = duels.get(gid), cb.from_user.id
    if not d or d["state"] != "play" or uid not in d["p"] or uid in d["tried"]:
        return await cb.answer("Mumkin emas.")
    d["tried"].add(uid)
    if int(value) != d["right"]:
        return await cb.answer("❌ Xato!", show_alert=True)
    duels.pop(gid)
    d["task"].cancel()
    escrow_split(gid, d["chat"], [uid])
    win(d["chat"], cb.from_user)
    await cb.message.edit_text(with_game_ad(f"🏆 {html.escape(cb.from_user.full_name)} yutdi: {d['bet'] * 2} 🪙"))
    await cb.answer()


async def get_json(url, **params):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
        async with s.get(url, params=params) as r:
            r.raise_for_status()
            return await r.json(content_type=None)


@router.message(Command("obhavo", "kurs", "namoz"))
async def cmd_info(m: Message, command: CommandObject):
    city = (command.args or "Toshkent").strip()[:40]
    name = command.command.lower()
    try:
        if name == "kurs":
            data = await get_json("https://cbu.uz/uz/arkhiv-kursov-valyut/json/")
            text = "💱 <b>Markaziy bank kursi</b>\n" + "\n".join(
                f"1 {x['Ccy']} = {x['Rate']} so'm ({x['Date']})" for x in data if x["Ccy"] in ("USD", "EUR", "RUB"))
        elif name == "namoz":
            t = (await get_json("https://api.aladhan.com/v1/timingsByCity", city=city, country="Uzbekistan", method=3))["data"]["timings"]
            text = f"🕌 <b>{html.escape(city)}</b> (taxminiy)\n" + "\n".join(
                f"{uz}: {t[k]}" for k, uz in (("Fajr", "Bomdod"), ("Sunrise", "Quyosh"), ("Dhuhr", "Peshin"), ("Asr", "Asr"), ("Maghrib", "Shom"), ("Isha", "Xufton")))
        else:
            p = (await get_json("https://geocoding-api.open-meteo.com/v1/search", name=city, count=1))["results"][0]
            w = (await get_json("https://api.open-meteo.com/v1/forecast", latitude=p["latitude"], longitude=p["longitude"],
                                current="temperature_2m,wind_speed_10m"))["current"]
            text = f"🌤 <b>{html.escape(p['name'])}</b>: {w['temperature_2m']}°C, shamol {w['wind_speed_10m']} km/soat"
    except Exception:
        logging.warning("Xizmat javob bermadi: %s", name, exc_info=True)
        text = "Ma'lumot olinmadi. Shahar nomini tekshiring yoki keyinroq urinib ko'ring."
    await m.reply(text)


@router.message(Command("eslatma"))
async def cmd_remind(m: Message, command: CommandObject):
    r = re.match(r"(?:(\d{1,2}):(\d{2})|(\d{1,4})m)\s+(.+)", command.args or "", re.S)
    now = now_tz()
    if not r or (r[1] and (int(r[1]) > 23 or int(r[2]) > 59)):
        return await m.reply("Masalan: /eslatma 20:00 O'yin bor\nyoki: /eslatma 30m Choy")
    if db("SELECT COUNT(*) c FROM jremind WHERE user_id=?", (m.from_user.id,)).fetchone()["c"] >= 5:
        return await m.reply("Eng ko'pi 5 ta eslatma.")
    if r[1]:
        at = now.replace(hour=int(r[1]), minute=int(r[2]), second=0)
        at += timedelta(days=at <= now)
    else:
        at = now + timedelta(minutes=int(r[3]))
    db("INSERT INTO jremind(chat_id,user_id,at,text) VALUES(?,?,?,?)", (m.chat.id, m.from_user.id, at.timestamp(), r[4][:200]))
    await m.reply(f"⏰ Eslataman: {at:%d.%m %H:%M}")


async def tick(bot: Bot):
    """Scheduler har daqiqada chaqiradi."""
    from handlers.games import send_quiz

    ts, now = time.time(), now_tz()
    for r in db("SELECT * FROM jremind WHERE at<=?", (ts,)).fetchall():
        db("DELETE FROM jremind WHERE id=?", (r["id"],))
        try:
            await bot.send_message(r["chat_id"], f'⏰ <a href="tg://user?id={r["user_id"]}">Eslatma</a>: {html.escape(r["text"])}')
        except Exception:
            logging.warning("Eslatma yuborilmadi", exc_info=True)
    if not 8 <= now.hour < 23:
        return
    for g in db("SELECT * FROM jauto").fetchall():
        c = g["chat_id"]
        try:
            if ts >= g["quiz_at"]:
                db("UPDATE jauto SET quiz_at=?, n=n+1 WHERE chat_id=?", (ts + g["hours"] * 3600, c))
                await send_quiz(bot, c, "kino" if g["n"] % 2 == 0 else "quiz")
            if g["rain"] and ts >= g["rain_at"]:
                db("UPDATE jauto SET rain_at=? WHERE chat_id=?", (rain_time(), c))
                await send_rain(bot, c)
            if now.hour >= 12 and g["poll_day"] != str(now.date()):
                db("UPDATE jauto SET poll_day=? WHERE chat_id=?", (str(now.date()), c))
                q, options = random.choice(POLLS)
                await bot.send_poll(c, question=q, options=options, is_anonymous=False)
            week = "%d-%d" % now.isocalendar()[:2]
            if now.weekday() == 6 and now.hour >= 20 and g["week"] != week:
                db("UPDATE jauto SET week=? WHERE chat_id=?", (week, c))
                top = db("SELECT name,wins FROM jwin WHERE chat_id=? ORDER BY wins DESC LIMIT 5", (c,)).fetchall()
                if top:
                    await bot.send_message(c, "📊 <b>Haftaning chaqqonlari</b>\n" + "\n".join(
                        f"{i}. {html.escape(x['name'])} — {x['wins']} g'alaba" for i, x in enumerate(top, 1)))
                    db("DELETE FROM jwin WHERE chat_id=?", (c,))
        except Exception:
            logging.warning("Avto-xabar xatosi: %s", c, exc_info=True)
