"""Oddiy o'yinlar: zar/dart/..., viktorina, son topish, haqiqat-jasorat. Va "O'yinlar" menyusi."""
from errlog import swallow
import asyncio
import logging
import random
import time

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message, PollAnswer
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from database import add_coins, ensure_user, use_limit
from extras import cq_questions, dice_limit, is_group_premium, quest_add, stat_add
from kino_data import KINO
from quiz_data import QUIZ
from state import guess, polls, quiz_bags, quiz_last
from utils import display, spawn

router = Router()

# ---------------------------------------------- TELEGRAM'NING TAYYOR O'YINLARI
DICE = {"zar": "🎲", "dart": "🎯", "basket": "🏀", "futbol": "⚽", "bowling": "🎳", "slot": "🎰"}
WIN = {"🎲": {6}, "🎯": {6}, "🏀": {4, 5}, "⚽": {3, 4, 5}, "🎳": {6}, "🎰": {64}}
REWARD = {"🎲": 5, "🎯": 20, "🏀": 10, "⚽": 10, "🎳": 15, "🎰": 100}


async def _dice_reward(bot: Bot, chat_id, user, emoji, msg, left):
    try:
        await asyncio.sleep(4)  # animatsiya tugashini kutamiz
        if msg.dice.value in WIN[emoji]:
            add_coins(chat_id, user.id, REWARD[emoji])
            await bot.send_message(
                chat_id,
                f"🎉 {display(chat_id, user)} yutdi! +{REWARD[emoji]} 🪙 "
                f"(bugun qolgan urinish: {left})",
            )
    except Exception:
        logging.exception("Zar natijasi xatosi")


async def roll_dice(bot: Bot, chat_id, user, emoji):
    """Urinish bo'lsa None, kunlik limit tugagan bo'lsa xabar matnini qaytaradi."""
    ensure_user(chat_id, user)
    limit = dice_limit(user.id)  # 💎 premium: 10 o'rniga 15
    left = use_limit(chat_id, user.id, "dice", limit)
    if left is None:
        return (
            f"🎲 Bugungi {limit} ta urinishingiz tugadi. "
            "Ertaga qaytib keling!" + ("" if limit > config.DICE_DAILY_LIMIT else " 💎 Premium bilan limit oshadi: /premium")
        )
    msg = await bot.send_dice(chat_id, emoji=emoji)
    spawn(_dice_reward(bot, chat_id, user, emoji, msg, left))
    return None


@router.message(Command(*DICE.keys()))
async def cmd_dice(m: Message, command: CommandObject, bot: Bot):
    err = await roll_dice(bot, m.chat.id, m.from_user, DICE[command.command])
    if err:
        await m.reply(err)


# ---------------------------------------------------------------- VIKTORINA
def _draw(chat_id, tag, pool):
    """Savollarni aralashtirib beradi: hamma savol aylanib chiqmaguncha takrorlanmaydi.
    pool: {savol_id: (savol, to'g'ri, [xatolar])}"""
    key = (chat_id, tag)
    bag = [i for i in quiz_bags.get(key, []) if i in pool]  # o'chirilgan savollar tushib qoladi
    if not bag:
        bag = list(pool)
        random.shuffle(bag)
    qid = bag.pop()
    quiz_bags[key] = bag
    return pool[qid]


def next_question(chat_id, kind="quiz"):
    if kind == "kino":
        return _draw(chat_id, "kino", dict(enumerate(KINO)))
    if is_group_premium(chat_id):  # 💎 premium guruhning o'z savollari (taxminan 40% holatda)
        custom = dict(cq_questions(chat_id))
        if custom and random.random() < 0.4:
            return _draw(chat_id, "custom", custom)
    return _draw(chat_id, "quiz", dict(enumerate(QUIZ)))


