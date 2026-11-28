"""Hearing a number in Hindi, English and Gujarati (backend/numbers.py). No API calls."""
import pytest

from backend import numbers as N
from backend.numbers import is_counting, numbers_in, parse_number, sound_alike


@pytest.mark.parametrize("text,lang,want", [
    ("33", "en-IN", 33), ("३३", "hi-IN", 33), ("૩૩", "gu-IN", 33), ("१००", "hi-IN", 100), ("૭", "gu-IN", 7),
    ("33?", "hi-IN", 33), ("33वां", "hi-IN", 33),
])
def test_digits_in_all_three_scripts(text, lang, want):
    assert parse_number(text, lang) == want


@pytest.mark.parametrize("text,want", [
    ("seven", 7), ("thirteen", 13), ("thirty three", 33), ("thirty-three", 33), ("ninety nine", 99),
    ("one hundred", 100), ("a hundred and twenty", 120), ("one hundred twenty five", 125), ("two hundred", 200),
    ("Forty", 40), ("zero", 0),
])
def test_english_words(text, want):
    assert parse_number(text, "en-IN") == want


@pytest.mark.parametrize("text,want", [
    ("सात", 7), ("तेरह", 13), ("तैंतीस", 33), ("सत्रह", 17), ("सत्तर", 70), ("साठ", 60), ("पच्चीस", 25),
    ("पचास", 50), ("उनहत्तर", 69), ("निन्यानवे", 99), ("सौ", 100), ("एक सौ बीस", 120), ("दो सौ", 200),
    ("डेढ़ सौ", 150), ("शून्य", 0),
])
def test_hindi_words(text, want):
    assert parse_number(text, "hi-IN") == want


@pytest.mark.parametrize("text,want", [
    ("નવ", 9), ("નેવું", 90), ("તેત્રીસ", 33), ("સત્તર", 17), ("સિત્તેર", 70), ("પચ્ચીસ", 25), ("સો", 100),
    ("એકસો વીસ", 120), ("બસો", 200), ("ઓગણીસ", 19), ("છન્નું", 96),
])
def test_gujarati_words(text, want):
    assert parse_number(text, "gu-IN") == want


def test_every_hindi_and_gujarati_number_1_to_100_is_in_the_table():
    for table, lang in ((N._HI, "hi-IN"), (N._GU, "gu-IN")):
        assert set(table) == set(range(101))
        for v, words in table.items():
            for w in words.split():
                assert parse_number(w, lang) == v, w


def test_number_words_work_in_any_session():
    # children mix languages: a Hindi number in an English session and the other way round
    assert parse_number("तैंतीस", "en-IN") == 33
    assert parse_number("thirty three", "hi-IN") == 33
    assert parse_number("તેત્રીસ", "hi-IN") == 33
    assert parse_number("थर्टी थ्री", "hi-IN") == 33  # English as a Hindi speech model writes it
    assert parse_number("ट्वेंटी फाइव", "gu-IN") == 25


@pytest.mark.parametrize("text,want", [
    ("पांच", 5), ("पाँच", 5), ("उन्निस", 19), ("चोबीस", 24), ("तेंतीस", 33), ("तैतीस", 33), ("अडतीस", 38),
    ("अड़तीस", 38), ("इक्यानबे", 91), ("छः", 6), ("पंदरा", 15),
])
def test_spelling_variants(text, want):
    assert parse_number(text, "hi-IN") == want


@pytest.mark.parametrize("text,lang,want", [
    ("taintees", "en-IN", 33), ("tentis", "en-IN", 33), ("pachchees", "en-IN", 25), ("pachis", "hi-IN", 25),
    ("chaubees", "en-IN", 24), ("unnees", "en-IN", 19), ("pachaas", "en-IN", 50), ("assi", "en-IN", 80),
    ("sattar", "hi-IN", 70), ("sattar", "gu-IN", 17),  # the same sound is 70 in Hindi and 17 in Gujarati
])
def test_romanised_forms(text, lang, want):
    assert parse_number(text, lang) == want


@pytest.mark.parametrize("text,lang,want", [
    ("36 नहीं 38", "hi-IN", 38), ("36 no 38", "en-IN", 38), ("छत्तीस नहीं अड़तीस", "hi-IN", 38),
    ("36 નહીં 38", "gu-IN", 38), ("twenty, no, thirty", "en-IN", 30),
])
def test_last_number_wins(text, lang, want):
    assert parse_number(text, lang) == want


def test_counting_aloud_gives_every_number_and_the_last_wins():
    assert numbers_in("24 25 26", "hi-IN") == [24, 25, 26]
    assert numbers_in("चौबीस पच्चीस छब्बीस", "hi-IN") == [24, 25, 26]
    assert numbers_in("twenty four twenty five twenty six", "en-IN") == [24, 25, 26]
    assert parse_number("24 25 26", "hi-IN") == 26
    assert is_counting([24, 25, 26]) and is_counting([30, 29, 28])
    assert not is_counting([36, 38]) and not is_counting([24, 26]) and not is_counting([5, 10, 15])


@pytest.mark.parametrize("text,lang,want", [
    ("33 फल", "hi-IN", 33), ("5 kadam", "en-IN", 5), ("तैंतीस वाला", "hi-IN", 33), ("33 number", "en-IN", 33),
    ("૩૩ ફળ", "gu-IN", 33), ("33 पर", "hi-IN", 33),
])
def test_unit_words_are_stripped(text, lang, want):
    assert parse_number(text, lang) == want


@pytest.mark.parametrize("text,lang", [
    ("", "hi-IN"), ("पता नहीं", "hi-IN"), ("I don't know", "en-IN"), ("aam wala", "hi-IN"), ("आम", "hi-IN"),
    ("ખબર નથી", "gu-IN"), ("mango", "en-IN"), ("no", "en-IN"), ("नहीं", "hi-IN"), ("so", "en-IN"), ("umm", "en-IN"),
])
def test_non_numbers_return_none(text, lang):
    assert parse_number(text, lang) is None


def test_sound_alike_pairs():
    for a, b in [(13, 30), (14, 40), (17, 70), (7, 60), (25, 50), (2, 10), (9, 90)]:
        assert sound_alike(a, b) and sound_alike(b, a)
    assert not sound_alike(33, 38) and not sound_alike(13, 31)
