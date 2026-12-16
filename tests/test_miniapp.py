# -*- coding: utf-8 -*-
"""Mini App + economy integratsion sinovi.

Vaqtinchalik baza ishlatiladi — jonli `bot.db` ga tegmaydi.
Ishga tushirish (loyiha ildizidan):

    python tests/test_miniapp.py
"""
import asyncio
import hashlib
import hmac
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

PROJ = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="miniapp_test_"))
DB_PATH = TMP / "test.db"
os.environ["DB_PATH"] = str(DB_PATH)
os.environ["BOT_TOKEN"] = "123456:TESTTOKEN"
os.environ["ADMIN_ID"] = "777001"
os.environ["WEBAPP_ENABLED"] = "0"
sys.path.insert(0, str(PROJ))

UID = 777001
GID = -1001234567890

import blocking
import economy
from database import DB, add_coins, db, ensure_user, escrow_refund_all, get_coins
from extras import quest_add
from miniapp import api as miniapi
from miniapp import auth, games
from miniapp.schema import analytics_summary, init as schema_init, record_event


class U:
    def __init__(self, uid, name="Test User", username="tester"):
        self.id = uid
        self.full_name = name
        self.username = username


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(info)) if info else ""))
    if not cond:
        raise SystemExit(2)


def init_data(uid=UID, token=None, age=0):
    token = token or os.environ["BOT_TOKEN"]
    pairs = {
        "auth_date": str(int(time.time()) - age),
        "query_id": "AAHtest",
        "user": json.dumps({"id": uid, "first_name": "Test", "username": "tester"}),
    }
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)


def test_auth():
    info = auth.validate_init_data(init_data())
    check("auth: initData imzosi", info["user_id"] == UID, info)
    tok = auth.make_token(UID, "Test User", "tester")
    data = auth.read_token("Bearer " + tok)
    check("auth: sessiya tokeni", data["uid"] == UID)
    for bad in (init_data(token="999:WRONG"), init_data(age=999999)):
        try:
            auth.validate_init_data(bad)
            check("auth: yaroqsiz rad etildi", False)
        except auth.AuthError:
            check("auth: yaroqsiz rad etildi", True)
    try:
        auth.read_token(tok[:-2] + "xx")
        check("auth: token o'zgartirilsa rad etiladi", False)
    except auth.AuthError:
        check("auth: token o'zgartirilsa rad etiladi", True)


def test_economy():
    user = U(UID)
    ensure_user(UID, user)
    db("INSERT OR REPLACE INTO groups(chat_id,title) VALUES(?,?)", (GID, "Test guruh"))
    ensure_user(GID, user)
    add_coins(UID, UID, 5000)
    add_coins(GID, UID, 3000)

    check("economy: profil", economy.profile_data(UID, user)["coins"] == get_coins(UID, UID))
    pre_bonus = get_coins(UID, UID)
    b1 = economy.claim_bonus(UID, user)
    b2 = economy.claim_bonus(UID, user)
    check("bonus: birinchi marta olinadi", b1["ok"] is True, b1.get("text"))
    check("bonus: ikkinchi marta olinmaydi", b2["ok"] is False and b2["reason"] == "already")
    ach_reward = sum(a["reward"] for a in b1.get("new_achievements") or [])
    check(
        "bonus: coin ikki marta qo'shilmadi",
        get_coins(UID, UID) == pre_bonus + b1["bonus"] + b1["extra"] + ach_reward,
        (get_coins(UID, UID), pre_bonus, b1["bonus"], b1["extra"], ach_reward),
    )

    st = economy.bonus_state(UID, user)
    check("bonus: holat 'olinmagan'", st["available"] is False and st["next_ts"] > 0)

    spins = [economy.spin_wheel(UID, user) for _ in range(4)]
    check("wheel: 3 ta urinish ishlaydi", all(x["ok"] for x in spins[:3]))
    check("wheel: 4-chi urinish rad etiladi", spins[3]["ok"] is False and spins[3]["reason"] == "limit")

    shop = economy.shop_catalog(UID, UID)
    check("shop: katalog bo'limlari", len(shop["categories"]) == 3)
    before = get_coins(UID, UID)
    buy = economy.shop_buy(UID, user, "title_qirol")
    check("shop: unvon sotib olindi", buy["ok"] is True, buy)
    check("shop: coin yechildi", get_coins(UID, UID) == before - economy.SHOP_ITEMS["title_qirol"]["price"])
    buy2 = economy.shop_buy(UID, user, "title_qirol")
    check("shop: takroriy unvon sotilmaydi", buy2["ok"] is False)

    inv_before = len(economy.inventory_data(UID, UID)["items"])
    buy3 = economy.shop_buy(UID, user, "bust_shield")
    check("shop: buster sumkaga tushdi", buy3["ok"] and len(economy.inventory_data(UID, UID)["items"]) == inv_before + 1)

    q = economy.quests_data(UID, user)
    check("quests: 3 ta vazifa", len(q["items"]) == 3)
    c0 = economy.claim_quest(UID, user, "game")
    check("quests: bajarilmagani olinmaydi", c0["ok"] is False and c0["reason"] == "notyet")
    quest_add(UID, UID, "game", 3)
    c1 = economy.claim_quest(UID, user, "game")
    c2 = economy.claim_quest(UID, user, "game")
    check("quests: bajarilgani olinadi", c1["ok"] is True)
    check("quests: takror olinmaydi", c2["ok"] is False and c2["reason"] == "already")

    check("top: guruh reytingi ishlaydi", "rows" in economy.top_data(GID, 1))
    ref = economy.referral_data(UID, "test_bot")
    check("referal: havola", ref["link"].endswith(f"start=ref_{UID}"), ref["link"])
    check("achievements: ro'yxat", economy.achievements_data(UID, UID)["total"] > 0)


