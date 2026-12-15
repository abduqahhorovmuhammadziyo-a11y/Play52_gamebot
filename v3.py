"""v3 mantiq (Telegramsiz, faqat baza): uylar jangi, mavsumlar, konkurs, lotereya, guruh do'koni,
turnir, taklif tizimi, tug'ilgan kunlar, filtrlar, tungi rejim, sinov va Pro daraja.

Bu modul aiogramni import qilmaydi — shuning uchun uni alohida sinash oson.
Coin yaratadigan har bir yangi mukofot kunlik limit (mint) bilan cheklanadi; qolganlari
(konkurs, lotereya, turnir, do'kon) odamlarning o'z coinlari hisobidan: iqtisodiyotni buzmaydi.
"""
import html
import json
import logging
import random
import re
import time
from collections import defaultdict, deque
from datetime import date, datetime, timedelta

import config
import eventlog
from database import DB, add_coins, db, take_coins
from extras import add_premium, fmt, group_until, is_group_premium
from timeutils import now_tz, today_str

SR = random.SystemRandom()  # g'oliblarni tanlashda: oldindan aytib bo'lmaydigan tasodif
MONTHS = [
    "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
    "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr",
]
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def now():
    return int(time.time())


def esc(s):
    return html.escape(s or "")


# ------------------------------------------------------------------ vaqt identifikatorlari
def week_id(d=None):
    d = d or now_tz().date()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def prev_week_id():
    return week_id(now_tz().date() - timedelta(days=7))


def month_id(d=None):
    d = d or now_tz().date()
    return f"{d.year}-{d.month:02d}"


def prev_month_id():
    first = now_tz().date().replace(day=1)
    return month_id(first - timedelta(days=1))


def month_name(mid):
    return MONTHS[int(mid.split("-")[1]) - 1]


def month_bounds(mid):
    y, m = map(int, mid.split("-"))
    start = date(y, m, 1)
    nxt = date(y + (m == 12), (m % 12) + 1, 1)
    return start.isoformat(), (nxt - timedelta(days=1)).isoformat()


