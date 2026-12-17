"""Barcha sozlamalar shu yerda. Maxfiy narsalar .env faylidan o'qiladi."""
import os
from datetime import timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# ----------------------------------------------------------- .env dan
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = _int("ADMIN_ID", 0)  # bot egasi (admin panel va chek tasdiqlash)
CARD_NUMBER = os.getenv("CARD_NUMBER", "").strip()
CARD_OWNER = os.getenv("CARD_OWNER", "").strip()
DONATION_GOAL = _int("DONATION_GOAL", 500000)  # so'm
STAR_SOM = _int("STAR_SOM", 200)  # 1 ⭐ taxminan necha so'm
DB_PATH = os.getenv("DB_PATH") or str(BASE_DIR / "bot.db")

# --------------------------------------------------------------- Mini App (web)
# Aiohttp server bot jarayonida ishga tushadi. Telegram WebApp tugmasi WEBAPP_URL ga ochiladi.
WEBAPP_ENABLED = os.getenv("WEBAPP_ENABLED", "1").strip().lower() not in ("0", "off", "false", "no")
WEBAPP_HOST = os.getenv("WEBAPP_HOST", "0.0.0.0").strip() or "0.0.0.0"
# Railway/hosting PORT ni beradi; lokalda WEBAPP_PORT ishlatiladi.
WEBAPP_PORT = _int("PORT", _int("WEBAPP_PORT", 8080))
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
WEBAPP_AUTH_MAX_AGE = _int("WEBAPP_AUTH_MAX_AGE", 86400)  # initData necha soniya amal qiladi
WEBAPP_SESSION_TTL = _int("WEBAPP_SESSION_TTL", 86400)  # ilova sessiyasi (soniya)
# Faqat lokal sinov uchun: Telegram bo'lmasa shu ID bilan kirish (ishlab chiqarishda 0 bo'lsin!)
WEBAPP_DEV_UID = _int("WEBAPP_DEV_UID", 0)

# -------------------------------------------------------- o'yin sozlamalari
START_COINS = 100
DAILY_BONUS = 50
VIP_AMOUNT = 50000  # shuncha so'm donat qilgan odam VIP (⭐) bo'ladi
COIN_PER_SOM = 100  # har 100 so'm = 1 coin
STARS_PACKS = (25, 50, 100, 250, 500, 1000)  # Stars donat paketlari (⭐)
POINT_COOLDOWN = 15  # soniya (faollik ballini spamdan himoya)
RPS_MAX = 8  # tosh-qaychi-qog'oz maksimal o'yinchi soni
RPS_TIMEOUT = 45  # soniya, har raundda tanlash vaqti
RPS_EXPIRE = 120  # soniya, o'yinchi to'lmasa o'yin bekor bo'ladi
DAILY_HOUR = 20  # kunlik e'lon vaqti (soat, Toshkent). Shundan keyingi faollik ertangi kunga yoziladi
DAILY_PRIZE = 100  # kun faoliga coin
WEEKLY_PRIZE = 500  # hafta faoliga coin (yakshanba)
MAX_WARNS = 3  # shuncha ogohlantirishdan keyin 1 kunga mute
TZ = timezone(timedelta(hours=5))  # Toshkent

# ------------------------------------------------------------ zaxira nusxa
# Baza necha soatda bir marta adminga (lichkaga) fayl qilib yuboriladi.
# 6 = kuniga 4 marta; 24 = kuniga 1 marta. 0 yoki manfiy bo'lsa 24 ga teng.
BACKUP_EVERY_HOURS = 6