def test_games():
    user = U(UID)
    ensure_user(UID, user)
    add_coins(UID, UID, 1000)
    base = get_coins(UID, UID)
    res = games.start(UID, user, 50)
    check("xo: o'yin boshlandi", res["ok"] and res["game"]["status"] == "playing")
    check("xo: stavka yechildi", get_coins(UID, UID) == base - 50)
    again = games.start(UID, user, 10)
    check("xo: faol o'yin qaytariladi (davom etadi)", again.get("resumed") is True)
    check("xo: qayta stavka yechilmadi", get_coins(UID, UID) == base - 50)

    st = games.state(UID, user)
    empty = st["board"].index("-")
    mv = games.move(UID, empty)
    check("xo: yurish qabul qilindi", mv["ok"], mv)
    st2 = games.state(UID)
    check("xo: holat bazada saqlanadi", st2["board"].count("x") == 1, st2["board"])

    if st2["status"] == "playing":
        # Taslim bo'lish stavkani qaytarmaydi.
        coins_now = get_coins(UID, UID)
        rs = games.resign(UID)
        check("xo: taslim bo'lish", rs["ok"] and rs["game"]["status"] == "lost")
        check("xo: taslimda stavka qaytmaydi", get_coins(UID, UID) == coins_now)

    # Tugashigacha o'ynash (bot yoki durang) — xatosiz yakunlanishi kerak.
    games.start(UID, user, 0)
    guard = 0
    while guard < 12:
        cur = games.state(UID)
        if cur["status"] != "playing":
            break
        free = cur["board"].index("-")
        games.move(UID, free)
        guard += 1
    check("xo: o'yin tugadi yoki davom etmoqda", guard <= 12)

    # Qayta ishga tushish: stavka qaytariladi va o'yin bekor bo'ladi.
    add_coins(UID, UID, 500)
    pre = get_coins(UID, UID)
    games.start(UID, user, 100)
    check("xo: reconcile oldidan stavka yechildi", get_coins(UID, UID) == pre - 100)
    escrow_refund_all()
    n = games.reconcile()
    check("xo: reconcile o'yinni bekor qildi", n >= 1)
    check("xo: reconcile stavkani qaytardi", get_coins(UID, UID) == pre)
    check("xo: bekor holati", games.state(UID)["status"] == "cancelled")

    # Noto'g'ri stavka
    bad = games.start(UID, user, 10_000)
    check("xo: katta stavka rad etiladi", bad["ok"] is False)


