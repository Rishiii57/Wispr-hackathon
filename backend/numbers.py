"""Hearing a number: what number did the child say, in Hindi, English or Gujarati?

Children mix languages ("thirty तीन"), say numbers in words or the speech model writes digits,
count aloud on the way to an answer ("24 25 26") and correct themselves ("36 नहीं 38"). This
module turns one transcript into the numbers in it, in order:

    numbers_in("36 नहीं 38", "hi-IN")        -> [36, 38]
    parse_number("36 नहीं 38", "hi-IN")      -> 38   (the last number said wins)
    parse_number("तैंतीस फल", "hi-IN")        -> 33   (unit words are ignored)
    parse_number("taintees", "en-IN")        -> 33   (romanised Hindi)
    parse_number("એકસો વીસ", "gu-IN")         -> 120

Accepted in ANY session: ASCII, Devanagari (३३) and Gujarati (૩૩) digits; English number words;
Hindi and Gujarati number words 0-100 (their 1-99 are irregular, so each one is in a table) with
सौ / સો hundreds up to 200; English number words written in Devanagari ("थर्टी थ्री"), as Indian
speech models often write them; and romanised Hindi ("taintees", "pachchees").

Spelling variants (पाँच / पांच, उन्नीस / उन्निस, चौबीस / चोबीस) are matched through
normalize.norm / normalize.loose keys, the same keys the reading matcher uses. A loose key that
would be shared by two different numbers is dropped, so a variant can never turn 17 into 70.

Pure and offline: no API calls. The maths engine compares the result only with the 2-3 numbers
on screen, so a word that is also an ordinary word ("दो" = give, "वन" = forest) does no harm.
"""
import re

from .normalize import loose, norm

