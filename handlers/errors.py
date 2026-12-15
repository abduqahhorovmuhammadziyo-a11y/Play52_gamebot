from errlog import swallow
import html
import logging
import time

from aiogram import Bot, Router
from aiogram.types import ErrorEvent

import config
from state import last_alert

router = Router()


@router.errors()
async def on_error(ev: ErrorEvent, bot: Bot):
    logging.error("Handler xatosi", exc_info=ev.exception)
    cb = getattr(ev.update, "callback_query", None)
    if cb is not None:  # tugma bosilganda "aylanib turish" holatini to'xtatamiz
        try:
            await cb.answer("⚠️ Xatolik yuz berdi. Qayta urinib ko'ring.", show_alert=True)
        except Exception:
            swallow()
    if config.ADMIN_ID and time.time() - last_alert[0] > 60:
        last_alert[0] = time.time()
        try:
            await bot.send_message(
                config.ADMIN_ID,
                f"⚠️ <b>Bot xatosi</b>\n<code>{html.escape(repr(ev.exception)[:500])}</code>",
            )
        except Exception:
            swallow()
    return True
