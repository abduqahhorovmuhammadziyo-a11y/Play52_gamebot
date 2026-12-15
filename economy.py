# -*- coding: utf-8 -*-
"""Bot va Mini App uchun UMUMIY iqtisodiy mantiq.

Bu modulda bonus, g'ildirak, do'kon, reyting va referal qoidalari bir joyda turadi.
Telegram handler'lari ham, `miniapp` API ham faqat shu funksiyalarni chaqiradi —
shuning uchun chatdagi va ilovadagi raqamlar hech qachon farqlanib ketmaydi.

Bu modul aiogramni import qilmaydi (oson sinash uchun).
"""
import html
import random
import re
from datetime import datetime, timedelta

import config
import dm_stats
from database import (
    DB,
    add_coins,
    db,
    donated,
    ensure_user,
    get_coins,
    take_coins,
)
from extras import (
    ach_check,
    ach_earned,
    ach_new_text,
    ach_stats,
    bonus_pct,
    is_premium,
    left_text,
    premium_until,
    quest_state,
    quests_done_total,
    stat_get,
    stat_totals,
)
from timeutils import activity_day, now_tz, today_str
from utils import display, fmt, vip


class _User:
    """ensure_user/display kutadigan eng kichik foydalanuvchi obyekti."""

    def __init__(self, uid, full_name="", username=""):
        self.id = int(uid)
        self.full_name = (full_name or str(uid)).strip() or str(uid)
        self.username = username or ""


def as_user(user, uid=None) -> _User:
    """aiogram User yoki Mini App user'idan `_User` yasaydi."""
    if isinstance(user, _User):
        return user
    if user is None:
        return _User(uid or 0)
    first = getattr(user, "first_name", "") or ""
    last = getattr(user, "last_name", "") or ""
    name = getattr(user, "full_name", "") or (first + (" " + last if last else ""))
    return _User(getattr(user, "id", uid or 0), name, getattr(user, "username", "") or "")


def _plain(value: str) -> str:
    """HTML teglarini olib tashlaydi (Mini App oddiy matn ko'rsatadi)."""
    return html.unescape(re.sub(r"<[^>]+>", "", value or "")).strip()


def _midnight_ts() -> int:
    n = now_tz()
    nxt = datetime(n.year, n.month, n.day, tzinfo=config.TZ) + timedelta(days=1)
    return int(nxt.timestamp())


# ==================================================================== PROFIL
def profile_data(chat_id, user):
    """`/profil` dagi barcha raqamlar (bot ham, ilova ham shundan foydalanadi)."""
    user = as_user(user)
    ensure_user(chat_id, user)
    uid = user.id
    today = db(
        "SELECT COALESCE(SUM(points),0) s FROM activity WHERE chat_id=? AND user_id=? AND day=?",
        (chat_id, uid, activity_day(chat_id)),
    ).fetchone()["s"]
    total = db(
        "SELECT COALESCE(SUM(points),0) s FROM activity WHERE chat_id=? AND user_id=?",
        (chat_id, uid),
    ).fetchone()["s"]
    level = int((total / 10) ** 0.5) + 1
    u = db(
        "SELECT streak, day_wins FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid)
    ).fetchone()
    new = ach_check(chat_id, uid)  # eski xatti-harakat: profil ochilganda yutuqlar tekshiriladi
    got, all_ach = len(ach_earned(chat_id, uid)), 0
    from extras import ACHIEVEMENTS

    all_ach = len(ACHIEVEMENTS)
    prem = is_premium(uid)
    stats = {}
    for kind in ("mafia", "taxt", "xo", "rps", "quiz", "kino"):
        plays, wins = stat_get(chat_id, uid, kind)
        stats[kind] = {"plays": plays, "wins": wins}
    plays, wins = stat_totals(chat_id, uid)
    return {
        "user_id": uid,
        "name": user.full_name,
        "display": display(chat_id, user),
        "title": _title(uid),
        "premium": prem,
        "premium_until": premium_until(uid),
        "premium_left": left_text(premium_until(uid)) if prem else "",
        "coins": get_coins(chat_id, uid),
        "donated": donated(chat_id, uid),
        "streak": u["streak"] if u else 0,
        "day_wins": u["day_wins"] if u else 0,
        "today": today,
        "total": total,
        "level": level,
        "achievements_got": got,
        "achievements_total": all_ach,
        "quests_done": quests_done_total(chat_id, uid),
        "stats": stats,
        "games": {"plays": plays, "wins": wins},
        "new_achievements": [{"emoji": e, "name": n, "reward": r} for e, n, r in new],
    }


