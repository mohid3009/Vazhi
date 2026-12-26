from datetime import date

import pytest

from app.ai.answer import LEGAL_LABEL, WORDING, checked_provisions, render
from app.ai.tools import REGISTRY, Fact, Item, Source, ToolResult

SRC = [Source(1, "cdr.csv", 12)]
P = Item("P", "5000000001")


def result(tool, label, value="14", about="5000000002", **k):
    return ToolResult(tool, [Fact("F1", label, value, SRC, about)], **k)


@pytest.mark.parametrize("lang", ["ta", "en"])
def test_every_tool_has_wording(lang):
    for name in REGISTRY:
        assert WORDING["tools"][name][lang]["found"] and WORDING["tools"][name][lang]["not_found"]


def test_every_label_has_both_languages_and_a_description():
    for name, w in WORDING["labels"].items():
        assert {"ta", "en", "describe"} <= set(w), name
        assert not any(c.isdigit() for c in w["describe"])


def test_every_fact_the_tools_return_can_be_worded():
    for t in REGISTRY.values():
        r = t.run(1, subject=None, other=None, period=None)
        for lang in ("ta", "en"):
            text = render(r, lang).text
            assert "{" not in text
            for f in r.facts:
                assert f.value in text


def test_answer_has_value_and_sources():
    a = render(result("top_contacts", "calls_with"), "en")
    assert "14 calls with 5000000002" in a.text and a.sources == SRC and a.written_by_model is False


def test_answer_shows_the_period_used():
    nov = (date(2026, 11, 1), date(2026, 11, 30))
    assert "1 Nov 2026 to 30 Nov 2026" in render(result("top_contacts", "calls_with", period=nov), "en").text
    assert "1 நவம்பர் 2026" in render(result("top_contacts", "calls_with", period=nov), "ta").text


def test_not_found_names_what_was_searched():
    a = render(ToolResult("top_contacts", [], searched_for="5000000009"), "en")
    assert "5000000009" in a.text and "not in this case's records" in a.text and a.sources == []


def test_tanglish_gets_tamil():
    r = result("top_contacts", "calls_with")
    assert render(r, "tanglish").text == render(r, "ta").text


def test_patterns_are_indicators():
    assert "Indicator to verify" in render(result("call_patterns", "night_calls"), "en").text


def test_legal_is_advisory():
    assert LEGAL_LABEL["en"] == "Advisory. Subject to verification by the Legal Cell."
    assert render(result("legal", "provision", "Cheating by personation", "IT Act 66D"), "en").label == LEGAL_LABEL["en"]


def test_next_steps_give_reason_and_source():
    a = render(result("next_steps", "step_call_records"), "en")
    assert "because" in a.text and a.sources


def test_unchecked_law_is_never_offered():
    entries = [{"act": "A", "checked_by": ""}, {"act": "B", "checked_by": "Name"}, {"act": "C"}]
    assert [e["act"] for e in checked_provisions(entries)] == ["B"]
    assert checked_provisions() == []       # nothing in legal.json has been checked yet
