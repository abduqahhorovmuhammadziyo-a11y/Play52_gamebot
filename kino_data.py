"""🎬 Kino viktorinasi savollari.

Har bir qator:  (tur, ishora, film nomi, guruh)
  * tur:    "emoji" — emoji bilan topishmoq, "tavsif" — qisqa tavsifdan topish
  * ishora: emoji yoki tavsif matni (film nomini O'ZINI yozmang!)
  * film nomi: to'g'ri javob
  * guruh:  noto'g'ri javoblar SHU guruhdagi boshqa filmlardan olinadi (kamida 4 ta film bo'lsin):
            "jahon" (jonli filmlar), "mult" (multfilmlar), "sovet" (sovet klassikasi), "serial"

Yangi savol qo'shish: ro'yxat oxiriga shu formatda qator qo'shing. UZFILM guruhingiz uchun o'zbek
filmlarini ham shu yerga qo'shing, masalan:
    ("tavsif", "<film haqida 1-2 gap, nomisiz>", "<film nomi>", "uzbek"),
va kamida 4 ta "uzbek" guruhidagi film yozing (aks holda javob variantlari yetmaydi, ular o'tkazib yuboriladi).
"""
import random

KINO_RAW = [
    # ------------------------------------------------------------------ jahon filmlari
    ("emoji", "🚢🧊💔🌊", "Titanic", "jahon"),
    ("emoji", "⚡👓🦉🪄", "Harry Potter", "jahon"),
    ("emoji", "💍🌋🧙‍♂️🏔", "The Lord of the Rings", "jahon"),
    ("emoji", "🏠👦🎄🧨", "Home Alone", "jahon"),
    ("emoji", "🦖🧬🏝🚙", "Jurassic Park", "jahon"),
    ("emoji", "🕷🕸🏙🦸‍♂️", "Spider-Man", "jahon"),
    ("emoji", "🏴‍☠️⚓🦜🍾", "Pirates of the Caribbean", "jahon"),
    ("emoji", "🦈🏖🚤😱", "Jaws", "jahon"),
    ("tavsif", "Rim arenasida jang qilgan sarkarda o'z oilasining qotili imperatordan qasos oladi.", "Gladiator", "jahon"),
    ("tavsif", "Kompyuter dasturchisi Neo haqiqat deb bilgan dunyo aslida simulyatsiya ekanini bilib oladi. Unga qizil yoki ko'k tabletka taklif qilinadi.", "The Matrix", "jahon"),
    ("tavsif", "O'g'rilar guruhi odamlarning tushiga kirib, ularning ongiga g'oya joylashtirishga urinadi.", "Inception", "jahon"),
    ("tavsif", "Astronavtlar insoniyatni qutqarish uchun qurt teshigi orqali boshqa galaktikaga uchishadi.", "Interstellar", "jahon"),
    ("tavsif", "Kelajakdan yuborilgan robot-qotil Sara Konnorni topishga urinadi.", "The Terminator", "jahon"),
    ("tavsif", "Yosh Marti sehrli DeLorean mashinasida 1955-yilga tushib qoladi.", "Back to the Future", "jahon"),
    ("tavsif", "Oddiy yurakli odam skameykada o'tirib, hayotidagi g'alati voqealarni notanish odamlarga gapirib beradi. Hayotni shokolad qutisiga o'xshatadi.", "Forrest Gump", "jahon"),
    ("tavsif", "Nogiron sobiq dengiz piyodasi Pandora sayyorasida na'vi xalqi orasida ularga o'xshatib yaratilgan sun'iy tanada yashaydi.", "Avatar", "jahon"),
    ("tavsif", "Filadelfiyalik bokschi Rokki Balboa chempion bilan jang qilish imkoniga ega bo'ladi.", "Rocky", "jahon"),
    ("tavsif", "Bola Elliott uyida begona sayyoradan kelgan mehribon maxluqni yashirib asraydi.", "E.T.", "jahon"),
    ("tavsif", "Gotham shahrida Joker tartibsizlik uyushtiradi, Batman esa uni to'xtatishga urinadi.", "The Dark Knight", "jahon"),
    ("tavsif", "Iron Man, Thor, Hulk va Captain America Nyu-Yorkda o'zga sayyoraliklar qo'shiniga qarshi birlashadi.", "The Avengers", "jahon"),
    ("tavsif", "Maktab o'quvchisi Piter Parker o'rgimchak chaqqach g'ayrioddiy kuchga ega bo'ladi.", "Spider-Man", "jahon"),
    ("tavsif", "Yosh jedi Luk Skayuoker imperiyaga va Darth Vaderga qarshi isyonchilar safida kurashadi.", "Star Wars", "jahon"),
    # ------------------------------------------------------------------ multfilmlar
    ("emoji", "🦁👑🌅🐗", "The Lion King", "mult"),
    ("emoji", "🐀👨‍🍳🍝🇫🇷", "Ratatouille", "mult"),
    ("emoji", "🤠🚀🧸🧒", "Toy Story", "mult"),
    ("emoji", "🐠🌊🔍👨‍👦", "Finding Nemo", "mult"),
    ("emoji", "🏮🪔🧞‍♂️🐒", "Aladdin", "mult"),
    ("emoji", "🐼🥋🥟🐉", "Kung Fu Panda", "mult"),
    ("emoji", "🎈🏠👴🐕", "Up", "mult"),
    ("emoji", "🏎⚡🛣🏁", "Cars", "mult"),
    ("tavsif", "Yashil ogr botqoqda yashaydi. U malikani qutqaradi, yonida gapiruvchi eshak yuradi.", "Shrek", "mult"),
    ("tavsif", "Muz va qor sehriga ega qirolicha Elza shohlikni beixtiyor qishga aylantirib yuboradi.", "Frozen", "mult"),
    ("tavsif", "Meksikalik bola Migel musiqa taqiqlangan oilasidan chiqib, o'liklar mamlakatiga tushib qoladi.", "Coco", "mult"),
    ("tavsif", "Nyu-York hayvonot bog'idan qochgan sher, zebra, begemot va jirafa Afrika yaqinidagi orolga tushib qolishadi.", "Madagascar", "mult"),
    ("tavsif", "Mammut Manni, yalqov Sid va tishli yo'lbars Diyego odam chaqalog'ini ota-onasiga olib borishadi.", "Ice Age", "mult"),
    ("tavsif", "Qiz otasi o'rniga erkak qiyofasida armiyaga yozilib, Xitoyni himoya qiladi.", "Mulan", "mult"),
    ("tavsif", "Yosh qiz sehrlangan shahzoda-maxluqning qasrida qolib ketadi.", "Beauty and the Beast", "mult"),
    ("tavsif", "Yovuz Gru uchta yetim qizni asrab oladi, unga sariq yordamchilar — minionlar xizmat qiladi.", "Despicable Me", "mult"),
    # ------------------------------------------------------------------ sovet klassikasi
    ("tavsif", "Ixtirochi vaqt mashinasi yasaydi va podsho Ivan Dahshatli zamonaviy Moskvaga tushib qoladi.", "Ivan Vasilyevich kasbini o'zgartiradi", "sovet"),
    ("tavsif", "Chet el safarida oddiy xizmatchining gips solingan qo'liga kontrabandachilar olmos yashirib qo'yishadi.", "Brilliant qo'l", "sovet"),
    ("tavsif", "Talaba Shurik folklor yig'ish uchun Kavkazga boradi va qizni majburan uzatish rejasiga aralashib qoladi.", "Kavkaz asiri", "sovet"),
    ("tavsif", "Yangi yil oldidan hammomga borgan do'stlar adashtirib, Moskvalik yigitni Leningradga jo'natib yuborishadi. U o'z uyiga o'xshash manzilga kiradi.", "Taqdir ironiyasi", "sovet"),
    ("tavsif", "Uch qiz do'st yotoqxonada tanishadi. Yigirma yildan keyin ularning taqdiri turlicha kechadi. Film Oskar mukofotini olgan.", "Moskva ko'z yoshlariga ishonmaydi", "sovet"),
    ("tavsif", "Qizil armiya askari Suxov Turkiston cho'lida bosmachilardan sobiq harem ayollarini himoya qiladi.", "Cho'lning oq quyoshi", "sovet"),
    ("tavsif", "Sovet razvedkachisi Isayev Germaniyada fashistlar rahbariyati orasida Shtirlits nomi bilan ishlaydi.", "Bahorning 17 lahzasi", "sovet"),
    # ------------------------------------------------------------------ seriallar
    ("tavsif", "Qarzdor odamlar katta pul uchun bolalar o'yinlarida o'lim bilan o'ynashadi.", "Squid Game", "serial"),
    ("tavsif", "Professor boshchiligidagi guruh Ispaniya pul zarb qilish zavodini talon qiladi. Ularning niqobi Dali ko'rinishida.", "Money Heist", "serial"),
    ("tavsif", "Kichik shaharda bola g'oyib bo'ladi, sirli qiz Eleven va «Teskari dunyo» haqida sirlar ochiladi.", "Stranger Things", "serial"),
    ("tavsif", "Kimyo o'qituvchisi saratonga chalingach, oilasini ta'minlash uchun noqonuniy biznesga kirishadi.", "Breaking Bad", "serial"),
    ("tavsif", "Westeros qit'asida bir necha xonadon Temir taxt uchun kurashadi.", "Game of Thrones", "serial"),
    ("tavsif", "Addams oilasining qizi Nevermor akademiyasida sirli qotilliklarni tekshiradi.", "Wednesday", "serial"),
]


def _build():
    by_group = {}
    for _kind, _clue, title, group in KINO_RAW:
        by_group.setdefault(group, []).append(title)
    out = []
    for kind, clue, title, group in KINO_RAW:
        others = [t for t in dict.fromkeys(by_group[group]) if t != title]
        if len(others) < 3:
            continue  # variantlar yetmaydi: savol o'tkazib yuboriladi
        head = "Emoji orqali filmni toping:" if kind == "emoji" else "Qaysi film?"
        out.append((f"{head} {clue}", title, random.sample(others, 3)))
    return out


KINO = _build()