def _title(uid):
    try:
        from extras import get_title

        return get_title(uid) if is_premium(uid) else ""
    except Exception:
        return ""


def achievements_data(chat_id, uid):
    st = ach_stats(chat_id, uid)
    got = ach_earned(chat_id, uid)
    from extras import ACHIEVEMENTS

    out = []
    for key, emoji, name, desc, reward, stat, need in ACHIEVEMENTS:
        out.append(
            {
                "key": key,
                "emoji": emoji,
                "name": name,
                "desc": desc,
                "reward": reward,
                "need": need,
                "progress": min(int(st.get(stat, 0) or 0), need),
                "earned": key in got,
            }
        )
    return {"earned": len(got), "total": len(ACHIEVEMENTS), "items": out}


def dm_stats_data(uid):
    """Lichkadagi o'yinlar: bot bilan va do'stlar bilan alohida."""
    out = {}
    for (kind, mode), (plays, wins, draws, losses) in dm_stats.all_for(uid).items():
        out.setdefault(kind, {})[mode] = {
            "plays": plays,
            "wins": wins,
            "draws": draws,
            "losses": losses,
        }
    return out


# ==================================================================== REYTING
PERIODS = {0: "Umumiy", 1: "Bugungi", 7: "Haftalik", 30: "Oylik"}


def top_data(chat_id, days=1, limit=10):
    days = days if days in PERIODS else 1
    base = datetime.fromisoformat(activity_day(chat_id)).date()
    since = "0000-00-00" if days == 0 else (base - timedelta(days=days - 1)).isoformat()
    rows = db(
        "SELECT a.user_id, u.name, SUM(a.points) p FROM activity a "
        "JOIN users u ON u.chat_id=a.chat_id AND u.user_id=a.user_id "
        "WHERE a.chat_id=? AND a.day>=? GROUP BY a.user_id HAVING p>0 ORDER BY p DESC LIMIT ?",
        (chat_id, since, limit),
    ).fetchall()
    total = db(
        "SELECT COALESCE(SUM(msgs),0) s FROM activity WHERE chat_id=? AND day>=?",
        (chat_id, since),
    ).fetchone()["s"]
    return {
        "days": days,
        "label": PERIODS[days],
        "messages": total,
        "rows": [
            {
                "user_id": r["user_id"],
                "name": html.unescape(r["name"] or ""),
                "badges": _plain(vip(chat_id, r["user_id"])),
                "points": int(r["p"]),
            }
            for r in rows
        ],
    }


# ==================================================================== BONUS
def _bonus_amounts(chat_id, uid, streak):
    bonus = config.DAILY_BONUS + min(max(streak - 1, 0), 6) * 10
    extra = 200 if streak and streak % 7 == 0 else 0
    bonus = bonus_pct(bonus, uid)
    extra = bonus_pct(extra, uid)
    try:
        from v3 import house_bonus  # 🏰 Hafta uyi: +10%

        bonus = house_bonus(chat_id, uid, bonus)
        extra = house_bonus(chat_id, uid, extra)
    except Exception:
        pass
    return bonus, extra


def bonus_state(chat_id, user):
    user = as_user(user)
    ensure_user(chat_id, user)
    uid = user.id
    today, yesterday = today_str(), (now_tz().date() - timedelta(days=1)).isoformat()
    r = db(
        "SELECT last_bonus, streak FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid)
    ).fetchone()
    available = (not r) or r["last_bonus"] != today
    streak = r["streak"] if r else 0
    if available:
        next_streak = streak + 1 if (r and r["last_bonus"] == yesterday) else 1
        amount, extra = _bonus_amounts(chat_id, uid, next_streak)
    else:
        next_streak = streak + 1
        amount, extra = _bonus_amounts(chat_id, uid, next_streak)
    return {
        "available": available,
        "amount": amount,
        "extra": extra,
        "streak": streak if not available else max(streak, 0),
        "next_streak": next_streak,
        "next_ts": 0 if available else _midnight_ts(),
        "premium_bonus": is_premium(uid),
        "coins": get_coins(chat_id, uid),
    }


