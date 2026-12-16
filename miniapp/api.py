# -*- coding: utf-8 -*-
"""Mini App JSON API (aiohttp).

Barcha raqamlar `economy` modulidan olinadi — shuning uchun ilova va bot
buyruqlari (`/profil`, `/top`, `/vazifa`, `/bonus`, `/dokon`) bir xil qiymat ko'rsatadi.
"""
import io
import json
import logging
import time

from aiogram.types import LabeledPrice
from aiohttp import web

import blocking
import config
import economy
from database import db, ensure_user, get_coins
from extras import group_until, is_group_premium, is_premium, left_text, premium_until
from miniapp import auth, games
from miniapp.schema import analytics_summary, get_app_ad, get_app_ads, record_event

log = logging.getLogger(__name__)


def _dumps(obj):
    return json.dumps(obj, ensure_ascii=False, default=str)


def _ok(**data):
    return web.json_response({"ok": True, **data}, dumps=_dumps)


def _err(message, status=400, **extra):
    return web.json_response({"ok": False, "error": message, **extra}, status=status, dumps=_dumps)


async def _body(request):
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _uid(request):
    return int(request.get("uid") or 0)


def _user(request):
    return request["user"]


def _can_use(uid, chat_id):
    if chat_id == uid:
        return True
    row = db(
        "SELECT 1 FROM users u JOIN groups g ON g.chat_id=u.chat_id "
        "WHERE u.user_id=? AND u.chat_id=?",
        (uid, chat_id),
    ).fetchone()
    return bool(row)


def _chat_id(request, data=None):
    data = data or {}
    uid = _uid(request)
    raw = data.get("chat_id", request.query.get("chat_id"))
    try:
        cid = int(raw) if raw not in (None, "") else uid
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text=_dumps({"ok": False, "error": "chat_id noto'g'ri."}))
    if not _can_use(uid, cid):
        raise web.HTTPForbidden(text=_dumps({"ok": False, "error": "Bu chatga ruxsat yo'q."}))
    return cid


def _chat_title(cid, uid):
    if cid == uid:
        return "Shaxsiy hamyon"
    row = db("SELECT title FROM groups WHERE chat_id=?", (cid,)).fetchone()
    return (row["title"] if row and row["title"] else f"Guruh {cid}")


# ===================================================================== middleware
@web.middleware
async def error_mw(request, handler):
    try:
        return await handler(request)
    except web.HTTPException as e:
        try:
            payload = json.loads(e.text) if e.text else None
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            return web.json_response(payload, status=e.status, dumps=_dumps)
        return _err(e.reason or "Xato", e.status)
    except Exception:
        log.exception("Mini App API xatosi: %s", request.path)
        return _err("Server xatosi. Biroz keyin urinib ko'ring.", 500)


@web.middleware
async def auth_mw(request, handler):
    path = request.path
    if path.startswith("/api/") and path not in ("/api/auth", "/api/config", "/api/ad/image"):
        try:
            data = auth.read_token(request.headers.get("Authorization", ""))
            uid = int(data["uid"])
            name = data.get("name") or blocking.name_of(uid) or str(uid)
            uname = data.get("uname") or blocking.username_of(uid)
            if blocking.is_blocked(uid, uname):
                raise auth.AuthError("Siz bloklangansiz.", 403)
            user = economy.as_user(None, uid)
            user.full_name = name
            user.username = uname
            blocking.remember(user)
            request["uid"] = uid
            request["user"] = user
        except auth.AuthError as e:
            return _err(e.message, e.status)
    return await handler(request)


# ===================================================================== sahifa
async def page_index(request):
    path = request.app["index_path"]
    return web.FileResponse(
        path,
        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
    )


