import logging

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message

import blocking
import config
from database import save_group
from guardplus import enforce_profanity
from state import known_groups


class BlockGate(BaseMiddleware):
    """🚫 Bloklangan odamning update'larini butunlay tashlab yuboradi.

    Shaxsiy chatda ham, guruhda ham bot unga javob bermaydi. Bot egasi
    hech qachon bloklanmaydi. Har bir odam `seen_users` ga yozib qo'yiladi —
    panelda @username orqali topish va bloklash uchun.
    """

    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        if user is not None and not getattr(user, "is_bot", False):
            try:
                if user.id != config.ADMIN_ID and blocking.is_blocked(
                    user.id, getattr(user, "username", "") or ""
                ):
                    if isinstance(event, CallbackQuery):
                        try:
                            await event.answer()
                        except Exception:
                            pass
                    return None
                blocking.remember(user)
            except Exception:
                logging.exception("BlockGate: tekshiruvda xato")  # bot ishlashda davom etsin
        return await handler(event, data)


class TrackGroups(BaseMiddleware):
    """Bot ko'rgan har bir guruhni bazaga yozib qo'yadi (reklama uchun kerak)."""

    async def __call__(self, handler, event, data):
        chat = getattr(event, "chat", None)
        if chat and chat.type in ("group", "supergroup") and chat.id not in known_groups:
            known_groups.add(chat.id)
            save_group(chat)
        if chat and chat.type in ("group", "supergroup") and (
            getattr(event, "new_chat_members", None) or getattr(event, "left_chat_member", None)
        ):
            from guardplus import clean_service  # 🧹 kirdi/chiqdi xabarlarini o'chirish (sozlama)

            await clean_service(event)
        return await handler(event, data)


class SwearGate(BaseMiddleware):
    """🤬 So'kinish/haqorat xabarlarini o'chiradi va oshib boruvchi mute beradi."""

    async def __call__(self, handler, event, data):
        bot = data.get("bot")
        if bot is not None and isinstance(event, Message):
            try:
                if await enforce_profanity(event, bot):
                    return None
            except Exception:
                logging.exception("SwearGate: tekshiruvda xato")
        return await handler(event, data)
