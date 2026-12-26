import pytest

from app.ai.answer import WORDING, WRITTEN_LABEL, check, render, write
from app.ai.tools import Fact, Source, ToolResult

F1 = Fact("F1", "calls_with", "14", [Source(1, "cdr.csv", 12)], "5000000002")
F2 = Fact("F2", "payment", "₹4,80,000", [Source(1, "bank.csv", 3)], "001234567890123")
SUMMARY = ToolResult("case_summary", [F1, F2])
GOOD_EN = "The records show {F1}. They also show {F2}."
GOOD_TA = "பதிவுகளில் உள்ளவை: {F1}. மேலும் {F2}."


@pytest.mark.parametrize("draft,problem", [
    ("There were 14 calls.", "digit outside a slot"),
    ("{F1} calls. ௧௪ more {F1}.", "digit outside a slot"),
    ("{F1} and ½ more.", "digit outside a slot"),
    ("There were {F9} calls.", "unknown slot"),
    ("There were {F1 calls.", "unknown slot"),
    ("He is clearly involved.", "sentence without a source"),
    ("{F1}. He is clearly involved.", "sentence without a source"),
    ("{F1} shows he is guilty.", "banned word"),
    ("{F1} is an offence under BNS.", "legal text not requested"),
    ("{F1} calls were made to Ravi.", "unexpected name"),
    ("Ravi made {F1}.", "unexpected name"),
    ("{F1} happened fourteen times.", "unlisted word"),
    ("The records show {F2}.", "unknown slot"),
    ("It is not true that there were {F1}.", "unlisted word"),
    ("பதிவுகளில் {F1}.", "wrong language"),
])
def test_bad_drafts_are_caught(draft, problem):
    assert problem in check(draft, facts=[F1])


@pytest.mark.parametrize("draft,problem", [
    ("{F1} குற்றவாளி.", "banned word"),
    ("{F1} பதினான்கு முறை.", "unlisted word"),
    ("{F1} நடக்கவில்லை.", "unlisted word"),
    ("The records show {F1}.", "wrong language"),
])
def test_bad_tamil_drafts_are_caught(draft, problem):
    assert problem in check(draft, [F1], "ta")


def test_a_left_out_fact_is_caught():
    assert "fact left out" in check("The records show {F1}.", [F1, F2])


def test_good_drafts_pass():
    assert check(GOOD_EN, [F1, F2]) == []
    assert check(GOOD_TA, [F1, F2], "ta") == []


@pytest.mark.parametrize("lang", ["en", "ta"])
def test_fixed_linking_sentences_pass(lang):
    good = GOOD_EN if lang == "en" else GOOD_TA
    assert check(good + " " + WORDING["linking"][lang][0], [F1, F2], lang) == []


def test_good_draft_is_filled_labelled_and_sourced(fake_model):
    a = write(SUMMARY, "en", fake_model(text=GOOD_EN))
    assert "14 calls with 5000000002" in a.text and "₹4,80,000" in a.text and "{" not in a.text
    assert a.written_by_model and a.label == WRITTEN_LABEL["en"] == "Written by AI. Check before use."
    assert len(a.sources) == 2


def test_two_bad_drafts_fall_back_to_standard_wording(fake_model):
    m = fake_model(text="There were 14 calls.")
    a = write(SUMMARY, "en", m)
    assert a == render(SUMMARY, "en") and a.written_by_model is False and a.sources
    assert len(m.calls) == 2


def test_unreadable_model_reply_falls_back(fake_model):
    assert write(SUMMARY, "en", fake_model(raw="not json")) == render(SUMMARY, "en")
    assert write(SUMMARY, "en", fake_model(raw='{"text": 5}')) == render(SUMMARY, "en")


def test_model_down_falls_back(dead_model):
    assert write(SUMMARY, "en", dead_model) == render(SUMMARY, "en")


def test_no_facts_skips_the_model(fake_model):
    m = fake_model(text=GOOD_EN)
    assert write(ToolResult("case_summary", []), "en", m).sources == [] and m.calls == []


def test_a_value_that_looks_like_a_slot_is_left_as_text(fake_model):
    odd = Fact("F1", "holder", "{F2}", [Source(1, "a.csv", 1)], "5000000001")
    a = write(ToolResult("case_summary", [odd, F2]), "en", fake_model(text=GOOD_EN))
    assert "registered to {F2}" in a.text


def test_model_sees_descriptions_not_values(fake_model):
    m = fake_model(text=GOOD_EN)
    write(SUMMARY, "en", m)
    assert "how many calls with one contact" in m.everything_sent
    for secret in ("5000000002", "4,80,000", "001234567890123", "cdr.csv"):
        assert secret not in m.everything_sent


@pytest.mark.parametrize("draft,lang", [
    ("The suspect made {F1} and {F2}.", "en"), ("{F1} proves he is the mastermind, with {F2}.", "en"), ("{F1} caused {F2}.", "en"),
    ("{F1} is fake and {F2} is a cover-up.", "en"), ("குற்றம் செய்தவர் {F1}, {F2}.", "ta"), ("{F1} பொய். {F2} தவறு.", "ta"),
    ("ரவி {F1}, {F2}.", "ta"), ("ravi {F1}, {F2}.", "en"),
])
def test_only_listed_linking_words_pass(draft, lang):
    assert "unlisted word" in check(draft, [F1, F2], lang)


def test_repeated_slot_is_caught():
    assert "repeated slot" in check("The records show {F1} and {F1}.", [F1])


def test_model_is_told_the_allowed_words(fake_model):
    m = fake_model(text=GOOD_TA)
    assert write(SUMMARY, "ta", m).written_by_model
    assert "மேலும்" in m.calls[0][0]
