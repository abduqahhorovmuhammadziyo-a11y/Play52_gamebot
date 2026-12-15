"""Botni ishga tushirish:   python main.py

Bu fayl ikki rejimda ishlaydi:
  * oddiy ishga tushirish (python main.py) — botni alohida jarayon sifatida yurgizadi va
    bot qulab tushsa, 5 soniyadan keyin uni QAYTA ishga tushiradi;
  * --child — botning o'zi (uni o'zingiz yurgizmaysiz, yuqoridagisi ishga tushiradi).
"""
import asyncio
import logging
import logging.handlers
import os
import subprocess
import sys
import time

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, BotCommandScopeChat

import config

EXIT_CONFIG = 78  # sozlama xatosi (token yo'q): qayta urinishning foydasi yo'q


def setup_logging(to_file=False):
    """Konsolga yozadi; to_file=True bo'lsa qulashlar va xatolar logs/bot.log fayliga ham yoziladi
    (fayl 1 MB dan oshsa aylantiriladi, 5 ta eski nusxa saqlanadi)."""
    handlers = [logging.StreamHandler()]
    if to_file:
        try:
            log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
            os.makedirs(log_dir, exist_ok=True)
            handlers.append(
                logging.handlers.RotatingFileHandler(
                    os.path.join(log_dir, "bot.log"), maxBytes=1_000_000, backupCount=5, encoding="utf-8"
                )
            )
        except OSError:
            pass  # papkaga yozib bo'lmasa, faqat konsolga yozamiz
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )

COMMANDS = [
    BotCommand(command="menu", description="Asosiy menyu"),
    BotCommand(command="hafta", description="Haftalik tadbirlar (admin)"),
    BotCommand(command="top", description="Eng faollar"),
    BotCommand(command="haftam", description="Mening haftalik statistikam"),
    BotCommand(command="haftasi", description="Foydalanuvchi haftasi (admin)"),
    BotCommand(command="profil", description="Mening profilim"),
    BotCommand(command="bonus", description="Kunlik bonus"),
    BotCommand(command="tqq", description="Tosh-qaychi-qog'oz (guruh yoki bot)"),
    BotCommand(command="xo", description="X-O o'yini (guruh yoki bot)"),
    BotCommand(command="mafia", description="Mafia (guruh yoki yakka rejim)"),
    BotCommand(command="mafiaqoida", description="Mafia qoidalari"),
    BotCommand(command="taxt", description="Taxtlar o'yini (guruh yoki yakka)"),
    BotCommand(command="uy", description="Taxtlar uyini tanlash"),
    BotCommand(command="viktorina", description="Savol-javob"),
    BotCommand(command="taxtviktorina", description="Taxtlar viktorinasi (adminlar)"),
    BotCommand(command="taxtstop", description="Taxt viktorinasini to'xtatish (adminlar)"),
    BotCommand(command="kino", description="Kino viktorina"),
    BotCommand(command="vazifa", description="Kunlik vazifalar"),
    BotCommand(command="yutuq", description="Yutuqlarim"),
    BotCommand(command="premium", description="Premium"),
    BotCommand(command="son", description="Sonni top"),
    BotCommand(command="zar", description="Zar tashlash"),
    BotCommand(command="dart", description="Dart"),
    BotCommand(command="basket", description="Basketbol"),
    BotCommand(command="futbol", description="Futbol"),
    BotCommand(command="bowling", description="Bowling"),
    BotCommand(command="slot", description="Slot mashina"),
    BotCommand(command="dokon", description="Unvonlar do'koni"),
    BotCommand(command="haqiqat", description="Haqiqat"),
    BotCommand(command="jasorat", description="Jasorat"),
    BotCommand(command="hamma", description="Hammani chaqirish (adminlar)"),
    BotCommand(command="adminlar", description="Adminlarni chaqirish"),
    BotCommand(command="chaqirma", description="Chaqiriqlarni o'chirish/yoqish"),
    BotCommand(command="sozlama", description="Guruh sozlamalari"),
    BotCommand(command="guruhpremium", description="Guruh premiumi"),
    BotCommand(command="guruhpro", description="Guruh Pro (turnir, lotereya, taklif)"),
    BotCommand(command="sinov", description="Premiumni 3 kun bepul sinash"),
    BotCommand(command="uylar", description="Uylar jangi"),
    BotCommand(command="shon", description="Mavsum g'oliblari zali"),
    BotCommand(command="konkurs", description="Konkurs (adminlar)"),
    BotCommand(command="lotereya", description="Lotereya"),
    BotCommand(command="turnir", description="Haftalik turnir"),
    BotCommand(command="taklif", description="Shaxsiy taklif havolasi"),
    BotCommand(command="guruhlar", description="Eng faol guruhlar"),
    BotCommand(command="tugilgan", description="Tug'ilgan kunimni kiritish"),
    BotCommand(command="gdokon", description="Guruh do'koni"),
    BotCommand(command="donat", description="Donat qilish"),
    BotCommand(command="donatchilar", description="Eng saxiylar"),
    BotCommand(command="help", description="Yordam"),
]


