import pytest

from app.ai.text import detect_language, tag


def test_language():
    assert detect_language("இந்த எண்ணுக்கு யார் அழைத்தார்கள்?") == "ta"
    assert detect_language("Who called this number most?") == "en"
    assert detect_language("indha number ku yaar call pannanga?") == "tanglish"
    assert detect_language("இந்த number-க்கு top contacts யார்?") == "ta"


@pytest.mark.parametrize("word", ["yaar", "yaru", "yaaru", "yar"])
def test_misspelled_tanglish_is_still_tanglish(word):
    assert detect_language(f"{word} call to this number") == "tanglish"


def test_numbers_become_tags():
    t = tag("Did +91 50000 00001 call 5000000002 before ₹4.8 lakh moved?")
    assert t.text == "Did P1 call P2 before M1 moved?"
    assert t.values == {"P1": "5000000001", "P2": "5000000002", "M1": "480000"}


@pytest.mark.parametrize("raw", ["5000000001", "+915000000001", "00915000000001", "05000000001", "50000-00001"])
def test_phone_forms_are_one_number(raw):
    assert tag(raw).values == {"P1": "5000000001"}


def test_same_number_gets_same_tag():
    assert tag("5000000001 or +915000000001").text == "P1 or P1"


def test_known_names_become_tags():
    t = tag("show accounts of murugan s", known_names=["Murugan S"])
    assert t.text == "show accounts of H1" and t.values == {"H1": "Murugan S"}


def test_known_name_inside_another_word_is_left_alone():
    assert tag("Ravindran called", known_names=["Ravi"]).values == {}


def test_longest_known_name_wins():
    assert tag("Murugan Selvam", known_names=["Murugan", "Murugan Selvam"]).values == {"H1": "Murugan Selvam"}


def test_known_tamil_name_with_case_ending():
    assert tag("முருகனுக்கு யார் அழைத்தார்?", known_names=["முருகன்"]).values == {"H1": "முருகன்"}


def test_different_tamil_name_with_same_start_is_left_alone():
    assert tag("ராமன் யார்?", known_names=["ராம்"]).values == {}


def test_other_identifiers():
    t = tag("IMEI 350000000000017, account 001234567890123 and IP 10.0.0.7 on 12/11/2026")
    assert t.values == {"I1": "350000000000017", "A1": "001234567890123", "N1": "10.0.0.7", "D1": "2026-11-12"}


def test_unlabelled_15_digits_is_account_unless_valid_imei():
    assert tag("001234567890123").values == {"A1": "001234567890123"}
    assert tag("490154203237518").values == {"I1": "490154203237518"}


def test_ten_digit_account_when_labelled():
    assert tag("account 5000000001").values == {"A1": "5000000001"}


@pytest.mark.parametrize("raw,rupees", [
    ("Rs. 4,80,000", "480000"), ("₹2.5 crore", "25000000"), ("50000 rupees", "50000"), ("4.8 லட்சம்", "480000"),
])
def test_amounts(raw, rupees):
    assert tag(raw).values == {"M1": rupees}


@pytest.mark.parametrize("raw", ["31/02/2026", "999.1.1.1"])
def test_impossible_values_are_not_tagged(raw):
    assert tag(raw).values == {}


def test_hours():
    assert tag("calls between 2 am and 4 am").hours == (2, 4)
    assert tag("calls between 11 pm and 4 am").hours == (23, 4)
    assert tag("calls from 2 to 4 am").hours == (2, 4)
    assert tag("12 am to 12 pm").hours == (0, 12)
    assert tag("who called").hours is None


def test_unclear_number_is_not_guessed():
    assert tag("what about 50000").values == {}
