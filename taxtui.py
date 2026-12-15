"""🏰 Taxtlar o'yini ko'rinishi: jang doskasi, qisqa rol xabari, qo'llanma, matnlar, MVP."""
import asyncio
import random
import time

from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from utils import safe_edit

# rol: (maqsad, harakat)
SHORT = {
    "nk": ("qo'shin sonini qolganlarga tenglashtiring", "har tun qurbon tanlaysiz"),
    "walker": ("qo'shin sonini qolganlarga tenglashtiring", "har tun qurbonga ovoz berasiz"),
    "maester": ("xoinlarni yo'q qiling", "har tun bittani davolaysiz"),
    "varys": ("xoinlarni yo'q qiling", "har tun bittaning tomonini bilasiz"),
    "hand": ("xoinlarni yo'q qiling", "bir marta ovozingiz ×2"),
    "watch": ("xoinlarni yo'q qiling", "har tun bittani himoya qilasiz"),
    "raven": ("xoinlarni yo'q qiling", "har tun yashirin xabar yuborasiz"),
    "civ": ("xoinlarni yo'q qiling", "muhokama qiling va ovoz bering"),
    "dragon": ("yolg'iz o'zingiz qoling", "tunda «Dracarys» bilan yoqasiz"),
}

NIGHT = [
    "Winterfell ustida qor yog'moqda…",
    "Devor ortidan sovuq shamol esmoqda…",
    "Qizil Qal'ada shamlar birin-ketin o'chdi…",
    "Qarg'alar jim, bo'rilar uzoqda uvlamoqda…",
]
ARMY_KILL = [
    "❄️ Tun qo'shini <b>{n}</b> ni olib ketdi.",
    "❄️ Tongda <b>{n}</b> ning muzlab qolgan izi topildi.",
    "❄️ <b>{n}</b> Devor ortidan qaytmadi.",
]
QUIET = [
    "😴 Bu tun tinch o'tdi.",
    "🕯 Shamlar tonggacha yondi, hech kim halok bo'lmadi.",
    "🌅 Qal'a eshiklari ochildi: hamma joyida.",
]

GUIDE = [
    "📖 <b>1/4. Boshlash</b>\n/taxt yozing, «Qo'shilish» ni bosing. Rolingiz lichkaga keladi, shuning uchun botga avval /start bosing.",
    "📖 <b>2/4. Tun 🌙</b>\nRolingizda harakat bo'lsa, lichkada tugma chiqadi. Tanlang va kuting. Rolingizni hech kimga ko'rsatmang.",
    "📖 <b>3/4. Kun ☀️ va kengash 🗳</b>\nGuruhda muhokama qiling, keyin jang doskasidagi tugma bilan ovoz bering. Eng ko'p ovoz olgan chiqadi.",
    "📖 <b>4/4. G'alaba 🏆</b>\nSodiqlar xoinlarni yo'q qiladi. Tun qo'shini soni bo'yicha tenglashadi. Ajdarlar malikasi yolg'iz qoladi.\nUy tanlash: /uy",
]


def guide_kb(i):
    kb = InlineKeyboardBuilder()
    if i > 0:
        kb.button(text="◀️ Oldingi", callback_data=f"tg:{i - 1}")
    if i < len(GUIDE) - 1:
        kb.button(text="Keyingi ▶️", callback_data=f"tg:{i + 1}")
    kb.adjust(2)
    return kb.as_markup()


