"""SQLite baza va u bilan ishlovchi oddiy funksiyalar."""
import sqlite3
import time

from config import DB_PATH, START_COINS
from timeutils import activity_day, now_tz, today_str

DB = sqlite3.connect(DB_PATH, check_same_thread=False)
DB.row_factory = sqlite3.Row
try:  # tezroq va ishonchliroq yozish (WAL)
    DB.execute("PRAGMA journal_mode=WAL")
    DB.execute("PRAGMA synchronous=NORMAL")
    DB.execute("PRAGMA busy_timeout=5000")
except sqlite3.Error:
    pass
DB.executescript(
    """
CREATE TABLE IF NOT EXISTS users(
    chat_id INTEGER, user_id INTEGER, name TEXT,
    coins INTEGER DEFAULT 100, last_bonus TEXT DEFAULT '',
    PRIMARY KEY(chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS activity(
    chat_id INTEGER, user_id INTEGER, day TEXT, points INTEGER,
    PRIMARY KEY(chat_id, user_id, day)
);
CREATE TABLE IF NOT EXISTS donations(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER, user_id INTEGER, amount INTEGER, ts INTEGER
);
CREATE TABLE IF NOT EXISTS receipts(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER, user_id INTEGER, name TEXT, amount INTEGER,
    file_id TEXT, status TEXT DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS groups(
    chat_id INTEGER PRIMARY KEY, title TEXT
);
CREATE TABLE IF NOT EXISTS daily_posts(
    chat_id INTEGER, day TEXT, PRIMARY KEY(chat_id, day)
);
CREATE TABLE IF NOT EXISTS warns(
    chat_id INTEGER, user_id INTEGER, cnt INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS swear_strikes(
    chat_id INTEGER, user_id INTEGER, cnt INTEGER DEFAULT 0, last_ts INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS meta(
    key TEXT PRIMARY KEY, value TEXT
);
CREATE TABLE IF NOT EXISTS limits(
    chat_id INTEGER, user_id INTEGER, day TEXT, kind TEXT, cnt INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, user_id, day, kind)
);
CREATE TABLE IF NOT EXISTS escrow(
    gid TEXT, chat_id INTEGER, user_id INTEGER, amount INTEGER,
    PRIMARY KEY(gid, user_id)
);
CREATE TABLE IF NOT EXISTS nocall(
    chat_id INTEGER, user_id INTEGER, PRIMARY KEY(chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS premium_users(
    user_id INTEGER PRIMARY KEY, until INTEGER DEFAULT 0, title TEXT DEFAULT '', no_mafia INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS premium_groups(
    chat_id INTEGER PRIMARY KEY, until INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS premium_payments(
    charge_id TEXT PRIMARY KEY, kind TEXT, target INTEGER, user_id INTEGER,
    stars INTEGER, ts INTEGER, recurring INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS premium_receipts(
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, target INTEGER, user_id INTEGER,
    name TEXT, file_id TEXT, status TEXT DEFAULT 'pending', ts INTEGER
);
CREATE TABLE IF NOT EXISTS quest_progress(
    chat_id INTEGER, user_id INTEGER, day TEXT, kind TEXT,
    cnt INTEGER DEFAULT 0, claimed INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, user_id, day, kind)
);
CREATE TABLE IF NOT EXISTS game_stats(
    chat_id INTEGER, user_id INTEGER, kind TEXT,
    plays INTEGER DEFAULT 0, wins INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, user_id, kind)
);
CREATE TABLE IF NOT EXISTS achievements(
    chat_id INTEGER, user_id INTEGER, key TEXT, ts INTEGER,
    PRIMARY KEY(chat_id, user_id, key)
);
CREATE TABLE IF NOT EXISTS hourly(
    chat_id INTEGER, day TEXT, hour INTEGER, msgs INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, day, hour)
);
CREATE TABLE IF NOT EXISTS custom_quiz(
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER,
    q TEXT, ans TEXT, w1 TEXT DEFAULT '', w2 TEXT DEFAULT '', w3 TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS captcha(
    chat_id INTEGER, user_id INTEGER, until INTEGER, msg_id INTEGER, ans TEXT,
    PRIMARY KEY(chat_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_donations ON donations(chat_id, user_id);
CREATE INDEX IF NOT EXISTS idx_limits_day ON limits(day);
"""
)
for _sql in (  # eski bazani yangilash (bor ustun bo'lsa e'tibor berilmaydi)
    "ALTER TABLE activity ADD COLUMN msgs INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN title TEXT DEFAULT ''",
    "ALTER TABLE users ADD COLUMN streak INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN day_wins INTEGER DEFAULT 0",
    "ALTER TABLE groups ADD COLUMN daily_on INTEGER DEFAULT 1",
    "ALTER TABLE groups ADD COLUMN pin_on INTEGER DEFAULT 1",
    "ALTER TABLE groups ADD COLUMN links_off INTEGER DEFAULT 0",
    "ALTER TABLE donations ADD COLUMN method TEXT DEFAULT 'chek'",
    "ALTER TABLE donations ADD COLUMN charge_id TEXT DEFAULT ''",
    "ALTER TABLE groups ADD COLUMN daily_hour INTEGER",
    "ALTER TABLE groups ADD COLUMN daily_text TEXT DEFAULT ''",
    "ALTER TABLE groups ADD COLUMN welcome_text TEXT DEFAULT ''",
    "ALTER TABLE groups ADD COLUMN captcha_on INTEGER DEFAULT 0",
    "ALTER TABLE groups ADD COLUMN welcome_on INTEGER DEFAULT 1",
    "ALTER TABLE groups ADD COLUMN weekly_on INTEGER DEFAULT 0",
    "ALTER TABLE groups ADD COLUMN swear_mute INTEGER DEFAULT 1",
):
    try:
        DB.execute(_sql)
        DB.commit()
    except sqlite3.OperationalError:
        pass

