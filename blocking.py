"""🚫 Foydalanuvchilarni bloklash (ID yoki @username bo'yicha).

Bot egasi panel orqali bloklaydi. Bloklangan odamning barcha update'lari
(`middlewares.BlockGate`) e'tiborsiz qoldiriladi — bot unga javob bermaydi.

Username bo'yicha bloklash ikki qatlamdan iborat:
  • `blocked_names` — botga hali yozmagan odamni ham bloklash uchun;
  • `blocked_users` — ID ma'lum bo'lsa, odam username'ini o'zgartirsa ham blok saqlanadi.

`seen_users` — bot ko'rgan har bir odamning ID ↔ username juftligi (panelda qidiruv uchun).
"""
import time

from database import DB, db

DB.executescript(
    """
CREATE TABLE IF NOT EXISTS blocked_users(
    user_id INTEGER PRIMARY KEY,
    username TEXT DEFAULT '',
    name TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    ts INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS blocked_names(
    username TEXT PRIMARY KEY,
    name TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    ts INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS seen_users(
    user_id INTEGER PRIMARY KEY,
    username TEXT DEFAULT '',
    name TEXT DEFAULT '',
    ts INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_seen_username ON seen_users(username);
"""
)
DB.commit()

_IDS = set()
_NAMES = set()
_SEEN = {}  # uid -> (username, name): har update'da bazaga yozmaslik uchun kesh


def norm(username) -> str:
    """@Username -> username (kichik harflar, @ yo'q)."""
    u = str(username or "").strip().lstrip("@").lower()
    return u if u and all(c.isalnum() or c == "_" for c in u) else ""


def _load():
    global _IDS, _NAMES
    _IDS = {int(r["user_id"]) for r in db("SELECT user_id FROM blocked_users").fetchall()}
    _NAMES = {r["username"] for r in db("SELECT username FROM blocked_names").fetchall()}


def _load_seen():
    """Keshni bazadagi odamlardan to'ldiramiz: har update'da yozish shart bo'lmasin."""
    _SEEN.clear()
    try:
        for r in db("SELECT user_id, username, name FROM seen_users").fetchall():
            _SEEN[int(r["user_id"])] = (r["username"] or "", r["name"] or "")
    except Exception:
        pass


def reload():
    _load()


_load()
_load_seen()


def is_blocked(user_id=0, username="") -> bool:
    if not user_id and not username:
        return False
    if user_id and int(user_id) in _IDS:
        return True
    u = norm(username)
    return bool(u and u in _NAMES)


def name_of(user_id) -> str:
    for sql in (
        "SELECT name FROM seen_users WHERE user_id=?",
        "SELECT name FROM bot_users WHERE user_id=?",
        "SELECT name FROM blocked_users WHERE user_id=?",
    ):
        try:
            r = db(sql, (user_id,)).fetchone()
            if r and r["name"]:
                return r["name"]
        except Exception:
            continue
    return ""


def username_of(user_id) -> str:
    for sql in (
        "SELECT username FROM seen_users WHERE user_id=?",
        "SELECT username FROM bot_users WHERE user_id=?",
        "SELECT username FROM blocked_users WHERE user_id=?",
    ):
        try:
            r = db(sql, (user_id,)).fetchone()
            if r and r["username"]:
                return norm(r["username"])
        except Exception:
            continue
    return ""


def remember(user):
    """Bot ko'rgan odamni yozib qo'yadi (panelda @username orqali topish uchun).

    Bir jarayon ichida o'zgarmagan ma'lumot qayta yozilmaydi.
    """
    uid = getattr(user, "id", 0)
    if not uid or getattr(user, "is_bot", False):
        return
    uname = norm(getattr(user, "username", ""))
    name = getattr(user, "full_name", "") or ""
    if _SEEN.get(uid) == (uname, name):
        return
    _SEEN[uid] = (uname, name)
    try:
        db(
            "INSERT INTO seen_users(user_id,username,name,ts) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, "
            "name=excluded.name, ts=excluded.ts",
            (uid, uname, name, int(time.time())),
        )
    except Exception:
        pass


