import random

# Tartib: (savol, TO'G'RI javob, xato, xato, xato)
SAVOLLAR = [
("Stark xonadoni ramzi nima?","Bo‘ri","Sher","Ajdar","Kiyik"),
("Lannister xonadoni ramzi nima?","Sher","Bo‘ri","Kraken","Atirgul"),
("Targaryen xonadoni ramzi nima?","Uch boshli ajdar","Kiyik","Burgut","Quyosh"),
("Baratheon xonadoni ramzi nima?","Kiyik","Sher","Alabalik","Ilon"),
("Greyjoy xonadoni ramzi nima?","Kraken","Akula","Qarg‘a","Ot"),
("Tyrell xonadoni ramzi nima?","Atirgul","Quyosh","Sher","Lochin"),
("Martell xonadoni ramzi nima?","Nayza sanchilgan quyosh","Ilon","Chayon","Atirgul"),
("Tully xonadoni ramzi nima?","Alabalik","Burgut","Bo‘ri","Kraken"),
("Arryn xonadoni ramzi nima?","Lochin va oy","Alabalik","Ayiq","Kiyik"),
("Bolton xonadoni ramzi nima?","Terisi shilingan odam","Qora qarg‘a","Ikki minora","Qilich"),
("Mormont xonadoni ramzi nima?","Ayiq","Bo‘ri","Ot","Burgut"),
("Frey xonadoni ramzi nima?","Ikki minora","Ko‘prikdagi sher","Kalit","Baliq"),
("Starklarning shiori qaysi?","Qish yaqinlashmoqda","Olov va qon","G‘azab bizniki","Biz ekmaymiz"),
("Targaryenlarning shiori qaysi?","Olov va qon","Qish yaqinlashmoqda","Meni eshiting","Kuchayib boramiz"),
("Baratheonlarning shiori qaysi?","G‘azab bizniki","Olov va qon","Oila, burch, sharaf","Egilmas"),
("Greyjoylarning shiori qaysi?","Biz ekmaymiz","Meni eshiting","Kuchayib boramiz","Olov va qon"),
("Tyrellarning shiori qaysi?","Kuchayib boramiz","Biz ekmaymiz","G‘azab bizniki","Meni eshiting"),
("Starklarning qal’asi qaysi?","Winterfell","Casterly Rock","Riverrun","Pyke"),
("Lannisterlarning qal’asi qaysi?","Casterly Rock","Highgarden","Dreadfort","Eyrie"),
("Tyrellarning qal’asi qaysi?","Highgarden","Sunspear","Riverrun","Harrenhal"),
("Tully xonadoni qal’asi qaysi?","Riverrun","The Twins","Eyrie","Pyke"),
("Arrynlarning qal’asi qaysi?","Eyrie","Dreadfort","Storm’s End","Winterfell"),
("Greyjoylarning qal’asi qaysi?","Pyke","Dragonstone","Highgarden","Riverrun"),
("Boltonlarning qal’asi qaysi?","Dreadfort","Last Hearth","Karhold","Harrenhal"),
("Martellarning qarorgohi qaysi?","Sunspear","Oldtown","Meereen","Pyke"),
("Yetti Qirollik poytaxti qaysi?","King’s Landing","Winterfell","Oldtown","Braavos"),
("Temir Taxt kim buyrug‘i bilan yasalgan?","Aegon I","Robert Baratheon","Aerys II","Tywin Lannister"),
("Tungi Soqchilar qayerni qo‘riqlaydi?","Devorni","King’s Landingni","Dorneni","Temir orollarni"),
("Tungi Soqchilarning bosh qal’asi qaysi?","Castle Black","Dreadfort","Dragonstone","Harrenhal"),
("Jon Snow bo‘risining ismi nima?","Ghost","Nymeria","Grey Wind","Summer"),
("Arya bo‘risining ismi nima?","Nymeria","Lady","Ghost","Shaggydog"),
("Sansa bo‘risining ismi nima?","Lady","Summer","Nymeria","Ghost"),
("Robb bo‘risining ismi nima?","Grey Wind","Ghost","Summer","Shaggydog"),
("Bran bo‘risining ismi nima?","Summer","Lady","Grey Wind","Nymeria"),
("Rickon bo‘risining ismi nima?","Shaggydog","Ghost","Summer","Lady"),
("Quyidagilardan qaysi biri Daenerys ajdari?","Drogon","Balerion","Vhagar","Meraxes"),
("Tun Qiroli qaysi ajdarni o‘zinikiga aylantirgan?","Viserion","Drogon","Rhaegal","Balerion"),
("Daenerysning birinchi eri kim?","Khal Drogo","Daario","Jorah","Hizdahr"),
("Daenerysning akasi, ‘oltin toj’ olgan kim?","Viserys","Rhaegar","Aegon","Aemon"),
("Aryaning ignasimon qilichi nima deb ataladi?","Needle","Ice","Longclaw","Oathkeeper"),
("Ned Starkning qilichi nomi nima?","Ice","Needle","Longclaw","Widow’s Wail"),
("Jon Snowning Valyriya qilichi qaysi?","Longclaw","Ice","Heartsbane","Oathkeeper"),
("Jaime Briennega bergan qilich nomi?","Oathkeeper","Longclaw","Needle","Dawn"),
("Samwell oilasidan olib ketgan qilich qaysi?","Heartsbane","Ice","Longclaw","Widow’s Wail"),
("Joffreyning to‘yda olgan qilichi nomi?","Widow’s Wail","Oathkeeper","Needle","Heartsbane"),
("Jonga Longclaw qilichini kim bergan?","Jeor Mormont","Ned Stark","Stannis","Aemon"),
("Ned Starkni kimning buyrug‘i bilan qatl qilishgan?","Joffrey","Cersei","Tywin","Robert"),
("Ned Starkni qatl qilgan jallod kim?","Ilyn Payne","The Hound","The Mountain","Bronn"),
("Branni minoradan kim itarib yuborgan?","Jaime Lannister","Cersei","Theon","Joffrey"),
("Robert Baratheonni qaysi hayvon yaralagan?","To‘ng‘iz","Ayiq","Bo‘ri","Sher"),
("Aerys II ni kim o‘ldirgan?","Jaime Lannister","Robert","Ned","Tywin"),
("‘Qirol qotili’ laqabli qahramon kim?","Jaime","Tyrion","Bronn","Sandor"),
("‘It’ (The Hound) kim?","Sandor Clegane","Gregor Clegane","Bronn","Podrick"),
("‘Tog‘’ (The Mountain) kim?","Gregor Clegane","Sandor Clegane","Hodor","Tormund"),
("‘Kichik barmoq’ laqabli kim?","Petyr Baelish","Varys","Pycelle","Qyburn"),
("‘O‘rgimchak’ laqabli kim?","Varys","Baelish","Tyrion","Qyburn"),
("‘Piyoz ritsari’ kim?","Davos Seaworth","Bronn","Jorah","Beric"),
("Tyrion Eyriedagi duelda kim tufayli qutulgan?","Bronn","Jaime","Podrick","Jorah"),
("Tyrion o‘z otasini nima bilan o‘ldirgan?","Arbalet","Xanjar","Zahar","Qilich"),
("Joffrey qanday o‘lgan?","Zaharlangan","Qilichdan","Yiqilib","Olovda"),
("Joffreyni zaharlashni kim uyushtirgan (Baelish bilan)?","Olenna Tyrell","Sansa","Tyrion","Margaery"),
("‘Qizil to‘y’ qaysi xonadon qal’asida bo‘lgan?","Frey","Bolton","Tully","Lannister"),
("Robb Starkni kim o‘ldirgan?","Roose Bolton","Walder Frey","Ramsay","Jaime"),
("Robb Stark kimga uylangan (serialda)?","Talisa","Roslin","Margaery","Jeyne Poole"),
("Qizil to‘yda kimning to‘yi nishonlangan?","Edmure Tully","Robb Stark","Walder Rivers","Joffrey"),
("Theonga Ramsay qanday ism bergan?","Reek","Hodor","Snow","Rat"),
("Theonning opasi kim?","Yara","Asha Stark","Osha","Meera"),
("Hodorning asl ismi nima?","Wylis","Walder","Willem","Rodrik"),
("‘Hodor’ so‘zi qaysi iboradan kelib chiqqan?","Hold the door","Hide or die","Hold your ground","Horse and rider"),
("Samwellning sevgilisi kim?","Gilly","Ygritte","Meera","Shae"),
("Jonning yovvoyilar orasidagi sevgilisi kim?","Ygritte","Gilly","Osha","Val"),
("Yovvoyilarning ‘Devor ortidagi qiroli’ kim?","Mance Rayder","Tormund","Craster","Orell"),
("Jon Snowning haqiqiy onasi kim?","Lyanna Stark","Catelyn","Ashara","Elia"),
("Jon Snowning haqiqiy otasi kim?","Rhaegar Targaryen","Ned Stark","Robert","Aerys"),
("Jon Snowning haqiqiy ismi nima?","Aegon Targaryen","Aemon Stark","Jaehaerys Snow","Rhaegar II"),
("Qizil ruhoniy ayol kim?","Melisandre","Quaithe","Mirri Maz Duur","Septa Unella"),
("Stannisning qizi kim?","Shireen","Myrcella","Lyanna","Selyse"),
("Cerseining qizi kim?","Myrcella","Shireen","Margaery","Sansa"),
("Joffreydan keyin kim taxtga o‘tirgan?","Tommen","Stannis","Cersei","Renly"),
("Brienne qaysi oroldan?","Tarth","Bear Island","Pyke","Dragonstone"),
("Brienne dastlab kimning soqchisi bo‘lgan?","Renly","Stannis","Robb","Joffrey"),
("Brienne ritsarlik unvonini kimdan olgan?","Jaime","Jon","Podrick","Davos"),
("Aryaning Braavosdagi ustozi kim?","Jaqen H’ghar","Syrio Forel","Beric","Yoren"),
("Aryaning birinchi qilichbozlik ustozi kim?","Syrio Forel","Jaqen","Bronn","Rodrik"),
("‘Valar Morghulis’ ma’nosi nima?","Hamma odam o‘lishi kerak","Hamma xizmat qilishi kerak","Olov va qon","Qish keldi"),
("‘Dracarys’ buyrug‘i nimani anglatadi?","Olov purka","Uch","Qo‘n","Hujumni to‘xtat"),
("Daenerysning Naath orolidan bo‘lgan maslahatchisi kim?","Missandei","Irri","Doreah","Shae"),
("Beg‘uborlar (Unsullied) qo‘mondoni kim?","Grey Worm","Daario","Qhono","Barristan"),
("Daenerys uchinchi mavsumda qaysi shaharda Beg‘uborlarni olgan?","Astapor","Yunkai","Meereen","Qarth"),
("Qora suv jangida nima hal qiluvchi qurol bo‘lgan?","Yovvoyi olov","Ajdar","Katapulta","Zahar"),
("Qora suv jangida King’s Landingga kim hujum qilgan?","Stannis","Robb","Renly","Balon"),
("Tun Qirolini kim o‘ldirgan?","Arya","Jon","Daenerys","Bran"),
("Ramsay Bolton qanday o‘lgan?","O‘z itlari talagan","Jon chopgan","Zaharlangan","Osilgan"),
("Oberyn Martell kim bilan duelda halok bo‘lgan?","Gregor Clegane","Sandor Clegane","Jaime","Bronn"),
("Daenerysni kim o‘ldirgan?","Jon Snow","Arya","Tyrion","Grey Worm"),
("Serial oxirida Olti Qirollik qiroli kim bo‘lgan?","Bran","Jon","Tyrion","Gendry"),
("Serial oxirida Shimol malikasi kim bo‘lgan?","Sansa","Arya","Yara","Daenerys"),
("Serial nechta mavsumdan iborat?","8","6","7","10"),
("Serial asosidagi kitoblar muallifi kim?","George R. R. Martin","J. R. R. Tolkien","Andrzej Sapkowski","J. K. Rowling"),
("Devor asosan nimadan qurilgan?","Muz","Tosh","Yog‘och","Temir"),
]


