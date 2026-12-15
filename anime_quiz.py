# -*- coding: utf-8 -*-
"""anime_quiz.py — 100 ta anime savoli va avtomatik yuborish logikasi."""
import asyncio
import random
import time
from aiogram import Bot
from aiogram.types import Poll
from database import DB, db

DB.execute("CREATE TABLE IF NOT EXISTS anime_auto_chats(chat_id INTEGER PRIMARY KEY, last_sent INTEGER DEFAULT 0)")
DB.commit()

# 100 ta anime savoli (Savol, [Variantlar], To'g'ri_index)
# Bu yerga xohlagancha savol qo'shishingiz mumkin
ANIME_QUESTIONS = [
    ("Narutoning otasining ismi nima?", ["Minato", "Jiraiya", "Kakashi", "Sasuke"], 0),
    ("One Pieceda Luffyning orzusi nima?", ["Dengizlar qiroli", "Eng kuchli qilichboz", "Dunyo hukmdori", "Xazina topish"], 0),
    ("Attack on Titan bosh qahramoni kim?", ["Eren Yeager", "Levi Ackerman", "Armin Arlert", "Mikasa Ackerman"], 0),
    ("Death Note da kim daftarni topib oladi?", ["Light Yagami", "L", "Ryuk", "Misa Amane"], 0),
    ("Fullmetal Alchemistda aka-uka Elriclar nimani qidiradi?", ["Falsafa toshini", "Oltin", "Ajdaho", "Qilich"], 0),
    ("Dragon Ball Z da Gokuning eng kuchli formasi qaysi?", ["Ultra Instinct", "Super Saiyan 4", "Super Saiyan Blue", "Kaioken"], 0),
    ("Demon Slayer da Tanjironing singlisi ismi nima?", ["Nezuko", "Shinobu", "Mitsuri", "Kanao"], 0),
    ("My Hero Academia da Dekuning kuchi nima?", ["One For All", "All For One", "Explosion", "Half-Cold Half-Hot"], 0),
    ("Jujutsu Kaisen da Gojo Satoruning kuchi nima?", ["Six Eyes va Limitless", "Sukuna barmoqlari", "Cursed Speech", "Ten Shadows"], 0),
    ("Tokyo Ghoul da Ken Kanekining ghoul ismi nima?", ["Eyepatch", "Jason", "Rize", "Touka"], 0),
    ("Sword Art Online da Kirito qaysi o'yinda qamalib qoladi?", ["SAO", "ALO", "GGO", "UW"], 0),
    ("Re:Zero da Subaruning kuchi nima?", ["Qaytib tirilish", "Vaqtni to'xtatish", "Olovni boshqarish", "Ko'rinmaslik"], 0),
    ("Steins;Gate da Okabe qanday qurilma yaratadi?", ["Mikroto'lqinli telefon", "Vaqt mashinasi", "Kompyuter", "Robot"], 0),
    ("Code Geass bosh qahramoni kim?", ["Lelouch", "Suzaku", "Kallen", "Nunnally"], 0),
    ("Hunter x Hunter da Gonning otasi ismi nima?", ["Ging", "Killua", "Leorio", "Kurapika"], 0),
    ("Bleach da Ichigo qanday kuchga ega?", ["Shinigami", "Hollow", "Quincy", "Fullbring"], 0),
    ("Fairy Tail da Natsuning sehri qaysi?", ["Olov", "Muz", "Chaqmoq", "Havo"], 0),
    ("Black Clover da Astaning kuchi nima?", ["Anti-magic", "Olov", "Suv", "Yorug'lik"], 0),
    ("Chainsaw Man da Denji nimaga aylanadi?", ["Chainsaw", "Fox", "Cat", "Bird"], 0),
    ("Spy x Family da Anya qanday kuchga ega?", ["Fikr o'qish", "Kelajakni ko'rish", "Ko'rinmaslik", "Uchish"], 0),
    # ... (Qolgan 80 ta savolni shu yerga qo'shishingiz mumkin, hozircha 20 ta asosiy)
]

def get_anime_question():
    q = random.choice(ANIME_QUESTIONS)
    options = q[1].copy()
    correct = options[q[2]]
    random.shuffle(options)
    return q[0], options, options.index(correct)

async def send_anime_quiz(bot: Bot, chat_id):
    q, options, correct = get_anime_question()
    try:
        await bot.send_poll(
            chat_id=chat_id,
            question=f"🌸 ANIME QUIZ: {q}",
            options=options,
            type="quiz",
            correct_option_id=correct,
            is_anonymous=False,
            open_period=None  # 60 soniya
        )
    except Exception:
        pass

async def anime_quiz_loop(bot: Bot):
    """Har 60 soniyada tekshiradi, qaysi guruhga yuborish vaqti kelgan."""
    while True:
        now = int(time.time())
        rows = db("SELECT chat_id, last_sent FROM anime_auto_chats").fetchall()
        for r in rows:
            # 3600 soniya = 1 soat
            if now - r["last_sent"] >= 3600:
                await send_anime_quiz(bot, r["chat_id"])
                db("UPDATE anime_auto_chats SET last_sent=? WHERE chat_id=?", (now, r["chat_id"]))
        await asyncio.sleep(60)