def claim_bonus(chat_id, user):
    user = as_user(user)
    ensure_user(chat_id, user)
    uid = user.id
    today = today_str()
    yesterday = (now_tz().date() - timedelta(days=1)).isoformat()
    r = db(
        "SELECT last_bonus, streak FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid)
    ).fetchone()
    if r and r["last_bonus"] == today:
        return {
            "ok": False,
            "reason": "already",
            "text": f"⏳ Bugungi bonusni olgansiz. 🔥 Streak: {r['streak']} kun. Ertaga qaytib keling!",
            "next_ts": _midnight_ts(),
        }
    streak = r["streak"] + 1 if (r and r["last_bonus"] == yesterday) else 1
    bonus, extra = _bonus_amounts(chat_id, uid, streak)
    # Bitta atomar UPDATE: tugmani ikki marta bossa ham coin ikki marta yozilmaydi.
    cur = DB.execute(
        "UPDATE users SET last_bonus=?, streak=?, coins=MAX(coins+?,0) "
        "WHERE chat_id=? AND user_id=? AND last_bonus<>?",
        (today, streak, bonus + extra, chat_id, uid, today),
    )
    DB.commit()
    if cur.rowcount == 0:
        return {
            "ok": False,
            "reason": "already",
            "text": "⏳ Bugungi bonus allaqachon olingan.",
            "next_ts": _midnight_ts(),
        }
    new = ach_check(chat_id, uid)
    text = f"🎁 Kunlik bonus: +{bonus} 🪙"
    if is_premium(uid):
        text += f" (💎 +{config.PREMIUM_BONUS_PCT}%)"
    text += f"\n🔥 Streak: {streak} kun"
    if extra:
        text += f"\n🎉 7 kunlik streak! Qo'shimcha +{extra} 🪙"
    text += ach_new_text(new)
    return {
        "ok": True,
        "reason": "ok",
        "bonus": bonus,
        "extra": extra,
        "streak": streak,
        "text": text,
        "coins": get_coins(chat_id, uid),
        "new_achievements": [{"emoji": e, "name": n, "reward": rw} for e, n, rw in new],
    }


# ==================================================================== G'ILDIRAK
WHEEL_SPINS_PER_DAY = 3
WHEEL_PRIZES = [(0, 40), (20, 20), (50, 20), (100, 12), (250, 6), (500, 2)]  # (tanga, vazn)


def wheel_state(uid):
    r = db("SELECT spins FROM v5_wheel WHERE user_id=? AND day=?", (uid, today_str())).fetchone()
    left = max(0, WHEEL_SPINS_PER_DAY - (r["spins"] if r else 0))
    return {
        "left": left,
        "limit": WHEEL_SPINS_PER_DAY,
        "next_ts": 0 if left else _midnight_ts(),
        "prizes": sorted({p for p, _ in WHEEL_PRIZES}),
    }


def spin_wheel(chat_id, user):
    user = as_user(user)
    ensure_user(chat_id, user)
    uid = user.id
    cur = DB.execute(
        "INSERT INTO v5_wheel(user_id,day,spins) VALUES(?,?,1) "
        "ON CONFLICT(user_id,day) DO UPDATE SET spins=spins+1 WHERE spins<?",
        (uid, today_str(), WHEEL_SPINS_PER_DAY),
    )
    DB.commit()
    if cur.rowcount != 1:
        return {"ok": False, "reason": "limit", "text": "🎡 Bugun g'ildirak limitingiz tugadi. Ertaga qaytib keling!"}
    r = random.randint(1, sum(w for _, w in WHEEL_PRIZES))
    acc, prize = 0, 0
    for amount, weight in WHEEL_PRIZES:
        acc += weight
        if r <= acc:
            prize = amount
            break
    if prize:
        add_coins(chat_id, uid, prize)
    left = wheel_state(uid)["left"]
    label = f"{prize} 🪙" if prize else "Hech narsa 😔"
    return {
        "ok": True,
        "prize": prize,
        "label": label,
        "left": left,
        "text": f"🎡 G'ildirak aylantirildi!\n🎉 Yutuq: {label}\nQolgan urinish: {left}",
        "coins": get_coins(chat_id, uid),
    }


