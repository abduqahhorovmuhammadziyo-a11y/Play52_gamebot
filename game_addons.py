"""v4 qo'shimchalar:
- Barcha o'yinlar oxirida Reklama (5k+) va Yangi o'yin boshlash tugmalari
- Inline rejimda Tosh-Qaychi-Qog'oz (2-6 kishi) va X-O (2 kishi)
- Mening haftam (7 kunlik shaxsiy va admin tekshiruvi)
- Yangi obunachi logi (qaysi guruhdan kelgani bilan)
- Guruh uchun RP (hazil) buyruqlar
"""
from errlog import swallow
import html
import re
import time
from datetime import date, timedelta

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Message,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
import dm_stats
from database import DB, add_coins, db, ensure_user
from timeutils import activity_day, now_tz
from utils import fmt, is_admin, mention

router = Router()
GROUPS = {"group", "supergroup"}

# Yangi foydalanuvchiga birinchi eslatma qancha vaqtdan keyin yuboriladi (sekund)
ONBOARD_FIRST_DELAY = 3600  # 1 soat: /start dan keyin darhol bezovta qilmaymiz

DB.executescript("""
CREATE TABLE IF NOT EXISTS bot_users(
    user_id INTEGER PRIMARY KEY,
    name TEXT,
    username TEXT DEFAULT '',
    source_chat_id INTEGER DEFAULT 0,
    source_title TEXT DEFAULT '',
    joined_ts INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS reply_stats(
    chat_id INTEGER,
    from_uid INTEGER,
    to_uid INTEGER,
    day TEXT,
    cnt INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, from_uid, to_uid, day)
);
CREATE TABLE IF NOT EXISTS rp_cd(
    chat_id INTEGER,
    user_id INTEGER,
    ts INTEGER DEFAULT 0,
    PRIMARY KEY(chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS onboard(
    user_id INTEGER PRIMARY KEY,
    step INTEGER DEFAULT 0,
    next_ts INTEGER DEFAULT 0,
    blocked INTEGER DEFAULT 0
);
""")
DB.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('ad_badge', '5k+')")
DB.commit()


def get_ad_badge() -> str:
    r = db("SELECT value FROM meta WHERE key='ad_badge'").fetchone()
    return (r["value"] if r and r["value"] else "5k+").strip()


def set_ad_badge(val: str):
    db(
        "INSERT INTO meta(key, value) VALUES('ad_badge', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (val.strip()[:30],),
    )