def savollar_tanla(soni):
    """Foydalanuvchi so'ragan sondagi savolni aralashtirib qaytaradi."""
    soni = max(1, min(soni, len(SAVOLLAR)))
    natija = []
    for savol, togri, *xato in random.sample(SAVOLLAR, soni):
        variantlar = [togri, *xato]
        random.shuffle(variantlar)
        natija.append({
            "savol": savol,
            "variantlar": variantlar,
            "togri_index": variantlar.index(togri),
        })
    return natija

# 2-qism: 101–175
SAVOLLAR += [
("Ned Starkning xotini kim?","Catelyn","Cersei","Lysa","Lyanna"),
("Catelynning singlisi kim?","Lysa","Lyanna","Olenna","Selyse"),
("Lysa Arrynning o‘g‘li kim?","Robin","Rickon","Tommen","Podrick"),
("Lysani Oy eshigidan kim itarib yuborgan?","Petyr Baelish","Sansa","Tyrion","Robin"),
("Robert Baratheonning ukalari kimlar?","Stannis va Renly","Jaime va Tyrion","Robb va Bran","Viserys va Rhaegar"),
("Robertning noqonuniy o‘g‘li, temirchi kim?","Gendry","Podrick","Olyvar","Hot Pie"),
("Tywin Lannisterning kenja farzandi kim?","Tyrion","Jaime","Cersei","Lancel"),
("Cerseining egizagi kim?","Jaime","Tyrion","Lancel","Kevan"),
("Tywinning ukasi kim?","Kevan","Lancel","Loras","Mace"),
("Margaeryning akasi, ‘Gullar ritsari’ kim?","Loras","Garlan Tarly","Dickon","Mace"),
("Margaeryning buvisi kim?","Olenna","Selyse","Lysa","Ellaria"),
("Oberynning sevgilisi kim?","Ellaria Sand","Elia","Arianne","Shae"),
("Oberynning singlisi kim?","Elia Martell","Lyanna","Ellaria","Ashara"),
("Dorne shahzodasi, Oberynning akasi kim?","Doran","Trystane","Quentyn","Mace"),
("Tyrionning birinchi mavsumlardan keyingi sevgilisi kim?","Shae","Ros","Gilly","Talisa"),
("Sansa birinchi marta kimga turmushga berilgan?","Tyrion","Joffrey","Ramsay","Loras"),
("Sansaning ikkinchi eri kim?","Ramsay Bolton","Tyrion","Robin Arryn","Harry"),
("Theonning otasi kim?","Balon Greyjoy","Euron","Aeron","Victarion"),
("Balonni ko‘prikdan kim uloqtirgan?","Euron","Theon","Yara","Aeron"),
("Roose Boltonni kim o‘ldirgan?","Ramsay","Jon","Theon","Sansa"),
("Walder Freyni kim o‘ldirgan?","Arya","Sansa","Brienne","Edmure"),
("Stannisni kim qatl qilgan?","Brienne","Davos","Ramsay","Jon"),
("Renlyni nima o‘ldirgan?","Soya mavjudot","Zahar","O‘q","Ajdar"),
("Viserysni kim o‘ldirgan?","Khal Drogo","Jorah","Daenerys","Qotho"),
("Daenerys ajdar tuxumlarini kimdan sovg‘a olgan?","Illyrio Mopatis","Viserys","Jorah","Drogo"),
("Jorah Mormontning otasi kim?","Jeor Mormont","Maege","Aemon","Randyll"),
("Daenerysning soqchiligiga kelgan keksa ritsar kim?","Barristan Selmy","Aemon","Rodrik","Jorah"),
("Samwellning otasi kim?","Randyll Tarly","Dickon","Mace","Jeor"),
("Samwell qaysi shaharda maesterlikka o‘qishga borgan?","Oldtown","Braavos","Qarth","Lannisport"),
("Maesterlar o‘qiydigan muassasa nomi?","Citadel","Red Keep","Eyrie","Dreadfort"),
("Maester Aemon aslida qaysi xonadondan?","Targaryen","Stark","Arryn","Tully"),
("Tungi Soqchilarda Jonga dushman bo‘lgan zobit kim?","Alliser Thorne","Edd","Pyp","Grenn"),
("Jonni tiriltirgan kim?","Melisandre","Thoros","Samwell","Bran"),
("Beric Dondarrionni qayta-qayta tiriltirgan kim?","Thoros","Melisandre","Qyburn","Kinvara"),
("Brandon yo‘lidagi ustozi kim?","Uch ko‘zli qarg‘a","Maester Aemon","Jaqen","Varys"),
("Meeraning ukasi kim?","Jojen Reed","Rickon","Osha","Pyp"),
("Branni dastlab ko‘tarib yurgan kim?","Hodor","Tormund","Podrick","Sam"),
("Rickonni o‘q bilan kim o‘ldirgan?","Ramsay","Roose","Karstark","Tun Qiroli"),
("‘Bastardlar jangi’da kim yordamga qo‘shin olib kelgan?","Sansa va Baelish","Yara","Daenerys","Brienne"),
("Ayiq orolining yosh xonimi kim?","Lyanna Mormont","Alys Karstark","Meera","Shireen"),
("Tormund qaysi xalqdan?","Yovvoyilar","Temir orolliklar","Dotraklar","Dorneliklar"),
("Tormund kimga ko‘ngil qo‘ygan?","Brienne","Ygritte","Sansa","Osha"),
("Podrick kimning xizmatkori bo‘lib boshlagan?","Tyrion","Jaime","Brienne","Tywin"),
("Qyburn Cersei uchun kimni ‘qayta tiklagan’?","Gregor Clegane","Joffrey","Lancel","Sandor"),
("Cersei Beylor septasini nima bilan portlatgan?","Yovvoyi olov","Porox","Ajdar olovi","Moy"),
("Diniy harakat yetakchisi kim?","Oliy Chumchuq","Pycelle","Thoros","Qyburn"),
("Cersei tavba yurishida nima qilgan?","Shahar bo‘ylab yurgan","Dornega ketgan","Devorga ketgan","Taxtdan tushgan"),
("Tommen qanday halok bo‘lgan?","Derazadan sakragan","Zaharlangan","Jangda","Kasallikdan"),
("Myrcellani nima o‘ldirgan?","Zahar","Xanjar","O‘q","Olov"),
("Hodor qayerda halok bo‘lgan?","Qarg‘a g‘ori eshigida","Winterfellda","Devor ustida","King’s Landingda"),
("Dotraklar yetakchisi qanday ataladi?","Khal","Lord","Magistr","Shoh"),
("Dotrak qirolichasi qanday ataladi?","Khaleesi","Septa","Lady","Maegi"),
("Valyriya po‘lati va yana nima Oq yuruvchilarni o‘ldiradi?","Ajdar shishasi","Kumush","Oddiy temir","Suv"),
("Ajdar shishasi konlari qayerda?","Dragonstone","Pyke","Tarth","Dorne"),
("Stannisning qarorgohi qaysi?","Dragonstone","Storm’s End","Highgarden","Riverrun"),
("Dengiz ortidagi ‘Temir bank’ qaysi shaharda?","Braavos","Pentos","Qarth","Volantis"),
("Arya xizmat qilgan ibodatxona nomi?","Oq-qora uy","Qizil ibodatxona","Beylor septasi","Boqiylar uyi"),
("‘Boqiylar uyi’ qaysi shaharda?","Qarth","Meereen","Braavos","Asshai"),
("Meereendagi isyonchi guruh nomi?","Garpiya o‘g‘illari","Tungi Soqchilar","Birodarlik","Oltin otryad"),
("Cersei oxirida qaysi yollanma qo‘shinni olgan?","Oltin otryad","Ikkinchi o‘g‘illar","Beg‘uborlar","Bo‘ron qarg‘alari"),
("Daario qaysi otryadga mansub?","Ikkinchi o‘g‘illar","Oltin otryad","Beg‘uborlar","Qirol gvardiyasi"),
("Jorah qaysi og‘ir kasallikdan davolangan?","Toshlanish (Greyscale)","Vabo","Chechak","Isitma"),
("Jorahni kim davolagan?","Samwell","Qyburn","Pycelle","Mirri"),
("Shireenda qaysi kasallik izi bor?","Greyscale","Kuyish","Chechak","Chandiq yara"),
("Davosga o‘qishni kim o‘rgatgan?","Shireen","Melisandre","Gilly","Stannis"),
("Sandor Clegane nimadan qo‘rqadi?","Olovdan","Suvdan","Balandlikdan","Bo‘ridan"),
("Sandor oxirgi jangini kim bilan qilgan?","Gregor","Jaime","Bronn","Euron"),
("Euronni kim o‘ldirgan?","Jaime","Theon","Yara","Jon"),
("Theon kimni himoya qilib halok bo‘lgan?","Bran","Sansa","Yara","Jon"),
("Lyanna Mormont qaysi maxluqni o‘ldirib halok bo‘lgan?","O‘lik devni","Oq yuruvchini","Ajdarni","O‘rgimchakni"),
("Rhaegalni kim o‘ldirgan?","Euron","Tun Qiroli","Cersei","Qyburn"),
("Temir Taxtni kim eritib yuborgan?","Drogon","Jon","Bran","Rhaegal"),
("Oxirida Qirol Qo‘li kim bo‘lgan?","Tyrion","Davos","Sam","Bronn"),
("Oxirida Arya nima qilgan?","G‘arbga suzib ketgan","Malika bo‘lgan","Devorga ketgan","Braavosda qolgan"),
]
SAVOLLAR.append(("Bronn oxirida qaysi lavozimni olgan?","Tangalar ustasi","Qirol Qo‘li","Katta maester","Gvardiya boshlig‘i"))

