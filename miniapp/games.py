# -*- coding: utf-8 -*-
"""Mini App dagi X-O o'yini (odam 🤖 botga qarshi).

O'yin holati bazada saqlanadi, stavka esa `escrow` jadvalida ushlab turiladi:
ilova yopilib qayta ochilsa ham o'yin va pul joyida qoladi. Bot qayta ishga
tushganda `reconcile()` qolgan stavkalarni qaytarib, o'yinni bekor qiladi.
"""
import time

import config
import dm_stats
import xogame
from database import DB, db, ensure_user, escrow_take, get_coins
from extras import record_result

MAX_BET = config.BOT_MAX_BET


def _gid(uid):
    return f"appxo:{int(uid)}"


def _dump(board):
    return "".join("-" if c is None else ("x" if c == 0 else "o") for c in board)


def _load(text):
    return [None if c == "-" else (0 if c == "x" else 1) for c in (text or "---------")][:9]


def _raw(uid):
    return db("SELECT * FROM app_xo WHERE user_id=?", (uid,)).fetchone()


def _escrow_amount(uid):
    row = db("SELECT amount FROM escrow WHERE gid=?", (_gid(uid),)).fetchone()
    return int(row["amount"]) if row else 0


def reconcile():
    """Bot qayta yonganda: tugallanmagan o'yinlar bekor qilinadi, stavkalar qaytariladi."""
    rows = db("SELECT user_id, bet FROM app_xo WHERE status='playing'").fetchall()
    for r in rows:
        uid = int(r["user_id"])
        gid = _gid(uid)
        paid = _escrow_amount(uid)
        if paid:
            DB.execute("UPDATE users SET coins=coins+? WHERE chat_id=? AND user_id=?", (paid, uid, uid))
        DB.execute("DELETE FROM escrow WHERE gid=?", (gid,))
        DB.execute(
            "UPDATE app_xo SET status='cancelled', result=?, updated=? WHERE user_id=?",
            (
                "Bot qayta ishga tushdi. Stavka qaytarildi." if paid else "O'yin bekor qilindi.",
                int(time.time()),
                uid,
            ),
        )
    DB.commit()
    return len(rows)


def _public(uid):
    row = _raw(uid)
    if not row:
        return {
            "status": "idle",
            "board": ["-"] * 9,
            "bet": 0,
            "difficulty": "hard",
            "result": "",
            "you_won": None,
            "turn": None,
            "max_bet": MAX_BET,
            "coins": get_coins(uid, uid),
            "difficulties": xogame.DIFFICULTIES,
        }
    board = _load(row["board"])
    status = row["status"] or "idle"
    won = True if status == "won" else (False if status in ("lost", "cancelled") else None)
    try:
        diff = (row["difficulty"] or "hard")
    except Exception:
        diff = "hard"
    if diff not in xogame.DIFFICULTIES:
        diff = "hard"
    return {
        "status": status,
        "board": [
            "-" if c is None else ("x" if c == 0 else "o") for c in board
        ],
        "bet": int(row["bet"] or 0),
        "difficulty": diff,
        "result": row["result"] or "",
        "you_won": won,
        "turn": "you" if status == "playing" else None,
        "max_bet": MAX_BET,
        "coins": get_coins(uid, uid),
        "difficulties": xogame.DIFFICULTIES,
    }


def state(uid, user=None):
    uid = int(uid)
    if user is not None:
        ensure_user(uid, user)
    row = _raw(uid)
    if row and row["status"] == "playing" and int(row["bet"] or 0) > 0 and not _escrow_amount(uid):
        # Stavka yo'q (masalan, bot qayta yongan) — o'yinni bekor qilamiz.
        DB.execute(
            "UPDATE app_xo SET status='cancelled', result=?, updated=? WHERE user_id=?",
            ("Stavka topilmadi, o'yin bekor qilindi.", int(time.time()), uid),
        )
        DB.commit()
    return _public(uid)


def start(uid, user, bet, difficulty="hard"):
    """Yangi o'yin ochadi. Faol o'yin bo'lsa uni qaytaradi (davom ettirish uchun)."""
    uid = int(uid)
    try:
        bet = int(bet or 0)
    except (TypeError, ValueError):
        return {"ok": False, "reason": "bad", "error": "Stavka noto'g'ri."}
    difficulty = (difficulty or "hard").lower()
    if difficulty not in xogame.DIFFICULTIES:
        difficulty = "hard"
    if bet < 0 or bet > MAX_BET:
        return {"ok": False, "reason": "bet", "error": f"Stavka 0 dan {MAX_BET} 🪙 gacha bo'lishi mumkin."}
    ensure_user(uid, user)
    cur = state(uid)
    if cur["status"] == "playing":
        return {"ok": True, "resumed": True, "game": cur}
    if bet and not escrow_take(_gid(uid), uid, uid, bet):
        return {
            "ok": False,
            "reason": "coins",
            "error": f"Coin yetarli emas. Kerak: {bet} 🪙",
            "coins": get_coins(uid, uid),
        }
    now = int(time.time())
    db(
        "INSERT INTO app_xo(user_id,board,bet,status,result,created,updated,difficulty) "
        "VALUES(?,?,?,'playing','',?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET board=excluded.board, bet=excluded.bet, "
        "status='playing', result='', created=excluded.created, updated=excluded.updated, difficulty=excluded.difficulty",
        (uid, "---------", bet, now, now, difficulty),
    )
    return {"ok": True, "resumed": False, "game": state(uid)}


