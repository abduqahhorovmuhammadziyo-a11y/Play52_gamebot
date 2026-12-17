# -*- coding: utf-8 -*-
"""admin_tugma.py — Bot egasi uchun TO'LIQ tugmali boshqaruv paneli."""
from errlog import swallow
import time
import html
import asyncio
from aiogram import Bot, F, Router
from aiogram.filters import Command, StateFilter
from aiogram.types import CallbackQuery, Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

import config
import v3
import v3ui
from database import db, add_coins, ensure_user
from extras import (
    add_group_premium,
    add_premium,
    fmt,
    is_group_premium,
    is_premium,
    left_text,
    premium_until,
)
from utils import is_admin
from game_addons import get_ad_badge, set_ad_badge
from database import DB
from miniapp.schema import analytics_summary, clear_app_ad, set_app_ad, get_app_ad, get_app_ads, add_app_ad, delete_app_ad

# Ad matni uchun jadval
DB.execute("CREATE TABLE IF NOT EXISTS meta_ad(key TEXT PRIMARY KEY, value TEXT)")
DB.commit()

router = Router()
ADMIN_ID = config.ADMIN_ID

def esc(text):
    return html.escape(str(text or ""))

async def check_admin(cb_or_msg) -> bool:
    uid = cb_or_msg.from_user.id if cb_or_msg.from_user else 0
    if uid != ADMIN_ID:
        if isinstance(cb_or_msg, CallbackQuery):
            await cb_or_msg.answer("⛔ Faqat bot egasi uchun.", show_alert=True)
        else:
            await cb_or_msg.answer("⛔ Faqat bot egasi uchun.")
        return False
    return True

# =====================================================================
# HOLATLAR (FSM)
# =====================================================================
class AdminStates(StatesGroup):
    bcast_wait = State()
    ad_text_wait = State()
    autoad_text_wait = State()
    gamead_text_wait = State()
    ad_url_wait = State()
    app_ad_photo_wait = State()
    app_ad_link_wait = State()
    contest_wait = State()
    coin_wait = State()
    premium_wait = State()
    bcast_users_wait = State()
    sub_add_wait = State()
    find_wait = State()
    grant_target_wait = State()
    block_wait = State()

# =====================================================================
# ASOSIY MENYU
# =====================================================================
def main_menu_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="📊 Statistika", callback_data="adm:stats")
    kb.button(text="📈 Haftalik hisobot", callback_data="adm:weeklyrep")
    kb.button(text="👥 Guruhlar", callback_data="adm:groups:0")
    kb.button(text="👤 Foydalanuvchilar", callback_data="adm:users:bot:0")
    kb.button(text="💎 Premium / Pro berish", callback_data="adm:grant")
    kb.button(text="🚫 Bloklash", callback_data="adm:blocks:0")
    kb.button(text="📢 Rassilka (guruhlarga)", callback_data="adm:bcast")
    kb.button(text="📨 Shaxsiy reklama (odamlarga)", callback_data="adm:bcast_users")
    kb.button(text="🎁 Konkurs o'tkazish", callback_data="adm:contest")
    kb.button(text="📢 Majburiy obuna", callback_data="adm:subs")
    kb.button(text="🏷 Reklama tugmasi (5k+)", callback_data="adm:adtext")
    kb.button(text="🎮 O'yin oxiridagi matn", callback_data="adm:gamead")
    kb.button(text="📢 Avto-Reklama (o'yinlarda)", callback_data="adm:autoad")
    kb.button(text="🌸 Avto-Anime Viktorina", callback_data="adm:anime")
    kb.button(text="?? Mini ilova reklama", callback_data="adm:appad")
    kb.button(text="💾 Baza nusxasi", callback_data="adm:backup")
    kb.adjust(2, 2, 2, 2, 2, 2, 2, 2)
    return kb.as_markup()

async def main_menu_text():
    from blocking import count_blocked

    users = db("SELECT COUNT(DISTINCT user_id) c FROM users").fetchone()["c"]
    try:
        bot_users = db("SELECT COUNT(*) c FROM bot_users").fetchone()["c"]
    except Exception:
        bot_users = 0
    groups = db("SELECT COUNT(*) c FROM groups").fetchone()["c"]
    p_users = db("SELECT COUNT(*) c FROM premium_users WHERE until > strftime('%s','now')").fetchone()["c"]
    p_groups = db("SELECT COUNT(*) c FROM premium_groups WHERE until > strftime('%s','now')").fetchone()["c"]

    return (
        "👑 <b>Bot Egasi Paneli</b>\n\n"
        f"👤 Foydalanuvchilar: <b>{users}</b>\n"
        f"👥 Guruhlar: <b>{groups}</b>\n"
        f"💎 Premium odamlar: <b>{p_users}</b>\n"
        f"💎 Premium guruhlar: <b>{p_groups}</b>\n"
        f"🚫 Bloklanganlar: <b>{count_blocked()}</b>\n\n"
        f"🏷 O'yinlardagi reklama: <b>Reklama. {esc(get_ad_badge())}</b>\n\n"
        "Kerakli bo'limni tanlang 👇"
    )

@router.message(Command("panel"), F.chat.type == "private")
async def cmd_panel(m: Message):
    if not await check_admin(m): return
    await m.answer(await main_menu_text(), reply_markup=main_menu_kb())