async def send_quiz(bot: Bot, chat_id, kind="quiz"):
    """Savol yuborilsa None, juda erta bo'lsa — xabar matnini qaytaradi. kind: quiz yoki kino."""
    if kind == "kino" and not KINO:
        return "🎬 Kino savollari topilmadi (kino_data.py)."
    wait = config.QUIZ_COOLDOWN - (time.time() - quiz_last.get(chat_id, 0))
    if wait > 0:
        return f"⏳ Keyingi savol {int(wait) + 1} soniyadan keyin."
    quiz_last[chat_id] = time.time()
    q, right, wrong = next_question(chat_id, kind)
    options = [right] + list(wrong)
    random.shuffle(options)
    correct = options.index(right)
    try:
        sent = await bot.send_poll(
            chat_id,
            question=f"{'🎬' if kind == 'kino' else '🧠'} {q}",
            options=options,
            type="quiz",
            correct_option_id=correct,
            is_anonymous=False,
        )
    except Exception:
        quiz_last.pop(chat_id, None)
        raise
    polls[sent.poll.id] = {"chat": chat_id, "correct": correct, "ts": time.time(), "kind": kind}
    return None


@router.message(Command("viktorina"))
async def cmd_quiz(m: Message, bot: Bot):
    err = await send_quiz(bot, m.chat.id)
    if err:
        await m.reply(err)


@router.message(Command("kino"))
async def cmd_kino(m: Message, bot: Bot):
    err = await send_quiz(bot, m.chat.id, "kino")
    if err:
        await m.reply(err)


@router.poll_answer()
async def on_poll_answer(pa: PollAnswer, bot: Bot):
    info = polls.get(pa.poll_id)
    if not info or pa.user is None or pa.option_ids != [info["correct"]]:
        return
    if time.time() - info["ts"] > config.QUIZ_OPEN + 5:  # vaqt tugagan
        return
    ensure_user(info["chat"], pa.user)
    left = use_limit(info["chat"], pa.user.id, "quiz", config.QUIZ_DAILY_REWARDS)
    if left is None:
        # Limit tugagan: statistika yozilsin, lekin coin berilmasin.
        try:
            stat_add(info["chat"], pa.user.id, "quiz", plays=1, wins=1)
            if info.get("kind") == "kino":
                stat_add(info["chat"], pa.user.id, "kino", plays=1, wins=1)
            quest_add(info["chat"], pa.user.id, "quiz")
            from v3 import house_add
            house_add(info["chat"], pa.user.id, config.HOUSE_QUIZ_POINTS)
        except Exception:
            logging.exception("Viktorina statistikasi yozilmadi (limit)")
        await bot.send_message(
            info["chat"],
            f"? {display(info['chat'], pa.user)} to'g'ri javob berdi!\n"
            f"?? Bugungi viktorina mukofoti limiti tugadi ({config.QUIZ_DAILY_REWARDS}/{config.QUIZ_DAILY_REWARDS}). Coin endi berilmaydi."
        )
        return
    add_coins(info["chat"], pa.user.id, 10)
    try:  # statistika, vazifa va yutuqlar uchun (o'yinni hech qachon buzmasin)
        stat_add(info["chat"], pa.user.id, "quiz", plays=1, wins=1)
        if info.get("kind") == "kino":
            stat_add(info["chat"], pa.user.id, "kino", plays=1, wins=1)
        quest_add(info["chat"], pa.user.id, "quiz")
        from v3 import house_add
        house_add(info["chat"], pa.user.id, config.HOUSE_QUIZ_POINTS)
    except Exception:
        logging.exception("Viktorina statistikasi yozilmadi")
    await bot.send_message(
        info["chat"],
        f"? {display(info['chat'], pa.user)} to'g'ri javob berdi! +10 ?? (qolgan mukofot: {left})"
    )


# --------------------------------------------------------------- SON TOPISH
async def son_expire(bot: Bot, chat_id, g):
    await asyncio.sleep(config.SON_TIMEOUT)
    if guess.get(chat_id) is g:
        guess.pop(chat_id, None)
        try:
            await bot.send_message(chat_id, f"⌛ Vaqt tugadi. Men {g['n']} sonini o'ylagan edim.")
        except Exception:
            swallow()


