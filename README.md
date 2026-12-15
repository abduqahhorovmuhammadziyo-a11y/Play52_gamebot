# Guruh o'yin boti

Telegram guruhlar uchun o'yin, iqtisod, moderatsiya va premium obuna boti (aiogram 3).
Talablar: **Python 3.11+** (3.13 da sinovdan o'tgan) va `.env` faylidagi bot tokeni.

## Ishga tushirish (Windows, PowerShell)

1. Papkaga kiring:
       cd gamebot
2. Kutubxonalarni o'rnating (bir marta):
       pip install -r requirements.txt
3. `.env` faylini oching va `BOT_TOKEN=` dan keyin BotFather bergan tokenni yozing.
4. Ishga tushiring:
       python main.py
   Bot qulab tushsa, 5 soniyadan keyin o'zi qayta ishga tushadi. To'xtatish: Ctrl+C.

Eski ma'lumotlaringiz (coin, reyting, donatlar) saqlansin desangiz,
eski `bot.db` faylini shu papkaga ko'chirib qo'ying (ustiga yozing).
Yangi versiya eski bazani o'zi yangilaydi.

## 📱 Telegram Mini App (shaxsiy kabinet)

Bot ichida kichik web server ishga tushadi va Telegram Mini App'ni beradi. Ilova va bot
**bitta umumiy mantiqdan** (`economy.py`) foydalanadi — shuning uchun `/profil`, `/top`,
`/vazifa`, `/bonus`, `/dokon` dagi raqamlar ilovadagiga teng bo'ladi.

**Imkoniyatlar:**

* **1-bosqich:** guruh/hamyon tanlash, profil (ism, unvon, coin, premium, statistika,
  yutuqlar), bugungi/haftalik TOP, kunlik vazifalar.
* **2-bosqich:** kunlik bonus va omad g'ildiragi (ikkinchi bosishda coin ikki marta
  qo'shilmaydi), do'kon va sumka (`/dokon`, `/sumka`), referal havola va takliflar.
* **3-bosqich:** botga qarshi X-O (stavka serverda, ilova yopilsa ham yo'qolmaydi),
  Telegram Stars orqali Premium, Telegram mavzusiga mos dizayn, ochilishlar analitikasi.

**Sozlash:**

1. `.env` fayliga `WEBAPP_URL` yozing — bu **HTTPS** manzil (masalan,
   `https://gamebot.example.uz`). Telegram Mini App faqat HTTPS bilan ochiladi.
2. `WEBAPP_HOST=0.0.0.0`, `WEBAPP_PORT=8080` (yoki bo'sh port) qoldiring.
3. Botni qayta ishga tushiring: `python main.py`. Jurnalda `Mini App tayyor: ...` chiqadi.
   Bot menyusida «📱 Kabinet» tugmasi paydo bo'ladi.
4. `WEBAPP_DEV_UID` faqat lokal sinov uchun. **Productionda `0` bo'lishi shart** —
   aks holda Telegram imzosisiz kirish mumkin bo'ladi.

**HTTPS (VPS):** bot `127.0.0.1:8080`/`0.0.0.0:8080` da ishlaydi, oldiga nginx qo'yiladi
va Let's Encrypt sertifikati olinadi. To'liq qadamlar: `deploy/VPS_QOLLANMA.md`.

**Xavfsizlik:** `initData` HMAC-SHA256 bilan serverda tekshiriladi, `auth_date` eskirsa
rad etiladi, sessiya tokeni imzolangan. Bloklangan foydalanuvchilar ilovaga kira olmaydi.
`.env`, `bot.db` va `WEBAPP_DEV_UID`ni hech qachon ommaga chiqarmang.

**Analitika:** ilova ochilishlari va bo'limlar `app_analytics` jadvalida kunlik yig'iladi.
Bot egasi `/api/admin/analytics` orqali (admin sessiyasi bilan) ko'ra oladi.

**Sinov:** `python tests/test_miniapp.py` — vaqtinchalik bazada auth, bonus, g'ildirak,
do'kon, vazifa, X-O va API yo'llarini tekshiradi (jonli `bot.db` ga tegmaydi).

## GitHubga joylash

Loyihada maxfiy ma'lumotlar bor: `.env` (token, karta), `bot.db` (foydalanuvchilar),
`logs/` va `zaxira_*`. Ular `.gitignore` bilan yopilgan, lekin yuklashdan oldin baribir tekshiring:

```bash
git status
```

Ro'yxatda `.env`, `bot.db`, `bot.db-wal`, `logs/`, `zaxira_*` **bo'lmasligi** kerak.

```bash
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/FOYDALANUVCHI/REPO.git
git push -u origin main
```

Git o'rnatilmagan bo'lsa: <https://git-scm.com/download/win> (yoki GitHub Desktop).
Repozitoriy ommaviy bo'lsa ham `.env` va `bot.db` ni hech qachon yuklamang.
Agar token tasodifan yuklangan bo'lsa, darhol BotFather orqali tokenni yangilang.

## Yangi versiyada nima o'zgargan

* **📱 Telegram Mini App (shaxsiy kabinet):** bot ichidagi web server orqali ochiladi —
  profil, TOP, vazifalar, bonus, g'ildirak, do'kon, sumka, referal, botga qarshi X-O va
  Stars orqali Premium. Barcha pul amallari serverda va bot bilan bir xil `economy.py`
  orqali bajariladi; ikki marta bosish coin ikki marta yozmaydi.
* **🎮 Lichkadagi o'yinlar:** endi hamma o'yin bot bilan shaxsiy chatda ham o'ynaladi —
  guruhga qo'shish shart emas. «🎮 O'yinlar» tugmasi o'yin markazini ochadi: TQQ va X-O
  kartasida «O'yinni boshlash» (🤖 botga qarshi), «Do'stlar bilan o'ynash» (inline havola)
  va «Statistika» (bot bilan / do'stlar bilan alohida) bor. Mafia va Taxtlar o'yinida
  «🤖 Bot bilan o'ynash» yakka rejimi qo'shildi (g'alaba uchun +50 🪙).
  `/tqq`, `/xo`, `/mafia`, `/taxt` lichkada yozilsa avtomatik shu rejimda boshlanadi.
* **Kun hisobi:** kunning eng faoli soat 20:00 da e'lon qilinadi. 20:00 dan keyingi faollik
  ERTANGI kunga hisoblanadi (`/top` dagi "Bugun" ham 20:00 da yangi kunga o'tadi).
* **Stavkalar xavfsiz:** tosh-qaychi-qog'oz va X-O da stavka o'yinga qo'shilganda ushlab turiladi,
  o'yin bekor bo'lsa yoki durang chiqsa qaytariladi. Coin "yaratilib" ketmaydi.
  Botga qarshi o'yinda eng ko'p stavka: 100 🪙.
* **Qo'shilish tugmasi yo'q (X-O va Tosh-Qaychi-Qog'oz):** o'yin ochilgach, katakni (X-O) yoki 🪨✂️📄 tugmasini (TQQ) birinchi bosgan odam raqib bo'ladi, stavkasi shu zahoti yechiladi. X-O da raqib birinchi yuradi.
* **Stavka xavfsizligi:** ushlab turilgan stavkalar bazadagi `escrow` jadvalida saqlanadi. Bot o'yin o'rtasida qulab tushsa, qayta yonganda hamma stavka egalariga qaytariladi.
* **X-O:** raqib 2 daqiqada topilmasa o'yin bekor bo'ladi, yurish vaqti 60 soniya
  (o'tib ketsa texnik mag'lubiyat). O'yin ochgan odam «Bekor qilish» tugmasini bosa oladi.
* **Cheklovlar:** zar/dart/basket/futbol/bowling/slot — kuniga jami 10 urinish;
  viktorina — guruhda 60 soniyada 1 savol, kuniga 10 ta to'g'ri javobgacha coin;
  `/son` — 3 daqiqa va har kimga 7 urinish.
* **Viktorina:** 83 ta savol (`quiz_data.py`), hammasi aylanib chiqmaguncha takrorlanmaydi.
* **Faollik:** ball uchun 15 soniya cooldown; 3 belgidan qisqa yoki avvalgisi bilan bir xil matn
  hisoblanmaydi; rasm, stiker, ovozli xabarlar ham hisoblanadi.
* **Havola filtri:** kanaldan avto-forward qilingan postlarni o'chirmaydi; tahrirlab qo'shilgan
  havolani va rasm izohidagi havolani ham ushlaydi.
* **Chaqirish:** `/hamma [izoh]` hammani (adminlar uchun), `/adminlar [izoh]` adminlarni chaqiradi. Odamlar ko'rinmas mention bilan belgilanadi, guruhda uzun ro'yxat chiqmaydi. `/chaqirma` — o'zini chaqiriqlardan chiqarish. Sozlamalar `config.py` oxirida (`CALL_...`).
* **🎭 Mafia:** `/mafia [stavka]` (4-20 kishi), `/mafiaqoida`, `/mafiatugat`. Rollar: mafia, doktor, komissar, kaniz (8+ kishida), tinch aholi. Tungi harakatlar lichkada, kunduzi guruhda muhokama va ovoz berish. Stavka bo'lsa g'oliblar jamg'armani teng bo'lishadi. Sozlamalar `config.py` oxirida (`MAFIA_...`).
* **👋 Salomlashuv va onboarding:** yangi a'zoga qisqa guruh xabari (ism + 3 tugma) 3–5 daqiqada o'chadi,
  ketma-ket qo'shilganlar birlashtiriladi; botga birinchi marta kirgan odam 3 kunda 3 ta qisqa eslatma oladi.
* **📢 Majburiy obuna:** 10 tagacha kanal (0 = cheklovsiz), faqat lichkada tekshiriladi; `/start` havolasi
  2 soat saqlanadi va «✅ Tekshirish» dan keyin referal matni bilan to'liq menyu ochiladi.
* **🗓 Haftalik avto-tadbirlar:** `/hafta on` bilan yoqiladi (standart o'chirilgan) — dushanba reyting,
  chorshanba lotereya, juma mafia, yakshanba konkurs (💎 Premium); kuniga ko'pi bilan 1 ta avto-e'lon.
* **📊 Haftalik DM hisobot:** har dushanba 10:00 da bot egasiga (`ADMIN_ID`) o'tgan hafta bo'yicha
  yangi odamlar, referal ulushi, faol odamlar o'sishi, tadbirlar va qatnashchilar, tadbirlarni
  o'chirgan guruhlar soni yuboriladi. Admin panelda «📈 Haftalik hisobot» — ko'rish va darhol yuborish.
* **🤝 Referal birlashtirildi:** `/taklif` = `/referal` = `/ref`, 30 faollik bali → taklif qiluvchiga +500 🪙,
  taklif qilinganga +50 🪙, 3 taklifda 💎 Premium; asosiy menyuda «👥 Referal».
* **Boshqa:** `.unmute` guruhning odatiy ruxsatlarini qaytaradi; chek summasi xavfsiz o'qiladi;
  Stars donatda guruh tekshiriladi; xotira avtomatik tozalanadi.

Sozlamalar (limitlar, vaqtlar) `config.py` ning oxirida.

## Fayllar

| Fayl | Vazifasi |
|------|----------|
| `main.py` | Botni ishga tushiradi va qulasa qayta yoqadi |
| `config.py` | Sozlamalar (maxfiylari `.env` dan) |
| `.env` | Token, admin ID, karta (HECH KIMGA bermang) |
| `database.py` | Baza, coin yechish/qo'shish, stavka escrow, kunlik limitlar |
| `economy.py` | Bot va Mini App uchun umumiy iqtisod: profil, bonus, g'ildirak, do'kon, vazifa, referal |
| `xogame.py` | X-O qoidalari (g'olib, minimaks) — bot va ilova uchun bir xil |
| `miniapp/` | Mini App backend: `auth.py`, `api.py`, `server.py`, `schema.py`, `games.py` |
| `webapp/` | Mini App frontend: `index.html`, `static/app.css`, `static/app.js` |
| `quiz_data.py` | Viktorina savollari (yangisini qo'shish oson) |
| `utils.py` | Yordamchi funksiyalar |
| `state.py` | Xotiradagi o'yin holatlari |
| `timeutils.py` | Vaqt va "faollik kuni" hisobi |
| `middlewares.py` | Guruhlarni kuzatish |
| `tasks.py` | Kunlik/haftalik e'lon, zaxira nusxa, tozalash |
| `weekly.py` | 🗓 haftalik avto-tadbirlar: reyting, lotereya, mafia, konkurs |
| `eventlog.py` | 📊 tadbirlar jurnali (tur, guruh, sana, qatnashchilar) |
| `owner_report.py` | 📊 bot egasiga haftalik DM hisobot |
| `blocking.py` | 🚫 bloklash: `blocked_users`, `blocked_names`, `seen_users` |
| `middlewares.py` | `BlockGate` (bloklanganlarni tashlash) va guruhlarni yozish |
| `subscription.py` | 📢 majburiy obuna: kanallar, tekshirish, /start ni davom ettirish |
| `handlers/menu.py` | /start, /menu, /help, menyu tugmalari |
| `handlers/profile.py` | /profil, /bonus, /top |
| `handlers/games.py` | Zar, viktorina, son topish, haqiqat/jasorat |
| `handlers/play.py` | 🎮 lichkadagi o'yin markazi, kartalar, statistika |
| `handlers/rps.py` | Tosh-qaychi-qog'oz (2-8 kishi yoki botga qarshi) |
| `handlers/xo.py` | X-O (2 kishi yoki minimaks botga qarshi) |
| `handlers/solo.py` | 🎭 Mafia/Taxt yakka rejimi (botlarga qarshi) |
| `dm_stats.py` | lichkadagi o'yin statistikasi (bot/friend) |
| `handlers/call.py` | /hamma, /adminlar — ko'rinmas mention bilan chaqirish |
| `handlers/mafia.py` | Mafia o'yini |
| `handlers/shop.py` | Unvonlar do'koni |
| `handlers/donate.py` | Donat: Stars va karta+chek |
| `handlers/moderation.py` | .mute .ban .warn ... va /sozlama |
| `handlers/admin.py` | Admin panel, reklama |
| `handlers/daily.py` | /kunlik (sinov) |
| `handlers/activity.py` | Faollik ballari, havola filtri (eng oxirgi) |
| `handlers/errors.py` | Xatolarni adminga yuborish |
| `v3.py` | Uylar, mavsum, konkurs, guruh do'koni, tug'ilgan kun, Pro daraja |
| `v5.py` | VIP, klan, qora bozor, referal, tanga do'koni |
| `game_addons.py` | O'yin oxiri matni, reklama belgisi, reply statistikasi |
| `extras.py` | Premium, vazifalar, yutuqlar, guruh sozlamalari |
| `handlers/personal_menu.py` | Shaxsiy menyu: bio, maqtovlar, yurakchalar, yordam |
| `handlers/weekly.py` | 🗓 `/hafta` — haftalik tadbirlarni yoqish/o'chirish, lotereya narxi |
| `handlers/admin_tugma.py` | To'liq tugmali admin panel |

## 💎 Yangi: Premium, vazifalar, yutuqlar, kino viktorina

* **Odam premiumi** (`/premium`, 75 ⭐ / 30 kun): 💎 belgi, `/unvon` (o'zi tanlagan unvon), kunlik bonus +50%,
  zar/dart/slot limiti 15, maxsus profil kartochkasi va statistika, `/hamma` cooldown yo'q,
  `/mafiabolmayman` (faqat stavkasiz o'yinlarda). Premium coin bermaydi va faqat ⭐ Stars bilan sotiladi.
* **Guruh premiumi** (`/guruhpremium`, 300 ⭐ / 30 kun): kunlik g'olib vaqti va matni (`/kunlikvaqt`, `/kunlikmatn`),
  salomlashuv (`/salom`) va captcha (`/captcha on`), guruhning o'z savollari (`/savolqosh`, `/savollar`, `/savolochir`),
  hisobot rasmi (`/hisobot`, `/hisobot oy`), reklamalar yuborilmaydi.
* **To'lov:** bir martalik (30 kun) yoki har oy avtomatik Stars obunasi. Narxlar `config.py` da (`PREMIUM_...`).
* **Bot egasi:** `/premiumber USER_ID [kun]`, `/gpremiumber CHAT_ID [kun]` (kun=0 — o'chirish). Admin panelda premium va kunlik statistika.
* **👑 Bot egasi paneli (`/panel`) — hammasi tugmalar bilan (buyruq yozish shart emas):**
  📊 statistika va 🔗 referal statistikasi, 📈 haftalik hisobot, 👥 guruhlar (💎 Premium / 👑 Pro berish,
  🗓 haftalik tadbirlarni yoqish/o'chirish, invite link, shu guruhga rassilka), 👤 foydalanuvchilar
  (🔎 `@username` / ID / forward orqali izlash, premium va coin berish, o'chirish), 💎 **Premium / Pro**
  (7 / 30 / 90 / 365 kun yoki 0 — o'chirish), 🚫 **Bloklash**, 🎁 konkurs, 📢 majburiy obuna, rassilka,
  reklama matnlari, 💾 baza nusxasi.
* **🚫 Bloklash:** panelda `@username`, ID yoki odamning xabarini forward qilib bloklanadi. Bloklangan odamga
  bot **shaxsiy chatda ham, guruhda ham** javob bermaydi (barcha update'lar `BlockGate` bilan tashlanadi).
  ID noma'lum bo'lsa blok username bo'yicha saqlanadi va odam birinchi marta yozganda ishlaydi.
  Bot egasini bloklab bo'lmaydi; blokdan chiqarish ham bitta tugma bilan.
* **📋 Kunlik vazifalar** (`/vazifa`): 3 ta vazifa + hammasi bajarilsa qo'shimcha mukofot (`QUEST_...` sozlamalari).
* **🏆 Yutuqlar** (`/yutuq`): 17 ta nishon, profilda ko'rinadi, ba'zilari coin beradi.
* **🎬 Kino viktorina** (`/kino`): `kino_data.py` ga o'zingizning (masalan, o'zbek) filmlaringizni qo'shing.
* **Jurnal:** xatolar va qulashlar `logs/bot.log` fayliga yoziladi.
* **VPS:** `deploy/VPS_QOLLANMA.md` va `deploy/gamebot.service`.
* Captcha ishlashi uchun bot guruhda admin bo'lib, «A'zolarni cheklash» huquqiga ega bo'lishi kerak.

Yangi fayllar: `extras.py` (premium/vazifa/yutuq mantiqi), `report.py` (hisobot rasmi), `kino_data.py`,
`handlers/premium.py`, `handlers/quests.py`. Rasm uchun `pip install -r requirements.txt` (Pillow) kerak.


## 🏰 Mafiya: Taxtlar o'yini (`/taxt [stavka]`)
5-12 kishi. Rollar: Oddiy xalq, Maester, Varys, Qirol Qo'li, Tungi Qorovul, Qarg'a xabarchisi (sodiqlar); Tun Qiroli, Oq yurar (Tun qo'shini); Ajdarlar malikasi (yakka).
Buyruqlar: `/taxt`, `/taxtqoida`, `/taxttugat`, `/uy` (uy tanlash: Stark 🐺, Lannister 🦁, ...). Sozlamalar `config.py` oxirida (`TAXT_...`). Kod: `handlers/taxt.py`. Eski «Mafia» (`/mafia`) o'zgarishsiz turadi.


## 🌱 Yangi a'zolar va obuna

* **👋 Guruhda salomlashuv:** yangi a'zo qo'shilganda qisqa foydali xabar — ismi, 🎁 boshlang'ich coinlar va 3 ta tugma
  (🎁 Kunlik bonus, 🎮 O'yinlar, 🏆 Reyting). Xabar 3–5 daqiqadan keyin o'chadi, ketma-ket qo'shilganlar bitta xabarda
  birlashtiriladi. `/sozlama` → «👋 Yangi a'zoga salom» bilan o'chiriladi; 💎 premium guruhning o'z salomlashuvi ustidan yozmaydi.
* **🪄 3 kunlik onboarding:** botga birinchi marta kirgan odamga 3 kunda 3 ta qisqa eslatma (o'yinlar, bonus, referal).
* **📢 Majburiy obuna** (admin panel → «📢 Majburiy obuna»): 10 tagacha kanal, 0 ta bo'lsa cheklov yo'q.
  Kanal `@username` yoki forward orqali qo'shiladi; bot kanalda admin bo'lishi kerak, aks holda ogohlantiradi.
  Tekshiruv **faqat lichkada** (`/start` va shaxsiy xabarlarda) bo'ladi. Har bir kanal bo'yicha «bot orqali nechta odam keldi»
  ko'rsatiladi. Obuna to'sib qo'ygan `/start` havolasi 2 soat saqlanadi: «✅ Tekshirish» bosilgach referal matni va to'liq menyu ochiladi.


## 🌱 v3: jamiyat, o'sish va savdo (v3.py)

**Jamiyat (hamma guruhga bepul)**
* 🏰 **Uylar jangi** (`/uylar`): har haftada uylar (`/uy` bilan tanlanadi) faol xabar, o'yin g'alabasi va viktorinadan ball to'playdi
  (bir odam kuniga eng ko'pi `HOUSE_DAILY_CAP`). Hafta uyi ismi yonida 🏰 belgisi turadi va a'zolarining kunlik bonusi +10%.
* 🏆 **Mavsumlar**: har oy TOP-3 aniqlanadi, ismi yonida butun keyingi oy «🥇 Dekabr chempioni» turadi. `/shon` — g'oliblar zali.
* 🎁 **Konkurs**: `/konkurs 2h 500` yoki `/konkurs 1d x3 1000` yoki `/konkurs 3h Matnli sovg'a`. Coin sovg'a boshlovchining O'Z hisobidan olinadi.
* 🛒 **Guruh do'koni**: `/gdokonqosh unvon 800 🌟 Yulduz` (avtomatik) yoki `/gdokonqosh xizmat 300 Pin 1 kunga | tavsif` (admin bajaradi,
  72 soatda bajarilmasa coin qaytadi), `/gdokon`, `/gdokonochir ID`.
* 🎂 **Tug'ilgan kun**: `/tugilgan 25.12` (faqat o'z xohishi bilan, `/tugilgan ochir`), `/tugilganlar`. Bot soat 09:00 dan keyin tabriklaydi va +100 🪙 beradi.
* 🧹 **Admin vositalari** (`/sozlama` da tugmalar): 🌊 anti-flood, 🧹 kirdi/chiqdi xabarlarini o'chirish. So'z filtri: `/soz qosh so'z`, `/soz ochir so'z`, `/sozlar`.

**💎 Premium guruh qo'shimchalari**: `/kartochka on` (rasmli «Xush kelibsiz», `/qoidalar`, `/kanal` tugmalari), `/tungi 23:00 07:00` (tungi rejim),
yakshanba kuni avtomatik hisobot rasmi.

**👑 Pro daraja** (`/guruhpro`, 600 ⭐ / 30 kun; Pro = hamma premium imkoniyatlari + quyidagilar)
* 🥊 `/turnir on 50` — haftalik turnir: kirish to'lovlaridan fond, g'olib X-O/TQQ/Mafia/Taxt o'yinlarida g'alaba ball beradi, TOP-3 fondni bo'lishadi (10% komissiya).
* 🎟 `/lotereya ochish 50 24h` — chipta coin bilan, jackpot (10% komissiya yo'qoladi).
* 🗓 **Haftalik avto-tadbirlar** (`/hafta`, standart holatda **o'chirilgan**, admin yoqadi): har kuni 19:00 (Toshkent) —
  dushanba 🏆 haftalik reyting (g'olibga coin), chorshanba 🎟 24 soatlik lotereya, juma 🎭 mafia kechasi,
  yakshanba 🎁 konkurs (g'olibga 💎 Premium kunlari) + e'lon. Kuniga ko'pi bilan **1 ta avto-e'lon** (shu kuni 20:00 dagi
  kunlik e'lon tashlanmaydi), eng yangi e'lon pin qilinadi, eskisi o'chiriladi. Oddiy guruhda lotereya narxi qat'iy
  `WEEKLY_LOTTERY_PRICE` (50 🪙 / 24 soat), 👑 Pro guruh o'zini tanlaydi: `/hafta lotereya 100`.
  Restartga chidamli: yozuv faqat xabar ketgach saqlanadi, yarim qolgan lotereya/konkurs qayta e'lon qilinadi.
* 🌍 `/globalreyting on` (admin) — guruh `/guruhlar` ro'yxatiga qo'shiladi; 👑 Pro va 💎 premium guruhlar belgi bilan ajralib turadi.

**Savdo**: `/sinov` — har bir guruhga bir marta 3 kun bepul premium (guruhda kamida 5 faol a'zo). Premium buyrug'ini bosgan admin nima ochilishini qisqa ko'radi.
Bot egasi: `/proberish CHAT_ID [kun]`.

**Iqtisod himoyasi**: yangi mukofotlar (taklif, tug'ilgan kun, mavsum) guruh bo'yicha kunlik limitga ega (`MINT_DAILY_CAP`). Konkurs, lotereya, turnir va do'kon
odamlarning o'z coinlari hisobidan; lotereya, turnir va do'kon coinni qisman yo'qotadi (komissiya). Hammasi `config.py` oxirida sozlanadi.
Ommaviy xabarlar orasida `BCAST_DELAY` soniya pauza bor.

## 🎮 v5: VIP, klanlar, qora bozor, referal (`v5.py`)

* **👑 VIP** (`/vip`): kengaytirilgan imkoniyatlar; bot egasi `/vipber USER_ID [kun]` bilan beradi.
* **🛡 Klanlar** (`/klan`, `/klan_qosh`, `/klan_chiq`, `/klanlar`): guruhda klan ochish, a'zo qo'shish va klan reytingi.
* **🛒 Tanga do'koni** (`/tanga_shop`): Mute, Sirli Sandiq va boshqa real ishlaydigan buyumlar; `/sumka` — inventar.
* **🕶 Qora bozor** (`/qora_bozor`): haftalik yangilanadigan cheklangan buyumlar.
* **🤝 Referal** (`/ref`, `/referal`, `/taklif` — hammasi bitta karta): shaxsiy havola `?start=ref_ID` (har qanday guruhda ham,
  lichkada ham). Taklif qilingan odam guruhda **30 faollik ball** to'plagach: sizga **+500 🪙**, unga **+50 🪙**.
  Darajalar: 1 / 3 (💎 3 kun Premium) / 5 (🪙 2 000) / 10 (🪙 5 000 + 💎 7 kun Premium). Soxta akkauntdan himoya:
  o'ziga taklif yo'q, allaqachon tanish bo'lgan odam hisoblanmaydi, kuniga 5 ta va guruh bo'yicha kunlik coin limiti,
  taklif 14 kunda tasdiqlanmasa bekor bo'ladi. `/taklifreyting` — eng ko'p taklif qilganlar. Asosiy menyuda «👥 Referal».
* **🎡 `/spin`**: kunlik sovrin g'ildiragi (kunlik limit atomik).
* **🎉 Qo'shimcha** (`jonli.py`): `/jonlanish`, `/duel`, `/obhavo`, `/kurs`, `/namoz`, `/eslatma`.
* **👤 Shaxsiy menyu** (`handlers/personal_menu.py`): «Men haqimda», «Maqtovlar», «Yurakchalarim», «Yordam».