import v3schema  # noqa: E402  (v3: uylar, mavsum, konkurs, lotereya... jadvallari)

v3schema.init(DB)

SETTING_KEYS = ("daily_on", "pin_on", "links_off", "flood_on", "clean_service", "welcome_on", "weekly_on", "swear_mute")


def db(sql, args=()):
    cur = DB.execute(sql, args)
    DB.commit()
    return cur


def ensure_user(chat_id, user):
    db(
        "INSERT INTO users(chat_id,user_id,name,coins) VALUES(?,?,?,?) "
        "ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name",
        (chat_id, user.id, user.full_name, START_COINS),
    )


def get_coins(chat_id, uid):
    r = db("SELECT coins FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone()
    return r["coins"] if r else 0


def add_coins(chat_id, uid, n):
    db("UPDATE users SET coins=MAX(coins+?,0) WHERE chat_id=? AND user_id=?", (n, chat_id, uid))


def take_coins(chat_id, uid, n):
    """n coinni bir zumda (atomik) yechadi. Yetmasa False qaytaradi va hech narsa yechilmaydi."""
    if n <= 0:
        return True
    cur = db(
        "UPDATE users SET coins=coins-? WHERE chat_id=? AND user_id=? AND coins>=?",
        (n, chat_id, uid, n),
    )
    return cur.rowcount > 0


def escrow_take(gid, chat_id, uid, n):
    """Stavkani BIR so'rovda yechadi va escrow jadvaliga yozadi (bot qulasa ham coin yo'qolmaydi).
    Coin yetmasa False qaytaradi va hech narsa o'zgarmaydi."""
    if n <= 0:
        return True
    cur = DB.execute(
        "UPDATE users SET coins=coins-? WHERE chat_id=? AND user_id=? AND coins>=?",
        (n, chat_id, uid, n),
    )
    if cur.rowcount == 0:
        DB.commit()
        return False
    DB.execute(
        "INSERT OR REPLACE INTO escrow(gid,chat_id,user_id,amount) VALUES(?,?,?,?)",
        (gid, chat_id, uid, n),
    )
    DB.commit()
    return True


def escrow_refund(gid):
    """O'yin bekor bo'ldi/durang: ushlab turilgan hamma stavka egalariga qaytariladi."""
    rows = DB.execute("SELECT chat_id,user_id,amount FROM escrow WHERE gid=?", (gid,)).fetchall()
    for r in rows:
        DB.execute(
            "UPDATE users SET coins=coins+? WHERE chat_id=? AND user_id=?",
            (r["amount"], r["chat_id"], r["user_id"]),
        )
    DB.execute("DELETE FROM escrow WHERE gid=?", (gid,))
    DB.commit()


def escrow_refund_one(gid, uid):
    """Bitta odamning stavkasini qaytaradi (masalan, mafia lobbisidan chiqqanda)."""
    r = DB.execute("SELECT chat_id,amount FROM escrow WHERE gid=? AND user_id=?", (gid, uid)).fetchone()
    if r:
        DB.execute(
            "UPDATE users SET coins=coins+? WHERE chat_id=? AND user_id=?", (r["amount"], r["chat_id"], uid)
        )
        DB.execute("DELETE FROM escrow WHERE gid=? AND user_id=?", (gid, uid))
        DB.commit()


def escrow_split(gid, chat_id, winners):
    """Jamg'armani g'oliblarga TENG bo'lib beradi (qoldiq coin ham yo'qolmaydi: birinchilarga 1 tadan).
    G'olib yo'q bo'lsa hammaga qaytaradi. Har bir g'olibning ASOSIY ulushini qaytaradi."""
    rows = DB.execute("SELECT user_id,amount FROM escrow WHERE gid=?", (gid,)).fetchall()
    total = sum(r["amount"] for r in rows)
    if not winners:
        escrow_refund(gid)
        return 0
    per, rem = divmod(total, len(winners))
    for i, w in enumerate(winners):
        DB.execute(
            "UPDATE users SET coins=coins+? WHERE chat_id=? AND user_id=?",
            (per + (1 if i < rem else 0), chat_id, w),
        )
    DB.execute("DELETE FROM escrow WHERE gid=?", (gid,))
    DB.commit()
    return per


def escrow_pay(gid, chat_id, winner, extra=0):
    """G'olibga jamg'armani to'laydi (barcha escrow + botga qarshi bo'lsa 'extra').
    Qaytaradi: g'olibga tushgan umumiy summa."""
    rows = DB.execute("SELECT amount FROM escrow WHERE gid=?", (gid,)).fetchall()
    total = sum(r["amount"] for r in rows) + extra
    DB.execute("DELETE FROM escrow WHERE gid=?", (gid,))
    if total > 0 and winner is not None:
        DB.execute(
            "UPDATE users SET coins=coins+? WHERE chat_id=? AND user_id=?",
            (total, chat_id, winner),
        )
    DB.commit()
    return total


def escrow_refund_all():
    """Bot qayta yonganda: xotiradagi o'yinlar yo'qolgan, shuning uchun qolgan hamma stavka qaytariladi."""
    gids = [r["gid"] for r in DB.execute("SELECT DISTINCT gid FROM escrow").fetchall()]
    for gid in gids:
        escrow_refund(gid)
    return len(gids)


def is_nocall(chat_id, uid):
    return bool(db("SELECT 1 FROM nocall WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone())


def toggle_nocall(chat_id, uid):
    """Odamni chaqiriqlardan chiqaradi/qaytaradi. Chiqarilgan bo'lsa True qaytaradi."""
    if is_nocall(chat_id, uid):
        db("DELETE FROM nocall WHERE chat_id=? AND user_id=?", (chat_id, uid))
        return False
    db("INSERT INTO nocall(chat_id,user_id) VALUES(?,?)", (chat_id, uid))
    return True


def use_limit(chat_id, uid, kind, limit):
    """Kunlik limitdan bitta urinish sarflaydi. Qolgan urinishlar sonini qaytaradi,
    limit tugagan bo'lsa None."""
    day = today_str()
    r = db(
        "SELECT cnt FROM limits WHERE chat_id=? AND user_id=? AND day=? AND kind=?",
        (chat_id, uid, day, kind),
    ).fetchone()
    used = r["cnt"] if r else 0
    if used >= limit:
        return None
    db(
        "INSERT INTO limits(chat_id,user_id,day,kind,cnt) VALUES(?,?,?,?,1) "
        "ON CONFLICT(chat_id,user_id,day,kind) DO UPDATE SET cnt=cnt+1",
        (chat_id, uid, day, kind),
    )
    return limit - used - 1


def donated(chat_id, uid):
    r = db(
        "SELECT COALESCE(SUM(amount),0) s FROM donations WHERE chat_id=? AND user_id=?",
        (chat_id, uid),
    ).fetchone()
    return r["s"]


def save_group(chat):
    db(
        "INSERT INTO groups(chat_id,title) VALUES(?,?) "
        "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title",
        (chat.id, chat.title or ""),
    )


def record_message(chat_id, uid, counted):
    day = activity_day(chat_id)  # 20:00 (yoki guruh premiumi tanlagan soat) dan keyingi faollik ertangi kunga yoziladi
    n = now_tz()
    DB.execute(
        "INSERT INTO activity(chat_id,user_id,day,points,msgs) VALUES(?,?,?,?,1) "
        "ON CONFLICT(chat_id,user_id,day) DO UPDATE SET "
        "points=points+excluded.points, msgs=msgs+1",
        (chat_id, uid, day, 1 if counted else 0),
    )
    # soatlar bo'yicha statistika (guruh premiumi hisoboti uchun)
    DB.execute(
        "INSERT INTO hourly(chat_id,day,hour,msgs) VALUES(?,?,?,1) "
        "ON CONFLICT(chat_id,day,hour) DO UPDATE SET msgs=msgs+1",
        (chat_id, n.date().isoformat(), n.hour),
    )
    if counted:  # kunlik vazifa: «N ta xabar yozing»
        DB.execute(
            "INSERT INTO quest_progress(chat_id,user_id,day,kind,cnt) VALUES(?,?,?,'msg',1) "
            "ON CONFLICT(chat_id,user_id,day,kind) DO UPDATE SET cnt=cnt+1",
            (chat_id, uid, n.date().isoformat()),
        )
    DB.commit()


def add_warn(chat_id, uid):
    db(
        "INSERT INTO warns(chat_id,user_id,cnt) VALUES(?,?,1) "
        "ON CONFLICT(chat_id,user_id) DO UPDATE SET cnt=cnt+1",
        (chat_id, uid),
    )
    return db("SELECT cnt FROM warns WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone()["cnt"]


def reset_warns(chat_id, uid):
    db("DELETE FROM warns WHERE chat_id=? AND user_id=?", (chat_id, uid))


def add_swear_strike(chat_id, uid):
    now = int(time.time())
    db(
        "INSERT INTO swear_strikes(chat_id,user_id,cnt,last_ts) VALUES(?,?,1,?) "
        "ON CONFLICT(chat_id,user_id) DO UPDATE SET cnt=cnt+1, last_ts=excluded.last_ts",
        (chat_id, uid, now),
    )
    return db("SELECT cnt FROM swear_strikes WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone()["cnt"]


def reset_swear_strikes(chat_id, uid):
    db("DELETE FROM swear_strikes WHERE chat_id=? AND user_id=?", (chat_id, uid))


_DEFAULT_ON_SETTINGS = {"daily_on", "pin_on", "welcome_on", "swear_mute"}


def get_setting(chat_id, key):
    assert key in SETTING_KEYS
    r = db(f"SELECT {key} v FROM groups WHERE chat_id=?", (chat_id,)).fetchone()
    if r is None:
        return 1 if key in _DEFAULT_ON_SETTINGS else 0
    return r["v"]