async def start_son(bot: Bot, chat_id):
    if chat_id in guess:
        return "Bu chatda o'yin allaqachon boshlangan. 1 dan 100 gacha son yozing!"
    g = {"n": random.randint(1, 100), "tries": {}}
    guess[chat_id] = g
    try:
        await bot.send_message(
            chat_id,
            "🔢 Men 1 dan 100 gacha son o'yladim. Kim birinchi topadi? Son yozing! (+30 🪙)\n"
            f"Har kimga {config.SON_TRIES} ta urinish, vaqt: {config.SON_TIMEOUT} soniya.",
        )
    except Exception:
        guess.pop(chat_id, None)
        raise
    spawn(son_expire(bot, chat_id, g))
    return None


@router.message(Command("son"))
async def cmd_son(m: Message, bot: Bot):
    err = await start_son(bot, m.chat.id)
    if err:
        await m.reply(err)


@router.message(F.chat.type == "private", F.text.regexp(r"^\d{1,3}$"))
async def private_son_guess(m: Message):
    """🔢 Lichkada «Son topish» o'yini: faqat o'yin ketayotganda raqamlarni qabul qiladi."""
    g = guess.get(m.chat.id)
    if not g:
        return
    text = (m.text or "").strip()
    n = int(text)
    if not 1 <= n <= 100:
        return
    uid = m.from_user.id
    used = g["tries"].get(uid, 0)
    if used >= config.SON_TRIES:
        return await m.reply(f"❌ Urinishlaringiz tugadi ({config.SON_TRIES} ta).")
    g["tries"][uid] = used + 1
    if n == g["n"]:
        guess.pop(m.chat.id, None)
        ensure_user(m.chat.id, m.from_user)
        add_coins(m.chat.id, uid, 30)
        return await m.reply(f"🎉 To'g'ri! Son <b>{n}</b> edi. +30 🪙")
    left = config.SON_TRIES - g["tries"][uid]
    hint = "📈 Kattaroq" if n < g["n"] else "📉 Kichikroq"
    await m.reply(hint + (f" (qolgan urinish: {left})" if left else " — urinishlaringiz tugadi"))


# ------------------------------------------------------ HAQIQAT YOKI JASORAT
TRUTHS = [
    "Eng katta sirlaringdan birini ayt.",
    "Hayotingdagi eng uyatli voqea qaysi?",
    "Guruhdagi kimni eng aqlli deb hisoblaysan?",
    "Oxirgi marta yolg'on gapirganing qachon va nima haqida?",
    "Eng yaxshi ko'rgan taomingni va nega ekanini ayt.",
    "Bolaligingdagi eng kulgili voqeani gapirib ber.",
    "Bir kunga ko'rinmas bo'lsang, nima qilarding?",
    "Telefoningdagi oxirgi rasm nima haqida?",
    "Eng katta qo'rquving nima?",
    "Hech kimga aytmagan orzuyingni ayt.",
]
DARES = [
    "Guruhga 10 soniyalik ovozli xabar bilan qo'shiq aytib ber.",
    "Keyingi 3 ta xabaringni faqat emojilar bilan yoz.",
    "Guruhdagi biror kishiga iltifot ayt.",
    "O'zingni bitta jumla bilan maqta.",
    "Ismingni teskari yozib ber.",
    "Guruhga eng kulgili stikeringni yubor.",
    "10 soniyada 5 ta hayvon nomini yoz.",
    "Bugun qilgan eng yaxshi ishingni yoz.",
    "Guruhga latifa aytib ber.",
    "Keyingi 5 daqiqa har xabaringni «Men eng zo'rman!» bilan boshla.",
]