# ------------------------------------------------- yangi: cheklovlar va vaqtlar
BOT_MAX_BET = 100  # botga qarshi tosh-qaychi-qog'ozda eng ko'p stavka
XO_LOBBY_EXPIRE = 120  # soniya, X-O da raqib topilmasa o'yin bekor bo'ladi
XO_TURN_TIMEOUT = 60  # soniya, X-O da yurish vaqti (o'tsa texnik mag'lubiyat)
DICE_DAILY_LIMIT = 10  # kuniga nechta zar/dart/slot... urinishi (hammasi birgalikda)
QUIZ_COOLDOWN = 60  # soniya, guruhda keyingi viktorina savoligacha
QUIZ_OPEN = 30  # soniya, savolga javob berish vaqti
QUIZ_DAILY_REWARDS = 10  # kuniga nechta to'g'ri javobga coin beriladi
SON_TIMEOUT = 180  # soniya, "sonni top" o'yini davomiyligi
SON_TRIES = 7  # "sonni top" da har kimga nechta urinish
MIN_TEXT_LEN = 3  # shundan qisqa xabarlar faollik ballini bermaydi
MAX_RECEIPT = 5_000_000  # chekdagi eng ko'p summa (so'm)

# ------------------------------------------------------------ chaqirish (/hamma, /adminlar)
CALL_ALL_ADMIN_ONLY = True  # True: /hamma ni faqat adminlar yozadi; False: hamma a'zo chaqira oladi
CALL_COOLDOWN = 120  # soniya, oddiy a'zo uchun ketma-ket chaqiriq oralig'i (adminlarga tegmaydi)
CALL_CHUNK = 40  # bitta xabarda nechta odam belgilanadi (Telegram chegarasi ~100)
CALL_MAX = 400  # bir chaqiriqda eng ko'pi bilan nechta odam
CALL_TEXT_MAX = 200  # chaqiriq izohining eng uzun hajmi
CALL_MARK = "\u200b"  # ko'rinmas belgi. Agar ishlamasa, "." deb o'zgartiring

# ------------------------------------------------------------------- mafia o'yini
MAFIA_MIN = 4  # eng kam o'yinchi
MAFIA_MAX = 20  # eng ko'p o'yinchi
MAFIA_LOBBY = 120  # soniya, odam yig'ish vaqti (boshlovchi oldinroq boshlay oladi)
MAFIA_NIGHT = 45  # soniya, tungi harakatlar
MAFIA_DAY = 60  # soniya, kunduzgi muhokama
MAFIA_VOTE = 40  # soniya, ovoz berish
MAFIA_MAX_BET = 500  # mafiada eng ko'p stavka
MAFIA_AFK_NIGHTS = 2  # shuncha tun ketma-ket harakat qilmagan rol egasi chiqariladi

# ------------------------------------------------------- 💎 PREMIUM (faqat ⭐ Stars bilan sotiladi, coinga emas)
PREMIUM_DAYS = 30  # obuna davri (Telegram obunalari uchun faqat 30 kun ruxsat etiladi)
PREMIUM_USER_STARS = 75  # odam premiumi narxi (⭐ / 30 kun)
PREMIUM_GROUP_STARS = 300  # guruh premiumi narxi (⭐ / 30 kun)
PREMIUM_BONUS_PCT = 50  # kunlik bonusga qo'shimcha foiz
PREMIUM_DICE_LIMIT = 15  # premium odam uchun zar/dart/slot kunlik limiti (oddiy: DICE_DAILY_LIMIT)
PREMIUM_TITLE_MAX = 16  # shaxsiy unvon eng ko'pi bilan necha belgi
GROUP_PREMIUM_QUIZ_MAX = 50  # premium guruh o'zi qo'sha oladigan savollar soni
GROUP_DAILY_HOUR_MIN = 12  # premium guruh kunlik e'lon soatini shu oraliqda tanlay oladi
GROUP_DAILY_HOUR_MAX = 23
PREMIUM_USER_SOM = PREMIUM_USER_STARS * STAR_SOM  # karta orqali to'lov narxi (so'm / 30 kun). Xohlasangiz o'zgartiring
PREMIUM_GROUP_SOM = PREMIUM_GROUP_STARS * STAR_SOM
CAPTCHA_TIMEOUT = 120  # soniya, yangi a'zo captchani yechmasa guruhdan chiqariladi