def _get_playing(uid):
    row = _raw(uid)
    if not row or row["status"] != "playing":
        return None
    return row




def _win_text(row):
    bet = int(row["bet"] or 0) if row else 0
    diff = "hard"
    if row:
        try:
            diff = (row["difficulty"] or "hard")
        except Exception:
            diff = "hard"
    if diff not in xogame.DIFFICULTIES:
        diff = "hard"
    mul = float(xogame.DIFFICULTIES[diff]["reward_mul"])
    if bet > 0:
        bonus = int(round(bet * mul))
        if mul == 1.0:
            return f"?? Siz yutdingiz! +{bet} ?? (stavka qaytdi)."
        return f"?? Siz yutdingiz! +{bonus} ?? (qiyinlik: {xogame.DIFFICULTIES[diff]['label']})."
    return "?? Siz yutdingiz!"
def _settle(uid, board, status, result):
    """Pul va o'yin holatini BITTA tranzaksiyada yakunlaydi."""
    gid = _gid(uid)
    row = _raw(uid)
    bet = int(row["bet"] or 0) if row else 0
    held = _escrow_amount(uid)
    diff = "hard"
    if row:
        try:
            diff = (row["difficulty"] or "hard")
        except Exception:
            diff = "hard"
    if diff not in xogame.DIFFICULTIES:
        diff = "hard"
    mul = float(xogame.DIFFICULTIES[diff]["reward_mul"])

    if status == "won":
        # Qiyinlikka qarab mukofot: oson kamroq, qiyin ko'proq.
        bonus = int(round(bet * mul))
        DB.execute(
            "UPDATE users SET coins=coins+? WHERE chat_id=? AND user_id=?",
            (held + bonus, uid, uid),
        )
    elif status == "draw":
        if held:
            DB.execute(
                "UPDATE users SET coins=coins+? WHERE chat_id=? AND user_id=?",
                (held, uid, uid),
            )
    DB.execute("DELETE FROM escrow WHERE gid=?", (gid,))
    DB.execute(
        "UPDATE app_xo SET board=?, status=?, result=?, updated=? WHERE user_id=?",
        (_dump(board), status, result, int(time.time()), uid),
    )
    DB.commit()
    # Statistika o'yinni hech qachon buzmasligi kerak.
    try:
        if status == "won":
            dm_stats.record(uid, "xo", "bot", True)
            record_result(uid, "xo", [uid], [uid])
        elif status == "lost":
            dm_stats.record(uid, "xo", "bot", False)
            record_result(uid, "xo", [uid], [])
        elif status == "draw":
            dm_stats.record(uid, "xo", "bot", None)
            record_result(uid, "xo", [uid], [])
    except Exception:
        pass
    return _public(uid)


def move(uid, cell):
    uid = int(uid)
    try:
        cell = int(cell)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Katak noto'g'ri."}
    if not 0 <= cell <= 8:
        return {"ok": False, "error": "Katak noto'g'ri."}
    row = _get_playing(uid)
    if not row:
        return {"ok": False, "reason": "idle", "error": "Faol o'yin yo'q."}
    if int(row["bet"] or 0) > 0 and not _escrow_amount(uid):
        return {"ok": False, "reason": "idle", "error": "Stavka topilmadi, o'yin bekor qilindi."}
    board = _load(row["board"])
    if board[cell] is not None:
        return {"ok": False, "reason": "busy", "error": "Bu katak band."}

    # Odam har doim ? (birinchi yuradi).
    board[cell] = 0
    if xogame.winner(board) == 0:
        return {"ok": True, "game": _settle(uid, board, "won", _win_text(row))}
    if xogame.full(board):
        return {"ok": True, "game": _settle(uid, board, "draw", "?? Durang. Stavka qaytarildi.")}

    try:
        diff = (row["difficulty"] or "hard")
    except Exception:
        diff = "hard"
    if diff not in xogame.DIFFICULTIES:
        diff = "hard"
    bot_cell = xogame.bot_cell(board, diff)
    if bot_cell is None:
        return {"ok": True, "game": _settle(uid, board, "draw", "?? Durang. Stavka qaytarildi.")}
    board[bot_cell] = 1
    if xogame.winner(board) == 1:
        return {"ok": True, "game": _settle(uid, board, "lost", "?? Bot yutdi. Omadingiz keyingi o'yinda!")}
    if xogame.full(board):
        return {"ok": True, "game": _settle(uid, board, "draw", "?? Durang. Stavka qaytarildi.")}

    db(
        "UPDATE app_xo SET board=?, updated=? WHERE user_id=?",
        (_dump(board), int(time.time()), uid),
    )
    return {"ok": True, "game": _public(uid)}


def resign(uid):
    """Taslim bo'lish: faol o'yin mag'lubiyat sifatida yakunlanadi."""
    uid = int(uid)
    row = _get_playing(uid)
    if not row:
        return {"ok": False, "reason": "idle", "error": "Faol o'yin yo'q."}
    board = _load(row["board"])
    bet = int(row["bet"] or 0)
    text = "🏳 Taslim bo'ldingiz." + (" Stavka botga o'tdi." if bet else "")
    return {"ok": True, "game": _settle(uid, board, "lost", text)}