# ---- number words ------------------------------------------------------------------------------
# Hindi 0-100, standard spelling first, then common variants (one row per number)
_HI = {
    0: "शून्य", 1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पाँच पांच", 6: "छह छः छै छे छेह", 7: "सात", 8: "आठ",
    9: "नौ", 10: "दस", 11: "ग्यारह ग्यारा", 12: "बारह बारा", 13: "तेरह तेरा", 14: "चौदह चौदा", 15: "पंद्रह पन्द्रह पंदरा",
    16: "सोलह सोला", 17: "सत्रह सतरह सत्रा", 18: "अठारह अट्ठारह अठारा", 19: "उन्नीस उन्निस", 20: "बीस",
    21: "इक्कीस इकीस", 22: "बाईस बाइस", 23: "तेईस तेइस", 24: "चौबीस चोबीस", 25: "पच्चीस पचीस", 26: "छब्बीस छबीस",
    27: "सत्ताईस सताईस", 28: "अट्ठाईस अठ्ठाईस अठाईस", 29: "उनतीस उन्तीस", 30: "तीस",
    31: "इकतीस इकत्तीस", 32: "बत्तीस बतीस", 33: "तैंतीस तेंतीस तैतीस", 34: "चौंतीस चौतीस", 35: "पैंतीस पेंतीस",
    36: "छत्तीस छतीस", 37: "सैंतीस सेंतीस", 38: "अड़तीस अडतीस अरतीस", 39: "उनतालीस उन्तालीस", 40: "चालीस",
    41: "इकतालीस", 42: "बयालीस बियालीस", 43: "तैंतालीस तेंतालीस", 44: "चवालीस चौवालीस चव्वालीस",
    45: "पैंतालीस पेंतालीस", 46: "छियालीस छयालीस", 47: "सैंतालीस सेंतालीस", 48: "अड़तालीस अडतालीस",
    49: "उनचास उनन्चास", 50: "पचास",
    51: "इक्यावन इकावन", 52: "बावन", 53: "तिरपन तिरेपन", 54: "चौवन चव्वन", 55: "पचपन", 56: "छप्पन",
    57: "सत्तावन सतावन", 58: "अट्ठावन अठावन", 59: "उनसठ", 60: "साठ",
    61: "इकसठ", 62: "बासठ", 63: "तिरसठ तिरेसठ", 64: "चौंसठ चौसठ", 65: "पैंसठ पेंसठ", 66: "छियासठ", 67: "सड़सठ सरसठ",
    68: "अड़सठ अरसठ", 69: "उनहत्तर", 70: "सत्तर",
    71: "इकहत्तर", 72: "बहत्तर", 73: "तिहत्तर", 74: "चौहत्तर", 75: "पचहत्तर", 76: "छिहत्तर", 77: "सतहत्तर",
    78: "अठहत्तर", 79: "उन्यासी उनासी उन्नासी", 80: "अस्सी",
    81: "इक्यासी", 82: "बयासी", 83: "तिरासी", 84: "चौरासी", 85: "पचासी", 86: "छियासी", 87: "सत्तासी",
    88: "अट्ठासी अठासी", 89: "नवासी", 90: "नब्बे",
    91: "इक्यानवे इक्यानबे", 92: "बानवे बानबे", 93: "तिरानवे तिरानबे", 94: "चौरानवे चौरानबे", 95: "पचानवे पंचानवे",
    96: "छियानवे छियानबे", 97: "सत्तानवे सत्तानबे", 98: "अट्ठानवे अट्ठानबे", 99: "निन्यानवे निन्यानबे निन्नानवे",
    100: "सौ एकसौ",
}
# Gujarati 0-100
_GU = {
    0: "શૂન્ય", 1: "એક", 2: "બે", 3: "ત્રણ", 4: "ચાર", 5: "પાંચ", 6: "છ", 7: "સાત", 8: "આઠ", 9: "નવ", 10: "દસ દશ",
    11: "અગિયાર અગીયાર", 12: "બાર", 13: "તેર", 14: "ચૌદ", 15: "પંદર", 16: "સોળ", 17: "સત્તર", 18: "અઢાર", 19: "ઓગણીસ", 20: "વીસ",
    21: "એકવીસ", 22: "બાવીસ", 23: "તેવીસ", 24: "ચોવીસ", 25: "પચ્ચીસ પચીસ", 26: "છવ્વીસ", 27: "સત્તાવીસ", 28: "અઠ્ઠાવીસ",
    29: "ઓગણત્રીસ", 30: "ત્રીસ",
    31: "એકત્રીસ", 32: "બત્રીસ", 33: "તેત્રીસ", 34: "ચોત્રીસ", 35: "પાંત્રીસ", 36: "છત્રીસ", 37: "સાડત્રીસ", 38: "આડત્રીસ",
    39: "ઓગણચાલીસ", 40: "ચાલીસ",
    41: "એકતાલીસ", 42: "બેતાલીસ", 43: "તેતાલીસ", 44: "ચુંમાલીસ ચુમ્માલીસ", 45: "પિસ્તાલીસ", 46: "છેતાલીસ", 47: "સુડતાલીસ",
    48: "અડતાલીસ", 49: "ઓગણપચાસ", 50: "પચાસ",
    51: "એકાવન", 52: "બાવન", 53: "ત્રેપન", 54: "ચોપન", 55: "પંચાવન", 56: "છપ્પન", 57: "સત્તાવન", 58: "અઠ્ઠાવન",
    59: "ઓગણસાઠ", 60: "સાઠ",
    61: "એકસઠ", 62: "બાસઠ", 63: "ત્રેસઠ", 64: "ચોસઠ", 65: "પાંસઠ", 66: "છાસઠ", 67: "સડસઠ", 68: "અડસઠ",
    69: "ઓગણસિત્તેર અગણોસિત્તેર", 70: "સિત્તેર",
    71: "એકોતેર ઇકોતેર", 72: "બોતેર", 73: "તોતેર", 74: "ચુમોતેર", 75: "પંચોતેર", 76: "છોતેર", 77: "સિત્યોતેર",
    78: "ઇઠ્યોતેર અઠ્યોતેર", 79: "ઓગણાએંસી ઓગણએંસી", 80: "એંસી",
    81: "એક્યાસી", 82: "બ્યાસી", 83: "ત્યાસી", 84: "ચોર્યાસી", 85: "પંચાસી", 86: "છ્યાસી", 87: "સિત્યાસી",
    88: "ઇઠ્યાસી અઠ્યાસી", 89: "નેવ્યાસી", 90: "નેવું",
    91: "એકાણું", 92: "બાણું", 93: "ત્રાણું", 94: "ચોરાણું", 95: "પંચાણું", 96: "છન્નું", 97: "સત્તાણું", 98: "અઠ્ઠાણું",
    99: "નવ્વાણું", 100: "સો એકસો",
}
# compound hundreds written as one word
_HUNDREDS = {"बसो": 200, "दोसौ": 200, "डेढ़सौ": 150, "બસો": 200, "દોઢસો": 150, "बसौ": 200}

_EN_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_EN_TEENS = ["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
            "eighty": 80, "ninety": 90}
