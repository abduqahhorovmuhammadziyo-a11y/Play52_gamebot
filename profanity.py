"""So'kinish va haqorat so'zlarini aniqlash (o'zbek, rus, ingliz, lotin/kirill, qisqartmalar)."""
import re

_URL_RE = re.compile(r"(https?://\S+|t\.me/\S+|telegram\.me/\S+|www\.\S+)", re.I)

_CYR_MAP = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "ғ": "g", "д": "d", "е": "e",
    "ё": "yo", "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "қ": "q",
    "л": "l", "м": "m", "н": "n", "о": "o", "ў": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ҳ": "h", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ь": "", "ы": "y", "э": "e",
    "ю": "yu", "я": "ya",
})

_LEET_MAP = str.maketrans({
    "@": "a",
    "$": "s",
    "0": "o",
    "1": "i",
    "3": "e",
    "4": "a",
})

# So'z boshidan (\b) mos keladigan aniq so'zlar va o'zaklar (o'zbek/rus/ingliz qo'shimchalari bilan)
_STEM_PATTERNS = (
    # O'zbekcha haqorat va so'kinishlar
    r"sik",
    r"sik(?:ay|aman|amiz|ar|di|dim|ding|ib|ish|ma|mang|tir|yap|il|uv|cha|lar)\w*",
    r"sktir\w*",
    r"skay",
    r"skaman\w*",
    r"skdim\w*",
    r"skib",
    r"skish\w*",
    r"qo'?toq\w*",
    r"qo'?tog\w*",
    r"qo'?taq\w*",
    r"qotaq\w*",
    r"qotoq\w*",
    r"qutoq\w*",
    r"qotog\w*",
    r"qutog\w*",
    r"qotag\w*",
    r"kotoq\w*",
    r"kotak\w*",
    r"amcik\w*",
    r"amchik\w*",
    r"aming\w*",
    r"amini",
    r"ko't\w*",
    r"kotvachcha\w*",
    r"ko'tvachcha\w*",
    r"jalab\w*",
    r"jalap\w*",
    r"jallab\w*",
    r"fohish\w*",
    r"foxish\w*",
    r"qanjiq\w*",
    r"qanjik\w*",
    r"dayus\w*",
    r"hunas\w*",
    r"xunas\w*",
    r"dalbayob\w*",
    r"dalbayop\w*",
    r"dalboeb\w*",
    r"dalbaeb\w*",
    r"jidahmoq\w*",
    r"ahmoq\w*",
    r"axmoq\w*",
    r"ahmaq\w*",
    r"axmaq\w*",
    r"tentak\w*",
    r"eshak\w*",
    r"eshek\w*",
    r"eshshak\w*",
    r"ablah\w*",
    r"iflos\w*",
    r"yaramas\w*",
    r"pastkash\w*",
    r"itvachcha\w*",
    r"chuchka\w*",
    r"chuchqa\w*",
    r"cho'?chqa\w*",
    r"chochqa\w*",
    r"badbaxt\w*",
    r"qoramol\w*",
    r"haromi\w*",
    r"xaromi\w*",
    r"haromzoda\w*",
    r"xaromzoda\w*",
    r"padarla'?nat\w*",
    r"lanati\w*",
    r"nomard\w*",
    r"nomussiz\w*",
    r"besharm\w*",
    r"kaltafahm\w*",
    r"badbashara\w*",
    r"telba\w*",
    r"johil\w*",
    # Ruscha so'kinishlar va qisqartmalar (lotin + kirill transliteratsiyasi)
    r"z+b+",
    r"pnh",
    r"pzdc",
    r"pzd",
    r"blt",
    r"bl9",
    r"nax",
    r"pox",
    r"blya\w*",
    r"suka\w*",
    r"suko\w*",
    r"suchk\w*",
    r"syka\w*",
    r"cyka\w*",
    r"sukin\w*",
    r"pidor\w*",
    r"pidar\w*",
    r"pidr\w*",
    r"pedik\w*",
    r"gomik\w*",
    r"nahuy\w*",
    r"naxuy\w*",
    r"nahui\w*",
    r"naxui\w*",
    r"pohuy\w*",
    r"poxuy\w*",
    r"pohui\w*",
    r"poxui\w*",
    r"huy\w*",
    r"xuy\w*",
    r"hui\w*",
    r"xui\w*",
    r"huilo\w*",
    r"huylo\w*",
    r"xuylo\w*",
    r"xyu\w*",
    r"ahuy\w*",
    r"ohuy\w*",
    r"pizd\w*",
    r"ebanat\w*",
    r"eblan\w*",
    r"ebat\w*",
    r"ebal\w*",
    r"eban\w*",
    r"ebanut\w*",
    r"eblo\w*",
    r"ebash\w*",
    r"yebat\w*",
    r"yebal\w*",
    r"yeban\w*",
    r"yebanat\w*",
    r"yeblan\w*",
    r"yebanut\w*",
    r"yobat\w*",
    r"yoban\w*",
    r"yob",
    r"zaeb\w*",
    r"zayeb\w*",
    r"zaybal\w*",
    r"zayibal\w*",
    r"zayob\w*",
    r"dolboeb\w*",
    r"dolboyob\w*",
    r"dolbayob\w*",
    r"dolbaeb\w*",
    r"ublyud\w*",
    r"vyblyad\w*",
    r"ueb\w*",
    r"uyob\w*",
    r"mudak\w*",
    r"mudil\w*",
    r"mudozvon\w*",
    r"gandon\w*",
    r"gondon\w*",
    r"zalup\w*",
    r"shlyuh\w*",
    r"shlyux\w*",
    r"shmara\w*",
    r"shalav\w*",
    r"otsos\w*",
    r"sosat\w*",
    r"mandavosh\w*",
    r"govn\w*",
    r"gavn\w*",
    r"jop[auyeoi]\w*",
    r"srak\w*",
    r"zasran\w*",
    r"lox(?:[iuy]|lar|san|cha|otron)?",
    r"loh(?:[iuy]|lar|san|cha)?",
    r"loshara\w*",
    r"chmo\w*",
    r"chort\w*",
    r"dermo\w*",
    r"debil\w*",
    r"daun\w*",
    r"tvar\w*",
    r"mraz\w*",
    r"negr\w*",
    r"idiot\w*",
    r"kretin\w*",
    r"cretin\w*",
    r"tupoy\w*",
    r"tupitsa\w*",
    r"svoloch\w*",
    r"kozel",
    r"kozyol",
    r"kozl[aiuy]\w*",
    r"gnid\w*",
    r"padl[aiuyo]\w*",
    r"skotin\w*",
    # Inglizcha so'kinishlar
    r"fuck\w*",
    r"motherfuck\w*",
    r"fck\w*",
    r"bitch\w*",
    r"ass",
    r"asshole\w*",
    r"dumbass\w*",
    r"jackass\w*",
    r"whore\w*",
    r"pussy\w*",
    r"pussies",
    r"bastard\w*",
    r"faggot\w*",
    r"fags?",
    r"shits?",
    r"shitt\w*",
    r"bullshit\w*",
    r"dipshit\w*",
    r"dick(?:s|head\w*|wad\w*|bag\w*)?",
    r"cunt\w*",
    r"slut\w*",
    r"retard\w*",
    r"wtf",
    r"stfu",
)

