# -*- coding: utf-8 -*-
"""personal_menu.py — Shaxsiy chat uchun chiroyli menyu va profil."""
import html
from errlog import swallow
from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import CommandStart, Command, CommandObject, StateFilter
from aiogram.types import (
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

import config
from database import db, ensure_user, get_coins
from utils import display, fmt

router = Router()

from database import DB
import time

# Shaxsiy profil jadvallari
DB.executescript('''
CREATE TABLE IF NOT EXISTS v5_bio(user_id INTEGER PRIMARY KEY, text TEXT);
CREATE TABLE IF NOT EXISTS v5_praises(id INTEGER PRIMARY KEY AUTOINCREMENT, to_uid INTEGER, from_uid INTEGER, text TEXT, ts INTEGER);
CREATE TABLE IF NOT EXISTS v5_hearts(id INTEGER PRIMARY KEY AUTOINCREMENT, to_uid INTEGER, from_uid INTEGER, ts INTEGER);
''')
DB.commit()

import v3


# =====================================================================
# PASTKI TUGMALAR (REPLY KEYBOARD)
# =====================================================================
def main_reply_kb(user_id: int | None = None):
    kb = [
        [KeyboardButton(text="? Botni guruhga qo'shish")],
        [KeyboardButton(text="?? O'yinlar"), KeyboardButton(text="?? Profilim")],
        [KeyboardButton(text="?? Referal"), KeyboardButton(text="?? Premium (VIP)")],
        [KeyboardButton(text="?? Jufftini topish"), KeyboardButton(text="?? Yurakchalarim")],
        [KeyboardButton(text="?? Men haqimda"), KeyboardButton(text="?? Maqtovlar")],
        [KeyboardButton(text="?? Guruhimni sozlash")],
        [KeyboardButton(text="? Yordam / Qo'llab-quvvatlash")],
    ]
    if user_id and int(user_id) == int(getattr(config, "ADMIN_ID", 0) or 0):
        kb.append([KeyboardButton(text="?? Admin panel")])
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)

# =====================================================================
# START VA ASOSIY MENYU
# =====================================================================
START_TEXT = (
    "🎮 <b>O'yin boti</b>\n"
    "Do'stlaringiz bilan o'ynang yoki 🤖 botga qarshi mashq qiling — hammasi shu chatda ham ishlaydi.\n"
    "👇 «🎮 O'yinlar» tugmasini bosing yoki botni guruhingizga qo'shing."
)


async def send_start_menu(bot: Bot, chat_id: int):
    """Lichkada to'liq start menyusini yuboradi (obunadan keyin ham ishlatiladi)."""
    await bot.send_message(chat_id, START_TEXT, reply_markup=main_reply_kb(chat_id))


@router.message(CommandStart(), F.chat.type == "private")
async def cmd_start_private(m: Message, bot: Bot):
    from game_addons import log_new_bot_user  # yangi foydalanuvchini bazaga yozish (oldin tashlab ketilgan edi)
    parts = (m.text or "").split(maxsplit=1)
    await log_new_bot_user(bot, m.from_user, parts[1] if len(parts) > 1 else "")
    # Agar bu /start bo'lsa va referal bo'lmasa
    if m.text and len(m.text.split()) > 1:
        raise SkipHandler  # Referal yoki boshqa parametr bo'lsa, menu.py dagi handler ishlaydi
        
    await send_start_menu(bot, m.chat.id)

@router.message(F.text == "📊 Profilim", F.chat.type == "private")
async def btn_profile(m: Message, bot: Bot):
    uid = m.from_user.id
    chat_id = m.chat.id  # lichkada chat_id == user_id: shaxsiy hamyon
    ensure_user(chat_id, m.from_user)
    coins = get_coins(chat_id, uid)
    name = display(chat_id, m.from_user)
    text = (
        f"👤 <b>Sizning Profilingiz</b>\n\n"
        f"📝 Ism: <b>{name}</b>\n"
        f"🆔 ID: <code>{uid}</code>\n"
        f"💰 Coin (shu chatdagi hamyon): <b>{fmt(coins)}</b>\n\n"
        f"<i>Lichkadagi o'yinlar shu hamyondan o'ynaladi. Guruhlarda hamyon alohida.</i>"
    )
    await m.answer(text)

