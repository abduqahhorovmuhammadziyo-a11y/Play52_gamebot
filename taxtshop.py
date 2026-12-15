"""🛒 Taxt do'koni (faqat ko'rinish, ustunlik yo'q) va Taxt reytingi."""
from errlog import swallow
import html, re

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database import DB, add_coins, db, ensure_user, get_coins, take_coins

router = Router()
DB.execute("CREATE TABLE IF NOT EXISTS tshop(user_id INTEGER, item TEXT, PRIMARY KEY(user_id,item))")
DB.execute("CREATE TABLE IF NOT EXISTS tuse(user_id INTEGER, slot TEXT, value TEXT, PRIMARY KEY(user_id,slot))")
DB.execute("CREATE TABLE IF NOT EXISTS trank(chat_id INTEGER, user_id INTEGER, name TEXT, plays INTEGER, wins INTEGER, mvp INTEGER, PRIMARY KEY(chat_id,user_id))")
DB.commit()

# kalit: (turi, nomi, narxi, qiymati)
ITEMS = {
    "ice": ("theme", "Muz mavzusi", 300, "ice"),
    "fire": ("theme", "Olov mavzusi", 500, "fire"),
    "gold": ("theme", "Oltin mavzusi", 800, "gold"),
    "bronze": ("frame", "Bronza ramka", 500, "🥉"),
    "silver": ("frame", "Kumush ramka", 1000, "🥈"),
    "golden": ("frame", "Oltin ramka", 2000, "🥇"),
    "hand": ("title", "Unvon: Qirol Qo'li", 400, "Qirol Qo'li"),
    "wolf": ("title", "Unvon: Shimol bo'risi", 800, "Shimol bo'risi"),
    "dragons": ("title", "Unvon: Ajdarlar onasi", 1500, "Ajdarlar onasi"),
    "cry": ("perm", "G'alaba hayqirig'i (/hayqiriq)", 600, ""),
    "death": ("perm", "O'lim sahnasi (/olimsozi)", 400, ""),
    "lobby": ("once", "Maxsus lobbi, 1 o'yin (/lobbinomi)", 200, ""),
}


def used(uid, slot):
    r = db("SELECT value FROM tuse WHERE user_id=? AND slot=?", (uid, slot)).fetchone()
    return r["value"] if r else None


def use(uid, slot, value):
    db("INSERT OR REPLACE INTO tuse(user_id,slot,value) VALUES(?,?,?)", (uid, slot, value))


def owns(uid, key):
    return bool(db("SELECT 1 FROM tshop WHERE user_id=? AND item=?", (uid, key)).fetchone())


def price(chat_id, uid, key):
    cost = ITEMS[key][2]
    try:
        from v3 import house_champion
        from handlers.taxt import get_house
        champ = house_champion(chat_id)
        if champ and champ == get_house(uid):
            cost = cost * 90 // 100
    except Exception:
        swallow()
    return cost


def buy(chat_id, payer, owner, key, cost):
    if owns(owner, key):
        return "Bu narsa allaqachon bor."
    if not take_coins(chat_id, payer, cost):
        return f"Tanga yetmaydi. Kerak: {cost}, sizda: {get_coins(chat_id, payer)}."
    db("INSERT INTO tshop(user_id,item) VALUES(?,?)", (owner, key))
    slot, _, _, value = ITEMS[key]
    if slot in ("theme", "frame", "title"):
        use(owner, slot, value)
    return None


def shop_kb(chat_id, uid):
    kb = InlineKeyboardBuilder()
    for k, (_, label, _, _) in ITEMS.items():
        tail = "✅" if owns(uid, k) else f"{price(chat_id, uid, k)} 🪙"
        kb.button(text=f"{label} — {tail}", callback_data=f"sx:{uid}:{k}:0")
    kb.adjust(1)
    return kb.as_markup()


@router.message(Command("taxtdokon"))
async def cmd_shop(m: Message):
    if m.chat.type == "private":
        return await m.answer("Do'kon guruhda ochiladi (tanga har guruhda alohida).")
    ensure_user(m.chat.id, m.from_user)
    await m.reply(
        f"🛒 <b>Taxt do'koni</b>\nSizda: {get_coins(m.chat.id, m.from_user.id)} 🪙. Hafta uyiga -10%.\n"
        "Sovg'a: do'stga javoban <code>/sovga golden</code> (+10%).",
        reply_markup=shop_kb(m.chat.id, m.from_user.id),
    )