# ==================================================================== DO'KON
SHOP_ITEMS = {
    # 1. Unvonlar (ism yonida chiqadi)
    "title_qirol": {"name": "👑 Qirol", "type": "title", "price": 1000, "val": "👑"},
    "title_olmos": {"name": "💎 Olmos", "type": "title", "price": 800, "val": "💎"},
    "title_sher": {"name": "🦁 Sher", "type": "title", "price": 400, "val": "🦁"},
    # 2. O'yinga ta'sir qiluvchi buyumlar
    "bust_shield": {"name": "🛡 Mafia Qalqoni", "type": "buster", "price": 800, "desc": "Mafiyada bir marta o'limdan qutqaradi."},
    "bust_2x": {"name": "💰 2x Coin (1 kun)", "type": "buster", "price": 1500, "desc": "24 soat davomida o'yinlarda 2 baravar ko'p coin yutasiz."},
    "bust_dice": {"name": "🎲 Omadli Kubik", "type": "buster", "price": 500, "desc": "Zar o'yinida bir marta 6 tushishini kafolatlaydi."},
    "bust_passport": {"name": "🕵️ Sirli Pasport", "type": "buster", "price": 1000, "desc": "Mafiyada rolingizni yashirish imkonini beradi."},
    # 3. Ijtimoiy
    "soc_mute": {"name": "🔇 2 daqiqalik Mute", "type": "social", "price": 300, "desc": "Guruhdagi istalgan odamni 2 daqiqaga jim qilish."},
    "soc_vip1d": {"name": "💎 1 kunlik VIP", "type": "social", "price": 2000, "desc": "24 soatga VIP imtiyozlarini beradi."},
}

SHOP_CATEGORIES = (
    ("title", "👑 Unvonlar"),
    ("buster", "⚡ Busterlar (o'yin uchun)"),
    ("social", "👥 Ijtimoiy"),
)

MARKET_NAMES = {
    "market_1": "🐉 Ajdarho Tuxumi",
    "market_2": "⚔️ Valiriya Qilichi",
    "market_3": "🧥 Tungi Qorovul Plashi",
    "market_4": "👑 Qirollik Toji",
    "market_5": "🔮 Sehrli Kristal",
}