# 3-qism: 176–250
SAVOLLAR += [(s.split("|")) for s in """Ned Starkni serialda kim o‘ynagan?|Sean Bean|Mark Addy|Charles Dance|Liam Cunningham
Tyrion rolini kim ijro etgan?|Peter Dinklage|Aidan Gillen|Conleth Hill|Warwick Davis
Daenerys rolini kim o‘ynagan?|Emilia Clarke|Sophie Turner|Natalie Dormer|Lena Headey
Jon Snow rolini kim o‘ynagan?|Kit Harington|Richard Madden|Alfie Allen|Joe Dempsie
Cersei rolini kim ijro etgan?|Lena Headey|Michelle Fairley|Diana Rigg|Carice van Houten
Arya rolini kim o‘ynagan?|Maisie Williams|Sophie Turner|Bella Ramsey|Ellie Kendrick
Sansa rolini kim o‘ynagan?|Sophie Turner|Maisie Williams|Natalie Dormer|Rose Leslie
Jaime rolini kim o‘ynagan?|Nikolaj Coster-Waldau|Iain Glen|Jerome Flynn|Ciarán Hinds
Tywin rolini kim ijro etgan?|Charles Dance|Stephen Dillane|Julian Glover|Sean Bean
Khal Drogo rolini kim o‘ynagan?|Jason Momoa|Dave Bautista|Joe Naufahu|Michiel Huisman
Serialni qaysi telekanal chiqargan?|HBO|Netflix|AMC|BBC
Serial birinchi marta qaysi yilda efirga chiqqan?|2011|2009|2013|2015
Serial qaysi yilda yakunlangan?|2019|2017|2018|2020
Serial musiqasi muallifi kim?|Ramin Djawadi|Hans Zimmer|Howard Shore|John Williams
Kitoblar turkumi nomi nima?|A Song of Ice and Fire|The Wheel of Time|The Witcher|The First Law
Turkumning birinchi kitobi qaysi?|A Game of Thrones|A Clash of Kings|A Storm of Swords|Fire & Blood
Targaryenlar haqidagi davomiy serial nomi?|House of the Dragon|The Witcher|Rings of Power|Vikings
Yetti Qirollik joylashgan qit’a nomi?|Westeros|Essos|Sothoryos|Ulthos
Devordan narigi tomonda kimlar yashaydi?|Yovvoyilar|Dotraklar|Dorneliklar|Braavosliklar
Westerosning eng janubiy o‘lkasi qaysi?|Dorne|Reach|Vale|Riverlands
Winterfell qaysi o‘lkada?|Shimol|Reach|G‘arbiy yerlar|Dorne
Casterly Rock yaqinidagi port shahar?|Lannisport|White Harbor|Gulltown|Oldtown
White Harborni qaysi xonadon boshqaradi?|Manderly|Umber|Karstark|Glover
Harrenhalni kim qurdirgan?|Qirol Harren|Aegon I|Tywin|Brandon Quruvchi
Devorni afsonaga ko‘ra kim qurgan?|Brandon Quruvchi|Aegon I|Harren|Azor Ahai
Afsonaviy ‘Va’da qilingan shahzoda’ yana kim deb ataladi?|Azor Ahai|Lann|Duncan|Symeon
Qizil ruhoniylar qaysi xudoga sig‘inadi?|Nur Xudosi|Cho‘kkan Xudo|Ko‘p yuzli Xudo|Eski xudolar
Temir orolliklar qaysi xudoga sig‘inadi?|Cho‘kkan Xudo|Nur Xudosi|Yetti|Buyuk Ayg‘ir
Shimolliklarning muqaddas daraxti qaysi?|Weirwood|Eman|Qarag‘ay|Majnuntol
Westerosdagi asosiy din nechta siymoga sig‘inadi?|7|3|5|12
Qirol gvardiyasida nechta ritsar bo‘ladi?|7|5|10|12
Aegon I necha ajdar bilan istilo qilgan?|3|1|2|5
Daenerysning nechta ajdari bor edi?|3|2|4|5
Ned va Catelynning nechta farzandi bor?|5|3|4|6
Aryaning ro‘yxati nima uchun?|Qasos olish|Do‘stlar|Qarzlar|Sayohat joylari
Arya Jaqenga necha o‘limni aytish imkonini olgan?|3|1|5|7
Aryaga Braavos tangasini kim bergan?|Jaqen H’ghar|Syrio|Yoren|Sandor
Aryani King’s Landingdan kim olib chiqqan?|Yoren|Sandor|Syrio|Varys
Aryaning novvoy do‘sti kim?|Hot Pie|Gendry|Lommy|Podrick
Arya Freyga nimadan tayyorlangan taom bergan?|O‘g‘illari go‘shtidan|Zaharli baliqdan|Ayiq go‘shtidan|Zaharli nondan
Jaime qaysi qo‘lidan ayrilgan?|O‘ng|Chap|Ikkalasidan|Hech qaysi
Jaimening qo‘lini kimning odami kesgan?|Roose Bolton|Robb Stark|Walder Frey|Stannis
Jaimening yangi qo‘li nimadan?|Oltin|Temir|Yog‘och|Kumush
Davos barmoqlarini kim kestirgan?|Stannis|Robert|Tywin|Joffrey
Varysning josuslari qanday ataladi?|Kichik qushlar|Soyalar|Qarg‘alar|Sichqonlar
Varysni kim qatl ettirgan?|Daenerys|Cersei|Joffrey|Tyrion
Baelishni qatl qilgan kim?|Arya|Sansa|Brienne|Jon
Olennaga zahar ichirgan kim?|Jaime|Cersei|Bronn|Euron
Ellaria Sandni asir olib, undan kim qasos olgan?|Cersei|Daenerys|Doran|Jaime
Missandeini kim qatl ettirgan?|Cersei|Euron|Daenerys|Qyburn
Qyburnni kim o‘ldirgan?|Gregor Clegane|Sandor|Jaime|Drogon
Maester Pycelleni kimlar o‘ldirgan?|Qyburnning bolalari|Beg‘uborlar|Yovvoyilar|Tyrion
Craster nima bilan mashhur?|O‘g‘illarini Oq yuruvchilarga bergan|Ajdar boqqan|Devorni qurgan|Bankir bo‘lgan
Jeor Mormontni kimlar o‘ldirgan?|O‘z odamlari|Oq yuruvchilar|Yovvoyilar|Boltonlar
Ygritteni o‘q bilan kim urgan?|Olly|Jon|Alliser|Sam
Jonga xanjar urgan bola kim?|Olly|Pyp|Podrick|Rickon
Ygrittening mashhur iborasi qaysi?|Sen hech narsa bilmaysan|Qish keldi|Olov va qon|Egil
Samwell Oq yuruvchini nima bilan o‘ldirgan?|Ajdar shishasi xanjari|Longclaw|Olov|Kamon
Gillyning o‘g‘li kim nomidan atalgan (Sam)?|Little Sam|Little Jon|Little Aemon|Little Ned
Devorning sharqiy qal’asi nomi?|Eastwatch|Castle Black|Shadow Tower|Nightfort
Tun Qiroli Devorni nima yordamida buzgan?|Muz ajdari|Devlar|Zilzila|Sehrli bolg‘a
Oq yuruvchilarni dastlab kimlar yaratgan?|O‘rmon bolalari|Valyriyaliklar|Devlar|Yovvoyilar
Yovvoyilar bilan yurgan devning ismi?|Wun Wun|Hodor|Grenn|Mag
Starklarning Winterfelldagi keksa maesteri kim?|Luwin|Aemon|Pycelle|Cressen
Winterfell qurol ustasi, soqchilar boshlig‘i kim?|Rodrik Cassel|Jory Poole|Hallis|Davos
Rodrik Casselni kim qatl qilgan?|Theon|Ramsay|Joffrey|Roose
Rickonni himoya qilgan yovvoyi ayol kim?|Osha|Gilly|Ygritte|Meera
Branning onasi kimni asirga olgan?|Tyrion|Jaime|Cersei|Joffrey
Catelyn kimni yashirincha ozod qilgan?|Jaime|Tyrion|Theon|Sansa
Joffreyning it nomli soqchisi jangdan keyin nima qilgan?|Shahardan qochgan|Taxtni egallagan|Devorga ketgan|Dorneda qolgan
Tyrion sudda nimani talab qilgan?|Duel orqali hukm|Surgun|Pul to‘lash|Devorga yuborish
Tyrion Westerosdan kim yordamida qochgan?|Jaime va Varys|Bronn va Shae|Cersei|Podrick
Daenerys King’s Landingni nima bilan vayron qilgan?|Ajdar olovi|Yovvoyi olov|Katapulta|Zilzila
Serial oxirida Jon qayerga yuborilgan?|Tungi Soqchilarga|Dornega|Essosga|Dragonstonega""".split("\n")]
SAVOLLAR.append(("Tyrionning mashhur laqabi qaysi?","Iblischa (Imp)","Qirol qotili","O‘rgimchak","It"))