async def send_truth_dare(bot: Bot, chat_id, user, kind):
    if kind == "truth":
        text = f"🎭 <b>Haqiqat</b> — {display(chat_id, user)} uchun:\n\n{random.choice(TRUTHS)}"
    else:
        text = f"🔥 <b>Jasorat</b> — {display(chat_id, user)} uchun:\n\n{random.choice(DARES)}"
    await bot.send_message(chat_id, text)


@router.message(Command("haqiqat"))
async def cmd_truth(m: Message, bot: Bot):
    await send_truth_dare(bot, m.chat.id, m.from_user, "truth")


@router.message(Command("jasorat"))
async def cmd_dare(m: Message, bot: Bot):
    await send_truth_dare(bot, m.chat.id, m.from_user, "dare")


# ------------------------------------------------------- "O'YINLAR" MENYUSI
def games_kb():
    kb = InlineKeyboardBuilder()
    kb.button(text="✊✌️✋ Tosh-Qaychi-Qog'oz", callback_data="g:tqq")
    kb.button(text="❌⭕ X-O", callback_data="g:xo")
    kb.button(text="🎭 Mafia", callback_data="g:mafia")
    kb.button(text="🏰 Taxtlar o'yini", callback_data="g:taxt")
    kb.button(text="🧠 Viktorina", callback_data="g:quiz")
    kb.button(text="🌸 Anime Viktorina", callback_data="g:anime_quiz")
    kb.button(text="🔢 Son topish", callback_data="g:son")
    kb.button(text="🎬 Kino viktorina", callback_data="g:kino")
    for emoji, key in (("🎲", "zar"), ("🎯", "dart"), ("🏀", "basket"),
                       ("⚽", "futbol"), ("🎳", "bowling"), ("🎰", "slot")):
        kb.button(text=f"{emoji} {key.capitalize()}", callback_data=f"g:d:{key}")
    kb.button(text="🎭 Haqiqat", callback_data="g:truth")
    kb.button(text="🔥 Jasorat", callback_data="g:dare")
    kb.button(text="⬅️ Menyu", callback_data="menu:home")
    kb.adjust(1, 3, 3, 3, 3, 2, 1)
    return kb.as_markup()


@router.callback_query(F.data.startswith("g:"))
async def cb_games(cb: CallbackQuery, bot: Bot):
    # import shu yerda: o'yin modullari bir-biriga bog'lanib qolmasligi uchun
    from handlers.rps import start_tqq
    from handlers.xo import start_xo
    from handlers.mafia import start_mafia
    from handlers.taxt import start_taxt

    chat = cb.message.chat
    parts = cb.data.split(":")
    act = parts[1]
    if chat.type == "private":
        from handlers.play import show_card, show_group_only

        ensure_user(chat.id, cb.from_user)
        if act in ("tqq", "xo"):
            return await show_card(cb, bot, act)
        if act in ("mafia", "taxt"):
            return await show_group_only(cb, bot, act)
        # qolgan o'yinlar (viktorina, son topish, zar, haqiqat...) lichkada ham ishlaydi
    if act == "d":
        err = await roll_dice(bot, chat.id, cb.from_user, DICE[parts[2]])
        return await cb.answer(err or "", show_alert=bool(err))
    err = None
    if act == "tqq":
        err = await start_tqq(bot, chat.id, cb.from_user, 0)
    elif act == "xo":
        err = await start_xo(bot, chat.id, cb.from_user, 0)
    elif act == "mafia":
        err = await start_mafia(bot, chat.id, cb.from_user, 0)
    elif act == "taxt":
        err = await start_taxt(bot, chat.id, cb.from_user, 0)
    elif act == "quiz":
        err = await send_quiz(bot, chat.id)
    elif act == "anime_quiz":
        from anime_quiz import send_anime_quiz
        await send_anime_quiz(bot, chat.id)
    elif act == "kino":
        err = await send_quiz(bot, chat.id, "kino")
    elif act == "son":
        err = await start_son(bot, chat.id)
    elif act in ("truth", "dare"):
        await send_truth_dare(bot, chat.id, cb.from_user, act)
    await cb.answer(err or "", show_alert=bool(err))