async def api_config(request):
    bot = request.app.get("bot")
    username = request.app.get("bot_username") or ""
    if not username and bot is not None:
        try:
            me = await bot.me()
            username = me.username or ""
            request.app["bot_username"] = username
        except Exception:
            pass
    ads = []
    for ad in get_app_ads(20):
        if not ad.get("image_file_id") or not ad.get("link"):
            continue
        ads.append({
            "id": ad.get("id", 0),
            "image_url": f"/api/ad/image?id={ad.get('id',0)}&v={ad.get('updated_ts',0)}",
            "link": ad.get("link"),
            "title": ad.get("title", ""),
        })
    ad_payload = ads[0] if ads else None
    return _ok(
        bot_username=username,
        webapp_url=config.WEBAPP_URL,
        dev=bool(config.WEBAPP_DEV_UID),
        max_bet=config.BOT_MAX_BET,
        ad=ad_payload,
        ads=ads,
    )


async def api_auth(request):
    data = await _body(request)
    init = data.get("initData") or request.headers.get("X-Init-Data") or ""
    dev = False
    if init:
        info = auth.validate_init_data(init)
        uid = info["user_id"]
        name = (info["first_name"] + " " + info["last_name"]).strip() or info["username"] or str(uid)
        uname = info["username"]
    elif config.WEBAPP_DEV_UID:
        dev = True
        uid = int(config.WEBAPP_DEV_UID)
        name = blocking.name_of(uid) or f"Dev {uid}"
        uname = blocking.username_of(uid)
        info = {"user_id": uid}
    else:
        return _err("Telegram orqali oching.", 401)

    if blocking.is_blocked(uid, uname):
        return _err("Siz bloklangansiz.", 403)
    user = economy.as_user(None, uid)
    user.full_name = name
    user.username = uname
    blocking.remember(user)
    ensure_user(uid, user)
    token = auth.make_token(uid, name, uname)
    record_event(uid, "open")
    return _ok(
        token=token,
        dev=dev,
        user={
            "id": uid,
            "name": name,
            "username": uname,
            "photo_url": data.get("photo_url") or "",
        },
        max_bet=config.BOT_MAX_BET,
        server_time=int(time.time()),
    )


# ===================================================================== umumiy
async def api_groups(request):
    uid = _uid(request)
    user = _user(request)
    record_event(uid, "groups")
    ensure_user(uid, user)
    rows = db(
        "SELECT g.chat_id, g.title, u.coins FROM users u "
        "JOIN groups g ON g.chat_id=u.chat_id "
        "WHERE u.user_id=? AND u.chat_id<>? ORDER BY u.coins DESC",
        (uid, uid),
    ).fetchall()
    groups = [
        {
            "chat_id": int(r["chat_id"]),
            "title": r["title"] or f"Guruh {r['chat_id']}",
            "coins": int(r["coins"] or 0),
            "premium": is_group_premium(int(r["chat_id"])),
        }
        for r in rows
    ]
    return _ok(
        private={"chat_id": uid, "title": "Shaxsiy hamyon", "coins": get_coins(uid, uid)},
        groups=groups,
    )


async def api_profile(request):
    uid = _uid(request)
    cid = _chat_id(request)
    record_event(uid, "profile")
    data = economy.profile_data(cid, _user(request))
    data["chat_id"] = cid
    data["chat_title"] = _chat_title(cid, uid)
    data["is_private"] = cid == uid
    return _ok(profile=data)


async def api_top(request):
    uid = _uid(request)
    cid = _chat_id(request)
    try:
        days = int(request.query.get("days", 1))
    except ValueError:
        days = 1
    if days not in economy.PERIODS:
        days = 1
    record_event(uid, "top")
    data = economy.top_data(cid, days)
    data["chat_id"] = cid
    data["chat_title"] = _chat_title(cid, uid)
    return _ok(top=data)


async def api_achievements(request):
    uid = _uid(request)
    cid = _chat_id(request)
    record_event(uid, "achievements")
    return _ok(achievements=economy.achievements_data(cid, uid))


async def api_dmstats(request):
    uid = _uid(request)
    record_event(uid, "stats")
    return _ok(stats=economy.dm_stats_data(uid))


# ===================================================================== vazifalar
async def api_quests(request):
    uid = _uid(request)
    cid = _chat_id(request)
    record_event(uid, "quests")
    return _ok(quests=economy.quests_data(cid, _user(request)))


async def api_quest_claim(request):
    data = await _body(request)
    cid = _chat_id(request, data)
    res = economy.claim_quest(cid, _user(request), str(data.get("key") or ""))
    return _ok(result=res) if res["ok"] else _err(res.get("error", "Olinmadi."), 400, reason=res.get("reason"))


