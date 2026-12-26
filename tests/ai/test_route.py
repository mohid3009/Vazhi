import json

import pytest

from app.ai.route import SYSTEM, Route, Turn, route, route_schema
from app.ai.text import tag
from app.ai.tools import REGISTRY, Item

ABOUT_P1 = Turn("who called P1?", Route("top_contacts", "P1", None, "all", 10), Item("P", "5000000001"))


def test_schema_only_offers_tags_in_the_question():
    s = route_schema(tag("who called 5000000001?"), recent=[])
    assert s["properties"]["subject"]["enum"] == ["P1", "none"]
    assert "dates_in_question" not in s["properties"]["period"]["enum"]


def test_dates_are_offered_only_when_present():
    s = route_schema(tag("calls on 12/11/2026"), recent=[])
    assert "dates_in_question" in s["properties"]["period"]["enum"]


def test_same_is_offered_only_with_history():
    s = route_schema(tag("and last month?"), recent=[ABOUT_P1])
    assert "same" in s["properties"]["subject"]["enum"]
    no_subject = Turn("what next?", Route("next_steps", None, None, "all", 10), None)
    assert "same" not in route_schema(tag("and last month?"), recent=[no_subject])["properties"]["subject"]["enum"]


def test_good_route(fake_model):
    r = route(tag("who called 5000000001 last month?"), [], fake_model(tool="top_contacts", subject="P1", period="last_month", limit=5))
    assert r == Route("top_contacts", "P1", None, "last_month", 5)


@pytest.mark.parametrize("question", ["who called 5000000001?", "what action did he take?", "which contact is frequent?"])
def test_legal_needs_a_legal_word(fake_model, question):
    assert route(tag(question), [], fake_model(tool="legal")).tool == "clarify"


@pytest.mark.parametrize("question", ["which sections apply?", "IT Act la enna section?", "எந்த சட்டப் பிரிவு பொருந்தும்?", "enna sattam varum"])
def test_legal_is_allowed_when_asked(fake_model, question):
    assert route(tag(question), [], fake_model(tool="legal")).tool == "legal"


@pytest.mark.parametrize("raw", ["not json", "[]", "{}", '{"tool": "delete_everything"}',
                                 '{"tool":"top_contacts","subject":"P9","other":"none","period":"all","limit":10}',
                                 '{"tool":"top_contacts","subject":"none","other":"none","period":"all","limit":true}'])
def test_bad_output_twice_becomes_clarify(fake_model, raw):
    m = fake_model(raw=raw)
    assert route(tag("hello"), [], m).tool == "clarify"
    assert len(m.calls) == 2


def test_system_prompt_is_fixed_short_and_covers_every_tool(fake_model):
    m = fake_model()
    route(tag("a"), [], m)
    route(tag("b 5000000001"), [ABOUT_P1], m)
    assert m.calls[0][0] == m.calls[1][0] == SYSTEM
    assert all(name in SYSTEM for name in REGISTRY)
    assert len(SYSTEM) < 3600          # about 1,200 tokens; measured for real in Task 8


def test_old_tags_are_not_shown(fake_model):
    m = fake_model()
    route(tag("did 5000000002 call?"), [ABOUT_P1], m)
    history = m.calls[0][1].split("Question:")[0]
    assert "P1" not in history and "top_contacts" in history


def test_only_last_four_turns_are_sent(fake_model):
    m = fake_model()
    old = Turn("very old question", ABOUT_P1.route, ABOUT_P1.subject)
    route(tag("x"), [old] + [ABOUT_P1] * 4, m)
    assert "very old" not in m.calls[0][1]