def end_game_kb(new_game_cb: str = None, inline_query: str = None) -> InlineKeyboardMarkup:
    """Barcha o'yinlar oxirida chiqadigan 2 ta tugma: Reklama (5k+) va Yangi o'yin boshlash."""
    badge = get_ad_badge()
    rows = [
        [InlineKeyboardButton(text=f"Reklama. {badge}", url="https://t.me/uuubek01")]
    ]
    if inline_query is not None:
        rows.append([
            InlineKeyboardButton(
                text="🎲 Yangi o'yin boshlash",
                switch_inline_query_current_chat=inline_query,
            )
        ])
    elif new_game_cb:
        rows.append([
            InlineKeyboardButton(text="🎲 Yangi o'yin boshlash", callback_data=new_game_cb)
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def log_new_bot_user(bot: Bot, user, raw_args: str = ""):
    if not user or user.is_bot:
        return
    existed = db("SELECT 1 FROM bot_users WHERE user_id=?", (user.id,)).fetchone()
    if existed:
        # Profil ma'lumotlarini yangilab qo'yamiz, lekin "yangi foydalanuvchi" deb yubormaymiz.
        db(
            "UPDATE bot_users SET name=?, username=? WHERE user_id=?",
            (user.full_name, user.username or "", user.id),
        )
        return

    src_id = 0
    src_title = "To'g'ridan-to'g'ri (shaxsiy chat)"
    arg = (raw_args or "").strip()

    m = re.search(r"(-100\d+|\-\d{5,})", arg)
    if m:
        try:
            src_id = int(m.group(1))
            row = db("SELECT title FROM groups WHERE chat_id=?", (src_id,)).fetchone()
            if row and row["title"]:
                src_title = f"{html.escape(row['title'])} (<code>{src_id}</code>)"
            else:
                ch = await bot.get_chat(src_id)
                src_title = f"{html.escape(ch.title or str(src_id))} (<code>{src_id}</code>)"
        except Exception:
            src_title = f"Guruh ID: <code>{src_id}</code>"
    elif arg:
        src_title = f"Havola orqali ({html.escape(arg[:30])})"

    now_ts = int(time.time())
    cur = db(
        "INSERT OR IGNORE INTO bot_users(user_id, name, username, source_chat_id, source_title, joined_ts) "
        "VALUES(?,?,?,?,?,?)",
        (user.id, user.full_name, user.username or "", src_id, src_title, now_ts),
    )
    # Agar boshqa joyda parallel yozilgan bo'lsa, xabar yubormaymiz.
    if getattr(cur, "rowcount", 0) != 1:
        return
    # 1/2/3-kunlik eslatmalar (onboarding): birinchi xabar ONBOARD_FIRST_DELAY dan keyin
    db(
        "INSERT OR IGNORE INTO onboard(user_id, step, next_ts, blocked) VALUES(?,?,?,0)",
        (user.id, 0, now_ts + ONBOARD_FIRST_DELAY),
    )

    if config.ADMIN_ID:
        uname = f"@{user.username}" if user.username else "username yoq"
        dt_str = now_tz().strftime("%Y-%m-%d %H:%M")
        text = (
            "👤 <b>Yangi foydalanuvchi!</b>\n\n"
            f"<b>Ism:</b> {html.escape(user.full_name)}\n"
            f"<b>Username:</b> {uname}\n"
            f"<b>ID:</b> <code>{user.id}</code>\n"
            f"<b>Qayerdan qo'shildi:</b> {src_title}\n"
            f"<b>Vaqt:</b> {dt_str}"
        )
        try:
            await bot.send_message(config.ADMIN_ID, text)
        except Exception:
            swallow()


def track_reply(chat_id: int, from_uid: int, to_uid: int):
    if not chat_id or not from_uid or not to_uid or from_uid == to_uid:
        return
    day = activity_day(chat_id)
    db(
        "INSERT INTO reply_stats(chat_id, from_uid, to_uid, day, cnt) VALUES(?,?,?,?,1) "
        "ON CONFLICT(chat_id, from_uid, to_uid, day) DO UPDATE SET cnt=cnt+1",
        (chat_id, from_uid, to_uid, day),
    )


def build_week_report(chat_id: int, chat_title: str, target_uid: int, target_name: str) -> str:
    base = date.fromisoformat(activity_day(chat_id))
    start_cur = base - timedelta(days=6)
    start_prev = base - timedelta(days=13)
    end_prev = base - timedelta(days=7)

    s_cur = start_cur.isoformat()
    e_cur = base.isoformat()
    s_prev = start_prev.isoformat()
    e_prev = end_prev.isoformat()

    rows = db(
        "SELECT day, COALESCE(msgs, points, 0) m FROM activity "
        "WHERE chat_id=? AND user_id=? AND day>=? AND day<=?",
        (chat_id, target_uid, s_cur, e_cur),
    ).fetchall()

    total_cur = sum(r["m"] for r in rows)
    active_days = sum(1 for r in rows if r["m"] > 0)
    best_day = max((r["m"] for r in rows), default=0)

    prev_row = db(
        "SELECT COALESCE(SUM(COALESCE(msgs, points, 0)), 0) s FROM activity "
        "WHERE chat_id=? AND user_id=? AND day>=? AND day<=?",
        (chat_id, target_uid, s_prev, e_prev),
    ).fetchone()
    total_prev = prev_row["s"] if prev_row else 0

    if total_prev > 0:
        diff_pct = round((total_cur - total_prev) * 100 / total_prev)
        if diff_pct >= 0:
            pct_line = f"📈 O'tgan haftadan <b>{diff_pct}% ko'p</b>"
        else:
            pct_line = f"📉 O'tgan haftadan <b>{abs(diff_pct)}% kam</b>"
    else:
        pct_line = "📈 O'tgan haftadan <b>100% ko'p</b>" if total_cur > 0 else "📊 O'tgan hafta faollik bo'lmagan"

    board = db(
        "SELECT user_id, SUM(COALESCE(msgs, points, 0)) s FROM activity "
        "WHERE chat_id=? AND day>=? AND day<=? GROUP BY user_id HAVING s>0 ORDER BY s DESC",
        (chat_id, s_cur, e_cur),
    ).fetchall()

    total_users = len(board)
    rank = None
    next_gap_line = ""
    for idx, r in enumerate(board, 1):
        if r["user_id"] == target_uid:
            rank = idx
            if idx > 1:
                above_msgs = board[idx - 2]["s"]
                need = max(1, above_msgs - total_cur + 1)
                next_gap_line = f"\n⬆️ Yana <b>{fmt(need)} ta xabar</b> yozsangiz — <b>{idx - 1}-o'ringa</b> chiqasiz"
            else:
                next_gap_line = "\n👑 Siz guruhda <b>1-o'rindasiz!</b>"
            break

    safe_group = html.escape(chat_title or "guruh")
    if rank:
        rank_line = f"🏅 <b>{safe_group}</b> guruhida <b>{rank}-o'rindasiz</b> ({total_users} kishi ichida)"
    else:
        rank_line = f"🏅 <b>{safe_group}</b> guruhida hali reytingga kirmagansiz ({total_users} faol kishi)"

    top_buddy = db(
        "SELECT to_uid, SUM(cnt) c FROM reply_stats "
        "WHERE chat_id=? AND from_uid=? AND day>=? AND day<=? GROUP BY to_uid ORDER BY c DESC LIMIT 1",
        (chat_id, target_uid, s_cur, e_cur),
    ).fetchone()

    buddy_line = ""
    if top_buddy:
        urow = db("SELECT name FROM users WHERE chat_id=? AND user_id=?", (chat_id, top_buddy["to_uid"])).fetchone()
        bname = urow["name"] if urow else f"ID {top_buddy['to_uid']}"
        buddy_line = f"\n🤝 Eng ko'p {mention(top_buddy['to_uid'], bname)} bilan yozishdingiz"

    date_span = f"{start_cur.strftime('%d.%m')} – {base.strftime('%d.%m.%Y')}"
    header_who = f" ({html.escape(target_name)})" if target_name else ""
    return (
        f"📈 <b>Mening haftam</b>{header_who} ({date_span})\n\n"
        f"💬 Bu hafta <b>{fmt(total_cur)} ta xabar</b> yozdingiz\n"
        f"📅 7 kunning <b>{active_days} kunida</b> faol bo'ldingiz\n"
        f"{pct_line}\n"
        f"🔥 Eng faol kuningizda <b>{fmt(best_day)} ta xabar</b> yozdingiz\n"
        f"{rank_line}"
        f"{next_gap_line}"
        f"{buddy_line}"
    )


@router.message(Command("haftam"), F.chat.type.in_(GROUPS))
async def cmd_my_week(m: Message):
    ensure_user(m.chat.id, m.from_user)
    text = build_week_report(m.chat.id, m.chat.title, m.from_user.id, "")
    await m.reply(text)


@router.message(Command("haftasi"), F.chat.type.in_(GROUPS))
async def cmd_user_week(m: Message, command: CommandObject, bot: Bot):
    is_owner = m.from_user and m.from_user.id == config.ADMIN_ID
    anon = bool(m.sender_chat and m.sender_chat.id == m.chat.id)
    if not is_owner and not anon and not await is_admin(bot, m.chat.id, m.from_user.id):
        return await m.reply("⛔ Bu buyruq faqat guruh adminlari uchun.")

    target_uid = None
    target_name = ""

    if m.reply_to_message and m.reply_to_message.from_user:
        target_uid = m.reply_to_message.from_user.id
        target_name = m.reply_to_message.from_user.full_name
    elif command.args:
        arg = command.args.strip().lstrip("@")
        if arg.isdigit():
            target_uid = int(arg)
            r = db("SELECT name FROM users WHERE chat_id=? AND user_id=?", (m.chat.id, target_uid)).fetchone()
            target_name = r["name"] if r else str(target_uid)
        else:
            r = db(
                "SELECT user_id, name FROM users WHERE chat_id=? AND LOWER(name) LIKE ? LIMIT 1",
                (m.chat.id, f"%{arg.lower()}%"),
            ).fetchone()
            if r:
                target_uid, target_name = r["user_id"], r["name"]

    if not target_uid:
        return await m.reply(
            "↩️ Tekshirmoqchi bo'lgan odamning xabariga <b>reply</b> qilib /haftasi yozing "
            "yoki /haftasi ID kiriting."
        )

    text = build_week_report(m.chat.id, m.chat.title, target_uid, target_name)
    await m.reply(text)


INLINE_GAMES = {}
RPS_EM = {"r": "✊", "s": "✌️", "p": "✋"}
RPS_BEAT = {"r": "s", "s": "p", "p": "r"}
XO_LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]


def inline_rps_kb(size: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for code, em in RPS_EM.items():
        kb.button(text=em, callback_data=f"irps:{size}:{code}")
    kb.adjust(3)
    return kb.as_markup()


def inline_xo_kb(board, finished: bool = False) -> InlineKeyboardMarkup:
    sym = {None: "⬜", 0: "❌", 1: "⭕"}
    kb = InlineKeyboardBuilder()
    for i, cell in enumerate(board):
        kb.button(text=sym[cell], callback_data="noop" if finished else f"ixo:{i}")
    kb.adjust(3)
    if finished:
        badge = get_ad_badge()
        kb.row(InlineKeyboardButton(text=f"Reklama. {badge}", url="https://t.me/uuubek01"))
        kb.row(InlineKeyboardButton(text="🎲 Yangi o'yin boshlash", switch_inline_query_current_chat="xo"))
    return kb.as_markup()


@router.inline_query()
async def on_inline_query(iq: InlineQuery):
    q = (iq.query or "").strip().lower()
    results = []

    if q.startswith("rps2"):
        results.append(
            InlineQueryResultArticle(
                id="rps_2",
                title="✊✌️✋ Tosh-Qaychi-Qog'oz (2 kishilik)",
                description="Do'stingiz bilan 2 kishilik o'yin boshlang",
                input_message_content=InputTextMessageContent(
                    message_text="✊✌️✋ <b>Tosh-Qaychi-Qog'oz</b>\nTanlang 👇"
                ),
                reply_markup=inline_rps_kb(2),
            )
        )
    elif q.startswith("xo") or "x-o" in q or "x o" in q:
        results.append(
            InlineQueryResultArticle(
                id="xo_2",
                title="❌⭕ X-O o'yini (2 kishilik)",
                description="2 kishi uchun X-O o'yinini boshlash",
                input_message_content=InputTextMessageContent(
                    message_text="❌⭕ <b>X-O</b>\nBirinchi katakni bosing 👇"
                ),
                reply_markup=inline_xo_kb([None] * 9),
            )
        )
    else:
        for sz in range(2, 7):
            results.append(
                InlineQueryResultArticle(
                    id=f"rps_{sz}",
                    title=f"Yangi o'yin ({sz} kishilik)",
                    description=f"{sz} kishi uchun Tosh-Qaychi-Qog'oz o'yinini boshlash",
                    input_message_content=InputTextMessageContent(
                        message_text="Tosh-Qaychi-Qog'oz" if sz == 2 else f"Tosh-Qaychi-Qog'oz ({sz} kishilik)"
                    ),
                    reply_markup=inline_rps_kb(sz),
                )
            )
        results.append(
            InlineQueryResultArticle(
                id="xo_2",
                title="❌⭕ X-O (2 kishilik)",
                description="2 kishi uchun X-O o'yinini boshlash",
                input_message_content=InputTextMessageContent(
                    message_text="❌⭕ <b>X-O</b>\nBirinchi katakni bosing 👇"
                ),
                reply_markup=inline_xo_kb([None] * 9),
            )
        )

    await iq.answer(results, cache_time=1, is_personal=True)


@router.callback_query(F.data.startswith("irps:"))
async def cb_inline_rps(cb: CallbackQuery, bot: Bot):
    imid = cb.inline_message_id
    if not imid:
        return await cb.answer("Faqat inline rejimda ishlaydi.", show_alert=True)
    _, sz_s, pick = cb.data.split(":")
    size = int(sz_s)
    uid = cb.from_user.id
    uname = html.escape(cb.from_user.first_name or cb.from_user.full_name)

    g = INLINE_GAMES.get(imid)
    if not g or g.get("type") != "rps":
        g = {"type": "rps", "size": size, "picks": {}, "names": {}}
        INLINE_GAMES[imid] = g

    if uid in g["picks"]:
        return await cb.answer("Siz tanlab bo'lgansiz!", show_alert=True)
    if len(g["picks"]) >= g["size"]:
        return await cb.answer("O'yin to'lgan!", show_alert=True)

    g["picks"][uid] = pick
    g["names"][uid] = uname
    await cb.answer(f"Tanlandi: {RPS_EM[pick]}")

    if len(g["picks"]) < g["size"]:
        joined = "\n".join(f"✅ {g['names'][p]}" for p in g["picks"])
        need = g["size"] - len(g["picks"])
        text = f"Tosh-Qaychi-Qog'oz\n\n{joined}\n⏳ Yana {need} kishi..."
        try:
            await bot.edit_message_text(
                text=text, inline_message_id=imid, reply_markup=inline_rps_kb(g["size"])
            )
        except TelegramBadRequest:
            pass
        return

    picks = g["picks"]
    kinds = set(picks.values())
    winners = []
    if len(kinds) == 2:
        a, b = sorted(kinds)
        win_c = a if RPS_BEAT[a] == b else b
        winners = [g["names"][p] for p, c in picks.items() if c == win_c]
        # 👥 do'stlar bilan o'ynalgan o'yin statistikasi
        winner_ids = {p for p, c in picks.items() if c == win_c}
        for p in picks:
            dm_stats.record(p, "rps", "friend", p in winner_ids)
    elif len(picks) > 1:
        # hamma bir xil tanladi — durang
        for p in picks:
            dm_stats.record(p, "rps", "friend", None)

    lines = [f"{g['names'][p]}: {RPS_EM[c]}" for p, c in picks.items()]
    win_str = ", ".join(winners) if winners else "Durang 🤝"
    final_text = (
        "🏁 <b>O'yin yakunlandi!</b>\n\n"
        + "\n".join(lines)
        + f"\n\n🎉 <b>G'olib(lar):</b> {win_str}"
    )
    INLINE_GAMES.pop(imid, None)
    try:
        await bot.edit_message_text(
            text=with_game_ad(final_text),
            inline_message_id=imid,
            reply_markup=end_game_kb(inline_query=""),
        )
    except TelegramBadRequest:
        pass


@router.callback_query(F.data.startswith("ixo:"))
async def cb_inline_xo(cb: CallbackQuery, bot: Bot):
    imid = cb.inline_message_id
    if not imid:
        return await cb.answer("Faqat inline rejimda ishlaydi.", show_alert=True)
    idx = int(cb.data.split(":")[1])
    uid = cb.from_user.id
    uname = html.escape(cb.from_user.first_name or cb.from_user.full_name)

    g = INLINE_GAMES.get(imid)
    if not g or g.get("type") != "xo":
        g = {"type": "xo", "players": [uid], "names": {uid: uname}, "board": [None] * 9, "turn": 0}
        INLINE_GAMES[imid] = g
    elif len(g["players"]) == 1 and uid != g["players"][0]:
        g["players"].append(uid)
        g["names"][uid] = uname
    elif uid not in g["players"]:
        return await cb.answer("Bu 2 kishilik o'yin band!", show_alert=True)

    if g["turn"] >= len(g["players"]):  # ikkinchi o'yinchi hali qo'shilmagan
        return await cb.answer("Raqib qo'shilishini kuting!", show_alert=True)
    if g["players"][g["turn"]] != uid:
        return await cb.answer("Hozir sizning navbatingiz emas!", show_alert=True)
    if g["board"][idx] is not None:
        return await cb.answer("Bu katak band!", show_alert=True)

    g["board"][idx] = g["turn"]
    p1 = g["players"][0]
    p2 = g["players"][1] if len(g["players"]) > 1 else None
    head = f"❌ <b>{g['names'][p1]}</b> vs <b>{g['names'][p2] if p2 else '...'}</b> ⭕\n"

    win_side = None
    for a, b, c in XO_LINES:
        if g["board"][a] is not None and g["board"][a] == g["board"][b] == g["board"][c]:
            win_side = g["board"][a]
            break

    if win_side is not None:
        w_uid = g["players"][win_side]
        INLINE_GAMES.pop(imid, None)
        for p in g["players"]:
            dm_stats.record(p, "xo", "friend", p == w_uid)
        text = f"🏁 <b>O'yin yakunlandi!</b>\n\n{head}\n🎉 <b>G'olib(lar):</b> {g['names'][w_uid]}"
        try:
            await bot.edit_message_text(text=with_game_ad(text), inline_message_id=imid, reply_markup=inline_xo_kb(g["board"], True))
        except TelegramBadRequest:
            pass
        return await cb.answer("G'alaba!")

    if all(c is not None for c in g["board"]):
        INLINE_GAMES.pop(imid, None)
        for p in g["players"]:
            dm_stats.record(p, "xo", "friend", None)
        text = f"🏁 <b>O'yin yakunlandi!</b>\n\n{head}\n🤝 <b>Durang!</b>"
        try:
            await bot.edit_message_text(text=with_game_ad(text), inline_message_id=imid, reply_markup=inline_xo_kb(g["board"], True))
        except TelegramBadRequest:
            pass
        return await cb.answer("Durang!")

    g["turn"] = 1 - g["turn"]
    next_name = g["names"][g["players"][g["turn"]]] if len(g["players"]) > 1 else "Raqib kutilmoqda..."
    try:
        await bot.edit_message_text(
            text=f"{head}Navbat: <b>{next_name}</b>",
            inline_message_id=imid,
            reply_markup=inline_xo_kb(g["board"], False),
        )
    except TelegramBadRequest:
        pass
    await cb.answer()


RP_ACTIONS = {
    "quchoqlash": ("🤗", "{a} {b}ni samimiy quchoqlab qo'ydi!"),
    "choy": ("☕", "{a} {b}ga issiq ko'k choy damlab uzatdi!"),
    "osh": ("🍛", "{a} {b}ni to'yimli choyxona oshi bilan mehmon qildi!"),
    "tabrik": ("🎉", "{a} {b}ni chin dildan tabrikladi!"),
    "urish": ("👊", "{a} {b}ga hazillashib musht tushirdi!"),
    "shamar": ("👋", "{a} {b}ga yengilgina shamar tortib yubordi!"),
    "gul": ("🌹", "{a} {b}ga chiroyli guldasta sovg'a qildi!"),
}

RP_RE = re.compile(r"(?i)^(" + "|".join(RP_ACTIONS.keys()) + r")(?:\s+berish)?$")


@router.message(F.text.regexp(RP_RE), F.chat.type.in_(GROUPS))
async def on_rp_action(m: Message):
    if not m.reply_to_message or not m.reply_to_message.from_user:
        return
    u1, u2 = m.from_user, m.reply_to_message.from_user
    if not u1 or u1.is_bot or u2.is_bot or u1.id == u2.id:
        return
    now = int(time.time())
    row = db("SELECT ts FROM rp_cd WHERE chat_id=? AND user_id=?", (m.chat.id, u1.id)).fetchone()
    if row and now - row["ts"] < 15:
        return
    db(
        "INSERT INTO rp_cd(chat_id, user_id, ts) VALUES(?,?,?) "
        "ON CONFLICT(chat_id, user_id) DO UPDATE SET ts=excluded.ts",
        (m.chat.id, u1.id, now),
    )
    key = RP_RE.match(m.text.strip()).group(1).lower()
    em, tmpl = RP_ACTIONS[key]
    ensure_user(m.chat.id, u1)
    ensure_user(m.chat.id, u2)
    add_coins(m.chat.id, u1.id, 2)
    text = f"{em} " + tmpl.format(a=mention(u1.id, u1.full_name), b=mention(u2.id, u2.full_name)) + " <i>(+2 🪙)</i>"
    await m.reply(text)



def get_game_ad_text():
    """O'yin oxiridagi qo'shimcha reklama matnini qaytaradi."""
    try:
        r = db("SELECT text FROM v5_game_ad_text WHERE id=1").fetchone()
        return r["text"] if r else ""
    except Exception:
        return ""


def with_game_ad(text: str, limit: int = 4000) -> str:
    """O'yin natijasiga admin sozlagan reklama matnini qo'shadi.

    Matn bo'sh bo'lsa yoki xabar juda uzun bo'lib qolsa (Telegram limiti 4096),
    natija o'zgartirilmaydi — o'yin e'loni baribir yuboriladi.
    """
    ad = get_game_ad_text().strip()
    if not ad or len(text) + len(ad) + 2 > limit:
        return text
    return f"{text}\n\n{ad}"
