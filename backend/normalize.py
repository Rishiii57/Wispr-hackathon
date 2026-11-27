"""Text normalisation and fuzzy word similarity for English, Hindi and Gujarati.

Two keys per word:
  norm  - script-level cleanup (case, punctuation, nukta, chandrabindu, digits)
  loose - also collapses vowel length and nasal marks, so small spelling or
          script differences from the speech model still count as a match.
"""
import re
import unicodedata

from rapidfuzz.distance import Levenshtein

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
         "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
         "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _num_to_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else _ONES[n % 10])
    if n < 1000:
        rest = n % 100
        return _ONES[n // 100] + "hundred" + ("" if rest == 0 else _num_to_words(rest))
    return str(n)


# Devanagari and Gujarati digits -> ASCII
_DIGITS = {ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")}
_DIGITS.update({ord(c): str(i) for i, c in enumerate("૦૧૨૩૪૫૬૭૮૯")})

_NORM_MAP = {
    "़": "", "઼": "",          # nukta
    "ँ": "ं", "ઁ": "ં",  # chandrabindu -> anusvara
    "‌": "", "‍": "",          # ZWNJ / ZWJ
}
_LOOSE_MAP = {
    # Devanagari: long vowels -> short, drop nasal/visarga/virama
    "ी": "ि", "ू": "ु", "ई": "इ", "ऊ": "उ",
    "ै": "े", "ौ": "ो", "ऐ": "ए", "औ": "ओ",
    "ं": "", "ः": "", "्": "", "ॅ": "े", "ॉ": "ो",
    # Gujarati: same idea
    "ી": "િ", "ૂ": "ુ", "ઈ": "ઇ", "ઊ": "ઉ",
    "ૈ": "ે", "ૌ": "ો", "ઐ": "એ", "ઔ": "ઓ",
    "ં": "", "ઃ": "", "્": "", "ૅ": "ે", "ૉ": "ો",
}
_NORM_TABLE = str.maketrans(_NORM_MAP)
_LOOSE_TABLE = str.maketrans(_LOOSE_MAP)

# Fillers the child (or the speech model) may produce; never treated as reading.
FILLERS = {
    "um", "umm", "ummm", "uh", "uhh", "hmm", "hm", "mm", "ah", "aa", "aaa", "er", "erm",
    "अ", "आ", "अं", "हम्म", "हम", "उम्म", "अम्म", "ऊं",
    "અ", "આ", "હમ્મ", "ઉમ્મ", "અં",
}


def norm(word: str) -> str:
    w = unicodedata.normalize("NFD", word)
    w = w.translate(_NORM_TABLE)
    w = unicodedata.normalize("NFC", w).lower()
    w = w.translate(_DIGITS)
    w = w.replace("'", "").replace("’", "")
    # keep letters, marks and digits only
    w = "".join(ch for ch in w if unicodedata.category(ch)[0] in ("L", "M", "N"))
    if w.isdigit():
        w = _num_to_words(int(w))
    return w


def loose(word_norm: str) -> str:
    w = word_norm.translate(_LOOSE_TABLE)
    # English: collapse doubled letters ("pitter" ~ "piter")
    return re.sub(r"([a-z])\1+", r"\1", w)


def tokenize(text: str) -> list[str]:
    """Split a transcript into normalised tokens, dropping fillers and empties."""
    out = []
    for raw in text.split():
        n = norm(raw)
        if n and n not in FILLERS:
            out.append(n)
    return out


def similarity(a_norm: str, b_norm: str) -> float:
    """0..1 similarity between two normalised words (1.0 = same)."""
    if a_norm == b_norm:
        return 1.0
    la, lb = loose(a_norm), loose(b_norm)
    if la == lb:
        return 0.95
    if not la or not lb:
        return 0.0
    sim = Levenshtein.normalized_similarity(la, lb)
    # same stem, different ending ("walk"/"walked", "પડે"/"પડ્યો"): a small slip, let it go
    shorter = min(len(la), len(lb))
    common = 0
    while common < shorter and la[common] == lb[common]:
        common += 1
    if shorter >= 4 and common >= 2 and common >= 0.6 * shorter:  # not for tiny words: "tak" is not "tall"
        sim = max(sim, 0.72)
    return sim


# ---- sound-alike key (MYNAH's "am I sure?" check only; never used to accept a word as read) ----
# Speech models (and young readers' accents) blur these pairs: retroflex/dental, aspirated/plain,
# sibilants, vowel length and nasals. If a heard word matches the text word on this key, MYNAH
# cannot be sure the child misread it, so she does not correct it.
_SOUND = {}
for a, b in ["टत", "ठत", "थत", "डद", "ढद", "धद", "णन", "मन", "મન", "खक", "घग", "छच", "झज", "फप", "भब", "शस", "षस", "वब", "ळल",
             "ीि", "ूु", "ोु", "ौु", "ैे", "ंन", "ःह",
             "ટત", "ઠત", "થત", "ડદ", "ઢદ", "ધદ", "ણન", "ખક", "ઘગ", "છચ", "ઝજ", "ફપ", "ભબ", "શસ", "ષસ", "વબ", "ળલ",
             "ીિ", "ૂુ", "ોુ", "ૌુ", "ૈે", "ંન", "ઃહ",
             "ईइ", "ऊउ", "ऐए", "औओ", "ઈઇ", "ઊઉ", "ઐએ", "ઔઓ"]:
    _SOUND[ord(a)] = b
_SOUND.update({ord("्"): None, ord("્"): None})
_EN_SOUND = [(r"(?<=[^aeiou])e$", ""), (r"ph", "f"), (r"ck", "k"), (r"[aeiouy]+", "a"), (r"(.)\1", r"\1"), (r"[cq]", "k"), (r"z", "s")]


def sound(word_norm: str) -> str:
    if word_norm.isascii():
        s = word_norm
        for pat, rep in _EN_SOUND:
            s = re.sub(pat, rep, s)
        return s
    return word_norm.translate(_SOUND)


def sound_similarity(a_norm: str, b_norm: str) -> float:
    a, b = sound(a_norm), sound(b_norm)
    if not a or not b:
        return 0.0
    return Levenshtein.normalized_similarity(a, b)


_LEN_FOLD = str.maketrans({"ी": "ि", "ू": "ु", "ई": "इ", "ऊ": "उ", "ી": "િ", "ૂ": "ુ", "ઈ": "ઇ", "ઊ": "ઉ"})
_NASAL_MARKS = str.maketrans({c: None for c in "ंःંઃ"})


def diff_kind(heard_norm: str, word_norm: str) -> str | None:
    """How a heard word that *looks* like the text word differs from it (MYNAH's strict check).

    None       the same word
    "spelling" only vowel length differs (ि/ी, ु/ू): speech models write these either way
    "nasal"    only a nasal mark or visarga differs (है / हैं): could be the child or the model
    "other"    anything else: a changed vowel (और / ओर, मैं / में), a dropped conjunct, a changed
               ending (मुस्कुराता / मुस्कुराती, flower / flowers). These pass the loose similarity
               test but are different words, so MYNAH treats them as possible misreadings."""
    if heard_norm == word_norm:
        return None
    if heard_norm.isascii() or word_norm.isascii():
        return "other"
    a, b = heard_norm.translate(_LEN_FOLD), word_norm.translate(_LEN_FOLD)
    if a == b:
        return "spelling"
    if a.translate(_NASAL_MARKS) == b.translate(_NASAL_MARKS):
        return "nasal"
    return "other"


_NASAL = {ord(c): None for c in "ंँં ઁ"}
_NASAL_LETTERS = set("नमहનમહ")


def sounds_same(heard_norm: str, word_norm: str) -> bool:
    """Could the speech model have heard `word` as `heard` although the child said it right?

    True only for the confusions speech models (and accents) really make: retroflex/dental,
    aspirated/plain, vowel length, nasal marks, and one extra or missing nasal/h sound. A changed
    consonant ("मिलते" for "खिलते") or a changed ending ("खिलता" for "खिलते") is a real misreading."""
    if heard_norm == word_norm:
        return True
    if heard_norm.isascii() != word_norm.isascii():
        return False
    if word_norm.isascii():  # English: same consonant skeleton and the same first letter
        return len(word_norm) > 3 and heard_norm[:1] == word_norm[:1] and sound(heard_norm) == sound(word_norm)
    a, b = sound(heard_norm.translate(_NASAL)), sound(word_norm.translate(_NASAL))
    if a == b:
        return True
    if abs(len(a) - len(b)) != 1:
        return False
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    for i, ch in enumerate(long_):  # one extra nasal or h sound, nothing else different
        if long_[:i] + long_[i + 1:] == short:
            return ch in _NASAL_LETTERS
    return False