def meta_get(key):
    r = db("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else None


def meta_set(key, value):
    db(
        "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )


# ------------------------------------------------------------------ coin yaratish limiti
def mint(chat_id, kind, amount):
    """Yangi coin yaratadigan mukofot uchun guruh bo'yicha kunlik limit. Ruxsat bo'lsa True va hisobga yozadi."""
    cap = config.MINT_DAILY_CAP.get(kind)
    if cap is None:
        return True
    day = today_str()
    r = db("SELECT amount FROM mint_log WHERE chat_id=? AND day=? AND kind=?", (chat_id, day, kind)).fetchone()
    used = r["amount"] if r else 0
    if used + amount > cap:
        return False
    db(
        "INSERT INTO mint_log(chat_id,day,kind,amount) VALUES(?,?,?,?) "
        "ON CONFLICT(chat_id,day,kind) DO UPDATE SET amount=amount+excluded.amount",
        (chat_id, day, kind, amount),
    )
    return True


# ------------------------------------------------------------------ Pro daraja va sinov
def pro_until(chat_id):
    r = db("SELECT until FROM pro_groups WHERE chat_id=?", (chat_id,)).fetchone()
    return r["until"] if r else 0


def is_group_pro(chat_id):
    return pro_until(chat_id) > now()


def add_pro(chat_id, days):
    if days <= 0:
        db("UPDATE pro_groups SET until=0 WHERE chat_id=?", (chat_id,))
        return 0
    until = max(now(), pro_until(chat_id)) + days * 86400
    db(
        "INSERT INTO pro_groups(chat_id,until) VALUES(?,?) ON CONFLICT(chat_id) DO UPDATE SET until=excluded.until",
        (chat_id, until),
    )
    return until


def trial_state(chat_id):
    """(mumkinmi, sabab). Har bir guruhga bir marta; guruhda kamida TRIAL_MIN_USERS faol odam bo'lishi kerak."""
    if db("SELECT 1 FROM trials WHERE chat_id=?", (chat_id,)).fetchone():
        return False, "Bu guruh sinov muddatidan allaqachon foydalangan."
    if is_group_premium(chat_id):
        return False, "Guruhda premium allaqachon faol."
    n = db("SELECT COUNT(*) c FROM users WHERE chat_id=?", (chat_id,)).fetchone()["c"]
    if n < config.TRIAL_MIN_USERS:
        return False, f"Sinov uchun guruhda kamida {config.TRIAL_MIN_USERS} ta faol a'zo bo'lishi kerak (hozir {n})."
    return True, ""


def start_trial(chat_id):
    from extras import add_group_premium

    db("INSERT OR IGNORE INTO trials(chat_id,ts) VALUES(?,?)", (chat_id, now()))
    return add_group_premium(chat_id, config.TRIAL_DAYS)


UPSELL = {
    "kunlikvaqt": "kunlik g'olibni siz xohlagan soatda e'lon qiladi (masalan 21:00)",
    "kunlikmatn": "kunlik g'olibga o'zingiz yozgan tabrik matnini chiqaradi",
    "salom": "yangi a'zo kelganda sizning salomlashuv matningiz chiqadi",
    "captcha": "yangi a'zolar robot emasligini tekshiradi, robotlar guruhga kira olmaydi",
    "savolqosh": "viktorinada guruhingizning o'z savollari chiqadi",
    "savollar": "guruhning o'z viktorina savollari ro'yxati",
    "savolochir": "guruhning o'z viktorina savollarini boshqarish",
    "hisobot": "haftalik/oylik faollik hisobotini chiroyli rasm qilib yuboradi",
    "tungi": "belgilangan soatlarda guruhni avtomatik yopadi va ochadi",
    "kartochka": "yangi a'zoga rasmli «Xush kelibsiz» kartochkasi (qoidalar va kanal tugmalari bilan) yuboradi",
    "qoidalar": "salomlashuvdagi «📜 Qoidalar» tugmasi uchun matn",
    "kanal": "salomlashuvdagi «📢 Kanal» tugmasi",
}


def upsell_text(chat_id, raw_text):
    """«Sotuv lahzasi»: admin premium buyrug'ini bosganda unga nima ochilishini qisqa ko'rsatadi."""
    cmd = (raw_text or "").split()[0].lstrip("/").split("@")[0].lower() if raw_text else ""
    what = UPSELL.get(cmd)
    lines = ["💎 <b>Guruh premiumi imkoniyati</b>"]
    if what:
        lines.append(f"Bu buyruq: {what}.")
    lines += [
        "Yana: captcha, o'z savollari, hisobot rasmi, tungi rejim, rasmli salom, reklamasiz.",
        f"Narxi: {config.PREMIUM_GROUP_STARS} ⭐ / 30 kun — /guruhpremium",
    ]
    ok, _ = trial_state(chat_id)
    if ok:
        lines.append(f"🎁 <b>{config.TRIAL_DAYS} kun bepul sinab ko'ring:</b> /sinov")
    return "\n".join(lines)


def pro_upsell_text(chat_id, feature):
    return (
        f"👑 <b>{feature}</b> — Pro daraja imkoniyati.\n"
        "Pro: turnir, lotereya, taklif tizimi, global reytingda ajralib turish + hamma premium imkoniyatlar.\n"
        f"Narxi: {config.PRO_GROUP_STARS} ⭐ / 30 kun — /guruhpro"
    )


# ------------------------------------------------------------------ UYLAR JANGI
def houses():
    from handlers.taxt import HOUSES

    return HOUSES


def user_house(uid):
    r = db("SELECT house FROM houses WHERE user_id=?", (uid,)).fetchone()
    return r["house"] if r and r["house"] in houses() else None


def house_add(chat_id, uid, pts):
    """Odamning uyiga ball qo'shadi (kunlik chegara bilan). Uyi yo'q bo'lsa 0."""
    h = user_house(uid)
    if not h or pts <= 0:
        return 0
    day = today_str()
    r = db("SELECT pts FROM house_user_day WHERE chat_id=? AND user_id=? AND day=?", (chat_id, uid, day)).fetchone()
    used = r["pts"] if r else 0
    allow = min(pts, config.HOUSE_DAILY_CAP - used)
    if allow <= 0:
        return 0
    DB.execute(
        "INSERT INTO house_user_day(chat_id,user_id,day,pts) VALUES(?,?,?,?) "
        "ON CONFLICT(chat_id,user_id,day) DO UPDATE SET pts=pts+excluded.pts",
        (chat_id, uid, day, allow),
    )
    DB.execute(
        "INSERT INTO house_points(chat_id,week,house,pts) VALUES(?,?,?,?) "
        "ON CONFLICT(chat_id,week,house) DO UPDATE SET pts=pts+excluded.pts",
        (chat_id, week_id(), h, allow),
    )
    DB.commit()
    return allow


def on_point(chat_id, uid):
    """Faollik bali berilganda chaqiriladi."""
    try:
        house_add(chat_id, uid, config.HOUSE_ACTIVITY_POINTS)
    except Exception:
        logging.exception("house_add xatosi")


def house_standings(chat_id, week=None):
    rows = db(
        "SELECT house, pts FROM house_points WHERE chat_id=? AND week=? AND pts>0 ORDER BY pts DESC",
        (chat_id, week or week_id()),
    ).fetchall()
    return [(r["house"], r["pts"]) for r in rows]


_cache = {}


def _cached(key, ttl, fn):
    t = time.time()
    hit = _cache.get(key)
    if hit and t - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (t, val)
    if len(_cache) > 5000:
        _cache.clear()
    return val


def house_champion(chat_id):
    """Joriy hafta davomida «Hafta uyi» — o'tgan haftaning g'olibi."""

    def q():
        r = db("SELECT house FROM house_champs WHERE chat_id=? AND week=?", (chat_id, prev_week_id())).fetchone()
        return r["house"] if r else None

    return _cached(("hc", chat_id, prev_week_id()), 60, q)


def house_bonus(chat_id, uid, n):
    """Hafta uyi a'zolariga kunlik bonus +HOUSE_BONUS_PCT%."""
    if n and house_champion(chat_id) and user_house(uid) == house_champion(chat_id):
        return n * (100 + config.HOUSE_BONUS_PCT) // 100
    return n


def season_medal(chat_id, uid):
    def q():
        r = db(
            "SELECT place FROM season_winners WHERE chat_id=? AND season=? AND user_id=?",
            (chat_id, prev_month_id(), uid),
        ).fetchone()
        return r["place"] if r else 0

    return _cached(("sm", chat_id, uid, prev_month_id()), 120, q)


def badges(chat_id, uid):
    """Ism oldidagi belgilar: «🥇 Dekabr chempioni» (butun keyingi oy) va «🏰🐺» (Hafta uyi)."""
    out = ""
    place = season_medal(chat_id, uid)
    if place:
        out += f"{MEDALS[place]} {month_name(prev_month_id())} chempioni "
    champ = house_champion(chat_id)
    if champ and user_house(uid) == champ:
        out += f"🏰{houses()[champ][0]} "
    return out


def on_game_result(chat_id, kind, players, winners):
    """extras.record_result chaqiradi: uylar jangi va turnir uchun."""
    for w in winners:
        if w:
            house_add(chat_id, w, config.HOUSE_WIN_POINTS)
    tourn_win(chat_id, winners)


def houses_text(chat_id):
    st = house_standings(chat_id)
    H = houses()
    lines = ["🏰 <b>Uylar jangi</b> — bu haftaning hisobi\n"]
    if not st:
        lines.append("Hali ball yo'q. /uy bilan uyingizni tanlang, yozing va o'ynang — ball uyingizga qo'shiladi!")
    else:
        top = st[0][1]
        for i, (h, pts) in enumerate(st, 1):
            bar = "█" * max(1, round(10 * pts / top))
            lines.append(f"{MEDALS.get(i, f'{i}.')} {H[h][0]} <b>{H[h][1]}</b> — {fmt(pts)}  <code>{bar}</code>")
    champ = house_champion(chat_id)
    if champ:
        lines.append(f"\n👑 Hafta uyi: {H[champ][0]} <b>{H[champ][1]}</b> (a'zolariga bonus +{config.HOUSE_BONUS_PCT}%)")
    lines.append(
        f"\nBall: faol xabar +{config.HOUSE_ACTIVITY_POINTS}, o'yinda g'alaba +{config.HOUSE_WIN_POINTS}, "
        f"viktorina +{config.HOUSE_QUIZ_POINTS}. Hafta yakshanba kuni yakunlanadi."
    )
    return "\n".join(lines)


def settle_houses(chat_id):
    """O'tgan hafta g'olib uyini aniqlaydi. Matn qaytaradi (e'lon qilish kerak bo'lsa) yoki None."""
    prev = prev_week_id()
    if prev < (meta_get("v3_base_week") or ""):
        return None
    key = f"hs:{chat_id}"
    if meta_get(key) == prev:
        return None
    meta_set(key, prev)
    st = house_standings(chat_id, prev)
    if not st or sum(p for _, p in st) < config.HOUSE_MIN_POINTS:
        return None
    h, pts = st[0]
    db("INSERT OR REPLACE INTO house_champs(chat_id,week,house,pts) VALUES(?,?,?,?)", (chat_id, prev, h, pts))
    _cache.clear()
    H = houses()
    lines = ["🏰 <b>HAFTA UYI!</b>\n", f"👑 {H[h][0]} <b>{H[h][1]}</b> — {fmt(pts)} ball"]
    for i, (hh, p) in enumerate(st[1:4], 2):
        lines.append(f"{MEDALS.get(i, '')} {H[hh][0]} {H[hh][1]} — {fmt(p)}")
    lines.append(
        f"\nButun hafta shu uy a'zolari ismi yonida {H[h][0]} belgisi turadi va kunlik bonusi +{config.HOUSE_BONUS_PCT}%. "
        "Yangi hafta boshlandi — /uylar"
    )
    return "\n".join(lines)


# ------------------------------------------------------------------ MAVSUMLAR
def settle_season(chat_id):
    """O'tgan oyning TOP-3 ini aniqlaydi, mukofot beradi va e'lon matnini qaytaradi."""
    prev = prev_month_id()
    if prev < (meta_get("v3_base_month") or ""):
        return None
    key = f"ss:{chat_id}"
    if meta_get(key) == prev:
        return None
    meta_set(key, prev)
    s, e = month_bounds(prev)
    rows = db(
        "SELECT a.user_id, u.name, SUM(a.points) p FROM activity a "
        "JOIN users u ON u.chat_id=a.chat_id AND u.user_id=a.user_id "
        "WHERE a.chat_id=? AND a.day BETWEEN ? AND ? GROUP BY a.user_id HAVING p>0 ORDER BY p DESC LIMIT 3",
        (chat_id, s, e),
    ).fetchall()
    if not rows:
        return None
    lines = [f"🏆 <b>{month_name(prev).upper()} MAVSUMI YAKUNLANDI!</b>\n"]
    for i, r in enumerate(rows, 1):
        db(
            "INSERT OR REPLACE INTO season_winners(chat_id,season,place,user_id,name,points) VALUES(?,?,?,?,?,?)",
            (chat_id, prev, i, r["user_id"], r["name"], r["p"]),
        )
        prize = config.SEASON_PRIZES[i - 1] if i <= len(config.SEASON_PRIZES) else 0
        got = ""
        if prize and mint(chat_id, "season", prize):
            add_coins(chat_id, r["user_id"], prize)
            got = f" (+{prize} 🪙)"
        lines.append(f"{MEDALS[i]} <a href=\"tg://user?id={r['user_id']}\">{esc(r['name'])}</a> — {fmt(r['p'])} ball{got}")
    lines.append(
        f"\nUlarning ismi yonida butun {month_name(month_id()).lower()} oyi davomida "
        f"«{MEDALS[1]} {month_name(prev)} chempioni» unvoni turadi. Shon-shuhrat zali: /shon"
    )
    _cache.clear()
    return "\n".join(lines)


def hall_text(chat_id):
    rows = db(
        "SELECT season, place, name, points FROM season_winners WHERE chat_id=? "
        "ORDER BY season DESC, place LIMIT 36",
        (chat_id,),
    ).fetchall()
    if not rows:
        return "🏛 <b>Shon-shuhrat zali</b>\n\nHali mavsum yakunlanmagan. Har oyning TOP-3 si shu yerda abadiy qoladi!"
    out, cur = ["🏛 <b>Shon-shuhrat zali</b>"], None
    for r in rows:
        if r["season"] != cur:
            cur = r["season"]
            out.append(f"\n📅 <b>{month_name(cur)} {cur[:4]}</b>")
        out.append(f"{MEDALS[r['place']]} {esc(r['name'])} — {fmt(r['points'])}")
    champs = db(
        "SELECT week, house FROM house_champs WHERE chat_id=? ORDER BY week DESC LIMIT 5", (chat_id,)
    ).fetchall()
    if champs:
        H = houses()
        out.append("\n🏰 <b>So'nggi Hafta uylari</b>")
        out += [f"{c['week']}: {H[c['house']][0]} {H[c['house']][1]}" for c in champs if c["house"] in H]
    return "\n".join(out)


# ------------------------------------------------------------------ KONKURS
def parse_prize(rest):
    """'500' -> (coin 500, '500 🪙'); matn -> (0, matn)."""
    rest = (rest or "").strip()
    m = re.fullmatch(r"(\d{1,6})\s*(?:coin|coins|🪙|tanga)?", rest, re.I)
    if m:
        c = int(m.group(1))
        return c, f"{c} 🪙"
    return 0, rest


def contest_open(chat_id):
    return db("SELECT * FROM contests WHERE chat_id=? AND status='open' ORDER BY id DESC LIMIT 1", (chat_id,)).fetchone()


def contest_create(chat_id, host, host_name, prize, coins, winners, ends):
    """Konkurs yaratadi. Coin sovg'a bo'lsa, boshlovchining coinidan olinadi. Yetmasa None."""
    if coins and not take_coins(chat_id, host, coins):
        return None
    cid = db(
        "INSERT INTO contests(chat_id,host,host_name,prize,coins,winners,ends) VALUES(?,?,?,?,?,?,?)",
        (chat_id, host, host_name, prize, coins, winners, ends),
    ).lastrowid
    eventlog.log("contest", chat_id, 0, ref=f"contest:{cid}")  # 📊 tadbirlar jurnali
    return cid


def contest_get(cid):
    return db("SELECT * FROM contests WHERE id=?", (cid,)).fetchone()


def contest_count(cid):
    return db("SELECT COUNT(*) c FROM contest_entries WHERE contest_id=?", (cid,)).fetchone()["c"]


def contest_join(cid, uid, name):
    c = contest_get(cid)
    if not c or c["status"] != "open" or c["ends"] <= now():
        return "closed"
    cur = db("INSERT OR IGNORE INTO contest_entries(contest_id,user_id,name) VALUES(?,?,?)", (cid, uid, name))
    return "ok" if cur.rowcount else "dup"


def contest_finish(cid):
    """Konkursni yakunlaydi. (konkurs, [(uid, ism, olingan_coin)]) qaytaradi; allaqachon yakunlangan bo'lsa None."""
    cur = db("UPDATE contests SET status='done' WHERE id=? AND status='open'", (cid,))
    if cur.rowcount == 0:
        return None
    c = contest_get(cid)
    entries = db("SELECT user_id, name FROM contest_entries WHERE contest_id=?", (cid,)).fetchall()
    eventlog.log("contest", c["chat_id"], len(entries), ref=f"contest:{cid}")
    if not entries:
        if c["coins"]:
            add_coins(c["chat_id"], c["host"], c["coins"])  # ishtirokchi yo'q: coin qaytadi
        return c, []
    picked = SR.sample(list(entries), min(c["winners"], len(entries)))
    out = []
    per, rem = divmod(c["coins"], len(picked)) if c["coins"] else (0, 0)
    try:
        days = int(c["premium_days"] or 0)
    except (IndexError, KeyError):
        days = 0
    premium_ok = bool(days) and mint(c["chat_id"], "weekly_premium", days * len(picked))
    for i, w in enumerate(picked):
        got = per + (1 if i < rem else 0)
        if got:
            add_coins(c["chat_id"], w["user_id"], got)
        if premium_ok:
            add_premium(w["user_id"], days)  # 🗓 yakshanba konkursi: 💎 kunlar avtomatik beriladi
        out.append((w["user_id"], w["name"], got))
    return c, out


def contest_cancel(cid):
    cur = db("UPDATE contests SET status='cancelled' WHERE id=? AND status='open'", (cid,))
    if cur.rowcount == 0:
        return False
    c = contest_get(cid)
    if c["coins"]:
        add_coins(c["chat_id"], c["host"], c["coins"])
    return True


def contests_due():
    return db("SELECT * FROM contests WHERE status='open' AND ends<=?", (now(),)).fetchall()


# ------------------------------------------------------------------ LOTEREYA
def lottery_open(chat_id):
    return db("SELECT * FROM lotteries WHERE chat_id=? AND status='open' ORDER BY id DESC LIMIT 1", (chat_id,)).fetchone()


def lottery_get(lid):
    return db("SELECT * FROM lotteries WHERE id=?", (lid,)).fetchone()


def lottery_create(chat_id, host, price, ends):
    lid = db("INSERT INTO lotteries(chat_id,host,price,ends) VALUES(?,?,?,?)", (chat_id, host, price, ends)).lastrowid
    eventlog.log("lottery", chat_id, 0, ref=f"lottery:{lid}")  # 📊 tadbirlar jurnali
    return lid


def lottery_stats(lid):
    r = db(
        "SELECT COALESCE(SUM(cnt),0) t, COUNT(*) p FROM lottery_tickets WHERE lottery_id=?", (lid,)
    ).fetchone()
    price = lottery_get(lid)["price"]
    return r["t"], r["p"], r["t"] * price


def lottery_mine(lid, uid):
    r = db("SELECT cnt FROM lottery_tickets WHERE lottery_id=? AND user_id=?", (lid, uid)).fetchone()
    return r["cnt"] if r else 0


def lottery_buy(lid, uid, name, n):
    """(holat, matn). holat: ok / closed / limit / coin."""
    lot = lottery_get(lid)
    if not lot or lot["status"] != "open" or lot["ends"] <= now():
        return "closed", "Lotereya yakunlangan."
    have = lottery_mine(lid, uid)
    n = min(n, config.LOTTERY_MAX_TICKETS - have)
    if n <= 0:
        return "limit", f"Bir odam eng ko'pi bilan {config.LOTTERY_MAX_TICKETS} ta chipta oladi."
    if not take_coins(lot["chat_id"], uid, lot["price"] * n):
        return "coin", f"Coin yetarli emas: {n} ta chipta = {fmt(lot['price'] * n)} 🪙."
    db(
        "INSERT INTO lottery_tickets(lottery_id,user_id,name,cnt) VALUES(?,?,?,?) "
        "ON CONFLICT(lottery_id,user_id) DO UPDATE SET cnt=cnt+excluded.cnt, name=excluded.name",
        (lid, uid, name, n),
    )
    return "ok", f"🎟 {n} ta chipta olindi (sizda jami {have + n})."


def lottery_finish(lid):
    """Yakunlaydi. (lotereya, g'olib(uid,ism)|None, sovrin, jami, komissiya) qaytaradi. Allaqachon bo'lsa None."""
    cur = db("UPDATE lotteries SET status='done' WHERE id=? AND status='open'", (lid,))
    if cur.rowcount == 0:
        return None
    lot = lottery_get(lid)
    rows = db("SELECT user_id, name, cnt FROM lottery_tickets WHERE lottery_id=?", (lid,)).fetchall()
    eventlog.log("lottery", lot["chat_id"], len(rows), ref=f"lottery:{lid}")
    pool = sum(r["cnt"] for r in rows) * lot["price"]
    if len(rows) < 2:  # kamida 2 ishtirokchi kerak, aks holda hamma coin qaytadi
        for r in rows:
            add_coins(lot["chat_id"], r["user_id"], r["cnt"] * lot["price"])
        return lot, None, 0, pool, 0
    fee = pool * config.LOTTERY_FEE_PCT // 100  # komissiya yo'qoladi: coin sarflanadi, iqtisodiyot sog'lom
    prize = pool - fee
    tickets = [r for r in rows for _ in range(r["cnt"])]
    w = SR.choice(tickets)
    add_coins(lot["chat_id"], w["user_id"], prize)
    return lot, (w["user_id"], w["name"]), prize, pool, fee


def lotteries_due():
    return db("SELECT * FROM lotteries WHERE status='open' AND ends<=?", (now(),)).fetchall()


# ------------------------------------------------------------------ GURUH DO'KONI
def shop_limit(chat_id):
    return config.SHOP_PREMIUM_ITEMS if is_group_premium(chat_id) else config.SHOP_FREE_ITEMS


def shop_items(chat_id):
    return db("SELECT * FROM shop_items WHERE chat_id=? ORDER BY id", (chat_id,)).fetchall()


def clean_item_name(raw, kind):
    name = re.sub(r"\s+", " ", (raw or "").strip())
    if not name:
        return None, "Nomi bo'sh."
    if kind == "unvon":
        if len(name) > 14 or any(c in name for c in "<>&\"'\\`{}[]|#/@"):
            return None, "Unvon 14 belgigacha va maxsus belgilarsiz bo'lsin (masalan: 🌟 Yulduz)."
    elif len(name) > 60:
        return None, "Nomi 60 belgidan oshmasin."
    return name, ""


def shop_add(chat_id, kind, price, name, descr, creator):
    if len(shop_items(chat_id)) >= shop_limit(chat_id):
        return None
    return db(
        "INSERT INTO shop_items(chat_id,kind,price,name,descr,creator) VALUES(?,?,?,?,?,?)",
        (chat_id, kind, price, name, descr[:120], creator),
    ).lastrowid


def shop_del(chat_id, item_id):
    return db("DELETE FROM shop_items WHERE chat_id=? AND id=?", (chat_id, item_id)).rowcount > 0


def shop_buy(chat_id, item_id, uid, uname):
    """(holat, matn, buyurtma_id). unvon — darrov beriladi; xizmat — admin bajarishi kerak (coin shu paytgacha ushlab turiladi)."""
    it = db("SELECT * FROM shop_items WHERE chat_id=? AND id=?", (chat_id, item_id)).fetchone()
    if not it:
        return "none", "Mahsulot topilmadi.", 0
    if not take_coins(chat_id, uid, it["price"]):
        return "coin", f"Coin yetarli emas. Narxi: {fmt(it['price'])} 🪙.", 0
    if it["kind"] == "unvon":
        db("UPDATE users SET title=? WHERE chat_id=? AND user_id=?", (it["name"], chat_id, uid))
        return "ok", f"✅ Siz «{it['name']}» unvonini oldingiz!", 0
    oid = db(
        "INSERT INTO shop_orders(chat_id,item_id,user_id,user_name,price,item_name,ts) VALUES(?,?,?,?,?,?,?)",
        (chat_id, item_id, uid, uname, it["price"], it["name"], now()),
    ).lastrowid
    return "order", "✅ Buyurtma qabul qilindi. Admin bajargach xabar beriladi (bajarilmasa coin qaytariladi).", oid


def shop_order(oid):
    return db("SELECT * FROM shop_orders WHERE id=?", (oid,)).fetchone()


def shop_order_done(oid):
    return db("UPDATE shop_orders SET status='done' WHERE id=? AND status='pending'", (oid,)).rowcount > 0


def shop_order_refund(oid):
    cur = db("UPDATE shop_orders SET status='refunded' WHERE id=? AND status='pending'", (oid,))
    if cur.rowcount == 0:
        return False
    o = shop_order(oid)
    add_coins(o["chat_id"], o["user_id"], o["price"])
    return True


def shop_stale_orders():
    return db(
        "SELECT * FROM shop_orders WHERE status='pending' AND ts<?", (now() - config.SHOP_REFUND_HOURS * 3600,)
    ).fetchall()


# ------------------------------------------------------------------ HAFTALIK TURNIR (Pro)
def tourn_cfg(chat_id):
    r = db("SELECT fee, enabled FROM tourn_cfg WHERE chat_id=?", (chat_id,)).fetchone()
    return (r["fee"], bool(r["enabled"])) if r else (0, False)


def tourn_set(chat_id, fee, enabled):
    db(
        "INSERT INTO tourn_cfg(chat_id,fee,enabled) VALUES(?,?,?) "
        "ON CONFLICT(chat_id) DO UPDATE SET fee=excluded.fee, enabled=excluded.enabled",
        (chat_id, fee, 1 if enabled else 0),
    )


def tourn_join(chat_id, uid, name):
    fee, on = tourn_cfg(chat_id)
    if not on:
        return "off", "Bu guruhda turnir yoqilmagan."
    wk = week_id()
    if db("SELECT 1 FROM tourn_entry WHERE chat_id=? AND week=? AND user_id=?", (chat_id, wk, uid)).fetchone():
        return "dup", "Siz bu haftaning turniriga allaqachon yozilgansiz."
    if not take_coins(chat_id, uid, fee):
        return "coin", f"Coin yetarli emas. Kirish: {fmt(fee)} 🪙."
    db("INSERT INTO tourn_entry(chat_id,week,user_id,name,fee) VALUES(?,?,?,?,?)", (chat_id, wk, uid, name, fee))
    return "ok", f"✅ Turnirga yozildingiz! O'yinlarda g'alaba qiling (+{config.TOURN_WIN_POINTS} ball)."


def tourn_win(chat_id, winners):
    wk, day = week_id(), today_str()
    for w in winners:
        if not w or not db(
            "SELECT 1 FROM tourn_entry WHERE chat_id=? AND week=? AND user_id=?", (chat_id, wk, w)
        ).fetchone():
            continue
        r = db("SELECT cnt FROM tourn_day WHERE chat_id=? AND user_id=? AND day=?", (chat_id, w, day)).fetchone()
        if r and r["cnt"] >= config.TOURN_DAILY_WIN_CAP:  # bir odam kuniga eng ko'pi bilan shuncha g'alaba hisoblanadi
            continue
        DB.execute(
            "INSERT INTO tourn_day(chat_id,user_id,day,cnt) VALUES(?,?,?,1) "
            "ON CONFLICT(chat_id,user_id,day) DO UPDATE SET cnt=cnt+1",
            (chat_id, w, day),
        )
        DB.execute(
            "UPDATE tourn_entry SET pts=pts+? WHERE chat_id=? AND week=? AND user_id=?",
            (config.TOURN_WIN_POINTS, chat_id, wk, w),
        )
        DB.commit()


def tourn_board(chat_id, week=None, limit=10):
    return db(
        "SELECT user_id, name, pts FROM tourn_entry WHERE chat_id=? AND week=? ORDER BY pts DESC, user_id LIMIT ?",
        (chat_id, week or week_id(), limit),
    ).fetchall()


def tourn_text(chat_id):
    fee, on = tourn_cfg(chat_id)
    if not on:
        return "🥊 Bu guruhda haftalik turnir yoqilmagan. (Admin: /turnir on KIRISH_NARXI — 👑 Pro)"
    wk = week_id()
    entries = db("SELECT COUNT(*) c, COALESCE(SUM(fee),0) s FROM tourn_entry WHERE chat_id=? AND week=?", (chat_id, wk)).fetchone()
    pool = entries["s"] * (100 - config.TOURN_FEE_PCT) // 100
    lines = [
        "🥊 <b>Haftalik turnir</b>",
        f"💰 Kirish: <b>{fmt(fee)}</b> 🪙 • Ishtirokchilar: <b>{entries['c']}</b>",
        f"🏆 Mukofot fondi: <b>{fmt(pool)}</b> 🪙 (TOP-3 bo'lishadi)",
        f"O'yin turlari: X-O, tosh-qaychi-qog'oz, mafia, Taxtlar. G'alaba = +{config.TOURN_WIN_POINTS} ball. Yakshanba kuni yakunlanadi.\n",
    ]
    for i, r in enumerate(tourn_board(chat_id), 1):
        lines.append(f"{MEDALS.get(i, f'{i}.')} {esc(r['name'])} — {r['pts']}")
    if not entries["c"]:
        lines.append("Hali hech kim yozilmagan. Birinchi bo'ling! 👇")
    return "\n".join(lines)


def settle_tourn(chat_id):
    """O'tgan hafta turnirini yakunlaydi. E'lon matni yoki None."""
    prev = prev_week_id()
    if prev < (meta_get("v3_base_week") or ""):
        return None
    key = f"ts:{chat_id}"
    if meta_get(key) == prev:
        return None
    meta_set(key, prev)
    rows = db("SELECT * FROM tourn_entry WHERE chat_id=? AND week=? ORDER BY pts DESC, user_id", (chat_id, prev)).fetchall()
    if not rows:
        return None
    ranked = [r for r in rows if r["pts"] > 0][:3]
    if len(rows) < config.TOURN_MIN_PLAYERS or not ranked:
        for r in rows:
            add_coins(chat_id, r["user_id"], r["fee"])
        return (
            f"🥊 <b>Turnir bekor bo'ldi</b>: ishtirokchilar yoki g'oliblar yetarli emas "
            f"(kamida {config.TOURN_MIN_PLAYERS} kishi va bitta g'alaba kerak). Kirish to'lovlari qaytarildi."
        )
    pool = sum(r["fee"] for r in rows)
    prize = pool * (100 - config.TOURN_FEE_PCT) // 100
    shares = {1: [100], 2: [60, 40], 3: [50, 30, 20]}[len(ranked)]
    lines = ["🥊 <b>TURNIR YAKUNLANDI!</b>\n"]
    paid = 0
    for i, (r, sh) in enumerate(zip(ranked, shares), 1):
        got = prize * sh // 100
        paid += got
        add_coins(chat_id, r["user_id"], got)
        lines.append(f"{MEDALS[i]} <a href=\"tg://user?id={r['user_id']}\">{esc(r['name'])}</a> — {r['pts']} ball • +{fmt(got)} 🪙")
    lines.append(f"\nFond: {fmt(pool)} 🪙, komissiya {config.TOURN_FEE_PCT}%. Yangi turnirga yozilish: /turnir")
    return "\n".join(lines)


# ------------------------------------------------------------------ TAKLIF TIZIMI (Pro)
def ref_link(chat_id, uid):
    r = db("SELECT link FROM ref_links WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone()
    return r["link"] if r else None


def ref_save_link(chat_id, uid, link):
    db("INSERT OR REPLACE INTO ref_links(chat_id,user_id,link) VALUES(?,?,?)", (chat_id, uid, link))


def ref_register(chat_id, link, invitee):
    """Havola orqali kirgan odamni yozadi. Soxta akkauntdan himoya: o'ziga taklif yo'q, bir odam bir marta,
    guruhda avval bo'lgan odam hisoblanmaydi."""
    r = db("SELECT user_id FROM ref_links WHERE chat_id=? AND link=?", (chat_id, link)).fetchone()
    if not r:
        return False
    inviter = r["user_id"]
    if inviter == invitee:
        return False
    if db("SELECT 1 FROM activity WHERE chat_id=? AND user_id=?", (chat_id, invitee)).fetchone():
        return False  # guruhda avval yozgan (ya'ni yangi emas)
    cur = db(
        "INSERT OR IGNORE INTO referrals(chat_id,invitee,inviter,ts) VALUES(?,?,?,?)", (chat_id, invitee, inviter, now())
    )
    return cur.rowcount > 0


def ref_process():
    """Taklif qilingan odam REF_POINTS ball to'plagach, taklif qiluvchiga coin beradi.
    [(chat_id, inviter, invitee, coin)] qaytaradi (e'lon uchun)."""
    out = []
    old = now() - config.REF_EXPIRE_DAYS * 86400
    db("UPDATE referrals SET rewarded=2 WHERE rewarded=0 AND ts<?", (old,))  # muddati o'tdi
    rows = db("SELECT * FROM referrals WHERE rewarded=0 ORDER BY ts LIMIT 300").fetchall()
    for r in rows:
        pts = db(
            "SELECT COALESCE(SUM(points),0) s FROM activity WHERE chat_id=? AND user_id=?", (r["chat_id"], r["invitee"])
        ).fetchone()["s"]
        if pts < config.REF_POINTS:
            continue
        # bir taklif qiluvchi kuniga eng ko'pi bilan REF_DAILY_CAP ta mukofot oladi
        got_today = db(
            "SELECT COALESCE(amount,0) a FROM mint_log WHERE chat_id=? AND day=? AND kind=?",
            (r["chat_id"], today_str(), f"ref:{r['inviter']}"),
        ).fetchone()
        if got_today and got_today["a"] >= config.REF_DAILY_CAP:
            continue  # ertaga beriladi
        if not mint(r["chat_id"], "referral", config.REF_REWARD):
            continue  # guruhning kunlik limiti tugadi: ertaga
        db(
            "INSERT INTO mint_log(chat_id,day,kind,amount) VALUES(?,?,?,1) "
            "ON CONFLICT(chat_id,day,kind) DO UPDATE SET amount=amount+1",
            (r["chat_id"], today_str(), f"ref:{r['inviter']}"),
        )
        db("UPDATE referrals SET rewarded=1 WHERE chat_id=? AND invitee=?", (r["chat_id"], r["invitee"]))
        add_coins(r["chat_id"], r["inviter"], config.REF_REWARD)
        out.append((r["chat_id"], r["inviter"], r["invitee"], config.REF_REWARD))
    return out


def ref_stats(chat_id, uid):
    r = db(
        "SELECT SUM(CASE WHEN rewarded=1 THEN 1 ELSE 0 END) ok, SUM(CASE WHEN rewarded=0 THEN 1 ELSE 0 END) wait "
        "FROM referrals WHERE chat_id=? AND inviter=?",
        (chat_id, uid),
    ).fetchone()
    return (r["ok"] or 0), (r["wait"] or 0)


def ref_top(chat_id, limit=10):
    return db(
        "SELECT r.inviter, u.name, COUNT(*) c FROM referrals r "
        "LEFT JOIN users u ON u.chat_id=r.chat_id AND u.user_id=r.inviter "
        "WHERE r.chat_id=? AND r.rewarded=1 GROUP BY r.inviter ORDER BY c DESC LIMIT ?",
        (chat_id, limit),
    ).fetchall()


# ------------------------------------------------------------------ GLOBAL REYTING
def global_top(limit=10):
    since = (now_tz().date() - timedelta(days=6)).isoformat()
    rows = db(
        "SELECT g.chat_id, g.title, SUM(a.points) p FROM groups g JOIN activity a ON a.chat_id=g.chat_id "
        "WHERE g.global_on=1 AND a.day>=? GROUP BY g.chat_id HAVING p>0 ORDER BY p DESC LIMIT ?",
        (since, limit),
    ).fetchall()
    out = []
    for r in rows:
        tag = "👑 " if is_group_pro(r["chat_id"]) else ("💎 " if is_group_premium(r["chat_id"]) else "")
        out.append((tag, r["title"] or "Guruh", r["p"], r["chat_id"]))
    return out


def global_text(chat_id=None):
    rows = global_top()
    if not rows:
        return "🌍 <b>Eng faol guruhlar</b>\n\nHali hech bir guruh qo'shilmagan. Guruh admini: /globalreyting on"
    lines = ["🌍 <b>Eng faol guruhlar</b> (oxirgi 7 kun)\n"]
    for i, (tag, title, pts, cid) in enumerate(rows, 1):
        me = " ← siz" if cid == chat_id else ""
        lines.append(f"{MEDALS.get(i, f'{i}.')} {tag}{esc(title)} — {fmt(pts)}{me}")
    lines.append("\n👑 Pro • 💎 Premium guruhlar. Qo'shilish: guruh admini /globalreyting on")
    return "\n".join(lines)


# ------------------------------------------------------------------ TUG'ILGAN KUNLAR
def bday_parse(raw):
    m = re.fullmatch(r"\s*(\d{1,2})[./-](\d{1,2})(?:[./-]\d{2,4})?\s*", raw or "")
    if not m:
        return None
    d, mo = int(m.group(1)), int(m.group(2))
    try:
        date(2000, mo, d)  # 2000 — kabisa yil (29-fevralga ham ruxsat)
    except ValueError:
        return None
    return d, mo


def bday_set(uid, d, mo):
    db(
        "INSERT INTO birthdays(user_id,day,month) VALUES(?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET day=excluded.day, month=excluded.month",
        (uid, d, mo),
    )


def bday_clear(uid):
    return db("DELETE FROM birthdays WHERE user_id=?", (uid,)).rowcount > 0


def bday_get(uid):
    r = db("SELECT day, month FROM birthdays WHERE user_id=?", (uid,)).fetchone()
    return (r["day"], r["month"]) if r else None


def bdays_today():
    """[(chat_id, user_id, name)] — bugun tug'ilgan kuni bo'lgan va shu yil hali tabriklanmaganlar."""
    n = now_tz().date()
    cond, args = "(b.day=? AND b.month=?)", [n.day, n.month]
    if (n.day, n.month) == (28, 2) and not _leap(n.year):  # kabisa bo'lmagan yilda 29-fevralliklar 28-fevralda
        cond += " OR (b.day=29 AND b.month=2)"
    rows = db(
        "SELECT u.chat_id, u.user_id, u.name FROM users u JOIN birthdays b ON b.user_id=u.user_id WHERE " + cond,
        args,
    ).fetchall()
    return [r for r in rows if meta_get(f"bd:{r['chat_id']}:{r['user_id']}") != str(n.year)]


def _leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def bday_mark(chat_id, uid):
    meta_set(f"bd:{chat_id}:{uid}", now_tz().year)


def bday_gift(chat_id, uid):
    """Sovg'a coin (kunlik limit bilan). Berilgan miqdorni qaytaradi."""
    if config.BDAY_GIFT and mint(chat_id, "birthday", config.BDAY_GIFT):
        add_coins(chat_id, uid, config.BDAY_GIFT)
        return config.BDAY_GIFT
    return 0


def bday_upcoming(chat_id, limit=8):
    today = now_tz().date()
    rows = db(
        "SELECT u.user_id, u.name, b.day, b.month FROM users u JOIN birthdays b ON b.user_id=u.user_id WHERE u.chat_id=?",
        (chat_id,),
    ).fetchall()
    out = []
    for r in rows:
        try:
            nxt = date(today.year, r["month"], r["day"])
        except ValueError:
            nxt = date(today.year, 3, 1)
        if nxt < today:
            try:
                nxt = date(today.year + 1, r["month"], r["day"])
            except ValueError:
                nxt = date(today.year + 1, 3, 1)
        out.append(((nxt - today).days, r))
    out.sort(key=lambda x: x[0])
    return out[:limit]


# ------------------------------------------------------------------ FILTRLAR (so'z, flood)
def words(chat_id):
    return [r["word"] for r in db("SELECT word FROM bad_words WHERE chat_id=? ORDER BY word", (chat_id,)).fetchall()]


def word_add(chat_id, w):
    if len(words(chat_id)) >= config.WORDS_MAX:
        return False
    return db("INSERT OR IGNORE INTO bad_words(chat_id,word) VALUES(?,?)", (chat_id, w)).rowcount > 0


def word_del(chat_id, w):
    return db("DELETE FROM bad_words WHERE chat_id=? AND word=?", (chat_id, w)).rowcount > 0


def norm_text(s):
    s = (s or "").lower().replace("ʻ", "'").replace("ʼ", "'").replace("’", "'").replace("`", "'")
    return re.sub(r"\s+", " ", s)


def find_bad(chat_id, text):
    """Taqiqlangan so'z topilsa o'sha so'zni qaytaradi. 4+ belgili so'z — qismi ham, qisqa so'z — alohida so'z sifatida."""
    t = norm_text(text)
    for w in words(chat_id):
        if len(w) >= 4:
            if w in t:
                return w
        elif re.search(rf"(?<!\w){re.escape(w)}(?!\w)", t):
            return w
    return None


_flood = defaultdict(deque)


def flood_hit(chat_id, uid):
    """Qaytaradi: 0 — normal, 1 — oshib ketdi (xabarni o'chirish), 2 — qattiq oshdi (mute)."""
    q = _flood[(chat_id, uid)]
    t = time.time()
    q.append(t)
    while q and t - q[0] > config.FLOOD_SECS:
        q.popleft()
    if len(q) > config.FLOOD_MSGS + 3:
        return 2
    return 1 if len(q) > config.FLOOD_MSGS else 0


def flood_cleanup():
    t = time.time()
    for k in [k for k, q in _flood.items() if not q or t - q[-1] > 120]:
        _flood.pop(k, None)


# ------------------------------------------------------------------ TUNGI REJIM
def parse_hhmm(s):
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", s or "")
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return f"{h:02d}:{mi:02d}" if 0 <= h <= 23 and 0 <= mi <= 59 else None


def in_night(start, end, t=None):
    """start..end oralig'ida (yarim tundan o'tishi mumkin) vaqt bormi."""
    t = t or now_tz().strftime("%H:%M")
    if start == end:
        return False
    return (start <= t < end) if start < end else (t >= start or t < end)


def night_cfg(chat_id):
    r = db("SELECT night_start s, night_end e FROM groups WHERE chat_id=?", (chat_id,)).fetchone()
    if not r or not r["s"] or not r["e"]:
        return None
    return r["s"], r["e"]


def night_set(chat_id, start, end):
    db("UPDATE groups SET night_start=?, night_end=? WHERE chat_id=?", (start or "", end or "", chat_id))


def night_active(chat_id):
    r = db("SELECT active, perms FROM night_state WHERE chat_id=?", (chat_id,)).fetchone()
    return (bool(r["active"]), r["perms"]) if r else (False, "")


def night_mark(chat_id, active, perms=""):
    db(
        "INSERT INTO night_state(chat_id,active,perms) VALUES(?,?,?) "
        "ON CONFLICT(chat_id) DO UPDATE SET active=excluded.active, perms=excluded.perms",
        (chat_id, 1 if active else 0, perms),
    )


# ------------------------------------------------------------------ guruh sozlamalari (kartochka, qoidalar, kanal)
def group_row(chat_id):
    return db("SELECT * FROM groups WHERE chat_id=?", (chat_id,)).fetchone()


def card_on(chat_id):
    r = db("SELECT card_on FROM groups WHERE chat_id=?", (chat_id,)).fetchone()
    return bool(r and r["card_on"]) and is_group_premium(chat_id)


def set_group_col(chat_id, col, value):
    assert col in ("card_on", "rules_text", "channel_url", "global_on")
    db("INSERT OR IGNORE INTO groups(chat_id,title) VALUES(?,'')", (chat_id,))
    db(f"UPDATE groups SET {col}=? WHERE chat_id=?", (value, chat_id))


# ------------------------------------------------------------------ admin panel
def panel_extra():
    n = now()
    pro = db("SELECT COUNT(*) c FROM pro_groups WHERE until>?", (n,)).fetchone()["c"]
    tr = db("SELECT COUNT(*) c FROM trials").fetchone()["c"]
    glob = db("SELECT COUNT(*) c FROM groups WHERE global_on=1").fetchone()["c"]
    con = db("SELECT COUNT(*) c FROM contests WHERE status='open'").fetchone()["c"]
    lot = db("SELECT COUNT(*) c FROM lotteries WHERE status='open'").fetchone()["c"]
    refs = db("SELECT COUNT(*) c FROM referrals WHERE rewarded=1").fetchone()["c"]
    return (
        f"\n👑 Pro guruhlar: <b>{pro}</b> • sinov ishlatganlar: <b>{tr}</b>\n"
        f"🌍 Global reytingda: <b>{glob}</b> guruh • 🎁 ochiq konkurs: <b>{con}</b> • 🎟 lotereya: <b>{lot}</b>\n"
        f"🤝 Mukofotlangan takliflar: <b>{refs}</b>"
    )