@router.message(F.text == "➕ Botni guruhga qo'shish", F.chat.type == "private")
async def btn_add_group(m: Message, bot: Bot):
    me = await bot.me()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Guruhga qo'shish", url=f"https://t.me/{me.username}?startgroup=true")]
    ])
    await m.answer(
        "Meni guruhga qo'shib, do'stlaringiz bilan o'yin o'ynang!",
        reply_markup=kb
    )


@router.message(F.text == "👥 Referal", F.chat.type == "private")
async def btn_ref(m: Message, bot: Bot):
    from v5 import ref_card

    text, kb = await ref_card(bot, m.from_user.id)
    await m.answer(text, reply_markup=kb)


# Qolgan tugmalar uchun vaqtinchalik javoblar (keyingi qadamda to'ldiriladi)

# =====================================================================
# MEN HAQIMDA (BIO)
# =====================================================================
@router.message(F.text == "👤 Men haqimda", F.chat.type == "private")
async def btn_bio(m: Message):
    kb = InlineKeyboardBuilder()
    kb.button(text="✏️ O'zgartirish", callback_data="bio:edit")
    kb.adjust(1)
    
    r = db("SELECT text FROM v5_bio WHERE user_id=?", (m.from_user.id,)).fetchone()
    # Foydalanuvchi matni HTML sifatida talqin qilinmasligi kerak (< > & xato beradi)
    text = html.escape(r["text"]) if r and r["text"] else "Siz hali o'zingiz haqingizda ma'lumot kiritmagansiz."
    
    await m.answer(
        f"👤 <b>Men haqimda</b>\n\n"
        f"{text}\n\n"
        f"<i>Boshqa odamlar sizning ma'lumotingizni guruhlarda ko'ra olmaydi, faqat o'zingiz tahrirlashingiz mumkin.</i>",
        reply_markup=kb.as_markup()
    )

@router.callback_query(F.data == "bio:edit")
async def cb_bio_edit(cb: CallbackQuery, state: FSMContext):
    await state.set_state("waiting_bio")
    await cb.message.answer("✍️ O'zingiz haqingizda qisqacha matn yuboring (200 belgigacha):")
    await cb.answer()

@router.message(StateFilter("waiting_bio"))
async def process_bio(m: Message, state: FSMContext):
    if not m.text or len(m.text) > 200:
        return await m.answer("❌ Iltimos, 200 belgidan oshmaydigan matn yuboring.")
    db("INSERT OR REPLACE INTO v5_bio(user_id, text) VALUES(?, ?)", (m.from_user.id, m.text))
    await state.clear()
    await m.answer("✅ Ma'lumotingiz saqlandi!", reply_markup=main_reply_kb())

# =====================================================================
# MAQT OVLAR
# =====================================================================
@router.message(F.text == "📝 Maqtovlar", F.chat.type == "private")
async def btn_praises(m: Message, bot: Bot):
    rows = db("SELECT from_uid, text FROM v5_praises WHERE to_uid=? ORDER BY id DESC LIMIT 10", (m.from_user.id,)).fetchall()
    
    text = "📝 <b>Sizga yuborilgan maqtovlar</b>\n\n"
    if not rows:
        text += "Hali sizga hech kim maqtov yubormagan. Guruhlarda o'yinlarda g'olib bo'ling, sizni maqtashadi!"
    else:
        for r in rows:
            r_user = db("SELECT name FROM users WHERE user_id=? LIMIT 1", (r["from_uid"],)).fetchone()
            name = r_user["name"] if r_user else "Noma'lum"
            text += f"💬 <b>{html.escape(name)}:</b> {html.escape(r['text'])}\n\n"
            
    text += (
        "━━━━━━━━━━━━━━\n"
        "💡 <i>Birovni maqtash uchun guruhda uning xabariga reply qilib </i><code>/maqta matn</code><i> deb yozing.</i>"
    )
    await m.answer(text)