# ===================================================================== bonus
async def api_bonus(request):
    uid = _uid(request)
    cid = _chat_id(request)
    record_event(uid, "bonus")
    return _ok(bonus=economy.bonus_state(cid, _user(request)))


async def api_bonus_claim(request):
    data = await _body(request)
    cid = _chat_id(request, data)
    res = economy.claim_bonus(cid, _user(request))
    return _ok(result=res)


# ===================================================================== g'ildirak
async def api_wheel(request):
    uid = _uid(request)
    record_event(uid, "wheel")
    return _ok(wheel=economy.wheel_state(uid))


async def api_wheel_spin(request):
    res = economy.spin_wheel(_uid(request), _user(request))
    return _ok(result=res)


# ===================================================================== do'kon
async def api_shop(request):
    uid = _uid(request)
    cid = _chat_id(request)
    record_event(uid, "shop")
    return _ok(shop=economy.shop_catalog(cid, uid))


async def api_shop_buy(request):
    data = await _body(request)
    cid = _chat_id(request, data)
    res = economy.shop_buy(cid, _user(request), str(data.get("code") or ""))
    return _ok(result=res) if res["ok"] else _err(res.get("error", "Xarid amalga oshmadi."), 400)


async def api_inventory(request):
    uid = _uid(request)
    cid = _chat_id(request)
    record_event(uid, "inventory")
    return _ok(inventory=economy.inventory_data(cid, uid))


# ===================================================================== referal
async def api_referral(request):
    uid = _uid(request)
    record_event(uid, "referral")
    bot = request.app.get("bot")
    username = request.app.get("bot_username") or ""
    if not username and bot is not None:
        try:
            username = (await bot.me()).username or ""
            request.app["bot_username"] = username
        except Exception:
            pass
    return _ok(referral=economy.referral_data(uid, username))


# ===================================================================== X-O
async def api_xo(request):
    uid = _uid(request)
    record_event(uid, "xo")
    return _ok(game=games.state(uid, _user(request)))


async def api_xo_start(request):
    data = await _body(request)
    record_event(_uid(request), "xo")
    res = games.start(_uid(request), _user(request), data.get("bet", 0), data.get("difficulty", "hard"))
    return _ok(**res) if res.get("ok") else _err(res.get("error", "Boshlanmadi."), 400, reason=res.get("reason"))


async def api_xo_move(request):
    data = await _body(request)
    res = games.move(_uid(request), data.get("cell"))
    return _ok(**res) if res.get("ok") else _err(res.get("error", "Yurish mumkin emas."), 400, reason=res.get("reason"))


async def api_xo_resign(request):
    res = games.resign(_uid(request))
    return _ok(**res) if res.get("ok") else _err(res.get("error", "Faol o'yin yo'q."), 400)


# ===================================================================== premium (Stars)
async def api_premium(request):
    uid = _uid(request)
    cid = _chat_id(request)
    record_event(uid, "premium")
    prem = is_premium(uid)
    plans = {
        "user": {
            "kind": "u",
            "stars": config.PREMIUM_USER_STARS,
            "days": config.PREMIUM_DAYS,
            "active": prem,
            "until": premium_until(uid) if prem else 0,
            "left": left_text(premium_until(uid)) if prem else "",
        }
    }
    if cid != uid:
        gp = is_group_premium(cid)
        plans["group"] = {
            "kind": "g",
            "chat_id": cid,
            "stars": config.PREMIUM_GROUP_STARS,
            "days": config.PREMIUM_DAYS,
            "active": gp,
            "until": group_until(cid) if gp else 0,
            "left": left_text(group_until(cid)) if gp else "",
        }
    return _ok(premium=plans)


