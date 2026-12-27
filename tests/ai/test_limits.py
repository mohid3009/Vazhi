"""Everything the officer typed must limit the answer, or the app asks."""
from dataclasses import replace

import pytest

from app.ai.chat import ask
from app.ai.text import tag
from app.ai.tools import REGISTRY, ToolResult


@pytest.mark.parametrize("text,values", [
    ("payments between 1 lakh and 2 lakh", ["≥100000", "≤200000"]), ("payments between 2 lakh and 1 lakh", ["≤200000", "≥100000"]),
    ("₹2 lakh to ₹3 lakh", ["≥200000", "≤300000"]), ("1 லட்சம் முதல் 2 லட்சம் வரை", ["≥100000", "≤200000"]), ("1 lakh mudhal 2 lakh varai", ["≥100000", "≤200000"]),
    ("payments not exceeding 2 lakh", ["≤200000"]), ("payments that did not exceed 2 lakh", ["≤200000"]), ("without exceeding Rs. 50,000", ["≤50000"]),
    ("payments not above 2 lakh", ["≤200000"]), ("payments not over 2 lakh", ["≤200000"]), ("payments not below 2 lakh", ["≥200000"]),
    ("payments of less than 1 lakh and more than 50 thousand", ["≤100000", "≥50000"]), ("above 1 lakh and below 2 lakh", ["≥100000", "≤200000"]),
    ("payments > 2 lakh", ["≥200000"]), ("payments <= 2 lakh", ["≤200000"]), ("more than or equal to 2 lakh", ["≥200000"]), ("greater than equal to 2 lakh", ["≥200000"]),
    ("payments 2 lakh onwards", ["≥200000"]), ("payments that exceeded 2 lakh", ["≥200000"]), ("more than about 2 lakh", ["≥200000"]),
    ("2 லட்சத்திற்கு மேல்", ["≥200000"]), ("2 லட்சத்திற்கும் மேற்பட்ட", ["≥200000"]), ("5 ஆயிரத்திற்கு கீழ்", ["≤5000"]), ("2 lakhukku mela", ["≥200000"]), ("2 latchathukku mela", ["≥200000"]),
    ("who received 2 lakh more than once", ["200000"]), ("no payment above 2 lakh", ["≥200000"]),
])
def test_amount_limits(text, values):
    t = tag(text)
    assert list(t.values.values()) == values and not t.unread


@pytest.mark.parametrize("text", ["payments around 2 lakh", "approximately ₹50,000", "payments of 1 to 2 lakh", "payments above two lakhs", "ரெண்டு லட்சம் யாருக்கு போச்சு"])
def test_an_amount_that_cannot_be_read_exactly_is_asked_about(text):
    assert tag(text).unread


@pytest.mark.parametrize("question,route", [
    ("summarise the case between 2 am and 4 am", {"tool": "case_summary"}), ("summary for last month", {"tool": "case_summary", "period": "last_month"}),
    ("what next for 12/11/2026", {"tool": "next_steps"}), ("money trail from 2 am to 4 am", {"tool": "money_trail"}),
    ("calls near payments 2 am to 4 am", {"tool": "calls_near_payments"}), ("links of 5000000001 on 12/11/2026", {"tool": "connections", "subject": "P1"}),
    ("all about 5000000001 on 12/11/2026", {"tool": "number_profile", "subject": "P1"}),
    ("top contacts of 5000000001 and 5000000002", {"tool": "top_contacts", "subject": "P1", "other": "P2"}),
])
def test_a_limit_the_answer_cannot_apply_is_asked_about(store, fake_model, question, route):
    a = ask(1, 1, question, store, fake_model(**route))
    assert a.sources == [] and a.text


@pytest.mark.parametrize("route", [{"subject": "A1"}, {"subject": "M1"}, {"subject": "M1", "other": "A1"}, {}])
def test_an_amount_and_an_account_are_both_searched(store, fake_model, route):
    a = ask(1, 1, "payments of 480000 rupees from account 001234567890123", store, fake_model(tool="find_transactions", **route))
    assert a.sources and "₹4,80,000" in a.text and "001234567890123" in a.text


@pytest.mark.parametrize("text", [
    "Which accounts received money and sent it out quickly?", "Are there rapid credit then debit sequences?", "any rapid transfers?", "money credited and withdrawn within minutes",
    "accounts where money left immediately after it came", "vandha panam udane veliya pona account edhu?", "பணம் வந்த உடனே வெளியே போன கணக்குகள் எவை?", "விரைவாகப் பணம் மாறிய கணக்குகள்"])
def test_quick_in_and_out_is_recognised(text):
    assert tag(text).rapid


@pytest.mark.parametrize("text", [
    "who called right after the payment?", "who did 5000000001 call immediately after the money came?", "where did the money go immediately after that?", "panam vandha udane yaarukku call pannaan?",
    "பணம் வந்த உடனே யாரை அழைத்தார்?", "what should I do immediately?", "list payments", "quick summary of the case", "பணம் உடனே எங்கே போனது?"])
def test_other_questions_with_a_quick_word_are_left_alone(text):
    assert not tag(text).rapid


def test_quick_in_and_out_reaches_the_search(store, fake_model, monkeypatch):
    got = {}
    monkeypatch.setitem(REGISTRY, "find_transactions", replace(REGISTRY["find_transactions"], run=lambda case_id, **a: got.update(a) or ToolResult("find_transactions", [])))
    ask(1, 1, "Are there rapid credit then debit sequences?", store, fake_model(tool="call_activity"))
    assert got["rapid_only"]