# =====================================================================
# YURAKCHALARIM
# =====================================================================
@router.message(F.text == "💖 Yurakchalarim", F.chat.type == "private")
async def btn_hearts(m: Message, bot: Bot):
    # Jami yurakchalar
    total = db("SELECT COUNT(*) c FROM v5_hearts WHERE to_uid=?", (m.from_user.id,)).fetchone()["c"]
    recent = db("SELECT from_uid FROM v5_hearts WHERE to_uid=? ORDER BY id DESC LIMIT 5", (m.from_user.id,)).fetchall()
    
    text = f"💖 <b>Yurakchalarim</b>\n\nSizda jami <b>{total}</b> ta yurakcha bor.\n\n"
    if recent:
        text += "So'nggi yurakcha yuborganlar:\n"
        for r in recent:
            r_user = db("SELECT name FROM users WHERE user_id=? LIMIT 1", (r["from_uid"],)).fetchone()
            name = r_user["name"] if r_user else "Noma'lum"
            text += f"❤️ {html.escape(name)}\n"
    else:
        text += "Hali sizga hech kim yurakcha yubormagan 😔\n"
        
    text += (
        "━━━━━━━━━━━━━━\n"
        "💡 <i>Birovga yurakcha yuborish uchun guruhda uning xabariga reply qilib </i><code>/yurakcha</code><i> deb yozing (kuniga 5 marta bepul).</i>"
    )
    await m.answer(text)

# =====================================================================
# JUFFTINI TOPISH (TASODIFIY ANONIM CHAT)
# =====================================================================
waiting_for_pair = set()

@router.message(F.text == "❤️ Jufftini topish", F.chat.type == "private")
async def btn_find_pair(m: Message, bot: Bot):
    uid = m.from_user.id
    if uid in waiting_for_pair:
        return await m.answer("⏳ Siz allaqachon navbatdasiz. Iltimos, biroz kuting...")
        
    # Boshqa navbatdagi odamni qidiramiz
    if waiting_for_pair:
        partner = waiting_for_pair.pop()
        if partner != uid:
            # Ikkalasiga ham xabar beramiz
            await bot.send_message(uid, "🎉 Jufft topildi! Endi yozgan xabarlaringiz anonim tarzda unga boradi. Chiqish: /stop")
            await bot.send_message(partner, "🎉 Jufft topildi! Endi yozgan xabarlaringiz anonim tarzda unga boradi. Chiqish: /stop")
            
            # Ularni xotiraga yozib qo'yamiz (qaysi biri kim bilan yozishayotgani)
            active_pairs[uid] = partner
            active_pairs[partner] = uid
            return

    waiting_for_pair.add(uid)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Bekor qilish", callback_data="pair:cancel")]])
    await m.answer("🔍 Jufft qidirilmoqda... Iltimos, kuting. (Boshqa odam kelishi bilan xabar beramiz)", reply_markup=kb)

active_pairs = {}

@router.callback_query(F.data == "pair:cancel")
async def cb_pair_cancel(cb: CallbackQuery):
    waiting_for_pair.discard(cb.from_user.id)
    await cb.message.edit_text("❌ Qidiruv bekor qilindi.")
    await cb.answer()

# Anonim chatdan chiqish
@router.message(Command("stop"), F.chat.type == "private")
async def cmd_stop_pair(m: Message, bot: Bot):
    uid = m.from_user.id
    if uid in active_pairs:
        partner = active_pairs.pop(uid)
        active_pairs.pop(partner, None)
        await m.answer("🛑 Siz anonim chatdan chiqdingiz.", reply_markup=main_reply_kb())
        try:
            await bot.send_message(partner, "🛑 Sizning suhbatdoshingiz chatdan chiqdi.", reply_markup=main_reply_kb())
        except Exception:
            swallow()
    else:
        await m.answer("Siz anonim chatda emassiz.")

