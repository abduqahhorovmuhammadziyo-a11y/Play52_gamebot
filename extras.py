"""Yangi imkoniyatlarning asosi (Telegramsiz, faqat baza): premium, kunlik vazifalar, yutuqlar,
o'yin statistikasi, guruhning o'z viktorina savollari, captcha yozuvlari va hisobot ma'lumotlari.

Bu modul aiogramni import qilmaydi — shuning uchun uni alohida sinash oson.
"""
import html
import logging
import random
import re
import time
from datetime import datetime, timedelta

import config
import timeutils
from database import DB, db
from timeutils import now_tz, today_str

DAY = 86400


def _now():
    return int(time.time())


def fmt(n):
    return f"{n:,}".replace(",", " ")


# ================================================================ PREMIUM (odam)
def premium_until(uid):
    r = db("SELECT until FROM premium_users WHERE user_id=?", (uid,)).fetchone()
    return r["until"] if r else 0


def is_premium(uid):
    return bool(uid) and premium_until(uid) > _now()


def group_until(chat_id):
    """Guruh premiumi tugash vaqti. 👑 Pro daraja ham premium imkoniyatlarini beradi, shuning uchun kattasi olinadi."""
    r = db("SELECT until FROM premium_groups WHERE chat_id=?", (chat_id,)).fetchone()
    p = db("SELECT until FROM pro_groups WHERE chat_id=?", (chat_id,)).fetchone()
    return max(r["until"] if r else 0, p["until"] if p else 0)


def is_group_premium(chat_id):
    return group_until(chat_id) > _now()


def add_premium(uid, days):
    """Premiumni `days` kunga uzaytiradi (tugamagan bo'lsa, ustiga qo'shiladi). days=0 — o'chiradi."""
    if days <= 0:
        db("UPDATE premium_users SET until=0 WHERE user_id=?", (uid,))
        return 0
    until = max(_now(), premium_until(uid)) + days * DAY
    db(
        "INSERT INTO premium_users(user_id,until) VALUES(?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET until=excluded.until",
        (uid, until),
    )
    return until


def add_group_premium(chat_id, days):
    if days <= 0:
        db("UPDATE premium_groups SET until=0 WHERE chat_id=?", (chat_id,))
        refresh_hours()
        return 0
    until = max(_now(), group_until(chat_id)) + days * DAY
    db(
        "INSERT INTO premium_groups(chat_id,until) VALUES(?,?) "
        "ON CONFLICT(chat_id) DO UPDATE SET until=excluded.until",
        (chat_id, until),
    )
    refresh_hours()
    return until


def record_payment(charge_id, kind, target, user_id, stars, recurring=False):
    """To'lovni yozadi. Bir xil to'lov ikkinchi marta kelsa False qaytaradi (ikki marta hisoblanmasin)."""
    cur = db(
        "INSERT OR IGNORE INTO premium_payments(charge_id,kind,target,user_id,stars,ts,recurring) "
        "VALUES(?,?,?,?,?,?,?)",
        (charge_id, kind, target, user_id, stars, _now(), 1 if recurring else 0),
    )
    return cur.rowcount > 0