async def api_premium_invoice(request):
    data = await _body(request)
    uid = _uid(request)
    kind = str(data.get("kind") or "u")
    bot = request.app.get("bot")
    if bot is None:
        return _err("To'lov hozircha mavjud emas.", 503)
    if kind == "u":
        title = "💎 Premium — 30 kun"
        desc = "💎 belgi, shaxsiy unvon, +50% kunlik bonus va qulayliklar."
        payload = f"prem:{uid}"
        price = config.PREMIUM_USER_STARS
    elif kind == "g":
        cid = _chat_id(request, data)
        if cid == uid:
            return _err("Guruhni tanlang.", 400)
        title = "💎 Guruh premiumi — 30 kun"
        desc = "Kunlik e'lon sozlamalari, captcha, o'z savollari, hisobotlar."
        payload = f"gprem:{cid}"
        price = config.PREMIUM_GROUP_STARS
    else:
        return _err("Noto'g'ri paket.", 400)
    try:
        link = await bot.create_invoice_link(
            title=title,
            description=desc,
            payload=payload,
            currency="XTR",
            prices=[LabeledPrice(label="30 kun", amount=price)],
        )
    except Exception:
        log.exception("Premium invoice havolasi yaratilmadi")
        return _err("To'lov havolasini yaratib bo'lmadi. Keyinroq urinib ko'ring.", 502)
    return _ok(invoice_url=link, stars=price)


# ===================================================================== analitika
async def api_event(request):
    data = await _body(request)
    record_event(_uid(request), str(data.get("kind") or ""))
    return _ok()


async def api_admin_analytics(request):
    if _uid(request) != config.ADMIN_ID:
        return _err("Faqat bot egasi uchun.", 403)
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        days = 30
    return _ok(analytics=analytics_summary(days), server_time=int(time.time()))


async def api_ad_image(request):
    ad_id = request.query.get("id")
    try:
        ad_id = int(ad_id) if ad_id not in (None, "") else None
    except ValueError:
        ad_id = None
    ad = get_app_ad(ad_id)
    file_id = ad.get("image_file_id")
    if not file_id:
        raise web.HTTPNotFound()
    bot = request.app.get("bot")
    if bot is None:
        raise web.HTTPNotFound()
    try:
        tg_file = await bot.get_file(file_id)
        buf = io.BytesIO()
        await bot.download(tg_file, destination=buf)
        data = buf.getvalue()
    except Exception:
        raise web.HTTPNotFound()
    if not data:
        raise web.HTTPNotFound()
    # simple content type guess
    ctype = "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        ctype = "image/png"
    elif data[:3] == b"GIF":
        ctype = "image/gif"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ctype = "image/webp"
    return web.Response(body=data, content_type=ctype, headers={"Cache-Control": "public, max-age=300"})


def setup(app):
    app.middlewares.append(error_mw)
    app.middlewares.append(auth_mw)
    app.router.add_get("/", page_index)
    app.router.add_get("/api/config", api_config)
    app.router.add_post("/api/auth", api_auth)

    app.router.add_get("/api/groups", api_groups)
    app.router.add_get("/api/profile", api_profile)
    app.router.add_get("/api/top", api_top)
    app.router.add_get("/api/achievements", api_achievements)
    app.router.add_get("/api/dmstats", api_dmstats)

    app.router.add_get("/api/quests", api_quests)
    app.router.add_post("/api/quests/claim", api_quest_claim)

    app.router.add_get("/api/bonus", api_bonus)
    app.router.add_post("/api/bonus/claim", api_bonus_claim)

    app.router.add_get("/api/wheel", api_wheel)
    app.router.add_post("/api/wheel/spin", api_wheel_spin)

    app.router.add_get("/api/shop", api_shop)
    app.router.add_post("/api/shop/buy", api_shop_buy)
    app.router.add_get("/api/inventory", api_inventory)

    app.router.add_get("/api/referral", api_referral)

    app.router.add_get("/api/xo", api_xo)
    app.router.add_post("/api/xo/start", api_xo_start)
    app.router.add_post("/api/xo/move", api_xo_move)
    app.router.add_post("/api/xo/resign", api_xo_resign)

    app.router.add_get("/api/premium", api_premium)
    app.router.add_post("/api/premium/invoice", api_premium_invoice)

    app.router.add_post("/api/event", api_event)
    app.router.add_get("/api/admin/analytics", api_admin_analytics)
    app.router.add_get("/api/ad/image", api_ad_image)