@router.callback_query(F.data == "adm:main")
async def cb_main(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.clear()
    try:
        await cb.message.edit_text(await main_menu_text(), reply_markup=main_menu_kb())
    except Exception:
        swallow()
    await cb.answer()

# =====================================================================
# STATISTIKA
# =====================================================================
def stats_text():
    from datetime import timedelta
    from timeutils import now_tz, today_str

    def one(sql, args=()):
        try:
            r = db(sql, args).fetchone()
            return r[0] if r and r[0] is not None else 0
        except Exception:
            return 0

    def f(n):
        return f"{int(n):,}".replace(",", " ")

    today = today_str()
    week = (now_tz().date() - timedelta(days=6)).isoformat()
    month = (now_tz().date() - timedelta(days=29)).isoformat()
    users = one("SELECT COUNT(DISTINCT user_id) FROM users")
    groups = one("SELECT COUNT(*) FROM groups")
    tu = one("SELECT COUNT(DISTINCT user_id) FROM activity WHERE day >= ?", (today,))
    tg = one("SELECT COUNT(DISTINCT chat_id) FROM activity WHERE day >= ?", (today,))
    wu = one("SELECT COUNT(DISTINCT user_id) FROM activity WHERE day >= ?", (week,))
    wg = one("SELECT COUNT(DISTINCT chat_id) FROM activity WHERE day >= ?", (week,))
    mu = one("SELECT COUNT(DISTINCT user_id) FROM activity WHERE day >= ?", (month,))
    mg = one("SELECT COUNT(DISTINCT chat_id) FROM activity WHERE day >= ?", (month,))
    don_c = one("SELECT COUNT(*) FROM donations")
    don_s = one("SELECT COALESCE(SUM(amount),0) FROM donations")
    don_7 = one("SELECT COALESCE(SUM(amount),0) FROM donations WHERE ts >= CAST(strftime('%s','now','-7 day') AS INTEGER)")
    don_30 = one("SELECT COALESCE(SUM(amount),0) FROM donations WHERE ts >= CAST(strftime('%s','now','-30 day') AS INTEGER)")
    st_c = one("SELECT COUNT(*) FROM premium_payments")
    st_s = one("SELECT COALESCE(SUM(stars),0) FROM premium_payments")
    pend = one("SELECT COUNT(*) FROM receipts WHERE status='pending'") + one(
        "SELECT COUNT(*) FROM premium_receipts WHERE status='pending'"
    )
    return (
        "📊 <b>Bot Statistikasi</b>\n\n"
        f"👤 Jami foydalanuvchi: <b>{f(users)}</b>\n"
        f"👥 Jami guruh: <b>{f(groups)}</b>\n\n"
        "🔥 <b>Faollik</b> (odam / guruh)\n"
        f"• Bugun: <b>{f(tu)}</b> / <b>{f(tg)}</b>\n"
        f"• 7 kun: <b>{f(wu)}</b> / <b>{f(wg)}</b>\n"
        f"• 30 kun: <b>{f(mu)}</b> / <b>{f(mg)}</b>\n\n"
        "💖 <b>Donat</b>\n"
        f"• Jami: <b>{f(don_s)}</b> so'm ({f(don_c)} ta)\n"
        f"• 7 kun: <b>{f(don_7)}</b> so'm\n"
        f"• 30 kun: <b>{f(don_30)}</b> so'm\n\n"
        "💎 <b>Premium (Stars)</b>\n"
        f"• To'lovlar: <b>{f(st_c)}</b> ta, jami <b>{f(st_s)}</b> ⭐\n\n"
        f"⏳ Tasdiq kutayotgan cheklar: <b>{f(pend)}</b>"
    )


@router.callback_query(F.data == "adm:stats")
async def cb_stats(cb: CallbackQuery):
    if not await check_admin(cb): return
    st = stats_text()
    kb = InlineKeyboardBuilder()
    kb.button(text="🔗 Referal statistikasi", callback_data="adm:refstats")
    kb.button(text="⬅️ Orqaga", callback_data="adm:main")
    kb.adjust(1)
    try:
        await cb.message.edit_text(st, reply_markup=kb.as_markup())
    except Exception:
        swallow()
    await cb.answer()


@router.callback_query(F.data == "adm:refstats")
async def cb_refstats(cb: CallbackQuery):
    """🔗 Referal: ro'yxatga olingan / tasdiqlangan / kutilayotgan va TOP-5."""
    if not await check_admin(cb): return
    tot = db(
        "SELECT COUNT(*) c, "
        "COALESCE(SUM(CASE WHEN rewarded=1 THEN 1 ELSE 0 END),0) r, "
        "COALESCE(SUM(CASE WHEN rewarded=0 THEN 1 ELSE 0 END),0) p "
        "FROM v5_ref"
    ).fetchone()
    top = db(
        "SELECT inviter, COUNT(*) c FROM v5_ref WHERE rewarded=1 "
        "GROUP BY inviter ORDER BY c DESC LIMIT 5"
    ).fetchall()
    lines = [
        "🔗 <b>Referal statistikasi</b>\n",
        f"📥 Ro'yxatga olingan: <b>{tot['c']}</b>",
        f"✅ Tasdiqlangan: <b>{tot['r']}</b>",
        f"⏳ Kutilayotgan: <b>{tot['p']}</b>",
    ]
    if top:
        lines.append("\n🏆 <b>TOP-5 taklif qiluvchi</b>")
        for i, r in enumerate(top, 1):
            lines.append(f"{i}. <code>{r['inviter']}</code> — {r['c']} ta")
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Orqaga", callback_data="adm:stats")
    kb.adjust(1)
    try:
        await cb.message.edit_text("\n".join(lines), reply_markup=kb.as_markup())
    except Exception:
        swallow()
    await cb.answer()


@router.callback_query(F.data == "adm:weeklyrep")
async def cb_weeklyrep(cb: CallbackQuery):
    """📊 Haftalik hisobotni ko'rish (egasiga DM har dushanba avtomatik ketadi)."""
    if not await check_admin(cb): return
    import owner_report

    kb = InlineKeyboardBuilder()
    kb.button(text="📨 Menga yuborish", callback_data="adm:weeklyrep_send")
    kb.button(text="⬅️ Orqaga", callback_data="adm:main")
    kb.adjust(1)
    try:
        await cb.message.edit_text(owner_report.build(), reply_markup=kb.as_markup())
    except Exception:
        swallow()
    await cb.answer()


@router.callback_query(F.data == "adm:weeklyrep_send")
async def cb_weeklyrep_send(cb: CallbackQuery, bot: Bot):
    if not await check_admin(cb): return
    import owner_report

    ok = await owner_report.send_now(bot)
    await cb.answer("✅ Yuborildi" if ok else "❌ Yuborilmadi (ADMIN_ID yoki blok?)", show_alert=not ok)

# =====================================================================
# REKLAMA MATNINI O'ZGARTIRISH (5K+)
# =====================================================================
@router.callback_query(F.data == "adm:adtext")
async def cb_adtext(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.ad_text_wait)
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Bekor qilish", callback_data="adm:main")
    await cb.message.answer(
        f"🏷 Hozirgi reklama matni: <b>Reklama. {esc(get_ad_badge())}</b>\n\n"
        "Yangi matnni yuboring (masalan: 10k+):",
        reply_markup=kb.as_markup()
    )
    await cb.answer()

@router.message(AdminStates.ad_text_wait)
async def process_adtext(m: Message, state: FSMContext):
    if not await check_admin(m): return
    if not m.text:
        return await m.answer("Iltimos, faqat matn yuboring.")
    set_ad_badge(m.text.strip())
    await state.clear()
    await m.answer(f"✅ Yangilandi: <b>Reklama. {esc(get_ad_badge())}</b>", reply_markup=main_menu_kb())

# =====================================================================
# GURUHLAR VA ULARNING SOZLAMALARI
# =====================================================================
@router.callback_query(F.data == "adm:backup")
async def cb_backup(cb: CallbackQuery, bot: Bot):
    if not await check_admin(cb): return
    await cb.answer("Nusxa tayyorlanmoqda...")
    import os
    import sqlite3
    import tempfile
    from aiogram.types import FSInputFile

    stamp = time.strftime("%Y-%m-%d_%H%M")
    path = os.path.join(tempfile.gettempdir(), f"bot-qolda-{stamp}.db")
    try:
        dst = sqlite3.connect(path)
        DB.backup(dst)
        dst.close()
        await bot.send_document(cb.from_user.id, FSInputFile(path), caption=f"💾 Baza nusxasi: {stamp}")
    except Exception as e:
        await cb.message.answer(f"❌ Nusxa olinmadi: <code>{esc(repr(e)[:300])}</code>")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass

@router.callback_query(F.data.startswith("adm:groups:"))
async def cb_groups(cb: CallbackQuery):
    if not await check_admin(cb): return
    page = int(cb.data.split(":")[2])
    limit, offset = 10, page * 10
    rows = db("SELECT chat_id, title FROM groups ORDER BY title LIMIT ? OFFSET ?", (limit, offset)).fetchall()
    total = db("SELECT COUNT(*) c FROM groups").fetchone()["c"]
    
    kb = InlineKeyboardBuilder()
    text = f"👥 <b>Guruhlar</b> ({offset+1}-{offset+len(rows)} / {total})\n\n"
    for r in rows:
        is_prem = is_group_premium(r["chat_id"])
        icon = "💎" if is_prem else "👥"
        kb.button(text=f"{icon} {esc(r['title'])[:25]}", callback_data=f"adm:g_info:{r['chat_id']}")
    kb.adjust(1)
    
    nav = []
    if page > 0: nav.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"adm:groups:{page-1}"))
    if offset + limit < total: nav.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"adm:groups:{page+1}"))
    if nav: kb.row(*nav)
    kb.row(InlineKeyboardButton(text="⬅️ Menyu", callback_data="adm:main"))
    
    try: await cb.message.edit_text(text, reply_markup=kb.as_markup())
    except Exception: swallow()
    await cb.answer()

async def _group_view(cid, bot):
    """Guruh kartasi: matn va tugmalar. Guruh topilmasa (None, None)."""
    row = db("SELECT title, weekly_on FROM groups WHERE chat_id=?", (cid,)).fetchone()
    if not row:
        return None, None

    is_prem = is_group_premium(cid)
    prem_txt = "✅ Ha" if is_prem else "❌ Yo'q"
    if is_prem:
        r = db("SELECT until FROM premium_groups WHERE chat_id=?", (cid,)).fetchone()
        if r and r["until"]:
            prem_txt += f" ({left_text(r['until'])})"

    pro_until = v3.pro_until(cid)
    pro_txt = f"✅ Ha ({left_text(pro_until)})" if pro_until > int(time.time()) else "❌ Yo'q"

    text = (
        "⚙️ <b>Guruh ma'lumoti</b>\n\n"
        f"📝 Nomi: <b>{esc(row['title'])}</b>\n"
        f"🆔 ID: <code>{cid}</code>\n"
        f"💎 Premium: <b>{prem_txt}</b>\n"
        f"👑 Pro: <b>{pro_txt}</b>\n"
        f"🗓 Haftalik tadbirlar: <b>{'✅ Yoqilgan' if row['weekly_on'] else '❌ O`chirilgan'}</b>\n"
    )
    kb = InlineKeyboardBuilder()
    try:
        link = await bot.create_chat_invite_link(cid, name="Admin panel")
        kb.button(text="🔗 Invite link", url=link.invite_link)
    except Exception:
        swallow()

    kb.button(text="💎 Premium berish", callback_data=f"adm:g_pref:group:{cid}")
    kb.button(text="👑 Pro berish", callback_data=f"adm:g_pref:pro:{cid}")
    kb.button(
        text="🗓 Haftalikni o'chirish" if row["weekly_on"] else "🗓 Haftalikni yoqish",
        callback_data=f"adm:g_week:{cid}",
    )
    kb.button(text="📢 Rassilka (shu guruhga)", callback_data=f"adm:bcast_g:{cid}")
    kb.button(text="⬅️ Orqaga", callback_data="adm:groups:0")
    kb.adjust(1)
    return text, kb.as_markup()