# ------------------------------------------------------------------- 📋 kunlik vazifalar
QUEST_GAMES_TARGET = 3  # boshqa odamlar bilan nechta o'yin
QUEST_GAMES_REWARD = 20
QUEST_QUIZ_TARGET = 2  # nechta to'g'ri viktorina javobi
QUEST_QUIZ_REWARD = 15
QUEST_MSG_TARGET = 20  # nechta xabar (faollik bali beradigan)
QUEST_MSG_REWARD = 10
QUEST_ALL_BONUS = 20  # uchalasi bajarilsa qo'shimcha mukofot


# ------------------------------------------------ 🏰 Mafiya: Taxtlar o'yini
TAXT_MIN = 5  # eng kam o'yinchi
TAXT_MAX = 12  # eng ko'p o'yinchi
TAXT_LOBBY = 120  # soniya, odam yig'ish vaqti (boshlovchi oldinroq boshlay oladi)
TAXT_NIGHT = 45  # soniya, tungi harakatlar (lichkada)
TAXT_DISCUSS = 60  # soniya, kunduzgi muhokama
TAXT_VOTE = 30  # soniya, Temir Taxt kengashida ovoz berish (muhokama bilan birga kun ~90 soniya)
TAXT_MAX_BET = 500  # eng ko'p stavka
TAXT_AFK_NIGHTS = 2  # shuncha tun ketma-ket harakat qilmagan rol egasi chiqariladi
TAXT_BURNS = 3  # Ajdarlar malikasi butun o'yinda necha marta «Dracarys» qila oladi (juda ko'p qilsangiz, u o'ta kuchli bo'ladi)
TAXT_MAX_ROUNDS = 12  # shuncha kun-tundan keyin hech kim yutmasa — durang, stavkalar qaytadi


# =============================================================== v3: jamiyat, o'sish, savdo
# --- 🏰 uylar jangi
HOUSE_ACTIVITY_POINTS = 1  # faol xabar uchun uyga ball
HOUSE_WIN_POINTS = 10  # o'yinda g'alaba uchun
HOUSE_QUIZ_POINTS = 3  # viktorinada to'g'ri javob uchun
HOUSE_DAILY_CAP = 150  # bir odam kuniga uyiga eng ko'pi bilan shuncha ball qo'sha oladi (soxta faollikdan himoya)
HOUSE_MIN_POINTS = 30  # haftada guruh bo'yicha shuncha ball bo'lmasa, «Hafta uyi» tanlanmaydi
HOUSE_BONUS_PCT = 10  # Hafta uyi a'zolariga kunlik bonus +10%

# --- 🏆 mavsum (oylik reyting): TOP-3 mukofoti (coin)
SEASON_PRIZES = (300, 200, 100)

# --- 🎁 konkurs
CONTEST_MIN_SEC = 300
CONTEST_MAX_SEC = 7 * 86400
CONTEST_MAX_COINS = 5000  # coin sovg'a boshlovchining O'Z hisobidan olinadi (coin yaratilmaydi)
CONTEST_MAX_WINNERS = 10

# --- 🎟 lotereya (👑 Pro)
LOTTERY_FEE_PCT = 10  # komissiya: coin yo'qoladi, iqtisodiyot sog'lom turadi
LOTTERY_MAX_TICKETS = 20
LOTTERY_MIN_PRICE = 10
LOTTERY_MAX_PRICE = 1000

# --- 🛒 guruh do'koni
SHOP_FREE_ITEMS = 5
SHOP_PREMIUM_ITEMS = 30
SHOP_MAX_PRICE = 100000
SHOP_REFUND_HOURS = 72  # xizmat buyurtmasi shuncha soatda bajarilmasa, coin avtomatik qaytadi

# --- 🥊 haftalik turnir (👑 Pro): kirish to'lovlaridan fond, TOP-3 bo'lishadi
TOURN_WIN_POINTS = 3
TOURN_FEE_PCT = 10  # komissiya (yo'qoladi)
TOURN_DAILY_WIN_CAP = 10  # bir odamning kuniga hisoblanadigan g'alabalari
TOURN_MIN_PLAYERS = 3
TOURN_MAX_FEE = 500

