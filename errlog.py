# -*- coding: utf-8 -*-
"""errlog.py -- jim yutilgan xatolarni logga yozadi.

Oldin:  except Exception: pass   (xato butunlay yo'qolardi)
Endi:   except Exception: swallow()   (kutilgan Telegram xatolari yashiriladi,
                                       qolganlari logs/bot.log ga yoziladi)
"""
import logging
import sys
import time

_IGNORE = (
    "message is not modified",
    "bot was blocked",
    "bot was kicked",
    "chat not found",
    "message to delete not found",
    "message can't be deleted",
    "message to edit not found",
    "message can't be edited",
    "message to be replied not found",
    "replied message not found",
    "user is deactivated",
    "query is too old",
    "not enough rights",
    "have no rights",
    "can't initiate conversation",
    "chat_write_forbidden",
    "forbidden",
)
_seen = {}


def swallow():
    """except blokining ichida chaqiriladi."""
    e = sys.exc_info()[1]
    if e is None:
        return
    msg = str(e).lower()
    if any(s in msg for s in _IGNORE):
        return
    key = repr(e)[:200]
    now = time.time()
    if now - _seen.get(key, 0) < 300:  # bir xil xato 5 daqiqada bir marta
        return
    if len(_seen) > 500:
        _seen.clear()
    _seen[key] = now
    logging.getLogger("yutilgan").warning(
        "Yutilgan xato: %r", e, exc_info=(type(e), e, e.__traceback__)
    )
