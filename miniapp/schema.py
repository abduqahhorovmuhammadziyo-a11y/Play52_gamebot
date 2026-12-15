# -*- coding: utf-8 -*-
"""Mini App uchun qo'shimcha jadvallar: analitika va serverdagi X-O holati."""
from timeutils import today_str

ANALYTICS_KINDS = {
    "open",
    "profile",
    "top",
    "quests",
    "bonus",
    "wheel",
    "shop",
    "inventory",
    "referral",
    "achievements",
    "xo",
    "premium",
    "stats",
    "groups",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS app_analytics(
    day TEXT, kind TEXT, user_id INTEGER, cnt INTEGER DEFAULT 0,
    PRIMARY KEY(day, kind, user_id)
);
CREATE TABLE IF NOT EXISTS app_xo(
    user_id INTEGER PRIMARY KEY,
    board TEXT DEFAULT '---------',
    bet INTEGER DEFAULT 0,
    status TEXT DEFAULT 'idle',
    result TEXT DEFAULT '',
    created INTEGER DEFAULT 0,
    updated INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_app_analytics_day ON app_analytics(day, kind);
-- Quyidagi jadvallar v5.py da ham yaratiladi; Mini App yolg'iz ishga tushsa ham
-- economy funksiyalari ishlashi uchun bu yerda ham idempotent tarzda ta'minlanadi.
CREATE TABLE IF NOT EXISTS v5_wheel(
    user_id INTEGER, day TEXT, spins INTEGER DEFAULT 0, PRIMARY KEY(user_id, day)
);
CREATE TABLE IF NOT EXISTS v5_inventory(
    chat_id INTEGER, user_id INTEGER, code TEXT, qty INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, user_id, code)
);
CREATE TABLE IF NOT EXISTS v5_ref(
    user_id INTEGER PRIMARY KEY, inviter INTEGER, ts INTEGER, rewarded INTEGER DEFAULT 0,
    chat_id INTEGER DEFAULT 0, paid_ts INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS v5_ref_rewards(
    user_id INTEGER, milestone INTEGER, ts INTEGER,
    PRIMARY KEY(user_id, milestone)
);
CREATE TABLE IF NOT EXISTS app_ads(
    id INTEGER PRIMARY KEY CHECK(id=1),
    image_file_id TEXT DEFAULT '',
    link TEXT DEFAULT '',
    title TEXT DEFAULT '',
    updated_ts INTEGER DEFAULT 0
);
"""


def init(conn):
    conn.executescript(SCHEMA)
    # eski bazalarni yangilash
    for sql in (
        "ALTER TABLE app_xo ADD COLUMN difficulty TEXT DEFAULT 'hard'",
    ):
        try:
            conn.execute(sql)
        except Exception:
            pass
    conn.commit()


def record_event(uid, kind, chat_id=None):
    """Ilova ochilishi va bo'limlar ishlatilishini kunlik hisoblaydi."""
    if kind not in ANALYTICS_KINDS:
        return
    uid = int(uid or 0)
    if not uid:
        return
    from database import db

    db(
        "INSERT INTO app_analytics(day,kind,user_id,cnt) VALUES(?,?,?,1) "
        "ON CONFLICT(day,kind,user_id) DO UPDATE SET cnt=cnt+1",
        (today_str(), kind, uid),
    )


def analytics_summary(days=30):
    """Bot egasi uchun qisqa hisobot: kunlar bo'yicha ochilishlar va bo'limlar."""
    from database import db

    days = max(1, min(int(days or 30), 365))
    by_day = db(
        "SELECT day, SUM(cnt) c, COUNT(DISTINCT user_id) u FROM app_analytics "
        "WHERE kind='open' GROUP BY day ORDER BY day DESC LIMIT ?",
        (days,),
    ).fetchall()
    by_kind = db(
        "SELECT kind, SUM(cnt) c, COUNT(DISTINCT user_id) u FROM app_analytics "
        "GROUP BY kind ORDER BY c DESC",
    ).fetchall()
    return {
        "days": [{"day": r["day"], "opens": int(r["c"]), "users": int(r["u"])} for r in by_day],
        "kinds": [{"kind": r["kind"], "count": int(r["c"]), "users": int(r["u"])} for r in by_kind],
    }


def get_app_ad():
    from database import db

    r = db("SELECT image_file_id, link, title, updated_ts FROM app_ads WHERE id=1").fetchone()
    if not r:
        return {"image_file_id": "", "link": "", "title": "", "updated_ts": 0}
    return {
        "image_file_id": r["image_file_id"] or "",
        "link": r["link"] or "",
        "title": r["title"] or "",
        "updated_ts": int(r["updated_ts"] or 0),
    }


def set_app_ad(image_file_id="", link="", title=""):
    import time
    from database import db

    db(
        "INSERT INTO app_ads(id,image_file_id,link,title,updated_ts) VALUES(1,?,?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET image_file_id=excluded.image_file_id, link=excluded.link, "
        "title=excluded.title, updated_ts=excluded.updated_ts",
        (image_file_id or "", (link or "").strip(), (title or "").strip(), int(time.time())),
    )


def clear_app_ad():
    from database import db

    db("DELETE FROM app_ads WHERE id=1")