# Anonim chat xabarlarini ushlab qolish (eng oxirgi router)
@router.message(F.chat.type == "private", F.text, F.func(lambda m: m.from_user and m.from_user.id in active_pairs))
async def anon_chat_handler(m: Message, bot: Bot):
    uid = m.from_user.id
    # Agar u anonim chatda bo'lsa
    if uid in active_pairs:
        partner = active_pairs[uid]
        try:
            # Matnni yoki rasmni forward qilmasdan copy qilamiz
            await m.copy_to(partner)
        except Exception:
            await m.answer("⚠️ Xabar yuborilmadi. Ehtimol u botni bloklagan. /stop ni bosing.")


# =====================================================================
# GURUHDA YURAKCHA VA MAQT OV YUBORISH
# =====================================================================
# Eslatma: bu handlerlar faqat guruhda ishlaydi va reply qilinganda ishga tushadi.
@router.message(Command("yurakcha"), F.chat.type.in_({"group", "supergroup"}))
async def cmd_heart(m: Message):
    if not m.reply_to_message or not m.reply_to_message.from_user:
        return await m.reply("❤️ Kimga yurakcha yubormoqchisiz? Uning xabariga reply qilib yozing.")
    
    to_user = m.reply_to_message.from_user
    from_user = m.from_user
    if to_user.id == from_user.id:
        return await m.reply("O'zingizga yurakcha yubora olmaysiz 😊")
    if to_user.is_bot:
        return await m.reply("Botlarga yurakcha yuborib bo'lmaydi.")
        
    # Kunlik limit (5 marta)
    day = time.strftime("%Y-%m-%d")
    r = db("SELECT COUNT(*) c FROM v5_hearts WHERE from_uid=? AND ts >= ?", (from_user.id, int(time.mktime(time.strptime(day, "%Y-%m-%d"))))).fetchone()
    if r["c"] >= 5:
        return await m.reply("❌ Siz bugun 5 marta yurakcha yubordingiz. Ertaga qayta urinib ko'ring.")
        
    db("INSERT INTO v5_hearts(to_uid, from_uid, ts) VALUES(?, ?, ?)", (to_user.id, from_user.id, int(time.time())))
    await m.reply(f"❤️ {html.escape(from_user.full_name)} {html.escape(to_user.full_name)} ga yurakcha yubordi!")

@router.message(Command("maqta"), F.chat.type.in_({"group", "supergroup"}))
async def cmd_praise(m: Message, command: CommandObject):
    if not m.reply_to_message or not m.reply_to_message.from_user:
        return await m.reply("📝 Kimni maqtamoqchisiz? Uning xabariga reply qilib yozing.\nMisol: <code>/maqta Sen juda zo'rsan!</code>")
        
    to_user = m.reply_to_message.from_user
    from_user = m.from_user
    if to_user.id == from_user.id:
        return await m.reply("O'zingizni maqtay olmaysiz 😊")
    if to_user.is_bot:
        return await m.reply("Botlarni maqtash shart emas.")
        
    text = (command.args or "").strip()
    if not text:
        return await m.reply("Iltimos, maqtov matnini yozing.")
    if len(text) > 150:
        return await m.reply("❌ Maqtov juda uzun (150 belgidan oshmasin).")
        
    db("INSERT INTO v5_praises(to_uid, from_uid, text, ts) VALUES(?, ?, ?, ?)", (to_user.id, from_user.id, text, int(time.time())))
    
    # Guruhda ko'rsatamiz
    await m.reply(f"📝 <b>{html.escape(from_user.full_name)}</b> {html.escape(to_user.full_name)} ni maqtadi:\n\n💬 «{html.escape(text)}»")
    
    # Maqtalgan odamga shaxsiy xabar
    try:
        await m.bot.send_message(
            to_user.id,
            f"🎉 Sizni <b>{html.escape(m.chat.title or 'guruh')}</b> guruhida <b>{html.escape(from_user.full_name)}</b> maqtadi:\n\n💬 «{html.escape(text)}»"
        )
    except Exception:
        swallow()

