"""/kunlik — adminlar uchun sinov e'loni."""
from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import Message

from tasks import post_daily
from utils import is_admin

router = Router()


@router.message(Command("kunlik"), F.chat.type.in_({"group", "supergroup"}))
async def cmd_daily_test(m: Message, bot: Bot):
    if not await is_admin(bot, m.chat.id, m.from_user.id):
        return await m.reply("⛔ Faqat adminlar uchun.")
    await post_daily(bot, m.chat.id, test=True)
