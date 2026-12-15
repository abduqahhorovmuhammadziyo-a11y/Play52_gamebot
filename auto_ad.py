# -*- coding: utf-8 -*-
"""auto_ad.py — O'yinlar tugaganda avtomatik reklama chiqaruvchi fon vazifasi."""
from errlog import swallow
import asyncio
import logging
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from database import DB, db
from state import games

# Ad matni uchun baza
DB.execute("CREATE TABLE IF NOT EXISTS meta_ad(key TEXT PRIMARY KEY, value TEXT)")
DB.execute("INSERT OR IGNORE INTO meta_ad(key, value) VALUES('ad_text', '🎮 <b>O''yin yoqdimi? Bu botni o''z guruhingizga qo''shing!</b>')")
DB.execute("INSERT OR IGNORE INTO meta_ad(key, value) VALUES('ad_url', 'https://t.me/YOUR_BOT_USERNAME?startgroup=true')")
DB.commit()

def get_ad_data():
    text = db("SELECT value FROM meta_ad WHERE key='ad_text'").fetchone()
    url = db("SELECT value FROM meta_ad WHERE key='ad_url'").fetchone()
    return (text["value"] if text else ""), (url["value"] if url else "")

async def ad_watchdog(bot: Bot):
    """Har 5 soniyada o'yinlar holatini tekshiradi va yangi tugagan o'yinlarga reklama tashlaydi."""
    sent_games = set()  # Qaysi o'yinlarga reklama yuborilgani (takrorlanmasligi uchun)
    
    while True:
        try:
            for gid, g in list(games.items()):
                # O'yin tugagan bo'lsa va hali reklama yuborilmagan bo'lsa
                if g.get("state") in ("end", "cancelled") and gid not in sent_games:
                    sent_games.add(gid)
                    chat_id = g.get("chat")
                    if chat_id:
                        text, url = get_ad_data()
                        if text and url and "YOUR_BOT_USERNAME" not in url:
                            kb = InlineKeyboardMarkup(inline_keyboard=[
                                [InlineKeyboardButton(text="➕ Botni guruhga qo'shish", url=url)]
                            ])
                            try:
                                await bot.send_message(chat_id, text, reply_markup=kb, disable_notification=True)
                            except Exception:
                                swallow()
            # Xotira to'lib ketmasligi uchun eski gid larni tozalash
            if len(sent_games) > 1000:
                sent_games.clear()
        except Exception:
            logging.exception("auto_ad watchdog xatosi")
        await check_lobbies_for_join(bot)
        await asyncio.sleep(3)


# =====================================================================
# MAFIYA / TAXT LOBBI UCHUN KATTA QO'SHILISH TUGMASI
# =====================================================================
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# Qaysi guruhga qaysi xabar uchun tugma yuborilganini eslab qolamiz
_join_sent = set()

async def check_lobbies_for_join(bot):
    """Har 3 soniyada lobbilarni tekshiradi va qadalgan xabar ostiga tugma tashlaydi."""
    from state import games
    for gid, g in list(games.items()):
        if g.get("state") == "lobby" and g.get("msg"):
            chat_id = g.get("chat")
            msg_id = g.get("msg")
            gtype = g.get("type", "mafia")
            
            key = (chat_id, msg_id)
            if key in _join_sent:
                continue
                
            _join_sent.add(key)
            
            # O'yin turiga qarab callback ma'lumotini aniqlaymiz
            cb_data = f"mj:{gid}" if gtype == "mafia" else f"tj:{gid}"
            
            # Katta va ko'zga tashlanadigan tugma
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ O'YINGA QO'SHILISH", callback_data=cb_data)]
            ])
            
            try:
                # Tepaga qadalgan xabarga reply qilib, faqat shu tugmani tashlaymiz
                # (Bu xabar lobbi xabarining o'zidagi eski tugmalarni buzmaydi)
                await bot.send_message(
                    chat_id, 
                    "👇 <b>O'yinga qo'shilish uchun quyidagi tugmani bosing!</b>", 
                    reply_markup=kb, 
                    reply_to_message_id=msg_id,
                    disable_notification=True
                )
            except Exception as e:
                import logging
                logging.warning(f"Lobbi tugmasini yuborishda xato: {e}")


# =====================================================================
# QADALGAN XABARNING O'ZINI YANGILASH (KATTA QO'SHILISH TUGMASI BILAN)
# =====================================================================
async def replace_pinned_message(bot, chat_id, msg_id, gid, gtype):
    """Eski lobbi xabarini o'chirib, uning nusxasini katta tugma bilan qayta yuboradi va qadaydi."""
    try:
        # Eski xabarni nusxalash (copy_message matn va rasmlarni saqlab qoladi)
        sent = await bot.copy_message(
            chat_id=chat_id, 
            from_chat_id=chat_id, 
            message_id=msg_id
        )
        
        # Yangi xabar ostiga katta tugma qo'shish
        cb_data = f"mj:{gid}" if gtype == "mafia" else f"tj:{gid}"
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ O'YINGA QO'SHILISH", callback_data=cb_data)]
        ])
        
        # Tahrirlash orqali tugmani qo'shamiz
        await bot.edit_message_reply_markup(
            chat_id=chat_id, 
            message_id=sent.message_id, 
            reply_markup=kb
        )
        
        # Yangi xabarni qadaymiz
        await bot.pin_chat_message(
            chat_id=chat_id, 
            message_id=sent.message_id, 
            disable_notification=True
        )
        
        # Eskisini o'chiramiz (agar o'chirishga ruxsat bo'lsa)
        try:
            await bot.delete_message(chat_id=chat_id, message_id=msg_id)
        except Exception:
            pass
            
        # O'yin holatidagi msg_id ni yangilaymiz, shunda o'yin tugaganda yangi xabar o'chadi
        from state import games
        if gid in games:
            games[gid]["msg"] = sent.message_id
            
    except Exception as e:
        import logging
        logging.warning(f"Qadalgan xabarni yangilashda xato: {e}")
