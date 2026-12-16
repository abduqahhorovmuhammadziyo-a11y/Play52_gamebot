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
CREATE TABLE IF NOT EXISTS app_ads_list(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    image_file_id TEXT DEFAULT '',
    link TEXT DEFAULT '',
    title TEXT DEFAULT '',
    active INTEGER DEFAULT 1,
    sort INTEGER DEFAULT 0,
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
    # migrate old single ad -> list
    try:
        row = conn.execute("SELECT image_file_id, link, title, updated_ts FROM app_ads WHERE id=1").fetchone()
        cnt = conn.execute("SELECT COUNT(*) c FROM app_ads_list").fetchone()
        has = int(cnt["c"] if cnt else 0)
        if row and not has and (row["image_file_id"] or row["link"]):
            conn.execute(
                "INSERT INTO app_ads_list(image_file_id, link, title, active, sort, updated_ts) VALUES(?,?,?,?,?,?)",
                (row["image_file_id"] or "", row["link"] or "", row["title"] or "", 1, 0, int(row["updated_ts"] or 0)),
            )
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


def get_app_ads(limit=20):
    from database import db

    rows = db(
        "SELECT id, image_file_id, link, title, updated_ts, active, sort "
        "FROM app_ads_list WHERE active=1 ORDER BY sort ASC, id DESC LIMIT ?",
        (max(1, min(int(limit or 20), 50)),),
    ).fetchall()
    out = []
    for r in rows:
        if not (r["image_file_id"] or r["link"]):
            continue
        out.append({
            "id": int(r["id"]),
            "image_file_id": r["image_file_id"] or "",
            "link": r["link"] or "",
            "title": r["title"] or "",
            "updated_ts": int(r["updated_ts"] or 0),
            "active": int(r["active"] or 0),
            "sort": int(r["sort"] or 0),
        })
    return out


def get_app_ad(ad_id=None):
    """Backward-compat: return one active ad (latest) or by id."""
    from database import db

    if ad_id is not None:
        r = db("SELECT id,image_file_id,link,title,updated_ts,active,sort FROM app_ads_list WHERE id=?", (int(ad_id),)).fetchone()
    else:
        r = db("SELECT id,image_file_id,link,title,updated_ts,active,sort FROM app_ads_list WHERE active=1 ORDER BY sort ASC, id DESC LIMIT 1").fetchone()
        if not r:
            # legacy fallback
            r = db("SELECT 1 as id,image_file_id,link,title,updated_ts,1 as active,0 as sort FROM app_ads WHERE id=1").fetchone()
    if not r:
        return {"id": 0, "image_file_id": "", "link": "", "title": "", "updated_ts": 0, "active": 0, "sort": 0}
    return {
        "id": int(r["id"] or 0),
        "image_file_id": r["image_file_id"] or "",
        "link": r["link"] or "",
        "title": r["title"] or "",
        "updated_ts": int(r["updated_ts"] or 0),
        "active": int(r["active"] or 0),
        "sort": int(r["sort"] or 0),
    }


def add_app_ad(image_file_id="", link="", title=""):
    import time
    from database import db

    cur = db(
        "INSERT INTO app_ads_list(image_file_id,link,title,active,sort,updated_ts) VALUES(?,?,?,?,?,?)",
        (image_file_id or "", (link or "").strip(), (title or "").strip(), 1, int(time.time()), int(time.time())),
    )
    return int(cur.lastrowid)


def set_app_ad(image_file_id="", link="", title=""):
    """Backward-compat: replace single-ad slot by adding/replacing first active ad."""
    import time
    from database import db

    row = db("SELECT id FROM app_ads_list WHERE active=1 ORDER BY sort ASC, id DESC LIMIT 1").fetchone()
    if row:
        db(
            "UPDATE app_ads_list SET image_file_id=?, link=?, title=?, updated_ts=?, active=1 WHERE id=?",
            (image_file_id or "", (link or "").strip(), (title or "").strip(), int(time.time()), int(row["id"])),
        )
        return int(row["id"])
    return add_app_ad(image_file_id, link, title)


def delete_app_ad(ad_id):
    from database import db
    db("DELETE FROM app_ads_list WHERE id=?", (int(ad_id),))


def clear_app_ad():
    from database import db
    db("DELETE FROM app_ads_list")
    db("DELETE FROM app_ads WHERE id=1")
