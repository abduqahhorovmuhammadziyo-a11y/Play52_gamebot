# Botni VPS serverga ko'chirish (Ubuntu 22.04/24.04, oyiga ~5$)

Bot kompyuteringiz o'chsa yoki internet uzilsa to'xtaydi. VPS da u 24/7 ishlaydi.

## 1. Server olish
Istalgan VPS (Hetzner, DigitalOcean, Contabo va h.k.), eng kichik tarif (1 GB RAM) yetadi.
Tizim: Ubuntu 24.04. Serverga ulaning:  `ssh root@SERVER_IP`

## 2. Tayyorlash
```bash
apt update && apt install -y python3-venv python3-pip unzip
adduser --disabled-password --gecos "" gamebot
```

## 3. Fayllarni ko'chirish (o'z kompyuteringizdan, PowerShell)
Avval bot papkasini zip qiling (`venv`, `__pycache__` va `zaxira_*` papkalarisiz), keyin:
```powershell
scp gamebot.zip root@SERVER_IP:/home/gamebot/
```
Serverda:
```bash
su - gamebot
unzip gamebot.zip -d gamebot   # agar ichida yana "gamebot" papka chiqsa, fayllarni bir daraja yuqoriga ko'chiring
cd gamebot
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```
`.env` (token, ADMIN_ID...) va `bot.db` (coinlar, reyting) zip ichida bo'lsa, ular ham ko'chadi.
**Diqqat:** bu ikki faylni GitHubga hech qachon yuklamang (`.gitignore` da yopilgan).

## 4. Sinab ko'rish
```bash
./venv/bin/python main.py
```
Bot javob bersa, Ctrl+C bosing.
**MUHIM:** bir tokenda faqat BITTA bot ishlashi kerak. Kompyuteringizdagi botni to'xtating!

## 5. Doimiy ishlatish (systemd)
Root sifatida (`exit` bilan gamebot'dan chiqing):
```bash
cp /home/gamebot/gamebot/deploy/gamebot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now gamebot
```
Foydali buyruqlar:
```bash
systemctl status gamebot        # holati
journalctl -u gamebot -f        # jonli jurnal
tail -f /home/gamebot/gamebot/logs/bot.log
systemctl restart gamebot       # qayta yoqish (yangilashdan keyin)
```

## 6. Mini App uchun HTTPS (nginx + Let's Encrypt)

Telegram Mini App faqat **HTTPS** manzil bilan ochiladi. Bot ichidagi web server
`WEBAPP_HOST:WEBAPP_PORT` (odatda `0.0.0.0:8080`) da ishlaydi; tashqariga nginx chiqaradi.

1. Domenni serverga yo'naltiring (A yozuv: `gamebot.example.uz` → `SERVER_IP`).
2. nginx va sertifikat vositasini o'rnating:
   ```bash
   apt install -y nginx certbot python3-certbot-nginx
   ```
3. `/etc/nginx/sites-available/gamebot` faylini yarating:
   ```nginx
   server {
       listen 80;
       server_name gamebot.example.uz;
       location / {
           proxy_pass http://127.0.0.1:8080;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }
   }
   ```
4. Saytni yoqing va sertifikat oling:
   ```bash
   ln -s /etc/nginx/sites-available/gamebot /etc/nginx/sites-enabled/gamebot
   nginx -t && systemctl reload nginx
   certbot --nginx -d gamebot.example.uz
   ```
5. `.env` faylida:
   ```
   WEBAPP_ENABLED=1
   WEBAPP_HOST=127.0.0.1
   WEBAPP_PORT=8080
   WEBAPP_URL=https://gamebot.example.uz
   WEBAPP_DEV_UID=0
   ```
6. `systemctl restart gamebot`. Jurnalda `Mini App tayyor` chiqishi kerak.
   Telegramda botni qayta oching — menyuda «📱 Kabinet» tugmasi paydo bo'ladi.

**Muhim:** `WEBAPP_DEV_UID=0` bo'lmasa, Telegram imzosisiz kirish ochiq qoladi.
Portni tashqi dunyoga ochmang (faqat nginx orqali); `ufw` ishlatilsa, 80/443 yetarli.

## 7. Yangilash
Yangi `yangilash.py` ni serverga yuklab, bot papkasida ishga tushiring, keyin `systemctl restart gamebot`.

## 8. Zaxira
Bot har kuni baza nusxasini sizga (ADMIN_ID) Telegramda yuboradi. Qo'shimcha: oyda bir marta
`/home/gamebot/gamebot/bot.db` ni o'z kompyuteringizga yuklab oling (`scp`).