async def test_api():
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    app = web.Application()
    app["bot"] = None
    app["index_path"] = str(PROJ / "webapp" / "index.html")
    miniapi.setup(app)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        r = await client.post("/api/auth", json={"initData": init_data()})
        data = await r.json()
        check("api: auth 200", r.status == 200 and data["ok"] and data["token"], data)
        h = {"Authorization": "Bearer " + data["token"]}

        r = await client.get("/api/groups", headers=h)
        g = await r.json()
        check("api: guruhlar ro'yxati", r.status == 200 and any(x["chat_id"] == GID for x in g["groups"]), g)

        r = await client.get(f"/api/profile?chat_id={UID}", headers=h)
        p = await r.json()
        check("api: profil", r.status == 200 and p["profile"]["user_id"] == UID and p["profile"]["coins"] == get_coins(UID, UID))

        r = await client.get(f"/api/top?chat_id={GID}&days=1", headers=h)
        t = await r.json()
        check("api: TOP", r.status == 200 and t["top"]["days"] == 1)

        r = await client.get(f"/api/quests?chat_id={UID}", headers=h)
        check("api: vazifalar", r.status == 200 and len((await r.json())["quests"]["items"]) == 3)

        r = await client.post("/api/bonus/claim", json={"chat_id": UID}, headers=h)
        b = await r.json()
        check("api: bonus (bugun olingan)", r.status == 200 and b["result"]["ok"] is False)

        r = await client.post("/api/wheel/spin", headers=h)
        w = await r.json()
        check("api: g'ildirak limiti", r.status == 200 and w["result"]["ok"] is False)

        r = await client.get("/api/shop?chat_id=%s" % UID, headers=h)
        s = await r.json()
        check("api: do'kon", r.status == 200 and len(s["shop"]["categories"]) == 3)

        r = await client.post("/api/shop/buy", json={"chat_id": UID, "code": "yoq_bunday"}, headers=h)
        check("api: noto'g'ri buyum 400", r.status == 400)

        r = await client.post("/api/xo/start", json={"bet": 0}, headers=h)
        x = await r.json()
        check("api: X-O boshlandi", r.status == 200 and x["game"]["status"] == "playing", x)
        free = x["game"]["board"].index("-")
        r = await client.post("/api/xo/move", json={"cell": free}, headers=h)
        x = await r.json()
        check("api: X-O yurishi", r.status == 200 and x["ok"], x)
        r = await client.post("/api/xo/resign", headers=h)
        x = await r.json()
        check("api: X-O taslim", r.status == 200 and x["game"]["status"] == "lost")

        r = await client.get(f"/api/premium?chat_id={GID}", headers=h)
        pr = await r.json()
        check("api: premium rejalari", r.status == 200 and "group" in pr["premium"], pr)

        r = await client.post("/api/premium/invoice", json={"kind": "u"}, headers=h)
        check("api: invoice botsiz 503", r.status == 503)

        r = await client.get("/api/events", headers=h)
        check("api: yo'q yo'l 404", r.status == 404)

        r = await client.get(f"/api/profile?chat_id=-999999", headers=h)
        check("api: begona chat 403", r.status == 403)

        blocking.block(UID, "tester")
        r = await client.get(f"/api/profile?chat_id={UID}", headers=h)
        check("api: bloklangan 403", r.status == 403)
        blocking.unblock(UID, "tester")

        r = await client.get("/api/admin/analytics", headers=h)
        a = await r.json()
        check("api: analitika (admin)", r.status == 200 and "kinds" in a["analytics"], a)

        r = await client.get(f"/api/profile?chat_id={UID}")
        check("api: tokensiz 401", r.status == 401)
    finally:
        await client.close()


def main():
    # Windows konsolida emoji chiqarishda UnicodeEncodeError bo'lmasin
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    schema_init(DB)
    test_auth()
    test_economy()
    test_games()
    record_event(UID, "open")
    check("analytics: yozildi", analytics_summary(1)["kinds"][0]["kind"] == "open")
    asyncio.run(test_api())
    print("ALL MINIAPP TESTS PASSED")


if __name__ == "__main__":
    try:
        main()
    finally:
        try:
            DB.close()
        except Exception:
            pass
        shutil.rmtree(TMP, ignore_errors=True)
