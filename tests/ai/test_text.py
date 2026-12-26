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


def test_unlabelled_15_digits_is_asked_about_unless_valid_imei():
    assert tag("001234567890123").unread == "which_kind"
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


@pytest.mark.parametrize("raw", ["12.11.2026", "12/11/26", "12-11-2026", "12th Nov 2026", "Nov 12, 2026", "12 நவம்பர் 2026", "12 November 2026"])
def test_common_date_forms(raw):
    t = tag(f"calls on {raw}")
    assert t.values == {"D1": "2026-11-12"} and t.unread is None


@pytest.mark.parametrize("raw,ask", [
    ("on 12 Nov", "which_date"), ("in Nov 2026", "which_date"), ("in 2026", "which_date"), ("on 31/11/2026", "which_date"),
    ("on 12/11", "which_date"), ("after 12/11/2026", "which_dates"), ("12/11/2026 ku apparam", "which_dates"),
    ("5000 000 001", "which_number"), ("500-000-0001", "which_number"), ("account XXXX4471", "which_number"), ("Rs 4.8xyz", "which_number"),
    ("what about 50000", "which_number"), ("after 2 am", "which_time"), ("iravu 2 mani", "which_time"),
])
def test_what_cannot_be_read_is_reported(raw, ask):
    assert tag(raw).unread == ask


@pytest.mark.parametrize("raw", ["top 5 contacts of 5000000001", "last 7 days", "calls from 2 to 4 am", "₹4.8 lakh", "who called?"])
def test_ordinary_questions_have_nothing_unread(raw):
    assert tag(raw).unread is None


def test_part_of_a_known_name_is_reported():
    assert tag("where did Murugan send it", ["Murugan S"]).unread == "which_name"


@pytest.mark.parametrize("raw,rupees", [
    ("Rs 4.8 lac", "480000"), ("₹4.8L", "480000"), ("Rs 50k", "50000"), ("Rs 5 latcham", "500000"), ("2 lakh 50 thousand", "250000"),
    ("50,000/-", "50000"), ("4 லட்சத்து 80 ஆயிரம்", "480000"),
])
def test_more_amounts(raw, rupees):
    assert tag(raw).values == {"M1": rupees}


@pytest.mark.parametrize("raw,hours", [
    ("10 to 12 pm", (10, 12)), ("from 10 - 5 pm", (10, 17)), ("from 11 to 4 am", (23, 4)), ("between 11 and 1 am", (23, 1)),
    ("10 and 11 pm", (22, 23)), ("11:30 pm and 4:15 am", (23, 5)), ("22:00 to 23:30", (22, 0)),
])
def test_clock_ranges(raw, hours):
    assert tag(raw).hours == hours


def test_spaced_and_labelled_numbers():
    assert tag("account no. 5000 0000 0112 345").values == {"A1": "500000000112345"}
    assert tag("IMEI 350000-00-000001-7").values == {"I1": "350000000000017"}
    assert tag("who used handset 350000000000010?").values == {"I1": "350000000000010"}
    assert tag("account 001234567890 12/11/2026").values == {"A1": "001234567890", "D1": "2026-11-12"}


def test_tamil_digits():
    assert tag("௫௦௦௦௦௦௦௦௦௧").values == {"P1": "5000000001"}


@pytest.mark.parametrize("text,name", [("ராஜாவின்", "ராஜா"), ("லட்சுமியின்", "லட்சுமி"), ("செல்வத்தின்", "செல்வம்"), ("Muruganku", "Murugan")])
def test_more_name_endings(text, name):
    assert tag(text, [name]).values == {"H1": name}


def test_typed_tag_is_not_confused_with_ours():
    assert tag("P1 called 5000000001").text == "P-1 called P1"


def test_more_tanglish():
    assert detect_language("avaru yarkitta pesuraru") == detect_language("yarukku pesunaru") == "tanglish"


@pytest.mark.parametrize("word", ["acount no", "account", "accnt", "a/c", "அக்கவுண்ட்", "கணக்கு"])
def test_account_label_spellings(word):
    assert tag(f"{word} 001234567890123").values == {"A1": "001234567890123"}


def test_reading_stays_fast_on_long_input():
    import time
    start = time.perf_counter()
    for piece in ("1,", "5 ", "1 to ", "account 1 ", "1.1-", "₹1 "):
        tag((piece * 500)[:500], ["Murugan S"])
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize("text,value", [
    ("Show transactions above 2 lakh", "≥200000"), ("payments of more than Rs 50,000", "≥50000"), ("at least 10000 rupees", "≥10000"),
    ("2 lakh and above", "≥200000"), ("2 lakh ku mela panam", "≥200000"), ("2 லட்சத்துக்கு மேல் பணம்", "≥200000"), ("₹50,000-க்கும் அதிகமான பணம்", "≥50000"),
    ("transactions below 5000 rupees", "≤5000"), ("not more than 2 lakh", "≤200000"), ("no less than 2 lakh", "≥200000"),
    ("5000 rupees ku keezha", "≤5000"), ("₹5,000-க்குக் குறைவான", "≤5000"), ("up to 1 lakh", "≤100000"),
    ("payment of 2 lakh", "200000"), ("2 lakh sent over phone", "200000"),
])
def test_above_and_below_are_never_read_as_the_exact_amount(text, value):
    assert list(tag(text).values.values()) == [value]


def test_round_amounts_are_recognised():
    for q in ("Any round amount transfers?", "round-figure payments", "ரவுண்ட் தொகை உள்ளதா?", "round ah panam pochu"):
        assert tag(q).round, q
    for q in ("calls round the clock", "where did the money go?", "முழுத் தொகை எங்கே போனது?"):
        assert not tag(q).round, q


def test_tamil_verbs_in_english_letters_are_not_taken_for_english():
    for text in ("avanga pesirukkanga", "call nadandhuchu", "documents vaanganum", "call vandhirukka?"):
        assert detect_language(text) == "tanglish", text
    for text in ("Which numbers called at night?", "Show the bank statement of Murugan", "Was the phone in Chennai?"):
        assert detect_language(text) == "en", text


@pytest.mark.parametrize("text", ["001234567890123 கணக்கிலிருந்து போன பணம்", "001234567890123 கணக்கில் வந்த பணம்", "001234567890123 கணக்கிற்கு யார் அனுப்பினார்?",
                                  "கணக்கு 001234567890123", "கணக்கு எண் 001234567890123"])
def test_an_account_is_read_whatever_ending_the_word_has(text):
    assert tag(text).values == {"A1": "001234567890123"}
