"""📊 Shaxsiy o'yin statistikasi (botga qarshi va do'stlar bilan).

Bu jadval guruh statistikasidan (`game_stats`) alohida: odam botning
shaxsiy chatida o'ynaganda yoki do'stlar bilan inline o'ynaganda yoziladi.

kind: "rps", "xo"
mode: "bot" (botga qarshi), "friend" (do'stlar bilan)
"""
from database import DB, db

DB.executescript(
    """
CREATE TABLE IF NOT EXISTS dm_stats(
    user_id INTEGER,
    kind TEXT,
    mode TEXT,
    plays INTEGER DEFAULT 0,
    wins INTEGER DEFAULT 0,
    draws INTEGER DEFAULT 0,
    losses INTEGER DEFAULT 0,
    PRIMARY KEY(user_id, kind, mode)
);
"""
)
DB.commit()


def record(user_id, kind, mode, win):
    """Bitta o'yin natijasini yozadi.

    win: True — g'alaba, False — mag'lubiyat, None — durang.
    """
    uid = int(user_id or 0)
    if not uid:
        return
    w = 1 if win is True else 0
    d = 1 if win is None else 0
    lost = 1 if win is False else 0
    db(
        "INSERT INTO dm_stats(user_id,kind,mode,plays,wins,draws,losses) VALUES(?,?,?,1,?,?,?) "
        "ON CONFLICT(user_id,kind,mode) DO UPDATE SET plays=plays+1, wins=wins+excluded.wins, "
        "draws=draws+excluded.draws, losses=losses+excluded.losses",
        (uid, str(kind), str(mode), w, d, lost),
    )


def get(user_id, kind, mode):
    """(plays, wins, draws, losses) — o'yin bo'lmasa hammasi 0."""
    r = db(
        "SELECT plays, wins, draws, losses FROM dm_stats "
        "WHERE user_id=? AND kind=? AND mode=?",
        (int(user_id or 0), str(kind), str(mode)),
    ).fetchone()
    if not r:
        return 0, 0, 0, 0
    return int(r["plays"]), int(r["wins"]), int(r["draws"]), int(r["losses"])


def all_for(user_id):
    """{(kind, mode): (plays, wins, draws, losses)}"""
    rows = db(
        "SELECT kind, mode, plays, wins, draws, losses FROM dm_stats WHERE user_id=?",
        (int(user_id or 0),),
    ).fetchall()
    return {
        (r["kind"], r["mode"]): (
            int(r["plays"]),
            int(r["wins"]),
            int(r["draws"]),
            int(r["losses"]),
        )
        for r in rows
    }