def shop_catalog(chat_id, uid):
    row = db("SELECT title FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone()
    owned_title = row["title"] if row else ""
    cats = []
    for key, title in SHOP_CATEGORIES:
        items = []
        for code, item in SHOP_ITEMS.items():
            if item["type"] != key:
                continue
            items.append(
                {
                    "code": code,
                    "name": item["name"],
                    "price": item["price"],
                    "desc": item.get("desc", ""),
                    "owned": bool(key == "title" and owned_title == item["val"]),
                }
            )
        cats.append({"key": key, "title": title, "items": items})
    return {"categories": cats, "coins": get_coins(chat_id, uid)}


def shop_buy(chat_id, user, code):
    user = as_user(user)
    ensure_user(chat_id, user)
    uid = user.id
    item = SHOP_ITEMS.get(code)
    if not item:
        return {"ok": False, "error": "Bunday buyum topilmadi."}
    if item["type"] == "title":
        cur = db("SELECT title FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid)).fetchone()
        if cur and cur["title"] == item["val"]:
            return {"ok": False, "error": "Bu unvon allaqachon sizda."}
    if not take_coins(chat_id, uid, item["price"]):
        return {"ok": False, "error": f"Coin yetarli emas. Narxi: {fmt(item['price'])} 🪙", "coins": get_coins(chat_id, uid)}
    if item["type"] == "title":
        db("UPDATE users SET title=? WHERE chat_id=? AND user_id=?", (item["val"], chat_id, uid))
        message = "✅ Unvon olindi!"
    else:
        db(
            "INSERT INTO v5_inventory(chat_id,user_id,code,qty) VALUES(?,?,?,1) "
            "ON CONFLICT(chat_id,user_id,code) DO UPDATE SET qty=qty+1",
            (chat_id, uid, code),
        )
        message = "✅ Buyum xarid qilindi! Uni /buyumlar yoki Mini App dagi «Sumka» bo'limida ko'rasiz."
    return {
        "ok": True,
        "message": message,
        "item": item["name"],
        "coins": get_coins(chat_id, uid),
    }


def inventory_data(chat_id, uid):
    rows = db(
        "SELECT code, qty FROM v5_inventory WHERE chat_id=? AND user_id=? AND qty>0 ORDER BY code",
        (chat_id, uid),
    ).fetchall()
    out = []
    for r in rows:
        item = SHOP_ITEMS.get(r["code"])
        name = item["name"] if item else MARKET_NAMES.get(r["code"], r["code"])
        out.append({"code": r["code"], "name": name, "qty": int(r["qty"])})
    return {"items": out, "coins": get_coins(chat_id, uid)}


# ==================================================================== VAZIFALAR
def quests_data(chat_id, user):
    user = as_user(user)
    ensure_user(chat_id, user)
    states, all_done = quest_state(chat_id, user.id)
    return {
        "items": [
            {
                "key": s["key"],
                "text": s["text"],
                "target": s["target"],
                "reward": s["reward"],
                "cnt": s["cnt"],
                "claimed": s["claimed"],
                "done": s["cnt"] >= s["target"],
            }
            for s in states
        ],
        "all_done": all_done,
        "all_bonus": config.QUEST_ALL_BONUS,
        "coins": get_coins(chat_id, user.id),
    }


def claim_quest(chat_id, user, key):
    user = as_user(user)
    ensure_user(chat_id, user)
    from extras import quest_claim

    status, reward = quest_claim(chat_id, user.id, key)
    if status == "ok":
        new = ach_check(chat_id, user.id)
        return {
            "ok": True,
            "reward": reward,
            "text": f"🎁 +{reward} 🪙 olindi!",
            "new_achievements": [{"emoji": e, "name": n, "reward": r} for e, n, r in new],
            "coins": get_coins(chat_id, user.id),
        }
    if status == "already":
        return {"ok": False, "reason": "already", "error": "Bu mukofot allaqachon olingan."}
    if status == "notyet":
        return {"ok": False, "reason": "notyet", "error": "Vazifa hali bajarilmagan."}
    return {"ok": False, "reason": "bad", "error": "Bunday vazifa yo'q."}


# ==================================================================== REFERAL
REF_COINS = getattr(config, "REF_REWARD", 500)
REF_VIP_DAYS = getattr(config, "REF_PREMIUM_DAYS", 3)
REF_POINTS = getattr(config, "REF_POINTS", 30)
REF_INVITEE_GIFT = getattr(config, "REF_INVITEE_GIFT", 50)
REF_MILESTONES = tuple(getattr(config, "REF_MILESTONES", (1, 3, 5, 10)))
REF_PREMIUM_AT = getattr(config, "REF_PREMIUM_AT", 3)
REF_TIER_COINS = dict(getattr(config, "REF_TIER_COINS", {5: 2000, 10: 5000}))
REF_TIER_PREMIUM = dict(getattr(config, "REF_TIER_PREMIUM", {10: 7}))


def _ref_paid(uid):
    return db("SELECT COUNT(*) c FROM v5_ref WHERE inviter=? AND rewarded=1", (uid,)).fetchone()["c"]


def _ref_pending(uid):
    return db("SELECT COUNT(*) c FROM v5_ref WHERE inviter=? AND rewarded=0", (uid,)).fetchone()["c"]


def referral_data(uid, bot_username=""):
    paid, pending = _ref_paid(uid), _ref_pending(uid)
    link = f"https://t.me/{bot_username}?start=ref_{uid}" if bot_username else ""
    milestones = []
    for m in REF_MILESTONES:
        rewards = []
        if m == REF_PREMIUM_AT:
            rewards.append(f"💎 {REF_VIP_DAYS} kun Premium")
        if m in REF_TIER_COINS:
            rewards.append(f"🪙 {fmt(REF_TIER_COINS[m])}")
        if m in REF_TIER_PREMIUM:
            rewards.append(f"💎 {REF_TIER_PREMIUM[m]} kun Premium")
        milestones.append({"need": m, "got": paid >= m, "rewards": rewards})
    nxt = next((m for m in REF_MILESTONES if paid < m), None)
    top = [
        {
            "name": html.unescape(
                (
                    db("SELECT name FROM users WHERE user_id=? LIMIT 1", (r["inviter"],)).fetchone()
                    or {"name": f"ID {r['inviter']}"}
                )["name"]
                or f"ID {r['inviter']}"
            ),
            "count": int(r["c"]),
        }
        for r in db(
            "SELECT inviter, COUNT(*) c FROM v5_ref WHERE rewarded=1 GROUP BY inviter ORDER BY c DESC LIMIT 10"
        ).fetchall()
    ]
    share = f"https://t.me/share/url?url={link}" if link else ""
    return {
        "link": link,
        "share_url": share,
        "paid": paid,
        "pending": pending,
        "reward": REF_COINS,
        "invitee_gift": REF_INVITEE_GIFT,
        "points_needed": REF_POINTS,
        "milestones": milestones,
        "next": nxt,
        "next_left": (nxt - paid) if nxt else 0,
        "top": top,
    }
