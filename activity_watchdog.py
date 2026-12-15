# -*- coding: utf-8 -*-
"""activity_watchdog.py — guruh faollashganda o'yinlarga chorlaydi."""
import asyncio
import time
from collections import defaultdict
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# chat_id -> xabarlar soni
_msg_counts = defaultdict(int)
_last_activity = {}
_last_sent_game = {}

async def activity_loop(bot: Bot):
    """Har 10 daqiqada tekshiradi. Agar guruhda 50+ xabar yozilgan bo'lsa va o'yin 2 soatdan beri tashlanmagan bo'lsa, taklif yuboradi."""
    while True:
        await asyncio.sleep(600)  # 10 daqiqa kutish
        now = time.time()
        for chat_id, count in list(_msg_counts.items()):
            if count >= 50:
                # O'yin taklifi oxirgi marta qachon yuborilgan?
                if now - _last_sent_game.get(chat_id, 0) > 7200:  # 2 soat
                    _last_sent_game[chat_id] = now
                    _msg_counts[chat_id] = 0  # Hisobni nolga tushirish
                    
                    kb = InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="🎮 O'yinlar menyusi", callback_data="menu:games")],
                        [InlineKeyboardButton(text="🧠 Viktorina", callback_data="g:quiz")],
                        [InlineKeyboardButton(text="🌸 Anime Viktorina", callback_data="g:anime_quiz")]
                    ])
                    try:
                        await bot.send_message(
                            chat_id,
                            "🔥 <b>Guruh juda faol!</b> Nega biroz dam olib, o'yin o'ynamaysiz? 😉\n"
                            "Quyidagi o'yinlardan birini tanlang:",
                            reply_markup=kb
                        )
                    except Exception:
                        pass
            else:
                # Faollik past bo'lsa, hisobni asta-sekin kamaytirish
                _msg_counts[chat_id] = max(0, count - 10)

# Bu funksiya xabarlarni sanash uchun (main.py da ulaymiz)
async def count_message(chat_id):
    _msg_counts[chat_id] += 1