_WORD_RE = re.compile(r"(?<![a-z0-9'])(?:" + "|".join(_STEM_PATTERNS) + r")(?![a-z0-9'])")

# Qo'shma so'z ichida yashiringanda ham ushlash uchun xavfsiz uzun o'zaklar
_COMPOUND_RE = re.compile(
    r"(?:siktir|sikaman|qotaq|qotoq|amingni|dalbayob|dolboeb|dolboyob|pidaras|pidoraz|"
    r"nahuy|pohuy|huilo|huylo|pizd|ebanat|eblan|ublyudok|mudozvon|gandon|zalupa|"
    r"shlyuh|shlyux|shalava|mandavoshka|motherfuck|fuck|bitch|asshole|faggot|"
    r"padarlanat|itvachcha|badbashara|kaltafahm)"
)


def _base_norm(text: str) -> str:
    s = _URL_RE.sub(" ", text or "")
    s = s.lower()
    s = s.replace("ʻ", "'").replace("ʼ", "'").replace("’", "'").replace("‘", "'").replace("`", "'")
    s = s.translate(_CYR_MAP)
    s = re.sub(r"([a-z])\1{2,}", r"\1", s)
    return s


def _obfuscated_variants(base: str):
    """Niqoblangan yozuvlar (s*ka, s.u.k.a, s1kt1r, z b) uchun qo'shimcha matnlar."""
    tokens = base.split()
    variants = []

    # 1) Belgilar (*, ., _, -) va raqamlar (0, 1, 3, 4, @, $) bilan yashirilgan so'zlar
    cleaned_tokens = []
    changed = False
    for tok in tokens:
        if any(ch in tok for ch in "*_.-@$0134"):
            t = tok.translate(_LEET_MAP)
            t = re.sub(r"[*_.\-]+", "", t)
            t = re.sub(r"([a-z])\1{2,}", r"\1", t)
            if t != tok:
                changed = True
            cleaned_tokens.append(t)
        else:
            cleaned_tokens.append(tok)
    if changed:
        variants.append(" ".join(cleaned_tokens))

    # 2) Harflar orasiga bo'sh joy qo'yib yozish: "z b", "s u k a", "f u c k"
    spaced = []
    buf = []
    for tok in tokens:
        clean_tok = re.sub(r"[^a-z']", "", tok)
        if len(clean_tok) == 1 and clean_tok.isalpha():
            buf.append(clean_tok)
        else:
            if len(buf) >= 2:
                spaced.append("".join(buf))
            buf.clear()
            spaced.append(tok)
    if len(buf) >= 2:
        spaced.append("".join(buf))
    joined_spaced = " ".join(spaced)
    if joined_spaced != base:
        variants.append(joined_spaced)

    return variants


def find_profanity(text: str):
    """Matnda so'kinish/haqorat bo'lsa mos kelgan bo'lakni qaytaradi, aks holda None."""
    if not text:
        return None
    base = _base_norm(text)
    for candidate in [base, *_obfuscated_variants(base)]:
        m = _WORD_RE.search(candidate)
        if m:
            return m.group(0)
        m = _COMPOUND_RE.search(candidate)
        if m:
            return m.group(0)
    return None
