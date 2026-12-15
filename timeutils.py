from datetime import datetime, timedelta

import config
from config import TZ

# guruh premiumi: guruh id -> maxsus kunlik e'lon soati (extras.refresh_hours to'ldiradi)
HOURS = {}


def now_tz() -> datetime:
    return datetime.now(TZ)


def today_str() -> str:
    """Oddiy kalendar sanasi (Toshkent vaqti bilan)."""
    return now_tz().date().isoformat()


def daily_hour(chat_id=None) -> int:
    """Kunlik e'lon soati: oddiy guruhda config.DAILY_HOUR, premium guruh o'zgartirgan bo'lsa — o'sha."""
    if chat_id is None:
        return config.DAILY_HOUR
    return HOURS.get(chat_id, config.DAILY_HOUR)


def activity_day(chat_id=None) -> str:
    """Faollik qaysi 'kun'ga yozilishini aytadi.

    Kunlik g'olib daily_hour (odatda 20:00) da e'lon qilinadi. Shundan keyingi faollik
    ERTANGI kunga hisoblanadi, shuning uchun shu soatdan keyin sana bir kunga oldinga suriladi.
    """
    n = now_tz()
    d = n.date()
    if n.hour >= daily_hour(chat_id):
        d += timedelta(days=1)
    return d.isoformat()