# English number words as Hindi (and Gujarati) speech models write them
_EN_DEV = {
    "ज़ीरो": 0, "जीरो": 0, "वन": 1, "टू": 2, "थ्री": 3, "फोर": 4, "फ़ोर": 4, "फाइव": 5, "फ़ाइव": 5, "सिक्स": 6,
    "सेवन": 7, "सेवेन": 7, "एट": 8, "एइट": 8, "नाइन": 9, "टेन": 10, "इलेवन": 11, "ट्वेल्व": 12, "थर्टीन": 13,
    "फोर्टीन": 14, "फ़ोर्टीन": 14, "फिफ्टीन": 15, "फ़िफ़्टीन": 15, "सिक्सटीन": 16, "सेवनटीन": 17, "एटीन": 18, "नाइनटीन": 19,
    "ट्वेंटी": 20, "ट्वेन्टी": 20, "थर्टी": 30, "फोर्टी": 40, "फ़ोर्टी": 40, "फिफ्टी": 50, "फ़िफ़्टी": 50, "सिक्सटी": 60,
    "सेवंटी": 70, "सेवेंटी": 70, "एटी": 80, "नाइंटी": 90, "नाइन्टी": 90,
    "વન": 1, "ટુ": 2, "થ્રી": 3, "ફોર": 4, "ફાઇવ": 5, "સિક્સ": 6, "સેવન": 7, "એઇટ": 8, "નાઇન": 9, "ટેન": 10,
    "ટ્વેન્ટી": 20, "થર્ટી": 30, "ફોર્ટી": 40, "ફિફ્ટી": 50, "સિક્સ્ટી": 60, "સેવન્ટી": 70, "એઇટી": 80, "નાઇન્ટી": 90,
}
_HUNDRED_WORDS = {"hundred", "सौ", "हंड्रेड", "हन्ड्रेड", "સો", "હન્ડ્રેડ"}
_HALF = {"डेढ़": 1.5, "डेढ": 1.5, "દોઢ": 1.5, "ढाई": 2.5}

# romanised Hindi (what an English speech model writes for a Hindi number)
_HI_ROMAN = {
    1: "ek", 3: "teen", 4: "char chaar", 5: "paanch panch", 6: "chhe chhah chah", 7: "saat", 8: "aath",
    9: "nau", 10: "das dus", 11: "gyarah gyaarah gyara", 12: "barah baarah bara", 13: "terah tera",
    14: "chaudah chauda", 15: "pandrah pandra", 16: "solah sola", 17: "satrah satra", 18: "atharah athara attharah",
    19: "unnees unnis", 20: "bees", 21: "ikkees ikkis", 22: "baees bais baais", 23: "teis teyis teees",
    24: "chaubees chaubis", 25: "pachchees pachees pachis pacchis", 26: "chhabbees chabbis chhabbis",
    27: "sattaees sattais", 28: "atthaees atthais athais", 29: "untees untis", 30: "tees tis",
    31: "iktees iktis", 32: "battees battis", 33: "taintees taintis tentis tentees tainteesh", 34: "chauntees chauntis chautis",
    35: "paintees paintis pentis", 36: "chhattees chhattis chattis", 37: "saintees saintis sentis", 38: "adtees artees adtis artis",
    39: "untalees untalis", 40: "chalees chalis chaalis", 41: "iktalees iktalis", 42: "bayalees bayalis byalis",
    43: "taintalees taintalis", 44: "chavalees chauvalis chavalis", 45: "paintalees paintalis", 46: "chhiyalees chhiyalis",
    47: "saintalees saintalis", 48: "adtalees artalis adtalis", 49: "unchaas unchas", 50: "pachaas pachas",
    51: "ikyavan ikyawan", 52: "baavan bavan", 53: "tirpan tirepan", 54: "chauvan chauwan", 55: "pachpan",
    56: "chhappan chappan", 57: "sattavan sattawan", 58: "atthavan atthawan", 59: "unsath", 60: "saath",
    61: "iksath", 62: "baasath basath", 63: "tirsath tiresath", 64: "chaunsath chausath", 65: "painsath pensath",
    66: "chhiyasath chiyasath", 67: "sadsath sarsath", 68: "adsath arsath", 69: "unhattar", 70: "sattar",
    71: "ikhattar", 72: "bahattar", 73: "tihattar", 74: "chauhattar", 75: "pachhattar pachattar", 76: "chhihattar",
    77: "sathattar satahattar", 78: "athhattar athattar", 79: "unyaasi unasi", 80: "assi", 81: "ikyaasi ikyasi",
    82: "bayaasi bayasi", 83: "tiraasi tirasi", 84: "chauraasi chaurasi", 85: "pachaasi pachasi", 86: "chhiyaasi chhiyasi",
    87: "sattaasi sattasi", 88: "atthaasi atthasi", 89: "navaasi navasi", 90: "nabbe", 91: "ikyaanve ikyanve",
    92: "baanve banve", 93: "tiraanve tiranve", 94: "chauraanve chauranve", 95: "pachaanve pachanve",
    96: "chhiyaanve chhiyanve", 97: "sattaanve sattanve", 98: "atthaanve atthanve", 99: "ninyaanve ninyanve", 100: "sau",
}
# romanised Gujarati (common ones; English look-alikes such as "be" are left out on purpose)
_GU_ROMAN = {
    3: "tran", 5: "paanch panch", 6: "chha", 7: "saat", 8: "aath", 9: "nav", 10: "das", 11: "agiyar", 12: "baar",
    13: "ter", 14: "chaud", 15: "pandar", 16: "sol", 17: "sattar", 18: "adhar", 19: "ognis", 20: "vees vis",
    25: "pachchees pachis", 30: "trees tris", 40: "chalees chalis", 50: "pachaas pachas", 60: "saath", 70: "sitter sitter",
    80: "ensi", 90: "nevu",
}