def mmss(sec):
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def board_text(g, rname, actors):
    state, n = g["state"], g["round"]
    head = {"night": f"🌙 {n}-tun", "day": f"☀️ {n}-kun: muhokama", "vote": f"🗳 {n}-kun: Temir Taxt kengashi"}.get(state, "⚖️ Hisob-kitob")
    out = [f"🏰 <b>JANG DOSKASI</b> · <b>{head}</b>"]
    if state in ("night", "day", "vote"):
        out.append(f"⏱ Qoldi: <b>{mmss(g['end'] - time.time())}</b>")
    if state == "night":
        # tunda ismlar ko'rsatilmaydi: aks holda kimda rol borligi oshkor bo'ladi
        done = sum(1 for u in actors if u in g["actions"])
        out += [f"<i>{g['flavor']}</i>", f"Harakatlar: {done}/{len(actors)}"]
    marks = g["votes"] if state == "vote" else g["skip"] if state == "day" else ()
    out.append(f"\n👥 <b>Tiriklar ({len(g['alive'])})</b>")
    out += [f"• {g['names'][p]}" + (" ✅" if p in marks else "") for p in g["alive"]]
    dead = [p for p in g["players"] if p not in g["alive"]]
    if dead:
        out.append("\n💀 <b>Halok bo'lganlar</b>")
        out += [f"• {g['names'][p]} — {rname(g['roles'][p])}" for p in dead]
    todo = {
        "night": "Tunda rolingiz bo'lsa, botning lichkasida tugma bosing. Qolganlar kutadi. 🤫",
        "day": "Guruhda muhokama qiling: kim xoin? Tayyor bo'lsangiz «Kengashga o'tish» ni bosing.",
        "vote": "Pastdagi tugmalardan gumondoringizni tanlang. Eng ko'p ovoz olgan chiqib ketadi.",
    }.get(state)
    if todo:
        out.append(f"\n👉 <b>Hozir nima qilish kerak:</b> {todo}")
    return "\n".join(out)


def board_kb(g):
    kb = InlineKeyboardBuilder()
    gid, n = g["gid"], g["round"]
    if g["state"] == "vote":
        for t in g["alive"]:
            kb.button(text=g["names"][t][:40], callback_data=f"tv:{gid}:{n}:{t}")
        kb.button(text="🤷 Hech kim", callback_data=f"tv:{gid}:{n}:0")
    elif g["state"] == "day":
        need = len(g["alive"]) // 2 + 1
        kb.button(text=f"🗳 Kengashga o'tish ({len(g['skip'])}/{need})", callback_data=f"td:{gid}:{n}")
    kb.button(text="🔁 Rolimni eslat", callback_data=f"tr:{gid}")
    kb.adjust(1)
    return kb.as_markup()


async def wait_with_timer(g, seconds, refresh):
    """Hodisa yoki vaqt tugashini kutadi, har 10 soniyada doskani yangilaydi."""
    g["end"] = time.time() + seconds
    await refresh()
    while not g["ev"].is_set():
        left = g["end"] - time.time()
        if left <= 0:
            break
        try:
            await asyncio.wait_for(g["ev"].wait(), min(10, left))
        except asyncio.TimeoutError:
            if g["end"] - time.time() > 1:
                await refresh()


def pick_mvp(g, team):
    pool = team or g["players"]
    return max(pool, key=lambda p: (g["score"][p], p in g["alive"], random.random()))


PHASE = {
    "day": ["☀️ Quyosh chiqdi. Maydonda shivir-shivir: oramizda xoin bor!", "☀️ Qo'ng'iroq chalindi, lordlar maydonga yig'ilmoqda…"],
    "vote": ["⚔️ So'z tugadi. Temir Taxt hukm kutmoqda!", "🗳 Kengash yig'ildi. Bugun kimning omadi tugaydi?"],
}

ACT = {
    "nk": "👑❄️ Tun Qiroli muzdek nigohini kimgadir qaratdi…",
    "walker": "🧊 Qorda Oq yurarning izlari paydo bo'ldi…",
    "maester": "⚕️ Maester dorilarini olib yo'lga chiqdi…",
    "varys": "🕸 Varysning «qushchalari» sir qidirib uchdi…",
    "watch": "🛡 Tungi Qorovul qilichini olib postga turdi…",
    "raven": "🐦 Qorong'ida qarg'a qanot qoqdi…",
    "dragon": "🐉 Osmonda ajdar na'rasi eshitildi…",
}
