"""v3: yangi jadvallar va ustunlar (uylar jangi, mavsum, konkurs, lotereya, do'kon, turnir, taklif, tug'ilgan kun...).

database.py shu faylni import qilib, init(DB) ni chaqiradi. Eski bazaga zarar yetkazmaydi.
"""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS houses(user_id INTEGER PRIMARY KEY, house TEXT);
CREATE TABLE IF NOT EXISTS pro_groups(chat_id INTEGER PRIMARY KEY, until INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS trials(chat_id INTEGER PRIMARY KEY, ts INTEGER);
CREATE TABLE IF NOT EXISTS house_points(
    chat_id INTEGER, week TEXT, house TEXT, pts INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, week, house)
);
CREATE TABLE IF NOT EXISTS house_user_day(
    chat_id INTEGER, user_id INTEGER, day TEXT, pts INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, user_id, day)
);
CREATE TABLE IF NOT EXISTS house_champs(
    chat_id INTEGER, week TEXT, house TEXT, pts INTEGER,
    PRIMARY KEY(chat_id, week)
);
CREATE TABLE IF NOT EXISTS season_winners(
    chat_id INTEGER, season TEXT, place INTEGER, user_id INTEGER, name TEXT, points INTEGER,
    PRIMARY KEY(chat_id, season, place)
);
CREATE TABLE IF NOT EXISTS contests(
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, msg_id INTEGER DEFAULT 0,
    host INTEGER, host_name TEXT, prize TEXT, coins INTEGER DEFAULT 0,
    winners INTEGER DEFAULT 1, ends INTEGER, status TEXT DEFAULT 'open'
);
CREATE TABLE IF NOT EXISTS contest_entries(
    contest_id INTEGER, user_id INTEGER, name TEXT, PRIMARY KEY(contest_id, user_id)
);
CREATE TABLE IF NOT EXISTS lotteries(
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, msg_id INTEGER DEFAULT 0,
    host INTEGER, price INTEGER, ends INTEGER, status TEXT DEFAULT 'open'
);
CREATE TABLE IF NOT EXISTS lottery_tickets(
    lottery_id INTEGER, user_id INTEGER, name TEXT, cnt INTEGER DEFAULT 0,
    PRIMARY KEY(lottery_id, user_id)
);
CREATE TABLE IF NOT EXISTS shop_items(
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, kind TEXT, price INTEGER,
    name TEXT, descr TEXT DEFAULT '', creator INTEGER
);
CREATE TABLE IF NOT EXISTS shop_orders(
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, item_id INTEGER, user_id INTEGER,
    user_name TEXT, price INTEGER, item_name TEXT, status TEXT DEFAULT 'pending', ts INTEGER
);
CREATE TABLE IF NOT EXISTS tourn_cfg(chat_id INTEGER PRIMARY KEY, fee INTEGER DEFAULT 0, enabled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS tourn_entry(
    chat_id INTEGER, week TEXT, user_id INTEGER, name TEXT, fee INTEGER, pts INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, week, user_id)
);
CREATE TABLE IF NOT EXISTS tourn_day(
    chat_id INTEGER, user_id INTEGER, day TEXT, cnt INTEGER DEFAULT 0, PRIMARY KEY(chat_id, user_id, day)
);
CREATE TABLE IF NOT EXISTS ref_links(
    chat_id INTEGER, user_id INTEGER, link TEXT, PRIMARY KEY(chat_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_ref_link ON ref_links(link);
CREATE TABLE IF NOT EXISTS referrals(
    chat_id INTEGER, invitee INTEGER, inviter INTEGER, ts INTEGER, rewarded INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, invitee)
);
CREATE TABLE IF NOT EXISTS birthdays(user_id INTEGER PRIMARY KEY, day INTEGER, month INTEGER);
CREATE TABLE IF NOT EXISTS bad_words(chat_id INTEGER, word TEXT, PRIMARY KEY(chat_id, word));
CREATE TABLE IF NOT EXISTS mint_log(
    chat_id INTEGER, day TEXT, kind TEXT, amount INTEGER DEFAULT 0, PRIMARY KEY(chat_id, day, kind)
);
CREATE TABLE IF NOT EXISTS night_state(chat_id INTEGER PRIMARY KEY, active INTEGER DEFAULT 0, perms TEXT DEFAULT '');
"""

ALTERS = (  # bor ustun bo'lsa e'tibor berilmaydi
    "ALTER TABLE groups ADD COLUMN flood_on INTEGER DEFAULT 0",
    "ALTER TABLE groups ADD COLUMN clean_service INTEGER DEFAULT 0",
    "ALTER TABLE groups ADD COLUMN card_on INTEGER DEFAULT 0",
    "ALTER TABLE groups ADD COLUMN rules_text TEXT DEFAULT ''",
    "ALTER TABLE groups ADD COLUMN channel_url TEXT DEFAULT ''",
    "ALTER TABLE groups ADD COLUMN night_start TEXT DEFAULT ''",
    "ALTER TABLE groups ADD COLUMN night_end TEXT DEFAULT ''",
    "ALTER TABLE groups ADD COLUMN global_on INTEGER DEFAULT 0",
)


def init(DB):
    DB.executescript(SCHEMA)
    for sql in ALTERS:
        try:
            DB.execute(sql)
            DB.commit()
        except sqlite3.OperationalError:
            pass
    # birinchi o'rnatilgan davr: shundan oldingi hafta/oy hisoblanmaydi (eski ma'lumotga e'lon qilib yubormaymiz)
    from datetime import datetime

    import config

    n = datetime.now(config.TZ)
    y, w, _ = n.isocalendar()
    DB.execute(
        "INSERT OR IGNORE INTO meta(key,value) VALUES('v3_base_week',?)", (f"{y}-W{w:02d}",)
    )
    DB.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('v3_base_month',?)", (f"{n.year}-{n.month:02d}",))
    DB.commit()