# unit words a child may add ("33 फल", "5 kadam", "aam wala"): not numbers, simply skipped
# everyday words that a loose spelling match would wrongly read as a number ("सो" = sleep, not सौ)
NOT_NUMBERS = {"सो", "सोना", "दे"}
UNIT_WORDS = {"फल", "कदम", "वाला", "वाले", "वाली", "नंबर", "नम्बर", "पर", "पे", "तक", "ફળ", "પગલાં", "વાળું", "વાળો",
              "નંબર", "પર", "સુધી", "wala", "wale", "wali", "kadam", "phal", "fal", "number", "steps", "step", "pe", "par"}


def _rkey(w: str) -> str:
    """Romanised key: long vowels and doubled letters collapsed ("taintees" ~ "tentis")."""
    w = w.lower().replace("ee", "i").replace("oo", "u").replace("w", "v")
    return re.sub(r"(.)\1+", r"\1", w)


_ENG: dict[str, tuple[int, str]] = {}  # word -> (value, kind) kind: unit | teen | tens
for _i, _w in enumerate(_EN_UNITS):
    _ENG[_w] = (_i, "unit")
for _i, _w in enumerate(_EN_TEENS):
    _ENG[_w] = (10 + _i, "teen")
for _w, _v in _EN_TENS.items():
    _ENG[_w] = (_v, "tens")


def _kind(v: int) -> str:
    return "unit" if v < 10 else "teen" if v < 20 else "tens" if v % 10 == 0 and v < 100 else "full"


_SCRIPT: dict[str, tuple[float, str]] = {}  # norm key -> (value, kind)
_LOOSE: dict[str, set] = {}
for _table in (_HI, _GU):
    for _v, _ws in _table.items():
        for _w in _ws.split():
            n = norm(_w)
            _SCRIPT.setdefault(n, (_v, "full" if _v != 100 else "hundred_n"))
            _LOOSE.setdefault(loose(n), set()).add((_v, "hundred" if _v == 100 else "full"))
for _w, _v in _EN_DEV.items():  # English-in-Devanagari keeps English grammar ("थर्टी थ्री" = 33)
    _SCRIPT.setdefault(norm(_w), (_v, _kind(_v)))
    _LOOSE.setdefault(loose(norm(_w)), set()).add((_v, _kind(_v)))
for _w, _v in _HUNDREDS.items():
    _SCRIPT[norm(_w)] = (_v, "full")
# a loose key two numbers share would let a misspelling become the other number: drop it
_LOOSE_ONE = {k: next(iter(v)) for k, v in _LOOSE.items() if len({x[0] for x in v}) == 1 and k}
_HALF_N = {norm(k): v for k, v in _HALF.items()}
_HUNDRED_N = {norm(w) for w in _HUNDRED_WORDS}


def _roman_table(table: dict) -> dict:
    out = {}
    for v, ws in table.items():
        for w in ws.split():
            out.setdefault(_rkey(w), v)
    return out


_ROMAN = {"hi-IN": _roman_table(_HI_ROMAN), "gu-IN": _roman_table(_GU_ROMAN)}