# =====================================================================
# GURUHIMNI SOZLASH (Admin uchun)
# =====================================================================
@router.message(F.text == "⚙️ Guruhimni sozlash", F.chat.type == "private")
async def btn_group_settings_new(m: Message, bot: Bot):
    rows = db("SELECT chat_id, title FROM groups ORDER BY title").fetchall()
    if not rows:
        return await m.answer("Bot hali hech qaysi guruhda ishlamagan.")

    kb = InlineKeyboardBuilder()
    plain_groups = []
    for r in rows[:10]:  # Faqat dastlabki 10 tasini ko'rsatamiz (API limitlaridan qochish uchun)
        cid_s = str(r["chat_id"])
        title = r["title"] or "Nomsiz guruh"
        if cid_s.startswith("-100"):
            kb.button(text=title[:30], url=f"https://t.me/c/{cid_s[4:]}/1")
        else:
            plain_groups.append(html.escape(title))
    kb.adjust(1)
    kb.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="menu:back_to_main"))

    extra = ("\n\nOddiy guruhlar:\n• " + "\n• ".join(plain_groups)) if plain_groups else ""
    await m.answer(
        "⚙️ <b>Guruhimni sozlash</b>\n\n"
        "Sozlamalarni o'zgartirmoqchi bo'lgan guruhga o'tib, <code>/sozlama</code> buyrug'ini yuboring:" + extra,
        reply_markup=kb.as_markup()
    )

@router.callback_query(F.data == "menu:back_to_main")
async def cb_menu_back(cb: CallbackQuery):
    # Eski xabarni o'chirib, yangi menyu qaytaramiz
    try:
        await cb.message.delete()
    except Exception:
        swallow()
    await cb.message.answer("Asosiy menyu:", reply_markup=main_reply_kb())
    await cb.answer()


# =====================================================================
# PREMIUM (VIP) TUGMASI
# =====================================================================
@router.message(F.text == "👑 Premium (VIP)", F.chat.type == "private")
async def btn_premium(m: Message, bot: Bot):
    me = await bot.me()
    # Mavjud premium handleriga havola beramiz (agar bo'lsa)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💎 Premium olish", url=f"https://t.me/{me.username}?start=prem")],
        [InlineKeyboardButton(text="💎 Guruh Premiumi", callback_data="prem:group_info")]
    ])
    
    text = (
        "👑 <b>Premium (VIP) imkoniyatlari</b>\n\n"
        "Premium obuna orqali siz quyidagilarga ega bo'lasiz:\n"
        "• 💎 Ismingiz yonida maxsus belgi\n"
        "• 🎁 Kunlik bonus +50% ko'proq\n"
        "• 🎲 Zar va o'yinlarda limit oshadi\n"
        "• 🚫 Reklamalarsiz foydalanish\n\n"
        "Obuna narxi: <b>75 Stars (⭐)</b> / 30 kun."
    )
    await m.answer(text, reply_markup=kb)

# =====================================================================
# YORDAM / QO'LLAB-QUVVATLASH
# =====================================================================
@router.callback_query(F.data == "prem:group_info")
async def cb_prem_group_info(cb: CallbackQuery, bot: Bot):
    """Odam admin bo'lgan guruhlarni ko'rsatadi; tanlansa guruh premiumi taklifi ochiladi."""
    me = await bot.me()
    rows = db("SELECT chat_id, title FROM groups ORDER BY title LIMIT 40").fetchall()
    kb = InlineKeyboardBuilder()
    found = 0
    for r in rows:
        try:
            cm = await bot.get_chat_member(r["chat_id"], cb.from_user.id)
        except Exception:
            continue
        if cm.status in ("creator", "administrator"):
            name = (r["title"] or str(r["chat_id"]))[:30]
            kb.button(text=f"💎 {name}", url=f"https://t.me/{me.username}?start=gprem{r['chat_id']}")
            found += 1
    kb.adjust(1)
    if found:
        await cb.message.answer(
            "💎 <b>Guruh premiumi</b>\n\nQaysi guruh uchun premium olmoqchisiz? Guruhni tanlang 👇",
            reply_markup=kb.as_markup(),
        )
    else:
        await cb.message.answer(
            "💎 <b>Guruh premiumi</b>\n\n"
            "Siz admin bo'lgan guruh topilmadi.\n"
            "1) Botni guruhingizga qo'shing va admin qiling.\n"
            "2) Guruhda <code>/guruhpremium</code> yozing.\n"
            "🎁 Avval sinab ko'rish uchun guruhda <code>/sinov</code> (3 kun bepul)."
        )
    await cb.answer()