@router.callback_query(F.data.startswith("sx:"))
async def cb_buy(cb: CallbackQuery):
    _, owner, key, ok = cb.data.split(":")
    uid, chat = cb.from_user.id, cb.message.chat.id
    if uid != int(owner) or key not in ITEMS:
        return await cb.answer("O'zingiz /taxtdokon yozing.", show_alert=True)
    slot, label, _, value = ITEMS[key]
    if owns(uid, key):
        if slot in ("theme", "frame", "title"):
            use(uid, slot, value)
        return await cb.answer("Tanlandi ✅")
    cost = price(chat, uid, key)
    if ok == "0":
        kb = InlineKeyboardBuilder()
        kb.button(text=f"✅ {label}: {cost} 🪙 ga olish", callback_data=f"sx:{uid}:{key}:1")
        await cb.message.edit_reply_markup(reply_markup=kb.as_markup())
        return await cb.answer()
    ensure_user(chat, cb.from_user)
    err = buy(chat, uid, uid, key, cost)
    await cb.message.edit_reply_markup(reply_markup=shop_kb(chat, uid))
    await cb.answer(err or "Sotib olindi!", show_alert=True)


@router.message(Command("sovga"))
async def cmd_gift(m: Message, command: CommandObject):
    key = (command.args or "").strip().lower()
    to = m.reply_to_message.from_user if m.reply_to_message else None
    if m.chat.type == "private" or not to or to.is_bot or to.id == m.from_user.id or key not in ITEMS or ITEMS[key][0] not in ("frame", "title"):
        return await m.reply("Do'stingiz xabariga javoban: /sovga bronze|silver|golden|hand|wolf|dragons")
    ensure_user(m.chat.id, m.from_user)
    cost = price(m.chat.id, m.from_user.id, key) * 110 // 100
    err = buy(m.chat.id, m.from_user.id, to.id, key, cost)
    await m.reply(err or f"🎁 Sovg'a yuborildi: {ITEMS[key][1]} ({cost} 🪙)")


@router.message(Command("hayqiriq", "olimsozi", "lobbinomi"))
async def cmd_text(m: Message, command: CommandObject):
    key = {"hayqiriq": "cry", "olimsozi": "death", "lobbinomi": "lobby"}[command.command.lower()]
    text = " ".join((command.args or "").split())
    if not owns(m.from_user.id, key):
        return await m.reply("Avval /taxtdokon dan sotib oling.")
    if not text or len(text) > 40 or re.search(r"[<>@]|://|www\.|t\.me|\w\.(uz|com|ru|org|net|me)\b", text, re.I):
        return await m.reply("Matn 1-40 belgi bo'lsin, havola, @ va HTML mumkin emas.")
    use(m.from_user.id, key, text)
    await m.reply("✅ Saqlandi.")


def quote(uid, key):
    text = used(uid, key) if owns(uid, key) else None
    return f"\n💬 «{html.escape(text)}»" if text else ""


def take_lobby(uid):
    """O'yin boshlanganda bir martalik lobbi sarflanadi."""
    if owns(uid, "lobby") and used(uid, "lobby"):
        db("DELETE FROM tshop WHERE user_id=? AND item='lobby'", (uid,))
        db("DELETE FROM tuse WHERE user_id=? AND slot='lobby'", (uid,))


def record(chat_id, names, players, team, mvp):
    for p in players:
        db("INSERT INTO trank VALUES(?,?,?,1,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name, "
           "plays=plays+1, wins=wins+excluded.wins, mvp=mvp+excluded.mvp",
           (chat_id, p, names[p], int(p in team), int(p == mvp)))


@router.message(Command("taxtreyting"))
async def cmd_rank(m: Message):
    rows = db("SELECT * FROM trank WHERE chat_id=? ORDER BY wins DESC, mvp DESC LIMIT 10", (m.chat.id,)).fetchall()
    await m.answer("🏆 <b>Taxt reytingi</b>\n" + ("\n".join(
        f"{i}. {r['name']} — {r['wins']} g'alaba / {r['plays']} o'yin, MVP {r['mvp']}" for i, r in enumerate(rows, 1)) or "Hali o'yin yo'q."))