@router.callback_query(F.data.startswith("adm:g_info:"))
async def cb_group_info(cb: CallbackQuery, bot: Bot):
    if not await check_admin(cb): return
    cid = int(cb.data.split(":")[2])
    text, markup = await _group_view(cid, bot)
    if not text:
        return await cb.answer("Guruh topilmadi.", show_alert=True)
    try: await cb.message.edit_text(text, reply_markup=markup)
    except Exception: swallow()
    await cb.answer()


@router.callback_query(F.data.startswith("adm:g_week:"))
async def cb_group_week(cb: CallbackQuery, bot: Bot):
    """🗓 Bot egasi guruhda haftalik tadbirlarni markazdan yoqadi/o'chiradi."""
    if not await check_admin(cb): return
    cid = int(cb.data.split(":")[2])
    row = db("SELECT weekly_on FROM groups WHERE chat_id=?", (cid,)).fetchone()
    if not row:
        return await cb.answer("Guruh topilmadi.", show_alert=True)
    new = 0 if row["weekly_on"] else 1
    db("UPDATE groups SET weekly_on=? WHERE chat_id=?", (new, cid))
    text, markup = await _group_view(cid, bot)
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer("✅ Yoqildi" if new else "❌ O'chirildi")

# =====================================================================
# FOYDALANUVCHILAR
# =====================================================================
@router.callback_query(F.data.startswith("adm:users:"))
async def cb_users(cb: CallbackQuery):
    if not await check_admin(cb): return
    parts = cb.data.split(":")
    source = parts[2] if len(parts) > 3 else "bot"
    page = int(parts[3] if len(parts) > 3 else parts[2])
    limit, offset = 10, page * 10

    if source == "all":
        rows = db(
            "SELECT user_id, MAX(name) as name FROM users GROUP BY user_id ORDER BY MAX(rowid) DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        total = db("SELECT COUNT(DISTINCT user_id) c FROM users").fetchone()["c"]
        title = "?? Barcha foydalanuvchilar (guruh+bot)"
    else:
        source = "bot"
        rows = db(
            "SELECT user_id, name, username, source_title, joined_ts FROM bot_users ORDER BY joined_ts DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        total = db("SELECT COUNT(*) c FROM bot_users").fetchone()["c"]
        title = "?? Botdan foydalanuvchilar"

    kb = InlineKeyboardBuilder()
    text = f"<b>{title}</b> ({offset+1}-{min(offset+len(rows), total)} / {total})\n\n"
    if source == "bot":
        text += "<i>Bu ro'yxat botga /start bosgan odamlar. Qayta /start bossalar ham yangi yozuv qo'shilmaydi.</i>\n\n"

    for r in rows:
        uid = int(r["user_id"])
        is_prem = is_premium(uid)
        icon = "??" if is_prem else "??"
        name = (r["name"] or str(uid)).strip()
        label = f"{icon} {name[:25]}"
        kb.button(text=label, callback_data=f"adm:u_info:{uid}")

    kb.adjust(1)
    nav = []
    if page > 0: nav.append(InlineKeyboardButton(text="?? Oldingi", callback_data=f"adm:users:{source}:{page-1}"))
    if offset + limit < total: nav.append(InlineKeyboardButton(text="Keyingi ??", callback_data=f"adm:users:{source}:{page+1}"))
    if nav: kb.row(*nav)

    # source switch
    if source == "bot":
        kb.row(InlineKeyboardButton(text="?? Guruh+bot barcha userlar", callback_data="adm:users:all:0"))
    else:
        kb.row(InlineKeyboardButton(text="?? Faqat bot start bosganlar", callback_data="adm:users:bot:0"))
    kb.row(InlineKeyboardButton(text="?? @username / ID bo'yicha izlash", callback_data="adm:find"))
    kb.row(InlineKeyboardButton(text="?? Menyu", callback_data="adm:main"))
    try: await cb.message.edit_text(text, reply_markup=kb.as_markup())
    except Exception: swallow()
    await cb.answer()

# ------------------------------------------------------------------ IZlash
def _user_view(uid: int):
    """Foydalanuvchi kartasi: matn va tugmalar."""
    from blocking import is_blocked, name_of, username_of

    r = db("SELECT name FROM users WHERE user_id=? ORDER BY rowid DESC LIMIT 1", (uid,)).fetchone()
    name = (r["name"] if r else "") or name_of(uid) or "Noma'lum"
    uname = username_of(uid)
    coins = db("SELECT COALESCE(SUM(coins),0) s FROM users WHERE user_id=?", (uid,)).fetchone()["s"] or 0
    is_prem = is_premium(uid)

    prem_txt = "✅ Ha" if is_prem else "❌ Yo'q"
    if is_prem:
        prem_txt += f" ({left_text(premium_until(uid))})"
    blk = is_blocked(uid)

    text = (
        "👤 <b>Foydalanuvchi</b>\n\n"
        f"📝 Ism: <b>{esc(name)}</b>\n"
        f"🔗 Username: <b>{'@' + esc(uname) if uname else '—'}</b>\n"
        f"🆔 ID: <code>{uid}</code>\n"
        f"💰 Coin (jami): <b>{fmt(coins)}</b>\n"
        f"💎 Premium: <b>{prem_txt}</b>\n"
        f"🚫 Blok: <b>{'✅ Bloklangan' if blk else '❌ Yo`q'}</b>"
    )
    kb = InlineKeyboardBuilder()
    kb.button(text="💎 Premium berish", callback_data=f"adm:give_uprem:{uid}")
    if is_prem:
        kb.button(text="❌ Premiumni o'chirish", callback_data=f"adm:prem_off:{uid}")
    kb.button(text="➕ Coin qo'shish", callback_data=f"adm:addcoin:{uid}")
    if blk:
        kb.button(text="✅ Blokdan chiqarish", callback_data=f"adm:unblock:{uid}")
    else:
        kb.button(text="🚫 Bloklash", callback_data=f"adm:blocku:{uid}")
    kb.button(text="✉️ Xabar yuborish", url=f"tg://user?id={uid}")
    kb.button(text="⬅️ Orqaga", callback_data="adm:users:bot:0")
    kb.adjust(1)
    return text, kb.as_markup()


def _resolve_user(message):
    """Forward / @username / ID dan user_id topadi (0 — topilmadi)."""
    from blocking import find

    fu = _forward_user(message)
    if fu is not None:
        return fu.id
    uid, _uname, _name = find((message.text or "").strip())
    return uid


def _forward_user(message):
    origin = getattr(message, "forward_origin", None)  # Bot API 7.0+
    if origin is not None:
        return getattr(origin, "sender_user", None) or getattr(origin, "from_user", None)
    return getattr(message, "forward_from", None)


def _forward_chat(message):
    origin = getattr(message, "forward_origin", None)
    if origin is not None:
        return getattr(origin, "sender_chat", None) or getattr(origin, "chat", None)
    return getattr(message, "forward_from_chat", None)


@router.callback_query(F.data == "adm:find")
async def cb_find(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.find_wait)
    await cb.message.answer(
        "🔎 <b>Odamni izlash</b>\n\n"
        "@username yuboring, ID yozing yoki uning xabarini <b>forward</b> qiling.\n"
        "Bekor qilish: /bekor"
    )
    await cb.answer()


@router.message(AdminStates.find_wait)
async def process_find(m: Message, state: FSMContext):
    if not await check_admin(m): return
    uid = _resolve_user(m)
    if not uid:
        return await m.answer("❌ Topilmadi. @username to'g'riligini tekshiring yoki ID / forward yuboring.")
    await state.clear()
    text, markup = _user_view(uid)
    await m.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("adm:u_info:"))
async def cb_user_info(cb: CallbackQuery):
    if not await check_admin(cb): return
    uid = int(cb.data.split(":")[2])
    text, markup = _user_view(uid)
    try: await cb.message.edit_text(text, reply_markup=markup)
    except Exception: swallow()
    await cb.answer()

# =====================================================================
# KONKURS O'TKAZISH
# =====================================================================
@router.callback_query(F.data == "adm:contest")
async def cb_contest_menu(cb: CallbackQuery):
    if not await check_admin(cb): return
    kb = InlineKeyboardBuilder()
    groups = db("SELECT chat_id, title FROM groups ORDER BY title LIMIT 20").fetchall()
    for g in groups:
        kb.button(text=f"👥 {esc(g['title'])[:25]}", callback_data=f"adm:c_group:{g['chat_id']}")
    kb.button(text="⬅️ Orqaga", callback_data="adm:main")
    kb.adjust(1)
    try: await cb.message.edit_text("🎁 <b>Konkurs o'tkazish</b>\n\nQaysi guruhda o'tkazamiz?", reply_markup=kb.as_markup())
    except Exception: swallow()
    await cb.answer()

@router.callback_query(F.data.startswith("adm:c_group:"))
async def cb_contest_group(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    cid = int(cb.data.split(":")[2])
    await state.update_data(chat_id=cid)
    await state.set_state(AdminStates.contest_wait)
    await cb.message.answer("🎁 Format: <code>VAQT SOVG'A</code>\nMisol: <code>2h 500</code> yoki <code>1d x3 1000</code>\n\nBekor qilish: /bekor")
    await cb.answer()

@router.message(AdminStates.contest_wait)
async def process_contest_create(m: Message, state: FSMContext, bot: Bot):
    if not await check_admin(m): return
    data = await state.get_data()
    cid = data.get("chat_id")
    if not cid:
        await state.clear()
        return await m.answer("Xatolik. Qaytadan urinib ko'ring.")
        
    try:
        from handlers.fun import parse_contest
    except ImportError:
        return await m.answer("Xatolik: o'yin moduli topilmadi.")
        
    if not m.text:
        return await m.answer("Iltimos, konkurs shartlarini matn ko'rinishida yuboring.")
    p = parse_contest(m.text.strip())
    if p is None or isinstance(p, str):
        return await m.answer(f"❌ {p or 'Format noto`g`ri.'}")
        
    sec, winners, rest = p
    coins, prize = v3.parse_prize(rest)
    if not prize: return await m.answer("❌ Sovg'a matnini yozing.")
    
    ensure_user(cid, m.from_user)
    cons = v3.contest_create(cid, m.from_user.id, m.from_user.full_name, prize, coins, winners, int(time.time()) + sec)
    if not cons: return await m.answer(f"❌ Sizda {fmt(coins)} 🪙 yo'q.")
        
    c = v3.contest_get(cons)
    try:
        sent = await bot.send_message(cid, v3ui.contest_text(c, 0), reply_markup=v3ui.contest_kb(cons, 0))
        db("UPDATE contests SET msg_id=? WHERE id=?", (sent.message_id, cons))
        await m.answer("✅ Konkurs guruhga yuborildi!")
    except Exception as e:
        await m.answer(f"❌ Xatolik: {e}")
    await state.clear()

# =====================================================================
# RASSILKA VA PREMIUM BERISH
# =====================================================================
@router.callback_query(F.data == "adm:bcast")
async def cb_bcast_all(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.bcast_wait)
    await state.update_data(targets="all")
    await cb.message.answer("📢 <b>Rassilka (Barcha guruhlarga)</b>\n\nXabar matnini yuboring.\nBekor qilish: /bekor")
    await cb.answer()

@router.callback_query(F.data.startswith("adm:bcast_g:"))
async def cb_bcast_one(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    cid = int(cb.data.split(":")[2])
    await state.set_state(AdminStates.bcast_wait)
    await state.update_data(targets=[cid])
    await cb.message.answer(f"📢 <b>Rassilka (Guruh ID: {cid})</b>\n\nXabar matnini yuboring.\nBekor qilish: /bekor")
    await cb.answer()

@router.message(AdminStates.bcast_wait)
async def process_bcast(m: Message, state: FSMContext, bot: Bot):
    if not await check_admin(m): return
    data = await state.get_data()
    targets = data.get("targets", "all")
    if targets == "all":
        chats = db("SELECT chat_id FROM groups").fetchall()
        targets = [r["chat_id"] for r in chats]
    
    await m.answer(f"⏳ Rassilka boshlandi ({len(targets)} ta guruh)...")
    ok, err = 0, 0
    for cid in targets:
        try:
            await m.copy_to(cid)
            ok += 1
            await asyncio.sleep(0.1)
        except Exception:
            err += 1
    await m.answer(f"✅ Rassilka tugadi!\nMuvaffaqiyatli: {ok}\nXato: {err}")
    await state.clear()

@router.callback_query(F.data.startswith("adm:give_gprem:"))
async def cb_give_gprem(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    cid = int(cb.data.split(":")[2])
    await state.set_state(AdminStates.premium_wait)
    await state.update_data(kind="g", target=cid)
    await cb.message.answer("💎 Necha kunlik premium berilsin? Faqat raqam yozing (masalan: 30).\nBekor qilish: /bekor")
    await cb.answer()

@router.callback_query(F.data.startswith("adm:give_uprem:"))
async def cb_give_uprem(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    uid = int(cb.data.split(":")[2])
    await state.set_state(AdminStates.premium_wait)
    await state.update_data(kind="u", target=uid)
    await cb.message.answer("💎 Necha kunlik premium berilsin? Faqat raqam yozing (masalan: 30).\nBekor qilish: /bekor")
    await cb.answer()

@router.message(AdminStates.premium_wait)
async def process_premium_give(m: Message, state: FSMContext):
    if not await check_admin(m): return
    data = await state.get_data()
    kind, target = data.get("kind"), data.get("target")
    try:
        days = int((m.text or "").strip())
    except ValueError:
        return await m.answer("❌ Faqat raqam yozing (masalan: 30).")
    
    if kind == "u":
        until = add_premium(target, days)
        await m.answer(f"✅ Odamga {days} kunlik premium berildi! ({left_text(until)})", reply_markup=main_menu_kb())
    else:
        until = add_group_premium(target, days)
        await m.answer(f"✅ Guruhga {days} kunlik premium berildi! ({left_text(until)})", reply_markup=main_menu_kb())
    await state.clear()

@router.callback_query(F.data.startswith("adm:addcoin:"))
async def cb_addcoin(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    uid = int(cb.data.split(":")[2])
    await state.set_state(AdminStates.coin_wait)
    await state.update_data(uid=uid)
    await cb.message.answer("🪙 Nechta coin qo'shilsin? Faqat raqam yozing (masalan: 500).\nBekor qilish: /bekor")
    await cb.answer()

@router.message(AdminStates.coin_wait)
async def process_addcoin(m: Message, state: FSMContext):
    if not await check_admin(m): return
    data = await state.get_data()
    uid = data.get("uid")
    try:
        amount = int((m.text or "").strip())
    except ValueError:
        return await m.answer("❌ Faqat raqam yozing.")
        
    chats = db("SELECT chat_id FROM users WHERE user_id=?", (uid,)).fetchall()
    if not chats:
        return await m.answer("❌ Bu odam hech qaysi guruhda yo'q.")
        
    for r in chats:
        add_coins(r["chat_id"], uid, amount)
        
    await m.answer(f"✅ {amount} 🪙 qo'shildi (barcha guruhlariga).", reply_markup=main_menu_kb())
    await state.clear()

@router.message(Command("bekor"))
async def cmd_bekor(m: Message, state: FSMContext):
    if not await check_admin(m): return
    await state.clear()
    await m.answer("❌ Amal bekor qilindi.", reply_markup=main_menu_kb())

# =====================================================================
# SHAXSIY REKLAMA
# =====================================================================
@router.callback_query(F.data == "adm:bcast_users")
async def cb_bcast_users(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.bcast_users_wait)
    
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Bekor qilish", callback_data="adm:main")
    
    await cb.message.answer(
        "📨 <b>Shaxsiy reklama yuborish</b>\n\n"
        "Bu reklama barcha guruhlarda ro'yxatdan o'tgan odamlarning <b>shaxsiy chatiga</b> boradi.\n"
        "Diqqat: Telegram cheklovlariga tushib qolmaslik uchun har bir odamga ketma-ket yuboriladi.\n\n"
        "Xabar matnini (yoki rasmni izohi bilan) yuboring:",
        reply_markup=kb.as_markup()
    )
    await cb.answer()

@router.message(AdminStates.bcast_users_wait)
async def process_bcast_users(m: Message, state: FSMContext, bot: Bot):
    if not await check_admin(m): return
    
    users = db("SELECT DISTINCT user_id FROM users").fetchall()
    total = len(users)
    
    await state.clear()
    status_msg = await m.answer(f"⏳ Shaxsiy reklama boshlandi... (0/{total})")
    
    ok, err = 0, 0
    for i, r in enumerate(users, 1):
        uid = r["user_id"]
        try:
            await m.copy_to(uid)
            ok += 1
            await asyncio.sleep(0.05)
        except Exception:
            err += 1
            
        if i % 20 == 0:
            try:
                await status_msg.edit_text(f"⏳ Yuborilmoqda... ({i}/{total})\n✅ Muvaffaqiyatli: {ok}\n❌ Xato: {err}")
            except Exception:
                swallow()
                
    try:
        await status_msg.edit_text(f"✅ <b>Shaxsiy reklama tugadi!</b>\n\nJami: {total}\nMuvaffaqiyatli: {ok}\nXato (bloklaganlar): {err}", reply_markup=main_menu_kb())
    except Exception:
        swallow()

# =====================================================================
# AVTOMATIK REKLAMANI SOZLASH
# =====================================================================
def _autoad_view():
    text = db("SELECT value FROM meta_ad WHERE key='ad_text'").fetchone()
    url = db("SELECT value FROM meta_ad WHERE key='ad_url'").fetchone()
    kb = InlineKeyboardBuilder()
    kb.button(text="✏️ Matnni o'zgartirish", callback_data="adm:autoad_text")
    kb.button(text="🔗 Havolani o'zgartirish", callback_data="adm:autoad_url")
    kb.button(text="⬅️ Orqaga", callback_data="adm:main")
    kb.adjust(1)
    body = (
        f"📢 <b>O'yinlardagi Avto-Reklama</b>\n\n"
        f"<b>Hozirgi matn:</b>\n{text['value'] if text else 'Yo`q'}\n\n"
        f"<b>Hozirgi havola:</b>\n{esc(url['value']) if url else 'Yo`q'}"
    )
    return body, kb.as_markup()

@router.callback_query(F.data == "adm:autoad")
async def cb_autoad(cb: CallbackQuery):
    if not await check_admin(cb): return
    body, markup = _autoad_view()
    await cb.message.edit_text(body, reply_markup=markup)
    await cb.answer()

@router.callback_query(F.data == "adm:autoad_text")
async def cb_autoad_text(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.autoad_text_wait)
    await cb.message.answer("Yangi reklama matnini yuboring (HTML ruxsat etiladi):")
    await cb.answer()

@router.message(AdminStates.autoad_text_wait)
async def process_autoad_text(m: Message, state: FSMContext):
    if not await check_admin(m): return
    if not m.text:
        return await m.answer("Iltimos, faqat matn yuboring.")
    db("INSERT OR REPLACE INTO meta_ad(key, value) VALUES('ad_text', ?)", (m.html_text,))
    await state.clear()
    body, markup = _autoad_view()
    await m.answer(f"✅ Reklama matni yangilandi.\n\n{body}", reply_markup=markup)

@router.callback_query(F.data == "adm:autoad_url")
async def cb_autoad_url(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.ad_url_wait)
    await cb.message.answer("Yangi havolani yuboring (masalan: https://t.me/botingiz?startgroup=true):")
    await cb.answer()

@router.message(AdminStates.ad_url_wait)
async def process_autoad_url(m: Message, state: FSMContext):
    if not await check_admin(m): return
    url = (m.text or "").strip()
    if not url.startswith("https://t.me/"):
        return await m.answer("Iltimos, to'g'ri havola kiriting (https://t.me/ bilan boshlanishi kerak).")
    db("INSERT OR REPLACE INTO meta_ad(key, value) VALUES('ad_url', ?)", (url,))
    await state.clear()
    body, markup = _autoad_view()
    await m.answer(f"✅ Reklama havolasi yangilandi.\n\n{body}", reply_markup=markup)

# =====================================================================
# AVTO-ANIME VIKTORINA SOZLAMALARI
# =====================================================================
@router.callback_query(F.data == "adm:anime")
async def cb_anime_menu(cb: CallbackQuery):
    if not await check_admin(cb): return
    chats = db("SELECT a.chat_id, g.title FROM anime_auto_chats a LEFT JOIN groups g ON g.chat_id=a.chat_id").fetchall()
    
    text = "🌸 <b>Avto-Anime Viktorina</b>\n\n"
    if chats:
        text += "Hozir yoqilgan guruhlar:\n"
        for c in chats:
            text += f"• {c['title'] or c['chat_id']}\n"
    else:
        text += "Hozircha hech qaysi guruhda yoqilmagan.\n"
        
    kb = InlineKeyboardBuilder()
    groups = db("SELECT chat_id, title FROM groups ORDER BY title").fetchall()
    for g in groups:
        is_on = any(c["chat_id"] == g["chat_id"] for c in chats)
        icon = "🟢" if is_on else "⚪️"
        kb.button(text=f"{icon} {esc(g['title'])[:20]}", callback_data=f"adm:anime_toggle:{g['chat_id']}")
    
    kb.button(text="⬅️ Orqaga", callback_data="adm:main")
    kb.adjust(1)
    await cb.message.edit_text(text, reply_markup=kb.as_markup())
    await cb.answer()

@router.callback_query(F.data.startswith("adm:anime_toggle:"))
async def cb_anime_toggle(cb: CallbackQuery):
    if not await check_admin(cb): return
    cid = int(cb.data.split(":")[2])
    
    exists = db("SELECT 1 FROM anime_auto_chats WHERE chat_id=?", (cid,)).fetchone()
    if exists:
        db("DELETE FROM anime_auto_chats WHERE chat_id=?", (cid,))
        await cb.answer("O'chirildi ❌")
    else:
        db("INSERT INTO anime_auto_chats(chat_id, last_sent) VALUES(?, 0)", (cid,))
        await cb.answer("Yoqildi ✅ (har 1 soatda)")
        
    # Menyuni yangilash
    await cb_anime_menu(cb)


# =====================================================================
# O'YIN OXIRIDAGI KICHIK REKLAMA MATNINI SOZLASH
# =====================================================================
DB.execute("CREATE TABLE IF NOT EXISTS v5_game_ad_text(id INTEGER PRIMARY KEY, text TEXT)")
DB.execute("INSERT OR IGNORE INTO v5_game_ad_text(id, text) VALUES(1, '🎮 <b>Gamebot orqali 30 ga yaqin o''yinni guruhingizda o''ynang!</b>')")
DB.commit()

@router.callback_query(F.data == "adm:gamead")
async def cb_gamead(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    r = db("SELECT text FROM v5_game_ad_text WHERE id=1").fetchone()
    kb = InlineKeyboardBuilder()
    kb.button(text="✏️ Matnni o'zgartirish", callback_data="adm:gamead_text")
    kb.button(text="❌ Bekor qilish (o'chirish)", callback_data="adm:gamead_off")
    kb.button(text="⬅️ Orqaga", callback_data="adm:main")
    kb.adjust(1)
    
    await cb.message.edit_text(
        f"📢 <b>O'yin oxiridagi kichik reklama</b>\n\n"
        f"<b>Hozirgi matn:</b>\n{r['text'] if r else 'O''chirilgan'}\n\n"
        f"Ushbu matn har bir o'yin tugagach, g'olib e'lon qilingandan so'ng chiqadi.",
        reply_markup=kb.as_markup()
    )
    await cb.answer()

@router.callback_query(F.data == "adm:gamead_text")
async def cb_gamead_text(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.gamead_text_wait)
    await cb.message.answer("Yangi reklama matnini yuboring (HTML ishlatsangiz bo'ladi):")
    await cb.answer()

@router.message(AdminStates.gamead_text_wait)
async def process_gamead_text(m: Message, state: FSMContext):
    if not await check_admin(m): return
    if not m.text:
        return await m.answer("Iltimos, faqat matn yuboring.")
    db("INSERT OR REPLACE INTO v5_game_ad_text(id, text) VALUES(1, ?)", (m.html_text,))
    await state.clear()
    await m.answer("✅ Reklama matni yangilandi.", reply_markup=main_menu_kb())

@router.callback_query(F.data == "adm:gamead_off")
async def cb_gamead_off(cb: CallbackQuery):
    if not await check_admin(cb): return
    db("DELETE FROM v5_game_ad_text WHERE id=1")
    await cb.answer("Reklama o'chirildi", show_alert=True)
    await cb_gamead(cb, None) # Yangilash




# =====================================================================
# MINI ILOVA REKLAMASI (tepada almashinadigan banner)
# =====================================================================
def _app_ads_text():
    ads = get_app_ads(20)
    lines = ["?? <b>Mini ilova reklamalari</b>\n",
             "Bu reklamalar mini ilovada tepada (shaxsiy hamyon yonida) almashib turadi.",
             "Rasm ustiga bosilganda foydalanuvchi berilgan linkka o'tadi.\n"]
    if not ads:
        lines.append("Hozircha reklama yo'q.")
    else:
        lines.append(f"Faol reklamalar: <b>{len(ads)}</b>\n")
        for i, a in enumerate(ads, 1):
            title = esc(a.get('title') or 'Reklama')
            link = esc(a.get('link') or '')
            lines.append(f"{i}. <b>{title}</b>\n   ID: <code>{a.get('id')}</code>\n   {link}")
    lines.append("\nYangi reklama: avval rasm yuboring, keyin link yuboring.")
    return "\n".join(lines)


def _app_ads_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="? Reklama qo'shish", callback_data="adm:appad_add")
    kb.button(text="?? Reklama o'chirish", callback_data="adm:appad_delmenu")
    kb.button(text="?? Hammasini tozalash", callback_data="adm:appad_clear")
    kb.button(text="?? Orqaga", callback_data="adm:main")
    kb.adjust(1)
    return kb.as_markup()


@router.callback_query(F.data == "adm:appad")
async def cb_appad(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.clear()
    try:
        await cb.message.edit_text(_app_ads_text(), reply_markup=_app_ads_kb(), disable_web_page_preview=True)
    except Exception:
        await cb.message.answer(_app_ads_text(), reply_markup=_app_ads_kb(), disable_web_page_preview=True)
    await cb.answer()


@router.callback_query(F.data == "adm:appad_add")
async def cb_appad_add(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.app_ad_photo_wait)
    await state.update_data(app_ad_photo="")
    kb = InlineKeyboardBuilder()
    kb.button(text="? Bekor qilish", callback_data="adm:appad")
    kb.adjust(1)
    await cb.message.answer(
        "?? <b>Yangi mini ilova reklamasi</b>\n\n"
        "1/2. Reklama <b>rasmini</b> yuboring (foto sifatida).\n"
        "Keyingi qadamda link so'raladi.",
        reply_markup=kb.as_markup()
    )
    await cb.answer()


@router.message(AdminStates.app_ad_photo_wait)
async def process_appad_photo(m: Message, state: FSMContext):
    if not await check_admin(m): return
    if not m.photo:
        return await m.answer("Iltimos, reklama rasmini <b>foto</b> ko'rinishida yuboring.")
    file_id = m.photo[-1].file_id
    await state.update_data(app_ad_photo=file_id)
    await state.set_state(AdminStates.app_ad_link_wait)
    await m.answer(
        "2/2. Endi reklama <b>linkini</b> yuboring.\n\n"
        "Masalan: <code>https://t.me/kanal</code> yoki <code>https://example.com</code>\n"
        "Bekor qilish: /bekor"
    )


@router.message(AdminStates.app_ad_link_wait)
async def process_appad_link(m: Message, state: FSMContext):
    if not await check_admin(m): return
    link = (m.text or "").strip()
    if not (link.startswith("http://") or link.startswith("https://") or link.startswith("tg://")):
        return await m.answer("Link noto'g'ri. http://, https:// yoki tg:// bilan boshlansin.")
    data = await state.get_data()
    photo = data.get("app_ad_photo") or ""
    if not photo:
        await state.clear()
        return await m.answer("Rasm topilmadi. Qaytadan boshlang.", reply_markup=_app_ads_kb())
    ad_id = add_app_ad(photo, link, "Hamkor taklif")
    await state.clear()
    await m.answer(
        f"? Reklama qo'shildi (ID: <code>{ad_id}</code>).\n"
        "Mini ilovada reklama almashib ko'rinadi (Railway deploy yangilangach).",
        reply_markup=_app_ads_kb()
    )


@router.callback_query(F.data == "adm:appad_delmenu")
async def cb_appad_delmenu(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    ads = get_app_ads(20)
    if not ads:
        await cb.answer("O'chirish uchun reklama yo'q.", show_alert=True)
        return
    kb = InlineKeyboardBuilder()
    for a in ads:
        title = (a.get('title') or 'Reklama')[:20]
        kb.button(text=f"?? {a['id']} ? {title}", callback_data=f"adm:appad_del:{a['id']}")
    kb.button(text="?? Orqaga", callback_data="adm:appad")
    kb.adjust(1)
    await cb.message.edit_text("Qaysi reklamani o'chiramiz?", reply_markup=kb.as_markup())
    await cb.answer()


@router.callback_query(F.data.startswith("adm:appad_del:"))
async def cb_appad_del(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    try:
        ad_id = int(cb.data.split(":")[-1])
    except Exception:
        return await cb.answer("Xato ID", show_alert=True)
    delete_app_ad(ad_id)
    await cb.answer("O'chirildi")
    try:
        await cb.message.edit_text(_app_ads_text(), reply_markup=_app_ads_kb(), disable_web_page_preview=True)
    except Exception:
        await cb.message.answer(_app_ads_text(), reply_markup=_app_ads_kb(), disable_web_page_preview=True)


@router.callback_query(F.data == "adm:appad_clear")
async def cb_appad_clear(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    clear_app_ad()
    await cb.answer("Hammasi tozalandi", show_alert=True)
    try:
        await cb.message.edit_text(_app_ads_text(), reply_markup=_app_ads_kb(), disable_web_page_preview=True)
    except Exception:
        await cb.message.answer(_app_ads_text(), reply_markup=_app_ads_kb(), disable_web_page_preview=True)
# =====================================================================
# MAJBURIY OBUNA (KANALLAR)
# =====================================================================
def _subs_view():
    from subscription import MAX_CHANNELS, count_subs, get_channels

    rows = get_channels()
    text = "📢 <b>Majburiy obuna</b>\n\n"
    if rows:
        text += f"Kanallar: <b>{len(rows)}/{MAX_CHANNELS}</b>\n\n"
        for i, r in enumerate(rows, 1):
            text += f"{i}. <b>{esc(r['title'] or r['chat_id'])}</b> — 👥 {count_subs(r['chat_id'])} kishi\n"
        text += "\n<i>Kishi soni foydalanuvchilar tekshirilganda to'ldiriladi.</i>"
    else:
        text += "Hozircha majburiy kanal yo'q.\nObuna talab qilinmaydi — bot hamma uchun ochiq."
    kb = InlineKeyboardBuilder()
    if len(rows) < MAX_CHANNELS:
        kb.button(text="➕ Kanal qo'shish", callback_data="adm:subs_add")
    for r in rows:
        kb.button(text=f"🗑 {esc(r['title'] or r['chat_id'])[:25]}", callback_data=f"adm:subs_del:{r['chat_id']}")
    kb.button(text="⬅️ Orqaga", callback_data="adm:main")
    kb.adjust(1)
    return text, kb.as_markup()


@router.callback_query(F.data == "adm:subs")
async def cb_subs(cb: CallbackQuery):
    if not await check_admin(cb): return
    text, markup = _subs_view()
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer()


@router.callback_query(F.data == "adm:subs_add")
async def cb_subs_add(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.sub_add_wait)
    await cb.message.answer(
        "➕ <b>Majburiy kanal qo'shish</b>\n\n"
        "1) Kanalning <b>@username</b> ini yuboring, yoki\n"
        "2) Kanaldan istalgan xabarni <b>forward</b> qiling (yopiq kanal uchun).\n\n"
        "⚠️ Bot kanalda <b>admin</b> bo'lishi shart. Aks holda qo'shilmaydi.\n"
        "Bekor qilish: /bekor"
    )
    await cb.answer()


@router.message(AdminStates.sub_add_wait)
async def process_subs_add(m: Message, state: FSMContext, bot: Bot):
    if not await check_admin(m): return
    from subscription import MAX_CHANNELS, add_channel, channel_invite, get_channels, resolve_channel

    if len(get_channels()) >= MAX_CHANNELS:
        await state.clear()
        return await m.answer(f"❌ Maksimal {MAX_CHANNELS} ta kanal. Avval bittasini o'chiring.", reply_markup=main_menu_kb())

    chat, err = await resolve_channel(bot, m)
    if err:
        return await m.answer(f"❌ {err}")
    if chat is None:
        return await m.answer("❌ Kanal aniqlanmadi. @username yuboring yoki kanaldan xabar forward qiling.")
    if getattr(chat, "type", "") not in ("channel", "group", "supergroup"):
        return await m.answer("❌ Bu kanal emas. Faqat kanal yoki guruh qo'shish mumkin.")

    # Bot kanalda adminmi?
    try:
        me = await bot.me()
        member = await bot.get_chat_member(chat.id, me.id)
        if getattr(member, "status", "") not in ("administrator", "creator"):
            return await m.answer(
                "❌ Bot bu kanalda <b>admin emas</b>.\n"
                "Avval botni kanalga qo'shib, admin qiling — keyin qayta yuboring."
            )
    except Exception as e:
        return await m.answer(
            "❌ Botni kanalga qo'shib, <b>admin</b> qiling.\n"
            f"<i>{esc(str(e)[:150])}</i>"
        )

    if any(r["chat_id"] == chat.id for r in get_channels()):
        await state.clear()
        return await m.answer("ℹ️ Bu kanal allaqachon qo'shilgan.", reply_markup=main_menu_kb())

    link = await channel_invite(bot, chat)
    add_channel(chat.id, chat.title or str(chat.id), getattr(chat, "username", "") or "", link)
    await state.clear()
    await m.answer(
        f"✅ Kanal qo'shildi: <b>{esc(chat.title or chat.id)}</b>\n"
        f"🆔 <code>{chat.id}</code>\n\n"
        "<i>Kishi soni foydalanuvchilar tekshirilganda to'ldiriladi.</i>",
        reply_markup=main_menu_kb(),
    )


@router.callback_query(F.data.startswith("adm:subs_del:"))
async def cb_subs_del(cb: CallbackQuery):
    if not await check_admin(cb): return
    from subscription import remove_channel

    try:
        cid = int(cb.data.split(":")[2])
    except (IndexError, ValueError):
        return await cb.answer("Xatolik.", show_alert=True)
    remove_channel(cid)
    text, markup = _subs_view()
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer("🗑 Kanal o'chirildi")


# =====================================================================
# 💎 PREMIUM / PRO BERISH (tugmalar bilan — buyruq yozish shart emas)
# =====================================================================
GRANT_TITLES = {
    "user": "💎 Odamga Premium",
    "group": "💎 Guruhga Premium",
    "pro": "👑 Guruhga Pro",
}


def _grant_view():
    text = (
        "💎 <b>Premium / Pro berish</b>\n\n"
        "Bu yerda hamma narsa tugmalar bilan bajariladi:\n"
        "• <b>Odamga Premium</b> — bonus, unvon va shaxsiy imkoniyatlar\n"
        "• <b>Guruhga Premium</b> — guruh sozlamalari va hisobotlar\n"
        "• <b>Guruhga Pro</b> — Premium + turnir, lotereya, taklif tizimi\n\n"
        "Kimga berishni tanlang 👇"
    )
    kb = InlineKeyboardBuilder()
    kb.button(text="💎 Odamga Premium", callback_data="adm:g_kind:user")
    kb.button(text="💎 Guruhga Premium", callback_data="adm:g_kind:group")
    kb.button(text="👑 Guruhga Pro", callback_data="adm:g_kind:pro")
    kb.button(text="⬅️ Orqaga", callback_data="adm:main")
    kb.adjust(1)
    return text, kb.as_markup()


def _days_view(kind, target, label):
    text = (
        f"{GRANT_TITLES[kind]}\n\n"
        f"🎯 <b>{esc(label)}</b>\n"
        f"🆔 <code>{target}</code>\n\n"
        "Muddatni tanlang:"
    )
    kb = InlineKeyboardBuilder()
    for days in (7, 30, 90, 365):
        kb.button(text=f"{days} kun", callback_data=f"adm:g_days:{kind}:{target}:{days}")
    kb.button(text="❌ O'chirish (0)", callback_data=f"adm:g_days:{kind}:{target}:0")
    kb.button(text="⬅️ Orqaga", callback_data="adm:grant")
    kb.adjust(2, 2, 1, 1)
    return text, kb.as_markup()


def _apply_grant(kind, target, days):
    if kind == "user":
        return add_premium(target, days)
    if kind == "group":
        return add_group_premium(target, days)
    return v3.add_pro(target, days)


def _grant_prompt(kind):
    if kind == "user":
        return (
            "💎 <b>Odamga Premium</b>\n\n"
            "@username yuboring, ID yozing yoki odamning xabarini <b>forward</b> qiling.\n"
            "Bekor qilish: /bekor"
        )
    return (
        f"{GRANT_TITLES[kind]}\n\n"
        "Guruh <b>ID</b> sini yozing, ochiq guruhning <b>@username</b> ini yuboring "
        "yoki guruhdan xabarni <b>forward</b> qiling.\n"
        "Bekor qilish: /bekor"
    )


@router.callback_query(F.data == "adm:grant")
async def cb_grant(cb: CallbackQuery):
    if not await check_admin(cb): return
    text, markup = _grant_view()
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer()


@router.callback_query(F.data.startswith("adm:g_kind:"))
async def cb_grant_kind(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    kind = cb.data.split(":")[2]
    if kind not in GRANT_TITLES:
        return await cb.answer("Xatolik.", show_alert=True)
    await state.set_state(AdminStates.grant_target_wait)
    await state.update_data(grant_kind=kind)
    await cb.message.answer(_grant_prompt(kind))
    await cb.answer()


@router.callback_query(F.data.startswith("adm:g_pref:"))
async def cb_grant_pref(cb: CallbackQuery):
    """Guruh kartasidan to'g'ridan-to'g'ri muddat tanlash."""
    if not await check_admin(cb): return
    parts = cb.data.split(":")
    try:
        kind, cid = parts[2], int(parts[3])
    except (IndexError, ValueError):
        return await cb.answer("Xatolik.", show_alert=True)
    if kind not in GRANT_TITLES:
        return await cb.answer("Xatolik.", show_alert=True)
    row = db("SELECT title FROM groups WHERE chat_id=?", (cid,)).fetchone()
    label = (row["title"] if row else "") or str(cid)
    text, markup = _days_view(kind, cid, label)
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer()


async def _resolve_grant_target(message, kind, bot):
    """(target_id, label, xato). kind: user/group/pro."""
    from blocking import find

    if kind == "user":
        fu = _forward_user(message)
        if fu is not None:
            label = fu.full_name + (f" (@{fu.username})" if fu.username else "")
            return fu.id, label, None
        uid, uname, name = find((message.text or "").strip())
        if not uid:
            return 0, "", "❌ Odam topilmadi. @username, ID yoki uning xabarini forward qiling."
        label = (name or f"ID {uid}") + (f" (@{uname})" if uname else "")
        return uid, label, None

    chat = _forward_chat(message)
    if chat is not None:
        if getattr(chat, "type", "") in ("group", "supergroup"):
            return chat.id, chat.title or str(chat.id), None
        return 0, "", "❌ Bu guruh emas. Guruhdan xabar forward qiling."

    t = (message.text or "").strip()
    if t.startswith("@"):
        try:
            ch = await bot.get_chat(t)
        except Exception:
            return 0, "", "❌ Guruh topilmadi. @username to'g'riligini tekshiring."
        if getattr(ch, "type", "") not in ("group", "supergroup"):
            return 0, "", "❌ Bu guruh emas."
        return ch.id, ch.title or str(ch.id), None
    if t.lstrip("-").isdigit():
        cid = int(t)
        row = db("SELECT title FROM groups WHERE chat_id=?", (cid,)).fetchone()
        return cid, (row["title"] if row and row["title"] else str(cid)), None
    return 0, "", "❌ Guruh ID, @username yoki guruhdan xabar forward qiling."


@router.message(AdminStates.grant_target_wait)
async def process_grant_target(m: Message, state: FSMContext, bot: Bot):
    if not await check_admin(m): return
    data = await state.get_data()
    kind = data.get("grant_kind")
    if kind not in GRANT_TITLES:
        await state.clear()
        return await m.answer("Xatolik. Qaytadan urinib ko'ring.", reply_markup=main_menu_kb())

    target, label, err = await _resolve_grant_target(m, kind, bot)
    if err:
        return await m.answer(err)
    await state.clear()
    text, markup = _days_view(kind, target, label)
    await m.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("adm:g_days:"))
async def cb_grant_days(cb: CallbackQuery):
    if not await check_admin(cb): return
    parts = cb.data.split(":")
    try:
        kind, target, days = parts[2], int(parts[3]), int(parts[4])
    except (IndexError, ValueError):
        return await cb.answer("Xatolik.", show_alert=True)
    if kind not in GRANT_TITLES or days < 0:
        return await cb.answer("Xatolik.", show_alert=True)

    until = _apply_grant(kind, target, days)
    if days <= 0:
        result = "❌ <b>O'chirildi</b>"
    elif until:
        result = f"✅ <b>Berildi</b>\n{left_text(until).capitalize()}."
    else:
        result = "✅ Bajarildi."
    text = (
        f"{GRANT_TITLES[kind]}\n\n"
        f"🆔 <code>{target}</code>\n\n{result}"
    )
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Premium bo'limi", callback_data="adm:grant")
    kb.button(text="⬅️ Menyu", callback_data="adm:main")
    kb.adjust(1)
    try:
        await cb.message.edit_text(text, reply_markup=kb.as_markup())
    except Exception:
        swallow()
    await cb.answer("✅ Bajarildi" if days > 0 else "❌ O'chirildi")


@router.callback_query(F.data.startswith("adm:prem_off:"))
async def cb_premium_off(cb: CallbackQuery):
    if not await check_admin(cb): return
    try:
        uid = int(cb.data.split(":")[2])
    except (IndexError, ValueError):
        return await cb.answer("Xatolik.", show_alert=True)
    add_premium(uid, 0)
    text, markup = _user_view(uid)
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer("❌ Premium o'chirildi")


# =====================================================================
# 🚫 BLOKLASH (ID, @username yoki forward orqali)
# =====================================================================
def _block_key(key):
    """`u123` yoki `nusername` -> (user_id, username, name)."""
    import blocking

    if key.startswith("u") and key[1:].lstrip("-").isdigit():
        uid = int(key[1:])
        return uid, blocking.username_of(uid), blocking.name_of(uid)
    if key.startswith("n"):
        return 0, blocking.norm(key[1:]), ""
    return 0, "", ""


def _blocks_view(page=0):
    import blocking

    limit = 10
    rows = blocking.list_blocked(page * limit, limit)
    total = blocking.count_blocked()
    text = f"🚫 <b>Bloklangan odamlar</b>\n\nJami: <b>{total}</b>\n\n"
    if not rows:
        text += "Hozircha hech kim bloklanmagan.\n\nOdam bloklanganda bot unga <b>hech qanday</b> javob bermaydi."
    else:
        text += "Ochish uchun odamni tanlang:"

    kb = InlineKeyboardBuilder()
    for r in rows:
        title = r["name"] or "—"
        if r["username"]:
            title = f"@{r['username']} · {title}"
        if r["user_id"]:
            title += f" · {r['user_id']}"
        key = f"u{r['user_id']}" if r["user_id"] else f"n{r['username']}"
        kb.button(text=f"✅ {title}"[:60], callback_data=f"adm:blk_open:{key}")
    kb.adjust(1)

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"adm:blocks:{page-1}"))
    if (page + 1) * limit < total:
        nav.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"adm:blocks:{page+1}"))
    if nav:
        kb.row(*nav)
    kb.row(InlineKeyboardButton(text="➕ Bloklash", callback_data="adm:block_add"))
    kb.row(InlineKeyboardButton(text="⬅️ Menyu", callback_data="adm:main"))
    return text, kb.as_markup()


@router.callback_query(F.data.startswith("adm:blocks:"))
async def cb_blocks(cb: CallbackQuery):
    if not await check_admin(cb): return
    try:
        page = int(cb.data.split(":")[2])
    except (IndexError, ValueError):
        page = 0
    text, markup = _blocks_view(max(0, page))
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer()


@router.callback_query(F.data.startswith("adm:blk_open:"))
async def cb_block_open(cb: CallbackQuery):
    if not await check_admin(cb): return
    key = cb.data.split(":", 2)[2]
    uid, uname, name = _block_key(key)
    if not uid and not uname:
        return await cb.answer("Xatolik.", show_alert=True)
    text = (
        "🚫 <b>Bloklangan odam</b>\n\n"
        f"📝 Ism: <b>{esc(name or '—')}</b>\n"
        f"🔗 Username: <b>{'@' + esc(uname) if uname else '—'}</b>\n"
        f"🆔 ID: <code>{uid or '—'}</code>"
    )
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Blokdan chiqarish", callback_data=f"adm:unblk:{key}")
    kb.button(text="⬅️ Orqaga", callback_data="adm:blocks:0")
    kb.adjust(1)
    try:
        await cb.message.edit_text(text, reply_markup=kb.as_markup())
    except Exception:
        swallow()
    await cb.answer()


@router.callback_query(F.data.startswith("adm:unblk:"))
async def cb_unblock_key(cb: CallbackQuery):
    if not await check_admin(cb): return
    import blocking

    key = cb.data.split(":", 2)[2]
    uid, uname, _name = _block_key(key)
    blocking.unblock(uid, uname)
    text, markup = _blocks_view(0)
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer("✅ Blokdan chiqarildi")


@router.callback_query(F.data.startswith("adm:blocku:"))
async def cb_block_user(cb: CallbackQuery):
    if not await check_admin(cb): return
    import blocking

    try:
        uid = int(cb.data.split(":")[2])
    except (IndexError, ValueError):
        return await cb.answer("Xatolik.", show_alert=True)
    if uid == ADMIN_ID:
        return await cb.answer("❌ Bot egasini bloklab bo'lmaydi.", show_alert=True)
    blocking.block(uid)
    text, markup = _user_view(uid)
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer("🚫 Bloklandi")


@router.callback_query(F.data.startswith("adm:unblock:"))
async def cb_unblock_user(cb: CallbackQuery):
    if not await check_admin(cb): return
    import blocking

    try:
        uid = int(cb.data.split(":")[2])
    except (IndexError, ValueError):
        return await cb.answer("Xatolik.", show_alert=True)
    blocking.unblock(uid)
    text, markup = _user_view(uid)
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer("✅ Blokdan chiqarildi")


@router.callback_query(F.data == "adm:block_add")
async def cb_block_add(cb: CallbackQuery, state: FSMContext):
    if not await check_admin(cb): return
    await state.set_state(AdminStates.block_wait)
    await cb.message.answer(
        "🚫 <b>Bloklash</b>\n\n"
        "@username yuboring, ID yozing yoki odamning xabarini <b>forward</b> qiling.\n"
        "Bot egasini bloklab bo'lmaydi.\n"
        "Bekor qilish: /bekor"
    )
    await cb.answer()


@router.message(AdminStates.block_wait)
async def process_block_target(m: Message, state: FSMContext):
    if not await check_admin(m): return
    import blocking

    fu = _forward_user(m)
    if fu is not None:
        uid, uname, name = fu.id, blocking.norm(fu.username), fu.full_name
    else:
        uid, uname, name = blocking.find((m.text or "").strip())

    if not uid and not uname:
        return await m.answer(
            "❌ Topilmadi. @username to'g'riligini tekshiring yoki ID / forward yuboring."
        )
    if uid == ADMIN_ID:
        return await m.answer("❌ Bot egasini bloklab bo'lmaydi.")

    await state.clear()
    key = f"u{uid}" if uid else f"n{uname}"
    text = (
        "🚫 <b>Bloklashni tasdiqlang</b>\n\n"
        f"📝 Ism: <b>{esc(name or '—')}</b>\n"
        f"🔗 Username: <b>{'@' + esc(uname) if uname else '—'}</b>\n"
        f"🆔 ID: <code>{uid or '—'}</code>\n\n"
    )
    if not uid:
        text += (
            "<i>ID topilmadi: blok @username bo'yicha saqlanadi — "
            "odam botga yozganda javob olmaydi.</i>"
        )
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Bloklash", callback_data=f"adm:blk_do:{key}")
    kb.button(text="❌ Bekor qilish", callback_data="adm:main")
    kb.adjust(1)
    await m.answer(text, reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("adm:blk_do:"))
async def cb_block_do(cb: CallbackQuery):
    if not await check_admin(cb): return
    import blocking

    key = cb.data.split(":", 2)[2]
    uid, uname, name = _block_key(key)
    blocking.block(uid, uname, name)
    text, markup = _blocks_view(0)
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except Exception:
        swallow()
    await cb.answer("🚫 Bloklandi")