@router.message(F.text == "🆘 Yordam / Qo'llab-quvvatlash", F.chat.type == "private")
async def btn_support(m: Message, state: FSMContext):
    await state.set_state("waiting_support")
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Bekor qilish", callback_data="support:cancel")]])
    await m.answer(
        "🆘 <b>Qo'llab-quvvatlash xizmati</b>\n\n"
        "Muammoingiz yoki taklifingizni yozib qoldiring. Adminlarimiz tez orada javob berishadi:",
        reply_markup=kb
    )

@router.callback_query(F.data == "support:cancel")
async def cb_support_cancel(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.message.edit_text("❌ Bekor qilindi.")
    await cb.answer()

@router.message(StateFilter("waiting_support"), F.chat.type == "private")
async def process_support(m: Message, state: FSMContext, bot: Bot):
    admin_id = config.ADMIN_ID
    if not admin_id:
        return await m.answer("⚠️ Admin belgilanmagan. Iltimos, keyinroq urinib ko'ring.")
        
    await state.clear()
    await m.answer("✅ Xabaringiz adminlarga yuborildi. Tez orada javob olasiz!", reply_markup=main_reply_kb())
    
    # Adminga yuborish
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Javob berish", callback_data=f"support:reply:{m.from_user.id}")]
    ])
    
    try:
        await bot.send_message(
            admin_id,
            f"🆘 <b>Yangi murojaat!</b>\n\n"
            f"👤 Kimdan: {html.escape(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\n"
            f"💬 Xabar: {html.escape(m.text or '(matnsiz xabar)')}\n",
            reply_markup=kb
        )
    except Exception:
        swallow()

@router.callback_query(F.data.startswith("support:reply:"))
async def cb_support_reply(cb: CallbackQuery, state: FSMContext):
    if cb.from_user.id != config.ADMIN_ID:
        return await cb.answer("Faqat admin uchun.", show_alert=True)
        
    target_uid = int(cb.data.split(":")[2])
    await state.set_state("waiting_admin_reply")
    await state.update_data(target_uid=target_uid)
    
    await cb.message.answer(f"✍️ Foydalanuvchiga (<code>{target_uid}</code>) yubormoqchi bo'lgan javobingizni yozing:")
    await cb.answer()

@router.message(StateFilter("waiting_admin_reply"), F.chat.type == "private")
async def process_admin_reply(m: Message, state: FSMContext, bot: Bot):
    if m.from_user.id != config.ADMIN_ID:
        return
        
    data = await state.get_data()
    target_uid = data.get("target_uid")
    if not target_uid:
        return await m.answer("Xatolik: foydalanuvchi topilmadi.")
        
    if not m.text:
        return await m.answer("Iltimos, javob matnini yuboring.")

    await state.clear()
    try:
        await bot.send_message(
            target_uid,
            f"📩 <b>Admin javobi:</b>\n\n{html.escape(m.text)}"
        )
        await m.answer("✅ Javobingiz foydalanuvchiga yuborildi.")
    except Exception as e:
        await m.answer(f"❌ Xatolik: {e}")

@router.message(F.text == "?? Admin panel", F.chat.type == "private")
async def btn_admin_panel(m: Message):
    if m.from_user.id != config.ADMIN_ID:
        return
    from handlers.admin_tugma import main_menu_kb, main_menu_text
    await m.answer(await main_menu_text(), reply_markup=main_menu_kb())