_DIGITS = {ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")}
_DIGITS.update({ord(c): str(i) for i, c in enumerate("૦૧૨૩૪૫૬૭૮૯")})
_SPLIT = re.compile(r"[\s,.!?;:।|\"“”'‘’()\-–—/]+")


def _word(tok: str, lang: str) -> tuple[float, str] | None:
    """(value, kind) for one word, or None. kind: unit | teen | tens | full | hundred | half."""
    low = tok.lower()
    if low in _ENG:
        return _ENG[low]
    if low == "hundred":
        return (100, "hundred")
    if low == "and":
        return (None, "and")
    if low == "a" or low in UNIT_WORDS:
        return None
    n = norm(tok)
    if not n:
        return None
    if n in _HUNDRED_N:
        return (100, "hundred")
    if n in _HALF_N:
        return (_HALF_N[n], "half")
    if n in _SCRIPT:
        v, k = _SCRIPT[n]
        return (v, "hundred" if k == "hundred_n" else k)
    if not n.isascii():
        if n in NOT_NUMBERS:
            return None
        lk = loose(n)
        return _LOOSE_ONE.get(lk)
    rk = _rkey(n)
    order = [lang] + [x for x in ("hi-IN", "gu-IN") if x != lang]
    for lg in order:
        t = _ROMAN.get(lg)
        if t and rk in t:
            v = t[rk]
            return (v, "hundred" if v == 100 else "full")
    return None


def _tokens(text: str, lang: str) -> list:
    out = []
    for raw in _SPLIT.split(str(text).translate(_DIGITS)):
        for part in re.findall(r"\d+|\D+", raw):
            if part.isdigit():
                out.append((int(part), "digit"))
            else:
                out.append(_word(part, lang) or (None, "other"))
    return out


def numbers_in(text: str, lang: str = "en-IN") -> list[int]:
    """Every number said, in order. "thirty three" and "एक सौ बीस" are one number each;
    "24 25 26" (counting aloud) is three."""
    toks = _tokens(text, lang)
    out: list[int] = []
    i = 0
    while i < len(toks):
        v, k = toks[i]
        if v is None:
            i += 1
            continue
        if k == "half":  # "डेढ़ सौ" = 150; "डेढ़" alone is not an answer
            if i + 1 < len(toks) and toks[i + 1][1] == "hundred":
                base, i = round(v * 100), i + 2
            else:
                i += 1
                continue
        elif k == "hundred":
            base, i = 100, i + 1
        else:
            val, j = _small(toks, i)
            if j < len(toks) and toks[j][1] == "hundred" and 0 < val < 10:
                base, i = val * 100, j + 1  # "दो सौ", "two hundred"
            else:
                out.append(val)
                i = j
                continue
        if i < len(toks) and toks[i][1] == "and":
            i += 1
        rest, j = _small(toks, i)
        if rest is not None and rest < 100 and toks[i][1] != "digit":
            out.append(base + rest)
            i = j
        else:
            out.append(base)
    return out


def _small(toks: list, i: int) -> tuple[int | None, int]:
    """A number below 100 at toks[i] (English tens + unit joined). Returns (value, next index)."""
    if i >= len(toks) or toks[i][0] is None or toks[i][1] in ("hundred", "half"):
        return None, i
    v, k = toks[i]
    if k == "tens" and i + 1 < len(toks) and toks[i + 1][1] == "unit" and 0 < toks[i + 1][0] < 10:
        return v + toks[i + 1][0], i + 2
    return int(v), i + 1


def parse_number(text: str, lang: str = "en-IN") -> int | None:
    """The number the child means: the last one said ("36 नहीं 38" -> 38), or None."""
    nums = numbers_in(text, lang)
    return nums[-1] if nums else None


def is_counting(nums: list[int]) -> bool:
    """Counting aloud: three or more numbers going up (or down) one at a time ("24 25 26")."""
    if len(nums) < 3:
        return False
    steps = {b - a for a, b in zip(nums, nums[1:])}
    return steps in ({1}, {-1})


# numbers that sound alike: never offered together, and a heard one is re-checked, not judged
SOUND_ALIKE = {frozenset(p) for p in [(13, 30), (14, 40), (15, 50), (16, 60), (17, 70), (18, 80), (19, 90),
                                       (7, 60), (25, 50), (2, 10), (9, 90)]}


def sound_alike(a: int, b: int) -> bool:
    return frozenset((a, b)) in SOUND_ALIKE