def find(target):
    """@username / ID bo'yicha odamni topadi. (user_id, username, name) — topilmasa uid=0."""
    t = str(target or "").strip()
    if not t:
        return 0, "", ""
    if t.lstrip("-").isdigit():
        uid = int(t)
        return uid, username_of(uid), name_of(uid)
    u = norm(t)
    if not u:
        return 0, "", ""
    for sql in (
        "SELECT user_id, name FROM seen_users WHERE lower(username)=? LIMIT 1",
        "SELECT user_id, name FROM bot_users WHERE lower(username)=? LIMIT 1",
    ):
        try:
            r = db(sql, (u,)).fetchone()
        except Exception:
            continue
        if r and r["user_id"]:
            return int(r["user_id"]), u, r["name"] or ""
    return 0, u, ""


def block(user_id=0, username="", name="", reason=""):
    """Bloklaydi. (user_id, username) qaytaradi. Username bo'yicha ID topilsa, u ham yoziladi."""
    uid = int(user_id or 0)
    u = norm(username)
    ts = int(time.time())
    name = name or (name_of(uid) if uid else "")
    if uid:
        if not u:
            u = username_of(uid)
        db(
            "INSERT INTO blocked_users(user_id,username,name,reason,ts) VALUES(?,?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, name=excluded.name, "
            "reason=excluded.reason, ts=excluded.ts",
            (uid, u, name, reason, ts),
        )
        if u:
            db(
                "INSERT OR IGNORE INTO blocked_names(username,name,reason,ts) VALUES(?,?,?,?)",
                (u, name, reason, ts),
            )
    elif u:
        db(
            "INSERT INTO blocked_names(username,name,reason,ts) VALUES(?,?,?,?) "
            "ON CONFLICT(username) DO UPDATE SET name=excluded.name, reason=excluded.reason, ts=excluded.ts",
            (u, name, reason, ts),
        )
        r = db("SELECT user_id, name FROM seen_users WHERE lower(username)=? LIMIT 1", (u,)).fetchone()
        if not r:
            try:
                r = db("SELECT user_id, name FROM bot_users WHERE lower(username)=? LIMIT 1", (u,)).fetchone()
            except Exception:
                r = None
        if r and r["user_id"]:
            uid = int(r["user_id"])
            db(
                "INSERT OR IGNORE INTO blocked_users(user_id,username,name,reason,ts) VALUES(?,?,?,?,?)",
                (uid, u, r["name"] or name, reason, ts),
            )
    _load()
    return uid, u


def unblock(user_id=0, username=""):
    """Blokdan chiqaradi (ID va username ikkalasi ham tozalanadi)."""
    uid = int(user_id or 0)
    u = norm(username)
    if uid:
        r = db("SELECT username FROM blocked_users WHERE user_id=?", (uid,)).fetchone()
        if r and r["username"]:
            db("DELETE FROM blocked_names WHERE username=?", (r["username"],))
        db("DELETE FROM blocked_users WHERE user_id=?", (uid,))
    if u:
        db("DELETE FROM blocked_names WHERE username=?", (u,))
        for r in db("SELECT user_id FROM blocked_users WHERE lower(username)=?", (u,)).fetchall():
            db("DELETE FROM blocked_users WHERE user_id=?", (r["user_id"],))
    _load()


def count_blocked() -> int:
    a = db("SELECT COUNT(*) c FROM blocked_users").fetchone()["c"]
    b = db(
        "SELECT COUNT(*) c FROM blocked_names "
        "WHERE username NOT IN (SELECT username FROM blocked_users WHERE username!='')"
    ).fetchone()["c"]
    return int(a) + int(b)


def list_blocked(offset=0, limit=10):
    return db(
        "SELECT user_id, username, name, reason, ts FROM ("
        "  SELECT user_id, username, name, reason, ts FROM blocked_users"
        "  UNION ALL"
        "  SELECT 0 AS user_id, username, name, reason, ts FROM blocked_names"
        "  WHERE username NOT IN (SELECT username FROM blocked_users WHERE username!='')"
        ") ORDER BY ts DESC LIMIT ? OFFSET ?",
        (int(limit), int(offset)),
    ).fetchall()


def is_blocked_name(username) -> bool:
    u = norm(username)
    return bool(u and u in _NAMES)
