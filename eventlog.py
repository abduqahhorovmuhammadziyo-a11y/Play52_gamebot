"""📊 Tadbirlar jurnali: turi, guruhi, sanasi va qatnashchilar soni.

Har bir o'yin/tadbir (konkurs, lotereya, mafia, haftalik reyting) shu jadvalga yoziladi.
Haftalik hisobot (`owner_report.py`) shu yerdan qatnashish statistikasini oladi.

`ref` — tadbirning yagona belgisi (`contest:12`, `mafia:ab12cd`). Shu sababli qayta
ishga tushish yoki qayta urinish yozuvni takrorlamaydi: `log()` mavjud yozuvning
qatnashchilar sonini faqat oshiradi (MAX), kamaytirmaydi.
"""
import time

from database import DB, db
from timeutils import today_str

KIND_LABEL = {
    "contest": "🎁 Konkurs",
    "lottery": "🎟 Lotereya",
    "mafia": "🎭 Mafia",
    "rank": "🏆 Reyting",
    "tournament": "🥊 Turnir",
}

DB.executescript(
    """
CREATE TABLE IF NOT EXISTS event_log(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT,
    chat_id INTEGER DEFAULT 0,
    day TEXT,
    participants INTEGER DEFAULT 0,
    ref TEXT DEFAULT '',
    ts INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_event_day ON event_log(day);
CREATE UNIQUE INDEX IF NOT EXISTS idx_event_ref ON event_log(ref) WHERE ref!='';
"""
)
DB.commit()


def log(kind, chat_id, participants=0, ref="", day=None):
    """Tadbirni yozadi. `ref` berilsa — takroriy yozuv bo'lmaydi, soni faqat oshadi."""
    day = day or today_str()
    n = max(0, int(participants or 0))
    ts = int(time.time())
    if not ref:
        db(
            "INSERT INTO event_log(kind,chat_id,day,participants,ref,ts) VALUES(?,?,?,?,?,?)",
            (kind, chat_id, day, n, "", ts),
        )
        return
    cur = DB.execute(
        "INSERT OR IGNORE INTO event_log(kind,chat_id,day,participants,ref,ts) VALUES(?,?,?,?,?,?)",
        (kind, chat_id, day, n, ref, ts),
    )
    changed = cur.rowcount
    if not changed and n:
        DB.execute(
            "UPDATE event_log SET participants=MAX(participants,?) WHERE ref=?", (n, ref)
        )
    DB.commit()


def update(ref, participants):
    """Mavjud tadbirning qatnashchilar sonini yangilaydi (faqat oshiradi)."""
    if not ref:
        return
    DB.execute(
        "UPDATE event_log SET participants=MAX(participants,?) WHERE ref=?",
        (max(0, int(participants or 0)), ref),
    )
    DB.commit()


def stats(day_from, day_to):
    """[(kind, tadbirlar_soni, jami_qatnashchilar)] — davr bo'yicha."""
    rows = db(
        "SELECT kind, COUNT(*) n, COALESCE(SUM(participants),0) p FROM event_log "
        "WHERE day BETWEEN ? AND ? GROUP BY kind ORDER BY n DESC",
        (day_from, day_to),
    ).fetchall()
    return [(r["kind"], int(r["n"]), int(r["p"])) for r in rows]


def prune(days=180):
    """Eski yozuvlarni tozalaydi (standart: 180 kun)."""
    from datetime import timedelta

    from timeutils import now_tz

    cutoff = (now_tz().date() - timedelta(days=days)).isoformat()
    db("DELETE FROM event_log WHERE day < ?", (cutoff,))