def left_text(until):
    """'12 kun qoldi (05.01.2027 gacha)'."""
    sec = until - _now()
    if sec <= 0:
        return "tugagan"
    days = max(1, -(-sec // DAY))
    date = datetime.fromtimestamp(until, config.TZ).strftime("%d.%m.%Y")
    return f"{days} kun qoldi ({date} gacha)"


# ---- shaxsiy unvon
BAD_TITLE_WORDS = ("admin", "moderator", "owner", "support", "egasi", "http", "t.me", "www", "@", "/")
BAD_TITLE_CHARS = set("<>&\"\\`{}[]|#\n\r\t")


def clean_title(raw):
    """(True, tozalangan matn) yoki (False, xato matni)."""
    text = re.sub(r"\s+", " ", (raw or "").strip())
    if not text:
        return False, "Unvon bo'sh bo'lishi mumkin emas."
    if len(text) > config.PREMIUM_TITLE_MAX:
        return False, f"Unvon {config.PREMIUM_TITLE_MAX} belgidan oshmasin."
    if not text.isprintable() or any(c in BAD_TITLE_CHARS for c in text):
        return False, "Unvonda taqiqlangan belgilar bor."
    low = text.lower()
    if any(w in low for w in BAD_TITLE_WORDS):
        return False, "Bunday unvon qo'yib bo'lmaydi (admin, havola va shunga o'xshash so'zlar taqiq)."
    return True, text


def set_title(uid, text):
    db(
        "INSERT INTO premium_users(user_id,until,title) VALUES(?,0,?) "
        "ON CONFLICT(user_id) DO UPDATE SET title=excluded.title",
        (uid, text),
    )


def get_title(uid):
    r = db("SELECT title FROM premium_users WHERE user_id=?", (uid,)).fetchone()
    return (r["title"] or "") if r else ""


def premium_badge(uid):
    """Ism oldiga qo'yiladigan (💎 belgi, shaxsiy unvon). Premium bo'lmasa ikkalasi ham bo'sh."""
    if not is_premium(uid):
        return "", ""
    title = get_title(uid)
    return "💎 ", (html.escape(title) + " " if title else "")


def toggle_no_mafia(uid):
    """Qaytaradi: yangi holat (True — yoqildi)."""
    cur = db("SELECT no_mafia FROM premium_users WHERE user_id=?", (uid,)).fetchone()
    new = 0 if (cur and cur["no_mafia"]) else 1
    db(
        "INSERT INTO premium_users(user_id,until,no_mafia) VALUES(?,0,?) "
        "ON CONFLICT(user_id) DO UPDATE SET no_mafia=excluded.no_mafia",
        (uid, new),
    )
    return bool(new)


def wants_no_mafia(uid):
    if not is_premium(uid):
        return False
    r = db("SELECT no_mafia FROM premium_users WHERE user_id=?", (uid,)).fetchone()
    return bool(r and r["no_mafia"])


def dice_limit(uid):
    return config.PREMIUM_DICE_LIMIT if is_premium(uid) else config.DICE_DAILY_LIMIT


def bonus_pct(n, uid):
    """Premium odam uchun kunlik bonusga foiz qo'shadi."""
    if n and is_premium(uid):
        return n * (100 + config.PREMIUM_BONUS_PCT) // 100
    return n


# ================================================================ PREMIUM (guruh)
def group_cfg(chat_id):
    r = db(
        "SELECT daily_hour, daily_text, welcome_text, captcha_on FROM groups WHERE chat_id=?",
        (chat_id,),
    ).fetchone()
    if not r:
        return {"daily_hour": None, "daily_text": "", "welcome_text": "", "captcha_on": 0}
    return {
        "daily_hour": r["daily_hour"],
        "daily_text": r["daily_text"] or "",
        "welcome_text": r["welcome_text"] or "",
        "captcha_on": r["captcha_on"] or 0,
    }


GROUP_FIELDS = ("daily_hour", "daily_text", "welcome_text", "captcha_on")


def set_group_field(chat_id, field, value):
    assert field in GROUP_FIELDS
    db("INSERT OR IGNORE INTO groups(chat_id,title) VALUES(?,'')", (chat_id,))
    db(f"UPDATE groups SET {field}=? WHERE chat_id=?", (value, chat_id))
    if field == "daily_hour":
        refresh_hours()


def refresh_hours():
    """Premium guruhlarning maxsus kunlik e'lon soatlarini xotiraga yuklaydi (tugagan premiumlar chiqib ketadi)."""
    rows = db(
        "SELECT g.chat_id c, g.daily_hour h FROM groups g WHERE g.daily_hour IS NOT NULL AND g.chat_id IN "
        "(SELECT chat_id FROM premium_groups WHERE until>?1 UNION SELECT chat_id FROM pro_groups WHERE until>?1)",
        (_now(),),
    ).fetchall()
    timeutils.HOURS.clear()
    timeutils.HOURS.update({r["c"]: r["h"] for r in rows})


def ad_chats():
    """Reklama yuboriladigan guruhlar: premium guruhlar chetlab o'tiladi."""
    rows = db(
        "SELECT chat_id FROM groups WHERE chat_id NOT IN (SELECT chat_id FROM premium_groups WHERE until>?1) "
        "AND chat_id NOT IN (SELECT chat_id FROM pro_groups WHERE until>?1)",
        (_now(),),
    ).fetchall()
    return [r["chat_id"] for r in rows]


def premium_counts():
    now = _now()
    users = db("SELECT COUNT(*) c FROM premium_users WHERE until>?", (now,)).fetchone()["c"]
    groups = db("SELECT COUNT(*) c FROM premium_groups WHERE until>?", (now,)).fetchone()["c"]
    stars = db("SELECT COALESCE(SUM(stars),0) s FROM premium_payments").fetchone()["s"]
    return users, groups, stars


def active_today():
    """Bugungi faol odamlar va guruhlar soni (admin panel uchun)."""
    d = timeutils.activity_day()
    r = db(
        "SELECT COUNT(DISTINCT user_id) u, COUNT(DISTINCT chat_id) g FROM activity WHERE day=? AND msgs>0",
        (d,),
    ).fetchone()
    return r["u"], r["g"]


# ================================================================ O'YIN STATISTIKASI
def stat_add(chat_id, uid, kind, plays=0, wins=0):
    db(
        "INSERT INTO game_stats(chat_id,user_id,kind,plays,wins) VALUES(?,?,?,?,?) "
        "ON CONFLICT(chat_id,user_id,kind) DO UPDATE SET plays=plays+excluded.plays, wins=wins+excluded.wins",
        (chat_id, uid, kind, plays, wins),
    )


def stat_get(chat_id, uid, kind):
    r = db(
        "SELECT plays, wins FROM game_stats WHERE chat_id=? AND user_id=? AND kind=?", (chat_id, uid, kind)
    ).fetchone()
    return (r["plays"], r["wins"]) if r else (0, 0)


def stat_totals(chat_id, uid):
    """(jami o'yin, jami g'alaba) — viktorina hisobga olinmaydi."""
    r = db(
        "SELECT COALESCE(SUM(plays),0) p, COALESCE(SUM(wins),0) w FROM game_stats "
        "WHERE chat_id=? AND user_id=? AND kind IN ('xo','rps','mafia','taxt')",
        (chat_id, uid),
    ).fetchone()
    return r["p"], r["w"]


def record_result(chat_id, kind, players, winners):
    """Tugagan o'yinni yozadi: hamma o'yinchiga +1 o'yin, g'oliblarga +1 g'alaba va vazifa hisobi.
    Statistika hech qachon o'yinni buzmasligi kerak, shuning uchun xatolar yutiladi."""
    try:
        win = set(winners)
        for p in players:
            if not p:  # 0 — bot
                continue
            stat_add(chat_id, p, kind, plays=1, wins=1 if p in win else 0)
            quest_add(chat_id, p, "game")
        from v3 import on_game_result  # 🏰 uylar jangi va 🥊 turnir

        on_game_result(chat_id, kind, players, winners)
    except Exception:
        logging.exception("Statistika yozilmadi")


# ================================================================ KUNLIK VAZIFALAR
def quest_defs():
    return [
        ("game", "🎮 {t} ta o'yin o'ynang (boshqa odamlar bilan)", config.QUEST_GAMES_TARGET, config.QUEST_GAMES_REWARD),
        ("quiz", "🧠 Viktorinada {t} ta to'g'ri javob bering", config.QUEST_QUIZ_TARGET, config.QUEST_QUIZ_REWARD),
        ("msg", "💬 Guruhda {t} ta xabar yozing", config.QUEST_MSG_TARGET, config.QUEST_MSG_REWARD),
    ]


def quest_add(chat_id, uid, kind, n=1):
    db(
        "INSERT INTO quest_progress(chat_id,user_id,day,kind,cnt) VALUES(?,?,?,?,?) "
        "ON CONFLICT(chat_id,user_id,day,kind) DO UPDATE SET cnt=cnt+excluded.cnt",
        (chat_id, uid, today_str(), kind, n),
    )


def quest_state(chat_id, uid):
    rows = {
        r["kind"]: r
        for r in db(
            "SELECT kind, cnt, claimed FROM quest_progress WHERE chat_id=? AND user_id=? AND day=?",
            (chat_id, uid, today_str()),
        ).fetchall()
    }
    out = []
    for key, text, target, reward in quest_defs():
        r = rows.get(key)
        out.append(
            {
                "key": key,
                "text": text.format(t=target),
                "target": target,
                "reward": reward,
                "cnt": min(r["cnt"], target) if r else 0,
                "claimed": bool(r and r["claimed"]),
            }
        )
    all_row = rows.get("all")
    return out, bool(all_row and all_row["claimed"])


def quest_claim(chat_id, uid, key):
    """Qaytaradi: (holat, olingan coin). Holat: ok / notyet / already / bad."""
    defs = {k: (t, r) for k, _, t, r in quest_defs()}
    if key not in defs:
        return "bad", 0
    target, reward = defs[key]
    day = today_str()
    cur = db(
        "UPDATE quest_progress SET claimed=1 WHERE chat_id=? AND user_id=? AND day=? AND kind=? "
        "AND claimed=0 AND cnt>=?",
        (chat_id, uid, day, key, target),
    )
    if cur.rowcount == 0:
        r = db(
            "SELECT claimed FROM quest_progress WHERE chat_id=? AND user_id=? AND day=? AND kind=?",
            (chat_id, uid, day, key),
        ).fetchone()
        return ("already" if r and r["claimed"] else "notyet"), 0
    total = reward
    states, _ = quest_state(chat_id, uid)
    if all(s["claimed"] for s in states):  # hammasi bajarildi: bir martalik qo'shimcha mukofot
        c2 = db(
            "INSERT OR IGNORE INTO quest_progress(chat_id,user_id,day,kind,cnt,claimed) VALUES(?,?,?,'all',1,1)",
            (chat_id, uid, day),
        )
        if c2.rowcount > 0:
            total += config.QUEST_ALL_BONUS
    db("UPDATE users SET coins=coins+? WHERE chat_id=? AND user_id=?", (total, chat_id, uid))
    return "ok", total


def quests_done_total(chat_id, uid):
    r = db(
        "SELECT COUNT(*) c FROM quest_progress WHERE chat_id=? AND user_id=? AND claimed=1 AND kind!='all'",
        (chat_id, uid),
    ).fetchone()
    return r["c"]


# ================================================================ YUTUQLAR
# (kalit, belgi, nom, tavsif, mukofot coin, statistikadagi kalit, kerakli qiymat)
ACHIEVEMENTS = [
    ("mafia_1", "🎬", "Debyut", "Mafiada birinchi g'alaba", 20, "mafia_wins", 1),
    ("mafia_10", "🎭", "Mafia ustasi", "Mafiada 10 ta g'alaba", 100, "mafia_wins", 10),
    ("mafia_50", "🕶", "Mafia afsonasi", "Mafiada 50 ta g'alaba", 300, "mafia_wins", 50),
    ("xo_10", "❌", "X-O chempioni", "X-O da 10 ta g'alaba", 50, "xo_wins", 10),
    ("rps_10", "✂️", "Qaychi ustasi", "Tosh-qaychi-qog'ozda 10 ta g'alaba", 50, "rps_wins", 10),
    ("quiz_50", "🧠", "Bilimdon", "Viktorinada 50 ta to'g'ri javob", 100, "quiz_ok", 50),
    ("quiz_200", "🎓", "Professor", "Viktorinada 200 ta to'g'ri javob", 300, "quiz_ok", 200),
    ("kino_20", "🎬", "Kinoman", "Kino viktorinasida 20 ta to'g'ri javob", 100, "kino_ok", 20),
    ("streak_7", "🔥", "Olov", "7 kunlik streak", 50, "streak", 7),
    ("streak_30", "🌋", "Vulqon", "30 kunlik streak", 300, "streak", 30),
    ("daywin_1", "👑", "Kun qahramoni", "Kunning eng faoli bo'ling", 30, "day_wins", 1),
    ("daywin_10", "🏆", "Doimiy faol", "10 marta kunning eng faoli bo'ling", 200, "day_wins", 10),
    ("points_1000", "💬", "Suhbatdosh", "1000 faollik ballini to'plang", 100, "points", 1000),
    ("coins_5000", "🪙", "Boy", "Hisobingizda 5000 coin bo'lsin", 0, "coins", 5000),
    ("quest_10", "📋", "Mehnatkash", "10 ta kunlik vazifani bajaring", 100, "quests", 10),
    ("donor", "💖", "Saxiy", "Botga donat qiling", 50, "donated", 1),
    ("premium", "💎", "Premium a'zo", "Premium oling", 0, "premium", 1),
]


def ach_stats(chat_id, uid):
    u = db("SELECT streak, day_wins, coins FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone()
    pts = db(
        "SELECT COALESCE(SUM(points),0) s FROM activity WHERE chat_id=? AND user_id=?", (chat_id, uid)
    ).fetchone()["s"]
    don = db(
        "SELECT COALESCE(SUM(amount),0) s FROM donations WHERE chat_id=? AND user_id=?", (chat_id, uid)
    ).fetchone()["s"]
    return {
        "mafia_wins": stat_get(chat_id, uid, "mafia")[1],
        "xo_wins": stat_get(chat_id, uid, "xo")[1],
        "rps_wins": stat_get(chat_id, uid, "rps")[1],
        "quiz_ok": stat_get(chat_id, uid, "quiz")[1],
        "kino_ok": stat_get(chat_id, uid, "kino")[1],
        "streak": u["streak"] if u else 0,
        "day_wins": u["day_wins"] if u else 0,
        "coins": u["coins"] if u else 0,
        "points": pts,
        "quests": quests_done_total(chat_id, uid),
        "donated": don,
        "premium": 1 if is_premium(uid) else 0,
    }


def ach_check(chat_id, uid):
    """Yangi ochilgan yutuqlarni yozadi, mukofotini beradi va ro'yxatini qaytaradi."""
    try:
        st = ach_stats(chat_id, uid)
        new = []
        for key, emoji, name, desc, reward, stat, need in ACHIEVEMENTS:
            if st.get(stat, 0) < need:
                continue
            cur = db(
                "INSERT OR IGNORE INTO achievements(chat_id,user_id,key,ts) VALUES(?,?,?,?)",
                (chat_id, uid, key, _now()),
            )
            if cur.rowcount > 0:
                if reward:
                    db(
                        "UPDATE users SET coins=coins+? WHERE chat_id=? AND user_id=?", (reward, chat_id, uid)
                    )
                new.append((emoji, name, reward))
        return new
    except Exception:
        logging.exception("Yutuqlarni tekshirishda xato")
        return []


def ach_new_text(new):
    if not new:
        return ""
    lines = ["\n🏅 <b>Yangi yutuq!</b>"]
    for emoji, name, reward in new:
        lines.append(f"{emoji} {name}" + (f" (+{reward} 🪙)" if reward else ""))
    return "\n".join(lines)


def ach_earned(chat_id, uid):
    return {
        r["key"] for r in db("SELECT key FROM achievements WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchall()
    }


def ach_count(chat_id, uid):
    return len(ach_earned(chat_id, uid)), len(ACHIEVEMENTS)


def ach_text(chat_id, uid):
    st = ach_stats(chat_id, uid)
    got = ach_earned(chat_id, uid)
    lines = [f"🏅 <b>Yutuqlar</b> ({len(got)}/{len(ACHIEVEMENTS)})\n"]
    for key, emoji, name, desc, reward, stat, need in ACHIEVEMENTS:
        if key in got:
            lines.append(f"✅ {emoji} <b>{name}</b> — {desc}")
        else:
            now = min(st.get(stat, 0), need)
            prog = f" [{fmt(now)}/{fmt(need)}]" if need > 1 else ""
            lines.append(f"🔒 {emoji} {name} — {desc}{prog}" + (f" (+{reward} 🪙)" if reward else ""))
    return "\n".join(lines)


# ================================================================ GURUHNING O'Z SAVOLLARI
def parse_question(raw):
    """«Savol | to'g'ri | xato | xato | xato» -> (savol, to'g'ri, [xatolar]) yoki xato matni (str)."""
    parts = [re.sub(r"\s+", " ", p).strip() for p in (raw or "").split("|")]
    parts = [p for p in parts if p]
    if len(parts) < 3:
        return "Format: savol | to'g'ri javob | xato javob | (yana 1-2 ta xato javob)"
    if len(parts) > 5:
        return "Eng ko'pi bilan 1 ta to'g'ri va 3 ta xato javob bo'ladi."
    q, right, wrong = parts[0], parts[1], parts[2:]
    if len(q) > 250:
        return "Savol 250 belgidan oshmasin."
    if any(len(x) > 90 for x in [right] + wrong):
        return "Har bir javob 90 belgidan oshmasin."
    if len({x.lower() for x in [right] + wrong}) != len(wrong) + 1:
        return "Javoblar bir-biridan farq qilsin."
    return q, right, wrong


def cq_add(chat_id, q, right, wrong):
    n = db("SELECT COUNT(*) c FROM custom_quiz WHERE chat_id=?", (chat_id,)).fetchone()["c"]
    if n >= config.GROUP_PREMIUM_QUIZ_MAX:
        return None
    w = (wrong + ["", "", ""])[:3]
    return db(
        "INSERT INTO custom_quiz(chat_id,q,ans,w1,w2,w3) VALUES(?,?,?,?,?,?)", (chat_id, q, right, w[0], w[1], w[2])
    ).lastrowid


def cq_list(chat_id):
    return db("SELECT id, q, ans, w1, w2, w3 FROM custom_quiz WHERE chat_id=? ORDER BY id", (chat_id,)).fetchall()


def cq_questions(chat_id):
    """Viktorina uchun tayyor ro'yxat: (id, (savol, to'g'ri, [xatolar]))."""
    return [(r["id"], (r["q"], r["ans"], [w for w in (r["w1"], r["w2"], r["w3"]) if w])) for r in cq_list(chat_id)]


def cq_del(chat_id, qid):
    return db("DELETE FROM custom_quiz WHERE chat_id=? AND id=?", (chat_id, qid)).rowcount > 0


# ================================================================ CAPTCHA
def cap_add(chat_id, uid, until, msg_id, ans):
    db(
        "INSERT OR REPLACE INTO captcha(chat_id,user_id,until,msg_id,ans) VALUES(?,?,?,?,?)",
        (chat_id, uid, until, msg_id, ans),
    )


def cap_get(chat_id, uid):
    return db("SELECT * FROM captcha WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone()


def cap_del(chat_id, uid):
    return db("DELETE FROM captcha WHERE chat_id=? AND user_id=?", (chat_id, uid)).rowcount > 0


def cap_expired():
    return db("SELECT * FROM captcha WHERE until<=?", (_now(),)).fetchall()


# ================================================================ HISOBOT MA'LUMOTLARI
def report_data(chat_id, days):
    """Oxirgi `days` kun uchun: jami xabar, faol odamlar, kunlik xabarlar, soatlar bo'yicha taqsimot, top 5."""
    end = now_tz().date()
    start = end - timedelta(days=days - 1)
    s, e = start.isoformat(), end.isoformat()
    series_map = {
        r["d"]: r["m"]
        for r in db(
            "SELECT day d, SUM(msgs) m FROM activity WHERE chat_id=? AND day BETWEEN ? AND ? GROUP BY day",
            (chat_id, s, e),
        ).fetchall()
    }
    series = []
    for i in range(days):
        d = (start + timedelta(days=i)).isoformat()
        series.append((d, series_map.get(d, 0)))
    hours = [0] * 24
    for r in db(
        "SELECT hour h, SUM(msgs) m FROM hourly WHERE chat_id=? AND day BETWEEN ? AND ? GROUP BY hour",
        (chat_id, s, e),
    ).fetchall():
        if 0 <= r["h"] <= 23:
            hours[r["h"]] = r["m"]
    total = sum(v for _, v in series)
    active = db(
        "SELECT COUNT(DISTINCT user_id) c FROM activity WHERE chat_id=? AND day BETWEEN ? AND ? AND msgs>0",
        (chat_id, s, e),
    ).fetchone()["c"]
    top = [
        (r["name"], r["p"])
        for r in db(
            "SELECT u.name name, SUM(a.points) p FROM activity a "
            "JOIN users u ON u.chat_id=a.chat_id AND u.user_id=a.user_id "
            "WHERE a.chat_id=? AND a.day BETWEEN ? AND ? GROUP BY a.user_id HAVING p>0 ORDER BY p DESC LIMIT 5",
            (chat_id, s, e),
        ).fetchall()
    ]
    return {"start": s, "end": e, "days": days, "total": total, "active": active, "series": series,
            "hours": hours, "top": top}


def top_hours(hours, n=3):
    order = sorted(range(24), key=lambda h: hours[h], reverse=True)
    return [h for h in order[:n] if hours[h] > 0]


def render_daily_text(template, winner_mention, points):
    """Premium guruhning kunlik e'lon matni: {ism}, {ball}. Matn xavfsiz (HTML) qilinadi."""
    return html.escape(template).replace("{ism}", winner_mention).replace("{ball}", str(points))


def render_welcome_text(template, name, group):
    return html.escape(template).replace("{ism}", f"<b>{html.escape(name)}</b>").replace(
        "{guruh}", html.escape(group or "")
    )


def cleanup_old():
    """Eskirgan yozuvlarni tozalaydi (kuniga bir marta chaqiriladi)."""
    old = (now_tz().date() - timedelta(days=120)).isoformat()
    db("DELETE FROM hourly WHERE day < ?", (old,))
    db("DELETE FROM quest_progress WHERE day < ?", ((now_tz().date() - timedelta(days=400)).isoformat(),))


def shuffle_options(right, wrong):
    options = [right] + list(wrong)
    random.shuffle(options)
    return options, options.index(right)