# --- 🤝 taklif tizimi (birlashtirilgan)
REF_POINTS = 30  # taklif qilingan odam shuncha faollik ball to'plasa, mukofot beriladi
REF_REWARD = 500  # har bir tasdiqlangan taklif uchun taklif qiluvchiga coin
REF_INVITEE_GIFT = 50  # taklif qilingan odamga kichik sovg'a (faollashganda)
REF_DAILY_CAP = 5  # bir odam kuniga eng ko'pi bilan shuncha taklif mukofoti oladi
REF_EXPIRE_DAYS = 14  # shu muddatda ball to'planmasa, taklif hisoblanmaydi
REF_MILESTONES = (1, 3, 5, 10)  # darajalar (progress shular bo'yicha ko'rsatiladi)
REF_PREMIUM_AT = 3  # shuncha taklifda birinchi Premium sovg'a
REF_PREMIUM_DAYS = 3  # 3 taklif uchun Premium kunlari
REF_TIER_COINS = {5: 2000, 10: 5000}  # qo'shimcha coin mukofotlari
REF_TIER_PREMIUM = {10: 7}  # qo'shimcha Premium kunlari

# --- 🎂 tug'ilgan kun
BDAY_GIFT = 100
BDAY_HOUR = 9  # tabrik shu soatdan keyin (Toshkent)

# --- 🗓 haftalik avtomatik tadbirlar (guruh o'zi yoqadi: /hafta on)
WEEKLY_HOUR = 19  # Toshkent vaqti; kunlik 20:00 e'loni bilan to'qnashmasin
WEEKLY_RETRY_HOURS = 4  # 19:00–23:00 oralig'ida qayta urinish (qulf bo'lsa ham)
WEEKLY_LOTTERY_PRICE = 50  # oddiy guruhlar uchun qat'iy chipta narxi
WEEKLY_LOTTERY_HOURS = 24  # lotereya davomiyligi
WEEKLY_CONTEST_PREMIUM_DAYS = 3  # yakshanba konkursi: har bir g'olibga Premium kunlari
WEEKLY_CONTEST_COINS = 300  # Premium o'chirilgan bo'lsa, coin sovg'a
WEEKLY_CONTEST_HOURS = 18  # yakshanba 19:00 -> dushanba 13:00 (kunlik e'lon bilan to'qnashmaydi)

# --- 📊 bot egasiga haftalik DM hisobot (o'tgan to'liq hafta)
OWNER_REPORT_WEEKDAY = 0  # dushanba
OWNER_REPORT_HOUR = 10  # Toshkent vaqti

# --- coin yaratadigan mukofotlar uchun KUNLIK LIMIT (guruh bo'yicha). Limit tugasa, mukofot ertaga beriladi/berilmaydi
MINT_DAILY_CAP = {"referral": 5000, "birthday": 500, "season": 1000, "weekly": 1000, "weekly_premium": 100}

# --- 👑 Pro va sinov
PRO_GROUP_STARS = 600  # Pro narxi (⭐ / 30 kun)
TRIAL_DAYS = 3  # har bir guruhga bir marta bepul premium
TRIAL_MIN_USERS = 5  # sinov uchun guruhda kamida shuncha faol a'zo bo'lsin

# --- 🛠 admin vositalari
FLOOD_MSGS = 6  # shuncha xabardan ko'p ...
FLOOD_SECS = 8  # ... shuncha soniyada = flood
FLOOD_MUTE_MIN = 5
SWEAR_MUTE_STEPS = (1, 5, 15, 30, 60, 180, 360, 720, 1440, 4320, 10080)  # so'kinganlarga mute (daqiqada): 1m, 5m, 15m, ...
WORDS_MAX = 100  # guruh bo'yicha taqiqlangan so'zlar soni
WEEKLY_REPORT_HOUR = 21  # premium guruhga yakshanba kuni avtomatik hisobot soati
BCAST_DELAY = 1.0  # ommaviy xabarlar orasidagi pauza (soniya) — Telegram limitiga tushmaslik uchun