async def run():
    setup_logging(to_file=True)
    if not config.BOT_TOKEN:
        print(
            "BOT_TOKEN topilmadi. .env faylini oching va BOT_TOKEN= dan keyin "
            "BotFather bergan tokenni yozing."
        )
        sys.exit(EXIT_CONFIG)

    # modullar shu yerda import qilinadi: token yo'q bo'lsa, bazaga ham tegmaymiz
    from database import escrow_refund_all
    from handlers import get_routers
    from middlewares import BlockGate, SwearGate, TrackGroups
    from tasks import scheduler
    from utils import spawn

    n = escrow_refund_all()  # oldingi ishga tushishdan qolgan stavkalar qaytariladi
    if n:
        logging.info("Yarim qolgan %s ta o'yinning stavkalari qaytarildi.", n)

    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        try:
            await bot.set_my_commands(COMMANDS)
        except Exception:
            logging.exception("Buyruqlar ro'yxati o'rnatilmadi (internet?), davom etamiz")
        if config.ADMIN_ID:
            try:
                await bot.set_my_commands(
                    COMMANDS + [BotCommand(command="panel", description="Admin panel")],
                    scope=BotCommandScopeChat(chat_id=config.ADMIN_ID),
                )
            except Exception:
                print("Admin buyruqlari o'rnatilmadi (botga shaxsiy chatda /start bosing).")

        if config.WEBAPP_URL:
            try:
                from aiogram.types import MenuButtonWebApp, WebAppInfo

                await bot.set_chat_menu_button(
                    menu_button=MenuButtonWebApp(
                        text="📱 Kabinet",
                        web_app=WebAppInfo(url=config.WEBAPP_URL),
                    )
                )
            except Exception:
                logging.exception("Mini App menyu tugmasi o'rnatilmadi (WEBAPP_URL ni tekshiring)")

        dp = Dispatcher()
        dp.message.outer_middleware(BlockGate())  # 🚫 bloklanganlar (eng birinchi)
        dp.callback_query.outer_middleware(BlockGate())
        dp.message.outer_middleware(TrackGroups())
        dp.message.outer_middleware(SwearGate())  # 🤬 so'kinish filtri va avto-mute
        dp.edited_message.outer_middleware(SwearGate())
        from subscription import CheckSubscription

        dp.message.outer_middleware(CheckSubscription())  # 🔒 lichkada majburiy obuna
        for r in get_routers():
            dp.include_router(r)

        spawn(scheduler(bot))
        from anime_quiz import anime_quiz_loop
        from activity_watchdog import activity_loop
        spawn(anime_quiz_loop(bot))
        spawn(activity_loop(bot))
        from auto_ad import ad_watchdog
        spawn(ad_watchdog(bot))
        from gotquiz import recover

        spawn(recover(bot))  # viktorina o'rtasida qulagan bo'lsa, yopiq guruhlarni ochadi

        from miniapp.server import start_webapp

        try:
            web_runner = await start_webapp(bot)
        except Exception:
            # Mini App ishlamasa ham bot o'yinlari to'xtamasligi kerak.
            logging.exception("Mini App serveri ishga tushmadi — bot davom etadi")
            web_runner = None
        try:
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
        finally:
            if web_runner is not None:
                await web_runner.cleanup()
    finally:
        await bot.session.close()


def child():
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except Exception:
        logging.exception("Bot qulab tushdi")  # logs/bot.log ga yoziladi, keyin supervisor qayta yoqadi
        raise


def supervise():
    """Botni alohida jarayonda yurgizadi; qulab tushsa, qayta ishga tushiradi."""
    setup_logging(to_file=False)  # faylga faqat bot jarayonining o'zi yozadi (ikki jarayon bitta faylni bosmasin)
    script = os.path.abspath(__file__)
    try:
        while True:
            code = subprocess.call([sys.executable, script, "--child"])
            if code in (0, EXIT_CONFIG):
                sys.exit(code)
            logging.error("Bot to'xtadi (kod %s). 5 soniyadan keyin qayta ishga tushadi.", code)
            time.sleep(5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if "--child" in sys.argv:
        child()
    else:
        supervise()
