# -*- coding: utf-8 -*-
"""Mini App web serverini ishga tushirish (bot jarayoni ichida)."""
import logging
from pathlib import Path

from aiohttp import web

import config
from database import DB
from miniapp import api, games
from miniapp.schema import init as init_schema

log = logging.getLogger(__name__)


async def start_webapp(bot=None):
    """aiohttp serverni ishga tushiradi. O'chirilgan bo'lsa yoki port band bo'lsa None qaytaradi."""
    if not config.WEBAPP_ENABLED:
        log.info("Mini App o'chirilgan (WEBAPP_ENABLED=0).")
        return None
    base = Path(config.BASE_DIR) / "webapp"
    index = base / "index.html"
    static = base / "static"
    if not index.exists():
        log.error("Mini App fayllari topilmadi: %s", index)
        return None

    init_schema(DB)
    cancelled = games.reconcile()
    if cancelled:
        log.info("Mini App: %s ta tugallanmagan X-O bekor qilindi, stavkalar qaytarildi.", cancelled)

    app = web.Application(client_max_size=512 * 1024)
    app["bot"] = bot
    app["index_path"] = str(index)
    api.setup(app)
    if static.exists():
        app.router.add_static("/static/", str(static), name="static", show_index=False)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, config.WEBAPP_HOST, config.WEBAPP_PORT)
    try:
        await site.start()
    except OSError:
        log.exception(
            "Mini App serveri %s:%s portida ishga tushmadi (port band bo'lishi mumkin).",
            config.WEBAPP_HOST,
            config.WEBAPP_PORT,
        )
        await runner.cleanup()
        return None

    local = f"http://{config.WEBAPP_HOST}:{config.WEBAPP_PORT}"
    if config.WEBAPP_URL:
        log.info("Mini App tayyor: %s (tashqi: %s)", local, config.WEBAPP_URL)
    else:
        log.info("Mini App tayyor: %s (WEBAPP_URL hali sozlanmagan)", local)
    return runner
